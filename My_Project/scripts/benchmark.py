#!/usr/bin/env python3
"""Unified Lift2 benchmark: one task/model/runtime configuration, two methods."""
import argparse
import concurrent.futures
import fcntl
import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from robolab.benchmark.unified import resolve, environment, aspire_manifest
from robolab.benchmark.cuda_mps import MpsPool
from robolab.benchmark.harness_model_pool import ModelPools, make_server


def check(config):
    from robolab.benchmark.deepseek_harness_agent import runtime_paths
    runtime_paths(environment(config, ROOT/'outputs'))
    if not Path(config['deployment']['python']).is_file(): raise FileNotFoundError('Isaac Python')
    endpoints=[(u+'/models',config['model']['name']) for u in config['model']['endpoints']]
    s=config['services'];endpoints += [(s['sam3']+'/health',None),(s['contact_graspnet']+'/health',None),(s['molmo'].removesuffix('/v1')+'/health',None)]
    def probe(item):
        url,model=item
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url,timeout=10) as response:
            raw=response.read();payload=json.loads(raw) if raw else {"status":"ok"}
        if model and model not in [x['id'] for x in payload.get('data',[])]: raise RuntimeError(f'model mismatch at {url}')
        if not model and payload.get('status') not in ('ok','healthy'): raise RuntimeError(f'unhealthy service {url}')
        return {'url':url,'status':'ok'}
    with concurrent.futures.ThreadPoolExecutor(max_workers=11) as pool:
        return list(pool.map(probe,endpoints))


def run_capx(config, root, resume):
    from scripts import run_capx_qwen_pilot_parallel as pilot
    pilot._STOP_REQUESTED.clear()
    state_path=root/'capx-state.json'
    state=json.loads(state_path.read_text()) if resume and state_path.exists() else {'tasks':{}}
    if resume:
        from robolab.benchmark.capx_resume import prepare_resume
        state=prepare_resume(config, root, state, pilot._validate_finished_job)
        temporary=state_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state,indent=2));temporary.replace(state_path)
    guard=threading.Lock();pending=queue.Queue()
    for task in config['selected_tasks']: pending.put(task)
    def save():
        tmp=state_path.with_suffix('.tmp');tmp.write_text(json.dumps(state,indent=2));tmp.replace(state_path)
    def gpu_worker(gpu):
        while not pilot._STOP_REQUESTED.is_set():
            try:task=pending.get_nowait()
            except queue.Empty:return
            task_id=task['task_id']
            def seed_worker(seed):
                key=f'{task_id}/seed_{seed}'
                with guard:
                    if state['tasks'].get(key,{}).get('status')=='complete':
                        previous=state['tasks'][key]
                        valid,_=pilot._validate_finished_job(Path(previous['output']),Path(previous['output'])/'pilot.log',seed)
                        if not valid:raise RuntimeError(f'resume evidence invalid: {key}')
                        return
                    if key in state['tasks']:raise RuntimeError(f'{key} was interrupted/failed; no silent reset/retry; use a new run')
                    out=root/'capx'/task_id/f'seed_{seed}'
                    state['tasks'][key]={'status':'running','gpu':gpu,'output':str(out),'started_at':time.time()};save()
                job=(task_id,task['task_file'],task['seed_file'],seed,out)
                rc=pilot._run_job(config['model']['name'],job,gpu,config['model']['endpoints'][0],config['model']['name'],config['services']['config'],[],False)
                with guard:
                    state['tasks'][key].update(status='complete' if rc==0 else 'infrastructure_failed',returncode=rc,finished_at=time.time());save()
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=config['runtime']['workers_per_gpu']) as pool:
                    list(pool.map(seed_worker,config['seeds']['evaluation']))
            finally:pending.task_done()
    def stop(signum,frame):
        pilot._terminate_active_processes()
        raise KeyboardInterrupt(f'signal {signum}')
    old={s:signal.signal(s,stop) for s in [signal.SIGTERM,signal.SIGINT]}
    pool=None
    try:
        pool=MpsPool(config['runtime']['gpu_ids'],root/'mps')
        os.environ.update(pool.environment(dict(os.environ)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(config['runtime']['gpu_ids'])) as workers:
            list(workers.map(gpu_worker,config['runtime']['gpu_ids']))
    finally:
        pilot._terminate_active_processes()
        if pool:pool.close()
        for s,h in old.items():signal.signal(s,h)
    return int(any(x['status']!='complete' for x in state['tasks'].values()))


def validate_resume_config(frozen, current, allowed_sources=()):
    """Permit explicitly audited source repairs, never experiment changes."""
    if frozen == current:
        return {}
    def experiment(config):
        return {k: v for k, v in config.items()
                if k not in {'source_sha256', 'config_sha256'}}
    if experiment(frozen) != experiment(current):
        raise RuntimeError('resolved experiment config differs; refusing resume')
    before, after = frozen.get('source_sha256', {}), current.get('source_sha256', {})
    if set(before) != set(after):
        raise RuntimeError('source inventory differs; refusing resume')
    changes = {path: {'before': before[path], 'after': after[path]}
               for path in before if before[path] != after[path]}
    if not changes or not set(changes).issubset(set(allowed_sources)):
        raise RuntimeError('unapproved source changes; refusing resume')
    return changes


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','check','run','status'])
    parser.add_argument('--architecture',choices=['aspire','capx'])
    parser.add_argument('--config',type=Path,default=ROOT/'configs/benchmark/default.yaml')
    parser.add_argument('--tasks',nargs='+')
    parser.add_argument('--gpus',type=int,nargs='+')
    parser.add_argument('--mode',choices=['fast','diagnostic','full'])
    parser.add_argument('--output',type=Path)
    parser.add_argument('--resume',action='store_true',help='Preserve completed results; CAP-X archives and retries incomplete/infrastructure-failed seeds')
    parser.add_argument('--resume-source-repair', action='append', default=[], metavar='PATH',
                        help='Explicit source-only repair allowed on resume; experiment budgets remain frozen')
    args=parser.parse_args(argv)
    if args.resume_source_repair and not args.resume:parser.error('--resume-source-repair requires --resume')
    if args.action=='status':
        if not args.output:parser.error('status requires --output')
        print((args.output/'run.json').read_text());return 0
    if not args.architecture:parser.error('--architecture is required')
    cfg=resolve(args.config,args.architecture,tasks=args.tasks,gpus=args.gpus,mode=args.mode)
    # Validate exactly the ASPIRE manifest that run will consume, also for CAP-X
    # so task/seed mistakes cannot silently diverge between the two methods.
    import tempfile
    from robolab.benchmark.aspire_wave_manifest import load_wave_manifest
    from scripts.run_aspire_wave_campaign import materialize_wave_manifest
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/'aspire.yaml';path.write_text(yaml.safe_dump(aspire_manifest(cfg),sort_keys=False))
        manifest=load_wave_manifest(path)
        for wave in manifest.waves:materialize_wave_manifest(manifest,wave,root=Path(folder),output=Path(folder)/(wave.wave_id+'.yaml'),input_snapshot=None)
    if args.action=='plan':
        print(json.dumps(cfg,indent=2));return 0
    health=check(cfg)
    if args.action=='check':print(json.dumps({'status':'passed','services':health},indent=2));return 0
    if sys.executable!=cfg['deployment']['python'] and Path(sys.executable).resolve()!=Path(cfg['deployment']['python']).resolve():
        raise RuntimeError('run requires deployment.python from the canonical config')
    root=(args.output or ROOT/'outputs'/('benchmark_'+args.architecture+'_'+time.strftime('%Y%m%d-%H%M%S'))).resolve()
    # One benchmark owns the shared Qwen pool at a time. Run both methods in
    # separate invocations for a matched-load comparison.
    lock=open(f'/tmp/robolab-benchmark-{os.getuid()}.lock','a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError('another unified benchmark is running; shared Qwen pool is reserved')
    if root.exists() and any(root.iterdir()) and not args.resume:raise RuntimeError('output exists; use a fresh path or --resume')
    root.mkdir(parents=True,exist_ok=True)
    frozen=root/'resolved.json'
    if args.resume:
        if not frozen.exists():raise RuntimeError('missing frozen config; refusing resume')
        saved_cfg=json.loads(frozen.read_text())
        repairs=validate_resume_config(saved_cfg,cfg,args.resume_source_repair)
        if repairs:
            with (root/'source-repair-resumes.jsonl').open('a') as audit:
                audit.write(json.dumps({'time':time.time(),'changes':repairs,
                    'frozen_config_sha256':saved_cfg['config_sha256'],
                    'current_source_config_sha256':cfg['config_sha256']})+'\n')
        cfg=saved_cfg  # Preserve manifests, fingerprints, budgets and completed artifacts.
    else:frozen.write_text(json.dumps(cfg,indent=2))
    record={'architecture':args.architecture,'config_sha256':cfg['config_sha256'],'status':'running','started_at':time.time(),'pid':os.getpid()}
    (root/'run.json').write_text(json.dumps(record,indent=2))
    env=environment(cfg,root)
    members=[{'base_url':u,'model':cfg['model']['name']} for u in cfg['model']['endpoints']]
    listener_path=root/'model-pool-listener.json'
    listener=json.loads(listener_path.read_text()) if listener_path.exists() else {}
    server=make_server(ModelPools({'benchmark':members},cfg['model']['max_inflight_per_backend']),
                       int(listener.get('port',0)),root/'model-pool-events.jsonl')
    listener_path.write_text(json.dumps({'port':server.server_address[1]},indent=2))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    env['DSH_MODEL_POOL_URL']=f'http://127.0.0.1:{server.server_address[1]}'
    previous=dict(os.environ);os.environ.clear();os.environ.update(env)
    child=None
    def terminate(signum,frame): raise KeyboardInterrupt(f'signal {signum}')
    old_handlers={s:signal.signal(s,terminate) for s in [signal.SIGTERM,signal.SIGINT]}
    try:
        if args.architecture=='capx':rc=run_capx(cfg,root,args.resume)
        else:
            path=root/'aspire-manifest.yaml';path.write_text(yaml.safe_dump(aspire_manifest(cfg),sort_keys=False))
            cmd=[sys.executable,str(ROOT/'scripts/run_aspire_wave_campaign.py'),str(path),'--experiment-root',str(root/'aspire'),'--service-config',str(ROOT/cfg['services']['config'])]
            if args.resume:cmd.append('--resume')
            with (root/'controller.log').open('a') as log:
                child=subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                rc=child.wait()
        record.update(status='complete' if rc==0 else 'failed',returncode=rc)
        return rc
    except BaseException as exc:
        record.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error=str(exc));raise
    finally:
        if child and child.poll() is None:
            os.killpg(child.pid,signal.SIGTERM)
            try:child.wait(timeout=30)
            except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
        server.shutdown();server.server_close();thread.join(timeout=5)
        record['finished_at']=time.time();(root/'run.json').write_text(json.dumps(record,indent=2))
        for s,h in old_handlers.items():signal.signal(s,h)
        os.environ.clear();os.environ.update(previous)
        lock.close()


if __name__=='__main__':raise SystemExit(main())

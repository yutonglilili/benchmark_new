#!/usr/bin/env python3
"""Run the formal privileged Ours loops from an immutable finalized Fix snapshot."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def freeze_method(output, *, repair_reason=None):
    """Freeze normally; explicit stopped-run debugging repairs preserve history."""
    snapshot = output/'runtime/policies/ours'
    manifest = output/'runtime/source_manifest.json'
    if manifest.exists():
        hashes = json.loads(manifest.read_text())
        for name, expected in hashes.items():
            if hashlib.sha256((snapshot/name).read_bytes()).hexdigest() != expected:
                raise ValueError('runtime snapshot changed: '+name)
        if repair_reason:
            repair_method(output, snapshot, manifest, hashes, repair_reason)
        return snapshot
    if repair_reason:
        raise ValueError('runtime repair requires an existing frozen experiment')
    hashes = {}
    for source in sorted((ROOT/'policies/ours').rglob('*')):
        # The frozen policy includes authored data assets as well as code.
        # In particular, L3 human-policy rules are JSON and must be available
        # inside the immutable runtime snapshot used by worker processes.
        if not source.is_file() or source.suffix not in {'.py', '.md', '.yaml', '.json'}: continue
        relative = source.relative_to(ROOT/'policies/ours')
        target = snapshot/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target); target.chmod(0o444)
        hashes[str(relative)] = hashlib.sha256(target.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(hashes, indent=2)+'\n'); manifest.chmod(0o444)
    return snapshot


def repair_method(output, snapshot, manifest, before, reason):
    """Update framework bytes only, with rollback and immutable before images.

    Completed tasks, generated packages, model journals, budgets and simulator
    results remain untouched. Their old method versions stay in run history.
    """
    if not reason.strip():
        raise ValueError('runtime repair needs a concrete reason')
    record = json.loads((output/'run.json').read_text())
    try:
        fields = Path(f'/proc/{record["pid"]}/stat').read_text().rpartition(') ')[2].split()
        if fields[0] != 'Z' and fields[19] == str(record['process_start_ticks']):
            raise RuntimeError('stop the owning run before repairing its runtime')
    except FileNotFoundError:
        pass
    for proc in Path('/proc').glob('[0-9]*'):
        if int(proc.name) == os.getpid():
            continue
        try:
            args = (proc/'cmdline').read_bytes().split(b'\0')
        except (OSError, ProcessLookupError):
            continue
        if str(snapshot).encode() in args:
            raise RuntimeError('frozen runtime still has a live worker: '+proc.name)
    sources = {str(p.relative_to(ROOT/'policies/ours')):p
               for p in (ROOT/'policies/ours').rglob('*')
               if p.is_file() and p.suffix in {'.py', '.md', '.yaml', '.json'}}
    source_bytes = {name:p.read_bytes() for name,p in sources.items()}
    after = {name:hashlib.sha256(data).hexdigest() for name,data in source_bytes.items()}
    changes = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    if not changes:
        return
    history = output/'runtime/repairs'/str(time.time_ns())
    history.mkdir(parents=True)
    info = {'status':'prepared','reason':reason,'created_at':time.time(),
            'changed_files':changes,'before':before,'after':after,
            'completed_tasks_replayed':False,'model_or_search_budgets_reset':False}
    def save():
        (history/'repair.json').write_text(json.dumps(info,indent=2)+'\n')
    save()
    for name in changes:
        if name in before:
            backup=history/'before'/name
            backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(snapshot/name,backup)
            backup.chmod(0o444)
    def replace_bytes(path, data):
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name(path.name+'.repair-tmp')
        temporary.write_bytes(data);temporary.chmod(0o444);temporary.replace(path)
    try:
        for name in changes:
            if name in after:
                replace_bytes(snapshot/name,source_bytes[name])
            else:
                (snapshot/name).unlink()
        replace_bytes(manifest,(json.dumps(after,indent=2)+'\n').encode())
    except BaseException:
        for name in changes:
            if name in before:
                replace_bytes(snapshot/name,(history/'before'/name).read_bytes())
            else:
                (snapshot/name).unlink(missing_ok=True)
        replace_bytes(manifest,(json.dumps(before,indent=2)+'\n').encode())
        info['status']='rolled_back';save();raise
    info.update(status='applied',applied_at=time.time());save()


def check_models(config):
    def probe(base):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(base.rstrip('/')+'/models', timeout=10) as response:
            names = {m['id'] for m in json.load(response)['data']}
        if config['model']['name'] not in names:
            raise ValueError('Qwen endpoint does not serve requested model: '+base)
        return {'url':base,'model':config['model']['name'],'status':'ok'}
    with ThreadPoolExecutor(max_workers=len(config['model']['endpoints'])) as pool:
        return list(pool.map(probe, config['model']['endpoints']))


def check_gpus(config):
    """Allow shared GPUs with four-worker memory headroom; record their load.

    Utilization is a selection signal, not an admission threshold: the user
    chooses the relatively least-loaded devices, including shared devices.
    """
    selected = {g for group in config['runtime']['gpu_groups'] for g in group}
    samples = []
    for i in range(3):
        output = subprocess.check_output(['nvidia-smi',
            '--query-gpu=index,utilization.gpu,memory.free','--format=csv,noheader,nounits'], text=True)
        rows = [{'gpu':int(g), 'utilization':int(u), 'memory_free_mib':int(m)}
                for line in output.splitlines() for g,u,m in [line.split(',')] if int(g) in selected]
        if len(rows) != len(selected): raise ValueError('configured GPU is absent')
        samples.append(rows)
        if i < 2: time.sleep(2)
    insufficient = sorted({r['gpu'] for sample in samples for r in sample
                           if r['memory_free_mib'] < 32768})
    if insufficient:
        raise RuntimeError(f'configured GPUs lack four-worker memory headroom: {insufficient}')
    return samples


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tasks', nargs='+')
    parser.add_argument('--gpus', nargs='+', type=int)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--stability-only', action='store_true',
                        help='Validate a representative single-skill subset through the same full pipeline; not an effect experiment')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--concurrent-with', type=Path,
                        help='Run concurrently with an active experiment owner; GPU groups must be disjoint.')
    parser.add_argument('--allow-shared-model-endpoints', action='store_true',
                        help='Allow the concurrent run to use the same Qwen endpoints as its owner.')
    parser.add_argument('--repair-runtime', metavar='REASON',
                        help='With --resume only: repair a stopped debugging run in place; preserve completed work and budgets')
    args = parser.parse_args(argv)
    if args.repair_runtime and (not args.resume or args.prepare_only):
        parser.error('--repair-runtime requires --resume and an existing stopped run')
    from robolab.benchmark.storage import output_path, prepare_storage
    output = output_path(args.output)
    if (output/'run.json').exists():
        previous = json.loads((output/'run.json').read_text())
        if (previous.get('architecture') != 'ours'
                or previous.get('experiment_mode') != 'fix_continuation24_privileged'):
            parser.error('ASPIRE and Ours are independent experiments; use a separate Ours Fix-continuation output directory')
        if not args.resume and not args.prepare_only:
            parser.error('use --resume for an existing Ours experiment')
    output.mkdir(parents=True, exist_ok=True)
    snapshot = freeze_method(output, repair_reason=args.repair_runtime)
    import policies.ours
    policies.ours.__path__ = [str(snapshot)]
    from robolab.benchmark.aspire_execution import digest, write_json, _close_resident_executors
    from robolab.benchmark.cuda_mps import MpsPool
    from robolab.benchmark.harness_model_pool import ModelPools, make_server
    from robolab.benchmark.unified import resolve, environment, physical_gpu_ids
    from policies.ours.artifacts import read_json
    from policies.ours.fix_continuation import MODE, prepare_fix, FixContinuationCampaign, completed_fix_selection
    from policies.ours.simulation import OursTrialExecutor
    from scripts.benchmark import benchmark_lease, check, process_start_ticks
    # The benchmark catalog is the sole task-ID authority.  Fix snapshots
    # may contain historical source names, so select the current numbered
    # IDs whose explicit source_task_id maps to that snapshot.
    config_doc = yaml.safe_load(args.config.read_text())
    catalog = yaml.safe_load((ROOT / config_doc['tasks']).read_text())
    selection = completed_fix_selection(args.source, catalog['tasks'], args.tasks)
    tasks = selection['eligible_task_ids']
    write_json(output/'fix-task-selection.json', selection)
    cfg = resolve(args.config, 'ours', tasks=tasks,
                  gpus=[[g] for g in args.gpus] if args.gpus else None)
    if (cfg['ours']['inner_mode'] != 'privileged' or cfg['runtime']['workers_per_task'] != 4
            or any(len(g)!=1 for g in cfg['runtime']['gpu_groups'])):
        parser.error('requires privileged inner loop and four workers on each individual GPU')
    if any(t['tier'] != 'single_skill' for t in cfg['selected_tasks']):
        parser.error('requires single-skill tasks')
    run_scope = ('framework_stability' if args.stability_only else
                 'full24_effects' if len(tasks) == 24 else 'partial_completed_fix_effects')
    # Record the actual number of GPU groups used by this invocation.  Full
    # 24-task runs are intentionally allowed to use the four node1 cards
    # selected in the experiment config; a hard-coded six here misreported
    # otherwise valid four-card runs.
    requested_gpu_count = len(cfg['runtime']['gpu_groups'])
    imports = prepare_fix(args.source, output, cfg)
    write_json(output/'preparation.json', {'status':'prepared','task_ids':tasks,'runtime_snapshot':str(snapshot),
        'gpu_groups':cfg['runtime']['gpu_groups'],'workers_per_task':4,
        'requested_gpu_count':requested_gpu_count,'configured_gpu_count':len(cfg['runtime']['gpu_groups']),
        'run_scope':run_scope,'imported_file_count':len(imports['files']), 'skill_library_updates_required':True})
    if args.prepare_only:
        print(json.dumps({'status':'prepared','tasks':len(tasks),'output':str(output)})); return 0
    if (output/'run.json').exists() and not args.resume: parser.error('use --resume for existing run')
    if Path(sys.executable).resolve() != Path(cfg['deployment']['python']).resolve():
        parser.error('use deployment.python')
    with benchmark_lease(cfg, args.concurrent_with,
                         allow_shared_model_endpoints=args.allow_shared_model_endpoints):
        write_json(output/'service_preflight.json', {'gpus':check_gpus(cfg),
            'perception':check(cfg),'qwen':check_models(cfg)})
        write_json(output/'resolved.json', cfg)
        started = time.time()
        if (output/'run.json').exists():
            previous = read_json(output/'run.json')
            write_json(output/'invocations'/(str(previous['pid'])+'.json'), previous)
        record = {'architecture':'ours','experiment_mode':MODE,'status':'running','pid':os.getpid(),
            'process_start_ticks':process_start_ticks(os.getpid()),'started_at':started,'task_ids':tasks,
            'gpu_groups':cfg['runtime']['gpu_groups'],'workers_per_task':4,'requested_gpu_count':requested_gpu_count,
            'run_scope':run_scope,
            'source_sha256':cfg['source_sha256'] | {str(Path(__file__).relative_to(ROOT)):digest(Path(__file__))},
            'runtime_snapshot':str(snapshot),'runtime_sha256':read_json(output/'runtime/source_manifest.json'),
            'native_resource_settings':{'extension_file_watchers':False},
            'calibration_independent':False}
        if list((output/'runtime/repairs').glob('*/repair.json')):
            record['debug_runtime_repairs'] = [str(p.relative_to(output)) for p in
                sorted((output/'runtime/repairs').glob('*/repair.json'))]
            record['result_scope'] = 'debugging continuation with recorded framework repairs; not one fixed-version effect experiment'
        write_json(output/'run.json', record)
        try:
            with ExitStack() as cleanup:
                previous_env = dict(os.environ)
                cleanup.callback(os.environ.update, previous_env); cleanup.callback(os.environ.clear)
                import tempfile
                cleanup.callback(setattr, tempfile, 'tempdir', tempfile.tempdir)
                os.environ.update(prepare_storage(environment(cfg, output)))
                listener = output/'model-pool-listener.json'
                pool_port = read_json(listener)['port'] if args.resume and listener.exists() else 0
                server = make_server(ModelPools({'benchmark':[{'base_url':u,'model':cfg['model']['name']}
                    for u in cfg['model']['endpoints']]}, cfg['model']['max_inflight_per_backend']),
                    pool_port, output/'model-pool-events.jsonl')
                cleanup.callback(server.server_close)
                thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
                cleanup.callback(thread.join, timeout=5); cleanup.callback(server.shutdown)
                os.environ['DSH_MODEL_POOL_URL'] = f'http://127.0.0.1:{server.server_address[1]}'
                write_json(output/'model-pool-listener.json', {'port':server.server_address[1]})
                mps = MpsPool(physical_gpu_ids(cfg['runtime']), output/'mps')
                cleanup.callback(mps.close); cleanup.callback(_close_resident_executors)
                os.environ.update(mps.environment(dict(os.environ)))
                campaign = FixContinuationCampaign(cfg, output/'ours', imports=imports, experiment_root=output,
                    executor_type=partial(OursTrialExecutor, source_snapshot=snapshot),
                    revalidate_failed_submissions=bool(args.repair_runtime))
                def stop(signum, frame):
                    campaign.cancel(); raise KeyboardInterrupt(f'signal {signum}')
                for sig in (signal.SIGINT, signal.SIGTERM):
                    cleanup.callback(signal.signal, sig, signal.signal(sig, stop))
                rc = campaign.run()
            record.update(status='complete' if rc==0 else 'failed', returncode=rc)
            return rc
        except BaseException as exc:
            record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed', error=str(exc))
            raise
        finally:
            record['finished_at'] = time.time(); record['wall_seconds'] = record['finished_at']-started
            write_json(output/'run.json', record)


if __name__ == '__main__':
    raise SystemExit(main())

"""Paired 8-seed CAP-X capacity run: one simulator GPU and 1 vs 2 Qwen replicas."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODEL = 'Qwen3.8-27B-FP8'


def get(url, raw=False):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=10) as r:
        text = r.read().decode()
        return text if raw else json.loads(text) if text else {'http_ok': True}


def atomic(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(path)


def metrics(root, label, groups):
    values = {e: get(e.removesuffix('/v1') + '/metrics', raw=True)
              for g in groups for e in g['endpoints']}
    atomic(root / f'vllm_{label}.json', {'time': time.time(), 'endpoints': values})
    return values


def run_group(a, plan):
    group = next(g for g in plan['groups'] if g['name'] == a.group)
    folder = a.output / a.group
    task = plan['tasks'][0]
    os.environ.update(group['environment'])
    if a.seed is not None:
        from scripts import run_capx_qwen_pilot_parallel as pilot
        os.environ['CAPX_HARNESS_ROOT'] = str(folder / 'harness' / f'seed_{a.seed}')
        os.environ['CAPX_CODE_TIMING_ROOT'] = str(folder / 'timing' / f'seed_{a.seed}')
        def stop(sig, _):
            pilot._terminate_active_processes()
            raise SystemExit(128 + sig)
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        out = folder / 'results' / task['task_id'] / f'seed_{a.seed}'
        job = (task['task_id'], task['task_file'], task['seed_file'], a.seed, out)
        start = time.time()
        atomic(folder / f'seed_{a.seed}_start.json', dict(time=start, pid=os.getpid()))
        rc = pilot._run_job(MODEL, job, group['gpus'][0], group['endpoints'][0], MODEL,
                            'configs/agent_tools/services_local_models.yaml', [], False)
        row = dict(task=task['task_id'], seed=a.seed, returncode=rc, started=start,
                   ended=time.time(), seconds=time.time()-start, gpu=group['gpus'][0])
        atomic(folder / f'slot_{a.seed}.json', [row])
        return rc
    started = time.time()
    def slot(seed):
        command = [sys.executable, str(Path(__file__).resolve()), '--output', str(a.output),
                   '--group', a.group, '--seed', str(seed)]
        with (folder / f'seed_{seed}_launcher.log').open('w') as log:
            child = subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            atomic(folder / f'seed_{seed}_process.json', dict(pid=child.pid, command=command))
            rc = child.wait()
        path = folder / f'slot_{seed}.json'
        return json.loads(path.read_text())[0] if path.exists() else dict(seed=seed, returncode=rc, missing_slot=True)
    rows = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for future in as_completed([executor.submit(slot, seed) for seed in plan['seeds']]):
            rows.append(future.result())
            atomic(folder / 'results.json', rows)
    metrics(folder, 'final', [group])
    atomic(folder / 'completion.json', dict(started=started, ended=time.time(),
                                          seconds=time.time()-started, jobs=len(rows)))
    return int(any(row['returncode'] for row in rows))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--group', choices=['qwen_1', 'qwen_2'])
    p.add_argument('--seed', type=int)
    p.add_argument('--launch', action='store_true')
    a = p.parse_args(); a.output = a.output.resolve()
    if a.group:
        return run_group(a, json.loads((a.output / 'plan.json').read_text()))
    assert socket.gethostname() == 'node1'
    old = json.loads((ROOT / 'outputs/capx_matched_ab_20260923_run01/plan.json').read_text())
    task = next(t for t in old['tasks'] if t['task_id'] == 'task_21_open_drawerA1')
    a.output.mkdir(parents=True, exist_ok=False)
    groups=[]; pools={}
    for name, gpu, ports in [('qwen_1', 2, [18002]), ('qwen_2', 0, [18003, 18004])]:
        folder=a.output/name; folder.mkdir()
        env=dict(old['groups'][0]['environment'])
        env.update(CAPX_HARNESS_ROOT=str(folder/'harness'), DSH_MODEL_POOL_NAME=name,
                   DSH_MODEL_POOL_URL='http://127.0.0.1:18888')
        endpoints=[f'http://127.0.0.1:{port}/v1' for port in ports]
        groups.append(dict(name=name,budget=8192,gpus=[gpu],endpoints=endpoints,environment=env))
        pools[name]=[dict(base_url=e,model=MODEL) for e in endpoints]
    plan=dict(groups=groups,tasks=[task],seeds=list(range(9,17)),workers_per_gpu=8,
              request_limit_per_backend=8,created=time.time(),host=socket.gethostname(),
              independent_variable='Qwen replica count (1 vs 2); same medium8192 and seed set',
              timing='env.step wall time per code; Harness pool queue per request; vLLM histogram deltas for server queue/inference/prefill/decode')
    atomic(a.output/'plan.json',plan)
    atomic(a.output/'pools.json',dict(pools=pools,max_inflight_per_backend=8))
    sources=['scripts/run_capx_seed_capacity.py','policies/cap-x/capx/envs/trial.py',
             'policies/cap-x/capx/envs/runner.py','robolab/benchmark/capx_execution_timing.py',
             'robolab/benchmark/harness_completion.py','robolab/benchmark/deepseek_harness_agent.py',
             'robolab/benchmark/harness_transport.mjs','robolab/benchmark/harness_runtime.mjs']
    atomic(a.output/'code_hashes.json',{s:hashlib.sha256((ROOT/s).read_bytes()).hexdigest() for s in sources})
    if not a.launch:
        print(a.output/'plan.json'); return 0
    raw=subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.free,utilization.gpu','--format=csv,noheader,nounits'],text=True)
    devices={int(v[0]):(int(v[1]),int(v[2])) for l in raw.splitlines() if (v:=l.split(','))}
    assert all(devices[g['gpus'][0]][0]>=76000 and devices[g['gpus'][0]][1]<10 for g in groups),devices
    with socket.socket() as sock: sock.bind(('127.0.0.1',18888))
    health={str(port):get(f'http://127.0.0.1:{port}/health') for port in [8114,8115,8123]}
    for g in groups:
        for e in g['endpoints']:
            health[e]=get(e+'/models')
            assert any(m['id']==MODEL and m.get('max_model_len')==131072 for m in health[e]['data'])
    baseline=metrics(a.output,'baseline',groups)
    for text in baseline.values():
        for line in text.splitlines():
            if line.startswith(('vllm:num_requests_running{','vllm:num_requests_waiting{')):
                assert float(line.rsplit(' ',1)[1])==0,line
    atomic(a.output/'preflight.json',dict(time=time.time(),gpu=raw,health=health))
    env={k:v for k,v in os.environ.items() if not k.startswith(('DSH_','HARNESS_','CAPX_','ASPIRE_')) and k.lower() not in ('http_proxy','https_proxy','all_proxy')}
    commands=[('pool',[sys.executable,'-m','robolab.benchmark.harness_model_pool','--config',str(a.output/'pools.json'),'--port','18888','--events',str(a.output/'pool.events.jsonl')])]
    commands += [(g['name'],[sys.executable,str(Path(__file__).resolve()),'--output',str(a.output),'--group',g['name']]) for g in groups]
    launches=[]
    for name,command in commands:
        with (a.output/f'{name}.log').open('w') as log:
            child=subprocess.Popen(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        launches.append(dict(name=name,pid=child.pid,command=command));atomic(a.output/'launches.json',launches)
        if name=='pool':
            for _ in range(50):
                assert child.poll() is None,'Pool exited'
                try:
                    assert set(get('http://127.0.0.1:18888/health')['pools'])==set(pools)
                    break
                except OSError: time.sleep(.2)
            else:raise RuntimeError('Pool startup deadline')
    print(json.dumps(launches,indent=2))
    return 0

if __name__=='__main__':
    raise SystemExit(main())

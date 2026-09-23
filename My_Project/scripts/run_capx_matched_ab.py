"""Matched Qwen/Harness CAP-X comparison, four fixed simulator slots per GPU."""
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

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TASK_IDS = ['task_01_banana_plate', 'task_16_bowl_basket',
            'task_21_open_drawerA1', 'task_26_close_drawerA1',
            'task_31_open_doorA1', 'task_25_open_airfryerA',
            'task_41_nav2_microwave', 'task_42_nav2_apple']


def get(url):
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else {'http_ok': True}


def group_run(a):
    from scripts import run_capx_qwen_pilot_parallel as pilot
    plan = json.loads((a.output / 'plan.json').read_text())
    group = next(g for g in plan['groups'] if g['budget'] == a.group)
    folder = a.output / group['name']
    os.environ.update(group['environment'])
    def stop(sig, _):
        pilot._terminate_active_processes()
        raise SystemExit(128 + sig)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    def slot(index, task):
        results = []
        for seed in plan['seeds']:
            out = folder / 'results' / task['task_id'] / f'seed_{seed}'
            job = (task['task_id'], task['task_file'], task['seed_file'], seed, out)
            started = time.time()
            rc = pilot._run_job('Qwen3.8-27B-FP8', job, group['gpus'][index // 4],
                group['endpoints'][0], 'Qwen3.8-27B-FP8',
                'configs/agent_tools/services_local_models.yaml', [], False)
            row = dict(task=task['task_id'], seed=seed, returncode=rc,
                       seconds=time.time()-started, gpu=group['gpus'][index // 4])
            results.append(row)
            (folder / f'slot_{index}.json').write_text(json.dumps(results, indent=2))
            if rc:
                break  # Preserve infrastructure failures; never silently retry.
        return results
    rows = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for future in as_completed([executor.submit(slot, i, t) for i, t in enumerate(plan['tasks'])]):
            rows.extend(future.result())
            (folder / 'results.json').write_text(json.dumps(rows, indent=2))
    return int(any(r['returncode'] for r in rows))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--gpus', nargs=4, type=int, default=[0, 1, 5, 6])
    p.add_argument('--seeds', nargs='+', type=int, default=[9])
    p.add_argument('--pool-port', type=int, default=18887)
    p.add_argument('--launch', action='store_true')
    p.add_argument('--group', type=int, choices=[8192, 6144])
    a = p.parse_args()
    a.output = a.output.resolve()
    if a.group:
        return group_run(a)
    if len(set(a.gpus)) != 4 or not set(a.seeds) <= set(range(9, 17)):
        raise ValueError('Four distinct GPUs and held-out seeds 9–16 required')
    a.output.mkdir(parents=True, exist_ok=False)
    catalog = yaml.safe_load((ROOT / 'campaigns/archive/20260923/capx_single_skill_24_final.yaml').read_text())
    lookup = {t['task_id']: t for t in catalog['tasks']}
    tasks = [lookup[t] for t in TASK_IDS]
    for task in tasks:
        for key in ('task_file', 'scene_usd', 'seed_file'):
            if not (ROOT / task[key]).is_file():
                raise FileNotFoundError(task[key])
    pools, groups = {}, []
    for i, budget in enumerate([8192, 6144]):
        name = f'medium_{budget}'
        folder = a.output / name
        folder.mkdir()
        endpoints = [f'http://127.0.0.1:{port}/v1' for port in range(18002+i*3, 18005+i*3)]
        pools[name] = [dict(base_url=e, model='Qwen3.8-27B-FP8') for e in endpoints]
        env = dict(PATH='/home/lyt/.nvm/versions/node/v22.23.2/bin:' + os.environ.get('PATH', ''),
            ASPIRE_DSH_BIN='/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
            CAPX_AGENT_PROVIDER='deepseek_harness', CAPX_HARNESS_ROOT=str(folder / 'harness'),
            CAPX_HARNESS_TEMPERATURE='1.0',
            DSH_MODEL_POOL_URL=f'http://127.0.0.1:{a.pool_port}', DSH_MODEL_POOL_NAME=name,
            DSH_QWEN_THINKING_BUDGET=str(budget), CAPX_QWEN_THINKING_BUDGET=str(budget),
            CAPX_QWEN_REASONING_EFFORT='medium', CAPX_QWEN_ENABLE_THINKING='true',
            DSH_REQUEST_TIMEOUT_SECONDS='400', CAPX_QWEN_REQUEST_TIMEOUT_SECONDS='400',
            CAPX_HARNESS_SYNTHESIS_TIMEOUT_SECONDS='400', QWEN_MAX_TOKENS='20480',
            CAPX_TRIAL_TIMEOUT_SECONDS='1500', CAPX_MAX_TRIAL_ATTEMPTS='3',
            SAM3_BASE_URL='http://127.0.0.1:8114', CONTACT_GRASPNET_BASE_URL='http://127.0.0.1:8115',
            MOLMO_BASE_URL='http://127.0.0.1:8123/v1', PYTHONUNBUFFERED='1', ROBOLAB_ENV_LOADED='1')
        groups.append(dict(name=name, budget=budget, gpus=a.gpus[i*2:i*2+2],
                           endpoints=endpoints, environment=env))
    plan = dict(groups=groups, tasks=tasks, seeds=a.seeds, workers_per_gpu=4,
                request_limit_per_backend=8, created=time.time(), host=socket.gethostname(),
                temperature_note='Explicit 1.0 for candidates and synthesis to match Aspire serving defaults')
    (a.output / 'plan.json').write_text(json.dumps(plan, indent=2))
    (a.output / 'pools.json').write_text(json.dumps(dict(pools=pools, max_inflight_per_backend=8), indent=2))
    sources = [Path(__file__), ROOT / 'robolab/benchmark/harness_completion.py',
               ROOT / 'robolab/benchmark/deepseek_harness_agent.py',
               ROOT / 'robolab/benchmark/harness_transport.mjs', ROOT / 'robolab/benchmark/harness_runtime.mjs']
    (a.output / 'code_hashes.json').write_text(json.dumps({str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sources}, indent=2))
    if not a.launch:
        print(a.output / 'plan.json')
        return 0
    if socket.gethostname() != 'node1':
        raise RuntimeError('This launch is node1-only')
    raw = subprocess.check_output(['nvidia-smi', '--query-gpu=index,memory.free', '--format=csv,noheader,nounits'], text=True)
    free = {int(line.split(',')[0]): int(line.split(',')[1]) for line in raw.splitlines()}
    if any(free.get(g, 0) < 4*8704+16384 for g in a.gpus):
        raise RuntimeError('Insufficient memory including 16 GiB headroom for existing Aspire workers')
    health = {str(port): get(f'http://127.0.0.1:{port}/health') for port in [8114, 8115, 8123]}
    for group in groups:
        for endpoint in group['endpoints']:
            data = get(endpoint + '/models')
            assert any(m['id'] == 'Qwen3.8-27B-FP8' and m.get('max_model_len') == 131072 for m in data['data'])
            health[endpoint] = data
    (a.output / 'preflight.json').write_text(json.dumps(dict(free_mib=free, services=health), indent=2))
    env = {k:v for k,v in os.environ.items() if not k.startswith(('DSH_', 'HARNESS_', 'CAPX_', 'ASPIRE_'))
           and k.lower() not in ('http_proxy', 'https_proxy', 'all_proxy')}
    records = []
    commands = [('pool', [sys.executable, '-m', 'robolab.benchmark.harness_model_pool',
        '--config', str(a.output / 'pools.json'), '--port', str(a.pool_port), '--events', str(a.output / 'pool.events.jsonl')])]
    commands += [(g['name'], [sys.executable, str(Path(__file__).resolve()), '--output', str(a.output), '--group', str(g['budget'])]) for g in groups]
    for name, command in commands:
        with (a.output / f'{name}.log').open('w') as log:
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        records.append(dict(name=name, pid=child.pid, command=command))
        (a.output / 'launches.json').write_text(json.dumps(records, indent=2))
        if name == 'pool':
            for _ in range(30):
                if child.poll() is not None:
                    raise RuntimeError('Pool failed to start')
                try:
                    actual = get(f'http://127.0.0.1:{a.pool_port}/health')
                    if set(actual['pools']) != set(pools):
                        raise RuntimeError('Wrong pool on selected port')
                    break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.2)
            else:
                raise RuntimeError('Pool startup deadline exceeded')
    print(json.dumps(records, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

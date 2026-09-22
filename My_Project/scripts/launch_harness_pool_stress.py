"""Real-framework pressure stage with Harness-managed 4/2-backend pools."""
import argparse
import json
import shlex
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def pool_members(count):
    def member(host, port, model):
        return {'base_url': f'http://{host}:{port}/v1', 'model': model}
    return {'aspire': [
        member('172.31.0.119', 8104, 'Qwen3.8-27B-FP8'),
        member('172.31.0.120', 8001, 'Qwen3.8-27B-FP8-gpu6-mm'),
        member('172.31.0.119', 8105, 'Qwen3.8-27B-FP8'),
        member('172.31.0.120', 8003, 'Qwen3.8-27B-FP8-gpu5')][:count],
        'capx': [
        member('172.31.0.119', 8102, 'Qwen3.8-27B-FP8'),
        member('172.31.0.120', 8000, 'Qwen3.8-27B-FP8-gpu3'),
        member('172.31.0.119', 8103, 'Qwen3.8-27B-FP8'),
        member('172.31.0.120', 8002, 'Qwen3.8-27B-FP8-gpu7')][:count]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--models-per-pool', type=int, choices=[2,4], required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--port', type=int, default=18880)
    p.add_argument('--layout', choices=['node4', 'mixed'], default='node4',
                   help='mixed: ASPIRE on node1 GPUs0/1/3/4; CAP-X on node4 GPUs6/7')
    p.add_argument('--architecture', choices=['all', 'aspire', 'capx'], default='all')
    p.add_argument('--prepare-only', action='store_true')
    a = p.parse_args()
    output = a.output.resolve()
    output.relative_to(ROOT / 'outputs')
    output.mkdir(parents=True, exist_ok=False)
    config = {'pools': pool_members(a.models_per_pool), 'max_inflight_per_backend': 32}
    (output / 'pools.json').write_text(json.dumps(config, indent=2))
    groups = [('aspire',2,'task_01_banana_plate'), ('aspire',3,'task_16_bowl_basket'),
              ('aspire',4,'task_41_nav2_microwave'), ('aspire',5,'task_25_open_airfryerA'),
              ('capx',6,'task_01_banana_plate'), ('capx',7,'task_16_bowl_basket')]
    if a.layout == 'mixed':
        groups = [('aspire',0,'task_01_banana_plate'), ('aspire',1,'task_16_bowl_basket'),
                  ('aspire',3,'task_41_nav2_microwave'), ('aspire',4,'task_25_open_airfryerA'),
                  ('capx',6,'task_01_banana_plate'), ('capx',7,'task_16_bowl_basket')]
    if a.architecture != 'all':
        groups = [group for group in groups if group[0] == a.architecture]
    (output / 'plan.json').write_text(json.dumps({'groups': groups, 'workers_per_gpu':8,
        'layout': a.layout, 'aspire_node': 'node1' if a.layout == 'mixed' else 'node4', 'capx_node': 'node4',
        'routing': 'per-request Harness lease; no task-to-backend binding',
        'scope': 'query concurrency/latency/output-integrity pressure test, not final task accuracy'}, indent=2))
    if a.prepare_only:
        print(output)
        return
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for pool in config['pools'].values():
        for backend in pool:
            with opener.open(backend['base_url'] + '/models', timeout=10) as response:
                rows = json.load(response)['data']
            if not any(row['id'] == backend['model'] and row.get('max_model_len') == 131072 for row in rows):
                raise RuntimeError('Backend/model/context preflight failed')
    with (output / 'coordinator.log').open('w') as log:
        child = subprocess.Popen([sys.executable, '-m', 'robolab.benchmark.harness_model_pool',
            '--config', str(output / 'pools.json'), '--port', str(a.port), '--events', str(output / 'routing.events.jsonl')],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (output / 'coordinator.json').write_text(json.dumps({'pid':child.pid,'port':a.port}))
    url = f'http://127.0.0.1:{a.port}'
    for _ in range(50):
        if child.poll() is not None:
            raise RuntimeError('Harness pool coordinator exited')
        try:
            with opener.open(url + '/health', timeout=1) as response:
                if json.load(response).get('status') == 'ok':
                    break
        except OSError:
            time.sleep(0.1)
    else:
        raise RuntimeError('Harness pool coordinator unavailable')
    for architecture, gpu, task in groups:
        node = 'node1' if a.layout == 'mixed' and architecture == 'aspire' else 'node4'
        command = [sys.executable, str(ROOT / 'scripts/run_node4_harness_stage.py'), '--node', node,
            '--architecture',architecture,'--gpu',str(gpu),'--workers','8','--task',task,
            '--endpoint',url+'/v1','--model','Qwen3.8-27B-FP8','--pool-url',url,'--pool-name',architecture,
            '--output',str(output / 'experiments' / f'{architecture}_gpu{gpu}')]
        if node == 'node1':
            command = ['ssh', '-o', 'BatchMode=yes', 'lyt@172.31.0.119', shlex.join(command)]
        subprocess.run(command, check=True)
    print(json.dumps({'output':str(output),'models_per_pool':a.models_per_pool,'coordinator':child.pid}),flush=True)


if __name__ == '__main__':
    main()

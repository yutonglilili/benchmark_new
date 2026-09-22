"""Launch an isolated native Harness stage on a currently free node4 GPU."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_node1_harness_stage import prepare_manifest, TASKS
from robolab.benchmark.campaign_manifest import load_campaign_manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--architecture', choices=['capx', 'aspire'], required=True)
    p.add_argument('--node', choices=['node1', 'node4'], default='node4')
    p.add_argument('--gpu', type=int, choices=range(8), required=True)
    p.add_argument('--workers', type=int, choices=[2, 8], required=True)
    p.add_argument('--task', choices=TASKS + ['task_25_open_airfryerA', 'task_31_open_doorA1'], required=True)
    p.add_argument('--all-three-tasks', action='store_true')
    p.add_argument('--endpoint', required=True)
    p.add_argument('--model', required=True)
    p.add_argument('--pool-url')
    p.add_argument('--pool-name', choices=['aspire', 'capx'])
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if socket.gethostname() != a.node:
        raise RuntimeError('Requested placement does not match current node')
    output = a.output.resolve()
    output.relative_to(ROOT / 'outputs')
    output.mkdir(parents=True, exist_ok=False)
    free = int(subprocess.check_output(['nvidia-smi', '-i', str(a.gpu), '--query-gpu=memory.free', '--format=csv,noheader,nounits'], text=True).strip())
    if free < max(16384, a.workers * 8704):
        raise RuntimeError('Insufficient free GPU memory; will not evict other jobs')
    env = dict(os.environ)
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        env.pop(key, None)
    env.update(ASPIRE_DSH_BIN='/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
        PYTHONUNBUFFERED='1', ROBOLAB_ENV_LOADED='1', QWEN_MAX_TOKENS='20480',
        SAM3_BASE_URL='http://127.0.0.1:8114', CONTACT_GRASPNET_BASE_URL='http://127.0.0.1:8115',
        MOLMO_BASE_URL='http://127.0.0.1:8122/v1')
    ports = [8114, 8115, 8122]
    if a.node == 'node1':
        ports = [18114, 18115, 18122]
        env.update(PATH='/home/lyt/.nvm/versions/node/v22.23.2/bin:' + env.get('PATH', ''),
                   SAM3_BASE_URL='http://127.0.0.1:18114', CONTACT_GRASPNET_BASE_URL='http://127.0.0.1:18115',
                   MOLMO_BASE_URL='http://127.0.0.1:18122/v1')
    if bool(a.pool_url) != bool(a.pool_name):
        raise ValueError('Pool URL and name must be supplied together')
    if a.pool_name:
        if a.pool_name != a.architecture:
            raise ValueError('Architecture cannot use another architecture\'s model pool')
        env.update(DSH_MODEL_POOL_URL=a.pool_url, DSH_MODEL_POOL_NAME=a.pool_name)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for port in ports:
        with opener.open(f'http://127.0.0.1:{port}/health', timeout=10) as response:
            if json.load(response)['status'] != 'ok':
                raise RuntimeError('Perception service unhealthy')
    with opener.open(a.endpoint.rstrip('/') + '/models', timeout=10) as response:
        if a.model not in {m['id'] for m in json.load(response)['data']}:
            raise RuntimeError('Expected model not available')
    if a.architecture == 'aspire':
        path = prepare_manifest(output, a.workers, TASKS if a.all_three_tasks else [a.task])
        manifest = yaml.safe_load(path.read_text())
        manifest['tasks'] = [t for t in manifest['tasks'] if a.all_three_tasks or t['task_id'] == a.task]
        manifest['execution']['gpu_ids'] = [a.gpu]
        manifest['scheduler']['category_order'] = [t['category'] for t in manifest['tasks']]
        manifest['protocol']['model'] = a.model
        path.write_text(yaml.safe_dump(manifest, sort_keys=False))
        load_campaign_manifest(path)
        env.update(ASPIRE_AGENT_PROVIDER='deepseek_harness', ASPIRE_OPENAI_BASE_URL=a.endpoint,
                   ASPIRE_OPENAI_API_KEY='local')
        command = [sys.executable, str(ROOT / 'scripts/run_aspire_campaign.py'), str(path),
                   '--campaign-root', str(output / 'campaign'), '--service-config', str(ROOT / 'configs/agent_tools/services_local_models.yaml')]
    else:
        endpoints, models = [a.endpoint], [a.model]
        if a.workers == 8 and not a.pool_name:
            endpoints = ['http://172.31.0.119:8102/v1', 'http://172.31.0.119:8103/v1',
                         'http://172.31.0.120:8000/v1', 'http://172.31.0.120:8002/v1']
            models = ['Qwen3.8-27B-FP8', 'Qwen3.8-27B-FP8', 'Qwen3.8-27B-FP8-gpu3', 'Qwen3.8-27B-FP8-gpu7']
        env.update(CAPX_AGENT_PROVIDER='deepseek_harness', CAPX_HARNESS_ROOT=str(output / 'harness-requests'),
            CAPX_GPUS=','.join([str(a.gpu)] * len(endpoints)), CAPX_WORKERS_PER_GPU=str(a.workers // len(endpoints)),
            CAPX_QWEN_ENDPOINTS=','.join(endpoints), CAPX_QWEN_SERVED_MODELS=','.join(models),
            CAPX_SEEDS=','.join(map(str, range(9, 9+a.workers))), CAPX_QWEN_ENABLE_THINKING='true',
            CAPX_QWEN_REASONING_EFFORT='medium', CAPX_QWEN_THINKING_BUDGET='16384',
            CAPX_QWEN_REQUEST_TIMEOUT_SECONDS='200', CAPX_TRIAL_TIMEOUT_SECONDS='1500', CAPX_MAX_TRIAL_ATTEMPTS='3')
        env['CAPX_HARNESS_SYNTHESIS_TIMEOUT_SECONDS'] = '400'
        command = [sys.executable, str(ROOT / 'scripts/run_capx_qwen_pilot_parallel.py'),
            '--models', 'Qwen3.8-27B-FP8', '--output-root', str(output / 'results'), '--tasks', *(TASKS if a.all_three_tasks else [a.task])]
    with (output / 'controller.log').open('w') as log:
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    record = {'node': a.node, 'pid': child.pid, 'architecture': a.architecture, 'gpu': a.gpu,
              'workers': a.workers, 'tasks': TASKS if a.all_three_tasks else [a.task], 'command': command, 'provider': 'deepseek_harness',
              'environment': {k:v for k,v in env.items() if k.startswith(('CAPX_', 'ASPIRE_', 'QWEN_', 'DSH_MODEL_POOL_')) and 'KEY' not in k},
              'scope': 'isolated capacity replica; not a merged unique-task score'}
    (output / 'launch.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record), flush=True)


if __name__ == '__main__':
    main()

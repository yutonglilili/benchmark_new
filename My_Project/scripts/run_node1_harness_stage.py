"""Prepare and launch isolated node1 Harness evaluation stages (1/2/8 slots).

Only deployment, task subset and seed subset differ from the native protocol.
Node4 perception is reached through pre-established loopback SSH forwards.
"""
import argparse
import copy
import hashlib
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
from robolab.benchmark.campaign_manifest import load_campaign_manifest

TASKS = ['task_01_banana_plate', 'task_16_bowl_basket', 'task_41_nav2_microwave']


def prepare_manifest(output, workers, task_ids=None):
    baseline = yaml.safe_load((ROOT / 'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml').read_text())
    catalog = yaml.safe_load((ROOT / 'campaigns/archive/20260923/aspire_qwen_low_5tasks_actual.yaml').read_text())
    manifest = copy.deepcopy(baseline)
    lookup = {task['task_id']: task for task in catalog['tasks']}
    manifest['tasks'] = [copy.deepcopy(lookup[name]) for name in (TASKS if task_ids is None else task_ids)]
    for task in manifest['tasks']:
        task['instances'] = {'development': [1], 'validation': [5],
                             'evaluation': list(range(9, 9 + workers))}
    manifest['execution'].update(gpu_ids=[0], isaac_processes=workers, max_parallel_jobs=1)
    identity = hashlib.sha256(str(output).encode()).hexdigest()[:20]
    manifest['scheduler'].update(agent_workers=1, category_order=[t['category'] for t in manifest['tasks']],
        queue_path=f'outputs/queues/node1-harness-{identity}.db')
    # Route identity is deployment metadata, not an algorithm/budget change.
    manifest['protocol']['model'] = 'Qwen3.8-27B-FP8'
    manifest['protocol'].pop('model_routes', None)
    for key in baseline['protocol'].keys() - {'model', 'model_routes'}:
        assert manifest['protocol'][key] == baseline['protocol'][key]
    assert manifest['experiment'] == baseline['experiment']
    path = output / 'manifest.yaml'
    path.write_text(yaml.safe_dump(manifest, sort_keys=False))
    load_campaign_manifest(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--architecture', choices=['capx', 'aspire'], required=True)
    parser.add_argument('--workers', type=int, choices=[1, 2, 8], required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--launch', action='store_true')
    args = parser.parse_args()
    if socket.gethostname() != 'node1':
        raise RuntimeError('This placement is node1-only')
    output = args.output.resolve()
    output.relative_to(ROOT / 'outputs')
    output.mkdir(parents=True, exist_ok=False)
    gpu = 0 if args.architecture == 'aspire' else 1
    env = dict(os.environ)
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        env.pop(key, None)
    env.update(PATH='/home/lyt/.nvm/versions/node/v22.23.2/bin:' + env.get('PATH', ''),
        PYTHONUNBUFFERED='1', ROBOLAB_ENV_LOADED='1',
        ASPIRE_DSH_BIN='/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
        SAM3_BASE_URL='http://127.0.0.1:8114', CONTACT_GRASPNET_BASE_URL='http://127.0.0.1:8115',
        MOLMO_BASE_URL='http://127.0.0.1:8123/v1', QWEN_MAX_TOKENS='20480')
    if args.architecture == 'aspire':
        manifest = prepare_manifest(output, args.workers)
        env.update(ASPIRE_AGENT_PROVIDER='deepseek_harness', ASPIRE_OPENAI_BASE_URL='http://127.0.0.1:8104/v1',
                   ASPIRE_OPENAI_API_KEY='local')
        command = [sys.executable, str(ROOT / 'scripts/run_aspire_campaign.py'), str(manifest),
            '--campaign-root', str(output / 'campaign'), '--service-config', str(ROOT / 'configs/agent_tools/services_local_models.yaml')]
    else:
        endpoints = ['http://127.0.0.1:8103/v1']
        models = ['Qwen3.8-27B-FP8']
        if args.workers == 8:
            endpoints = ['http://127.0.0.1:8102/v1', 'http://127.0.0.1:8103/v1',
                         'http://172.31.0.120:8000/v1', 'http://172.31.0.120:8002/v1']
            models = ['Qwen3.8-27B-FP8', 'Qwen3.8-27B-FP8', 'Qwen3.8-27B-FP8-gpu3', 'Qwen3.8-27B-FP8-gpu7']
        env.update(CAPX_AGENT_PROVIDER='deepseek_harness', CAPX_HARNESS_ROOT=str(output / 'harness-requests'),
            CAPX_GPUS=','.join(['1'] * len(endpoints)), CAPX_WORKERS_PER_GPU=str(args.workers // len(endpoints)),
            CAPX_QWEN_ENDPOINTS=','.join(endpoints), CAPX_QWEN_SERVED_MODELS=','.join(models),
            CAPX_SEEDS=','.join(map(str, range(9, 9 + args.workers))), CAPX_QWEN_ENABLE_THINKING='true',
            CAPX_QWEN_REASONING_EFFORT='medium', CAPX_QWEN_THINKING_BUDGET='16384',
            CAPX_QWEN_REQUEST_TIMEOUT_SECONDS='200', CAPX_TRIAL_TIMEOUT_SECONDS='1500', CAPX_MAX_TRIAL_ATTEMPTS='3')
        command = [sys.executable, str(ROOT / 'scripts/run_capx_qwen_pilot_parallel.py'),
            '--models', 'Qwen3.8-27B-FP8', '--output-root', str(output / 'results'), '--tasks', *TASKS]
    record = {'architecture': args.architecture, 'workers': args.workers, 'gpu': gpu, 'command': command,
              'provider': 'deepseek_harness', 'environment': {k: v for k, v in env.items()
              if k.startswith(('CAPX_', 'ASPIRE_', 'QWEN_')) and 'KEY' not in k},
              'perception': 'node4 via loopback SSH forwards', 'scope': 'staged diagnostic, not a completed capacity claim'}
    if args.launch:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for port in [8114, 8115, 8123]:
            with opener.open(f'http://127.0.0.1:{port}/health', timeout=10) as response:
                if json.load(response)['status'] != 'ok':
                    raise RuntimeError('Perception tunnel unhealthy')
        free = int(subprocess.check_output(['nvidia-smi', '-i', str(gpu), '--query-gpu=memory.free', '--format=csv,noheader,nounits'], text=True).strip())
        if free < max(16384, args.workers * 8704):
            raise RuntimeError('Insufficient free GPU memory; will not evict other processes')
        with (output / 'controller.log').open('w') as log:
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        record['pid'] = child.pid
    (output / 'launch.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record), flush=True)


if __name__ == '__main__':
    main()

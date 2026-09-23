"""Launch one isolated ASPIRE task with the requested 4/4/8 seed layout.

This is deployment orchestration only.  The native ASPIRE controller, tools,
Fix loop, EvoSearch and phase budgets remain unchanged.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_node1_harness_stage import prepare_manifest


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('--gpu', type=int, choices=range(6), required=True)
    p.add_argument('--task', action='append', dest='tasks', required=True,
                   help='Task id; repeat to run multiple tasks sequentially on this GPU')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--pool-url', required=True)
    a = p.parse_args()
    if subprocess.check_output(['hostname'], text=True).strip() != 'node1':
        raise RuntimeError('This launcher must run on node1')
    out = a.output.resolve()
    out.relative_to(ROOT / 'outputs')
    out.mkdir(parents=True, exist_ok=True)
    if (out / 'manifest.yaml').exists() or (out / 'launch.json').exists():
        raise RuntimeError(f'output already contains a launch: {out}')
    manifest_path = out / 'manifest.yaml'
    # Prepare from the catalog directly so one GPU can host a sequential task
    # group without increasing its Isaac worker count.
    manifest = yaml.safe_load((ROOT / 'campaigns/archive/20260923/aspire_qwen_128k_two_task_diagnostic.yaml').read_text())
    catalog = yaml.safe_load((ROOT / 'campaigns/archive/20260923/aspire_qwen_low_5tasks_actual.yaml').read_text())
    lookup = {task['task_id']: task for task in catalog['tasks']}
    lookup['task_21_open_drawerA1'] = {
        'task_id': 'task_21_open_drawerA1', 'category': 'prismatic',
        'task_file': 'robolab/tasks/single_skill_tasks/task_21_open_drawerA1.py',
        'scene_usd': 'assets/optimized_sinle_skill_tasks_small/Task_21_open_drawerA1/scene.usda',
        'seed_file': 'assets/optimized_sinle_skill_tasks_small/Task_21_open_drawerA1/seeds/manifest.json',
    }
    manifest['tasks'] = []
    for task_id in a.tasks:
        task = json.loads(json.dumps(lookup[task_id]))
        task['instances'] = {
            'development': [1, 2, 3, 4],
            'validation': [5, 6, 7, 8],
            'evaluation': list(range(9, 17)),
        }
        manifest['tasks'].append(task)
    manifest['execution'].update(gpu_ids=[a.gpu], isaac_processes=4, max_parallel_jobs=1)
    manifest['scheduler']['category_order'] = [task['category'] for task in manifest['tasks']]
    manifest['scheduler']['agent_workers'] = 1
    manifest['scheduler']['queue_path'] = (
        f'outputs/queues/aspire-{out.name}-gpu{a.gpu}.db'
    )
    manifest['protocol']['model'] = 'Qwen3.8-27B-FP8'
    manifest['protocol'].pop('model_routes', None)
    manifest['execution'].update(gpu_ids=[a.gpu], isaac_processes=4, max_parallel_jobs=1)
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False))
    env = dict(os.environ)
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        env.pop(key, None)
    env.update(
        PATH='/home/lyt/.nvm/versions/node/v22.23.2/bin:' + env.get('PATH', ''),
        PYTHONUNBUFFERED='1', ROBOLAB_ENV_LOADED='1',
        ASPIRE_DSH_BIN='/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh',
        ASPIRE_AGENT_PROVIDER='deepseek_harness',
        # The pool is a lease coordinator, not an OpenAI proxy.  Use one
        # forwarded Qwen endpoint for model discovery; the Harness transport
        # leases every inference request from DSH_MODEL_POOL_URL.
        ASPIRE_OPENAI_BASE_URL='http://127.0.0.1:18000/v1', ASPIRE_OPENAI_API_KEY='local',
        DSH_MODEL_POOL_URL=a.pool_url, DSH_MODEL_POOL_NAME='aspire',
        SAM3_BASE_URL='http://127.0.0.1:8114',
        CONTACT_GRASPNET_BASE_URL='http://127.0.0.1:8115',
        MOLMO_BASE_URL='http://127.0.0.1:8123/v1', QWEN_MAX_TOKENS='20480',
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for port in (8114, 8115, 8123):
        with opener.open(f'http://127.0.0.1:{port}/health', timeout=10) as r:
            if json.load(r).get('status') != 'ok':
                raise RuntimeError(f'perception service unhealthy: {port}')
    free = int(subprocess.check_output([
        'nvidia-smi', '-i', str(a.gpu), '--query-gpu=memory.free',
        '--format=csv,noheader,nounits'], text=True).strip())
    if free < 4 * 8704:
        raise RuntimeError(f'insufficient free GPU memory on GPU{a.gpu}: {free} MiB')
    command = [sys.executable, str(ROOT / 'scripts/run_aspire_campaign.py'), str(manifest_path),
               '--campaign-root', str(out / 'campaign'),
               '--service-config', str(ROOT / 'configs/agent_tools/services_local_models.yaml')]
    with (out / 'controller.log').open('w') as log:
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (out / 'launch.json').write_text(json.dumps({
        'node': 'node1', 'gpu': a.gpu, 'tasks': a.tasks, 'pid': child.pid,
        'workers': 4, 'development_seeds': [1, 2, 3, 4],
        'validation_seeds': [5, 6, 7, 8], 'evaluation_seeds': list(range(9, 17)),
        'provider': 'deepseek_harness', 'pool_url': a.pool_url,
        'scope': 'five-task ASPIRE full native workflow; deployment-only wrapper',
    }, indent=2))
    print(json.dumps({'pid': child.pid, 'tasks': a.tasks, 'gpu': a.gpu}), flush=True)


if __name__ == '__main__':
    main()

"""Launch the user's clean node4 layout: ASPIRE2–5×8, CAP-X6–7×8."""
import json
from pathlib import Path
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'outputs/harness_clean_layout_20260921'


def main():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    endpoints = [
        ('http://172.31.0.119:8102/v1', 'Qwen3.8-27B-FP8'),
        ('http://172.31.0.119:8103/v1', 'Qwen3.8-27B-FP8'),
        ('http://172.31.0.119:8104/v1', 'Qwen3.8-27B-FP8'),
        ('http://172.31.0.119:8105/v1', 'Qwen3.8-27B-FP8'),
        ('http://172.31.0.120:8000/v1', 'Qwen3.8-27B-FP8-gpu3'),
        ('http://172.31.0.120:8001/v1', 'Qwen3.8-27B-FP8-gpu6-mm'),
        ('http://172.31.0.120:8002/v1', 'Qwen3.8-27B-FP8-gpu7'),
        ('http://172.31.0.120:8003/v1', 'Qwen3.8-27B-FP8-gpu5')]
    for endpoint, model in endpoints:
        with opener.open(endpoint + '/models', timeout=10) as response:
            advertised = json.load(response)['data']
        if not any(row['id'] == model and row.get('max_model_len') == 131072 for row in advertised):
            raise RuntimeError(f'Model/context not available: {endpoint}')
    with opener.open('http://127.0.0.1:8123/v1/models', timeout=10) as response:
        if 'allenai/Molmo2-8B' not in {row['id'] for row in json.load(response)['data']}:
            raise RuntimeError('Molmo upstream not ready')
    raw = subprocess.check_output(['nvidia-smi', '--query-gpu=index,memory.free', '--format=csv,noheader,nounits'], text=True)
    free = {int(row.split(',')[0]): int(row.split(',')[1]) for row in raw.splitlines()}
    if any(free[gpu] < 8 * 8704 for gpu in range(2, 8)):
        raise RuntimeError('One or more evaluation GPUs have insufficient memory')
    plan = [('aspire', 2, *endpoints[2]), ('aspire', 3, *endpoints[3]),
            ('aspire', 4, *endpoints[5]), ('aspire', 5, *endpoints[7]),
            ('capx', 6, *endpoints[0]), ('capx', 7, *endpoints[1])]
    (OUTPUT / 'experiments').mkdir(exist_ok=False)
    (OUTPUT / 'layout.json').write_text(json.dumps({'perception': {'molmo': 0, 'sam3': 1, 'graspnet': 1},
        'qwen_endpoints': endpoints, 'groups': plan, 'workers_per_gpu': 8,
        'tasks': ['task_01_banana_plate', 'task_16_bowl_basket', 'task_41_nav2_microwave'],
        'scope': 'capacity replicas, not pooled independent-task accuracy'}, indent=2))
    for arch, gpu, endpoint, model in plan:
        subprocess.run([sys.executable, str(ROOT / 'scripts/run_node4_harness_stage.py'),
            '--architecture', arch, '--gpu', str(gpu), '--workers', '8',
            '--task', 'task_01_banana_plate', '--all-three-tasks', '--endpoint', endpoint,
            '--model', model, '--output', str(OUTPUT / 'experiments' / f'{arch}_gpu{gpu}')], check=True)


if __name__ == '__main__':
    main()

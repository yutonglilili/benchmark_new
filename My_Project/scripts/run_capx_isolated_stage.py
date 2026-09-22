"""Launch the unchanged CAP-X pilot on GPU2, separate from ASPIRE GPU1."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import urllib.request

root = Path(__file__).resolve().parents[1]
output = root / 'outputs/harness_integration/capx_stage3_run01'
if output.exists():
    raise RuntimeError('Refusing to overwrite a previous stage')
free = subprocess.check_output(['nvidia-smi', '-i', '2', '--query-gpu=memory.free', '--format=csv,noheader,nounits'], text=True)
if int(free.strip()) < 16384:
    raise RuntimeError('GPU2 has insufficient free memory; do not evict other jobs')
endpoint = 'http://172.31.0.119:8102/v1'
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open(endpoint + '/models', timeout=10) as response:
    models = json.load(response)
if not any(model['id'] == 'Qwen3.8-27B-FP8' and model.get('max_model_len') == 131072 for model in models['data']):
    raise RuntimeError('Expected model/context unavailable')
env = {key: value for key, value in os.environ.items() if not key.startswith(('CAPX_', 'QWEN_', 'ASPIRE_'))}
env.update(CAPX_GPUS='2', CAPX_WORKERS_PER_GPU='1', CAPX_SEEDS='9',
           CAPX_QWEN_ENDPOINTS=endpoint, CAPX_QWEN_SERVED_MODELS='Qwen3.8-27B-FP8',
           CAPX_QWEN_ENABLE_THINKING='true', CAPX_QWEN_REASONING_EFFORT='medium',
           CAPX_QWEN_THINKING_BUDGET='2048', CAPX_QWEN_REQUEST_TIMEOUT_SECONDS='200',
           CAPX_TRIAL_TIMEOUT_SECONDS='1500', CAPX_MAX_TRIAL_ATTEMPTS='3', QWEN_MAX_TOKENS='20480',
           PYTHONUNBUFFERED='1')
for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
    env.pop(key, None)
command = [sys.executable, str(root / 'scripts/run_capx_qwen_pilot_parallel.py'),
           '--models', 'Qwen3.8-27B-FP8', '--output-root', str(output / 'results'),
           '--tasks', 'task_01_banana_plate', 'task_16_bowl_basket', 'task_41_nav2_microwave']
output.mkdir(parents=True)
with (output / 'controller.log').open('w') as log:
    child = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (output / 'launch.json').write_text(json.dumps({'pid': child.pid, 'command': command,
        'simulator_node': 'node4', 'gpu': 2, 'workers': 1, 'endpoint': endpoint,
        'model_gpu': 'node1 GPU2', 'environment_overrides': {key: value for key, value in env.items() if key.startswith(('CAPX_', 'QWEN_'))},
        'integration': 'native CAP-X model client; no replacement of its code-generation loop',
        'scope': 'three-task one-seed functional stage, not capacity acceptance'}, indent=2))
    def stop(signum, _frame):
        if child.poll() is None:
            os.killpg(child.pid, signum)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(json.dumps({'pid': child.pid, 'output': str(output)}), flush=True)
    rc = child.wait()
(output / 'status.json').write_text(json.dumps({'returncode': rc}))
raise SystemExit(rc)

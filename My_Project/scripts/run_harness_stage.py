#!/usr/bin/env python3
"""Resource-checked, owned launcher for a small Harness ASPIRE campaign."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from robolab.benchmark.campaign_manifest import load_campaign_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--dsh', required=True)
    parser.add_argument('--endpoint', default='http://172.31.0.120:8001/v1')
    parser.add_argument('--preflight-only', action='store_true')
    args = parser.parse_args()
    manifest = load_campaign_manifest(args.manifest)
    if len(manifest.tasks) > 3 or manifest.execution['isaac_processes'] != 1:
        raise ValueError('This stage launcher is limited to three tasks and one simulation slot')
    if not args.preflight_only:
        inventory = subprocess.check_output(['nvidia-smi', '--query-gpu=index,memory.free', '--format=csv,noheader,nounits'], text=True)
        free = {int(row.split(',')[0]): int(row.split(',')[1]) for row in inventory.splitlines()}
        for gpu in manifest.execution['gpu_ids']:
            if free[gpu] < 16384:
                raise RuntimeError(f'GPU {gpu} has insufficient free memory; do not evict other jobs')
    args.output.mkdir(parents=True, exist_ok=False)
    env = {**os.environ, 'ASPIRE_AGENT_PROVIDER': 'deepseek_harness', 'ASPIRE_DSH_BIN': args.dsh,
           'ASPIRE_OPENAI_BASE_URL': args.endpoint, 'ASPIRE_OPENAI_API_KEY': 'local',
           'QWEN_MAX_TOKENS': str(manifest.protocol['max_tokens']), 'PYTHONUNBUFFERED': '1'}
    for key in ['HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','http_proxy','https_proxy','all_proxy']:
        env.pop(key, None)
    command = [sys.executable, str(ROOT / 'scripts/run_aspire_campaign.py'), str(args.manifest.resolve()),
               '--campaign-root', str(args.output.resolve() / 'campaign'),
               '--service-config', str(ROOT / 'configs/agent_tools/services_local_models.yaml')]
    if args.preflight_only:
        command.append('--preflight-only')
    with (args.output / 'controller.log').open('w') as log:
        child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (args.output / 'launch.json').write_text(json.dumps({'pid': child.pid, 'command': command,
            'provider': 'deepseek_harness', 'endpoint': args.endpoint, 'scope': 'stage test, not capacity acceptance'}, indent=2))
        def stop(signum, _frame):
            if child.poll() is None:
                os.killpg(child.pid, signum)
        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)
        print(json.dumps({'pid': child.pid, 'log': str(args.output / 'controller.log')}), flush=True)
        rc = child.wait()
    (args.output / 'status.json').write_text(json.dumps({'returncode': rc}))
    print(json.dumps({'returncode': rc}), flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())

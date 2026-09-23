"""Read-only persistent monitor for the matched CAP-X comparison."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import time
import urllib.request


def snapshot(root):
    launches = json.loads((root / 'launches.json').read_text())
    plan = json.loads((root / 'plan.json').read_text())
    status = {'time': time.time(), 'processes': [], 'groups': {}}
    for entry in launches:
        proc = Path(f"/proc/{entry['pid']}")
        try:
            command = (proc / 'cmdline').read_bytes().replace(b'\0', b' ').decode()
            alive = str(root) in command and (proc / 'stat').read_text().split(') ')[1][0] != 'Z'
        except OSError:
            alive = False
        status['processes'].append({'name': entry['name'], 'pid': entry['pid'], 'alive': alive})
    try:
        url = plan['groups'][0]['environment']['DSH_MODEL_POOL_URL'] + '/metrics'
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=5) as response:
            status['pool'] = json.load(response)
    except Exception as exc:
        status['pool_error'] = str(exc)
    for group in plan['groups']:
        folder = root / group['name']
        rows = []
        for f in folder.glob('slot_*.json'):
            try:
                rows.extend(json.loads(f.read_text()))
            except (OSError, ValueError):
                pass
        results = []
        for f in (folder / 'results').rglob('benchmark_results.json'):
            try:
                results.append({'path': str(f), 'result': json.loads(f.read_text())})
            except (OSError, ValueError):
                pass
        status['groups'][group['name']] = {'finished_jobs': rows, 'benchmark_results': results,
            'harness_requests': len(list((folder / 'harness').glob('capx-*')))}
    status['gpu'] = subprocess.check_output(['nvidia-smi', '--query-gpu=index,memory.used,memory.free,utilization.gpu',
                                             '--format=csv,noheader,nounits'], text=True)
    def backend_metrics(endpoint):
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(endpoint.removesuffix('/v1') + '/metrics', timeout=5) as response:
                lines = response.read().decode().splitlines()
            prefixes = ('vllm:num_requests_running', 'vllm:num_requests_waiting',
                        'vllm:kv_cache_usage_perc', 'vllm:num_preemptions',
                        'vllm:prompt_tokens_total', 'vllm:generation_tokens_total',
                        'vllm:time_to_first_token_seconds_sum', 'vllm:time_to_first_token_seconds_count',
                        'vllm:e2e_request_latency_seconds_sum', 'vllm:e2e_request_latency_seconds_count')
            return endpoint, [line for line in lines if line.startswith(prefixes)]
        except Exception as exc:
            return endpoint, {'error': str(exc)}
    endpoints = [e for group in plan['groups'] for e in group['endpoints']]
    with ThreadPoolExecutor(max_workers=6) as executor:
        status['model_metrics'] = dict(executor.map(backend_metrics, endpoints))
    return status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root', type=Path)
    a = p.parse_args()
    root = a.root.resolve()
    while True:
        status = snapshot(root)
        temporary = root / 'status.tmp.json'
        temporary.write_text(json.dumps(status, indent=2))
        temporary.replace(root / 'status.json')
        with (root / 'monitor.jsonl').open('a') as stream:
            stream.write(json.dumps(status) + '\n')
        if not any(p['alive'] for p in status['processes'] if p['name'] != 'pool'):
            return
        time.sleep(30)


if __name__ == '__main__':
    main()

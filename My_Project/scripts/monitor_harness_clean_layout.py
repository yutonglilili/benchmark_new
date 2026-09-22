"""Read-only monitoring for the active clean node4 Harness experiment."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1] / 'outputs/harness_clean_layout_20260921'


def backend_metrics(backend):
    result = {'base_url': backend['base_url']}
    prefixes = ('vllm:num_requests_running{', 'vllm:num_requests_waiting{',
                'vllm:kv_cache_usage_perc{', 'vllm:num_preemptions_total{')
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(backend['base_url'].removesuffix('/v1') + '/metrics', timeout=5) as response:
            for line in response.read().decode().splitlines():
                if line.startswith(prefixes):
                    result[line.split('{', 1)[0]] = float(line.rsplit(' ', 1)[1])
    except Exception as exc:
        result['monitor_error'] = str(exc)
    return result


def snapshot(root, pool_url=None):
    processes = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            processes.append((int(proc.name), (proc / 'cmdline').read_bytes().decode(errors='replace').replace('\0', ' ')))
        except OSError:
            pass
    report = {'observed_at_utc': datetime.now(timezone.utc).isoformat(), 'groups': {}}
    if pool_url:
        try:
            with build_opener(ProxyHandler({})).open(pool_url.rstrip('/') + '/metrics', timeout=5) as response:
                report['model_pools'] = json.load(response)
            backends = [b for pool in report['model_pools']['pools'].values() for b in pool['backends']]
            with ThreadPoolExecutor(max_workers=8) as executor:
                report['backend_metrics'] = list(executor.map(backend_metrics, backends))
        except Exception as exc:
            report['model_pool_monitor_error'] = str(exc)
    for folder in sorted((root / 'experiments').iterdir()):
        if not folder.is_dir():
            continue
        launch = json.loads((folder / 'launch.json').read_text())
        calls, invocations, stop_reasons = Counter(), Counter(), Counter()
        errors, durations = [], []
        for path in folder.rglob('response.events.jsonl'):
            if '/reasoning/' in str(path):
                continue
            for line in path.read_text().splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get('type') == 'api_call':
                    call = row['call']
                    calls[call.get('status')] += 1
                    durations.append(call.get('seconds', 0))
                message = row.get('event', {}).get('data', {}).get('message', {})
                reason = message.get('source', {}).get('replayState', {}).get('response', {}).get('stopReason')
                if reason:
                    stop_reasons[reason] += 1
        for path in folder.rglob('response.json'):
            if '/reasoning/' in str(path) or '/agent-session-history/' in str(path):
                continue
            try:
                row = json.loads(path.read_text())
            except json.JSONDecodeError:
                continue  # A live writer may not have finished this record yet.
            invocations[row.get('terminal_reason')] += 1
            if row.get('is_error'):
                errors.append({'path': str(path), 'reason': row.get('terminal_reason')})
        matched = [cmd for _, cmd in processes if str(folder) in cmd]
        report['groups'][folder.name] = {'gpu': launch['gpu'], 'configured_workers': launch['workers'],
            'controller_alive': any(pid == launch['pid'] for pid, _ in processes),
            'queue_workers': sum('scripts/isaac_sim_worker.py' in cmd for cmd in matched),
            'capx_isaac_workers': sum('/policies/capx_family/evaluate_lift2.py' in cmd for cmd in matched),
            'api_calls': dict(calls), 'invocations': dict(invocations), 'errors': errors,
            'model_stop_reasons': dict(stop_reasons),
            'longest_query_seconds': max(durations, default=None)}
    report['gpu'] = subprocess.check_output(['nvidia-smi', '--query-gpu=index,memory.used,utilization.gpu', '--format=csv'], text=True)
    output = root / 'monitor'
    output.mkdir(exist_ok=True)
    path = output / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps({'evidence': str(path), **report}, indent=2), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--pool-url')
    parser.add_argument('--interval', type=float, default=0,
                        help='Repeat read-only snapshots until all controllers exit; 0 means once.')
    args = parser.parse_args()
    if args.interval < 0:
        parser.error('--interval must be nonnegative')
    while True:
        report = snapshot(args.root.resolve(), args.pool_url)
        if not args.interval or not any(g['controller_alive'] for g in report['groups'].values()):
            break
        time.sleep(args.interval)


if __name__ == '__main__':
    main()

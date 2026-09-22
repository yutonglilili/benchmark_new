"""Observe ASPIRE processes and completed agent artifacts without changing jobs."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import time


def snapshot(root):
    rows = [s.split(None, 2) for s in subprocess.check_output(
        ['ps', '-eo', 'pid,ppid,args'], text=True).splitlines()[1:]]
    processes = {int(p): (int(parent), cmd) for p, parent, cmd in rows}
    workers = {pid for pid, (_, cmd) in processes.items()
               if len(cmd.split()) > 1 and cmd.split()[1].endswith('/scripts/isaac_sim_worker.py')
               and any(part == str(root) or part.startswith(str(root) + '/')
                       for part in cmd.split())}
    descendants = set(workers)
    while True:
        expanded = descendants | {pid for pid, (parent, _) in processes.items()
                                  if parent in descendants}
        if expanded == descendants:
            break
        descendants = expanded
    residents = [pid for pid, (_, cmd) in processes.items()
                 if pid in descendants and '-m policies.aspire_family.persistent_evaluate' in cmd]
    health = Counter()
    for path in root.glob('runs/group_*/simulation-worker-health*.json'):
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if value.get('pid') in workers:
            state = value.get('status', 'unknown')
            if time.time() - value.get('updated_at', 0) > 30:
                state = 'stale:' + state
            health[state] += 1
    calls = []
    turns = []
    compactions = []
    response_paths = [path for prefix in ('', 'development/')
                      for path in root.glob(
                          f'runs/group_*/tasks/*/{prefix}agent-invocations/*/turn_*/response.json')]
    for path in response_paths:
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        turns.append({'path': str(path.relative_to(root)), 'is_error': data.get('is_error'),
                      'terminal_reason': data.get('terminal_reason'),
                      'duration_ms': data.get('duration_ms')})
        calls.extend(data.get('api_calls') or [])
        compactions.extend(data.get('context_compactions') or [])
    return {'time': time.time(), 'queue_workers_alive': len(workers),
            'resident_processes_alive': len(residents), 'worker_health': dict(health),
            'completed_agent_turns': turns, 'recorded_api_calls': len(calls),
            'api_status_counts': dict(Counter(str(c.get('status')) for c in calls)),
            'max_recorded_api_seconds': max((c.get('duration_ms', 0)/1000 for c in calls), default=0),
            'compaction_event_count': len(compactions),
            'caveat': 'In-flight agent API calls are not yet present in completed response.json files; resident existence is not readiness.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=14400)
    args = parser.parse_args()
    root = args.root.resolve()
    deadline = time.monotonic() + args.seconds
    with (root / 'runtime_samples.jsonl').open('a') as stream:
        while time.monotonic() < deadline:
            data = snapshot(root)
            stream.write(json.dumps(data) + '\n')
            stream.flush()
            (root / 'runtime_latest.json').write_text(json.dumps(data, indent=2))
            print(json.dumps({k: v for k, v in data.items() if k != 'completed_agent_turns'}), flush=True)
            if (root / 'run-status.json').exists() and not data['queue_workers_alive']:
                break
            time.sleep(10)


if __name__ == '__main__':
    main()

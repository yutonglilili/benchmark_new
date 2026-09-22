"""Read-only, provisional audit; task success is not equivalent to API stability."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


def audit(root):
    plan = json.loads((root / 'placement.json').read_text())
    result_file = root / 'results.json'
    finished = {r['worker']: r for r in json.loads(result_file.read_text())} if result_file.exists() else {}
    workers = []
    timings = []
    for item in plan:
        log = root / f"replica_{item['replica']}" / item['task'] / f"seed_{item['seed']}" / 'pilot.log'
        text = log.read_text(errors='replace') if log.exists() else ''
        latencies = [float(v) for v in re.findall(r'Time taken to query model: ([0-9.]+) seconds', text)]
        timings.extend(latencies)
        outcomes = re.findall(r'Task success rate: (\d+)/(\d+)', text)
        # Logs can repeat exceptions in final stderr. Preserve unique messages,
        # never present those repetitions as independent failed model calls.
        errors = sorted(set(re.findall(r'^(?:[\w.]*Error|[\w.]*Exception): [^\n]+', text, re.M)))
        failures = re.findall(r'^\[Single Model Ensemble\].* FAILED: [^\n]+', text, re.M)
        workers.append({
            'worker': item['worker'], 'task': item['task'], 'seed': item['seed'],
            'replica': item['replica'], 'endpoint': item['endpoint'],
            'finished': item['worker'] in finished,
            'returncode': finished.get(item['worker'], {}).get('returncode'),
            'task_success': int(outcomes[-1][0]) if outcomes else None,
            'task_total': int(outcomes[-1][1]) if outcomes else None,
            'completed_queries': len(latencies),
            'max_completed_query_seconds': max(latencies, default=None),
            'candidate_request_failures': failures,
            'trial_timeout_retries': re.findall(r'Trial \d+ timed out \(attempt \d+/\d+\)[^\n]*', text),
            'runtime_error_messages': errors,
            'log': str(log),
        })
    timings.sort()
    return {
        'provisional': len(finished) != len(plan),
        'planned_workers': len(plan), 'finished_workers': len(finished),
        'finished_by_task': dict(Counter(w['task'] for w in workers if w['finished'])),
        'successful_tasks_reported': sum(w['task_success'] or 0 for w in workers),
        'completed_queries': len(timings),
        'completed_query_seconds': {
            'p50': timings[int((len(timings)-1)*.5)] if timings else None,
            'p95': timings[int((len(timings)-1)*.95)] if timings else None,
            'max': max(timings, default=None),
        },
        'candidate_request_failures': sum(len(w['candidate_request_failures']) for w in workers),
        'trial_timeout_retry_events': sum(len(w['trial_timeout_retries']) for w in workers),
        'workers_with_runtime_errors': [w['worker'] for w in workers if w['runtime_error_messages']],
        'caveats': [
            'Completed-query latency excludes failed requests; failures are reported separately.',
            'Returncode zero does not prove task success or absence of intermediate errors.',
            'Runtime exceptions may be generated-code misuse, tool service errors, or intentional failure signals; inspect messages.',
            'This script does not establish all outputs are reasonable or all contexts preserved.',
        ],
        'workers': workers,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.root), indent=2, ensure_ascii=False))

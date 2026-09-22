"""Read saved ASPIRE turns; separate admission failures and development scores.

Completed artifacts only: not an in-flight monitor or a final evaluation score.
"""
import argparse
from collections import Counter
import json
from pathlib import Path


def summarize_turns(turns):
    calls = [c for t in turns for c in t.get('api_calls', [])]
    categories = Counter()
    durations = []
    for call in calls:
        if call.get('status') == 'error':
            error = str(call.get('error', ''))
            category = ('compaction_admission_error' if 'Compaction insufficient:' in error
                        else 'unclassified_request_error')
        else:
            category = str(call.get('status', 'unknown'))
        categories[category] += 1
        durations.append(call.get('duration_ms', 0) / 1000)
    summaries = [c for t in turns for c in t.get('context_compaction_calls', [])]
    summary_durations = [c.get('duration_seconds', 0) for c in summaries]
    return {
        'recorded_request_cycles': len(calls), 'cycle_status': dict(categories),
        'max_request_cycle_seconds': max(durations, default=0),
        'cycles_over_200_seconds': sum(x > 200 for x in durations),
        'summary_requests': len(summaries),
        'max_summary_request_seconds': max(summary_durations, default=0),
        'summary_requests_over_200_seconds': sum(x > 200 for x in summary_durations),
        'compaction_events': dict(Counter(
            e.get('status', 'unknown') for t in turns for e in t.get('context_compactions', []))),
        'max_recorded_input_tokens': max(
            (c.get('usage', {}).get('input_tokens', 0) for c in calls), default=0),
        'terminal_reasons': dict(Counter(t.get('terminal_reason', 'unknown') for t in turns)),
        'caveat': 'Request cycles may include context admission/summary work; summaries are also '
                  'reported separately. Do not sum these durations. In-flight calls are absent.',
    }


def audit(root):
    groups = {}
    for group in sorted((root / 'runs').glob('group_*')):
        paths = sorted(path for prefix in ('', 'development/')
                       for path in group.glob(
                           f'tasks/*/{prefix}agent-invocations/*/turn_*/response.json'))
        result = summarize_turns([json.loads(p.read_text()) for p in paths])
        result['development_attempts'] = []
        for path in sorted(group.glob(
                'tasks/*/development/seed_*/attempts/attempt_*/oracle/run/benchmark_results.json')):
            data = json.loads(path.read_text())
            attempt_root = path.parents[2]
            execution = attempt_root / 'run/result.json'
            source = None
            if execution.is_file():
                source = (json.loads(execution.read_text()).get('provenance', {})
                          .get('inputs', {}).get('code_path'))
            for architecture in data.get('architectures', {}).values():
                for protocol in architecture.get('protocols', {}).values():
                    for task_id, task in protocol.get('tasks', {}).items():
                        result['development_attempts'].append({
                            'task': task_id, 'seed': path.parents[4].name,
                            'attempt': attempt_root.name, 'source_policy': source,
                            'task_successes': task['success_count'],
                            'trials': task['trial_count'],
                            'execution_successes': task.get('execution_success_count'),
                            'artifact': str(path.relative_to(root)),
                        })
        groups[group.name] = result
    return {'root': str(root), 'groups': groups,
            'scope': 'Development attempts include exploration and repeated policy checks. '
                     'They are NOT independent final-evaluation trials or a final success rate.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roots', nargs='+', type=Path)
    args = parser.parse_args()
    print(json.dumps([audit(root.resolve()) for root in args.roots], indent=2))


if __name__ == '__main__':
    main()

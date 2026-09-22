#!/usr/bin/env python3
"""Read-only progress/audit summary; simulation success is not task success."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from robolab.benchmark.openai_workspace_agent import WORKSPACE_TOOLS


def audit(root):
    state = json.loads((root / 'controller-state.json').read_text())
    invocations, pending, calls, tools, unauthorized = [], [], [], Counter(), []
    compaction_errors, summaries, corrections, trace_errors = [], 0, [], []
    allowed = {item['name'] for item in WORKSPACE_TOOLS} | {'read_tool_output'}
    for invocation in sorted(root.glob('tasks/**/agent-invocations/*/*/invocation.json')):
        if 'reasoning' in invocation.relative_to(root).parts:
            continue  # do not count workspace evidence mirrors
        parent = invocation.parent
        result = parent / 'response.json'
        response = json.loads(result.read_text()) if result.exists() else None
        if response:
            invocations.append({'path': str(parent.relative_to(root)),
                'is_error': response['is_error'], 'reason': response.get('terminal_reason'),
                'duration_ms': response.get('duration_ms')})
        else:
            pending.append(str(parent.relative_to(root)))
        events = parent / 'response.events.jsonl'
        if not events.exists():
            continue
        with events.open() as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    if line.endswith('\n') or response is not None:
                        trace_errors.append(str(events.relative_to(root)))
                    continue  # may observe the currently-being-written last line
                if event['type'] == 'api_call':
                    call = event['call']
                    if call.get('finish', {}).get('kind') == 'max-tokens':
                        call = {**call, 'status': 'truncated'}
                    if call.get('status') == 'running' and response and response.get('terminal_reason') == 'timeout':
                        call = {**call, 'status': 'timeout'}
                    calls.append(call)
                if event['type'] == 'output_budget_transport':
                    corrections.append(event)
                native = event.get('event', {})
                if native.get('type') == 'compaction/summary':
                    summaries += 1
                if native.get('type') == 'compaction/end' and native.get('data', {}).get('error'):
                    compaction_errors.append({'path': str(parent.relative_to(root)), 'error': native['data']['error']})
                if event['type'] == 'tool':
                    tools[event['name']] += 1
                    if event['name'] not in allowed:
                        unauthorized.append({'path': str(parent.relative_to(root)), 'name': event['name']})
    durations = sorted(call['seconds'] for call in calls)
    simulations = []
    standalone_failures = []
    for path in sorted(root.glob('tasks/**/trial-result.json')):
        if any(part in {'reasoning', 'agent-session-history', 'agent-invocations'} for part in path.relative_to(root).parts):
            continue
        result = json.loads(path.read_text())
        if result.get('execution_success') is False:
            standalone_failures.append({'result': str(path.relative_to(root)),
                'terminal_status': result.get('terminal_status'), 'error': result.get('terminal_error')})
    for path in sorted(root.glob('tasks/*/**/benchmark_results.json')):
        if any(part in {'reasoning', 'agent-session-history', 'agent-invocations'} for part in path.relative_to(root).parts):
            continue  # exclude evidence mirrors
        result = json.loads(path.read_text())
        for architecture in result.get('architectures', {}).values():
            for protocol in architecture.get('protocols', {}).values():
                for task in protocol.get('tasks', {}).values():
                    for trial in task.get('trials', []):
                        simulations.append({'result': str(path.relative_to(root)),
                            'execution_success': trial.get('execution_success'),
                            'task_completed': trial.get('task_completed'), 'reward': trial.get('reward')})
    return {'status': state['status'], 'task_states': {k: v['status'] for k, v in state['tasks'].items()},
        'completed_invocations': len(invocations), 'invocation_errors': [x for x in invocations if x['is_error']],
        'pending_invocations': pending, 'model_calls': len(calls),
        'model_call_statuses': dict(Counter(call['status'] for call in calls)),
        'model_purposes': dict(Counter(call['purpose'] for call in calls)),
        'committed_context_summaries': summaries, 'rejected_compactions': compaction_errors,
        'output_cap_corrections': corrections, 'malformed_trace_files': sorted(set(trace_errors)),
        'maximum_request_seconds': max(durations, default=None),
        'largest_reported_input_tokens': max((call.get('usage', {}).get('inputTokens', 0) for call in calls), default=None),
        'tool_calls': dict(tools), 'unauthorized_tools': unauthorized,
        'simulation_replays_including_stage0': len(simulations),
        'simulation_execution_errors': [x for x in simulations if not x['execution_success']],
        'standalone_trial_failures': standalone_failures,
        'successful_task_replays': sum(bool(x['task_completed']) for x in simulations),
        'not_capacity_acceptance': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.campaign), ensure_ascii=False, indent=2))

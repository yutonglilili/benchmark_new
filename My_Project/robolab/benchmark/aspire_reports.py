"""Report measured results; missing telemetry never triggers new research."""
import json
import fnmatch
from pathlib import Path
from robolab.benchmark.evaluation_selection import select_validation_winner


def compare_methods(fix_eval: dict, evo_eval: dict, validation: dict | None,
                    *, expected_validation_seeds=None) -> dict:
    heldout = {'fix': fix_eval, 'evo': evo_eval}
    selection = select_validation_winner(validation, 'fix', 'evo',
        expected_seeds=expected_validation_seeds)
    winner = selection['winner']
    if heldout[winner].get('complete') is not True or heldout[winner].get('mean_progress_score') is None:
        raise RuntimeError('Selected validation winner lacks complete held-out results')
    return {**selection,
            'heldout': heldout,
            'validation': validation,
            'selected_result': heldout.get(winner)}



def usage_report(root: Path) -> dict:
    # Only controller-owned trial locations contain execution measurements.
    # Recursive discovery also scans frozen evidence and Actor-created files,
    # making reporting expensive and allowing copies to be counted as runs.
    trial_locations = (
        'development/scene/scene', 'development/initial/initial',
        'development/smoke/*/eval/initial', 'development/round_*/eval/revision',
        'development/fix-baseline/fix',
        'evo/iter_*/eval/candidate_*', 'diagnostic-replays/*/eval/replay',
        'fix-stage2/fix', 'evo-stage2/evo', 'validation/fix', 'validation/evo',
        'heldout/fix', 'heldout/evo',
        'evaluation/transfer',
    )
    patterns = {
        'responses': ('tasks/*/actors/*/turn_*/response.json', 'actors/coordinator/turn_*/response.json'),
        'prompts': ('tasks/*/actors/*/turn_*/prompt.md', 'actors/coordinator/turn_*/prompt.md'),
        'executions': (*[f'tasks/*/{location}/seed_*/attempts/*/execution-result.json' for location in trial_locations],
                       'tasks/*/diagnostic-replays/*/inspection-execution.json'),
    }
    retained = {kind: {path for pattern in values for path in root.glob(pattern)} for kind, values in patterns.items()}
    archived = {kind: set() for kind in patterns}
    manifests = []
    # Only controller-registered branch moves count. Do not recursively scan
    # copied Actor evidence, frozen snapshots or arbitrary files named response.
    for manifest in sorted(root.parent.glob('archives/*/archive-manifest.json')):
        relevant = False
        for binding in json.loads(manifest.read_text())['paths']:
            original = Path(binding['original_path'])
            if not original.is_relative_to(root.resolve()):
                continue
            moved = Path(binding['archived_path'])
            if not moved.is_relative_to(manifest.parent.resolve()):
                raise ValueError(f'Archive binding leaves its registered directory: {manifest}')
            prefix = original.relative_to(root.resolve()).parts
            relevant = True
            for kind, values in patterns.items():
                for pattern in values:
                    parts = Path(pattern).parts
                    if len(prefix) < len(parts) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(prefix, parts)):
                        archived[kind].update(moved.glob(str(Path(*parts[len(prefix):]))))
        if relevant:
            manifests.append(str(manifest))
    retained_usage = _usage_totals(retained)
    return retained_usage | {
        'scope': 'Retained branch, including its failed attempts. Archived work is reported separately below.',
        'archived': _usage_totals(archived),
        'all_recorded_attempts': _usage_totals({kind: retained[kind] | archived[kind] for kind in patterns}),
        'archive_manifests': manifests,
        'archive_scope': 'Only controller-registered archive-manifest.json path bindings; unregistered or deleted history is unknown.',
    }


def _usage_totals(paths: dict) -> dict:
    responses = [json.loads(p.read_text()) for p in sorted(paths['responses'])]
    native = [r for r in responses if r.get('provider') == 'codex_cli']
    calls = [call for response in responses for call in response.get('api_calls', [])]
    measurements = [request for response in responses
                    for request in (response['model_requests'] if 'model_requests' in response
                                    else response.get('api_calls', []))
                    if 'model_requests' not in response or request.get('model_admitted_at') is not None]
    measurements = [r for r in measurements if r.get('terminal_status') != 'context_preflight_overflow']
    measurements += [{'wire_usage': {'prompt_tokens': (r.get('usage_known') or r.get('usage') or {}).get('input_tokens'),
                                    'completion_tokens': (r.get('usage_known') or r.get('usage') or {}).get('output_tokens')},
                      'measurement_complete': not r.get('usage_unknown', True)}
                     for r in native]
    tool_calls = [call for response in responses for call in response.get('tool_calls', [])]
    execution_paths = paths['executions']
    executions = [json.loads(path.read_text()) for path in execution_paths]
    def measured_total(rows, key):
        values = [r.get('wire_usage', {}).get(key) for r in rows]
        return {'known_sum': sum(v for v in values if isinstance(v, (int, float))),
                'missing_measurements': sum(v is None or r.get('measurement_complete') is False
                                            for r, v in zip(rows, values))}
    return {'agent_invocations': len(responses), 'api_requests': None if native else len(calls),
        'known_api_requests': len(calls), 'invocations_without_request_ledger': len(native),
        'transport_requests_recorded': sum(len(r.get('model_requests', [])) for r in responses),
        'token_measurement_scope': 'Harness transport requests or Codex native turn increments. Codex internal HTTP request counts are unknown. Unknown usage is not zero.',
        'admitted_requests_without_final_measurement': None if native else sum(max(0, r.get('admitted_requests', 0) - len(r.get('api_calls', []))) for r in responses),
        'invocations_without_response': sum(not (p.parent / 'response.json').exists()
            for p in paths['prompts']),
        'agent_invocation_seconds_sum': sum(r.get('duration_ms', 0) / 1000 for r in responses),
        'api_seconds_sum': None if native else sum(c.get('seconds', 0) for c in calls),
        'queue_seconds_sum': sum(c.get('queue_seconds', 0) for c in calls) + sum(r.get('admission_excluded_seconds', 0) for r in native),
        'compaction_requests': None if native else sum(c.get('purpose') == 'compaction' for c in calls),
        'compaction_seconds_sum': None if native else sum(c.get('seconds', 0) for c in calls if c.get('purpose') == 'compaction'),
        'tool_calls': len(tool_calls),
        'tool_errors': sum(c['is_error'] for c in tool_calls),
        'tool_seconds_sum': sum(c['seconds'] for c in tool_calls),
        'execution_attempts_measured': len(executions),
        'execution_wall_seconds_sum': sum(r['execution_wall_seconds'] for r in executions),
        'input_tokens': measured_total(measurements, 'prompt_tokens'),
        'output_tokens_including_thinking': measured_total(measurements, 'completion_tokens'),
        'note': 'Measured sums only. Concurrent durations overlap: tool time includes diagnostic replay; execution includes startup. Missing response/request measurements and absent usage are unknown. Invocation wall time is in run.json.'}

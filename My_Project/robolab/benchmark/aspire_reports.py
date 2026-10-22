"""Report measured results; missing telemetry never triggers new research."""
import json
import fnmatch
from pathlib import Path


def compare_methods(fix_eval: dict, evo_eval: dict, validation: dict | None) -> dict:
    heldout = {'fix': fix_eval, 'evo': evo_eval}
    rows = {r['candidate']: r for r in (validation or {}).get('candidates', [])}
    usable = all(name in rows and rows[name].get('complete') is True
        and not rows[name].get('missing_seeds')
        and rows[name].get('mean_progress_score') is not None
        and rows[name].get('success_rate') is not None for name in ('fix', 'evo'))
    if not usable:
        raise RuntimeError('Complete validation is required for selection; held-out results cannot select a strategy')
    scores = {name: (rows[name]['mean_progress_score'], rows[name]['success_rate'])
              for name in ('fix', 'evo')}
    validation_winner = 'evo' if scores['evo'] >= scores['fix'] else 'fix'
    winner = validation_winner
    if heldout[winner].get('complete') is not True or heldout[winner].get('mean_progress_score') is None:
        raise RuntimeError('Selected validation winner lacks complete held-out results')
    method = 'validation_mean_progress_then_task_success_rate'
    return {'selection_method': method, 'selection_scores': scores,
            'selection_score_fields': ['mean_progress_score', 'task_success_rate'], 'winner': winner,
            'validation_winner': validation_winner,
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
        'evo/iter_*/eval/candidate_*', 'diagnostic-replays/*/eval/replay',
        'fix-stage2/fix', 'evo-stage2/evo', 'validation/fix', 'validation/evo',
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
    calls = [call for response in responses for call in response.get('api_calls', [])]
    measurements = [request for response in responses
                    for request in (response['model_requests'] if 'model_requests' in response
                                    else response.get('api_calls', []))
                    if 'model_requests' not in response or request.get('model_admitted_at') is not None]
    tool_calls = [call for response in responses for call in response.get('tool_calls', [])]
    execution_paths = paths['executions']
    executions = [json.loads(path.read_text()) for path in execution_paths]
    def measured_total(rows, key):
        values = [r.get('wire_usage', {}).get(key) for r in rows]
        return {'known_sum': sum(v for v in values if isinstance(v, (int, float))),
                'missing_measurements': sum(v is None for v in values)}
    return {'agent_invocations': len(responses), 'api_requests': len(calls),
        'transport_requests_recorded': sum(len(r.get('model_requests', [])) for r in responses),
        'token_measurement_scope': 'Admitted transport requests when recorded, otherwise legacy completed API records. Unknown usage is not zero.',
        'admitted_requests_without_final_measurement': sum(max(0, r.get('admitted_requests', 0) - len(r.get('api_calls', []))) for r in responses),
        'invocations_without_response': sum(not (p.parent / 'response.json').exists()
            for p in paths['prompts']),
        'agent_invocation_seconds_sum': sum(r.get('duration_ms', 0) / 1000 for r in responses),
        'api_seconds_sum': sum(c.get('seconds', 0) for c in calls),
        'queue_seconds_sum': sum(c.get('queue_seconds', 0) for c in calls),
        'compaction_requests': sum(c.get('purpose') == 'compaction' for c in calls),
        'compaction_seconds_sum': sum(c.get('seconds', 0) for c in calls if c.get('purpose') == 'compaction'),
        'tool_calls': len(tool_calls),
        'tool_errors': sum(c['is_error'] for c in tool_calls),
        'tool_seconds_sum': sum(c['seconds'] for c in tool_calls),
        'execution_attempts_measured': len(executions),
        'execution_wall_seconds_sum': sum(r['execution_wall_seconds'] for r in executions),
        'input_tokens': measured_total(measurements, 'prompt_tokens'),
        'output_tokens_including_thinking': measured_total(measurements, 'completion_tokens'),
        'note': 'Measured sums only. Concurrent durations overlap: tool time includes diagnostic replay; execution includes startup. Missing response/request measurements and absent usage are unknown. Invocation wall time is in run.json.'}

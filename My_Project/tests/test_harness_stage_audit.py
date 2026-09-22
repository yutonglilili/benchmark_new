import json

from scripts.audit_harness_stage import audit


def test_audit_distinguishes_rejected_summary_from_successful_recovery(tmp_path):
    (tmp_path / 'controller-state.json').write_text(json.dumps({'status': 'running', 'tasks': {'banana': {'status': 'development_running'}}}))
    turn = tmp_path / 'tasks/banana/agent-invocations/fix-development/turn_001'
    turn.mkdir(parents=True)
    (turn / 'invocation.json').write_text('{}')
    (turn / 'response.json').write_text(json.dumps({'is_error': False, 'terminal_reason': 'completed'}))
    rows = [
        {'type': 'api_call', 'call': {'purpose': 'compaction', 'status': 'completed', 'seconds': 196,
                                    'finish': {'kind': 'max-tokens'}, 'usage': {'inputTokens': 80000}}},
        {'type': 'event', 'event': {'type': 'compaction/end', 'data': {'error': 'incomplete checkpoint'}}},
        {'type': 'event', 'event': {'type': 'compaction/summary', 'data': {'summary': 'valid checkpoint'}}},
        {'type': 'tool', 'name': 'read_file'},
    ]
    (turn / 'response.events.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
    result = audit(tmp_path)
    assert result['model_call_statuses'] == {'truncated': 1}
    assert result['committed_context_summaries'] == 1
    assert result['rejected_compactions'][0]['error'] == 'incomplete checkpoint'
    assert not result['invocation_errors']
    assert result['not_capacity_acceptance'] is True


def test_audit_includes_nested_evolution_invocations(tmp_path):
    (tmp_path / 'controller-state.json').write_text(json.dumps({'status': 'running', 'tasks': {}}))
    turn = tmp_path / 'tasks/banana/development/agent-invocations/evosearch-generation/turn_002'
    turn.mkdir(parents=True)
    (turn / 'invocation.json').write_text('{}')
    result = audit(tmp_path)
    assert result['pending_invocations'] == [str(turn.relative_to(tmp_path))]


def test_audit_reports_policy_timeout_without_benchmark_results(tmp_path):
    (tmp_path / 'controller-state.json').write_text(json.dumps({'status': 'running', 'tasks': {}}))
    attempt = tmp_path / 'tasks/banana/development/iterations/iter_00/candidate_A/evaluation_attempts/seed_0001/attempt_001'
    attempt.mkdir(parents=True)
    (attempt / 'trial-result.json').write_text(json.dumps({'execution_success': False,
        'terminal_status': 'policy_timeout', 'terminal_error': 'native replay timed out after300s'}))
    result = audit(tmp_path)
    assert result['standalone_trial_failures'][0]['terminal_status'] == 'policy_timeout'

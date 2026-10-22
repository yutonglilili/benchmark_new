"""Early structural feedback catches failed delivery without editing it."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from policies.ours.preparation_check import check_preparation


def test_agent_binds_required_ids_from_published_requirements(monkeypatch, tmp_path):
    import policies.ours.agent as module
    captured = {}
    class Session:
        def __init__(self, model, root, workspace, **kwargs):
            self.workspace = workspace
        def request_policy(self, scope):
            captured.update(scope)
            return scope
        def run(self, *args, **kwargs):
            return {'ok': True}
    monkeypatch.setattr(module, 'AgentSession', Session)
    (tmp_path/'inputs').mkdir()
    (tmp_path/'inputs/required.json').write_text('{"required_tool_ids":["t001","t002"]}')
    actor = module.OursAgent({'model': {}, 'ours': {'inner_mode': 'privileged'}},
                             tmp_path/'actor', tmp_path, 'actor')
    actor.run('prepare', 'policy_prepare.md', {
        'output': 'outputs/prepare',
        'preparation_check': {'argv': ['python3', 'inputs/check.py', 'outputs/prepare',
                                       '--requirements', 'inputs/required.json']}})
    assert captured['preparation_check'] == {
        'directory': 'outputs/prepare', 'required_tool_ids': ['t001', 't002']}


def test_final_binding_validator_reports_all_bad_sites_together(tmp_path):
    import pytest
    from policies.ours.coordination import check_call_bindings
    (tmp_path/'tools').mkdir()
    (tmp_path/'policy.py').write_text("from runtime import call_tool\n"
        "def main():\n"
        "    call_tool('t001', {}, call_site_id='wrong1')\n"
        "    call_tool('t002', {}, call_site_id='wrong2')\n")
    registry = {'tools': {tid: {'call_sites': ['registered']} for tid in ['t001', 't002']}}
    for tid in registry['tools']:
        (tmp_path/'tools'/f'{tid}.py').write_text('def run(inputs): return inputs\n')
    with pytest.raises(ValueError) as error:
        check_call_bindings(tmp_path, registry)
    assert "call_site_id='wrong1'" in str(error.value)
    assert "call_site_id='wrong2'" in str(error.value)


def test_integration_feedback_does_not_follow_candidate_symlink(tmp_path):
    from policies.ours.coordination import integration_delivery_problems
    outside = tmp_path/'outside'
    outside.mkdir()
    output = tmp_path/'workspace/outputs/batch'
    output.mkdir(parents=True)
    (output/'c001').symlink_to(outside, target_is_directory=True)
    (output/'batch.json').write_text(json.dumps({'candidates': [
        {'slot': 1, 'tool_variants': {}, 'reason': 'test', 'integration': {}}]}))
    result = integration_delivery_problems(tmp_path/'workspace', {
        'directory': 'outputs/batch', 'available_slots': [1], 'choices': {},
        'parent': {}, 'issues': []})
    assert 'must remain in its submission directory' in result[0]['error']


def submission(root):
    (root / 'tools').mkdir()
    (root / 'contracts').mkdir()
    (root / 'policy.py').write_text('def main(): pass\n')
    (root / 'tools/t001.py').write_text('def run(inputs): return inputs\n')
    (root / 'contracts/t001.json').write_text('{"name":"geometry"}')
    (root / 'registry.json').write_text('{"tools":{"t001":{"name":"geometry"}}}')
    (root / 'plan.json').write_text('{"tool_targets":[{"tool_id":"t001"}]}')


def test_standalone_checker_detects_overwritten_plan_without_mutation(tmp_path):
    submission(tmp_path)
    (tmp_path / 'plan.json').write_text('{"tool_targets":[]}')
    requirement = tmp_path / 'requirements.json'
    requirement.write_text('{"required_tool_ids":["t001"]}')
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in tmp_path.rglob('*') if p.is_file()}
    script = Path(__file__).resolve().parents[2] / 'policies/ours/preparation_check.py'
    result = subprocess.run([sys.executable, '-B', str(script), str(tmp_path),
                             '--requirements', str(requirement)], capture_output=True, text=True)
    assert result.returncode == 1
    assert "plan.json.tool_targets missing=['t001']" in result.stdout
    assert json.loads(result.stdout)['passed'] is False
    assert before == {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in tmp_path.rglob('*') if p.is_file()}


def test_checker_does_not_claim_physical_or_final_validation(tmp_path):
    submission(tmp_path)
    result = check_preparation(tmp_path, ['t001'])
    assert result['passed']
    assert 'remain unverified' in result['scope']
    (tmp_path / 'tools/t001.py').write_text('def broken(')
    assert not check_preparation(tmp_path, ['t001'])['passed']


def test_checker_reports_malformed_registry(tmp_path):
    submission(tmp_path)
    (tmp_path / 'registry.json').write_text('{"tools":[]}')
    result = check_preparation(tmp_path, ['t001'])
    assert not result['passed']
    assert 'registry.json.tools must be an object' in result['problems']


def test_checker_and_final_validator_share_output_schema_validation(tmp_path):
    from policies.ours.contract_checks import validate_schema
    from policies.ours.preparation_check import validate_schema as early_schema
    assert validate_schema is early_schema
    submission(tmp_path)
    path = tmp_path / 'contracts/t001.json'
    path.write_text(json.dumps({'name': 'geometry', 'output_schema': {
        'type': 'object', 'properties': {'tip': {'type': 'array', 'shape': [3]}}}}))
    result = check_preparation(tmp_path, ['t001'])
    assert not result['passed']
    assert any('unsupported output_schema type' in p for p in result['problems'])
    contract = json.loads(path.read_text())
    contract['output_schema']['type'] = 'dict'
    path.write_text(json.dumps(contract))
    assert check_preparation(tmp_path, ['t001'])['passed']


def test_preparation_cannot_drop_source_inventory_reviews(tmp_path):
    submission(tmp_path)
    plan = {'tool_targets': [{'tool_id': 't001'}],
            'tool_candidates': [{'source_ref': 'code:a', 'evidence_refs': ['execution-1']}]}
    path = tmp_path / 'plan.json'
    path.write_text(json.dumps(plan))
    result = check_preparation(tmp_path, ['t001'], ['code:a', 'code:b'])
    assert not result['passed']
    assert 'discovery omitted source entries: code:b' in str(result['problems'])
    plan['tool_candidates'].append({'source_ref': 'code:b', 'evidence_refs': ['execution-1']})
    path.write_text(json.dumps(plan))
    assert check_preparation(tmp_path, ['t001'], ['code:a', 'code:b'])['passed']


def test_unbound_runtime_is_rejected_by_early_and_final_checks(tmp_path):
    import pytest
    from policies.ours.coordination import check_call_bindings
    submission(tmp_path)
    registry = {'tools': {'t001': {'name': 'geometry', 'call_sites': ['site']}}}
    (tmp_path/'registry.json').write_text(json.dumps(registry))
    policy = "def main():\n    return runtime.call_tool('t001', {}, call_site_id='site')\n"
    (tmp_path/'policy.py').write_text(policy)
    assert 'undefined runtime' in str(check_preparation(tmp_path, ['t001'])['problems'])
    with pytest.raises(ValueError, match='undefined runtime'):
        check_call_bindings(tmp_path, registry)
    (tmp_path/'policy.py').write_text('import runtime\n' + policy)
    assert check_preparation(tmp_path, ['t001'])['passed']
    assert check_call_bindings(tmp_path, registry) == []


def test_runtime_binding_check_leaves_dynamic_and_injected_parameters_unknown():
    import ast
    from policies.ours.preparation_check import check_runtime_binding
    for code in ["def f(runtime): return runtime.call_tool('t001', {})",
                 "runtime = __import__('runtime')\nruntime.call_tool('t001', {})",
                 "exec('import runtime')\nruntime.call_tool('t001', {})"]:
        check_runtime_binding(ast.parse(code), 'policy.py')


def test_preparation_requires_candidate_evidence_before_acceptance(tmp_path):
    from policies.ours.preparation_check import check_candidate_evidence
    import pytest
    submission(tmp_path)
    plan = {'tool_targets': [{'tool_id': 't001'}],
            'tool_candidates': [{'candidate_id': 'c1', 'source_ref': 'code:a', 'evidence_refs': []}]}
    path = tmp_path / 'plan.json'
    path.write_text(json.dumps(plan))
    assert 'needs actual execution/call evidence_refs' in str(
        check_preparation(tmp_path, ['t001'], ['code:a'])['problems'])
    plan['tool_candidates'][0]['evidence_refs'] = ['execution-1']
    path.write_text(json.dumps(plan))
    assert check_preparation(tmp_path, ['t001'], ['code:a'])['passed']
    check_candidate_evidence(plan['tool_candidates'][0], {'execution-1'})
    with pytest.raises(ValueError, match='invalid evidence_refs'):
        check_candidate_evidence(plan['tool_candidates'][0], {'other-execution'})

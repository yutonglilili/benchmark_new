"""Outer edits are a complete new baseline; inner comparisons remain scoped."""
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, write_json, verify_tool_diff
from policies.ours.discovery import verify_extractions
from policies.ours.registry import tool_view
from policies.ours.runtime import encode
from tests.ours.test_integration import run_fixture
from tests.ours.test_outer_coordination import SETTINGS
from tests.ours.test_preparation_compilation import setup
from tests.ours.test_privileged_inner import FactExecutor, TeacherAgent
from tests.ours.test_reference_scaffold import fixture
from policies.ours.scaffold import prepare_reference_draft


def test_outer_preparation_edits_tool_and_contract_before_fresh_inner_baseline(tmp_path):
    class OuterEditor(TeacherAgent):
        def run(self, stage, template, facts):
            result = super().run(stage, template, facts)
            if facts.get('mode') == 'policy_prepare':
                assert facts['outer_program_editing']
                assert 'tools/t001.py' in facts['allowed_write_files']
                out = self.workspace / facts['output']
                path = out / 'tools/t001.py'
                path.write_text(path.read_text().replace('OFFSET = 0', 'OFFSET = 7'))
                policy = out / 'policy.py'
                policy.write_text(policy.read_text() + '\nOUTER_REPAIRED = True\n')
            return result

    _, root, report = run_fixture(tmp_path, agent=OuterEditor, executor=FactExecutor, settings=SETTINGS)
    task = root / 'tasks/task_03_banana_plate'
    prepared = read_json(task / 'bundles/outer_001_policy_001/bundle.json')
    initial = read_json(task / 'bundles/initial_000/bundle.json')
    assert 'OFFSET = 7' in Path(prepared['files']['tools/t001.py']).read_text()
    assert initial['hashes']['tools/t001.py'] != prepared['hashes']['tools/t001.py']
    assert tool_view(initial, task.name, 't001')['contexts'] != tool_view(prepared, task.name, 't001')['contexts']
    reference = prepared['extraction_references']['t001']
    assert reference['outer_prepared'] and reference['source'] == prepared['files']['tools/t001.py']
    verification = read_json(task / 'extractions/outer_001_verification.json')['t001']
    assert verification['status'] == 'verified' and verification['cases']
    assert all(row['matched'] for row in verification['cases'])
    # Editing caller/contracts remains forbidden inside the ensuing comparison.
    out = task / 'actors/actor/workspace/outputs/outer_001_policy_001'
    (out / 'policy.py').write_text('pass\n')
    with pytest.raises(ValueError, match='frozen file'):
        verify_tool_diff(out, prepared, ['t001'])
    assert report['mechanism_acceptance']['passed']


def test_new_extraction_can_be_repaired_without_falsifying_original_reference(tmp_path):
    controller, ctx, parent, plan, budget = setup(tmp_path)

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        out = ctx['workspace'] / facts['output']
        path = out / 'tools/t001.py'
        assert 'x * 3' in path.read_text()
        path.write_text(path.read_text().replace('x * 3', 'x * 4'))
        return {'status': 'complete'}

    controller._model = model
    controller._preflight_scaffold = lambda *args: None
    prepared, _, refs = controller._prepare_scaffold(ctx, 1, parent, plan, budget, [])
    ref = refs['t001']
    assert ref['source'] == prepared['files']['tools/t001.py']
    assert 'x * 3' in Path(ref['original_source']).read_text()
    assert 'x * 4' in Path(ref['source']).read_text()
    actual = ctx['runner'].tool(ref['source'], {'inputs': encode({'args': (2,), 'kwargs': {}})})
    assert actual['output'] == encode(10)


def test_legacy_extraction_still_rejects_numerical_edits(tmp_path):
    parent, catalogue, plan = fixture(tmp_path)
    draft = tmp_path / 'draft'
    draft.mkdir()
    descriptor = prepare_reference_draft(parent, draft, catalogue, plan)
    assert descriptor['frozen_tools'] == ['t001', 't002']
    path = draft / 'tools/t001.py'
    path.write_text(path.read_text().replace('x * 3', 'x * 4'))
    with pytest.raises(ValueError, match='changed the extracted algorithm'):
        verify_extractions(parent, draft, catalogue, plan, tmp_path / 'references')


def test_coordinated_rewrite_still_rejects_unregistered_dispatch(tmp_path):
    controller, ctx, parent, plan, budget = setup(tmp_path)

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        policy = ctx['workspace'] / facts['output'] / 'policy.py'
        policy.write_text(policy.read_text() + '\ncall_tool("t999", {}, call_site_id="fake")\n')
        return {'status': 'complete'}

    controller._model = model
    controller._preflight_scaffold = lambda *args: pytest.fail('invalid dispatch reached simulation')
    with pytest.raises(ValueError, match='bounded policy/tool preparation failed'):
        controller._prepare_scaffold(ctx, 1, parent, plan, budget, [])
    submission = read_json(ctx['root'] / 'submissions/outer_001_policy_001.json')
    assert 'unregistered tool/call-site' in submission['error']


@pytest.mark.parametrize('target', ['pose', 'drive'])
def test_outer_preparation_can_change_interface_without_changing_extraction_provenance(tmp_path, target):
    controller, ctx, parent, plan, budget = setup(tmp_path)
    original = next(c for c in plan['tool_candidates'] if c['candidate_id'] == target)
    import copy
    boundary = copy.deepcopy(original['extraction'])

    def model(ctx, stage, template, facts, budget, kind, tool_id=None):
        budget.reserve(stage, kind, tool_id)
        out = ctx['workspace'] / facts['output']
        prepared = read_json(out / 'plan.json')
        candidate = next(c for c in prepared['tool_candidates'] if c['candidate_id'] == target)
        tid = 't001' if target == 'pose' else 't002'
        candidate['optimization']['input_names'] = ['value', 'offset']
        candidate['optimization']['output_names'] = ['result']
        selected = next(t for t in prepared['tool_targets'] if t['tool_id'] == tid)
        selected['optimization'] = copy.deepcopy(candidate['optimization'])
        write_json(out / 'plan.json', prepared)
        (out / f'tools/{tid}.py').write_text("def run(inputs):\n    return {'result': inputs['value'] + inputs['offset']}\n")
        policy = out / 'policy.py'
        policy.write_text("import runtime\nRESULT = runtime.call_tool(%r, {'value': 2, 'offset': 3}, call_site_id=%r)\n" % (tid, 'extracted_' + tid))
        return {'status': 'complete'}

    controller._model = model
    controller._preflight_scaffold = lambda *args: None
    prepared, revised, refs = controller._prepare_scaffold(ctx, 1, parent, plan, budget, [])
    candidate = next(c for c in revised['tool_candidates'] if c['candidate_id'] == target)
    assert candidate['extraction'] == boundary
    tid = 't001' if target == 'pose' else 't002'
    assert refs[tid]['adapter']['mode'] == boundary['mode']
    assert refs[tid]['outer_prepared']
    assert refs[tid]['source'] == prepared['files'][f'tools/{tid}.py']
    actual = ctx['runner'].tool(refs[tid]['source'], {'inputs': encode({'value': 2, 'offset': 3})})
    assert actual['output'] == encode({'result': 5})
    # Preparation permission must not relax ownership checks in other stages.
    from policies.ours.ownership import validate_optimization_plan
    from policies.ours.discovery import validate_discovery
    if target == 'drive':
        with pytest.raises(ValueError, match='interface must match'):
            validate_optimization_plan(revised)
    else:
        with pytest.raises(ValueError, match='whole-function run'):
            validate_discovery(revised, ctx['catalogue'], ctx['archive'],
                               source=Path(parent['files']['policy.py']).read_text(), check_interfaces=True)

"""Joint optimization keeps public wiring and teacher isolation intact."""
from copy import deepcopy
from pathlib import Path

import pytest

from policies.ours.artifacts import read_json, seal_bundle, stage_bundle, verify_tool_diff, write_json
from policies.ours.config import resolve_method
from policies.ours.discovery import reconcile_targets
from policies.ours.inner.package import PackageEvaluator, package_signature, eligible_tools
from tests.ours.helpers import FastRunner
from tests.ours.test_branch_invariants import bundles, dataset
from tests.ours.test_integration import run_fixture
from tests.ours.test_privileged_inner import TeacherAgent, FactExecutor


@pytest.mark.parametrize('unrecorded_sibling,unrecorded_anchor', [(False, False), (True, False), (True, True)])
def test_agent_joint_candidate_runs_replay_full_cohort_and_finalization(tmp_path, unrecorded_sibling, unrecorded_anchor):
    from robolab.benchmark.aspire_execution import summarize

    class JointAgent(TeacherAgent):
        def run(self, stage, template, bindings):
            result = super().run(stage, template, bindings)
            if unrecorded_anchor and template == 'outer.md':
                output = self.workspace/bindings['output']/'plan.json'
                plan = read_json(output)
                for entry in plan['tool_candidates']:
                    if entry['source_ref'] != 'tool:t002':
                        entry.update(disposition='not_relevant', reason='Agent selects the downstream computation as its optimization goal')
                plan['tool_targets'] = [t for t in plan['tool_targets'] if t['tool_id'] == 't002']
                plan['tool_targets'][0]['depends_on'] = ['t001']
                write_json(output, plan)
            if bindings.get('mode') == 'inner_tool':
                assert {'t001', 't002'} <= set(bindings['optimizable_tool_ids'])
                assert 'tools/t002.py' in bindings['allowed_write_files']
                out = self.workspace / bindings['output']
                if unrecorded_sibling:
                    (out/'tools/t001.py').write_text('OFFSET = 0\ndef run(inputs): return inputs["x"] + OFFSET\n')
                (out/'tools/t002.py').write_text('OFFSET = 1\ndef run(inputs): return inputs["x"] + OFFSET\n')
            return result

    class JointExecutor(FactExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            for row in result['candidates']:
                if row['candidate'] == 'scene':
                    continue
                bundle = read_json(Path(codes[row['candidate']]).parent/'bundle.json')
                solved = 'OFFSET = 1' in Path(bundle['files']['tools/t002.py']).read_text()
                if not unrecorded_sibling:
                    solved = solved and 'OFFSET = 1' in Path(bundle['files']['tools/t001.py']).read_text()
                if unrecorded_sibling and not solved and phase == 'ours_development':
                    # Controlled missing historical capture; the full policy
                    # still ran. Never pretend its other calls disappeared.
                    for trial in row['trials']:
                        trace = (self.task_tmp/Path(trial['program_workspace']).relative_to('/tmp')/'outputs/ours_trace')
                        for call in (trace/'calls/t002').glob('*.json'):
                            call.unlink()
                        capture = read_json(trace/'summary.json')
                        capture['complete'] = False
                        capture['tools']['t002']['captured'] = 0
                        capture['recording_errors'] = ['controlled missing historical capture']
                        write_json(trace/'summary.json', capture)
                if solved:
                    for trial in row['trials']:
                        trial['task_completed'] = True
                    row.update(summarize(row['trials'], seeds))
            write_json(output/'iter_summary.json', result)
            return result

    _, root, report = run_fixture(tmp_path, agent=JointAgent, executor=JointExecutor,
        settings={'inner_mode': 'privileged', 'outer_rounds': 2,
                  'max_tools_per_outer':1, 'tool_candidates_per_outer':1})
    session = report['history'][0]['sessions']['t002' if unrecorded_anchor else 't001']
    changed = ['t002'] if unrecorded_sibling else ['t001', 't002']
    if unrecorded_sibling:
        assert session['selected_report'] is None
        assert session['evaluation_valid_candidate_count'] == 0
        assert not session['development_complete']
        assert report['heldout']['candidates'][0]['complete']
        return
    assert session['selected_report']['changed_tools'] == changed
    assert session['selected_report']['unreplayed_changed_tools'] == []
    assert session['valid_replay_candidate_count'] == 3
    assert session['evaluation_valid_candidate_count'] == 3
    assert 'live_comparison' not in session['selected_report']
    assert not session['development_complete'] and report['mechanism_acceptance']['passed']
    # Offline iterations do not stop at the first candidate that a native
    # executor would have solved; only the delivered package is tested outside.
    assert len(report['history']) == 2
    assert report['heldout']['candidates'][0]['complete']
    assert list((root/'tasks/task_03_banana_plate/model_stages').glob('outer_002*'))
    # The paired branch changes two algorithms but ships no developer facts.
    selected = report['selected']
    sealed = Path(selected['code']).parent/'execution_source'
    assert not list((sealed/'inputs').iterdir())
    assert not list(sealed.rglob('privileged_api.py'))


def test_joint_scope_keeps_policy_contract_and_registry_frozen(tmp_path):
    workspace, base, _ = bundles(tmp_path)
    target = workspace/'outputs/joint'
    stage_bundle(base, target)
    for tid in ('t001', 't002'):
        (target/f'tools/{tid}.py').write_text('def run(inputs): return inputs["x"] + 1\n')
    verify_tool_diff(target, base, ['t001', 't002'])
    for name in ('policy.py', 'registry.json', 'contracts/t002.json', 'tools/t003.py'):
        path = target/name
        original = path.read_text()
        path.write_text(original+'\n ')
        with pytest.raises(ValueError, match='frozen'):
            verify_tool_diff(target, base, ['t001', 't002'])
        path.write_text(original)


def test_package_admission_needs_training_facts_and_keeps_reference_mismatch_blocked(tmp_path):
    _, base, _ = bundles(tmp_path)
    references = {'t001': {'status': 'verified'}, 't002': {'status': 'missing_inputs'},
                  't003': {'status': 'reference_mismatch'}}
    data = {'cases': [{'seed': 1, 'privileged_status': 'captured'}]}
    assert eligible_tools(base, data, references, {1, 2, 3, 4}) == {'t001', 't002'}
    assert eligible_tools(base, data, references, {9, 10}) == set()
    assert eligible_tools(base, {'cases': []}, references, {1, 2, 3, 4}) == set()


def test_later_investigations_can_read_prior_public_candidates(tmp_path):
    seen = []

    class InvestigatingAgent(TeacherAgent):
        def run(self, stage, template, bindings):
            if bindings.get('mode') == 'inner_tool' and bindings['tool_id'] == 't002':
                context = read_json(self.workspace/bindings['feedback'])
                catalog = context['related_candidates']
                assert any(e['version'].startswith('outer_001_t001_') for e in catalog)
                assert any(e['version'] == 'initial_000' for e in catalog)
                for entry in catalog:
                    assert all('privileged_source' not in e for e in entry['executions'])
                    assert all((self.workspace/p).is_file() for p in entry['tool_sources'].values())
                seen.append(stage)
            return super().run(stage, template, bindings)

    run_fixture(tmp_path, agent=InvestigatingAgent, executor=FactExecutor,
                settings={'inner_mode': 'privileged', 'outer_rounds': 1, 'max_tools_per_outer': 2})
    assert seen


def test_missing_sibling_replay_is_unknown_and_unsafe_sibling_is_rejected(tmp_path):
    workspace, base, _ = bundles(tmp_path)
    target = workspace/'outputs/joint'
    stage_bundle(base, target)
    (target/'tools/t002.py').write_text('def run(inputs): return inputs["x"] + 1\n')
    candidate = seal_bundle(target, tmp_path/'bundles/joint', resolve_method({}),
                            parent=base, target_tool='t001', target_tools=['t001', 't002'])
    from policies.ours.registry import tool_view
    data = dataset(tool_view(base, 't', 't001'))
    report = PackageEvaluator(FastRunner(resolve_method({})), base, 't', 't001').evaluate(
        candidate, data, [], tmp_path/'report.json')
    assert report['changed_tools'] == report['unreplayed_changed_tools'] == ['t002']
    assert not report['hard_errors'] and report['candidate_valid_count'] == 0
    assert report['structurally_valid']
    assert package_signature(base) != package_signature(candidate)
    # Test fixed snippets through the production boundary check, without
    # granting a privileged capability to any deployed candidate.
    bad = tmp_path/'unsafe_sibling.py'
    bad.write_text('from privileged_api import SnapshotScene\ndef run(inputs): return 1\n')
    unsafe = candidate | {'files': candidate['files'] | {'tools/t002.py': str(bad)}}
    result = PackageEvaluator(FastRunner(resolve_method({})), base, 't', 't001').evaluate(
        unsafe, data, [], tmp_path/'unsafe_report.json')
    assert any('privileged' in e for e in result['hard_errors'])


def test_goal_explanation_can_change_but_interface_stays_wired():
    brief = {'input_names': ['x'], 'output_names': ['output'],
             'owned_decisions': ['initial numerical hypothesis']}
    plan = {'tool_candidates': [{'source_ref': 'tool:t001', 'disposition': 'select',
                                 'optimization': brief}], 'tool_targets': []}
    prepared = {'tool_targets': [{'tool_id': 't001', 'optimization': deepcopy(brief)}]}
    prepared['tool_targets'][0]['optimization']['owned_decisions'] = ['joint grasp and placement goal']
    reconcile_targets(plan, prepared, {'tools': {'t001': {}}}, {}, refine_goal=True)
    assert prepared['tool_targets'][0]['optimization']['owned_decisions'] == ['joint grasp and placement goal']
    prepared['tool_targets'][0]['optimization']['input_names'] = ['unwired_sensor']
    with pytest.raises(ValueError, match='interface'):
        reconcile_targets(plan, prepared, {'tools': {'t001': {}}}, {}, refine_goal=True)


@pytest.mark.parametrize('missing_field', ['targets', 'registry'])
def test_preparation_reports_exact_missing_selected_ids(missing_field):
    discovery = {'tool_candidates': [
        {'source_ref': 'tool:t001', 'disposition': 'select'},
        {'candidate_id': 'c2', 'disposition': 'extract'}]}
    references = {'t002': {'candidate_id': 'c2'}}
    prepared = {'tool_targets': [{'tool_id': 't001'}, {'tool_id': 't002'}]}
    registry = {'tools': {'t001': {}, 't002': {}}}
    if missing_field == 'targets':
        prepared['tool_targets'].pop()
    else:
        del registry['tools']['t002']
    original = deepcopy((prepared, registry))
    with pytest.raises(ValueError) as error:
        reconcile_targets(discovery, prepared, registry, references)
    assert "missing=['t002']" in str(error.value)
    assert ('plan.json.tool_targets' if missing_field == 'targets'
            else 'registry.json.tools') in str(error.value)
    assert (prepared, registry) == original


def test_joint_target_dependency_and_reconsidered_goal_are_agent_choices():
    from policies.ours.scheduler import admit
    from policies.ours.ownership import validate_optimization_plan
    target = {'tool_id': 't002', 'depends_on': ['t001']}
    selected, deferred = admit([target], {'tools': {'t001': {}, 't002': {}}}, 1, joint_scope=True)
    assert selected == [target] and not deferred
    brief = {'input_names': ['x'], 'output_names': ['output'], 'owned_decisions': ['joint computation'],
             'preserved_semantics': 'public result', 'evaluation_targets': ['native four-seed test']}
    plan = {'tool_candidates': [{'candidate_id': 'c1', 'source_ref': 'tool:t002',
                                'disposition': 'select', 'optimization': brief}]}
    pending = [{'tool_id': 't002', 'failed_optimization': deepcopy(brief)}]
    validate_optimization_plan(plan, pending, enforce_boundary_change=False)
    # The retained legacy protocol still has its original strict semantics.
    with pytest.raises(ValueError, match='repeated failed boundary'):
        validate_optimization_plan(plan, pending)

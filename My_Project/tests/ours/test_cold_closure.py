import copy
import json
from pathlib import Path

import pytest

from policies.ours.config import resolve_method
from policies.ours.discovery import reference_source
from policies.ours.ownership import validate_optimization_plan
from policies.ours.privacy import reject_prior_artifacts
from policies.ours.routing import validate_handoff
from policies.ours.scheduler import InnerObligation


def brief():
    return {'input_names': ['x'], 'output_names': ['output'],
            'owned_decisions': ['numerical choice'], 'preserved_semantics': 'scalar result',
            'evaluation_targets': ['numerical residual']}


def test_handoff_reports_all_observed_metadata_errors_without_accepting_alias():
    request={'decision':'boundary_repair','reason':'actual trial did not improve',
             'evidence':'native bounds explain the missing pregrasp context',
             'evidence_refs':['c1'],'missing_inputs':['public box geometry'],
             'missing_output_control':'skip candidates','required_source_region':'policy.py:1-1'}
    with pytest.raises(ValueError) as error:
        validate_handoff(request,evidence_ids={'c1'},source='pass')
    assert 'handoff requires action, evidence, reason' in str(error.value)
    assert 'boundary handoff requires explicit missing_output_control' in str(error.value)
    repaired=request | {'action':'boundary_repair','missing_output_control':['skip candidates']}
    assert validate_handoff(repaired,evidence_ids={'c1'},source='pass')==repaired
    with pytest.raises(ValueError,match='handoff requires action'):
        validate_handoff(repaired | {'action':['boundary_repair']})


def test_handoff_normalizes_complete_text_clauses_without_changing_submission():
    request = {'action': 'boundary_repair', 'reason': ['public input is missing'],
               'evidence': ['seed 2 never called the tool', 'approach failed'],
               'evidence_refs': ['c1'], 'missing_inputs': ['current base yaw'],
               'missing_output_control': [], 'required_source_region': 'policy.py:1-1'}
    original = copy.deepcopy(request)
    normalized = validate_handoff(request, evidence_ids={'c1'}, source='pass')
    assert request == original
    assert normalized == original | {'reason': 'public input is missing',
                                     'evidence': 'seed 2 never called the tool\napproach failed'}
    with pytest.raises(ValueError, match='exact actual evidence_refs'):
        validate_handoff(request | {'evidence_refs': ['invented']}, evidence_ids={'c1'}, source='pass')
    with pytest.raises(ValueError, match='current policy.py:start-end'):
        validate_handoff(request | {'required_source_region': 'policy.py lines 1-1'},
                         evidence_ids={'c1'}, source='pass')


@pytest.mark.parametrize('clauses', [[], [''], [' '], ['fact', 1], [['fact']]])
def test_handoff_does_not_accept_empty_or_nontext_clauses(clauses):
    with pytest.raises(ValueError, match='handoff requires action, evidence, reason'):
        validate_handoff({'action': 'stop', 'reason': 'bounded exploration', 'evidence': clauses})


def test_initial_benchmark_solutions_are_rejected():
    for config in ({'ours': {'bootstrap_fix': {'code': 'prior.py'}}},
                   {'ours': {}, 'initial_skills': 'prior-skills'}):
        with pytest.raises(ValueError, match='cold start forbids'):
            reject_prior_artifacts(config)
    reject_prior_artifacts({'ours': {}})


def test_pose_sequence_constraints_are_checked_without_weakening_schema():
    import numpy as np
    from policies.ours.contract_checks import check, validate_schema
    pose = {'type': 'dict', 'required': ['position', 'quaternion'], 'properties': {
        'position': {'type': 'array', 'shape': [3], 'finite': True},
        'quaternion': {'type': 'array', 'shape': [4], 'finite': True}}}
    schema = {'type': 'list', 'items': pose}
    validate_schema(schema)
    valid = {'position': np.zeros(3), 'quaternion': np.array([0., 0., 0., 1.])}
    assert check([valid, valid], schema) == []
    malformed = {'position': np.array([float('nan'), 0., 0.]), 'quaternion': np.zeros(3)}
    errors = check([valid, malformed], schema)
    assert any('[1]: position: nonfinite' in e for e in errors)
    assert any('[1]: quaternion: shape' in e for e in errors)
    assert check([valid, {'position': np.zeros(3)}], schema)
    mixed = {'type': 'tuple', 'items': [{'type': 'array', 'shape': [3]}, {'type': 'array', 'shape': [4]}]}
    validate_schema(mixed)
    assert not check((np.zeros(3), np.zeros(4)), mixed)
    assert check((np.zeros(3),), mixed)
    with pytest.raises(ValueError, match='output_schema.items'):
        validate_schema({'type': 'list', 'items': {'unknown_constraint': True}})


def test_region_closes_pure_dependencies_and_rejects_partial_branch():
    source = '''import numpy as np
SCALE = 2
def normalizer(v):
    return np.asarray(v) / max(float(np.linalg.norm(v)), 1e-8)
def compute(x):
    if x is not None:
        direction = normalizer(x)
        target = direction * SCALE
    else:
        target = np.zeros(2)
    consume(target)
'''
    entry = {'name': 'compute', 'line_range': [5, 11]}
    boundary = {'mode': 'region', 'line_range': [6, 10], 'input_names': ['x'], 'output_names': ['target']}
    reference = reference_source(source, entry, boundary)
    scope = {}
    exec(reference, scope)
    assert scope['run']({'x': [3, 4]})['target'].tolist() == [1.2, 1.6]
    assert scope['run']({'x': None})['target'].tolist() == [0., 0.]
    assert 'def normalizer' in reference and 'consume' not in reference
    with pytest.raises(ValueError, match='complete AST'):
        reference_source(source, entry, boundary | {'line_range': [6, 8]})
    with pytest.raises(ValueError, match='dependency'):
        reference_source(source.replace('np.asarray(v)', 'read_private_state(v)'), entry, boundary)


def test_repeated_boundary_failure_requires_new_control_scope():
    plan = {'tool_candidates': [{'candidate_id': 'c', 'source_ref': 'tool:t001',
             'disposition': 'select', 'optimization': brief()}]}
    pending = [{'tool_id': 't001', 'failed_optimization': brief()}]
    with pytest.raises(ValueError, match='repeated failed boundary'):
        validate_optimization_plan(plan, pending)
    changed = copy.deepcopy(plan)
    changed['tool_candidates'][0]['optimization']['input_names'].append('history')
    assert validate_optimization_plan(changed, pending) is changed


def test_handoff_cannot_claim_already_owned_control():
    value = {'action': 'boundary_repair', 'evidence': 'call', 'reason': 'missing control',
             'evidence_refs': ['c1'], 'missing_inputs': [], 'missing_output_control': ['numerical choice'],
             'required_source_region': 'policy.py:1-1'}
    with pytest.raises(ValueError, match='already belongs'):
        validate_handoff(value, evidence_ids={'c1'}, source='target = compute(x)', optimization=brief())
    with pytest.raises(ValueError, match='exact actual evidence'):
        validate_handoff(value | {'evidence_refs': ['invented']}, evidence_ids={'c1'})


def test_handoffs_are_not_replay_closure_and_rejected_candidates_can_complete(tmp_path):
    obligation = InnerObligation(tmp_path / 'obligation.json', 'S', 1, True)
    sessions = {'t001': {'status': 'boundary_failed', 'submissions': [{'status': 'complete'}],
                         'closure_status': 'boundary_failed', 'offline_replay_reports': {}}}
    state = obligation.finish(sessions, [], eligible_targets=['t001'])
    assert state['status'] == 'inner_incomplete' and state['completed_sessions'] == 0
    sessions['t001'].update(status='no_improvement', closure_status='completed',
                            offline_replay_reports={'rejected_candidate': 'report.json'})
    state = obligation.finish(sessions, [], eligible_targets=['t001'])
    assert state['status'] == 'completed' and state['valid_changed_sessions'] == 0


def test_preflight_cannot_count_calibration_only_inputs(tmp_path):
    from policies.ours.campaign import OursCampaign
    from policies.ours.scheduler import Budget
    from policies.ours.registry import tool_view
    from .test_branch_invariants import bundles, dataset
    workspace, base, _ = bundles(tmp_path)
    data = dataset(tool_view(base, 't', 't001'), values=(2,))
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = resolve_method({'inner_mode':'critic'})
    controller.seeds = {'development': [1, 2, 3, 4]}
    controller._probe = lambda *args: False
    context = {'archive': data, 'task': {'task_id': 't'}, 'root': tmp_path / 'task', 'workspace': workspace}
    with pytest.raises(ValueError, match='training-side'):
        controller._preflight_scaffold(context, base,
            {'tool_targets': [{'tool_id': 't001', 'optimization': brief()}]}, {}, 1,
            Budget(tmp_path / 'budget.json', {'scaffold': 1, 'probe': 0}))


def test_full_campaign_hides_calibration_raw_data_and_simulator_scratch(tmp_path):
    from .helpers import FixtureExecutor
    from .test_integration import run_fixture
    from policies.ours.artifacts import read_json
    from robolab.benchmark.aspire_execution import write_json
    from robolab.benchmark.readonly_evidence import task_tmp_root, reference_bindings

    secret = 'CALIBRATION_CANARY_ONLY'
    class Executor(FixtureExecutor):
        def evaluate(self, codes, seeds, output, phase, **kwargs):
            result = super().evaluate(codes, seeds, output, phase, **kwargs)
            if phase == 'ours_development':
                for row in result['candidates']:
                    for trial in row['trials']:
                        artifact = Path(trial['artifact_dir'])
                        (artifact / 'stdout.txt').write_text(secret if trial['instance_id'] in (2, 4) else 'training observation')
                        if trial['instance_id'] in (2, 4) and trial.get('program_workspace'):
                            directory = self.task_tmp / Path(trial['program_workspace']).relative_to('/tmp')
                            for path in directory.glob('outputs/ours_trace/calls/*/*.json'):
                                call = read_json(path)
                                call['inputs']['items']['private_calibration_marker'] = secret
                                write_json(path, call)
            return result
    _, root, report = run_fixture(tmp_path, executor=Executor, settings={'outer_rounds': 1})
    task = root / 'tasks/task_03_banana_plate'
    archive = read_json(task / 'archive.json')
    assert secret in json.dumps(archive)
    assert {e['seed'] for e in archive['executions']} == {1, 2, 3, 4}
    assert report['mechanism_acceptance']['passed']
    for role in (task / 'actors').iterdir():
        workspace = role / 'workspace'
        assert task_tmp_root(workspace).resolve() != (task / 'tmp').resolve()
        assert (task / 'tmp').resolve() not in reference_bindings(workspace)
        assert not (workspace / 'inputs/research').exists()
        assert not (workspace / 'inputs/analyze_evosearch_traces.py').exists()
        for folder in ('inputs', 'evidence'):
            for path in (workspace / folder).rglob('*'):
                if path.is_file() and path.suffix in ('.json', '.txt', '.md', '.py'):
                    assert secret not in path.read_text(), str(path)
    actor = task / 'actors/actor/workspace'
    feedback = read_json(actor / 'inputs/outer_001_plan_context.json')
    assert {e['seed'] for e in feedback['development']['executions']} == {1, 3}

"""Unavailable evidence must not prevent an exercised development step."""
from types import SimpleNamespace

import pytest

from policies.ours.artifacts import read_json, write_json
from policies.ours.campaign import OursCampaign
from policies.ours.config import resolve_method
from policies.ours.registry import tool_view
from policies.ours.scheduler import Budget, admit, InnerObligation
from policies.ours.inner.loop import PrivilegedInnerLoop
from .test_branch_invariants import bundles, dataset


def fixture(tmp_path, training=True):
    workspace, base, _ = bundles(tmp_path)
    a = dataset(tool_view(base, 't', 't001'), values=(5,))
    b = dataset(tool_view(base, 't', 't002'), values=(1,) if training else (6,))
    archive = {key: a[key] + b[key] for key in ('cases', 'executions')}
    for case in archive['cases']:
        case['privileged_status'] = 'captured'
    controller = OursCampaign.__new__(OursCampaign)
    controller.settings = resolve_method({'inner_mode': 'privileged'})
    controller.seeds = {'development': [1, 2, 3, 4]}
    controller._probe = lambda *args: False
    context = {'archive': archive, 'task': {'task_id': 't'}, 'root': tmp_path/'task',
               'workspace': workspace, 'ledger': SimpleNamespace(priorities=lambda: {})}
    plan = {'tool_targets': [{'tool_id': tid, 'failure_hypothesis': 'fixture',
                              'evidence_refs': ['execution1'], 'depends_on': [],
                              'optimization': {'input_names': ['x']}} for tid in ('t001', 't002')]}
    budget = Budget(tmp_path/'budget.json', {'scaffold': 1, 'probe': 0, 'policy': 0})
    return controller, context, base, plan, budget


@pytest.mark.parametrize('stage_recorded', [False, True])
def test_resumed_preflight_reuses_reserved_scaffold_evidence(tmp_path, stage_recorded):
    controller, context, base, plan, budget = fixture(tmp_path)
    captured = context['archive']
    stage = 'outer_001_scaffold_control'
    budget.reserve(stage, 'scaffold')
    if stage_recorded:
        write_json(context['root']/'stage_index.json', {'stages': {
            stage: {'candidates': [base['version']], 'seeds': [1, 2, 3, 4]}}})
    restored = Budget(budget.path, budget.limits)
    assert restored.remaining('scaffold') == 0
    context['archive'] = {'cases': [], 'executions': []}
    reused = []

    def replay_cached(ctx, candidates, name):
        assert candidates == {base['version']: base}
        reused.append(name)
        ctx['archive'] = captured

    controller._execute_archive = replay_cached
    controller._probe = lambda *args: pytest.fail('resume must not replace cached evidence with a new probe')
    controller._preflight_scaffold(context, base, plan, {}, 1, restored)
    assert reused == [stage]
    assert context['archive'] is captured
    assert list(restored.state['events']) == [stage]


@pytest.mark.parametrize('probes', [0, 1])
def test_revised_scaffold_uses_existing_probe_budget_without_rebinding_old_stage(tmp_path, probes):
    controller, context, base, plan, _ = fixture(tmp_path)
    captured = context['archive']
    context['archive'] = {'cases': [], 'executions': []}
    stage = 'outer_001_scaffold_control'
    original = {'stages': {stage: {'candidates': ['previous_scaffold'], 'seeds': [1, 2, 3, 4]}}}
    write_json(context['root']/'stage_index.json', original)
    budget = Budget(tmp_path/'revised_budget.json', {'scaffold': 1, 'probe': probes})
    budget.reserve(stage, 'scaffold')
    executions = []

    def execute(ctx, candidates, name, *, probe=False):
        assert probe and '_probe_' in name
        assert candidates == {base['version']: base}
        executions.append(name)
        ctx['archive'] = captured

    controller._execute_archive = execute
    del controller._probe  # Use the production bounded probe implementation.
    if probes:
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)
        assert len(executions) == 1
        assert budget.remaining('probe') == 0
    else:
        with pytest.raises(ValueError, match='preflight execution budget exhausted'):
            controller._preflight_scaffold(context, base, plan, {}, 1, budget)
        assert executions == []
    assert read_json(context['root']/'stage_index.json') == original
    assert budget.remaining('scaffold') == 0


def test_available_target_can_reach_routing_despite_non_development_sibling(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    controller._preflight_scaffold(context, base, plan, {}, 1, budget)
    availability = read_json(context['root']/'extractions/outer_001_availability.json')
    assert availability['ready_tool_ids'] == ['t002']
    assert availability['deferred_tool_ids'] == ['t001']
    assert controller._ensure_actionable_targets(context, base, plan, 1, budget) == plan
    assert context['eligible_tool_ids'] == ['t002']
    assert availability['package_eligible_tool_ids'] == context['eligible_tool_ids']
    # Historical samples and package investigation eligibility are distinct.
    # The agent's priority decides which goal consumes the single slot.
    plan['tool_targets'][1]['priority'] = 0
    plan['tool_targets'][0]['priority'] = 1
    controller.settings['tool_candidates_per_outer'] = 1
    assert controller._ensure_actionable_targets(context, base, plan, 1, budget) == plan
    admitted, deferred = admit(plan['tool_targets'], base['registry'], 1,
                               eligible=context['eligible_tool_ids'])
    assert [t['tool_id'] for t in admitted] == ['t002']
    assert [t['tool_id'] for t in deferred] == ['t001']
    assert deferred[0]['reason'] == 'no usable training-side replay/privileged evidence in current scaffold'
    # The explicitly deferred sibling must not make a completed real session
    # count as an incomplete round or consume the only available tool slot.
    result = InnerObligation(tmp_path/'obligation.json', base['version'], 1, True).finish(
        {'t002': {'status': 'exploration', 'submissions': [{}], 'closure_status': 'completed',
                  'offline_replay_reports': {'candidate': 'report.json'}}}, [], eligible_targets=['t002'])
    assert result['status'] == 'completed'


def test_no_training_target_still_requires_preparation_repair(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path, training=False)
    with pytest.raises(ValueError, match='training-side'):
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)
    assert 'preflight_scaffold' not in context


def test_actual_reference_mismatch_is_not_hidden_by_a_ready_sibling(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    controller._verify_reference_calls = lambda *args: {
        't001': {'status': 'reference_mismatch'}, 't002': {'status': 'verified'}}
    with pytest.raises(ValueError, match='reference Replay: t001'):
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)


def test_uncalled_reference_requires_own_inputs_before_isolated_direction(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    controller._verify_reference_calls = lambda *args: {
        tid: {'status': 'missing_inputs', 'cases': []} for tid in ('t001', 't002')}
    with pytest.raises(ValueError, match='no actual replay inputs: t001'):
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)
    # An exercised sibling remains available, without inventing target inputs.
    plan['tool_targets'] = [t for t in plan['tool_targets'] if t['tool_id'] == 't002']
    controller._preflight_scaffold(context, base, plan, {}, 1, budget)
    availability = read_json(context['root']/'extractions/outer_001_availability.json')
    assert not availability['ready_tool_ids']
    assert availability['package_eligible_tool_ids'] == ['t002']
    for case in context['archive']['cases']:
        case['privileged_status'] = 'missing'
    with pytest.raises(ValueError, match='no actual replay inputs: t002'):
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)


def test_available_target_must_still_capture_all_declared_public_inputs(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    plan['tool_targets'][1]['optimization']['input_names'] = ['missing']
    with pytest.raises(ValueError, match='were not captured'):
        controller._preflight_scaffold(context, base, plan, {}, 1, budget)


def test_missing_own_sidecar_cannot_borrow_sibling_truth_for_isolated_direction(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    for case in context['archive']['cases']:
        case['seed'] = 1
        if case['tool_id'] == 't001':
            case['privileged_status'] = 'missing_before'
    for execution in context['archive']['executions']:
        execution['seed'] = 1
    context['reference_validation'] = {tid: {'status': 'verified'} for tid in ('t001', 't002')}
    assert controller._ensure_actionable_targets(context, base, plan, 1, budget) is plan
    assert context['eligible_tool_ids'] == ['t002']
    admitted, deferred = admit(plan['tool_targets'], base['registry'], 1,
                               eligible=context['eligible_tool_ids'])
    assert [t['tool_id'] for t in admitted] == ['t002']
    assert [t['tool_id'] for t in deferred] == ['t001']
    assert all(c['privileged_status'] == 'missing_before'
               for c in context['archive']['cases'] if c['tool_id'] == 't001')


def test_all_teacher_sidecars_missing_cannot_skip_required_inner_loop(tmp_path):
    controller, context, base, plan, budget = fixture(tmp_path)
    for case in context['archive']['cases']:
        case['privileged_status'] = 'missing'
    context['reference_validation'] = {}
    with pytest.raises(ValueError, match='same-call privileged evidence'):
        controller._ensure_actionable_targets(context, base, plan, 1, budget)


def test_completed_session_with_unattempted_deferred_sibling_satisfies_minimum(tmp_path):
    state = InnerObligation(tmp_path/'obligation.json', 'S', 1, True).finish({
        't001': {'status': 'exploration', 'closure_status': 'completed',
                 'submissions': [{}], 'offline_replay_reports': {'candidate': 'report.json'}},
        't002': {'status': 'deferred', 'submissions': [], 'reason': 'missing matched teacher facts'},
    }, [{'tool_id': 't002', 'reason': 'missing matched teacher facts'}], eligible_targets=['t001'])
    assert state['status'] == 'completed'
    assert state['completed_sessions'] == 1
    assert state['results']['t002'] == 'deferred'


@pytest.mark.parametrize('status,closure', [('deferred', None), ('boundary_failed', 'boundary_failed')])
def test_attempted_incomplete_or_boundary_session_is_not_hidden(tmp_path, status, closure):
    state = InnerObligation(tmp_path/'obligation.json', 'S', 1, True).finish({
        't001': {'status': 'exploration', 'closure_status': 'completed',
                 'submissions': [{}], 'offline_replay_reports': {'candidate': 'report.json'}},
        't002': {'status': status, 'closure_status': closure, 'submissions': [{}]},
    }, [], eligible_targets=['t001', 't002'])
    assert state['status'] == 'inner_incomplete'


@pytest.mark.parametrize('full_success', [False, True])
def test_full_cohort_success_after_handoff_ends_obligation(tmp_path, full_success):
    sessions = {
        't001': {'status': 'boundary_failed', 'closure_status': 'boundary_failed',
                 'submissions': [{}], 'unresolved_issues': [{'action': 'boundary_repair'}]},
        't002': {'status': 'exploration', 'closure_status': 'completed',
                 'submissions': [{}], 'offline_replay_reports': {'candidate': 'report.json'},
                 'valid_replay_candidate_count': 1, 'development_complete': full_success},
    }
    state = InnerObligation(tmp_path/'obligation.json', 'S', 1, True).finish(
        sessions, [], eligible_targets=['t001', 't002'])
    assert state['status'] == ('completed' if full_success else 'inner_incomplete')
    assert state['completed_sessions'] == 1
    assert state['early_stop_after_development_success'] is full_success
    assert state['results']['t001'] == 'boundary_failed'
    assert sessions['t001']['unresolved_issues'] == [{'action': 'boundary_repair'}]


@pytest.mark.parametrize('missing', ['offline_replay_reports', 'valid_replay_candidate_count', 'closure_status'])
def test_full_success_flag_cannot_replace_completed_candidate_evaluation(tmp_path, missing):
    session = {'status': 'exploration', 'closure_status': 'completed', 'submissions': [{}],
               'offline_replay_reports': {'candidate': 'report.json'},
               'valid_replay_candidate_count': 1, 'development_complete': True}
    session.pop(missing)
    state = InnerObligation(tmp_path/'obligation.json', 'S', 1, True).finish({
        't001': {'status': 'boundary_failed', 'closure_status': 'boundary_failed', 'submissions': [{}]},
        't002': session}, [], eligible_targets=['t001', 't002'])
    assert state['status'] == 'inner_incomplete'
    assert not state['early_stop_after_development_success']


@pytest.mark.parametrize('old_scope', ['matching', 'other_version', 'other_context'])
def test_later_uncalled_rollout_keeps_only_compatible_recorded_training_calls(tmp_path, old_scope):
    _, base, _ = bundles(tmp_path)
    view = tool_view(base, 't', 't001')
    archive = dataset(view, values=(1,))
    archive['cases'][0]['privileged_status'] = 'captured'
    old = archive['executions'][0]
    latest = old | {'id': 'uncalled', 'case_ids': [], 'capture': {'tools': {'t001': {'total': 0}}}}
    if old_scope == 'other_version':
        old['version'] = 'other'
    if old_scope == 'other_context':
        old['tool_contexts'] = {'t001': {'main': 'other'}}
    archive['executions'].append(latest)
    class DeveloperReached(Exception):
        pass
    def workspace(*args):
        raise DeveloperReached('compatible teacher-backed inputs reached development')
    owner = SimpleNamespace(settings={'max_cases': 32}, seeds={'development': [1, 2, 3, 4]},
                            workspace=workspace, coordinated=lambda: False, _developer_seeds=lambda: [1, 2, 3, 4], _probe=lambda *args: False,
                            _finish_session=lambda ctx, number, session, final: session.state)
    ctx = {'root': tmp_path/'task', 'task': {'task_id': 't'}, 'archive': archive,
           'reference_validation': {'t001': {'status': 'verified'}}}
    target = {'tool_id': 't001'}
    budget = Budget(tmp_path/'budget.json', {'probe': 0})
    if old_scope == 'matching':
        with pytest.raises(DeveloperReached):
            PrivilegedInnerLoop(owner).run(ctx, 1, base, target, budget)
    else:
        result = PrivilegedInnerLoop(owner).run(ctx, 1, base, target, budget)
        assert result['status'] == 'deferred'

"""A success before the optimized step cannot validate that step's algorithm."""
from policies.ours.inner.loop import candidate_interventions
from policies.ours.inner.selection import paired, select


def cohort(version, success):
    return {'candidate': version, 'complete': True,
            'trials': [{'instance_id': seed, 'task_completed': seed in success,
                        'reward': float(seed in success)} for seed in (1, 3)]}


def execution(version, seed, total, *, complete=True):
    return {'id': f'{version}-{seed}', 'version': version, 'seed': seed,
            'capture': {'complete': complete, 'recording_errors': [],
                        'tools': {'t001': {'total': total}} if total is not None else {}}}


def report(comparison):
    return {'identity': {k: k for k in ('baseline_tool', 'data', 'checks', 'contexts')},
            'rows': [{'baseline_reproducible': True, 'diagnostics': {}, 'unknowns': []}],
            'tool_errors': [], 'hard_errors': [], 'candidate_valid_count': 1,
            'live_status': 'complete', 'live_comparison': comparison}


def test_banana_like_uncalled_success_remains_exploration_and_keeps_raw_outcome():
    old, new = cohort('old', set()), cohort('new', {1})
    records = [execution('old', 1, 1), execution('old', 3, None),
               execution('new', 1, None), execution('new', 3, None)]
    comparison = paired(old, new, tool_id='t001', executions=records)
    assert comparison['success_gain'] == 1
    target = comparison['target_execution']
    assert target['calls_by_seed']['candidate'] == {'1': 0, '3': 0}
    assert target['unexercised_gained_seeds'] == [1]
    assert target['supported_success_gain'] == 0
    choice = select({'uncalled': report(comparison)})
    assert choice['status'] == 'exploration'
    assert choice['evaluation_status'] == 'target_not_exercised'


def test_larger_total_gain_wins_while_uncalled_attribution_remains_explicit():
    old, new = cohort('old', set()), cohort('new', {1, 3})
    common = [execution('old', 1, 1), execution('old', 3, 1)]
    uncalled = paired(old, new, tool_id='t001', executions=common +
                      [execution('new', 1, 0), execution('new', 3, 0)])
    called = paired(old, cohort('new', {1}), tool_id='t001', executions=common +
                    [execution('new', 1, 1), execution('new', 3, 1)])
    choice = select({'uncalled': report(uncalled), 'called': report(called)})
    assert choice['selected'] == 'uncalled' and choice['evaluation_status'] == 'target_not_exercised'
    assert 'some_success_gains_did_not_execute_target' in choice['risks']


def test_incomplete_or_ambiguous_recorder_is_unknown_and_regressions_remain_visible():
    old, new = cohort('old', {3}), cohort('new', {1})
    records = [execution('new', 1, None, complete=False), execution('new', 3, 1),
               execution('new', 3, 2)]
    comparison = paired(old, new, tool_id='t001', executions=records)
    assert comparison['target_execution']['calls_by_seed']['candidate'] == {'1': None, '3': None}
    assert comparison['regressed_seeds'] == [3]
    assert select({'candidate': report(comparison)})['selected'] == 'candidate'
    assert comparison['execution_ids_by_seed']['candidate'] == {'1': 'new-1', '3': None}


def test_interventions_keep_zero_target_calls_and_exclude_other_tools_and_seeds():
    base = {'tool_id': 't001', 'contexts': {'main': 'context'}}
    def row(version, seed, ids, tools):
        return execution(version, seed, None) | {'case_ids': ids,
               'tool_contexts': {'t001': base['contexts']},
               'capture': {'complete': True, 'tools': tools}}
    archive = {'executions': [row('new', 1, ['sibling'], {'t002': {'total': 1}}),
                              row('new', 2, ['hidden'], {'t001': {'total': 1}}),
                              row('old', 3, ['old'], {'t001': {'total': 1}})],
               'cases': [{'id': 'sibling', 'tool_id': 't002', 'context_id': 'other'},
                         {'id': 'hidden', 'tool_id': 't001', 'context_id': 'context'},
                         {'id': 'old', 'tool_id': 't001', 'context_id': 'context'}]}
    data = candidate_interventions(archive, base, {'new'}, {1, 3})
    assert data['cases'] == []
    assert len(data['executions']) == 1
    assert data['executions'][0]['seed'] == 1
    assert data['executions'][0]['target_total'] == 0


def test_paired_publication_excludes_older_same_seed_baselines():
    base = {'tool_id': 't001', 'contexts': {'main': 'context'}}
    def row(eid, version, seed):
        return execution(version, seed, 0) | {'id': eid, 'case_ids': [],
                                              'tool_contexts': {'t001': base['contexts']}}
    archive = {'cases': [], 'executions': [row('old-baseline', 'base', 1),
        row('fresh-baseline', 'base', 1), row('fresh-candidate', 'new', 1),
        row('calibration', 'base', 2), row('unpaired-candidate', 'new', 3)]}
    exact = {'fresh-baseline', 'fresh-candidate', 'calibration'}
    data = candidate_interventions(archive, base, {'base', 'new'}, {1, 3}, execution_ids=exact)
    assert {e['id'] for e in data['executions']} == {'fresh-baseline', 'fresh-candidate'}
    assert candidate_interventions(archive, base, {'base', 'new'}, {1, 3}, execution_ids=set())['executions'] == []


def test_four_seed_total_gain_wins_despite_lost_seed_and_local_call_subset():
    def four(version, success):
        return {'candidate': version, 'complete': True,
                'trials': [{'instance_id': seed, 'task_completed': seed in success,
                            'reward': float(seed in success)} for seed in range(1, 5)]}
    old = four('old', {1})
    baseline = [execution('old', seed, 1) for seed in range(1, 5)]
    stronger = paired(old, four('stronger', {2, 3, 4}), tool_id='t001',
        executions=baseline + [execution('stronger', seed, int(seed == 1)) for seed in range(1, 5)])
    weaker = paired(old, four('weaker', {1, 2}), tool_id='t001',
        executions=baseline + [execution('weaker', seed, 1) for seed in range(1, 5)])
    assert stronger['regressed_seeds'] == [1]
    assert stronger['target_execution']['supported_success_gain'] == -1
    assert select({'stronger': report(stronger), 'weaker': report(weaker)})['selected'] == 'stronger'
    assert select({'stronger': report(stronger)})['status'] == 'provisional'
    incomplete = paired(old, four('bad', {1, 2, 3, 4}) | {'complete': False})
    assert select({'incomplete': report(incomplete)})['selected'] is None


def test_compare_actual_candidate_totals_when_reset_baseline_outcomes_vary():
    # The same frozen scaffold can have different physical outcomes on rerun.
    # 3/4 must beat 2/4 even when their paired gains are 0 and +2 respectively.
    def four(version, successes):
        return {'candidate': version, 'complete': True,
            'trials': [{'instance_id': seed, 'task_completed': seed in successes,
                       'reward': float(seed in successes)} for seed in range(1, 5)]}
    lower = paired(four('base', set()), four('lower', {1, 2}))
    higher = paired(four('base', {1, 2, 3}), four('higher', {2, 3, 4}))
    assert lower['success_gain'] == 2 and higher['success_gain'] == 0
    assert select({'lower': report(lower), 'higher': report(higher)})['selected'] == 'higher'

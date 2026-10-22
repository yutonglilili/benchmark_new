import pytest

from policies.ours import selection as s


def row(successes):
    return {'complete':True,'trials':[{'instance_id':i,'task_completed':i in successes} for i in range(1,5)],
            'success_count':len(successes),'reward_sum':float(len(successes)),'execution_success_count':4}


def test_tool_success_gain_uses_total_success_over_a_single_scaffold_seed_loss():
    rows={'initial':row(set()),'S':row({1,2}),'C':row({1,3,4})}
    assert s.promote('initial',rows)=='C'
    assert s.promote('initial',rows,scaffold_id='S',tool_candidates=['C'])=='C'


def test_tool_can_gain_without_losing_either_known_baseline():
    rows={'initial':row({1}),'S':row({1,2}),'C':row({1,2,3})}
    assert s.promote('initial',rows,scaffold_id='S',tool_candidates=['C'])=='C'
    rows['C']=row({2,3,4})
    assert s.promote('initial',rows,scaffold_id='S',tool_candidates=['C'])=='C'


def test_missing_or_incomplete_scaffold_cannot_certify_tool_promotion():
    rows={'initial':row(set()),'C':row({1,2,3})}
    with pytest.raises(ValueError,match='paired scaffold'):
        s.promote('initial',rows,scaffold_id='S',tool_candidates=['C'])
    rows['S']=row(set())|{'complete':False}
    assert s.promote('initial',rows,scaffold_id='S',tool_candidates=['C'])=='initial'


def test_aggregate_selection_keeps_gain_despite_seed_swap_by_default():
    rows = {'initial': row({4}), 'S': row(set()), 'C': row({1, 2})}
    assert s.promote('initial', rows, scaffold_id='S', tool_candidates=['C']) == 'C'
    assert s.retain_candidate(rows['initial'], rows['C'], allow_tie=True)
    assert not s.retain_candidate(rows['C'], rows['initial'])


def test_aggregate_selection_still_requires_complete_matching_cohort_and_scaffold():
    baseline = row({4})
    candidate = row({1, 2})
    assert not s.retain_candidate(baseline, candidate | {'complete': False})
    assert not s.retain_candidate(baseline, candidate | {'trials': candidate['trials'][:3]})
    rows = {'initial': baseline, 'S': row(set()) | {'complete': False}, 'C': candidate}
    assert s.promote('initial', rows, scaffold_id='S', tool_candidates=['C']) == 'initial'


def test_aggregate_selection_uses_reward_for_equal_success_and_retains_validation_tie():
    baseline = row({4})
    candidate = row({1}) | {'reward_sum': 2.0}
    assert s.retain_candidate(baseline, candidate)
    candidate['reward_sum'] = baseline['reward_sum']
    assert not s.retain_candidate(baseline, candidate)
    assert s.retain_candidate(baseline, candidate, allow_tie=True)

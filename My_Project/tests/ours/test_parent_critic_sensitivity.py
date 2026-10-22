"""Earlier baseline gains must not mask a later Critic blind spot."""
import copy
import pytest
from policies.ours.feedback import critic_revision_reason


def report(output, distance, case_id='train'):
    return {'identity': {'baseline_tool': 'f0', 'critic': 'epoch', 'data': 'data'},
            'calibrated': False, 'rows': [{'case_id': case_id, 'status': 'replayed',
                'hard_errors': [], 'baseline_reproducible': True, 'output_changed': True,
                'candidate_output': {'pose': output}, 'candidate': {'status': 'pass'},
                'metric_deltas': {'distance': distance, 'finite': 0.}}]}


SPEC = {'metrics': {'distance': {'direction': 'max'}, 'finite': {'direction': 'constraint'}}}


def test_old_gain_does_not_hide_new_training_output_change():
    old, new = report([1,0,0], 0.4), report([1,0.2,0], 0.4 + 1e-16)
    snapshot = copy.deepcopy((old,new))
    assert critic_revision_reason(new,SPEC,{'train'},0.5) is None
    reason = critic_revision_reason(new,SPEC,{'train'},0.5,parent_report=old)
    assert 'search parent' in reason and 'baseline remains unchanged' in reason
    assert (old,new) == snapshot


def test_responsive_parent_metric_or_same_output_does_not_trigger():
    old = report([1,0,0],0.4)
    assert critic_revision_reason(report([1,0.2,0],0.5),SPEC,{'train'},0.5,parent_report=old) is None
    assert critic_revision_reason(report([1,0,0],0.4),SPEC,{'train'},0.5,parent_report=old) is None


def test_private_only_changes_are_not_used_for_feedback():
    old,new = report([1,0,0],0.4),report([1,0,0],0.4)
    old['rows'] += report([1,0,0],0.4,'calibration')['rows']
    new['rows'] += report([1,0.2,0],0.4,'calibration')['rows']
    assert critic_revision_reason(new,SPEC,{'train'},0.5,parent_report=old) is None


@pytest.mark.parametrize('field',['baseline_tool','critic','data'])
def test_cross_epoch_or_baseline_reports_are_rejected(field):
    old,new = report([1,0,0],0.4),report([1,0.2,0],0.4)
    old['identity'][field]='other'
    with pytest.raises(ValueError,match='same fixed baseline'):
        critic_revision_reason(new,SPEC,{'train'},0.5,parent_report=old)


def test_unreproduced_parent_is_not_a_sensitivity_reference():
    old,new = report([1,0,0],0.4),report([1,0.2,0],0.4)
    old['rows'][0]['baseline_reproducible']=False
    assert critic_revision_reason(new,SPEC,{'train'},0.5,parent_report=old) is None

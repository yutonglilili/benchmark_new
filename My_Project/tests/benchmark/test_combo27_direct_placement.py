import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo27_direct_placement_candidate import HELPER, placement_helper


def controller(*, lose_contact=False, joint_jump=False, other_arm=False, track=True, helper=HELPER):
    state = {'position': np.zeros(3), 'joints': np.zeros(20), 'moves': 0}
    def ik(position, quaternion, **kwargs):
        state['requested'] = np.array(position)
        goal = state['joints'].copy()
        goal[4] += .4 if joint_jump else .01
        if other_arm:
            goal[10] += .1
        return goal
    def execute(goal, **kwargs):
        state['moves'] += 1
        state['joints'] = goal.copy()
        if track:
            state['position'] = state['requested'].copy()
        return True
    namespace = dict(np=np, math=math, Rotation=Rotation,
        check_object_in_hand=lambda **kw: not (lose_contact and state['moves']),
        get_current_eef_pose=lambda **kw: (state['position'].copy(), [0, 0, 0, 1]),
        get_current_joint_positions=lambda: state['joints'].copy(),
        solve_ik=ik, move_to_joint_positions=execute,
        to_wxyz=lambda q: np.roll(q, 1))
    exec(helper, namespace)
    return namespace['combo27_direct_placement'], state


def test_contact_loss_aborts_before_the_next_waypoint():
    move, state = controller(lose_contact=True)
    assert not move(([.12, 0, 0], [0, 0, 0, 1]))
    assert state['moves'] == 1


@pytest.mark.parametrize('option', ['joint_jump', 'other_arm'])
def test_ik_branch_jump_or_companion_motion_is_rejected_before_execution(option):
    move, state = controller(**{option: True})
    assert not move(([.12, 0, 0], [0, 0, 0, 1]))
    assert state['moves'] == 0


def test_joint_completion_alone_cannot_replace_measured_tcp_agreement():
    move, state = controller(track=False)
    assert not move(([.12, 0, 0], [0, 0, 0, 1]))
    assert state['moves'] == 1


def test_long_move_is_bounded_and_valid_short_move_reaches_target():
    move, state = controller()
    assert not move(([1.1, 0, 0], [0, 0, 0, 1]))
    assert state['moves'] == 0
    assert move(([.12, 0, 0], [0, 0, 0, 1]))
    assert state['moves'] == 3
    np.testing.assert_allclose(state['position'], [.12, 0, 0])


def test_short_budget_stops_after_measured_completion_without_extra_retry():
    move,state=controller(helper=placement_helper(12,8))
    assert move(([.12,0,0],[0,0,0,1]))
    assert state['moves']==3


def test_short_budget_retry_is_bounded_and_contact_loss_still_aborts():
    move,state=controller(track=False,helper=placement_helper(12,8))
    assert not move(([.12,0,0],[0,0,0,1]))
    assert state['moves']==2
    move,state=controller(lose_contact=True,helper=placement_helper(12,8))
    assert not move(([.12,0,0],[0,0,0,1]))
    assert state['moves']==1

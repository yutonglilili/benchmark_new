import math

import numpy as np
import pytest

from scripts.manual.build_combo29_approach_candidate import HELPER


def run(*, distance=.006, yaw=.07, code='NAVIGATION_EXECUTION_INTERRUPTED',
        next_action=True, lose_contact=False, confirmed=True):
    calls=[]
    first={'failure_code':code,'next_action_allowed':next_action,'success':False}
    second={'success':confirmed,'requested_goal_reached':confirmed}
    def navigate(goal):
        calls.append(goal)
        return first if len(calls)==1 else second
    namespace=dict(np=np,math=math,navigate_to_pose=navigate,
        check_object_in_hand=lambda arm: arm==0 and not (lose_contact and calls),
        get_robot_position=lambda:([distance,0,0],None,yaw))
    exec(HELPER,namespace)
    return namespace['combo29_finish_navigation']([0,0,0]),calls,first,second


@pytest.mark.parametrize('options',[
    {'distance':.051},{'yaw':.09},{'code':'GOAL_IN_COLLISION'},
    {'next_action':False},{'lose_contact':True}])
def test_retry_requires_near_pose_recoverable_status_and_retained_contact(options):
    result,calls,first,_=run(**options)
    assert result is first
    assert len(calls)==1


@pytest.mark.parametrize('confirmed',[True,False])
def test_second_navigator_result_is_returned_without_inventing_success(confirmed):
    result,calls,_,second=run(confirmed=confirmed)
    assert result is second
    assert len(calls)==2
    np.testing.assert_array_equal(calls[0],calls[1])
    assert result['success'] is confirmed

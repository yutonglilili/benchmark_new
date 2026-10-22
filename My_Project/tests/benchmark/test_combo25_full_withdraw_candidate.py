"""Complete navigation requests must retain collision failure and pose checks."""
import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo25_full_withdraw_candidate import HELPER


def run(mode='success',yaw=0.,distance=.12):
    tcp=np.array([4.,-1.,.93]);target=tcp+np.array([-distance,0.,0.])
    q=np.array([0.,0.,0.,1.]);state=[tcp.copy(),q.copy()];calls=[]
    def navigate(**kw):
        calls.append(kw)
        if mode=='exception':raise RuntimeError('planner unavailable')
        if mode=='blocked':return dict(success=False,failure_code='GOAL_IN_COLLISION')
        state[0]=target.copy()
        if mode=='partial':state[0][0]+=.04
        if mode=='rotation':state[1]=Rotation.from_euler('z',10,degrees=True).as_quat()
        return dict(success=True)
    scope=dict(np=np,math=math,Rotation=Rotation,
        get_robot_position=lambda:(np.zeros(3),None,yaw),
        get_current_eef_pose=lambda **kw:(state[0].copy(),state[1].copy()),
        check_object_in_hand=lambda **kw:not(mode=='drop'and calls),navigate_relative=navigate)
    exec(HELPER,scope)
    result=scope['combo25_base_withdraw_full_goal'](target,q,0)
    return result,calls


@pytest.mark.parametrize('yaw',[0.,1.4,-math.pi/2])
def test_complete_goal_submitted_in_robot_frame(yaw):
    result,calls=run(yaw=yaw)
    assert result and len(calls)==1
    np.testing.assert_allclose([calls[0]['forward_m'],calls[0]['lateral_m']],[-.12*math.cos(yaw),.12*math.sin(yaw)],atol=1e-12)


@pytest.mark.parametrize('mode',['blocked','partial','drop','rotation','exception'])
def test_no_failed_or_unretained_request_becomes_success(mode):
    result,calls=run(mode)
    assert not result and len(calls)==1


def test_excessive_distance_does_not_command_motion():
    assert run(distance=.41)==(False,[])


def test_already_at_goal_needs_no_navigation():
    assert run(distance=.01)==(True,[])

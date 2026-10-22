import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo_public_ik_waypoints_candidate import HELPER


def run(mode='stationary',other=False):
    target=np.array([.35,.2,1.1]);q=Rotation.from_euler('z',20,degrees=True).as_quat()
    state=dict(p=np.array([.45,.2,1.]),q=q.copy(),j=np.zeros(20),held={0:True,1:other},native=[],joint=[])
    def native(pose,**kw):
        state['native'].append(kw)
        if mode=='success':state['p']=target.copy();return True
        if mode=='exception':raise TimeoutError('planner timeout')
        if mode=='partial':state['p'][0]-=.02
        if mode=='nullspace':state['j'][4]+=.1
        if mode=='drop':state['held'][0]=False
        if mode=='other_drop':state['held'][1]=False
        return False
    def joint(position,quaternion,**kw):
        state['joint'].append((np.asarray(position),np.asarray(quaternion),kw))
        if mode!='joint_failed':state['p']=target.copy()
        if mode=='bad_orientation':state['q']=Rotation.from_euler('z',40,degrees=True).as_quat()
        return True
    s=dict(np=np,math=math,Rotation=Rotation,
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        get_current_eef_pose=lambda **kw:(state['p'].copy(),state['q'].copy()),
        get_current_joint_positions=lambda:state['j'].copy(),
        check_object_in_hand=lambda arm:state['held'][arm],move_hand=native,try_move_to=joint)
    exec(HELPER,s)
    result=s['guidance_public_waypoint']((target,q),arm=0,allow_lift=True)
    return result,state,q


def test_original_cartesian_api_success_does_not_add_joint_motion():
    result,state,_=run('success')
    assert result and len(state['native'])==1 and not state['joint']


@pytest.mark.parametrize('mode',['stationary','exception'])
def test_stationary_rejection_can_use_existing_public_joint_waypoint(mode):
    result,state,q=run(mode)
    assert result and len(state['native'])==1 and len(state['joint'])==1
    np.testing.assert_allclose(state['joint'][0][1],q[[3,0,1,2]])
    assert state['joint'][0][2]==dict(arm=0,include_lift=True,max_steps=80,settle_steps=3)


@pytest.mark.parametrize('mode',['partial','nullspace','drop'])
def test_partial_motion_or_lost_grasp_never_stacks_joint_request(mode):
    result,state,_=run(mode)
    assert not result and not state['joint']


def test_opposite_held_hand_locks_lift_in_joint_solution():
    result,state,_=run(other=True)
    assert result and state['joint'][0][2]['include_lift']is False


def test_opposite_hand_contact_loss_stops_before_joint_fallback():
    result,state,_=run('other_drop',other=True)
    assert not result and not state['joint']


@pytest.mark.parametrize('mode',['joint_failed','bad_orientation'])
def test_joint_endpoint_not_accepted_without_measured_pose_agreement(mode):
    result,state,_=run(mode)
    assert not result and len(state['joint'])==1

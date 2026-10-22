"""Compensated observation must retain the drawer, not move other joints."""
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('failure',[None,'slip','drift','ik'])
def test_compensated_view_accepts_only_retained_stationary_fixture(failure):
    state=dict(joints=np.zeros(20),tcp=np.array([.6,.25,.8]),held=True,moves=0)
    source={'position':np.ones(3)}
    def solve(position,q,arm,include_lift):
        assert arm==0 and include_lift is False
        np.testing.assert_allclose(q,[1,0,0,0])
        if failure=='ik':raise ValueError('unreachable')
        target=state['joints'].copy();target[4]=position[2]-.8
        # Returned unrelated blocks are deliberately invalid. The policy
        # must preserve the measured other arm, wheels and fingers.
        target[:3]=10;target[10:]=10
        return target
    def move(target,**kwargs):
        before=state['joints'];np.testing.assert_array_equal(target[:3],before[:3])
        np.testing.assert_array_equal(target[10:],before[10:])
        dz=target[3]-before[3]+target[4]-before[4]
        state['tcp'][2]+=dz;state['joints']=target.copy();state['moves']+=1
        if failure=='slip':state['held']=False
        if failure=='drift':state['tcp'][2]+=.025
        return True
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda arm:state['held']if arm==0 else False,
        combo_grasp_geometry=lambda name:source if state['moves']else None,
        get_current_joint_positions=lambda:state['joints'].copy(),
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),[0,0,0,1]),
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],solve_ik=solve,
        move_to_joint_positions=move,save_current_observation=lambda name:None)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo25_retained_view_public.py'
    exec(path.read_text(),scope)
    actual=scope['guidance25_visible_apple_retaining_drawer'](0)
    assert (actual is source)==(failure is None)
    assert state['moves']==(0 if failure=='ik'else 1)
    if failure is None:
        np.testing.assert_allclose(state['tcp'],[.6,.25,.8])
        assert state['joints'][3]==pytest.approx(.06)


def test_multiple_lift_increments_do_not_accumulate_fixture_drift():
    joints=np.zeros(20);state=dict(tcp=np.array([.6,.25,.8]),moves=0)
    def solve(position,q,**kwargs):
        target=joints.copy();target[4]=position[2]-.8-joints[3]
        return target
    def move(target,**kwargs):
        joints[:]=target;state['tcp'][2]=.8+joints[4]+joints[3]+.004
        state['moves']+=1;return True
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda arm:arm==0,
        get_current_joint_positions=lambda:joints.copy(),
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),[0,0,0,1]),
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],solve_ik=solve,
        move_to_joint_positions=move,save_current_observation=lambda name:None)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo25_retained_view_public.py'
    exec(path.read_text(),scope)
    assert scope['guidance25_raise_retained_carriage'](0,.18)
    assert state['moves']==3
    assert state['tcp'][2]==pytest.approx(.804)

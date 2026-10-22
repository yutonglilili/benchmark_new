"""High-pose retry requires unchanged low-pose failure and live retention."""
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo34_route_departure_candidate import HELPER as DEPARTURE
from scripts.manual.build_combo34_tighter_carry_candidate import patch_program as tighter
from scripts.manual.build_combo34_high_carry_candidate import patch_program as higher


def run(mode):
    state=[np.array([.25,.23,.85]),np.array([0.,0.,0.,1.])]
    goals=[];routes=[]
    def move(target,**kwargs):
        goals.append(np.asarray(target[0]).copy())
        if mode=='partial' and len(goals)==1:state[0][0]-=.03
        if mode=='high_success' and len(goals)==2:state[0]=np.asarray(target[0]).copy()
        if mode=='low_success':state[0]=np.asarray(target[0]).copy()
        return mode in ('high_success','low_success') and (len(goals)==2 or mode=='low_success')
    def route(destination):
        routes.append(destination)
        return dict(success=True,fresh=True)
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda **kw:not(mode=='drop'and goals)if kw['arm']==0 else False,
        get_robot_position=lambda:(np.zeros(3),None,0.),
        get_current_eef_pose=lambda **kw:(state[0].copy(),state[1].copy()),
        move_hand=move,get_room_navigation_route=route)
    code=higher(tighter(DEPARTURE+'\ndef sentinel():\n    pass\n'))
    exec(code,scope)
    result=scope['combo34_try_tighter_carry']('dining_room.transfer',dict(success=False),0)
    return result,goals,routes


def test_low_ik_rejection_can_recover_at_higher_pose():
    result,goals,routes=run('high_success')
    assert result==(dict(success=True,fresh=True),True)
    np.testing.assert_allclose(goals,[[.15,.23,.85],[.15,.23,1.05]])
    assert routes==['dining_room.transfer']


@pytest.mark.parametrize('mode',['partial','drop'])
def test_unsafe_first_attempt_never_tries_high_or_queries_route(mode):
    result,goals,routes=run(mode)
    assert result==(dict(success=False),False)
    assert len(goals)==1 and routes==[]


def test_both_unchanged_rejections_allow_existing_checked_fallback():
    result,goals,routes=run('both_blocked')
    assert result==(dict(success=False),True)
    assert len(goals)==2 and routes==[]


def test_successful_low_goal_needs_no_extra_motion():
    result,goals,routes=run('low_success')
    assert result==(dict(success=True,fresh=True),True)
    assert len(goals)==1 and len(routes)==1

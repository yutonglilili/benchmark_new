from pathlib import Path
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('mode,expected,commands',[
    ('accurate',True,0),('short',True,1),('stalled',False,1),
    ('dropped_base',False,1),('occupied',False,0),('wide_mask',False,0),
])
def test_preclose_feedback_is_bounded_and_keeps_robot_and_other_hand_fixed(mode,expected,commands):
    goal=np.array([.5,0.,.8]);q=np.array([0.,0.,0.,1.]);state={'tcp':goal.copy(),'moves':[],'base':np.zeros(3)}
    if mode in ('short','stalled','dropped_base'):state['tcp'][0]-=.0066
    joints=np.zeros(20);joints[3]=.2;joints[16:]=.044
    def move(target,*args,**kwargs):
        assert kwargs==dict(arm=0,include_lift=False,max_steps=40,settle_steps=3)
        assert np.linalg.norm(np.asarray(target)-goal)<=.012001
        state['moves'].append(np.asarray(target).copy())
        if mode!='stalled':state['tcp']=np.asarray(target)-[.0066,0.,0.]
        if mode=='dropped_base':state['base'][0]+=.01
        return False  # Acceptance is based on measured pose, not return value.
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda **kwargs:mode=='occupied',
        get_current_eef_pose=lambda **kwargs:(state['tcp'].copy(),q.copy()),
        get_current_joint_positions=lambda:joints.copy(),
        get_robot_position=lambda:(state['base'].copy(),None,0.),
        to_xyzw=lambda wxyz:np.asarray(wxyz)[[1,2,3,0]],try_move_to=move)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo25_handle_precision_public.py').read_text(),scope)
    width=.15 if mode=='wide_mask'else .02
    handle=dict(points=np.array([[.5,y,z]for y in(-width,width)for z in(.79,.81)]))
    assert scope['guidance25_align_open_handle'](goal,[1.,0.,0.,0.],handle,0)is expected
    assert len(state['moves'])==commands

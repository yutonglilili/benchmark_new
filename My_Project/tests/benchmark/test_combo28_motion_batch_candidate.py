import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo28_motion_batch_candidate import HELPER


def setup(mode='success',yaw=0.):
    start=np.array([3.,-1.,1.]);target=start+np.array([.25,-.15,0.])
    state=dict(tcp=start.copy(),q=np.array([0.,0.,0.,1.]),held=True,calls=[],fallback=[])
    def navigate(**kw):
        state['calls'].append(kw)
        if mode=='rejected':return dict(success=False,failure_code='GOAL_IN_COLLISION')
        if mode=='exception':raise RuntimeError('reject')
        state['tcp']=target.copy()
        if mode=='partial':state['tcp'][0]-=.04
        if mode=='drop':state['held']=False
        if mode=='rotation':state['q']=Rotation.from_euler('z',10,degrees=True).as_quat()
        return dict(success=True)
    def fallback(*a,**kw):state['fallback'].append((a,kw));return 'original'
    s=dict(np=np,math=math,Rotation=Rotation,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        move_tcp_with_checked_base=fallback,navigate_relative=navigate,
        check_object_in_hand=lambda **kw:state['held'],
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),state['q'].copy()),
        get_robot_position=lambda:(np.zeros(3),None,yaw))
    exec(HELPER,s)
    return s,state,target


@pytest.mark.parametrize('yaw',[0.,1.3,-math.pi/2])
def test_one_complete_displacement_not_tiny_subgoals(yaw):
    s,state,target=setup(yaw=yaw)
    assert s['move_tcp_with_checked_base'](target,[1.,0.,0.,0.],0,step_m=.04)
    assert len(state['calls'])==1 and not state['fallback']
    c,ss=math.cos(yaw),math.sin(yaw)
    np.testing.assert_allclose([state['calls'][0]['forward_m'],state['calls'][0]['lateral_m']],
                               [.25*c-.15*ss,-.25*ss-.15*c])


@pytest.mark.parametrize('mode',['rejected','partial','drop','rotation','exception'])
def test_no_failed_full_translation_is_accepted_or_retried(mode):
    s,state,target=setup(mode)
    assert not s['move_tcp_with_checked_base'](target,[1.,0.,0.,0.],0)
    assert len(state['calls'])==1 and not state['fallback']


@pytest.mark.parametrize('options',[
    dict(require_contact=False),dict(position_tolerance=.007),dict(final_step_lead=.003)])
def test_original_contact_and_precision_paths_preserved(options):
    s,state,target=setup()
    assert s['move_tcp_with_checked_base'](target,[1.,0.,0.,0.],0,**options)=='original'
    assert len(state['fallback'])==1 and not state['calls']


@pytest.mark.parametrize('options',[
    dict(maximum_distance=.1),dict(maximum_distance=float('nan')),dict(step_m=.2)])
def test_invalid_or_excessive_translation_never_commands_navigation(options):
    s,state,target=setup()
    assert not s['move_tcp_with_checked_base'](target,[1.,0.,0.,0.],0,**options)
    assert not state['calls'] and not state['fallback']

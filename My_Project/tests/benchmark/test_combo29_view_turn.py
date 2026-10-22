import math
from pathlib import Path

import numpy as np
import pytest


@pytest.mark.parametrize('correction',[.0336181640625,-.0336181640625,.18,-.18])
def test_view_turn_crosses_arrival_deadband_and_measures_actual_motion(correction):
    state={'yaw':0.,'commands':[]}
    def navigate(**kw):
        command=kw['delta_yaw'];state['commands'].append(command)
        state['yaw']+=math.copysign(max(0.,abs(command)-math.radians(3)),command)
        return dict(success=True)
    scope=dict(math=math,np=np,get_robot_position=lambda:(np.zeros(3),None,state['yaw']),
               navigate_relative=navigate)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo29_view_turn_public.py'
    exec(path.read_text(),scope)
    assert scope['guidance29_view_turn'](correction)['success']
    assert abs(state['commands'][0])<=.18
    assert state['yaw']*math.copysign(1.,correction)>=.01


@pytest.mark.parametrize('mode',['stationary','wrong_direction','collision'])
def test_view_turn_does_not_certify_failed_motion(mode):
    state={'yaw':0.}
    def navigate(**kw):
        if mode=='collision':return dict(success=False,failure_code='GOAL_IN_COLLISION')
        if mode=='wrong_direction':state['yaw']=-.1
        return dict(success=True)
    scope=dict(math=math,np=np,get_robot_position=lambda:(np.zeros(3),None,state['yaw']),
               navigate_relative=navigate)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo29_view_turn_public.py'
    exec(path.read_text(),scope)
    result=scope['guidance29_view_turn'](.034)
    assert not result['success']
    assert result['failure_code']==('GOAL_IN_COLLISION'if mode=='collision'else'VIEW_TURN_STALLED')


@pytest.mark.parametrize('translation,turn,code,expected',[
    (.0028,.06,'NAVIGATION_EXECUTION_FAILED',True),
    (.006,.06,'NAVIGATION_EXECUTION_FAILED',False),
    (0.,-.06,'NAVIGATION_EXECUTION_FAILED',False),
    (0.,.21,'NAVIGATION_EXECUTION_FAILED',False),
    (0.,.06,'GOAL_IN_COLLISION',False),
    (0.,.06,'PAYLOAD_CONTACT_LOST',False),
])
def test_partial_turn_only_allows_bounded_reobservation_without_success(translation,turn,code,expected):
    state={'position':np.zeros(3),'yaw':0.}
    def navigate(**kwargs):
        state.update(position=np.array([translation,0.,0.]),yaw=turn)
        return dict(success=False,failure_code=code)
    scope=dict(math=math,np=np,get_robot_position=lambda:(state['position'],None,state['yaw']),navigate_relative=navigate)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo29_partial_view_public.py').read_text(),scope)
    result=scope['guidance29_view_turn'](.18)
    assert result['success'] is False and result['failure_code']==code
    assert result['view_change_verified'] is expected


def test_partial_camera_turn_requests_new_scene_instead_of_lift_or_false_arrival():
    scenes=iter([None,None,{'fresh':'qualified_scene'}])
    scope=dict(math=math,np=np,check_object_in_hand=lambda **kw:False,
        guidance29_current_scene=lambda:next(scenes),
        geometry_of=lambda label:dict(position=np.array([1.,0.,0.])),
        get_robot_position=lambda:(np.zeros(3),None,0.),
        GUIDANCE29_LAST_MASK=np.pad(np.ones((10,5),dtype=bool),((50,40),(0,95))))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo29_partial_view_public.py').read_text(),scope)
    scope['guidance29_view_turn']=lambda correction:dict(success=False,failure_code='NAVIGATION_EXECUTION_FAILED',view_change_verified=True)
    assert scope['guidance29_prepare_view']()=={'fresh':'qualified_scene'}

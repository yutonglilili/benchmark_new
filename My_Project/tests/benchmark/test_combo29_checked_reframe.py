from pathlib import Path
import math
import numpy as np
import pytest


def scope():
    state={'retreats':[],'held':False,'position':np.zeros(3)}
    s=dict(math=math,np=np,check_object_in_hand=lambda **kw:state['held'],
        get_robot_position=lambda:(state['position'],None,0.),
        navigate_relative=lambda **kw:state['retreats'].append(kw)or dict(success=True))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo29_checked_reframe_public.py').read_text(),s)
    return s,state


@pytest.mark.parametrize('code,executed,held,drift,allowed',[
    ('NO_COLLISION_FREE_PATH',False,False,0.,True),
    ('GOAL_IN_COLLISION',False,False,0.,True),
    ('NAVIGATION_EXECUTION_FAILED',True,False,0.,False),
    ('PAYLOAD_CONTACT_LOST',False,False,0.,False),
    ('NO_COLLISION_FREE_PATH',False,True,0.,False),
    ('NO_COLLISION_FREE_PATH',False,False,.006,False),
    ('NO_COLLISION_FREE_PATH',None,False,0.,False),
])
def test_view_retreat_only_after_rejected_unexecuted_stationary_empty_plan(code,executed,held,drift,allowed):
    s,state=scope();state.update(held=held,position=np.array([drift,0.,0.]))
    assert s['guidance29_checked_view_retreat'](dict(failure_code=code,planner=dict(executed=executed)),np.zeros(3),0.)is allowed
    assert len(state['retreats'])==int(allowed)


def test_coarse_view_turn_allows_only_one_checked_retreat():
    s,state=scope()
    s.update(guidance29_current_scene=lambda:None,geometry_of=lambda name:dict(position=np.array([1.,.2,0.])),
        guidance29_view_turn=lambda err:dict(success=False,failure_code='NO_COLLISION_FREE_PATH',planner=dict(executed=False)))
    assert s['guidance29_prepare_view']()is None
    assert state['retreats']==[{'forward_m':-.15}]


def test_partial_coarse_turn_reobserves_without_world_pose_fallback_or_retreat():
    s,state=scope();scenes=iter([None,{'fresh':'scene'}])
    s.update(guidance29_current_scene=lambda:next(scenes),geometry_of=lambda name:dict(position=np.array([1.,.2,0.])),
        guidance29_view_turn=lambda err:dict(success=False,failure_code='NAVIGATION_EXECUTION_FAILED',view_change_verified=True))
    assert s['guidance29_prepare_view']()=={'fresh':'scene'}
    assert not state['retreats']

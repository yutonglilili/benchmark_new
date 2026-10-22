import math

import numpy as np
import pytest

from scripts.manual.build_combo28_view_hint_candidate import HELPER,hint_observer


@pytest.mark.parametrize('invalid',[None,'height','counter'])
def test_crop_is_never_receiving_geometry_and_invalid_fragments_are_not_hints(invalid):
    mask=np.zeros((16,16),dtype=bool);mask[2:13,0:6]=True
    cloud=np.array([[x,y,z]for x in (0.,.2,.4)for y in (0.,.15,.3)for z in (.9,1.05,1.2)])
    if invalid=='height':cloud[:,2]-=.5
    scope=dict(np=np,get_env_observation=lambda:(np.zeros((16,16,3)),None),
        select_visible_mask=lambda *args,**kwargs:mask,
        segment_sam3_text_prompt=lambda *args:[dict(mask=mask,score=.9)]if invalid=='counter'else[],
        get_object_pose=lambda *args,**kwargs:(np.median(cloud,0),[1.,0.,0.,0.],np.ptp(cloud,0),cloud,None),
        geometry_of=lambda name:dict(points=np.tile([0.,0.,.85],(12,1))),
        _PERCEPTION_LABELS={},_log=lambda text:None)
    exec(hint_observer(),scope)
    assert scope['combo_open_cabinet_geometry']()is None
    assert ('COMBO_RECEIVING_CABINET_VIEW_HINT'in scope)==(invalid is None)


@pytest.mark.parametrize('fresh_valid',[True,False])
def test_hint_only_turns_and_returns_independent_fresh_observation(fresh_valid):
    calls=[];fresh={'qualified':'fresh full cabinet'}if fresh_valid else None
    def turn(goal):calls.append(goal);return dict(requested_goal_reached=True)
    scope=dict(np=np,math=math,COMBO_RECEIVING_CABINET_VIEW_HINT=np.array([1.,1.,1.]),
        get_robot_position=lambda:([0.,0.,0.],None,0.),
        check_object_in_hand=lambda arm:True,navigate_to_pose=turn,
        save_current_observation=lambda name:None,combo_query=lambda name:fresh)
    exec(HELPER,scope)
    assert scope['combo28_observe_cabinet_from_hint'](dict(arm=0))is fresh
    np.testing.assert_allclose(calls,[[0.,0.,math.pi/4]])
    assert 'COMBO_RECEIVING_CABINET_VIEW_HINT'not in scope

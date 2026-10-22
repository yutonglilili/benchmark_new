from pathlib import Path
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


def scope(mode='success'):
    state={'q':np.array([0.,0.,0.,1.]),'moves':[],'routes':[],'saved':[]}
    def move(pose,**kw):
        state['moves'].append(kw)
        if mode=='blocked':return False
        state['q']=np.asarray(pose[1]);return True
    s=dict(np=np,math=math,Rotation=Rotation,guidance_carry=lambda held:True,
        check_object_in_hand=lambda arm:arm==0,
        get_current_eef_pose=lambda **kw:(np.array([.36,.25,1.17]),state['q']),
        get_robot_position=lambda:(np.zeros(3),None,0.),move_hand=move,
        get_room_context=lambda:dict(current_room='kitchen',destinations_world_xyyaw={
            'living_room':{'observation_1':[1.,1.,0.]}}),
        get_room_navigation_route=lambda name:state['routes'].append(name)or dict(
            success=True,footprint_scope='body',goal_pose_world_xyyaw=[1.,1.,0.]),
        navigate_to_pose=lambda route:dict(requested_goal_reached=False,
            failure_code='PAYLOAD_CONTACT_LOST'),
        save_current_observation=lambda name:state['saved'].append(name))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo31_vertical_transport_public.py').read_text(),s)
    return s,state


def test_package_projects_upward_using_public_planned_motion():
    s,state=scope()
    assert s['guidance_carry'](dict(arm=0,index='public_side_edge'))
    np.testing.assert_allclose(Rotation.from_quat(state['q']).apply([1.,0.,0.]),[0.,0.,1.],atol=1e-8)
    assert len(state['moves'])==2 and all(x['allow_lift']for x in state['moves'])
    assert s['guidance_carry'](dict(arm=0,index='public_side_edge'))
    assert len(state['moves'])==2


def test_failed_vertical_plan_is_not_forced_through_joint_fallback():
    s,state=scope('blocked')
    assert not s['guidance_carry'](dict(arm=0,index='public_side_edge'))
    assert len(state['moves'])==1


def test_other_grasp_postures_keep_original_carry_behavior():
    s,state=scope()
    assert s['guidance_carry'](dict(arm=0,index='other'))
    assert not state['moves']


def test_contact_loss_stops_before_replanning_and_preserves_route_mapping():
    s,state=scope();received=[]
    def nav(route):
        received.append(route)
        return dict(requested_goal_reached=False,failure_code='PAYLOAD_CONTACT_LOST')
    s['navigate_to_pose']=nav
    assert not s['enter_room']('living_room',observe=True)
    assert state['routes']==['living_room.observation_1']
    assert received[0]['footprint_scope']=='body'
    assert len(state['saved'])==1

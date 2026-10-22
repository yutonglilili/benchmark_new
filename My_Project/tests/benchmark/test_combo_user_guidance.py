"""Action ordering and failure gates for the user-directed public policies."""
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo_user_guidance_candidate import horizontal_entry_height

HELPERS = Path(__file__).resolve().parents[2]/'scripts/manual/combo_user_guidance_public.py'


@pytest.mark.parametrize('cleared',[False,True])
def test_cleared_package_single_plan_keeps_same_final_carry_target(cleared):
    from scripts.manual.build_combo31_single_carry_candidate import extension
    s,state=scope();state['tcp']=np.array([.42,.10,1.13])
    exec(extension(HELPERS.read_text()),s)
    held=dict(arm=0,index='public_side_edge',source_withdrawn=cleared,lift_done=True)
    assert s['guidance_carry'](held)
    assert len(state['moves'])==(1 if cleared else 3)
    np.testing.assert_allclose(state['tcp'],[.36,.27,1.13])


def test_cleared_package_single_plan_still_rejects_contact_loss():
    from scripts.manual.build_combo31_single_carry_candidate import extension
    s,state=scope();state['tcp']=np.array([.42,.10,1.13])
    exec(extension(HELPERS.read_text()),s)
    def lost(position,q,arm):
        state['held']=False
        return False
    s['guidance_checked_hand']=lost
    assert not s['guidance_carry'](dict(arm=0,index='public_side_edge',
        source_withdrawn=True,lift_done=True))


def scope():
    state = dict(tcp=np.array([.65, .25, .8]), q=np.array([0., 0., 0., 1.]),
                 held=True, moves=[], homes=[], lift=.34, other_held=False)
    def move(pose, **kwargs):
        state['moves'].append((np.asarray(pose[0]).copy(), np.asarray(pose[1]).copy(), kwargs))
        state['tcp'], state['q'] = np.asarray(pose[0]).copy(), np.asarray(pose[1]).copy()
        return True
    s = dict(np=np, math=math, Rotation=Rotation, GUIDANCE_EMPTY_HOME={},
        check_object_in_hand=lambda arm: state['held'] if arm == 0 else state['other_held'],
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(), state['q'].copy()),
        get_robot_position=lambda:(np.zeros(3), None, 0.), move_hand=move,
        get_current_joint_positions=lambda:np.r_[np.zeros(3),state['lift'],np.zeros(16)],
        GUIDANCE_RAW_HOME=lambda **kw: state['homes'].append(kw) or True,
        _log=lambda *a:None,save_current_observation=lambda *a:None,
        to_xyzw=lambda q: np.asarray(q)[[1, 2, 3, 0]],
        to_wxyz=lambda q: np.asarray(q)[[3, 0, 1, 2]])
    exec(HELPERS.read_text(), s)
    return s, state


def test_loaded_home_never_calls_empty_home_and_is_above_front():
    s, state = scope()
    assert s['guidance_home'](arm=0)
    assert not state['homes']
    np.testing.assert_allclose(state['tcp'], [.36, .27, 1.05])
    first = state['moves'][0][0]
    assert .36 < first[0] < .65
    assert .8 < first[2] < 1.05


def test_empty_home_records_proprioception_then_payload_offset():
    s, state = scope(); state['held'] = False
    assert s['guidance_home'](arm=0, max_steps=300)
    assert state['homes'] == [dict(arm=0, max_steps=300)]
    state['held'] = True
    assert s['guidance_home'](arm=0)
    np.testing.assert_allclose(state['tcp'], [.73, .25, .9])
    assert len(state['homes']) == 1


def test_empty_home_height_recomputed_after_lift_changes():
    s,state=scope();state.update(held=False,lift=.45,tcp=np.array([.285,.25,1.182]))
    assert s['guidance_home'](arm=0)
    state.update(held=True,lift=.193,tcp=np.array([.65,.25,1.025]))
    assert s['guidance_home'](arm=0)
    assert state['tcp'][2]==pytest.approx(1.025)
    assert all(m[0][2]<1.03 for m in state['moves'])


def test_high_carry_folds_in_before_requesting_full_height():
    s,state=scope();state.update(held=False,lift=.45,tcp=np.array([.285,.25,1.182]))
    assert s['guidance_home'](arm=0)
    state.update(held=True,lift=.46,tcp=np.array([.558,.03,1.026]))
    assert s['guidance_carry']({'arm':0})
    first=state['moves'][0][0]
    assert first[0]<.558 and first[2]<1.15
    assert state['moves'][-1][0][2]==pytest.approx(1.292)


def test_route_recovery_does_not_repeat_validated_carry_after_lift_changes():
    s,state=scope();state.update(held=False,lift=.45,tcp=np.array([.285,.25,1.182]))
    assert s['guidance_home'](arm=0)
    state.update(held=True,lift=.11,tcp=np.array([.55,.03,.54]))
    assert s['guidance_carry']({'arm':0})
    count=len(state['moves']);state['lift']=.45
    assert s['guidance_carry']({'arm':0})
    assert len(state['moves'])==count
    route=dict(success=False,failure_code='NO_COLLISION_FREE_ROOM_ROUTE')
    result,verified=s['guidance_route_carry']('dining_room.transfer',route,0)
    assert result is route and verified and len(state['moves'])==count


def test_empty_home_clears_previous_payload_pose_memory():
    s,state=scope();assert s['guidance_carry']({'arm':0})
    assert 0 in s['GUIDANCE_CARRY_LAST']
    state['held']=False
    assert s['guidance_home'](arm=0)
    assert 0 not in s['GUIDANCE_CARRY_LAST']


def test_carry_uses_retained_coarse_endpoint_without_weakening_grasp_gate():
    s,state=scope();state['lift']=.45
    calls=[]
    def checked(position,q,arm):
        calls.append(position)
        state['tcp']=np.asarray(position).copy();state['q']=np.asarray(q).copy()
        if len(calls)==3:
            state['tcp']+=np.array([0.,.008,-.017])
            state['q']=(Rotation.from_quat(q)*Rotation.from_euler('z',7.1,degrees=True)).as_quat()
            return False
        return True
    s['guidance_checked_hand']=checked
    assert s['guidance_carry']({'arm':0})
    assert len(calls)==3 and state['held']


def test_coarse_carry_does_not_accept_opposite_hand_contact_loss():
    s,state=scope();state['other_held']=True
    def checked(position,q,arm):
        state['tcp']=np.asarray(position).copy();state['q']=np.asarray(q).copy()
        state['other_held']=False
        return False
    s['guidance_checked_hand']=checked
    assert not s['guidance_carry']({'arm':0})


@pytest.mark.parametrize('failure', ['drop', 'tracking', 'exception'])
def test_elevated_path_stops_on_first_failure(failure):
    s, state = scope()
    def fail(*args, **kwargs):
        state['moves'].append(args)
        if failure == 'drop': state['held'] = False
        if failure == 'exception': raise RuntimeError('rejected')
        return False
    s['move_hand'] = fail
    assert not s['guidance_elevated_path']({'arm':0}, [.36, .27, 1.05])
    assert len(state['moves']) == 1


def test_waypoints_raise_then_cross_then_lower():
    s, state = scope()
    assert s['guidance_elevated_path']({'arm':0}, [.35, .27, .95], clearance_z=1.15)
    positions = [m[0] for m in state['moves']]
    assert len(positions) == 4
    np.testing.assert_allclose(positions[0], [.65, .25, 1.15])
    assert all(p[2] == 1.15 for p in positions[:3])
    assert positions[-1][2] == .95


def test_apple_grasp_is_vertical_and_lifts_before_any_retraction():
    s, state = scope(); state['held'] = False
    points = np.array([[.60+i*.01, .25+j*.01, .72+k*.01]
                       for i in (-1,1) for j in (-1,1) for k in (-1,1)])
    source = dict(position=np.array([.6,.25,.72]), points=points)
    s.update(combo_grasp_geometry=lambda name:source,
        geometry_of=lambda name:dict(points=points+np.array([0,0,.06])),
        normalize_xy=lambda v:np.r_[np.asarray(v)/np.linalg.norm(v),0.],
        open_gripper=lambda **kw:True,
        save_current_observation=lambda *a:None,
        combo_empty_drawer_recovery=lambda arm:False)
    events=[]
    def contact(position, q, arm):
        events.append('contact')
        state['tcp']=position.copy(); state['q']=s['to_xyzw'](q)
        return True
    def close(**kwargs):
        events.append('close'); state['held']=True
        return True
    s.update(move_grasp_contact_with_feedback=contact, close_gripper=close)
    result=s['guidance_drawer_grasp'](0,'apple')
    assert result and result['lift_done'] and result['drawer_withdrawn']
    assert events==['contact','close']
    np.testing.assert_allclose(Rotation.from_quat(state['moves'][0][1]).apply([1,0,0]),[0,0,-1],atol=1e-12)
    np.testing.assert_allclose(state['moves'][-1][0][:2],source['position'][:2])
    assert state['moves'][-1][0][2] > .85


def test_usable_panel_handle_does_not_require_full_microwave_mask():
    s, _ = scope()
    s.update(geometry_of=lambda name:dict(points=np.ones((4,3))),
             handle_fits_panel=lambda *a:True, save_current_observation=lambda *a:None)
    # No image-mask or navigation mock: neither should be needed here.
    assert s['guidance_microwave_view']()


def test_front_placement_keeps_original_grasp_frame():
    s, state=scope(); original=(np.array([.1,.2,.3]), np.array([1.,0.,0.,0.]))
    held=dict(arm=0, grasp=original); calls=[]
    desired=Rotation.from_euler('z',45,degrees=True).as_quat()
    s.update(front_entry_direction=lambda *a:np.array([1.,0.,0.]),
        horizontal_wxyz=lambda *a:s['to_wxyz'](desired),
        GUIDANCE_RAW_PLACE=lambda *a,**kw:calls.append(kw) or True)
    assert s['guidance_front_place'](held,{},np.ones((6,3)),top_down=False)
    assert held['grasp'] is original
    np.testing.assert_allclose(held['placement_quaternion_wxyz'],s['to_wxyz'](desired))
    assert calls[0]['strict_orientation'] is True
    assert calls[0]['top_down'] is False


def test_front_orientation_failure_prevents_insertion():
    s, state=scope(); calls=[]
    s.update(front_entry_direction=lambda *a:np.array([1.,0.,0.]),
        horizontal_wxyz=lambda *a:np.array([0.,1.,0.,0.]),
        guidance_checked_hand=lambda *a:False,
        GUIDANCE_RAW_PLACE=lambda *a,**kw:calls.append(kw))
    assert not s['guidance_front_place']({'arm':0}, {}, np.ones((6,3)),top_down=False)
    assert not calls


@pytest.mark.parametrize('mode,expected_steps,success', [
    ('normal',0,True), ('occluded',0,True), ('blocked_standoff',1,True), ('static_leaf',0,False), ('base_assistance',11,True), ('late_base_assistance',8,True), ('full_base_needed',22,True),
    ('navigation_rejected',2,False), ('drop',1,False)])
def test_door_arc_uses_base_yaw_and_measured_leaf(mode,expected_steps,success):
    s, state=scope(); state['held']=False
    base=np.array([-.2,-.5,0.]); nav=[];body_yaw=[0.]
    if mode=='blocked_standoff':base[0]=.1
    initial=np.array([.5,0.,1.])
    handle=dict(points=np.array([initial+[0,0,d] for d in (-.03,0,.03)]))
    panel=dict(points=np.ones((6,3)))
    def opening(**kw):state['held']=False;return True
    def closing(**kw):state['held']=True;return True
    def navigate(goal):
        nav.append(goal)
        if mode=='blocked_standoff':return dict(success=False)
        if mode=='navigation_rejected':return dict(success=False)
        if mode=='full_base_needed'and len(nav)%2==1:return dict(success=True)
        rotation=Rotation.from_euler('z',goal[2]-body_yaw[0])
        state['tcp']=rotation.apply(state['tcp'])
        state['q']=(rotation*Rotation.from_quat(state['q'])).as_quat()
        base[:2]=goal[:2];body_yaw[0]=goal[2]
        if mode=='drop':state['held']=False
        return dict(success=True)
    def observe(name):
        if mode=='occluded':return None
        point=initial if mode=='static_leaf' else state['tcp']
        return panel,dict(points=np.array([point+[0,0,d] for d in (-.03,0,.03)]))
    s.update(get_robot_position=lambda:(base.copy(),None,body_yaw[0]),
        panel_frame=lambda *a:(np.array([1.,0.,0.]),np.zeros(2)),
        contact_arm_from_observed_pose=lambda *a,**kw:0,
        horizontal_wxyz=lambda *a:np.array([1.,0.,0.,0.]),
        open_gripper=opening,close_gripper=closing,home=lambda *a:True,
        navigate_to_pose=navigate,guidance_observe_door=observe,
        guidance_contact_door_scene=observe,guidance_arc_base_move=navigate)
    if mode in ('base_assistance','late_base_assistance','full_base_needed','navigation_rejected','drop'):
        checks=[]
        def assisted(position,q,arm):
            checks.append(position)
            if mode=='full_base_needed':
                if len(checks)%3:return False
                state['tcp']=np.asarray(position).copy();state['q']=np.asarray(q).copy()
                return state['held']
            threshold=3 if mode=='late_base_assistance'else 0
            if len(checks)>threshold and (len(checks)-threshold)%2==1:return False
            state['tcp']=np.asarray(position).copy();state['q']=np.asarray(q).copy()
            return state['held']
        s['guidance_retained_arc_hand']=assisted
    assert s['guidance_body_arc_open']('door',80.,0,(panel,handle)) is success
    assert len(nav)==expected_steps
    if nav and mode!='blocked_standoff':assert nav[0][2]<0
    if mode=='base_assistance':assert abs(nav[-1][2])==pytest.approx(math.radians(40))
    if mode=='late_base_assistance':assert abs(nav[-1][2])==pytest.approx(math.radians(80*8/11/2))
    if mode=='full_base_needed':assert abs(nav[-1][2])==pytest.approx(math.radians(80))


def test_fine_hinge_base_adjustment_uses_relative_frame_and_bounds():
    s,state=scope();calls=[]
    s.update(get_robot_position=lambda:(np.array([2.,3.,0.]),None,math.pi/2),
        navigate_relative=lambda **kw:calls.append(kw)or dict(success=True))
    assert s['guidance_arc_base_move']([2.03,3.04,math.pi/2+.1])['success']
    assert calls[0]['forward_m']==pytest.approx(.04)
    assert calls[0]['lateral_m']==pytest.approx(-.03)
    assert calls[0]['delta_yaw']==pytest.approx(.1)
    assert not s['guidance_arc_base_move']([4.,3.,math.pi/2])['success']
    assert len(calls)==1


@pytest.mark.parametrize('distance,accepted',[(.02,True),(.20,False)])
def test_contact_observer_rejects_a_different_visible_handle(distance,accepted):
    s,state=scope()
    handle=dict(points=np.array([state['tcp']+np.array([distance,0,d])for d in(-.02,0,.02)]))
    panel=dict(points=np.ones((6,3)))
    s.update(geometry_of=lambda name:handle if name.endswith(' handle')else panel,
        handle_fits_panel=lambda *a:True,combo_vertical_door_front=lambda face,*a:dict(face))
    result=s['guidance_contact_door_scene']('green cabinet door')
    assert (result is not None)==accepted


@pytest.mark.parametrize('allowed',[True,False])
def test_door_contact_dock_reserves_arm_space_before_motion(allowed):
    s,state=scope();state['held']=False
    base=np.array([.1,-.5,0.]);grasp=np.array([.5,0.,1.]);nav=[];observed=[]
    scene=(dict(points=np.ones((6,3))),dict(points=np.array([grasp+[0,0,d]for d in(-.03,0,.03)])))
    def navigate(goal):
        nav.append(goal)
        if allowed:base[:2]=goal[:2]
        return dict(success=allowed)
    def observe(name):observed.append(name);return scene
    s.update(get_robot_position=lambda:(base.copy(),None,0.),
        panel_frame=lambda *a:(np.array([1.,0.,0.]),np.zeros(2)),
        contact_arm_from_observed_pose=lambda *a,**kw:0,
        horizontal_wxyz=lambda *a:np.array([1.,0.,0.,0.]),
        open_gripper=lambda **kw:True,home=lambda *a:False,
        navigate_to_pose=navigate,guidance_observe_door=observe,
        move_hand=lambda *a,**kw:False)
    assert not s['guidance_body_arc_open']('door',80.,0,scene)
    assert len(nav)==1
    np.testing.assert_allclose(nav[0],[-.1,-.5,0.])
    assert len(observed)==int(allowed)


@pytest.mark.parametrize('top_down,pinch,height',[(False,True,.8),(True,True,1.2),(True,False,.85)])
def test_pinch_keeps_front_entry_at_receiving_height(top_down,pinch,height):
    # Reproduce the old hidden height branch even with a horizontal wrist.
    code='''
def place_held(top_down,preserve_pinch):
    def targets():
        height=.8
        if preserve_pinch:
            height=1.2
        elif top_down:
            height+=.05
        else:
            height=.8
        return height
    return targets()
'''
    s={};exec(horizontal_entry_height(code),s)
    assert s['place_held'](top_down,pinch)==pytest.approx(height)

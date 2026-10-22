import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo29_centered_handle_candidate import HELPER,patch_program


def setup():
    mask=np.zeros((120,160),bool);mask[30:71,110:114]=True
    points=np.array([[.5+dx,-1.,.9+z]for dx in(-.005,.005)for z in np.linspace(-.1,.1,12)])
    state=dict(mask=mask,points=points,calls=[],yaw=0.)
    def pose(*a,**kw):state['calls'].append('pose');return np.median(state['points'],axis=0),np.array([1.,0.,0.,0.]),np.ones(3),state['points'],None
    s=dict(np=np,math=math,guidance_observe_door=lambda *a:'previous',
        run_component=lambda *a:'old_component',get_env_observation=lambda:(np.zeros((120,160,3),np.uint8),None),
        select_visible_mask=lambda *a,**kw:state['mask'],get_object_pose=pose,
        _validated_microwave_geometry_of=lambda *a:dict(points=np.ones((10,3))),
        check_object_in_hand=lambda **kw:False,handle_fits_panel=lambda *a:True,
        geometry_of=lambda *a:dict(position=np.array([0.,-1.,1.])),
        get_robot_position=lambda:(np.zeros(3),None,state['yaw']),
        get_current_joint_positions=lambda:np.array([0.,0.,0.,.3]))
    exec(HELPER,s);return s,state


def test_valid_vertical_handle_needs_no_whole_body_mask():
    s,state=setup();scene=s['guidance29_current_scene']()
    assert scene is not None and state['calls']==['pose']


@pytest.mark.parametrize('border',['left','right','top','bottom'])
def test_clipped_handle_rejected_before_projection(border):
    s,state=setup();m=np.zeros((120,160),bool)
    if border=='left':m[30:71,0:3]=True
    if border=='right':m[30:71,157:160]=True
    if border=='top':m[0:41,110:114]=True
    if border=='bottom':m[79:120,110:114]=True
    state['mask']=m
    assert s['guidance29_current_scene']() is None
    assert not state['calls']


def test_diagonal_corner_cloud_not_treated_as_horizontal_handle():
    s,state=setup();state['points']=np.array([[x,-1.,1.+x]for x in np.linspace(-.1,.1,20)])
    assert s['guidance29_current_scene']() is None


@pytest.mark.parametrize('problem',[None,'too_tall','far','wide'])
def test_adjacent_vertical_bar_may_exceed_glass_window_height(problem):
    s,state=setup()
    panel=np.array([[x,-1.,z]for x in(.4,.6)for z in np.linspace(.8,1.05,20)])
    state['points']=np.array([[.64+dx,-.965,z]for dx in(-.005,.005)for z in np.linspace(.79,1.08,24)])
    if problem=='too_tall':state['points'][:,2]=np.linspace(.65,1.20,len(state['points']))
    if problem=='far':state['points'][:,0]+=.3
    if problem=='wide':state['points'][:24,0]-=.14
    s.update(_validated_microwave_geometry_of=lambda *a:dict(points=panel),
        handle_fits_panel=lambda *a:False)
    assert (s['guidance29_current_scene']()is not None)==(problem is None)


def test_component_uses_direct_arc_with_fresh_public_scene():
    s,state=setup();calls=[];scene=object()
    s.update(guidance29_prepare_view=lambda:scene,
        save_current_observation=lambda *a:None,
        guidance_body_arc_open=lambda *a:calls.append(a)or True)
    assert s['run_component']('task_35_open_microwaveA',{})
    assert calls==[('microwave door',80.,0,scene)]
    assert s['run_component']('task_40_close_microwaveA',{})=='old_component'


def test_public_world_bearing_centers_before_observation():
    s,state=setup();calls=[]
    def nav(goal):calls.append(goal);state['yaw']=goal[2];return dict(success=True)
    s['navigate_to_pose']=nav
    assert s['guidance29_prepare_view']() is not None
    assert len(calls)==1 and calls[0][2]==pytest.approx(-math.pi/2)


def test_pixel_feedback_not_undone_by_repeated_body_heading():
    s,state=setup();commands=[];observed=[None,'good']
    def nav(goal):commands.append(('absolute',goal));state['yaw']=goal[2];return dict(success=True)
    def relative(**kw):commands.append(('relative',kw));state['yaw']+=kw['delta_yaw'];return dict(success=True)
    s.update(navigate_to_pose=nav,navigate_relative=relative,
        move_lift=lambda *a:True,guidance29_current_scene=lambda:observed.pop(0),
        GUIDANCE29_LAST_MASK=state['mask'])
    assert s['guidance29_prepare_view']()=='good'
    assert [c[0]for c in commands]==['absolute','relative']
    assert commands[1][1]['delta_yaw']<0


def test_failed_mask_still_uses_public_point_for_next_observation():
    s,state=setup();commands=[];observed=[None,'qualified_scene']
    state['yaw']=-math.pi/2
    s.update(guidance29_current_scene=lambda:observed.pop(0),
        GUIDANCE29_LAST_MASK=None,GUIDANCE29_LAST_POINT=(72.,95.),
        navigate_relative=lambda **kw:commands.append(kw)or dict(success=True),
        move_lift=lambda height:commands.append(height)or True)
    assert s['guidance29_prepare_view']()=='qualified_scene'
    assert commands==[pytest.approx(.3-.16*(95/120-.5))]


def test_failed_mask_without_semantic_point_does_not_move_blindly():
    s,state=setup();state['yaw']=-math.pi/2
    s.update(guidance29_current_scene=lambda:None,GUIDANCE29_LAST_MASK=None,
        GUIDANCE29_LAST_POINT=None,
        navigate_relative=lambda **kw:pytest.fail('blind movement'))
    assert s['guidance29_prepare_view']()is None


def test_feedback_reobserves_handle_without_requiring_whole_appliance_again():
    s,state=setup();state['yaw']=-math.pi/2
    calls=[];observed=[None,'fresh_handle_scene']
    def body(*args):
        calls.append('body')
        assert len(calls)==1, 'whole-body segmentation repeated after view feedback'
        return dict(position=np.array([0.,-1.,1.]))
    s.update(geometry_of=body,
        guidance29_current_scene=lambda:observed.pop(0),
        GUIDANCE29_LAST_MASK=None,GUIDANCE29_LAST_POINT=(72.,95.),
        move_lift=lambda height:True)
    assert s['guidance29_prepare_view']()=='fresh_handle_scene'
    assert calls==['body']


def test_missing_body_still_allows_a_qualified_public_handle_scene():
    s,state=setup()
    s.update(geometry_of=lambda *args:None,
        guidance29_current_scene=lambda:'qualified_handle_scene')
    assert s['guidance29_prepare_view']()=='qualified_handle_scene'


@pytest.mark.parametrize('partial_motion',[False,True])
def test_blocked_view_turn_retreats_once_only_after_stationary_rejection(partial_motion):
    s,state=setup();commands=[];observed=[None,'fresh_scene'];base=np.zeros(3)
    def nav(goal):state['yaw']=goal[2];return dict(success=True)
    def relative(**kw):
        commands.append(kw)
        if 'delta_yaw'in kw:
            if partial_motion:base[0]+=.01
            return dict(success=False,failure_code='GOAL_IN_COLLISION')
        return dict(success=True)
    s.update(navigate_to_pose=nav,navigate_relative=relative,
        get_robot_position=lambda:(base.copy(),None,state['yaw']),
        guidance29_current_scene=lambda:observed.pop(0),GUIDANCE29_LAST_MASK=state['mask'])
    result=s['guidance29_prepare_view']()
    if partial_motion:
        assert result is None and len(commands)==1
    else:
        assert result=='fresh_scene'and len(commands)==2
        assert commands[-1]==dict(forward_m=-.15)


def test_public_vertical_bar_qualification_controls_actual_arc_wrist():
    s,state=setup();poses=[]
    template=(Path(__file__).resolve().parents[2]/'scripts/manual/combo_user_guidance_public.py').read_text()
    def move(pose,**kw):poses.append(pose);return True
    def unexpected_rotation(*a):raise AssertionError('qualified vertical bar rolled to horizontal-handle wrist')
    s.update(Rotation=Rotation,
        get_robot_position=lambda:(np.array([-.2,0.,0.]),None,0.),
        panel_frame=lambda *a:(np.array([1.,0.,0.]),np.zeros(2)),
        contact_arm_from_observed_pose=lambda *a,**kw:0,
        horizontal_wxyz=lambda *a:np.array([1.,0.,0.,0.]),
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],rotate_wxyz=unexpected_rotation,
        open_gripper=lambda **kw:True,close_gripper=lambda **kw:False,
        move_hand=move,home=lambda *a:False,
        get_current_eef_pose=lambda **kw:poses[-1])
    exec(patch_program(template+'\nRESULT = None\n'),s)
    # Principal direction is vertical enough, but the old world-span ratio
    # alone would misclassify this oblique partial cloud.
    p=np.array([[.5+.06*t,-1.,1.+.1*t]for t in np.linspace(-1,1,20)])
    scene=(dict(points=np.ones((6,3))),dict(points=p,guidance_vertical_bar=True))
    assert s['guidance_body_arc_open']('microwave door',80.,0,scene) is False
    assert len(poses)==2


def test_qualified_close_microwave_view_enters_pregrasp_without_redocking():
    s,state=setup();poses=[]
    template=(Path(__file__).resolve().parents[2]/'scripts/manual/combo_user_guidance_public.py').read_text()
    def move(pose,**kw):poses.append(pose);return True
    def forbidden_nav(*a,**kw):pytest.fail('qualified microwave view was discarded for another fixed dock')
    s.update(Rotation=Rotation,
        get_robot_position=lambda:(np.array([.15,0.,0.]),None,0.),
        panel_frame=lambda *a:(np.array([1.,0.,0.]),np.zeros(2)),
        contact_arm_from_observed_pose=lambda *a,**kw:0,
        horizontal_wxyz=lambda *a:np.array([1.,0.,0.,0.]),
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        open_gripper=lambda **kw:True,close_gripper=lambda **kw:False,
        move_hand=move,home=lambda *a:False,navigate_to_pose=forbidden_nav,
        get_current_eef_pose=lambda **kw:poses[-1])
    exec(patch_program(template+'\nRESULT = None\n'),s)
    points=np.array([[.5,-.005,z]for z in np.linspace(.8,1.,20)])
    scene=(dict(points=np.ones((6,3))),dict(points=points,guidance_vertical_bar=True))
    assert s['guidance_body_arc_open']('microwave door',80.,0,scene)is False
    assert len(poses)==2
    np.testing.assert_allclose(poses[-1][0],np.median(points,axis=0))

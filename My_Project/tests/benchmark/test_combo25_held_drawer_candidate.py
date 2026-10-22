import ast
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo25_held_drawer_candidate import HELPER,patch_program,patch_successful_pull_hold


def scope():
    state=dict(held={0:True,1:False},moves=[],events=[],tcp=np.array([.4,0.,.9]),q=np.array([0.,0.,0.,1.]))
    points=np.array([[.55+x,.03+y,.75+z]for x in(-.02,.02)for y in(-.02,.02)for z in(-.02,.02)])
    source=dict(position=np.array([.55,.03,.75]),points=points)
    fixture=dict(points=np.array([[.4,0.,.82],[.6,0.,.82],[.4,.2,.82],[.6,.2,.82]]))
    def move(pose,**kw):
        state['moves'].append((np.asarray(pose[0]).copy(),np.asarray(pose[1]).copy(),kw))
        state['tcp'],state['q']=np.asarray(pose[0]),np.asarray(pose[1])
        return True
    def opening(arm):state['events'].append(('open',arm));state['held'][arm]=False;return True
    def closing(arm):state['events'].append(('close',arm));state['held'][arm]=True;return True
    s=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda arm:state['held'][arm],
        get_current_eef_pose=lambda **kw:(state['tcp'],state['q']),
        get_robot_position=lambda:(np.zeros(3),None,0.),
        combo_grasp_geometry=lambda name:source,geometry_of=lambda name:fixture,
        normalize_xy=lambda v:np.r_[np.asarray(v)/np.linalg.norm(v),0.],
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],move_hand=move,
        open_gripper=opening,close_gripper=closing,
        save_current_observation=lambda name:state['events'].append(('save',name)))
    exec(HELPER,s)
    def checked(position,q,arm):
        if not state['held'][arm]:return False
        return move((position,q),arm=arm,allow_lift=False)
    s['guidance_checked_hand']=checked
    return s,state


def test_apple_extracted_with_other_arm_before_any_fixture_release():
    s,state=scope();held=s['guidance25_extract_with_other_hand'](0)
    assert held and held['arm']==1 and held['lift_done'] and held['drawer_withdrawn']
    assert state['held']=={0:True,1:True}
    assert ('open',0)not in state['events']
    assert all(m[2]==dict(arm=1,allow_lift=False)for m in state['moves'])
    assert len(state['moves'])==4
    assert state['moves'][-1][0][2]>.9
    for position,q,_ in state['moves']:
        np.testing.assert_allclose(position[:2],[.55,.03])
        np.testing.assert_allclose(Rotation.from_quat(q).apply([1.,0.,0.]),[0,0,-1],atol=1e-12)


def test_roof_clear_wrist_preserves_vertical_extraction_and_fixture_contact():
    from scripts.manual.build_combo25_roof_clearance_candidate import patch_program as roof_patch
    s,state=scope()
    # Refresh an existing75-degree candidate, as in the native follow-up.
    exec(roof_patch(roof_patch(HELPER,75.),60.),s)
    held=s['guidance25_extract_with_other_hand'](0)
    assert held and held['drawer_withdrawn']and state['held']=={0:True,1:True}
    assert len(state['moves'])==4 and ('open',0)not in state['events']
    for position,q,_ in state['moves']:
        np.testing.assert_allclose(position[:2],[.55,.03])
        assert Rotation.from_quat(q).apply([1.,0.,0.])[2]==pytest.approx(-math.sin(math.radians(60.)))
    assert state['moves'][-1][0][2]>state['moves'][-2][0][2]+.1


@pytest.mark.parametrize('drop',[False,True])
def test_incremental_extraction_checks_contact_between_short_vertical_moves(drop):
    s,state=scope();checked=s['guidance_checked_hand'];count=[]
    def retained(position,q,arm):
        count.append(position.copy())
        if drop and len(count)==2:
            state['held'][arm]=False
            return False
        return checked(position,q,arm)
    s.update(guidance25_raise_retained_carriage=lambda *a:True,
        guidance25_visible_apple_retaining_drawer=lambda *a:s['combo_grasp_geometry']('apple'),
        guidance_checked_hand=retained)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo25_gradual_extract_public.py').read_text(),s)
    held=s['guidance25_extract_with_other_hand'](0)
    if drop:assert held is None and len(count)==2
    else:assert held and held['drawer_withdrawn']and len(count)>1
    heights=[.75]+[float(p[2])for p in count]
    assert all(0.<b-a<=.030001 for a,b in zip(heights,heights[1:]))
    assert state['held'][0]and ('open',0)not in state['events']


@pytest.mark.parametrize('problem',['fixture_lost','empty_hand_occupied','perception_missing','oversized_mask'])
def test_bad_initial_state_never_starts_extraction(problem):
    s,state=scope()
    if problem=='fixture_lost':state['held'][0]=False
    if problem=='empty_hand_occupied':state['held'][1]=True
    if problem=='perception_missing':s['combo_grasp_geometry']=lambda name:None
    if problem=='oversized_mask':s['combo_grasp_geometry']=lambda name:dict(position=np.zeros(3),points=np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,1]]))
    assert s['guidance25_extract_with_other_hand'](0)is None
    assert not state['moves']


def test_fixture_contact_loss_during_approach_stops_before_close():
    s,state=scope()
    def move(*a,**kw):state['held'][0]=False;state['moves'].append(a);return True
    s['move_hand']=move
    assert s['guidance25_extract_with_other_hand'](0)is None
    assert len(state['moves'])==1
    assert not any(event[0]=='close'for event in state['events'])


@pytest.mark.parametrize('keep,family,label,expected_open',[
    (True,'pull','drawer on the dining table',False),
    (False,'pull','drawer on the dining table',True),
    (True,'push','drawer on the dining table',True),
    (True,'pull','other drawer',True)])
def test_fixture_keep_branch_changes_only_requested_successful_open(keep,family,label,expected_open):
    original='''
def combo_fixture(single_task,label,room,arm=0):
    result=True
    family=single_task
    if open_gripper(arm=arm) is False:return False
    return True

RESULT = run_combo('combo_25', globals())
'''
    code=patch_program(original);tree=ast.parse(code);tree.body=[n for n in tree.body if not isinstance(n,ast.Assign)or not any(isinstance(t,ast.Name)and t.id=='RESULT'for t in n.targets)]
    calls=[];s=dict(COMBO_FIXTURE_VIEWS={},check_object_in_hand=lambda **kw:True,
        open_gripper=lambda **kw:calls.append(kw)or True,
        get_robot_position=lambda:(np.zeros(3),None,0.),save_current_observation=lambda *a:None)
    exec(compile(tree,'held_fixture','exec'),s);s['GUIDANCE25_KEEP_FIXTURE']=keep
    assert s['combo_fixture'](family,label,'dining_room')
    assert bool(calls)==expected_open


def test_release_is_not_called_until_vertical_extraction_succeeds():
    s,state=scope();calls=[]
    def fixture(*a,**kw):
        assert s['GUIDANCE25_KEEP_FIXTURE']
        s['GUIDANCE25_FIXTURE_ARM']=0
        return True
    s.update(bind=lambda namespace:None,home=lambda *a:True,move_lift=lambda *a:True,
        combo_stage=lambda name,callback:callback(),combo_fixture=fixture,
        guidance25_extract_with_other_hand=lambda arm:None,
        guidance25_release_and_place=lambda *a:calls.append(a))
    assert s['guidance25_run']({})is False
    assert s['GUIDANCE25_KEEP_FIXTURE']is False
    assert not calls


@pytest.mark.parametrize('keep,complete,object_name,expected_open',[
    (True,True,'drawer on the dining table',False),
    (False,True,'drawer on the dining table',True),
    (True,False,'drawer on the dining table',True),
    (True,True,'other drawer',True)])
def test_inner_pull_does_not_release_successful_requested_contact(keep,complete,object_name,expected_open):
    code='''
def pull_open(object_name,distance,arm=0):
    for candidate_arm in (arm,):
        remaining=distance
        moved=distance if COMPLETE else distance/2
        open_gripper(arm=candidate_arm)
        if moved >= remaining * 0.99:
            globals()['COMBO_LAST_FIXTURE_ARM']=candidate_arm
            return True
        home(candidate_arm)
    return False
'''
    opens=[];s=dict(COMPLETE=complete,GUIDANCE25_KEEP_FIXTURE=keep,
        open_gripper=lambda **kw:opens.append(kw),home=lambda *a:True,
        check_object_in_hand=lambda **kw:True)
    exec(patch_successful_pull_hold(code),s)
    assert s['pull_open'](object_name,.18)is complete
    assert bool(opens)==expected_open

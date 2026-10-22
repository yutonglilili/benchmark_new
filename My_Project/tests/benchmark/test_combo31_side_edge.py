from pathlib import Path
import math,itertools
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


def setup(mode='normal'):
    points=np.array(list(itertools.product(np.linspace(.4,.6,8),[-.02,.02],[.9,1.1])))
    source=dict(position=np.median(points,axis=0),points=points)
    state={'arm':None,'tcp':np.array([.3,0.,1.]),'q':np.array([0.,0.,0.,1.]),'lift':.3};moves=[];saved=[]
    def move(point,q,arm=None,**kw):state['tcp']=np.asarray(point).copy();state['q']=np.asarray(q).copy();moves.append(state['tcp'].copy());return True
    def held(arm):return state['arm']==arm and not(mode=='drop'and state['tcp'][2]>1.015)
    def opening(arm):state['arm']=None;return True
    def close(arm):state['arm']=None if mode=='empty'else arm;return True
    def joints():
        a=np.zeros(20);a[3]=state['lift'];a[16:]=.011 if state['arm']is not None else .044;return a
    scope=dict(np=np,math=math,Rotation=Rotation,combo_query=lambda *a:source,
        get_robot_position=lambda:(np.zeros(3),None,0.),get_current_joint_positions=joints,
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),state['q'].copy()),
        check_object_in_hand=held,open_gripper=opening,close_gripper=close,
        move_lift=lambda value:state.update(lift=value)or True,
        solve_ik=lambda *a,**kw:np.zeros(20),guidance31_top_pose=move,
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],home=lambda arm:True,
        save_current_observation=lambda name:saved.append(name))
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo31_side_edge_public.py').read_text(),scope)
    return scope,state,moves,saved,source


def test_plan_pinches_near_edge_with_horizontal_wrist_not_package_middle():
    s,_,_,_,source=setup();pre,grasp,q,approach=s['guidance31_side_edge_plan'](source,np.zeros(3))
    assert grasp[0]==pytest.approx(.425)and grasp[0]<source['position'][0]
    np.testing.assert_allclose(pre,grasp-.08*approach)
    np.testing.assert_allclose(Rotation.from_quat(q).apply([0.,0.,1.]),[0,0,1],atol=1e-12)


def test_retained_edge_pinch_lifts_before_horizontal_withdrawal():
    s,state,moves,saved,_=setup();held=s['combo_biscuit_side_grasp'](0)
    assert held['lift_done']and held['source_withdrawn']and saved
    assert state['lift']==.34
    np.testing.assert_allclose([m[2]for m in moves],[1.,1.,1.02,1.04,1.04])
    assert moves[-1][0]==pytest.approx(.305)


def test_empty_edge_pinches_clear_before_stopping_without_generic_retries():
    s,_,moves,saved,_=setup('empty')
    with pytest.raises(RuntimeError,match='No retained side-edge'):s['combo_biscuit_side_grasp'](0)
    assert not saved and max(m[0]for m in moves)==pytest.approx(.425)


def test_lost_contact_during_lift_stops_before_horizontal_transport():
    s,_,moves,saved,_=setup('drop')
    with pytest.raises(RuntimeError,match='lift did not retain'):s['combo_biscuit_side_grasp'](0)
    assert not saved and len(moves)==3

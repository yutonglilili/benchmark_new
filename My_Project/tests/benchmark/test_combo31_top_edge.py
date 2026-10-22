from pathlib import Path
import itertools
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('staging_failure',[False,True])
@pytest.mark.parametrize('contact_offset',[0.,.025,.04])
def test_upright_package_is_pinched_below_top_with_clear_stage(staging_failure,contact_offset):
    points=np.array(list(itertools.product((-.09,.09),(-.02,.02),np.linspace(.9,1.02,7))))+[.55,.2,0.]
    observed=dict(position=np.median(points,axis=0),points=points)
    calls=[];refinements=[];closed=[];state=dict(held=False,lift=.3,position=np.array([.3,.2,1.]),q=np.array([0,0,0,1]))
    def move(pose,**kw):
        calls.append(pose)
        if staging_failure:return False
        state['position']=np.asarray(pose[0]).copy();state['q']=np.asarray(pose[1]).copy()
        if abs(float(pose[0][2])-(float(np.percentile(points[:,2],95))-.012))<1e-8:
            state['position'][2]+=contact_offset
        return True
    def lift(value):state['lift']=value;return True
    def close(**kw):closed.append(kw);state['held']=True;return True
    def refine(target,quaternion,**kw):
        residual=np.asarray(target)-state['position'];assert -.03<=residual[2]<0.
        assert kw['include_lift']is False
        refinements.append(residual.copy());state['position']=np.asarray(target).copy();return True
    def opening(**kw):state['held']=False;return True
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda arm:state['held']if arm==0 else False,
        get_current_joint_positions=lambda:np.r_[np.zeros(3),state['lift'],np.zeros(16)],
        get_robot_position=lambda:(np.zeros(3),None,0.),
        get_current_eef_pose=lambda **kw:(state['position'].copy(),state['q'].copy()),
        combo_query=lambda name:observed,
        normalize_xy=lambda v:np.r_[np.asarray(v)/np.linalg.norm(v),0.],
        to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],
        move_lift=lift,guidance_public_waypoint=move,solve_ik=lambda *a,**kw:np.zeros(20),try_move_to=refine,
        open_gripper=opening,close_gripper=close,combo_biscuit_pinch_ready=lambda arm:True,
        save_current_observation=lambda name:None,home=lambda arm:True)
    path=Path(__file__).resolve().parents[2]/'scripts/manual/combo31_top_edge_public.py'
    exec(path.read_text(),scope)
    if staging_failure:
        with pytest.raises(RuntimeError,match='staging deviated'):
            scope['combo_biscuit_side_grasp'](0)
        assert len(calls)==1 and not state['held']
        return
    held=scope['combo_biscuit_side_grasp'](0)
    if contact_offset>.03:
        assert held is None and not closed and not refinements
        return
    assert held['lift_done']and held['preserve_pinch']and state['held']
    assert len(refinements)==(1 if contact_offset else 0)
    pre,grasp=calls[-4:-2]
    top=np.percentile(points[:,2],95)
    assert abs(pre[0][2]-(top+.025))<1e-9
    assert abs(grasp[0][2]-(top-.012))<1e-9
    rotation=Rotation.from_quat(grasp[1])
    assert rotation.apply([1,0,0])[2]==pytest.approx(-math.sin(math.radians(45.)))
    assert abs(rotation.apply([0,1,0])[1])>1-1e-8
    assert state['lift']==.44
    np.testing.assert_allclose(calls[-2][0],pre[0])
    assert held['source_withdrawn']
    assert np.linalg.norm(calls[-1][0][:2]-pre[0][:2])==pytest.approx(.12)
    assert calls[-1][0][2]==pytest.approx(pre[0][2])
    # Empty-hand posture changes happen on the elevated plane before the
    # checked vertical pregrasp/contact descent.
    assert len(calls)>3
    assert all(pose[0][2]>=pre[0][2]-.001 for pose in calls[:-4])
    np.testing.assert_allclose(calls[0][1],[0,0,0,1])

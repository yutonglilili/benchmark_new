from pathlib import Path
import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('mode',['success','partial','relaxed','overestimated','static','missing_view','no_grasp','blocked_clearance','lowered_contact','blocked_lift'])
def test_regrasp_accumulates_fresh_leaf_measurement_not_requested_angles(mode):
    state={'angle':0.,'held':False,'tcp':np.array([.4,0.,1.]),'lift':.24};requests=[];observed=[];escapes=[];scope={}
    def scene():
        a=math.radians(state['angle']);return ({'points':np.tile([math.cos(a),math.sin(a),0.],(4,1))},{'points':np.ones((10,3))})
    def segment(name,degrees,arm,observed_scene):
        requests.append(degrees)
        if mode=='no_grasp':return False
        scope['COMBO_LAST_FIXTURE_ARM']=0;state['held']=True
        if mode in('lowered_contact','blocked_lift'):state['lift']=.055
        if mode!='static':state['angle']+=55. if mode=='overestimated'else(14. if mode=='relaxed'else(15. if mode=='partial'else degrees))
        return mode!='partial'
    def opening(**kw):state['held']=False;return True
    def escape(pose,**kw):
        escapes.append((np.asarray(pose[0]).copy(),kw.copy()))
        if mode!='blocked_clearance':state['tcp']=np.asarray(pose[0]).copy()
        return mode!='blocked_clearance'
    def prepare():
        assert state['lift']==pytest.approx(.24)
        observed.append(state['angle']);return None if mode=='missing_view'else scene()
    def lift(height):
        if mode=='blocked_lift':return False
        assert not state['held']
        state['lift']=height
        return True
    scope.update(np=np,math=math,Rotation=Rotation,guidance_body_arc_open=segment,
        check_object_in_hand=lambda arm:state['held']if arm==0 else False,
        get_robot_position=lambda:(np.zeros(3),None,0.),
        panel_frame=lambda points,*a:(points[0],np.zeros(2)),
        get_current_eef_pose=lambda **kw:(state['tcp'].copy(),np.array([0.,0.,0.,1.])),
        open_gripper=opening,guidance_public_waypoint=escape,home=lambda arm:True,
        get_current_joint_positions=lambda:np.r_[np.zeros(3),state['lift'],np.zeros(16)],
        move_lift=lift,
        guidance29_prepare_view=prepare,_log=lambda *a:None,save_current_observation=lambda *a:None)
    exec((Path(__file__).resolve().parents[2]/'scripts/manual/combo29_regrasp_public.py').read_text(),scope)
    result=scope['guidance_body_arc_open']('microwave door',80.,0,scene())
    assert result==(mode in('success','partial','relaxed','lowered_contact'))
    assert all(0.<r<=20. for r in requests)
    if result:assert state['angle']>=75. and observed[-1]>=75.
    if mode=='static':assert len(requests)==1 and not result
    if mode=='relaxed':assert len(requests)==6
    if mode=='overestimated':assert len(requests)==1
    if mode in('no_grasp','blocked_clearance','blocked_lift'):assert not observed
    if escapes:
        np.testing.assert_allclose(escapes[0][0],[.4,0.,1.04])
        assert all(kwargs['allow_lift']is True for _,kwargs in escapes)
    if len(escapes)>=2:
        np.testing.assert_allclose(escapes[1][0],[.36,0.,1.04])

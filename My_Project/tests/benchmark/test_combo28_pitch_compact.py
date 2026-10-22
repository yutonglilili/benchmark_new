from pathlib import Path
import math
import numpy as np
from scipy.spatial.transform import Rotation

HELPER=Path(__file__).resolve().parents[2]/'scripts/manual/combo28_pitch_compact_public.py'

def setup(arm=0,slip=False,native_result=True,drift=False):
    state={'position':np.array([.37,.25 if arm==0 else -.25,1.27]),'q':Rotation.from_euler('xyz',[.03,math.radians(57),.02]).as_quat(),'held':True};moves=[];old=[]
    def move(target,**kw):
        moves.append(target);state['position']=np.asarray(target[0]).copy();state['q']=np.asarray(target[1]).copy()
        if drift:state['position'][0]+=.06
        if slip:state['held']=False
        return native_result
    def previous(held):old.append(held);return True
    ns={'np':np,'math':math,'Rotation':Rotation,'combo_compact_carry':previous,
        'check_object_in_hand':lambda **kw:state['held']if kw['arm']==arm else False,
        'guidance_current_carry_ready':lambda a:True,'get_robot_position':lambda:(np.array([0.,0.,.23]),None,0.),
        'get_current_eef_pose':lambda **kw:(state['position'].copy(),state['q'].copy()),
        'move_hand':move,'save_current_observation':lambda name:None}
    exec(compile(HELPER.read_text(),str(HELPER),'exec'),ns)
    return ns['combo28_pitch_compact_carry'],state,moves,old


def test_levels_then_compacts_and_reuses_measured_posture():
    f,state,moves,old=setup();held={'arm':0}
    assert f(held)
    np.testing.assert_allclose(state['position'],[.2,.17,1.28])
    assert abs(Rotation.from_quat(state['q']).as_euler('xyz')[1])<1e-6
    count=len(moves);assert f(held)and len(moves)==count and len(old)==1


def test_compact_target_mirrors_right_arm():
    f,state,_,_=setup(arm=1);assert f({'arm':1})
    np.testing.assert_allclose(state['position'],[.2,-.17,1.28])


def test_contact_loss_stops_before_next_waypoint():
    f,_,moves,_=setup(slip=True);assert not f({'arm':0})and len(moves)==1


def test_rotation_tracking_drift_is_rejected():
    f,_,moves,_=setup(drift=True);assert not f({'arm':0})and len(moves)==1


def test_retained_measured_endpoint_can_accept_native_coarse_false():
    f,_,_,_=setup(native_result=False);assert f({'arm':0})

import math
from pathlib import Path
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('mode',['exact','partial_once','cumulative_drift','contact_lost','no_progress'])
def test_measured_transport_rotation_accepts_progress_and_bounds_total_drift(mode):
    state={'position':np.array([.4,.25,1.2]),'q':np.array([0.,0.,0.,1.]),'calls':0,'compact':False}
    held_arm=0
    def contact(*,arm):return arm==held_arm and not(mode=='contact_lost'and state['calls'])
    def move(pose,**kwargs):
        state['calls']+=1
        if mode=='no_progress':return False
        state['position']=np.asarray(pose[0]).copy();state['q']=np.asarray(pose[1]).copy()
        if mode=='cumulative_drift' or(mode=='partial_once'and state['calls']==1):
            state['position'][0]+=.025
            state['q']=(Rotation.from_quat(state['q'])*Rotation.from_euler('y',5,degrees=True)).as_quat()
            return False
        return True
    def compact(arm):state['compact']=True;return True
    scope=dict(math=math,np=np,Rotation=Rotation,GUIDANCE31_PREVIOUS_CARRY=lambda held:True,
        check_object_in_hand=contact,get_current_eef_pose=lambda **kwargs:(state['position'].copy(),state['q'].copy()),
        move_hand=move,guidance31_compact_transport=compact,get_robot_position=lambda:([0.,0.,0.],None,0.))
    p=Path(__file__).resolve().parents[2]/'scripts/manual/combo31_measured_rotation_public.py';exec(p.read_text(),scope)
    result=scope['guidance31_vertical_carry']({'arm':0,'index':'public_side_edge'})
    assert result is(mode in('exact','partial_once'))
    assert state['compact']is result
    if mode=='partial_once':assert state['calls']==3  # no redundant retry of an acceptable measured pose

"""Compact waypoint keeps the upright wrist and stops on physical failures."""
import math
from pathlib import Path
import numpy as np
import pytest
from scipy.spatial.transform import Rotation


@pytest.mark.parametrize('arm',[0,1])
@pytest.mark.parametrize('mode',['normal','native_failed','contact_lost','position_error'])
def test_compact_waypoint_is_robot_relative_and_requires_measured_retention(arm,mode):
    base=np.array([1.,2.,.23]);yaw=math.pi/2
    side=.25 if arm==0 else -.25
    current=base+np.array([-side,.37,.94]);quaternion=np.array([0.,0.,0.,1.]);state={'moved':False};calls=[]
    def contact(*,arm):
        if arm!=held_arm:return False
        return not(state['moved']and mode=='contact_lost')
    held_arm=arm
    def move(pose,**kwargs):
        calls.append((np.asarray(pose[0]),kwargs));state['moved']=True
        current[:]=pose[0]
        if mode=='position_error':current[0]+=.04
        return mode!='native_failed'
    scope=dict(np=np,math=math,Rotation=Rotation,check_object_in_hand=contact,
        get_robot_position=lambda:(base.copy(),None,yaw),
        get_current_eef_pose=lambda **kwargs:(current.copy(),quaternion.copy()),
        move_hand=move,save_current_observation=lambda name:None)
    source=Path(__file__).resolve().parents[2]/'scripts/manual/combo31_compact_transport_public.py'
    exec(source.read_text(),scope)
    assert scope['guidance31_compact_transport'](arm)is(mode=='normal')
    target,options=calls[0]
    np.testing.assert_allclose(target,[1.-(.17 if arm==0 else -.17),2.16,1.28])
    assert options=={'arm':arm,'allow_lift':True}

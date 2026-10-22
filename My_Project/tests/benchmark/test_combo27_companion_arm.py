import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo27_companion_arm_candidate import COMPANION_HELPER


@pytest.mark.parametrize('arm',[0,1])
@pytest.mark.parametrize('mode',['normal','already_bent','other_held','contact_lost','held_arm_shifted'])
def test_companion_preparation_changes_only_empty_arm_and_checks_held_pose(arm,mode):
    joints=np.zeros(20);index=5+6*(1-arm)
    if mode=='already_bent':joints[index]=.1
    initial=joints.copy();state={'moved':False,'target':None}
    def move(target,**kwargs):
        state['moved']=True;state['target']=np.asarray(target).copy();joints[:]=target
        return False  # Measured state, rather than a command flag, decides.
    def contact(*,arm):
        if arm==1-held_arm:return mode=='other_held'
        return not(mode=='contact_lost'and state['moved'])
    held_arm=arm
    scope=dict(np=np,math=math,Rotation=Rotation,move_to_joint_positions=move,
        get_current_joint_positions=lambda:joints.copy(),check_object_in_hand=contact,
        get_current_eef_pose=lambda **kwargs:([.03 if mode=='held_arm_shifted'and state['moved']else 0.,0.,1.], [0.,0.,0.,1.]))
    exec(COMPANION_HELPER,scope)
    result=scope['combo27_prepare_companion_arm'](arm)
    assert result is (mode in ('normal','already_bent'))
    if state['moved']:
        changed=np.flatnonzero(state['target']!=initial)
        np.testing.assert_array_equal(changed,[index])
        assert state['target'][index]==.08
    else:assert mode in ('already_bent','other_held')

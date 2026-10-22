import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo28_entry_candidate import HELPER


def run(*, reached=True, displacement=.15, angle=0., contact=True, target=.15):
    calls=[]
    pose=[np.zeros(3), np.array([0.,0.,0.,1.])]
    def move(*args, **kwargs):
        calls.append(('arm',kwargs))
        pose[0]=np.array([displacement,0.,0.])
        pose[1]=Rotation.from_euler('z',angle,degrees=True).as_quat()
        return reached
    def base(*args, **kwargs):
        calls.append(('base',kwargs))
        return True
    scope=dict(np=np,math=math,Rotation=Rotation,to_xyzw=lambda q:q,
        get_current_eef_pose=lambda arm:pose,
        check_object_in_hand=lambda arm:bool(not calls or contact),
        move_hand=move,move_tcp_with_checked_base=base)
    exec(HELPER,scope)
    result=scope['combo28_approach_entry']([target,0.,0.],[0.,0.,0.,1.],0)
    return result,calls


def test_successful_arm_reach_avoids_chassis_motion():
    result,calls=run()
    assert result and [x[0]for x in calls]==['arm']
    assert calls[0][1]['allow_lift'] is False


def test_unmoved_arm_rejection_retains_original_checked_base_fallback():
    result,calls=run(reached=False,displacement=0.)
    assert result and [x[0]for x in calls]==['arm','base']
    assert calls[-1][1]==dict(step_m=.02,maximum_distance=.20)


@pytest.mark.parametrize('options',[
    dict(reached=False,displacement=.01),
    dict(reached=False,displacement=0.,angle=4.),
    dict(reached=False,displacement=0.,contact=False),
    dict(displacement=.12),dict(angle=8.),dict(contact=False)])
def test_bad_motion_or_contact_never_falls_back_or_reports_success(options):
    result,calls=run(**options)
    assert not result and [x[0]for x in calls]==['arm']


def test_out_of_bound_approach_is_rejected_before_motion():
    result,calls=run(target=.21)
    assert not result and calls==[]

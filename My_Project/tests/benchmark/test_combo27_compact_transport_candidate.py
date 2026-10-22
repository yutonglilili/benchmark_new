import math

import numpy as np
import pytest

from scripts.manual.build_combo27_compact_transport_candidate import HELPER


def run(*,arm=0,yaw=0.,held=True,other_held=False,move_ok=True,tcp=None):
    calls=[]
    if tcp is None:tcp=np.array([1.,2.,1.])+.4*np.array([math.cos(yaw),math.sin(yaw),0.])
    def move(goal,**kwargs):calls.append((goal,kwargs));return move_ok
    scope=dict(np=np,math=math,
        check_object_in_hand=lambda arm:held if arm==scope['selected_arm']else other_held,
        selected_arm=arm,get_current_eef_pose=lambda arm:(tcp,[0.,0.,0.,1.]),
        get_robot_position=lambda:([1.,2.,.23],None,yaw),combo27_direct_placement=move)
    exec(HELPER,scope)
    return scope['combo27_compact_for_transport'](dict(arm=arm)),calls


@pytest.mark.parametrize('arm,yaw,expected',[(0,0.,[1.25,2.15,1.]),(1,0.,[1.25,1.85,1.]),(0,math.pi/2,[.85,2.25,1.])])
def test_compact_target_uses_robot_heading_side_and_unchanged_height(arm,yaw,expected):
    result,calls=run(arm=arm,yaw=yaw)
    assert result and len(calls)==1
    np.testing.assert_allclose(calls[0][0][0],expected)
    assert calls[0][1]==dict(arm=arm,allow_lift=True)


@pytest.mark.parametrize('options',[dict(held=False),dict(other_held=True),dict(tcp=np.array([2.,2.,1.]))])
def test_missing_hold_loaded_companion_or_large_transfer_does_not_move(options):
    result,calls=run(**options)
    assert not result and not calls


def test_rejected_bounded_motion_remains_failure():
    result,calls=run(move_ok=False)
    assert not result and len(calls)==1

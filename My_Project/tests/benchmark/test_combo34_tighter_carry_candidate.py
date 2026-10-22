"""A tighter carry must be measured and must never manufacture a room route."""
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo34_route_departure_candidate import HELPER as DEPARTURE
from scripts.manual.build_combo34_tighter_carry_candidate import patch_program

FAILED = dict(success=False, failure_code='NO_COLLISION_FREE_ROOM_ROUTE', goal_pose_collision_free=True)


def scenario(mode='reach', *, yaw=0., reach=.25, new_route=None):
    forward = np.array([math.cos(yaw),math.sin(yaw),0.])
    tcp = reach*forward+np.array([0.,0.,.85])
    state = [tcp.copy(), np.array([0.,0.,0.,1.])]
    calls = []
    def contact(*, arm):
        return arm == 0 and not(mode == 'drop' and any(c[0]=='move' for c in calls))
    def move(target, **kwargs):
        calls.append(('move',np.asarray(target[0]).copy(),kwargs))
        if mode == 'reach': state[0] = np.asarray(target[0]).copy()
        if mode == 'partial': state[0] -= .03*forward
        if mode == 'rotated': state[1] = Rotation.from_euler('z',20,degrees=True).as_quat()
        if mode == 'exception': raise RuntimeError('Planner could not find a path')
        return mode == 'reach'
    def query(destination):
        calls.append(('route',destination))
        return dict(success=True, fresh=True) if new_route is None else new_route.copy()
    def back(**kwargs):
        calls.append(('base',kwargs))
        return dict(success=False)
    namespace = dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=contact,get_robot_position=lambda:(np.zeros(3),None,yaw),
        get_current_eef_pose=lambda **kwargs:(state[0].copy(),state[1].copy()),
        move_hand=move,get_room_navigation_route=query,navigate_relative=back)
    exec(patch_program(DEPARTURE+'\ndef sentinel():\n    pass\n'),namespace)
    return namespace['combo34_route_after_retained_departure'],calls,tcp,forward


@pytest.mark.parametrize('yaw',[0.,math.pi/2,-2.2])
def test_one_robot_local_retraction_then_only_fresh_route_can_succeed(yaw):
    function,calls,tcp,forward = scenario(yaw=yaw)
    assert function('room.transfer',FAILED.copy()) == dict(success=True,fresh=True)
    assert [c[0] for c in calls] == ['move','route']
    np.testing.assert_allclose(calls[0][1],tcp-.10*forward)
    assert calls[0][2] == dict(arm=0,allow_lift=True)


@pytest.mark.parametrize('mode',['partial','drop','rotated'])
def test_unverified_movement_cannot_be_followed_by_base_motion_or_route_claim(mode):
    function,calls,_,_ = scenario(mode)
    assert function('room.transfer',FAILED.copy()) == FAILED
    assert [c[0] for c in calls] == ['move']


@pytest.mark.parametrize('mode',['blocked','exception'])
def test_unchanged_planner_failure_preserves_original_checked_departure(mode):
    function,calls,_,_ = scenario(mode)
    assert function('room.transfer',FAILED.copy()) == FAILED
    assert [c[0] for c in calls] == ['move','base']


def test_successful_existing_route_needs_no_recovery():
    function,calls,_,_ = scenario()
    assert function('room.transfer',dict(success=True)) == dict(success=True)
    assert calls == []


def test_already_close_wrist_does_not_retract_further():
    function,calls,_,_ = scenario(reach=.12)
    assert function('room.transfer',FAILED.copy()) == FAILED
    assert [c[0] for c in calls] == ['base']


def test_new_route_failure_is_not_relabelled_as_success():
    function,calls,_,_ = scenario(new_route=FAILED)
    assert function('room.transfer',FAILED.copy()) == FAILED
    assert [c[0] for c in calls] == ['move','route','base']

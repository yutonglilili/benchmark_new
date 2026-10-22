"""Verify distant receiver docking, retention and partial-navigation boundaries."""
import math

import numpy as np
import pytest

from scripts.manual.build_combo25_receiving_dock_candidate import HELPER


def scenario(mode='reach', *, distance=1., refreshed=True, held_arm=0):
    calls = []
    state = [np.array([-distance,0.,0.]),0.]
    destination = dict(position=np.array([0.,0.,.8]), marker='original')
    def contact(*,arm):
        return arm==held_arm and not(mode=='drop' and any(c[0]=='nav' for c in calls))
    def fold(held):
        calls.append(('fold',held['arm']))
        return mode!='fold_failed'
    def query(target):
        calls.append(('query',target))
        if not refreshed:return None
        return dict(position=np.array([0.,0.,.8]),marker='fresh')
    def navigate(goal):
        calls.append(('nav',goal))
        n=sum(c[0]=='nav' for c in calls)
        if mode=='blocked' or (mode=='reject_first' and n==1):return dict(requested_goal_reached=False)
        if mode=='partial':
            state[0][0]+=.05
            return dict(requested_goal_reached=False)
        if mode=='false_arrival':return dict(requested_goal_reached=True)
        state[0]=np.r_[goal[:2],0.];state[1]=goal[2]
        if mode=='wrong_heading':state[1]+=math.pi
        return dict(requested_goal_reached=True)
    namespace=dict(np=np,math=math,check_object_in_hand=contact,
        get_robot_position=lambda:(state[0].copy(),None,state[1]),
        combo_compact_carry=fold,combo_query=query,navigate_to_pose=navigate)
    exec(HELPER,namespace)
    return namespace['combo25_receiving_dock'],dict(arm=held_arm),destination,calls


@pytest.mark.parametrize('arm',[0,1])
def test_far_plate_folds_then_accepts_only_fresh_retained_nearby_arrival(arm):
    function,held,destination,calls=scenario(held_arm=arm)
    assert function(held,'plate',destination)['marker']=='fresh'
    assert [c[0]for c in calls]==['fold','query','nav','query']
    np.testing.assert_allclose(calls[2][1],[-.55,0.,0.])


def test_near_plate_keeps_existing_placement_path():
    function,held,destination,calls=scenario(distance=.5)
    assert function(held,'plate',destination) is destination
    assert calls==[]


@pytest.mark.parametrize('mode',['fold_failed','partial','drop','false_arrival','wrong_heading'])
def test_failed_fold_or_unverified_arrival_never_returns_destination(mode):
    function,held,destination,calls=scenario(mode)
    assert function(held,'plate',destination) is None
    assert sum(c[0]=='nav'for c in calls)<=1


def test_no_receiver_after_fold_does_not_use_stale_geometry():
    function,held,destination,calls=scenario(refreshed=False)
    assert function(held,'plate',destination) is None
    assert [c[0]for c in calls]==['fold','query']


def test_unchanged_rejection_can_try_next_checked_goal():
    function,held,destination,calls=scenario('reject_first')
    assert function(held,'plate',destination)['marker']=='fresh'
    assert sum(c[0]=='nav'for c in calls)==2


def test_inaccessible_receiver_stops_after_six_rejected_goals():
    function,held,destination,calls=scenario('blocked')
    assert function(held,'plate',destination) is None
    assert sum(c[0]=='nav'for c in calls)==6

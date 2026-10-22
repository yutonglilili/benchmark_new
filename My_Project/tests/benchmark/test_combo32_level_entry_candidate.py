"""Level drawer staging must use front extent and preserve grasp height."""
import math

import numpy as np
import pytest

from scripts.manual.build_combo32_level_entry_candidate import HELPER


def helper():
    scope=dict(np=np)
    exec(HELPER,scope)
    return scope['combo32_level_entry_pregrasp']


def geometry():
    fixture=np.array([[x,y,z]for x in [.3,.6]for y in [-.2,.2]for z in [.7,1.0]])
    source=np.array([[x,y,z]for x in [.52,.58]for y in [-.03,.03]for z in [.75,.85]])
    return np.array([.55,0.,.8]),np.array([1.,0.,0.]),fixture,source


def test_stages_outside_visible_front_at_same_height():
    grasp,forward,fixture,source=geometry()
    result=helper()(grasp,forward,fixture,source)
    np.testing.assert_allclose(result,[.3-.03*math.sqrt(2.)-.05,0.,.8])
    assert np.min(fixture[:,0])-result[0]>.09


def test_high_fixture_roof_does_not_turn_level_entry_downward():
    grasp,forward,fixture,source=geometry()
    first=helper()(grasp,forward,fixture,source)
    fixture[:,2]+=1.
    np.testing.assert_array_equal(helper()(grasp,forward,fixture,source),first)


@pytest.mark.parametrize('yaw',[math.pi/2,-1.7])
@pytest.mark.parametrize('asymmetric',[False,True])
def test_staging_is_equivariant_under_room_pose_changes(yaw,asymmetric):
    grasp,forward,fixture,source=geometry()
    if asymmetric:source=np.vstack([source,source[:3]])
    r=np.array([[math.cos(yaw),-math.sin(yaw),0.],[math.sin(yaw),math.cos(yaw),0.],[0.,0.,1.]])
    offset=np.array([2.,-4.,.1])
    expected=helper()(grasp,forward,fixture,source)@r.T+offset
    actual=helper()(grasp@r.T+offset,forward@r.T,fixture@r.T+offset,source@r.T+offset)
    np.testing.assert_allclose(actual,expected,atol=1e-12)


def test_excessive_or_invalid_entry_is_not_commanded():
    grasp,forward,fixture,source=geometry()
    grasp[0]=1.
    assert helper()(grasp,forward,fixture,source)is None
    assert helper()(grasp,np.zeros(3),fixture,source)is None
    assert helper()(grasp,forward,fixture[:2],source)is None

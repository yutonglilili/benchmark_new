"""Observed front obstacles must reject a level stroke before physical motion."""
import math

import numpy as np
import pytest

from scripts.manual.build_combo32_front_clearance_candidate import HELPER


def geometry():
    grasp=np.array([.5,0.,.8])
    front=np.array([[x,y,z]for x in [.30,.32]for y in [-.04,0.,.04]
                    for z in np.linspace(.74,.87,15)])
    # A high back/roof must not be confused with the front lip.
    back=np.array([[x,y,1.1]for x in [.52,.55]for y in [-.04,0.,.04]])
    source=np.array([[x,y,z]for x in [.48,.52]for y in [-.02,.02]for z in [.77,.80]])
    return grasp,np.vstack([front,back]),source


def call(angle,transform=None):
    scope=dict(np=np);exec(HELPER,scope)
    grasp,fixture,source=geometry()
    approach=np.array([math.cos(math.radians(angle)),0.,-math.sin(math.radians(angle))])
    if transform:
        r,t=transform
        grasp=grasp@r.T+t;fixture=fixture@r.T+t;source=source@r.T+t;approach=approach@r.T
    return scope['combo32_front_clear_entry'](grasp,approach,fixture,source)


@pytest.mark.parametrize('angle',[0.,10.])
def test_low_line_rejected_before_motion(angle):
    assert call(angle)is None


def test_pitched_entry_stages_above_and_outside_front():
    result=call(35.)
    assert result is not None and result[0]<.30-.05
    assert result[2]>.87+.015
    assert result[1]==0.


@pytest.mark.parametrize('yaw',[1.7,-math.pi/2])
def test_geometry_equivariant_under_room_pose(yaw):
    r=np.array([[math.cos(yaw),-math.sin(yaw),0.],[math.sin(yaw),math.cos(yaw),0.],[0.,0.,1.]])
    t=np.array([3.,-2.,.1])
    np.testing.assert_allclose(call(35.,(r,t)),call(35.)@r.T+t,atol=1e-12)
    assert call(0.,(r,t))is None


@pytest.mark.parametrize('bad',['sparse','nan','too_far','no_front','zero_direction'])
def test_unqualified_observation_never_generates_entry(bad):
    scope=dict(np=np);exec(HELPER,scope)
    g,f,s=geometry();a=np.array([.8,0.,-.6])
    if bad=='sparse':f=f[:3]
    if bad=='nan':f[0,0]=np.nan
    if bad=='too_far':f[:,0]-=.5
    if bad=='no_front':f[:,0]+=.5
    if bad=='zero_direction':a[:]=0.
    assert scope['combo32_front_clear_entry'](g,a,f,s)is None

import math
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo27_wrist_candidate import FOOTPRINT_HELPER


def fits():
    scope=dict(np=np,Rotation=Rotation,to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]])
    exec(FOOTPRINT_HELPER,scope)
    return scope['combo27_release_shape_fits']


def clouds():
    container=np.array([[x,y,z]for x in(-.15,.15)for y in(-.08,.08)for z in(0.,.03)])
    banana=np.array([[x,y,z]for x in(-.09,.09)for y in(-.015,.015)for z in(-.02,.02)])
    return container,banana


def test_rotated_long_object_is_rejected_when_original_orientation_fits():
    container,banana=clouds();check=fits()
    assert check(container,banana,[1,0,0,0],[0,0])
    assert not check(container,banana,[math.sqrt(.5),0,0,math.sqrt(.5)],[0,0])


def test_world_translation_does_not_change_the_observed_fit():
    container,banana=clouds();check=fits();offset=np.array([4.5,-1.2])
    container[:,:2]+=offset
    assert check(container,banana,[1,0,0,0],offset)
    assert not check(container,banana,[1,0,0,0],offset+[.08,0.])


@pytest.mark.parametrize('invalid',['nonfinite','degenerate','bad_quaternion'])
def test_invalid_public_geometry_or_quaternion_is_not_executed(invalid):
    container,banana=clouds();q=[1,0,0,0]
    if invalid=='nonfinite':banana[0,0]=np.nan
    elif invalid=='degenerate':container[:,1]=0.
    else:q=[0,0,0,0]
    assert not fits()(container,banana,q,[0,0])

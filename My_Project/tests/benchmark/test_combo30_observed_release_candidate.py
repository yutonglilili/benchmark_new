import itertools
import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo30_observed_release_candidate import HELPER


def run(*,gap=0.,shift=0.,shape_scale=1.,held=True,other=False,xy_error=0.,angle=0.,tcp_error=.03):
    source=np.repeat(np.array(list(itertools.product([-.025,.025],[-.025,.025],[.8,.95]))),3,axis=0)
    fresh=source.copy();fresh[:,2]=.8+(fresh[:,2]-.8)*shape_scale+gap;fresh[:,0]+=shift
    table=np.array([[x,y,.8]for x in np.linspace(-.3,.3,5)for y in np.linspace(-.5,.5,5)])
    scope=dict(np=np,math=math,Rotation=Rotation,
        check_object_in_hand=lambda arm:held if arm==0 else other,
        get_current_eef_pose=lambda arm:([xy_error,0.,.85+tcp_error],Rotation.from_euler('z',angle,degrees=True).as_quat()),
        combo_query=lambda name:dict(points=fresh),to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],_log=lambda text:None)
    exec(HELPER,scope)
    return scope['combo30_observed_release'](dict(points=source),table,0,[0.,0.,.85],[1.,0.,0.,0.])


def test_complete_object_over_visible_desktop_permits_release_decision():
    assert run()


@pytest.mark.parametrize('options',[
    dict(gap=.05),dict(gap=-.015),dict(shift=.31),dict(shape_scale=.4),
    dict(held=False),dict(other=True),dict(xy_error=.02),dict(angle=8.),dict(tcp_error=.05)])
def test_partial_unsafe_geometry_missing_contact_or_wrong_pose_cannot_permit_release(options):
    assert not run(**options)

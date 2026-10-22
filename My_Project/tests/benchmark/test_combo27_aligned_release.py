"""Public shape alignment must preserve the actual original grasp frame."""
from pathlib import Path
import itertools

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from scripts.manual.build_combo27_aligned_release_candidate import patch_program
from scripts.manual.build_combo27_wrist_candidate import FOOTPRINT_HELPER


@pytest.mark.parametrize('grasp_yaw',[0.,.8])
def test_release_levels_banana_and_centres_new_rotated_bounds(grasp_yaw):
    cloud=np.array(list(itertools.product(np.linspace(-.10,.10,7),(-.02,.01),(-.01,.01))))
    cloud[:,1]+=.008*(cloud[:,0]/.1)**2
    grasp=np.array([1.,2.,.8]);reference=Rotation.from_euler('xyz',[.2,.6,grasp_yaw])
    source={'points':cloud+grasp}
    box=np.array(list(itertools.product(np.linspace(-.17,.17,7),(-.07,.07),(.6,.68))))+[2.,3.,0.]
    scope=dict(np=np,Rotation=Rotation,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        get_current_eef_pose=lambda **kw:(grasp,reference.as_quat()),
        receiving_floor=lambda *a,**kw:(np.array([2.,3.,.6]),.6))
    helper=Path(__file__).resolve().parents[2]/'scripts/manual/combo27_aligned_release_public.py'
    exec(FOOTPRINT_HELPER,scope);exec(helper.read_text(),scope)
    held={'arm':0,'grasp':(grasp,scope['to_wxyz'](reference.as_quat()))}
    q,center,floor=scope['guidance27_aligned_release'](held,source,{'points':box})
    local=reference.inv().apply(source['points']-grasp)
    transformed=Rotation.from_quat(scope['to_xyzw'](q)).apply(local)
    assert np.ptp(transformed[:,0])>.19
    assert np.ptp(transformed[:,1])<.04
    assert np.ptp(transformed[:,2])<.03
    landing=center[:2]-np.median(transformed[:,:2],axis=0)
    bounds=np.percentile(transformed[:,:2]+landing,[2,98],axis=0)
    np.testing.assert_allclose(bounds.mean(axis=0),[2.,3.],atol=1e-8)
    assert floor==.6


@pytest.mark.parametrize('half_width,expect_keep',[(.18,True),(.07,False)])
def test_existing_wrist_is_kept_only_when_observed_envelope_fits(half_width,expect_keep):
    shape=np.array(list(itertools.product(np.linspace(-.10,.10,7),(-.015,.015),(-.008,.008))))
    shape=Rotation.from_euler('z',60,degrees=True).apply(shape)
    grasp=np.array([1.,2.,.8]);current=Rotation.from_euler('y',65,degrees=True)
    box=np.array(list(itertools.product(np.linspace(-.18,.18,7),(-half_width,half_width),(.6,.68))))+[2.,3.,0.]
    scope=dict(np=np,Rotation=Rotation,
        to_xyzw=lambda q:np.asarray(q)[[1,2,3,0]],to_wxyz=lambda q:np.asarray(q)[[3,0,1,2]],
        get_current_eef_pose=lambda **kw:(grasp,current.as_quat()),
        receiving_floor=lambda *a,**kw:(np.array([2.,3.,.6]),.6))
    helper=Path(__file__).resolve().parents[2]/'scripts/manual/combo27_aligned_release_public.py'
    exec(FOOTPRINT_HELPER,scope);exec(helper.read_text(),scope)
    held={'arm':0,'grasp':(grasp,scope['to_wxyz'](current.as_quat()))}
    q,center,_=scope['guidance27_aligned_release'](held,{'points':shape+grasp},{'points':box})
    result=Rotation.from_quat(scope['to_xyzw'](q))
    angle=(result.inv()*current).magnitude()
    assert (angle<1e-8)==expect_keep


def test_placer_override_keeps_distinct_original_grasp_reference():
    code='''
def place_held(held,source):
    grasp_position, quaternion = held['grasp']
    local_points = Rotation.from_quat(to_xyzw(quaternion)).inv().apply(source['points']-grasp_position)
    return local_points
def combo27_place():
    if True:
        centre,floor=combo27_bin_release_target(held.get('source_geometry') or geometry,destination)
RESULT=None
'''
    result=patch_program(code)
    assert "quaternion = held.get('placement_quaternion_wxyz', grasp_reference)"in result
    assert "Rotation.from_quat(to_xyzw(grasp_reference)).inv()"in result

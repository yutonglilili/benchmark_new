"""Exercise production cache/query methods against real CPU USD fixtures."""
import ast
import itertools
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from scipy.spatial.transform import Rotation

pytest.importorskip('pxr.Usd')
from pxr import Gf, Usd, UsdGeom, UsdPhysics
from robolab.tasks.combo_skill_tasks.evaluation import rotate, conjugate

ROOT=Path(__file__).resolve().parents[2]


def _functions():
    utils=ast.parse((ROOT/'robolab/core/utils/usd_utils.py').read_text())
    bbox=[n for n in utils.body if isinstance(n,ast.FunctionDef)and n.name in('get_world_bbox','get_rigid_local_bbox')]
    namespace=dict(Usd=Usd,UsdGeom=UsdGeom,Gf=Gf)
    exec(compile(ast.Module(bbox,[]),'production-usd-bound','exec'),namespace)
    source=ast.parse((ROOT/'robolab/core/world/world_state.py').read_text())
    cls=next(n for n in source.body if isinstance(n,ast.ClassDef)and n.name=='WorldState')
    methods=[n for n in cls.body if isinstance(n,ast.FunctionDef)and n.name in('_get_local_geometry','get_bbox')]
    namespace.update(torch=torch,np=np,Gf=Gf,
        usd_utils=SimpleNamespace(get_world_bbox=namespace['get_world_bbox'],
            get_rigid_local_bbox=namespace['get_rigid_local_bbox']),
        quat_apply_inverse=lambda q,v:rotate(conjugate(q),v),
        transform_points=lambda points,pos,quat:rotate(quat[:,None,:],points)+pos[:,None,:])
    exec(compile(ast.Module(methods,[]),'production-world-geometry','exec'),namespace)
    return namespace


@pytest.mark.parametrize('reset',[False,True])
@pytest.mark.parametrize('scale',[(1.,1.,1.),(2.,3.,4.)])
@pytest.mark.parametrize('mirror',[False,True])
def test_usd_snapshot_cache_preserves_scale_reset_and_mirror_then_applies_live_pose_once(reset,scale,mirror):
    namespace=_functions()
    stage=Usd.Stage.CreateInMemory()
    root=UsdGeom.Xform.Define(stage,'/Body')
    root.AddTranslateOp().Set(Gf.Vec3d(10,20,30))
    root.AddRotateZOp().Set(23.)
    root.AddScaleOp().Set(Gf.Vec3f(*scale))
    child=UsdGeom.Xform.Define(stage,'/Body/Child')
    child.SetResetXformStack(reset)
    child.AddTranslateOp().Set(Gf.Vec3d(10.5,20.25,30)if reset else Gf.Vec3d(.25,.1,0))
    mirror_scale=np.array([-1. if mirror else 1.,1.,1.])
    child.AddScaleOp().Set(Gf.Vec3f(*mirror_scale))
    cube=UsdGeom.Cube.Define(stage,'/Body/Child/Cube')
    cube.GetSizeAttr().Set(1.)
    cube.AddTranslateOp().Set(Gf.Vec3d(.2,0,0))
    def live_pose_is_not_a_usd_reference(*args,**kwargs):
        raise AssertionError('Cache construction must not sample an asynchronous live pose')
    runtime=SimpleNamespace(_local_geometry_cache={},env=SimpleNamespace(device='cpu'),
        _get_prim=lambda *a,**kw:root.GetPrim(),get_pose=live_pose_is_not_a_usd_reference)
    geometry=namespace['_get_local_geometry'](runtime,'object')
    vertices=np.array(list(itertools.product([-.5,.5],repeat=3)))+[.2,0.,0.]
    vertices*=mirror_scale
    if reset:
        expected=Rotation.from_euler('z',23,degrees=True).inv().apply(vertices+[.5,.25,0.])
    else:
        expected=(vertices+[.25,.1,0.])*scale
    np.testing.assert_allclose(geometry['aabb_lower'],expected.min(0),atol=8e-6)
    np.testing.assert_allclose(geometry['aabb_upper'],expected.max(0),atol=8e-6)
    assert namespace['_get_local_geometry'](runtime,'object')is geometry
    live_rotation=Rotation.from_euler('z',90,degrees=True)
    live_q=live_rotation.as_quat()[[3,0,1,2]]
    runtime.get_pose=lambda *a,**kw:(torch.tensor([[1.,2.,3.]]),torch.tensor(live_q[None,:],dtype=torch.float32))
    runtime._get_local_geometry=lambda body:geometry
    corners,centroid=namespace['get_bbox'](runtime,'object')
    moved=live_rotation.apply(expected)+[1.,2.,3.]
    np.testing.assert_allclose(corners.numpy()[0].min(0),moved.min(0),atol=8e-6)
    np.testing.assert_allclose(corners.numpy()[0].max(0),moved.max(0),atol=8e-6)
    np.testing.assert_allclose(centroid.numpy()[0],moved.mean(0),atol=8e-6)


@pytest.mark.parametrize('instanceable',[False,True])
def test_referenced_instance_meshes_contribute_to_rigid_bounds(instanceable):
    namespace=_functions();stage=Usd.Stage.CreateInMemory()
    UsdGeom.Xform.Define(stage,'/Prototype')
    cube=UsdGeom.Cube.Define(stage,'/Prototype/Cube')
    cube.GetSizeAttr().Set(.4)
    cube.AddTranslateOp().Set(Gf.Vec3d(.2,.1,.3))
    root=UsdGeom.Xform.Define(stage,'/Body')
    root.GetPrim().GetReferences().AddInternalReference('/Prototype')
    root.GetPrim().SetInstanceable(instanceable)
    root.AddTranslateOp().Set(Gf.Vec3d(10,20,30))
    root.AddRotateZOp().Set(45.)
    root.AddScaleOp().Set(Gf.Vec3f(2,3,4))
    corners,_=namespace['get_rigid_local_bbox'](root.GetPrim())
    points=np.asarray(corners)
    np.testing.assert_allclose(points.min(0),[0.,-.3,.4],atol=1e-6)
    np.testing.assert_allclose(points.max(0),[.8,.9,2.],atol=1e-6)


def test_jointed_rigid_door_is_not_a_free_payload_even_with_external_joint_prim():
    from robolab.core.navigation.agent_tool.payload import jointed_rigid_names
    stage=Usd.Stage.CreateInMemory()
    door=UsdGeom.Xform.Define(stage,'/Door').GetPrim()
    can=UsdGeom.Xform.Define(stage,'/Can').GetPrim()
    joint=UsdPhysics.RevoluteJoint.Define(stage,'/Constraints/Hinge')
    joint.CreateBody1Rel().SetTargets([door.GetPath()])
    assert jointed_rigid_names({'door':door,'can':can})==frozenset({'door'})

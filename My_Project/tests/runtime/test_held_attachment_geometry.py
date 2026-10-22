"""Attachment geometry must match the shared scale-aware OBB and live centroid."""
import ast
import itertools
from pathlib import Path
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

pytest.importorskip('pxr.Usd')
from pxr import Gf,Usd,UsdGeom

ROOT=Path(__file__).resolve().parents[2]


def production_functions():
    tree=ast.parse((ROOT/'robolab/core/utils/usd_utils.py').read_text())
    bound=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='get_rigid_local_bbox')
    scope=dict(np=np,Usd=Usd,UsdGeom=UsdGeom,Gf=Gf,Any=object,
               validate_arm=lambda arm:arm,_to_numpy=np.asarray)
    exec(compile(ast.Module([bound],[]),'shared-local-bound','exec'),scope)
    tree=ast.parse((ROOT/'robolab/core/runtime/isaac_lift2.py').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef)and n.name=='IsaacLift2Runtime')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef)and n.name=='get_held_object_geometry')
    exec(compile(ast.Module([method],[]),'attachment-geometry','exec'),scope)
    return scope


@pytest.mark.parametrize('scale',[(.35,.60,.35),(2.,3.,4.)])
@pytest.mark.parametrize('live_yaw',[0.,71.])
def test_scaled_offset_body_matches_world_bbox_after_live_pose_and_env_origin(monkeypatch,scale,live_yaw):
    functions=production_functions()
    stage=Usd.Stage.CreateInMemory()
    body=UsdGeom.Xform.Define(stage,'/Body')
    body.AddTranslateOp().Set(Gf.Vec3d(10.,20.,30.))
    body.AddRotateZOp().Set(37.)
    body.AddScaleOp().Set(Gf.Vec3f(*scale))
    cube=UsdGeom.Cube.Define(stage,'/Body/Cube')
    cube.GetSizeAttr().Set(.4)
    cube.AddTranslateOp().Set(Gf.Vec3d(.1,-.2,.3))
    corners,centroid=functions['get_rigid_local_bbox'](body.GetPrim())
    corners=np.array(corners);centroid=np.array(centroid)
    live=Rotation.from_euler('z',live_yaw,degrees=True)
    live_quaternion=live.as_quat()[[3,0,1,2]]
    origin=np.array([7.,-5.,2.]);relative_root=np.array([1.,2.,3.])
    bbox_env=live.apply(corners)+relative_root
    world=SimpleNamespace(get_dimensions=lambda name:np.ptp(corners,axis=0),
        get_bbox=lambda name,env_id:(bbox_env,live.apply(centroid)+relative_root))
    module=types.ModuleType('robolab.core.world.world_state')
    module.get_world=lambda env:world
    monkeypatch.setitem(sys.modules,module.__name__,module)
    # The old implementation needs these to execute its independent USD path.
    omni=types.ModuleType('omni');omni.__path__=[]
    usd=types.ModuleType('omni.usd');usd.get_context=lambda:SimpleNamespace(get_stage=lambda:stage)
    omni.usd=usd
    monkeypatch.setitem(sys.modules,'omni',omni)
    monkeypatch.setitem(sys.modules,'omni.usd',usd)
    obj=SimpleNamespace(cfg=SimpleNamespace(prim_path='/Body'),data=SimpleNamespace(
        root_pos_w=(origin+relative_root)[None,:],root_quat_w=live_quaternion[None,:]))
    runtime=SimpleNamespace(check_object_in_hand=lambda arm:True,
        _object_in_hand={0:'object'},_resolved_scene_prim_path=lambda path:path,
        env=SimpleNamespace(scene=SimpleNamespace(rigid_objects={'object':obj},env_origins=origin[None,:])))
    attached=functions['get_held_object_geometry'](runtime,0)
    np.testing.assert_allclose(attached['dimensions'],.4*np.array(scale),atol=2e-7)
    expected_center=origin+relative_root+live.apply(np.array([.1,-.2,.3])*scale)
    np.testing.assert_allclose(attached['position_world'],expected_center,atol=2e-7)
    np.testing.assert_allclose(attached['quaternion_wxyz_world'],live_quaternion,atol=1e-12)
    offsets=np.array(list(itertools.product([-.5,.5],repeat=3)))*attached['dimensions']
    attachment_corners=live.apply(offsets)+attached['position_world']
    expected_world=bbox_env+origin
    # Match corners without relying on USD corner enumeration order.
    for point in attachment_corners:
        assert np.min(np.linalg.norm(expected_world-point,axis=1))<2e-7


def test_no_hand_contact_never_constructs_an_attachment():
    method=production_functions()['get_held_object_geometry']
    assert method(SimpleNamespace(check_object_in_hand=lambda arm:False),0)is None

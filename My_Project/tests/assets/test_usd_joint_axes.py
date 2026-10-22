"""Pure USD regression; run with the Isaac USD Python/lib paths enabled."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip('pxr.Usd')
from pxr import Gf, Usd, UsdGeom, UsdPhysics

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('tested_usd_joint', ROOT/'robolab/tasks/single_skill_tasks/_usd_joint.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.mark.parametrize('yaw', [-37., 8., 90.])
def test_joint_axis_world_rotation_with_nonuniform_scale(yaw):
    stage = Usd.Stage.CreateInMemory()
    body = UsdGeom.Xform.Define(stage,'/body')
    body.AddRotateZOp().Set(yaw)
    body.AddScaleOp().Set(Gf.Vec3f(1.4, .8, 1.2))
    joint = UsdPhysics.PrismaticJoint.Define(stage,'/body/joint')
    joint.CreateBody0Rel().SetTargets(['/body'])
    joint.CreateAxisAttr('Y')
    actual = module._joint_axis_world(stage,joint.GetPrim())
    expected = [-np.sin(np.deg2rad(yaw)), np.cos(np.deg2rad(yaw)),0.]
    np.testing.assert_allclose(actual,expected,atol=1e-6)


def test_task26_closed_displacement_matches_recorded_physics():
    scene=ROOT/'assets/optimized_sinle_skill_tasks_small/Task_26_close_drawerA1/seeds/development/seed_0001.usda'
    ref=module.joint_reference(str(scene),'/root/kitchen/model_drawer/E_drawer_59/PrismaticJoint_drawer_down')
    initial=np.array([5.195995807647705,-1.627652645111084,1.2390122413635254])
    final=np.array([5.182260036468506,-1.5274473428726196,1.2390122413635254])
    residual=final-initial-np.asarray(ref.axis_world)*ref.delta
    assert np.linalg.norm(residual)<.002

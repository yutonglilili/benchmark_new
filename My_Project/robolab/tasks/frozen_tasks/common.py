"""Bind the immutable seed selected by the benchmark to the Lift2 runtime."""

import os
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from pxr import Gf, Usd, UsdGeom

from robolab.core.task.subtask import Subtask
from robolab.core.world.world_state import get_world
from robolab.tasks.combo_skill_tasks import common as combo
from robolab.tasks.frozen_tasks.evaluation import evaluate
from robolab.tasks.frozen_tasks.plans import stages

LIFT2_ROBOT_PROFILE = combo.LIFT2_ROBOT_PROFILE


def special_references(path, number, movable, targets, refs):
    if number not in (55, 64):
        return
    stage = Usd.Stage.Open(path)
    cache = UsdGeom.XformCache()
    obj = "chair" if number == 55 else "cup"
    pose = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(movable[obj]))
    refs[obj + "_axis"] = list(pose.RemoveScaleShear().GetInverse().TransformDir(Gf.Vec3d.ZAxis()))
    if number == 64:
        pegs = []
        for mesh in Usd.PrimRange(stage.GetPrimAtPath(targets["rack"])):
            if not mesh.IsA(UsdGeom.Mesh) or not mesh.GetParent().GetName().startswith("E_part"):
                continue
            points = np.asarray(UsdGeom.Mesh(mesh).GetPointsAttr().Get())
            mat = np.asarray(cache.GetLocalToWorldTransform(mesh))
            xyz = points @ mat[:3, :3] + mat[3, :3]
            pegs.append(xyz[xyz[:, 2] > xyz[:, 2].max() - 0.003].mean(0).tolist())
        if len(pegs) < 4:
            raise ValueError("Missing cup rack pegs")
        refs["pegs"] = pegs


def bind(key, movable, targets, joints):
    number = int(key.split("_")[1])
    plan = stages(number)
    path = os.environ.get("ROBOLAB_TASK_SCENE_USD") or str(
        Path(__file__).resolve().parents[3] / "assets/optimized_frozen_tasks" / key / "scene.usda"
    )
    scene, refs = combo.prepare(path, movable, targets, joints)
    special_references(path, number, movable, targets, refs)

    def success(env, env_id=None):
        _, result = evaluate(get_world(env), key, plan, refs)
        return bool(result[env_id]) if env_id is not None else result

    def milestone(env, env_id=None, *, name):
        done, _ = evaluate(get_world(env), key, plan, refs)
        return bool(done[name][env_id]) if env_id is not None else done[name]

    conditions = {name: partial(milestone, name=name) for name in plan}
    conditions["final_state"] = success
    return SimpleNamespace(
        scene=scene,
        joints={k: refs[k] for k in joints},
        terminations=combo.make_terminations(success, {}),
        subtasks=[Subtask(name=key, conditions=conditions, logical="all")],
    )

"""Scene assembly and framework integration for composed tasks."""

import os
from functools import partial
from pathlib import Path

import torch
from pxr import Gf, Usd, UsdGeom, UsdPhysics

from robolab.core.task.subtask import Subtask
from robolab.core.world.world_state import get_world
from robolab.tasks.single_skill_tasks import common as single
from robolab.tasks.benchmark_geometry import NAVIGATION_MAX_DISTANCE, settled, clear_of_grippers
from robolab.tasks.combo_skill_tasks import evaluation
from robolab.tasks.combo_skill_tasks.progress_recording import make_observer


def task_scene(name):
    return os.environ.get(single.SCENE_OVERRIDE_ENV) or str(
        Path(__file__).resolve().parents[3] / "assets/optimized_combo_skill_tasks" / name / "scene.usda")


def _pose(stage, path):
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(path))
    q = matrix.RemoveScaleShear().ExtractRotationQuat()
    return (torch.tensor(tuple(matrix.ExtractTranslation()), dtype=torch.float64),
            torch.tensor((q.GetReal(), *q.GetImaginary()), dtype=torch.float64))


def prepare(scene_path, movable, targets, joints):
    """Validate aliases/physics and bind joint references to the actual seed."""
    stage = Usd.Stage.Open(scene_path)
    if stage is None:
        raise ValueError(f"Cannot open {scene_path}")
    for alias, path in (movable | targets).items():
        prim = stage.GetPrimAtPath(path)
        if not prim.IsValid():
            raise ValueError(f"{alias}: missing prim {path} in {scene_path}")
        if alias in movable:
            rigid = UsdPhysics.RigidBodyAPI(prim)
            if not rigid or not rigid.GetRigidBodyEnabledAttr().Get() or rigid.GetKinematicEnabledAttr().Get():
                raise ValueError(f"{alias}: expected an enabled dynamic rigid body")
    bbox = UsdGeom.BBoxCache(0, ["default", "render", "proxy"])
    refs = {"initial_centers": {
        alias: list(bbox.ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedBox().GetMidpoint())
        for alias, path in movable.items()
    }}
    refs["navigation_anchors"] = {}
    for alias, path in (movable | targets).items():
        box = bbox.ComputeWorldBound(stage.GetPrimAtPath(path))
        lo, hi = box.GetRange().GetMin(), box.GetRange().GetMax()
        refs["navigation_anchors"][alias] = {
            "corners": [list(box.GetMatrix().Transform(Gf.Vec3d(x, y, z)))
                        for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
            "quaternion": _pose(stage, path)[1].tolist(),
        }
    for alias, (fixed, joint_path, closed_side) in joints.items():
        ref = single.closed_reference(stage, stage.GetPrimAtPath(joint_path), movable[alias], fixed, closed_side)
        if ref["fixed_path"] != targets[fixed]:
            raise ValueError(f"{joint_path} body0 differs from {targets[fixed]}")
        refs[alias] = ref
    scene = single.build_scene(scene_path, movable, targets)
    # The shared importer adds aliases after @configclass decoration. Expose
    # them to annotation-based task validation as well as attribute lookup.
    scene.__annotations__ = dict(scene.__annotations__)
    for alias in movable | targets:
        scene.__annotations__[alias] = type(getattr(scene, alias))
    return scene, refs


def evaluate(env, *, task_key, stages, references, score_stages=None):
    world = get_world(env)
    conditions = {}
    navigation = {}
    dependencies = {}
    final_names = []
    gated = []
    for name, spec in stages.items():
        kind, object = spec["kind"], spec["object"]
        if kind == "navigate":
            if spec["max_distance"] != NAVIGATION_MAX_DISTANCE:
                raise ValueError(f"{name}: inconsistent benchmark navigation threshold")
            anchor = references["navigation_anchors"][object] if spec.get("anchor") == "initial" else None
            # Reuse the robot-to-target test only within this physics sample.
            key = (object, spec.get("anchor"))
            if key not in navigation:
                navigation[key] = evaluation.navigation_near(world, object, anchor=anchor)
            value = navigation[key]
            # For "arrive with X", measure X at the destination directly.
            for dep in spec.get("after", ()):
                if stages[dep]["kind"] == "grasp":
                    value = value & evaluation.navigation_near(world, object, origin=stages[dep]["object"])
        elif kind == "grasp":
            value = evaluation.pickup(world, object)
        elif kind == "place":
            value = evaluation.placement(world, object, spec["target"], spec["mode"])
        elif kind == "open":
            value = evaluation.joint_open(world, object, references[object])
        elif kind == "close":
            value = evaluation.joint_closed(world, object, references[object])
        else:
            raise ValueError(f"Unknown stage kind {kind}")
        if spec.get("final"):
            value = value & clear_of_grippers(world, object)
            bodies = (object, spec["target"]) if kind == "place" else (object,)
            value = settled(world, f"{task_key}:{name}", value, *bodies)
        if kind == "close":
            gated.append(name)
        conditions[name] = value
        dependencies[name] = spec.get("after", ())
        if spec.get("final", False):
            final_names.append(name)
    return evaluation.progress(world, f"combo::{task_key}", conditions, dependencies,
                               final_names, env.episode_length_buf, gated=gated,
                               observer_factory=lambda: make_observer(task_key, stages, score_stages))


def stage_success(env, *, stage, task_key, stages, references, score_stages=None, env_id=None):
    done, _ = evaluate(env, task_key=task_key, stages=stages, references=references,
                       score_stages=score_stages)
    return bool(done[stage][env_id]) if env_id is not None else done[stage]


def make_subtasks(success, task_key, stages, references, score_stages=None):
    # Historical credit and live final conditions share one evaluation state.
    conditions = {name: partial(stage_success, stage=name, task_key=task_key,
                               stages=stages, references=references,
                               score_stages=score_stages) for name in stages}
    conditions["final_state"] = success
    return [Subtask(name=task_key, conditions=conditions, logical="all")]


LIFT2_ROBOT_PROFILE = single.LIFT2_ROBOT_PROFILE
LIFT2_AGENT_TOOLS = tuple(dict.fromkeys((*single.LIFT2_AGENT_TOOLS,
                                      "lift2.get_room_context@1", "lift2.get_room_navigation_route@1")))
make_terminations = single.make_terminations

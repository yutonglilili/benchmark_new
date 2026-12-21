"""Scene assembly and framework integration for composed tasks."""

import os
from functools import partial
from pathlib import Path

import torch
from pxr import Gf, Usd, UsdGeom, UsdPhysics

from robolab.core.task.subtask import Subtask
from robolab.core.world.world_state import get_world
from robolab.tasks.single_skill_tasks import common as single
from robolab.tasks.benchmark_geometry import settled, clear_of_grippers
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
    dependencies = {}
    final_names, bodies, gated = [], [], []
    for name, spec in stages.items():
        kind, obj = spec["kind"], spec["object"]
        if kind == "navigate":
            anchor = references["navigation_anchors"][obj] if spec.get("anchor") == "initial" else None
            value = evaluation.navigation_near(world, obj, anchor=anchor)
        elif kind == "place":
            value = evaluation.placed(world, spec)
            bodies.append(spec["target"])
            if spec["mode"] == "shelf":
                bodies.append("shelf")
        elif kind == "open":
            value = evaluation.joint_open(world, obj, references[obj])
        elif kind == "close":
            value = evaluation.joint_closed(world, obj, references[obj])
            if spec.get("outside"):
                # A closed source drawer only counts after the item is out.
                value &= evaluation.placement(world, spec["outside"], obj, "outside")
            else:
                gated.append(name)
        else:
            raise ValueError(f"Unknown stage kind: {kind}")
        conditions[name] = value
        dependencies[name] = spec.get("after", ())
        if spec.get("final"):
            final_names.append(name)
            bodies.append(obj)

    # Milestones are instantaneous. Only the simultaneous terminal scene
    # must remain released and motionless for the shared stability interval.
    valid = torch.stack([conditions[n] for n in final_names], -1).all(-1)
    for name in final_names:
        valid &= clear_of_grippers(world, stages[name]["object"])
    success = settled(world, f"combo:{task_key}", valid, *dict.fromkeys(bodies))
    return evaluation.progress(world, f"combo::{task_key}", conditions, dependencies,
                               final_names, env.episode_length_buf, gated=gated, success=success,
                               observer_factory=lambda: make_observer(task_key, stages, score_stages, cumulative=True))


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

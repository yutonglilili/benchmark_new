"""Build deterministic evaluation-only USD layers from the reviewed Frozen scenes."""

import argparse
import json
import os
from pathlib import Path
import random
import sys

from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.assets import build_single_skill_seeds as seeds
from scripts.assets.optimize_single_skill_tasks import _joint_position

CFG = json.loads((ROOT / "configs/benchmark/frozen_seed_pipeline.json").read_text())
TASKS = json.loads((ROOT / CFG["task_catalog"]).read_text())
MODULES = Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics


def position(stage, joint):
    return _joint_position(stage, joint, *seeds._joint_bodies(joint), Gf, UsdGeom, UsdPhysics)[1]


def shift(stage, path, dx, dy, yaw, pivot=None):
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(path))
    center = matrix.ExtractTranslation() if pivot is None else pivot
    spin = Gf.Matrix4d(1).SetRotate(Gf.Rotation(Gf.Vec3d.ZAxis(), yaw))
    next_pose = (
        matrix
        * Gf.Matrix4d(1).SetTranslate(-center)
        * spin
        * Gf.Matrix4d(1).SetTranslate(center + Gf.Vec3d(dx, dy, 0))
    )
    seeds._set_world_matrix(stage, path, next_pose, Sdf, Usd, UsdGeom)


def set_joint(stage, joint, value):
    # Rotate about the authored hinge or slide from the current world pose.
    # Preserve the physical end stops when making the new start the joint zero.
    slide = joint.IsA(UsdPhysics.PrismaticJoint)
    kind = "linear" if slide else "angular"
    old = position(stage, joint)
    body = stage.GetPrimAtPath(seeds._joint_bodies(joint)[1])
    before = UsdGeom.XformCache().GetLocalToWorldTransform(body)
    seeds._apply_rebased_joint_pose(
        stage, joint, "prismatic" if slide else "revolute", value - old if slide else value, MODULES
    )
    for side in ("lower", "upper"):
        attr = joint.GetAttribute(f"physics:{side}Limit")
        attr.Set(attr.Get() - value)
    joint.AddAppliedSchema("PhysicsJointStateAPI:" + kind)
    for field in ("position", "velocity"):
        joint.CreateAttribute(f"state:{kind}:physics:{field}", Sdf.ValueTypeNames.Float, False).Set(0.0)
    after = UsdGeom.XformCache().GetLocalToWorldTransform(body)
    return before.GetInverse() * after


def randomize(stage, number, task, rng):
    movable = task["movable"]
    joints = task["joints"]
    deltas = {}
    for name, path in movable.items():
        if name in joints or name == "lid":
            continue
        confined = name in CFG["confined"].get(number, [])
        distance, angle = CFG["confined_m_deg" if confined else "jitter_m_deg"]
        # Preserve narrow contacts and supporting pairs.
        group = [task["roots"].get(name, path)]
        if number == "37":
            group.append(task["targets"]["rack"])
            distance = 0.012
        if number == "47":
            if name == "corn":
                group.append(task["targets"]["plate"])
            else:
                group = [path.rsplit("/", 1)[0]]
            distance = 0.018
        dx, dy, yaw = [rng.uniform(-limit, limit) for limit in (distance, distance, angle)]
        pivot = (
            UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(group[0])).ExtractTranslation()
        )
        for root in group:
            shift(stage, root, dx, dy, yaw, pivot)
        deltas[name] = dict(roots=group, xy_m=[dx, dy], yaw_deg=yaw)
    joint_states = {}
    for name, (_, path, side) in joints.items():
        joint = stage.GetPrimAtPath(path)
        slide = joint.IsA(UsdPhysics.PrismaticJoint)
        lo, hi = [joint.GetAttribute(f"physics:{s}Limit").Get() for s in ("lower", "upper")]
        if (number, name) in (("40", "upper"), ("49", "lower")):
            value = lo + rng.uniform(78, 95)
        elif number == "59":
            value = lo + rng.uniform(0.87, 0.93) * (hi - lo)
        elif name == "screen":
            value = rng.uniform(-4, 4)
        elif name == "knob":
            value = rng.uniform(0, 5)
        else:
            amount = rng.uniform(0, 0.012 if slide else 5.0)
            value = lo + amount if side == "lower" else hi - amount
        delta = set_joint(stage, joint, value)
        carried = CFG["joint_contents"].get(number, {}).get(name)
        if carried:
            root = task["roots"].get(carried, movable[carried])
            m = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(root))
            seeds._set_world_matrix(stage, root, m * delta, Sdf, Usd, UsdGeom)
        joint_states[name] = dict(path=path, position=value, limits=[lo, hi], carried=carried)
    nav = CFG["navigation_start"]
    dx, dy, yaw = [
        rng.uniform(-a, a) for a in (nav["xy_jitter_m"], nav["xy_jitter_m"], nav["yaw_jitter_deg"])
    ]
    shift(stage, nav["prim_path"], dx, dy, yaw)
    light = seeds._sample_lighting(stage, rng, CFG["lighting"], MODULES)
    return dict(
        transforms=deltas,
        joint_states=joint_states,
        navigation_start=dict(xy_m=[dx, dy], yaw_deg=yaw),
        lighting=light,
        physics_scene=dict(prim_path="/root/Task47PhysicsScene" if number == "47" else "/PhysicsScene"),
    )


def build(number, attempts):
    task = TASKS[number]
    scene = ROOT / CFG["scene_root"] / task["key"] / "scene.usda"
    folder = scene.parent / "seeds"
    (folder / "evaluation").mkdir(parents=True, exist_ok=True)
    base = Usd.Stage.Open(str(scene))
    manifest = dict(
        schema_version=2,
        protocol_version=CFG["protocol_version"],
        task_id="frozen_" + number,
        base_scene_usd=seeds._project_path(scene),
        base_scene_sha256=seeds._sha256(scene),
        seeds=[],
    )
    for seed in range(CFG["evaluation"][0], CFG["evaluation"][1] + 1):
        out = folder / "evaluation" / f"seed_{seed:04}.usda"
        layer = Sdf.Layer.CreateAnonymous("seed.usda")
        stage = Usd.Stage.Open(base.GetRootLayer(), layer)
        stage.SetEditTarget(layer)
        attempt = attempts.get(f"{number}/{seed}", 0)
        key = seeds._stable_rng_seed(CFG["protocol_version"], f"{task['key']}_{attempt}", seed)
        row = randomize(stage, number, task, random.Random(key))
        del stage
        layer.pseudoRoot.SetInfo("upAxis", "Z")
        layer.pseudoRoot.SetInfo("metersPerUnit", 1.0)
        layer.defaultPrim = "root"
        layer.subLayerPaths = [os.path.relpath(scene, out.parent)]
        layer.Export(str(out))
        manifest["seeds"].append(
            dict(
                seed_id=seed,
                partition="evaluation",
                rng_seed=key,
                attempt=attempt,
                scene_usd=seeds._project_path(out),
                scene_sha256=seeds._sha256(out),
                **row,
            )
        )
    seeds._write_json(folder / "manifest.json", manifest)
    print(number, len(manifest["seeds"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="*")
    args = parser.parse_args()
    retries = CFG.get("resamples", {})
    for task_id in args.tasks or TASKS:
        build(task_id, retries)

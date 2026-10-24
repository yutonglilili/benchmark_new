#!/usr/bin/env python3
"""Seed-only pose/light overrides; reuse the existing combo sampling distributions.

Contained objects and hooked cups follow their support as a group, not independent
world-space jitter. Outputs remain candidates until the separate PhysX validator passes.
"""
import argparse
import json
import math
import os
import random
from pathlib import Path
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics
from audit_frozen_task_roles import ROOT, under
from build_frozen_task_scenes import digest, save_json
from build_single_skill_seeds import (_sample_object, _sample_container, _sample_lighting,
    _stable_rng_seed, _partition_schedule, _apply_rebased_joint_pose, _set_world_matrix)
from optimize_single_skill_tasks import _joint_position

MODULES = Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics


def copy_stage_timing(target, source):
    """Timeline metadata must be authored on the seed root, not merely sublayered."""
    target.SetStartTimeCode(source.GetStartTimeCode())
    target.SetEndTimeCode(source.GetEndTimeCode())
    target.SetTimeCodesPerSecond(source.GetTimeCodesPerSecond())
    target.SetFramesPerSecond(source.GetFramesPerSecond())


def box(stage, path):
    return UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default", "render", "proxy"], useExtentsHint=False).ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedRange()


def transform_group(stage, root, dx, dy, yaw):
    """Apply a rigid world-space delta without decomposing non-uniform/sheared transforms."""
    cache = UsdGeom.XformCache()
    prim = stage.GetPrimAtPath(root)
    pivot = cache.GetLocalToWorldTransform(prim).ExtractTranslation()
    a = Gf.Matrix4d().SetTranslate(-pivot)
    r = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), yaw))
    b = Gf.Matrix4d().SetTranslate(pivot + Gf.Vec3d(dx, dy, 0))
    delta = a * r * b
    paths = [root] + [str(p.GetPath()) for p in Usd.PrimRange(prim)
                     if p != prim and UsdGeom.Xformable(p) and UsdGeom.Xformable(p).GetResetXformStack()]
    matrices = {p: cache.GetLocalToWorldTransform(stage.GetPrimAtPath(p)) * delta for p in paths}
    for p, m in matrices.items():
        # Explicitly remove reset semantics when authoring a compensated local matrix.
        _set_world_matrix(stage, p, m, Sdf, Usd, UsdGeom)
    return delta


def follow_delta(stage, path, delta):
    prim = stage.GetPrimAtPath(path)
    cache = UsdGeom.XformCache()
    paths = [path] + [str(p.GetPath()) for p in Usd.PrimRange(prim)
                     if p != prim and UsdGeom.Xformable(p) and UsdGeom.Xformable(p).GetResetXformStack()]
    matrices = {p: cache.GetLocalToWorldTransform(stage.GetPrimAtPath(p)) * delta for p in paths}
    for p, matrix in matrices.items():
        _set_world_matrix(stage, p, matrix, Sdf, Usd, UsdGeom)


def build(folder, config, selected=None, attempt=0):
    meta = json.loads((folder / "task_manifest.json").read_text())
    roles = meta["roles"]
    base = folder / "scene.usda"
    source_hash = digest(ROOT / meta["source"])
    record_path = folder / "seeds/manifest.json"
    previous = json.loads(record_path.read_text()) if record_path.exists() else {"seeds": []}
    records = {r["seed_id"]: r for r in previous["seeds"]}
    # Fixed support furniture and landmarks are not seed variables.
    containers = roles["articulated"] + [p for p in roles["fixed"]
        if not any(t in p for t in config["fixed_landmark_tokens"]) and p.count("/") == 3]
    objects = roles["free"]
    source = Usd.Stage.Open(str(base))
    followers = {}
    for obj in objects:
        ob = box(source, obj)
        center = ob.GetMidpoint()
        choices = []
        for container in containers:
            cb = box(source, container)
            if cb.IsEmpty():
                continue
            lo, hi = cb.GetMin(), cb.GetMax()
            if all(lo[i]-.005 <= center[i] <= hi[i]+.005 for i in range(3)):
                choices.append((math.prod(cb.GetSize()), container))
        if choices:
            followers[obj] = min(choices)[1]
    for group in config["linked_groups"].get(str(roles["id"]), []):
        parent, *children = group
        for child in children:
            followers[child] = parent
    schedule = _partition_schedule(config["partitions"])
    for seed_id, split, _ in schedule:
        if selected and seed_id not in selected:
            continue
        output = folder / "seeds" / split / f"seed_{seed_id:04d}.usda"
        output.parent.mkdir(parents=True, exist_ok=True)
        layer = Sdf.Layer.CreateAnonymous("seed.usda")
        layer.subLayerPaths = [str(base)]
        stage = Usd.Stage.Open(layer)
        stage.SetEditTarget(layer)
        layer.defaultPrim = "root"
        UsdGeom.SetStageUpAxis(stage, UsdGeom.GetStageUpAxis(source))
        UsdGeom.SetStageMetersPerUnit(stage, UsdGeom.GetStageMetersPerUnit(source))
        copy_stage_timing(stage, source)
        rng_seed = _stable_rng_seed(config["protocol_version"], meta["task_id"], seed_id)
        rng = random.Random(rng_seed + attempt * 1000000007)
        sampled = {}
        # Preserve support contacts and cavities by moving contained contents with their host.
        for p in containers + [p for p in objects if p not in followers]:
            small = p in objects and p not in containers
            sampler = _sample_object if small else _sample_container
            cfg = config["randomization"]["ordinary_object" if small else "articulated_asset"]
            dx, dy, yaw, cardinal, jitter = sampler(rng, cfg)
            delta = transform_group(stage, p, dx, dy, yaw)
            sampled[p] = {"dx": dx, "dy": dy, "yaw": yaw, "cardinal": cardinal,
                          "yaw_jitter": jitter, "class": "object" if small else "container"}
            for child, parent in followers.items():
                if parent == p:
                    follow_delta(stage, child, delta)
                    sampled[child] = {"class": "object_follow", "parent": p}
        joint_record = None
        js = config["joint_sampling"].get(str(roles["id"]))
        if js:
            prim = stage.GetPrimAtPath(js["path"])
            joint = UsdPhysics.Joint(prim)
            b0 = str(joint.GetBody0Rel().GetTargets()[0])
            b1 = str(joint.GetBody1Rel().GetTargets()[0])
            kind, current = _joint_position(stage, prim, b0, b1, Gf, UsdGeom, UsdPhysics)
            lower = prim.GetAttribute("physics:lowerLimit").Get()
            upper = prim.GetAttribute("physics:upperLimit").Get()
            closed = lower if js["closed_limit"] == "lower" else upper
            direction = 1 if closed == lower else -1
            opening = rng.uniform(0, 8) if js["mode"] == "open" else rng.uniform(.35, .85)*(upper-lower)
            target = closed + direction*opening
            before = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(b1))
            _apply_rebased_joint_pose(stage, prim, "prismatic" if kind == "linear" else "revolute",
                                     target-current if kind == "linear" else target, MODULES)
            after = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(b1))
            # Contents of an opening drawer must follow its new joint pose too.
            if kind == "linear":
                for child, parent in followers.items():
                    if under(b1, parent):
                        follow_delta(stage, child, before.GetInverse()*after)
            for attr, value in (("physics:lowerLimit", lower-target), ("physics:upperLimit", upper-target),
                                (f"state:{kind}:physics:position", 0.), (f"state:{kind}:physics:velocity", 0.)):
                prim.CreateAttribute(attr, Sdf.ValueTypeNames.Float, custom=False).Set(float(value))
            # Preserve the physical spring target, if one existed, under the new coordinate origin.
            target_attr = prim.GetAttribute(f"drive:{kind}:physics:targetPosition")
            if target_attr and target_attr.Get() is not None:
                target_attr.Set(float(target_attr.Get())-target)
            joint_record = {**js, "sampled_position": target, "opening": opening, "original_limits": [lower, upper]}
        light = _sample_lighting(stage, rng, config["randomization"]["lighting"], MODULES)
        stage = None
        layer.subLayerPaths = [os.path.relpath(base, output.parent)]
        layer.Export(str(output))
        records[seed_id] = {"seed_id": seed_id, "split": split, "rng_seed": rng_seed,
            "attempt": attempt, "scene_usd": str(output.relative_to(ROOT)), "scene_sha256": digest(output),
            "root_states": sampled, "joint_states": joint_record, "lighting": light,
            "validation_status": "pending"}
    assert digest(ROOT / meta["source"]) == source_hash
    save_json(record_path, {"protocol_version": config["protocol_version"], "task_id": meta["task_id"],
        "base_scene_sha256": digest(base), "partitions": config["partitions"], "followers": followers,
        "seeds": [records[k] for k in sorted(records)]})
    print(meta["task_id"], "seeds", len(records), "followers", followers, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", type=int, action="append")
    parser.add_argument("--seed", type=int, action="append")
    parser.add_argument("--attempt", type=int, default=0)
    parser.add_argument("--rebuild-existing", action="store_true", help="Rebuild each accepted candidate with its recorded attempt")
    args = parser.parse_args()
    config = json.loads((ROOT / "configs/benchmark/frozen_task_seed_pipeline.json").read_text())
    for folder in sorted((ROOT / config["scene_root"]).glob("Task_*")):
        if not args.task or int(folder.name.split("_")[1]) in args.task:
            if args.rebuild_existing:
                manifest = json.loads((folder / "seeds/manifest.json").read_text())
                by_attempt = {}
                for record in manifest["seeds"]:
                    if not args.seed or record["seed_id"] in args.seed:
                        by_attempt.setdefault(record["attempt"], []).append(record["seed_id"])
                for attempt, selected in sorted(by_attempt.items()):
                    build(folder, config, selected, attempt)
            else:
                build(folder, config, args.seed, args.attempt)

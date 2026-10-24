#!/usr/bin/env python3
"""Task-local motion allowlists. Never recook geometry or normalize tuned physics."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics
from audit_frozen_task_roles import ROOT, expand, under
from build_single_skill_seeds import _set_world_matrix


def save_json(path, data):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(config, raw):
    task = expand(config, raw)
    source, = (ROOT / config["source_dir"]).glob(f'Task_{task["id"]:02d}_*.usda')
    before_hash = digest(source)
    folder = ROOT / config["output_dir"] / source.stem
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / "scene.usda"
    layer = Sdf.Layer.CreateAnonymous("scene.usda")
    layer.subLayerPaths = [str(source)]
    source_stage = Usd.Stage.Open(str(source))
    stage = Usd.Stage.Open(layer)
    for p in task["free"] + task["fixed"] + task["articulated"] + task["movable_only"]:
        if not stage.GetPrimAtPath(p):
            raise ValueError(f"Missing task asset {p}")
    layer.defaultPrim = "root"
    UsdGeom.SetStageUpAxis(stage, UsdGeom.GetStageUpAxis(source_stage))
    UsdGeom.SetStageMetersPerUnit(stage, UsdGeom.GetStageMetersPerUnit(source_stage))
    stage.SetTimeCodesPerSecond(source_stage.GetTimeCodesPerSecond())
    stage.SetFramesPerSecond(source_stage.GetFramesPerSecond())
    # A nonzero timeline range avoids the single-frame sensor/controller reset.
    if stage.GetEndTimeCode() <= stage.GetStartTimeCode():
        stage.SetStartTimeCode(0)
        stage.SetEndTimeCode(1000000)
    prims = list(stage.Traverse())
    for prim in prims:
        if prim.IsA(UsdPhysics.Scene):
            attr = prim.GetAttribute("physxScene:gpuCollisionStackSize")
            value = attr.Get() if attr else None
            prim.CreateAttribute("physxScene:gpuCollisionStackSize", Sdf.ValueTypeNames.UInt, custom=False).Set(max(int(value or 0), 268435456))
    joints, movable, bases = set(), set(), set()
    for prim in prims:
        p = str(prim.GetPath())
        if not prim.IsA(UsdPhysics.Joint):
            continue
        j = UsdPhysics.Joint(prim)
        b0, b1 = list(map(str, j.GetBody0Rel().GetTargets())), list(map(str, j.GetBody1Rel().GetTargets()))
        if any(under(p, root) for root in task["articulated"]) and prim.GetTypeName() != "PhysicsFixedJoint":
            if task["movable_only"] and not any(b in task["movable_only"] for b in b1):
                continue
            if not b1 or not all(stage.GetPrimAtPath(b) for b in b0 + b1):
                raise ValueError(f"Invalid joint endpoints {p}")
            joints.add(p)
            movable.update(b1)
            bases.update(b0)
        elif any(under(p, root) for root in task["free"]) and j.GetJointEnabledAttr().Get() is not False:
            # Keep existing internal assembly constraints; do not break an alarm clock apart.
            if b0 and b1 and all(any(under(b, r) for r in task["free"]) for b in b0 + b1):
                joints.add(p)
    bases -= movable
    retained, frozen, removed_roots, disabled_graphs = [], [], [], []
    for prim in prims:
        if not prim or not prim.IsActive():
            continue
        p = str(prim.GetPath())
        rb = UsdPhysics.RigidBodyAPI(prim)
        free = any(under(p, root) for root in task["free"])
        if rb:
            if p in movable:
                rb.CreateRigidBodyEnabledAttr().Set(True)
                rb.CreateKinematicEnabledAttr().Set(False)
                retained.append(p)
            elif free:
                # Disabled child rigid bodies often form a deliberate compound body.
                if rb.GetRigidBodyEnabledAttr().Get() is not False:
                    rb.CreateKinematicEnabledAttr().Set(False)
                    retained.append(p)
            elif p in bases:
                rb.CreateRigidBodyEnabledAttr().Set(True)
                rb.CreateKinematicEnabledAttr().Set(True)
            else:
                if rb.GetRigidBodyEnabledAttr().Get() is not False:
                    frozen.append(p)
                rb.CreateRigidBodyEnabledAttr().Set(False)
        if prim.IsA(UsdPhysics.Joint):
            UsdPhysics.Joint(prim).CreateJointEnabledAttr().Set(p in joints)
        # Kinematic appliance bases use ordinary joints, like the previous task optimizer.
        # Retain existing free-object articulations and their internal constraints.
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI) and not free:
            prim.RemoveAPI(UsdPhysics.ArticulationRootAPI)
            schemas = prim.GetMetadata("apiSchemas")
            if schemas and "PhysxArticulationAPI" in schemas.GetAppliedItems():
                prim.RemoveAppliedSchema("PhysxArticulationAPI")
            removed_roots.append(p)
        if prim.GetTypeName() == "OmniGraph" and not any(under(p, r) for r in task["free"] + task["articulated"]):
            prim.SetActive(False)
            disabled_graphs.append(p)
    for root in task["free"]:
        if not any(under(p, root) for p in retained):
            raise ValueError(f"No active graspable rigid body under {root}")
    rest_config = json.loads((ROOT / "configs/benchmark/frozen_task_rest_poses.json").read_text())
    rest_record = next((r for r in rest_config["tasks"] if r["task_id"] == f'Task_{task["id"]:02d}'), None)
    if rest_record and rest_record["source_sha256"] != before_hash:
        raise ValueError("Source changed: remeasure resting poses before applying an old pose correction")
    rest_poses = rest_record["bodies"] if rest_record else {}
    for p, rows in rest_poses.items():
        assert p in retained and any(under(p, root) for root in task["free"])
        before = UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(p))
        simulated = Gf.Matrix4d(*[value for row in rows for value in row])
        # PhysX may decompose a nonuniform/sheared parent transform. Apply only
        # the measured rigid rotation/translation, never its rewritten scale.
        gram_error = max(abs(sum(before[i][k]*before[j][k]-simulated[i][k]*simulated[j][k] for k in range(3))) for i in range(3) for j in range(3))
        if gram_error < 1e-5:
            after = simulated
        else:
            old_rotation = Gf.Matrix4d().SetRotate(Gf.Transform(before).GetRotation())
            new_rotation = Gf.Matrix4d().SetRotate(Gf.Transform(simulated).GetRotation())
            after = before * old_rotation.GetInverse() * new_rotation
            after.SetTranslateOnly(simulated.ExtractTranslation())
        # Settling may translate/rotate a rigid object but may not change its size/shear.
        for i in range(3):
            for j in range(3):
                assert abs(sum(before[i][k]*before[j][k]-after[i][k]*after[j][k] for k in range(3))) < 1e-5, p
        assert (before.ExtractTranslation()-after.ExtractTranslation()).GetLength() < .15, p
        _set_world_matrix(stage, p, after, Sdf, Usd, UsdGeom)
        rb = UsdPhysics.RigidBodyAPI(stage.GetPrimAtPath(p))
        rb.CreateVelocityAttr().Set(Gf.Vec3f(0))
        rb.CreateAngularVelocityAttr().Set(Gf.Vec3f(0))
    actual = [str(p.GetPath()) for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)
              and UsdPhysics.RigidBodyAPI(p).GetRigidBodyEnabledAttr().Get() is not False
              and UsdPhysics.RigidBodyAPI(p).GetKinematicEnabledAttr().Get() is not True]
    if set(actual) != set(retained):
        raise ValueError("Motion allowlist mismatch")
    # Only local opinions, with the original source path resolved relative to this layer.
    stage = None
    layer.subLayerPaths = [os.path.relpath(source, folder)]
    layer.Export(str(dest))
    assert digest(source) == before_hash
    report = {"task_id": f'Task_{task["id"]:02d}', "source": str(source.relative_to(ROOT)),
              "source_sha256": before_hash, "scene": str(dest.relative_to(ROOT)),
              "dynamic_bodies": retained, "fixed_joint_bases": sorted(bases),
              "enabled_joints": sorted(joints), "frozen_bodies": frozen,
              "removed_articulation_roots": removed_roots, "disabled_graphs": disabled_graphs,
              "preserved": ["mesh geometry", "collisions", "mass", "materials", "drive parameters", "poses except explicitly recorded rest-pose corrections"],
              "minimum_gpu_collision_stack_bytes": 268435456,
              "rest_pose_corrections": rest_poses,
              "roles": task}
    save_json(folder / "task_manifest.json", report)
    print(report["task_id"], "dynamic", len(retained), "joints", len(joints), "frozen", len(frozen), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", type=int, action="append")
    args = parser.parse_args()
    config = json.loads((ROOT / "configs/frozen_scene_task_roles.json").read_text())
    reports = [build(config, t) for t in config["tasks"] if not args.task or t["id"] in args.task]
    summary = ROOT / config["output_dir"] / "build_summary.json"
    if args.task and summary.exists():
        existing = {r["task_id"]: r for r in json.loads(summary.read_text())}
        existing.update({r["task_id"]: r for r in reports})
        reports = [existing[k] for k in sorted(existing)]
    save_json(summary, reports)

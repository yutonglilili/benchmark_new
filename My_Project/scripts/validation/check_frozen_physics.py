"""Headless Isaac PhysX reset/settling test, one separated batch per Frozen task."""

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def nearby(stage):
    # Include every enabled rigid body, and all colliders within 25 cm of
    # their initial bounds (more than the displacement allowed by this test).
    boxes = UsdGeom.BBoxCache(0, ["default", "render", "proxy", "guide"], False, True)
    targets, paths = [], []
    for p in stage.Traverse():
        if p.HasAPI(UsdPhysics.RigidBodyAPI) and UsdPhysics.RigidBodyAPI(p).GetRigidBodyEnabledAttr().Get():
            paths.append(p.GetPath())
            box = boxes.ComputeWorldBound(p).ComputeAlignedBox()
            targets.append((box.GetMin() - Gf.Vec3d(0.25), box.GetMax() + Gf.Vec3d(0.25)))
    for p in stage.Traverse():
        if (
            not p.HasAPI(UsdPhysics.CollisionAPI)
            or not UsdPhysics.CollisionAPI(p).GetCollisionEnabledAttr().Get()
        ):
            continue
        box = boxes.ComputeWorldBound(p).ComputeAlignedBox()
        if box.IsEmpty() or any(
            all(lo[z] <= box.GetMax()[z] and hi[z] >= box.GetMin()[z] for z in range(3)) for lo, hi in targets
        ):
            paths.append(p.GetPath())
    return paths


def batch(task, rows):
    layer = Sdf.Layer.CreateAnonymous("batch.usda")
    stage = Usd.Stage.Open(layer)
    UsdGeom.SetStageUpAxis(stage, "Z")
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    scene = UsdPhysics.Scene.Define(stage, "/PhysicsScene")
    scene.CreateGravityDirectionAttr().Set(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr().Set(9.81)
    api = PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim())
    api.CreateEnableGPUDynamicsAttr(False)
    api.CreateBroadphaseTypeAttr("MBP")
    api.CreateTimeStepsPerSecondAttr(60)
    probe = UsdGeom.Sphere.Define(stage, "/Probe")
    probe.AddTranslateOp().Set(Gf.Vec3d(0, 0, 30))
    UsdPhysics.RigidBodyAPI.Apply(probe.GetPrim())
    UsdPhysics.CollisionAPI.Apply(probe.GetPrim())
    mask = Usd.StagePopulationMask()
    mask.Add("/PhysicsScene")
    mask.Add("/Probe")
    base = Usd.Stage.Open(str(ROOT / rows[0]["scene_usd"]))
    paths = nearby(base)
    names = task["movable"] | {k: task["targets"][k] for k, _, _ in task["joints"].values()}
    bodies = {}
    for index, row in enumerate(rows):
        prefix = f"/Env{index}"
        for p in paths:
            mask.Add(p.ReplacePrefix(Sdf.Path("/root"), Sdf.Path(prefix)))
        prim = UsdGeom.Xform.Define(stage, prefix)
        prim.AddTranslateOp().Set(Gf.Vec3d(24 * (index % 6), 24 * (index // 6), 0))
        bodies[row["seed_id"]] = {key: prefix + path.removeprefix("/root") for key, path in names.items()}
    stage.SetPopulationMask(mask)
    for index, row in enumerate(rows):
        stage.GetPrimAtPath(f"/Env{index}").GetReferences().AddReference(
            str(ROOT / row["scene_usd"]), "/root"
        )
    if hasattr(stage, "GetCompositionErrors"):
        assert not stage.GetCompositionErrors()
    return stage, bodies


def snapshot(stage, bodies, live=False):
    cache = UsdGeom.XformCache()
    result = {}
    for seed, names in bodies.items():
        result[seed] = {}
        for k, path in names.items():
            p = stage.GetPrimAtPath(path)
            assert p and p.HasAPI(UsdPhysics.RigidBodyAPI), path
            if live:
                info = phys.get_rigidbody_transformation(path)
                assert info["ret_val"], path
                x, y, z, w = info["rotation"]
                result[seed][k] = Gf.Vec3d(*info["position"]), Gf.Quatd(w, x, y, z).GetNormalized()
                continue
            m = cache.GetLocalToWorldTransform(p)
            result[seed][k] = (
                m.ExtractTranslation(),
                m.RemoveScaleShear().ExtractRotationQuat().GetNormalized(),
            )
    return result


def delta(a, b):
    offset = b[0] - a[0]
    angle = math.degrees(2 * math.acos(min(abs(Gf.Dot(a[1], b[1])), 1.0)))
    return [round(v, 6) for v in (offset.GetLength(), offset[2], angle)]


def prepare_corn_drop(stage, bodies):
    """In a temporary test layer only, remove each lid and drop the corn over its pot."""
    offsets = {}
    for seed, paths in bodies.items():
        stage.GetPrimAtPath(paths.pop("lid")).SetActive(False)
        cache = UsdGeom.XformCache()
        boxes = UsdGeom.BBoxCache(0, ["render", "default", "proxy"])
        centers = {}
        offsets[seed] = {}
        for name in ("corn", "pot"):
            prim = stage.GetPrimAtPath(paths[name])
            matrix = cache.GetLocalToWorldTransform(prim)
            centers[name] = boxes.ComputeWorldBound(prim).ComputeAlignedBox().GetMidpoint()
            offsets[seed][name] = matrix.RemoveScaleShear().GetInverse().Transform(centers[name])
        corn = stage.GetPrimAtPath(paths["corn"])
        move = centers["pot"] + Gf.Vec3d(0, 0, 0.16) - centers["corn"]
        matrix = cache.GetLocalToWorldTransform(corn) * Gf.Matrix4d(1).SetTranslate(move)
        local = matrix * cache.GetLocalToWorldTransform(corn.GetParent()).GetInverse()
        UsdGeom.Xformable(corn).MakeMatrixXform().Set(local)
    return offsets


def run(task, rows, *, corn_drop=False):
    stage, bodies = batch(task, rows)
    if corn_drop:
        offsets = prepare_corn_drop(stage, bodies)
    cache = UsdUtils.StageCache.Get()
    sid = cache.Insert(stage)
    ctx = omni.usd.get_context()
    ctx.attach_stage_with_callback(sid.ToLongInt(), lambda *args: None)
    app.update()
    app.update()
    assert ctx.get_stage() == stage
    timeline = omni.timeline.get_timeline_interface()
    before = snapshot(stage, bodies)
    timeline.play()
    app.update()
    # A dropped object can still be bouncing half a second after release.
    # Measure the last half second for the drop, the full 90 steps for reset.
    start_step = 89 if corn_drop else 29
    for i in range(120):
        phys.update_simulation(1 / 60, i / 60)
        if i in (start_step, 119):
            print("probe", i, phys.get_rigidbody_transformation("/Probe"), flush=True)
            if i == start_step:
                settled = snapshot(stage, bodies, True)
    final = snapshot(stage, bodies, True)
    z = phys.get_rigidbody_transformation("/Probe")["position"][2]
    print("gravity probe", z, flush=True)
    assert 7 < z < 12, z
    timeline.stop()
    app.update()
    ctx.close_stage()
    app.update()
    cache.Erase(sid)
    checks = []
    for row in rows:
        seed = row["seed_id"]
        errors = []
        if corn_drop:
            centers = {}
            for name, offset in offsets[seed].items():
                position, orientation = final[seed][name]
                centers[name] = position + orientation.Transform(offset)
            d = centers["corn"] - centers["pot"]
            drift = delta(settled[seed]["corn"], final[seed]["corn"])[0]
            if not (math.hypot(d[0], d[1]) < 0.10 and -0.06 < d[2] < 0.04 and drift < 0.01):
                errors.append("corn did not settle inside pot")
            checks.append(
                dict(
                    seed_id=seed,
                    scene_sha256=row["scene_sha256"],
                    errors=errors,
                    corn_relative_to_pot_m=list(d),
                    settled_drift_m=drift,
                )
            )
            continue
        measurements = {}
        for name, pose in final[seed].items():
            total = delta(before[seed][name], pose)
            drift = delta(settled[seed][name], pose)
            measurements[name] = [total, drift]
            if not all(math.isfinite(v) for v in total + drift):
                errors.append(name + " nonfinite")
            elif name in task["joints"]:
                if total[0] > 0.01 or total[2] > 2 or drift[0] > 0.01 or drift[2] > 2:
                    errors.append(name + " joint")
            elif name in task["targets"]:
                if total[0] > 0.002 or total[2] > 0.5:
                    errors.append(name + " fixed")
            elif total[1] < -0.05 or total[0] > 0.075 or drift[0] > 0.04:
                errors.append(name + " unstable")
        checks.append(
            dict(seed_id=seed, scene_sha256=row["scene_sha256"], errors=errors, measurements=measurements)
        )
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("tasks", nargs="*")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    sys.argv = sys.argv[:1]
    from isaacsim import SimulationApp

    kit = Path(sys.prefix) / "lib/python3.11/site-packages/isaaclab/apps/isaaclab.python.headless.kit"
    app = SimulationApp(
        dict(
            headless=True,
            create_new_stage=False,
            multi_gpu=False,
            extra_args=[
                "--portable-root",
                str(args.output.resolve() / "kit"),
                "--/plugins/carb.tasking.plugin/threadCount=6",
            ],
        ),
        experience=str(kit),
    )
    import omni.physx
    import carb

    carb.settings.get_settings().set_bool("/physics/updateToUsd", True)
    carb.settings.get_settings().set_bool("/physics/updateVelocitiesToUsd", True)
    from pxr import PhysxSchema, Usd, UsdGeom, UsdUtils, UsdPhysics, Gf, Sdf

    phys = omni.physx.get_physx_interface()
    phys.overwrite_gpu_setting(0)
    tasks = json.loads((ROOT / "configs/frozen_scene_assets.json").read_text())
    failed = False
    for number in args.tasks or tasks:
        task = tasks[number]
        folder = ROOT / "assets/optimized_frozen_tasks" / task["key"] / "seeds"
        rows = json.loads((folder / "manifest.json").read_text())["seeds"]
        print("START", number, flush=True)
        checks = run(task, rows)
        (args.output / (number + ".json")).write_text(json.dumps(checks))
        issues = [(c["seed_id"], c["errors"]) for c in checks if c["errors"]]
        failed |= bool(issues)
        print("RESULT", number, len(issues), issues[:3], flush=True)
        if number == "47":
            drop = run(task, rows, corn_drop=True)
            (args.output / "47_corn_drop.json").write_text(json.dumps(drop, indent=2) + "\n")
            failed |= any(c["errors"] for c in drop)
            print("CORN DROP", sum(not c["errors"] for c in drop), "/", len(drop), flush=True)
    app.close()
    sys.exit(int(failed))

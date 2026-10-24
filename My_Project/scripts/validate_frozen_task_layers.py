#!/usr/bin/env python3
"""Check all generated layers, motion allowlists and preservation invariants."""
import json
from pathlib import Path
from pxr import Usd, UsdGeom, UsdPhysics
from audit_frozen_task_roles import ROOT
from audit_frozen_task_roles import under
from build_frozen_task_scenes import digest, save_json

results = []
def composition_errors(stage):
    return [str(e) for p in stage.TraverseAll() for e in p.GetPrimIndex().localErrors]

for folder in sorted((ROOT / "assets/optimized_frozen_tasks").glob("Task_*")):
    meta = json.loads((folder / "task_manifest.json").read_text())
    source = Usd.Stage.Open(str(ROOT / meta["source"]))
    assert digest(ROOT / meta["source"]) == meta["source_sha256"], "Source modified after optimization"
    original_paths = {str(p.GetPath()) for p in source.TraverseAll()}
    stage = Usd.Stage.Open(str(folder / "scene.usda"))
    assert not composition_errors(stage), composition_errors(stage)
    assert UsdGeom.GetStageUpAxis(stage) == UsdGeom.GetStageUpAxis(source)
    assert UsdGeom.GetStageMetersPerUnit(stage) == UsdGeom.GetStageMetersPerUnit(source)
    assert stage.GetEndTimeCode() > stage.GetStartTimeCode()
    # Every authored base-layer property must be one of the explicitly permitted motion switches.
    allowed = {"physics:rigidBodyEnabled", "physics:kinematicEnabled", "physics:jointEnabled", "physxScene:gpuCollisionStackSize"}
    unexpected = []
    for prim in stage.TraverseAll():
        spec = stage.GetRootLayer().GetPrimAtPath(prim.GetPath())
        if spec:
            extra = {"xformOp:transform", "xformOpOrder", "physics:velocity", "physics:angularVelocity"} if str(prim.GetPath()) in meta.get("rest_pose_corrections", {}) else set()
            unexpected += [str(p.path) for p in spec.properties.values() if p.name not in allowed | extra]
    assert not unexpected, unexpected
    cache, original_cache = UsdGeom.XformCache(), UsdGeom.XformCache()
    dynamic = []
    for prim in stage.Traverse():
        original = source.GetPrimAtPath(prim.GetPath())
        if UsdGeom.Xformable(prim) and not any(under(str(prim.GetPath()), p) for p in meta.get("rest_pose_corrections", {})):
            a, b = cache.GetLocalToWorldTransform(prim), original_cache.GetLocalToWorldTransform(original)
            assert max(abs(a[i][j]-b[i][j]) for i in range(4) for j in range(4)) < 1e-9, prim.GetPath()
        rb = UsdPhysics.RigidBodyAPI(prim)
        if rb and rb.GetRigidBodyEnabledAttr().Get() is not False and rb.GetKinematicEnabledAttr().Get() is not True:
            dynamic.append(str(prim.GetPath()))
    assert set(dynamic) == set(meta["dynamic_bodies"]), dynamic
    manifest = json.loads((folder / "seeds/manifest.json").read_text())
    assert len(manifest["seeds"]) == 16
    assert manifest["base_scene_sha256"] == digest(folder / "scene.usda")
    for record in manifest["seeds"]:
        path = ROOT / record["scene_usd"]
        assert path.is_file() and digest(path) == record["scene_sha256"]
        seed = Usd.Stage.Open(str(path))
        assert not composition_errors(seed), composition_errors(seed)
        assert UsdGeom.GetStageUpAxis(seed) == UsdGeom.GetStageUpAxis(source)
        assert UsdGeom.GetStageMetersPerUnit(seed) == UsdGeom.GetStageMetersPerUnit(source)
        assert seed.GetStartTimeCode() == stage.GetStartTimeCode()
        assert seed.GetEndTimeCode() == stage.GetEndTimeCode() > seed.GetStartTimeCode()
        assert seed.GetTimeCodesPerSecond() == stage.GetTimeCodesPerSecond()
        assert seed.GetFramesPerSecond() == stage.GetFramesPerSecond()
        actual = [str(p.GetPath()) for p in seed.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)
            and UsdPhysics.RigidBodyAPI(p).GetRigidBodyEnabledAttr().Get() is not False
            and UsdPhysics.RigidBodyAPI(p).GetKinematicEnabledAttr().Get() is not True]
        assert set(actual) == set(dynamic)
    results.append({"task": meta["task_id"], "static_checks_passed": True, "seeds": 16,
                    "dynamic_bodies": len(dynamic), "original_source_unchanged": True})
    print(meta["task_id"], "STATIC_OK", flush=True)
save_json(ROOT / "output/frozen_seed_pipeline_20261020/static_validation.json", results)

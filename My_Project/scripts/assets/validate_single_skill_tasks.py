#!/usr/bin/env python3
"""Validate generated single-skill scene overrides in Isaac Sim."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = PROJECT_ROOT / "configs/single_skill_scene_optimization_24.json"
VALID_DYNAMIC_APPROXIMATIONS = {
    "boundingCube",
    "boundingSphere",
    "convexDecomposition",
    "convexHull",
    "sdf",
    "sphereFill",
}


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _resolve(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(value).rstrip("/") for value in values))


def _expand(manifest: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    profiles = manifest["profiles"]
    targets = []
    for name in task.get("articulated_profiles", []):
        target = dict(profiles[name])
        target["name"] = name
        targets.append(target)
    fixed = _unique(path for target in targets for path in target.get("fixed_bodies", []))
    movable = _unique(path for target in targets for path in target.get("movable_bodies", []))
    joints = _unique(path for target in targets for path in target.get("joints", []))
    dynamic_objects = _unique(task.get("dynamic_objects", []))
    return {
        **task,
        "dynamic_objects": dynamic_objects,
        "static_targets": _unique(task.get("static_targets", [])),
        "articulated_targets": targets,
        "dynamic_roots": _unique(dynamic_objects + movable),
        "fixed_bodies": fixed,
        "movable_bodies": movable,
        "joints": joints,
    }


def _enabled_physics(stage, UsdPhysics):
    dynamic = []
    kinematic = []
    joints = []
    articulations = []
    disabled_rigid = []
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        path = str(prim.GetPath())
        rigid = UsdPhysics.RigidBodyAPI(prim)
        if rigid:
            if rigid.GetRigidBodyEnabledAttr().Get() is False:
                disabled_rigid.append(path)
            elif rigid.GetKinematicEnabledAttr().Get() is True:
                kinematic.append(path)
            else:
                dynamic.append(path)
        if prim.IsA(UsdPhysics.Joint):
            joint = UsdPhysics.Joint(prim)
            if joint.GetJointEnabledAttr().Get() is not False:
                joints.append(path)
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            articulations.append(path)
    return {
        "dynamic_bodies": dynamic,
        "kinematic_bodies": kinematic,
        "enabled_joints": joints,
        "articulation_roots": articulations,
        "disabled_rigid_bodies": disabled_rigid,
    }


def _collision_count(stage, root: str, UsdPhysics) -> int:
    count = 0
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not _under(path, root):
            continue
        collision = UsdPhysics.CollisionAPI(prim)
        if collision and collision.GetCollisionEnabledAttr().Get() is not False:
            count += 1
    return count


def _world_pose(stage, path: str, Usd, UsdGeom):
    prim = stage.GetPrimAtPath(path)
    if not prim.IsValid():
        return None
    matrix = UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(prim)
    translation = matrix.ExtractTranslation()
    orientation = matrix.ExtractRotationQuat()
    imag = orientation.GetImaginary()
    quaternion = [
        float(orientation.GetReal()),
        float(imag[0]),
        float(imag[1]),
        float(imag[2]),
    ]
    norm = math.sqrt(sum(component * component for component in quaternion))
    if norm > 0.0:
        quaternion = [component / norm for component in quaternion]
    return {
        "position": [float(translation[i]) for i in range(3)],
        "quaternion_wxyz": quaternion,
    }


def _pose_delta(before, after):
    if before is None or after is None:
        return {"translation_m": math.inf, "rotation_deg": math.inf}
    translation = math.sqrt(
        sum((a - b) ** 2 for a, b in zip(before["position"], after["position"]))
    )
    qa = before["quaternion_wxyz"]
    qb = after["quaternion_wxyz"]
    dot = min(1.0, abs(sum(a * b for a, b in zip(qa, qb))))
    rotation = math.degrees(2.0 * math.acos(dot))
    return {"translation_m": translation, "rotation_deg": rotation}


def _schema_validate(scene_path, source_path, task, modules):
    PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdUtils = modules
    errors = []
    warnings = []
    started = time.perf_counter()
    stage = Usd.Stage.Open(str(scene_path), Usd.Stage.LoadAll)
    load_seconds = time.perf_counter() - started
    if stage is None or not stage.GetDefaultPrim():
        return None, ["stage/default prim could not be opened"], warnings, load_seconds

    source = Usd.Stage.Open(str(source_path), Usd.Stage.LoadAll)
    if source is None or not source.GetDefaultPrim():
        errors.append("source stage/default prim could not be opened")
        return stage, errors, warnings, load_seconds

    if stage.GetDefaultPrim().GetPath() != source.GetDefaultPrim().GetPath():
        errors.append("default prim changed")
    if UsdGeom.GetStageUpAxis(stage) != UsdGeom.GetStageUpAxis(source):
        errors.append("up axis changed")
    if UsdGeom.GetStageMetersPerUnit(stage) != UsdGeom.GetStageMetersPerUnit(source):
        errors.append("metersPerUnit changed")
    source_collisions = _collision_count(source, str(source.GetDefaultPrim().GetPath()), UsdPhysics)
    optimized_collisions = _collision_count(stage, str(stage.GetDefaultPrim().GetPath()), UsdPhysics)
    if optimized_collisions != source_collisions:
        errors.append(
            "enabled collider count changed: "
            f"source={source_collisions}, optimized={optimized_collisions}"
        )

    required = _unique(
        task["dynamic_roots"]
        + task["fixed_bodies"]
        + task["joints"]
        + task["static_targets"]
    )
    for path in required:
        if not stage.GetPrimAtPath(path).IsValid():
            errors.append(f"required prim is missing: {path}")
            continue
        source_pose = _world_pose(source, path, Usd, UsdGeom)
        optimized_pose = _world_pose(stage, path, Usd, UsdGeom)
        delta = _pose_delta(source_pose, optimized_pose)
        if delta["translation_m"] > 1e-7 or delta["rotation_deg"] > 1e-5:
            errors.append(f"authored pose changed for {path}: {delta}")

    physics = _enabled_physics(stage, UsdPhysics)
    unexpected_dynamic = [
        path
        for path in physics["dynamic_bodies"]
        if not any(_under(path, root) for root in task["dynamic_roots"])
    ]
    if unexpected_dynamic:
        errors.append(f"unexpected dynamic bodies: {unexpected_dynamic}")
    for root in task["dynamic_roots"]:
        if not any(_under(path, root) for path in physics["dynamic_bodies"]):
            errors.append(f"dynamic target has no enabled dynamic body: {root}")
        if _collision_count(stage, root, UsdPhysics) == 0:
            errors.append(f"dynamic target has no enabled collider: {root}")

    unexpected_kinematic = sorted(set(physics["kinematic_bodies"]) - set(task["fixed_bodies"]))
    missing_kinematic = sorted(set(task["fixed_bodies"]) - set(physics["kinematic_bodies"]))
    if unexpected_kinematic:
        errors.append(f"unexpected kinematic bodies: {unexpected_kinematic}")
    if missing_kinematic:
        errors.append(f"fixed task bases are not kinematic: {missing_kinematic}")
    if sorted(physics["enabled_joints"]) != sorted(task["joints"]):
        errors.append(
            f"enabled joint mismatch: actual={physics['enabled_joints']}, expected={task['joints']}"
        )
    if physics["articulation_roots"]:
        errors.append(f"unexpected articulation roots: {physics['articulation_roots']}")

    fixed_set = set(task["fixed_bodies"])
    for joint_path in task["joints"]:
        joint_prim = stage.GetPrimAtPath(joint_path)
        joint = UsdPhysics.Joint(joint_prim)
        body0 = [str(path) for path in joint.GetBody0Rel().GetTargets()]
        body1 = [str(path) for path in joint.GetBody1Rel().GetTargets()]
        if not body0 or not body1:
            errors.append(f"task joint has missing body relationship: {joint_path}")
        if body0 and body0[0] not in fixed_set:
            errors.append(f"task joint body0 is not an allowed fixed base: {joint_path} -> {body0}")
        if body1 and not any(_under(body1[0], root) for root in task["dynamic_roots"]):
            errors.append(f"task joint body1 is not an allowed movable body: {joint_path} -> {body1}")
        state_name = "linear" if joint_prim.IsA(UsdPhysics.PrismaticJoint) else "angular"
        state = PhysxSchema.JointStateAPI.Get(joint_prim, state_name)
        if not state:
            errors.append(f"task joint has no authored {state_name} JointState: {joint_path}")
        elif abs(float(state.GetPositionAttr().Get() or 0.0)) > 1e-6:
            errors.append(f"task joint state is not rebased to zero: {joint_path}")
        lower = joint_prim.GetAttribute("physics:lowerLimit").Get()
        upper = joint_prim.GetAttribute("physics:upperLimit").Get()
        if lower is not None and float(lower) > 0.0:
            errors.append(f"task joint lower limit excludes initial state: {joint_path} -> {lower}")
        if upper is not None and float(upper) < 0.0:
            errors.append(f"task joint upper limit excludes initial state: {joint_path} -> {upper}")

    for root in task["fixed_bodies"] + task["static_targets"]:
        if _collision_count(stage, root, UsdPhysics) == 0:
            errors.append(f"fixed/static target has no enabled collider: {root}")

    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if not prim.IsValid() or not prim.IsActive() or not prim.IsA(UsdGeom.Mesh):
            continue
        if not any(_under(path, root) for root in task["dynamic_roots"]):
            continue
        collision = UsdPhysics.CollisionAPI(prim)
        if not collision or collision.GetCollisionEnabledAttr().Get() is False:
            continue
        mesh_collision = UsdPhysics.MeshCollisionAPI(prim)
        approximation = mesh_collision.GetApproximationAttr().Get() if mesh_collision else None
        if approximation not in VALID_DYNAMIC_APPROXIMATIONS:
            errors.append(f"unsupported dynamic Mesh approximation: {path} -> {approximation!r}")

    unresolved = []
    try:
        _, _, unresolved_paths = UsdUtils.ComputeAllDependencies(str(scene_path))
        unresolved = [str(path) for path in unresolved_paths]
    except Exception as exc:
        warnings.append(f"dependency enumeration failed: {exc}")
    if unresolved:
        errors.append(f"unresolved asset dependencies: {unresolved}")

    return stage, errors, warnings, load_seconds


def _play_validate(context, timeline, app, scene_path, task, modules, frames):
    _, Usd, UsdGeom, _, _ = modules
    errors = []
    warnings = []
    started = time.perf_counter()
    if not context.open_stage(str(scene_path)):
        return ["omni.usd failed to open the stage"], warnings, 0.0, {}
    for _ in range(3):
        app.update()
    stage = context.get_stage()
    if stage is None:
        return ["omni.usd returned no stage after opening"], warnings, 0.0, {}

    stable_paths = _unique(task["fixed_bodies"] + task["static_targets"])
    initial_fixed = {path: _world_pose(stage, path, Usd, UsdGeom) for path in stable_paths}
    initial_movable = {path: _world_pose(stage, path, Usd, UsdGeom) for path in task["movable_bodies"]}
    initial_dynamic = {path: _world_pose(stage, path, Usd, UsdGeom) for path in task["dynamic_objects"]}

    timeline.play()
    for _ in range(frames):
        app.update()
    elapsed = time.perf_counter() - started
    fixed_drift = {
        path: _pose_delta(initial_fixed[path], _world_pose(stage, path, Usd, UsdGeom))
        for path in stable_paths
    }
    movable_drift = {
        path: _pose_delta(initial_movable[path], _world_pose(stage, path, Usd, UsdGeom))
        for path in task["movable_bodies"]
    }
    dynamic_drift = {
        path: _pose_delta(initial_dynamic[path], _world_pose(stage, path, Usd, UsdGeom))
        for path in task["dynamic_objects"]
    }
    timeline.stop()
    app.update()

    for path, delta in fixed_drift.items():
        if delta["translation_m"] > 1e-5 or delta["rotation_deg"] > 1e-3:
            errors.append(f"fixed target drifted during Play: {path} -> {delta}")
    for path, delta in movable_drift.items():
        if delta["translation_m"] > 0.005 or delta["rotation_deg"] > 1.0:
            errors.append(f"uncommanded task joint drift during Play: {path} -> {delta}")
    for path, delta in dynamic_drift.items():
        if not math.isfinite(delta["translation_m"]):
            errors.append(f"dynamic target has an invalid pose during Play: {path}")
        elif delta["translation_m"] > 0.25:
            errors.append(f"dynamic target moved more than 0.25 m during smoke test: {path} -> {delta}")

    return errors, warnings, elapsed, {
        "frames": frames,
        "fixed_drift": fixed_drift,
        "movable_drift": movable_drift,
        "dynamic_drift": dynamic_drift,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--task", action="append", help="Only validate selected Task_XX; repeatable")
    parser.add_argument("--play-frames", type=int, default=12)
    parser.add_argument("--skip-play", action="store_true")
    args = parser.parse_args()

    manifest_path = _resolve(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_dir = _resolve(manifest["source_dir"])
    output_dir = _resolve(manifest["output_dir"])
    selected = set(args.task or [])
    tasks = [task for task in manifest["tasks"] if not selected or task["task_id"] in selected]
    unknown = selected - {task["task_id"] for task in manifest["tasks"]}
    if unknown:
        raise ValueError(f"unknown task ids: {sorted(unknown)}")

    try:
        from isaacsim import SimulationApp

        app = SimulationApp({"headless": True})
        import omni.timeline
        import omni.usd
        from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdUtils
    except ModuleNotFoundError as exc:
        raise RuntimeError("Run this validator with Isaac Sim Python") from exc

    modules = (PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdUtils)
    context = omni.usd.get_context()
    timeline = omni.timeline.get_timeline_interface()
    results = []
    try:
        for index, raw_task in enumerate(tasks, start=1):
            task = _expand(manifest, raw_task)
            output_name = Path(task["source"]).stem
            scene_path = output_dir / output_name / "scene.usda"
            source_path = source_dir / task["source"]
            try:
                schema_stage, errors, warnings, load_seconds = _schema_validate(
                    scene_path, source_path, task, modules
                )
                del schema_stage
                play = {}
                play_seconds = 0.0
                if not args.skip_play and not errors:
                    play_errors, play_warnings, play_seconds, play = _play_validate(
                        context,
                        timeline,
                        app,
                        scene_path,
                        task,
                        modules,
                        args.play_frames,
                    )
                    errors.extend(play_errors)
                    warnings.extend(play_warnings)
            except Exception as exc:
                errors = [f"validator exception: {type(exc).__name__}: {exc}"]
                warnings = []
                load_seconds = 0.0
                play_seconds = 0.0
                play = {}
            result = {
                "task_id": task["task_id"],
                "scene": str(scene_path),
                "status": "pass" if not errors else "fail",
                "schema_load_seconds": load_seconds,
                "play_seconds": play_seconds,
                "errors": errors,
                "warnings": warnings,
                "play": play,
            }
            results.append(result)
            _write_json(output_dir / output_name / "validation_report.json", result)
            print(
                f"[{index:02d}/{len(tasks):02d}] {task['task_id']}: {result['status'].upper()} "
                f"errors={len(errors)} warnings={len(warnings)}"
            )

        summary = {
            "manifest": str(manifest_path),
            "tasks_validated": len(results),
            "passed": sum(result["status"] == "pass" for result in results),
            "failed": sum(result["status"] == "fail" for result in results),
            "play_frames": 0 if args.skip_play else args.play_frames,
            "results": results,
        }
        _write_json(output_dir / "validation_summary.json", summary)
        print(json.dumps({key: value for key, value in summary.items() if key != "results"}, indent=2))
    finally:
        if timeline.is_playing():
            timeline.stop()
        context.close_stage()
        app.close()
    return 1 if any(result["status"] == "fail" for result in results) else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise

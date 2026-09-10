#!/usr/bin/env python3
"""Build deterministic seed manifests and USD overrides for all 50 tasks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
from pathlib import Path
from typing import Any, Iterable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/benchmark/single_skill_seed_pipeline.json"


def _resolve(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _project_path(path: Path) -> str:
    return path.resolve().relative_to(PROJECT_ROOT).as_posix()


def _stable_rng_seed(protocol: str, task_id: str, seed_id: int) -> int:
    digest = hashlib.sha256(f"{protocol}:{task_id}:{seed_id}".encode("ascii")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def _task_number(task_id: str) -> int:
    return int(task_id.rsplit("_", 1)[1])


def _task_group(number: int, groups: dict[str, list[int]]) -> str:
    matches = [name for name, limits in groups.items() if limits[0] <= number <= limits[1]]
    if len(matches) != 1:
        raise ValueError(f"Task_{number:02d} must match exactly one task group, got {matches}")
    return matches[0]


def _partition_schedule(partitions: dict[str, int]) -> list[tuple[int, str, int]]:
    schedule = []
    seed_id = 1
    for partition, count in partitions.items():
        for split_index in range(1, int(count) + 1):
            schedule.append((seed_id, partition, split_index))
            seed_id += 1
    return schedule


def _quat_values(quat) -> list[float]:
    imaginary = quat.GetImaginary()
    values = [float(quat.GetReal()), *(float(imaginary[i]) for i in range(3))]
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0.0:
        raise ValueError("zero-length quaternion")
    return [value / norm for value in values]


def _gf_quat(values, Gf):
    return Gf.Quatd(float(values[0]), Gf.Vec3d(*(float(v) for v in values[1:4]))).GetNormalized()


def _yaw_quat(degrees: float, Gf):
    half = math.radians(float(degrees)) * 0.5
    return Gf.Quatd(math.cos(half), Gf.Vec3d(0.0, 0.0, math.sin(half)))


def _world_pose(stage, path: str, Gf, Usd, UsdGeom) -> dict[str, Any]:
    prim = stage.GetPrimAtPath(path)
    if not prim.IsValid():
        raise ValueError(f"missing prim: {path}")
    matrix = UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(prim)
    transform = Gf.Transform(matrix)
    return {
        "position": [float(v) for v in transform.GetTranslation()],
        "quaternion_wxyz": _quat_values(transform.GetRotation().GetQuat()),
        "scale": [float(v) for v in transform.GetScale()],
    }


def _set_vec3(attr, values, Gf, Sdf) -> None:
    type_name = attr.GetTypeName()
    if type_name in (Sdf.ValueTypeNames.Float3, Sdf.ValueTypeNames.Point3f):
        attr.Set(Gf.Vec3f(*(float(v) for v in values)))
    elif type_name in (Sdf.ValueTypeNames.Double3, Sdf.ValueTypeNames.Point3d):
        attr.Set(Gf.Vec3d(*(float(v) for v in values)))
    else:
        raise ValueError(f"unsupported vec3 attribute type {type_name} at {attr.GetPath()}")


def _set_quat(attr, values, Gf, Sdf) -> None:
    type_name = attr.GetTypeName()
    if type_name == Sdf.ValueTypeNames.Quatf:
        attr.Set(Gf.Quatf(float(values[0]), Gf.Vec3f(*(float(v) for v in values[1:4]))))
    elif type_name == Sdf.ValueTypeNames.Quatd:
        attr.Set(Gf.Quatd(float(values[0]), Gf.Vec3d(*(float(v) for v in values[1:4]))))
    else:
        raise ValueError(f"unsupported quaternion attribute type {type_name} at {attr.GetPath()}")


def _set_world_pose(stage, path: str, state: dict[str, Any], Gf, Sdf, Usd, UsdGeom) -> None:
    prim = stage.GetPrimAtPath(path)
    xformable = UsdGeom.Xformable(prim)
    ops = {op.GetOpName(): op for op in xformable.GetOrderedXformOps()}
    desired = Gf.Transform()
    desired.SetTranslation(Gf.Vec3d(*state["position_world_m"]))
    desired.SetRotation(Gf.Rotation(_gf_quat(state["quaternion_wxyz"], Gf)))
    desired.SetScale(Gf.Vec3d(*state["scale_world"]))
    if "xformOp:transform" in ops and xformable.GetResetXformStack():
        ops["xformOp:transform"].GetAttr().Set(desired.GetMatrix())
        prim.CreateAttribute("xformOpOrder", Sdf.ValueTypeNames.TokenArray, custom=False).Set(
            ["!resetXformStack!", "xformOp:transform"]
        )
        return

    required = {"xformOp:translate", "xformOp:orient", "xformOp:scale"}
    if not required.issubset(ops):
        raise ValueError(f"{path} requires translate/orient/scale xform ops, got {sorted(ops)}")
    if xformable.GetResetXformStack():
        local = desired
    else:
        parent = prim.GetParent()
        parent_world = UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(parent)
        local = Gf.Transform(desired.GetMatrix() * parent_world.GetInverse())
    _set_vec3(ops["xformOp:translate"].GetAttr(), local.GetTranslation(), Gf, Sdf)
    _set_quat(ops["xformOp:orient"].GetAttr(), _quat_values(local.GetRotation().GetQuat()), Gf, Sdf)
    _set_vec3(ops["xformOp:scale"].GetAttr(), local.GetScale(), Gf, Sdf)


def _set_world_matrix(stage, path: str, world_matrix, Sdf, Usd, UsdGeom) -> None:
    """Author one matrix op so arbitrary existing xform stacks remain reproducible."""
    prim = stage.GetPrimAtPath(path)
    parent_world = UsdGeom.XformCache(Usd.TimeCode.Default()).GetLocalToWorldTransform(prim.GetParent())
    local_matrix = world_matrix * parent_world.GetInverse()
    prim.CreateAttribute("xformOp:transform", Sdf.ValueTypeNames.Matrix4d, custom=False).Set(local_matrix)
    prim.CreateAttribute("xformOpOrder", Sdf.ValueTypeNames.TokenArray, custom=False).Set(
        ["xformOp:transform"]
    )


def _normalized_quat(quat, Gf):
    imaginary = quat.GetImaginary()
    return Gf.Quatd(
        float(quat.GetReal()),
        Gf.Vec3d(float(imaginary[0]), float(imaginary[1]), float(imaginary[2])),
    ).GetNormalized()


def _axis_vector(axis_name: str, Gf):
    try:
        return {
            "X": Gf.Vec3d(1.0, 0.0, 0.0),
            "Y": Gf.Vec3d(0.0, 1.0, 0.0),
            "Z": Gf.Vec3d(0.0, 0.0, 1.0),
        }[str(axis_name)]
    except KeyError as exc:
        raise ValueError(f"unsupported joint axis: {axis_name!r}") from exc


def _joint_bodies(joint) -> tuple[str, str]:
    body0 = joint.GetRelationship("physics:body0").GetTargets()
    body1 = joint.GetRelationship("physics:body1").GetTargets()
    if len(body0) != 1 or len(body1) != 1:
        raise ValueError(f"joint must have exactly one body0 and body1: {joint.GetPath()}")
    return str(body0[0]), str(body1[0])


def _apply_rebased_joint_pose(stage, joint, joint_type: str, position: float, modules) -> dict[str, Any]:
    """Move body1 to the sampled pose and make that physical pose the joint's zero."""
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    body0_path, body1_path = _joint_bodies(joint)
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    body0_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body0_path))
    body1_matrix = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body1_path))
    local_pos0 = Gf.Vec3d(joint.GetAttribute("physics:localPos0").Get())
    local_pos1 = Gf.Vec3d(joint.GetAttribute("physics:localPos1").Get())
    local_rot0 = _normalized_quat(joint.GetAttribute("physics:localRot0").Get(), Gf)
    local_rot1 = _normalized_quat(joint.GetAttribute("physics:localRot1").Get(), Gf)
    body_rot0 = _normalized_quat(body0_matrix.ExtractRotationQuat(), Gf)
    frame_rot0 = body_rot0 * local_rot0
    axis = _axis_vector(joint.GetAttribute("physics:axis").Get(), Gf)
    world_axis = frame_rot0.Transform(axis).GetNormalized()
    anchor0 = body0_matrix.Transform(local_pos0)

    body1_transform = Gf.Transform(body1_matrix)
    if joint_type == "prismatic":
        desired = Gf.Transform(body1_matrix)
        desired.SetTranslation(body1_transform.GetTranslation() + world_axis * float(position))
    elif joint_type == "revolute":
        frame_rot1 = frame_rot0 * Gf.Rotation(axis, float(position)).GetQuat()
        desired_body_rot = frame_rot1 * local_rot1.GetInverse()
        desired = Gf.Transform()
        desired.SetScale(body1_transform.GetScale())
        desired.SetRotation(Gf.Rotation(desired_body_rot))
        anchor_offset = desired.GetMatrix().Transform(local_pos1)
        desired.SetTranslation(anchor0 - anchor_offset)
    else:
        raise ValueError(f"unsupported joint type: {joint_type}")

    _set_world_matrix(stage, body1_path, desired.GetMatrix(), Sdf, Usd, UsdGeom)
    cache.Clear()
    moved_body1 = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(body1_path))
    anchor1 = moved_body1.Transform(local_pos1)
    rebased_pos0 = body0_matrix.GetInverse().Transform(anchor1)
    _set_vec3(joint.GetAttribute("physics:localPos0"), rebased_pos0, Gf, Sdf)

    if joint_type == "revolute":
        moved_rot1 = _normalized_quat(moved_body1.ExtractRotationQuat(), Gf)
        rebased_rot0 = body_rot0.GetInverse() * moved_rot1 * local_rot1
        _set_quat(
            joint.GetAttribute("physics:localRot0"),
            _quat_values(rebased_rot0),
            Gf,
            Sdf,
        )

    return {
        "body0": body0_path,
        "body1": body1_path,
        "body1_pose": _world_pose(stage, body1_path, Gf, Usd, UsdGeom),
    }


def _transform_state(base: dict[str, Any], pivot: list[float], dx: float, dy: float, yaw: float, Gf) -> dict[str, Any]:
    angle = math.radians(yaw)
    cos_yaw, sin_yaw = math.cos(angle), math.sin(angle)
    rel_x = base["position"][0] - pivot[0]
    rel_y = base["position"][1] - pivot[1]
    position = [
        pivot[0] + dx + cos_yaw * rel_x - sin_yaw * rel_y,
        pivot[1] + dy + sin_yaw * rel_x + cos_yaw * rel_y,
        base["position"][2],
    ]
    orientation = _yaw_quat(yaw, Gf) * _gf_quat(base["quaternion_wxyz"], Gf)
    return {
        "position_world_m": position,
        "quaternion_wxyz": _quat_values(orientation),
        "scale_world": base["scale"],
        "position_delta_m": [position[i] - base["position"][i] for i in range(3)],
        "yaw_delta_deg": yaw,
    }


def _aabb(stage, path: str, Usd, UsdGeom) -> tuple[list[float], list[float]]:
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    box = cache.ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedBox()
    return ([float(v) for v in box.GetMin()], [float(v) for v in box.GetMax()])


def _aabb_overlap(a, b, clearance: float) -> bool:
    return all(
        min(a[1][axis], b[1][axis]) - max(a[0][axis], b[0][axis]) > -clearance
        for axis in range(3)
    )


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _support_coverage(stage, path: str, Usd, UsdGeom, UsdPhysics) -> dict[str, Any]:
    """Return conservative AABB support coverage for a randomized entity."""
    entity_box = _aabb(stage, path, Usd, UsdGeom)
    lower, upper = entity_box
    inset = 0.2
    probes = [
        ((lower[0] + upper[0]) * 0.5, (lower[1] + upper[1]) * 0.5),
        (lower[0] * (1.0 - inset) + upper[0] * inset, lower[1] * (1.0 - inset) + upper[1] * inset),
        (lower[0] * inset + upper[0] * (1.0 - inset), lower[1] * (1.0 - inset) + upper[1] * inset),
        (lower[0] * (1.0 - inset) + upper[0] * inset, lower[1] * inset + upper[1] * (1.0 - inset)),
        (lower[0] * inset + upper[0] * (1.0 - inset), lower[1] * inset + upper[1] * (1.0 - inset)),
    ]
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        [UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    candidates = []
    for prim in stage.TraverseAll():
        candidate_path = str(prim.GetPath())
        if _under(candidate_path, path) or not UsdPhysics.CollisionAPI(prim):
            continue
        try:
            box = cache.ComputeWorldBound(prim).ComputeAlignedBox()
            candidate = (
                [float(value) for value in box.GetMin()],
                [float(value) for value in box.GetMax()],
            )
        except Exception:
            continue
        gap = lower[2] - candidate[1][2]
        if -0.05 <= gap <= 0.05:
            candidates.append((candidate_path, candidate, gap))

    covered = []
    supporting_paths = set()
    for x, y in probes:
        matches = [
            (candidate_path, gap)
            for candidate_path, box, gap in candidates
            if box[0][0] - 1e-5 <= x <= box[1][0] + 1e-5
            and box[0][1] - 1e-5 <= y <= box[1][1] + 1e-5
        ]
        covered.append(bool(matches))
        supporting_paths.update(candidate_path for candidate_path, _ in matches)
    return {
        "supported": all(covered),
        "probe_coverage": covered,
        "supporting_colliders": sorted(supporting_paths),
        "bottom_z_m": lower[2],
    }


def _sample_object(rng: random.Random, cfg: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """Sample a category-4 object: cardinal heading plus a small yaw jitter."""
    limit = float(cfg["xy_jitter_m"])
    yaw_limit = float(cfg.get("yaw_jitter_deg", 0.0))
    base_yaw = float(rng.choice((0.0, 90.0, 180.0, 270.0)))
    jitter = rng.uniform(-yaw_limit, yaw_limit)
    return (
        rng.uniform(-limit, limit),
        rng.uniform(-limit, limit),
        base_yaw + jitter,
        base_yaw,
        jitter,
    )


def _sample_container(rng: random.Random, cfg: dict[str, Any]) -> tuple[float, float, float, float, float]:
    """Sample a category-3 container root with a continuous small yaw."""
    limit = float(cfg["xy_jitter_m"])
    yaw_limit = float(cfg["yaw_jitter_deg"])
    yaw = rng.uniform(-yaw_limit, yaw_limit)
    return (
        rng.uniform(-limit, limit),
        rng.uniform(-limit, limit),
        yaw,
        0.0,
        yaw,
    )


def _sample_container_lateral(
    rng: random.Random, cfg: dict[str, Any], base_pose: dict[str, Any], Gf
) -> tuple[float, float, float, float, float]:
    """Sample a container while disabling its local front/back translation.

    Container assets use local X as left/right and local Y as front/back.  The
    seed protocol stores translations in world XY, so rotate the sampled local
    lateral offset by the asset's authored yaw before returning it.  Rotation
    and all joint randomization remain unchanged.
    """
    limit = float(cfg["xy_jitter_m"])
    yaw_limit = float(cfg["yaw_jitter_deg"])
    lateral = rng.uniform(-limit, limit)
    yaw = rng.uniform(-yaw_limit, yaw_limit)
    yaw_base = 0.0
    yaw_jitter = yaw
    q = base_pose["quaternion_wxyz"]
    # authored yaw for the usual upright Z-axis assets
    authored_yaw = math.atan2(2.0 * (q[0] * q[3] + q[1] * q[2]),
                              1.0 - 2.0 * (q[2] * q[2] + q[3] * q[3]))
    local_left_right = lateral
    return (
        math.cos(authored_yaw) * local_left_right,
        math.sin(authored_yaw) * local_left_right,
        yaw,
        yaw_base,
        yaw_jitter,
    )


def _expanded_task(catalog: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    profiles = []
    for name in task.get("articulated_profiles", []):
        profile = dict(catalog["profiles"][name])
        profile["name"] = name
        profiles.append(profile)
    return {**task, "articulated_targets": profiles}


def _free_body_paths(stage, roots: list[str], UsdPhysics) -> list[str]:
    paths = []
    for prim in stage.TraverseAll():
        path = str(prim.GetPath())
        if any(_under(path, root) for root in roots) and UsdPhysics.RigidBodyAPI(prim):
            paths.append(path)
    return list(dict.fromkeys(paths))


def _entities(stage, task: dict[str, Any], UsdPhysics) -> tuple[list[str], list[str], list[str]]:
    dynamic_bodies = _free_body_paths(stage, list(task.get("dynamic_objects", [])), UsdPhysics)
    containers = list(dict.fromkeys(task.get("static_targets", [])))
    articulated = list(dict.fromkeys(target["asset_root"] for target in task["articulated_targets"]))
    return containers, articulated, dynamic_bodies


def _sample_root_states(stage, task, group, rng, randomization, clearance, modules):
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    containers, articulated, dynamic_bodies = _entities(stage, task, UsdPhysics)
    objects = dynamic_bodies
    paths = list(dict.fromkeys(containers + articulated + objects))
    base = {path: _world_pose(stage, path, Gf, Usd, UsdGeom) for path in paths}
    linked = group == "correlated_pick_place"
    lateral_only = bool(randomization.get("container_lateral_only", False))
    lateral_only_paths = set(randomization.get("container_lateral_only_paths", []))

    def sample_container(path, base_pose):
        if lateral_only or path in lateral_only_paths:
            return _sample_container_lateral(rng, randomization["articulated_asset"], base_pose, Gf)
        return _sample_container(rng, randomization["articulated_asset"])

    for _ in range(500):
        states: dict[str, dict[str, Any]] = {}
        if linked:
            targets = articulated or list(task.get("static_targets", []))
            if len(targets) != 1:
                raise ValueError(f"{task['task_id']} correlated task requires one target root, got {targets}")
            pivot_path = targets[0]
            sampler = (lambda r, c: sample_container(pivot_path, base[pivot_path])) if pivot_path in (articulated + containers) else _sample_object
            sample_cfg = randomization["articulated_asset"] if pivot_path in (articulated + containers) else randomization["ordinary_object"]
            dx, dy, yaw, yaw_base, yaw_jitter = sampler(rng, sample_cfg)
            pivot = base[pivot_path]["position"]
            for path in paths:
                states[path] = _transform_state(base[path], pivot, dx, dy, yaw, Gf)
                if path in objects and pivot_path in (articulated + containers):
                    # Keep the correlated XY placement, but preserve the
                    # category-4 cardinal heading rule for the small object.
                    _, _, object_yaw, object_base, object_jitter = _sample_object(
                        rng, randomization["ordinary_object"]
                    )
                    object_state = _transform_state(
                        base[path], base[path]["position"], 0.0, 0.0, object_yaw, Gf
                    )
                    states[path]["quaternion_wxyz"] = object_state["quaternion_wxyz"]
                    states[path]["yaw_delta_deg"] = object_yaw
                    states[path].update({"yaw_base_deg": object_base, "yaw_jitter_deg": object_jitter,
                                         "randomization_class": "object"})
                else:
                    states[path].update({"yaw_base_deg": yaw_base, "yaw_jitter_deg": yaw_jitter,
                                         "randomization_class": "container" if pivot_path in (articulated + containers) else "object"})
        else:
            for path in containers:
                dx, dy, yaw, yaw_base, yaw_jitter = sample_container(path, base[path])
                states[path] = _transform_state(base[path], base[path]["position"], dx, dy, yaw, Gf)
                states[path].update({"yaw_base_deg": yaw_base, "yaw_jitter_deg": yaw_jitter, "randomization_class": "container"})
            for path in articulated:
                dx, dy, yaw, yaw_base, yaw_jitter = sample_container(path, base[path])
                states[path] = _transform_state(base[path], base[path]["position"], dx, dy, yaw, Gf)
                states[path].update({"yaw_base_deg": yaw_base, "yaw_jitter_deg": yaw_jitter, "randomization_class": "container"})
            for path in objects:
                dx, dy, yaw, yaw_base, yaw_jitter = _sample_object(rng, randomization["ordinary_object"])
                states[path] = _transform_state(base[path], base[path]["position"], dx, dy, yaw, Gf)
                states[path].update({"yaw_base_deg": yaw_base, "yaw_jitter_deg": yaw_jitter, "randomization_class": "object"})

        for path, state in states.items():
            _set_world_pose(stage, path, state, Gf, Sdf, Usd, UsdGeom)

        support = {
            path: _support_coverage(stage, path, Usd, UsdGeom, UsdPhysics)
            for path in dynamic_bodies
        }
        if not all(result["supported"] for result in support.values()):
            continue
        for path, result in support.items():
            states[path]["support"] = result

        if linked or len(paths) < 2:
            return states
        boxes = {path: _aabb(stage, path, Usd, UsdGeom) for path in paths}
        dynamic_set = set(dynamic_bodies)
        target_set = set(task.get("static_targets", []))
        overlapping = any(
            _aabb_overlap(boxes[left], boxes[right], clearance)
            for index, left in enumerate(paths)
            for right in paths[index + 1 :]
            if not ((left in dynamic_set and right in target_set) or (right in dynamic_set and left in target_set))
        )
        if not overlapping:
            return states
    raise RuntimeError(f"{task['task_id']}: could not sample a collision-free task layout")


def _sample_joint_states(stage, task, group, rng, config, modules):
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    if not (group.startswith("open_") or group.startswith("close_")):
        return {}
    if len(task["articulated_targets"]) != 1:
        raise ValueError(f"{task['task_id']} joint task requires exactly one articulated target")
    target = task["articulated_targets"][0]
    profile = config["articulation_profiles"][target["name"]]
    if len(target["joints"]) != 1:
        raise ValueError(f"{task['task_id']} requires exactly one task joint")
    joint_path = target["joints"][0]
    joint = stage.GetPrimAtPath(joint_path)
    lower = float(joint.GetAttribute("physics:lowerLimit").Get())
    upper = float(joint.GetAttribute("physics:upperLimit").Get())
    closed = lower if profile["closed_limit"] == "lower" else upper
    opened = upper if profile["closed_limit"] == "lower" else lower
    travel = abs(opened - closed)
    direction = 1.0 if opened > closed else -1.0
    joint_type = profile["joint_type"]
    if group.startswith("open_"):
        key = "prismatic_opening_m" if joint_type == "prismatic" else "revolute_opening_deg"
        low, high = (float(v) for v in config["randomization"]["open_task_initial_state"][key])
        opening = rng.uniform(low, min(high, travel))
    else:
        fraction_range = profile.get(
            "close_opening_fraction",
            config["randomization"]["close_task_initial_state"]["opening_fraction"],
        )
        low, high = (float(v) for v in fraction_range)
        opening = rng.uniform(low, high) * travel
    position = closed + direction * opening
    state_name = "linear" if joint_type == "prismatic" else "angular"
    attr = joint.GetAttribute(f"state:{state_name}:physics:position")
    if not attr.IsValid():
        raise ValueError(f"missing JointState position attribute: {joint_path}")
    pose = _apply_rebased_joint_pose(stage, joint, joint_type, position, modules)
    authored_lower = lower - position
    authored_upper = upper - position
    joint.GetAttribute("physics:lowerLimit").Set(float(authored_lower))
    joint.GetAttribute("physics:upperLimit").Set(float(authored_upper))
    attr.Set(0.0)
    velocity = joint.GetAttribute(f"state:{state_name}:physics:velocity")
    if velocity.IsValid():
        velocity.Set(0.0)
    return {
        joint_path: {
            "joint_type": joint_type,
            "profile": target["name"],
            "position": position,
            "authored_position": 0.0,
            "lower_limit": lower,
            "upper_limit": upper,
            "authored_limits": [authored_lower, authored_upper],
            "closed_position": closed,
            "authored_closed_position": closed - position,
            "opening": opening,
            "opening_fraction": opening / travel if travel else 0.0,
            "travel": travel,
            **pose,
        }
    }


def _sample_navigation(stage, group, rng, cfg, modules):
    if group != "navigation":
        return None
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    path = cfg["prim_path"]
    base = _world_pose(stage, path, Gf, Usd, UsdGeom)
    limit = float(cfg["xy_jitter_m"])
    yaw_limit = float(cfg["yaw_jitter_deg"])
    state = _transform_state(
        base,
        base["position"],
        rng.uniform(-limit, limit),
        rng.uniform(-limit, limit),
        rng.uniform(-yaw_limit, yaw_limit),
        Gf,
    )
    _set_world_pose(stage, path, state, Gf, Sdf, Usd, UsdGeom)
    return {"prim_path": path, **state}


def _sample_lighting(stage, rng, cfg, modules):
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    scale = rng.uniform(*(float(v) for v in cfg["intensity_scale"]))
    temperature = rng.uniform(*(float(v) for v in cfg["color_temperature_k"]))
    states = {}
    for prim in stage.TraverseAll():
        if not (prim.IsA(UsdLux.BoundableLightBase) or prim.IsA(UsdLux.NonboundableLightBase)):
            continue
        api = UsdLux.LightAPI(prim)
        intensity = api.GetIntensityAttr().Get()
        if intensity is None:
            continue
        randomized = float(intensity) * scale
        api.GetIntensityAttr().Set(randomized)
        api.GetEnableColorTemperatureAttr().Set(True)
        api.GetColorTemperatureAttr().Set(float(temperature))
        states[str(prim.GetPath())] = {
            "intensity": randomized,
            "color_temperature_k": temperature,
        }
    if not states:
        raise ValueError("scene has no randomizable USD lights")
    return {"global_intensity_scale": scale, "color_temperature_k": temperature, "lights": states}


def _author_physics_scene(stage, config, Sdf) -> dict[str, Any]:
    path = "/seedPhysicsScene"
    prim = stage.DefinePrim(path, "PhysicsScene")
    prim.AddAppliedSchema("PhysxSceneAPI")
    stack_size = int(config["validation"]["gpu_collision_stack_size_bytes"])
    prim.CreateAttribute(
        "physxScene:gpuCollisionStackSize", Sdf.ValueTypeNames.UInt, custom=False
    ).Set(stack_size)
    gravity_direction = [float(value) for value in config["validation"]["gravity_direction"]]
    gravity_magnitude = float(config["validation"]["gravity_magnitude_m_s2"])
    prim.CreateAttribute("physics:gravityDirection", Sdf.ValueTypeNames.Vector3f, custom=False).Set(
        tuple(gravity_direction)
    )
    prim.CreateAttribute("physics:gravityMagnitude", Sdf.ValueTypeNames.Float, custom=False).Set(
        gravity_magnitude
    )
    return {
        "prim_path": path,
        "gpu_collision_stack_size_bytes": stack_size,
        "gravity_direction": gravity_direction,
        "gravity_magnitude_m_s2": gravity_magnitude,
    }


def _build_seed_layer(base_scene, layer_path, task, group, seed_id, config, modules):
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    layer_path.parent.mkdir(parents=True, exist_ok=True)
    if layer_path.exists():
        layer_path.unlink()
    layer = Sdf.Layer.CreateNew(str(layer_path))
    layer.subLayerPaths = [Path(os.path.relpath(base_scene, layer_path.parent)).as_posix()]
    layer.defaultPrim = "root"
    # USD stage orientation metadata is stage-root metadata.  It is not safe
    # to rely on the sublayer's upAxis/metersPerUnit when this seed layer is
    # opened directly by Isaac Sim: a missing root-layer upAxis falls back to
    # the default axis and rotates the whole house/floor relative to the
    # simulator grid.  Copy the authored source-scene metadata explicitly.
    layer.Save()
    stage = Usd.Stage.Open(layer, Usd.Stage.LoadAll)
    if stage is None or not stage.GetDefaultPrim():
        raise RuntimeError(f"could not compose seed layer: {layer_path}")
    stage.SetEditTarget(layer)
    source_stage = Usd.Stage.Open(str(base_scene), Usd.Stage.LoadAll)
    if source_stage is None:
        raise RuntimeError(f"could not open base scene stage: {base_scene}")
    stage.SetMetadata("upAxis", source_stage.GetMetadata("upAxis") or "Z")
    stage.SetMetadata("metersPerUnit", source_stage.GetMetadata("metersPerUnit") or 1.0)
    rng_seed = _stable_rng_seed(config["protocol_version"], task["task_id"], seed_id)
    rng = random.Random(rng_seed)
    physics_scene = _author_physics_scene(stage, config, Sdf)
    root_states = _sample_root_states(
        stage,
        task,
        group,
        rng,
        config["randomization"],
        float(config["validation"]["pair_clearance_m"]),
        modules,
    )
    joint_states = _sample_joint_states(stage, task, group, rng, config, modules)
    navigation = _sample_navigation(stage, group, rng, config["randomization"]["navigation_start"], modules)
    lighting = _sample_lighting(stage, rng, config["randomization"]["lighting"], modules)
    layer.Save()
    return {
        "seed_id": seed_id,
        "rng_seed": rng_seed,
        "scene_usd": _project_path(layer_path),
        "scene_sha256": _sha256(layer_path),
        "root_states": root_states,
        "joint_states": joint_states,
        "navigation_start": navigation,
        "lighting": lighting,
        "physics_scene": physics_scene,
    }


def build(config_path: Path, selected: set[str] | None, clean: bool) -> dict[str, Any]:
    try:
        from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics
    except ModuleNotFoundError as exc:
        raise RuntimeError("pxr is required; run with the lyt_isaac50 Python interpreter") from exc
    modules = Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics
    config = _load_json(config_path)
    catalog_path = _resolve(config["task_catalog"])
    catalog = _load_json(catalog_path)
    scene_root = _resolve(config["scene_root"])
    schedule = _partition_schedule(config["partitions"])
    summary = {"schema_version": 2, "protocol_version": config["protocol_version"], "tasks": []}

    for raw_task in catalog["tasks"]:
        if selected and raw_task["task_id"] not in selected:
            continue
        task = _expanded_task(catalog, raw_task)
        number = _task_number(task["task_id"])
        group = _task_group(number, config["task_groups"])
        task_dir = scene_root / Path(task["source"]).stem
        base_scene = task_dir / "scene.usda"
        if not base_scene.is_file():
            raise FileNotFoundError(base_scene)
        seed_root = task_dir / "seeds"
        if clean and seed_root.exists():
            shutil.rmtree(seed_root)
        records = []
        for seed_id, partition, split_index in schedule:
            layer_path = seed_root / partition / f"seed_{seed_id:04d}.usda"
            record = _build_seed_layer(base_scene, layer_path, task, group, seed_id, config, modules)
            record.update({"partition": partition, "partition_index": split_index})
            records.append(record)
        manifest = {
            "schema_version": 2,
            "protocol_version": config["protocol_version"],
            "task_id": task["task_id"],
            "task_name": Path(task["source"]).stem,
            "task_group": group,
            "base_scene_usd": _project_path(base_scene),
            "base_scene_sha256": _sha256(base_scene),
            "pipeline_config": _project_path(config_path),
            "pipeline_config_sha256": _sha256(config_path),
            "task_catalog_sha256": _sha256(catalog_path),
            "partitions": config["partitions"],
            "num_seeds": len(records),
            "seeds": records,
        }
        manifest_path = seed_root / "manifest.json"
        _write_json(manifest_path, manifest)
        summary["tasks"].append({
            "task_id": task["task_id"],
            "task_name": manifest["task_name"],
            "task_group": group,
            "manifest": _project_path(manifest_path),
            "num_seeds": len(records),
        })
        print(f"[seed-build] {task['task_id']}: {len(records)} seeds ({group})")

    summary["num_tasks"] = len(summary["tasks"])
    summary["num_seeds"] = sum(item["num_seeds"] for item in summary["tasks"])
    _write_json(scene_root / "seed_catalog.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--task", action="append", help="Task ID such as Task_01; repeat as needed")
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    config_path = _resolve(args.config)
    summary = build(config_path, set(args.task or []) or None, args.clean)
    print(f"[seed-build] complete: {summary['num_tasks']} tasks, {summary['num_seeds']} fixed seeds")


if __name__ == "__main__":
    main()

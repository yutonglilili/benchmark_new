#!/usr/bin/env python3
"""Build deterministic seed manifests and USD overrides for the canonical 24 tasks."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import shutil
import sys
import traceback
from pathlib import Path
from typing import Any, Iterable

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "configs/benchmark/single_skill_seed_pipeline_24.json"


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
    matches = [name for name, task_numbers in groups.items() if number in task_numbers]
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
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(prim)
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
    body_rot0 = _normalized_quat(body0_matrix.RemoveScaleShear().ExtractRotationQuat(), Gf)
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
        moved_rot1 = _normalized_quat(moved_body1.RemoveScaleShear().ExtractRotationQuat(), Gf)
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


def _mesh_horizontal_surfaces(
    stage, path: str, UsdGeom
) -> list[tuple[float, np.ndarray]]:
    """Return the usable horizontal faces of a collision mesh.

    A single furniture collision mesh can contain a work surface plus a raised
    rim or backsplash.  Its world AABB top is therefore not necessarily the
    surface supporting an object.  Keep every non-degenerate horizontal face;
    the caller selects the face height nearest the object's bottom.
    """
    prim = stage.GetPrimAtPath(path)
    if not prim.IsA(UsdGeom.Mesh):
        return []
    mesh = UsdGeom.Mesh(prim)
    points = mesh.GetPointsAttr().Get()
    counts = mesh.GetFaceVertexCountsAttr().Get()
    indices = mesh.GetFaceVertexIndicesAttr().Get()
    if not points or not counts or not indices:
        return []
    matrix = UsdGeom.XformCache().GetLocalToWorldTransform(prim)
    local = np.asarray(points, dtype=np.float64)
    # Gf matrices use row-vector convention (translation in the final row).
    # Transforming large furniture meshes point-by-point in Python dominates
    # seed generation, while the equivalent homogeneous array multiply is
    # both exact and orders of magnitude faster.
    homogeneous = np.concatenate(
        (local, np.ones((len(local), 1), dtype=np.float64)), axis=1
    )
    transformed = homogeneous @ np.asarray(matrix, dtype=np.float64)
    world = transformed[:, :3] / transformed[:, 3:4]
    planar_tolerance_m = 0.002
    surfaces: list[tuple[float, np.ndarray]] = []
    counts_array = np.asarray(counts, dtype=np.int64)
    indices_array = np.asarray(indices, dtype=np.int64)
    if len(counts_array) and np.all(counts_array == counts_array[0]):
        face_width = int(counts_array[0])
        if face_width >= 3 and len(indices_array) == len(counts_array) * face_width:
            faces = indices_array.reshape((-1, face_width))
            face_world = world[faces]
            planar = np.ptp(face_world[:, :, 2], axis=1) <= planar_tolerance_m
            face_xy = face_world[:, :, :2]
            twice_area = np.abs(
                np.sum(
                    face_xy[:, :, 0] * np.roll(face_xy[:, :, 1], -1, axis=1)
                    - face_xy[:, :, 1] * np.roll(face_xy[:, :, 0], -1, axis=1),
                    axis=1,
                )
            )
            usable = np.flatnonzero(planar & (twice_area > 1e-8))
            return [
                (float(np.mean(face_world[index, :, 2])), face_xy[index])
                for index in usable
            ]
    offset = 0
    for count_value in counts:
        count = int(count_value)
        face_indices = [int(value) for value in indices[offset : offset + count]]
        offset += count
        if count < 3:
            continue
        face_world = world[face_indices]
        if float(np.ptp(face_world[:, 2])) > planar_tolerance_m:
            continue
        face_xy = face_world[:, :2]
        # Vertical/degenerate faces may have constant Z after triangulation but
        # no usable horizontal area.
        twice_area = abs(
            float(
                np.dot(face_xy[:, 0], np.roll(face_xy[:, 1], -1))
                - np.dot(face_xy[:, 1], np.roll(face_xy[:, 0], -1))
            )
        )
        if twice_area <= 1e-8:
            continue
        surfaces.append((float(np.mean(face_world[:, 2])), face_xy))
    return surfaces


def _mesh_top_polygons(stage, path: str, UsdGeom) -> list[np.ndarray]:
    """Return polygons on the highest horizontal surface (compatibility helper)."""
    surfaces = _mesh_horizontal_surfaces(stage, path, UsdGeom)
    if not surfaces:
        return []
    top_z = max(height for height, _ in surfaces)
    return [polygon for height, polygon in surfaces if abs(height - top_z) <= 0.002]


def _support_polygons_near_height(
    surfaces: list[tuple[float, np.ndarray]], object_bottom_z: float
) -> list[tuple[float, np.ndarray]]:
    """Select support faces below, but not penetrating, an object bottom."""
    return [
        (object_bottom_z - height, polygon)
        for height, polygon in surfaces
        if -0.002 <= object_bottom_z - height <= 0.05
    ]


def _inside_polygon(point: np.ndarray, polygon: np.ndarray) -> bool:
    inside = False
    previous = polygon[-1]
    for current in polygon:
        crosses = (current[1] > point[1]) != (previous[1] > point[1])
        if crosses:
            x_crossing = (
                (previous[0] - current[0])
                * (point[1] - current[1])
                / (previous[1] - current[1])
                + current[0]
            )
            if point[0] < x_crossing:
                inside = not inside
        previous = current
    return inside


def _inside_polygon_union(point: np.ndarray, polygons: list[np.ndarray]) -> bool:
    return any(_inside_polygon(point, polygon) for polygon in polygons)


def _mesh_top_boundary_segments(
    polygons: list[np.ndarray],
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return physical boundary segments of a top-face polygon union."""
    if not polygons:
        return []

    candidate_edges: dict[
        tuple[tuple[float, float], tuple[float, float]],
        tuple[np.ndarray, np.ndarray],
    ] = {}
    for face_xy in polygons:
        count = len(face_xy)
        for index in range(count):
            first = tuple(float(value) for value in np.round(face_xy[index], 6))
            second = tuple(float(value) for value in np.round(face_xy[(index + 1) % count], 6))
            if first == second:
                continue
            key = (first, second) if first < second else (second, first)
            candidate_edges[key] = (
                np.asarray(first, dtype=np.float64),
                np.asarray(second, dtype=np.float64),
            )

    # Meshes exported as adjacent boxes duplicate vertices at internal seams.
    # Edge multiplicity alone labels those seams as boundaries.  Keep an edge
    # only when its two sides differ in union occupancy.
    boundary = []
    for start, end in candidate_edges.values():
        delta = end - start
        length = float(np.linalg.norm(delta))
        if length <= 1e-9:
            continue
        normal = np.asarray([-delta[1], delta[0]], dtype=np.float64) / length
        midpoint = (start + end) * 0.5
        epsilon = min(0.003, length * 0.1)
        if _inside_polygon_union(midpoint + normal * epsilon, polygons) != _inside_polygon_union(
            midpoint - normal * epsilon, polygons
        ):
            boundary.append((start, end))
    return boundary


def _nearest_boundary_clearance(
    center_xy: np.ndarray,
    half_extent_xy: np.ndarray,
    segments: list[tuple[np.ndarray, np.ndarray]],
) -> tuple[float, float] | None:
    """Return center distance and conservative AABB clearance to a boundary."""
    best: tuple[float, float] | None = None
    for start, end in segments:
        delta = end - start
        denominator = float(np.dot(delta, delta))
        if denominator <= 1e-12:
            continue
        fraction = float(np.clip(np.dot(center_xy - start, delta) / denominator, 0.0, 1.0))
        nearest = start + fraction * delta
        inward = center_xy - nearest
        distance = float(np.linalg.norm(inward))
        if distance <= 1e-12:
            projected_radius = float(np.linalg.norm(half_extent_xy))
        else:
            direction = inward / distance
            projected_radius = float(np.dot(np.abs(direction), half_extent_xy))
        clearance = distance - projected_radius
        if best is None or distance < best[0]:
            best = (distance, clearance)
    return best


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _support_coverage(
    stage,
    path: str,
    Usd,
    UsdGeom,
    UsdPhysics,
    *,
    metric_path: str | None = None,
    geometry_cache: dict[
        str, list[tuple[float, np.ndarray]]
    ] | None = None,
    collision_prims: list[tuple[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return support coverage plus edge metrics for an entity or child anchor."""
    entity_box = _aabb(stage, path, Usd, UsdGeom)
    lower, upper = entity_box
    metric_lower, metric_upper = (
        entity_box if metric_path is None else _aabb(stage, metric_path, Usd, UsdGeom)
    )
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
    if collision_prims is not None and not collision_prims:
        collision_prims.extend(
            (str(prim.GetPath()), prim)
            for prim in stage.TraverseAll()
            if UsdPhysics.CollisionAPI(prim)
        )
    collision_iterable = collision_prims
    if collision_iterable is None:
        collision_iterable = [
            (str(prim.GetPath()), prim)
            for prim in stage.TraverseAll()
            if UsdPhysics.CollisionAPI(prim)
        ]
    def mesh_surfaces(candidate_path: str) -> list[tuple[float, np.ndarray]]:
        if geometry_cache is not None and candidate_path in geometry_cache:
            return geometry_cache[candidate_path]
        surfaces = _mesh_horizontal_surfaces(stage, candidate_path, UsdGeom)
        if geometry_cache is not None:
            geometry_cache[candidate_path] = surfaces
        return surfaces

    candidates = []
    for candidate_path, prim in collision_iterable:
        if _under(candidate_path, path):
            continue
        try:
            box = cache.ComputeWorldBound(prim).ComputeAlignedBox()
            candidate = (
                [float(value) for value in box.GetMin()],
                [float(value) for value in box.GetMax()],
            )
        except Exception:
            continue
        # A support face must lie no more than 5 cm below the object bottom
        # (or 2 mm above it for numeric tolerance).  Reject vertically distant
        # colliders before inspecting their mesh faces.
        if candidate[0][2] > lower[2] + 0.002 or candidate[1][2] < lower[2] - 0.05:
            continue
        if not any(
            candidate[0][0] - 1e-5 <= x <= candidate[1][0] + 1e-5
            and candidate[0][1] - 1e-5 <= y <= candidate[1][1] + 1e-5
            for x, y in probes
        ):
            continue
        surfaces = mesh_surfaces(candidate_path)
        if surfaces:
            nearby = _support_polygons_near_height(surfaces, lower[2])
            if nearby:
                closest_gap = min((gap for gap, _ in nearby), key=abs)
                candidates.append(
                    (candidate_path, candidate, closest_gap, [polygon for _, polygon in nearby])
                )
            continue
        gap = lower[2] - candidate[1][2]
        # Analytic/non-mesh colliders have no face data, so their AABB top is
        # the exact support plane.  Retain the strict penetration guard.
        if -0.002 <= gap <= 0.05:
            candidates.append((candidate_path, candidate, gap, []))

    covered = []
    supporting_paths = set()
    for x, y in probes:
        matches = []
        probe = np.asarray([x, y], dtype=np.float64)
        for candidate_path, box, gap, polygons in candidates:
            if not (
                box[0][0] - 1e-5 <= x <= box[1][0] + 1e-5
                and box[0][1] - 1e-5 <= y <= box[1][1] + 1e-5
            ):
                continue
            if polygons and not _inside_polygon_union(probe, polygons):
                continue
            matches.append((candidate_path, gap))
        covered.append(bool(matches))
        supporting_paths.update(candidate_path for candidate_path, _ in matches)
    supporting_boxes = [
        box for candidate_path, box, _, _ in candidates
        if candidate_path in supporting_paths
    ]
    metric_center = np.array(
        [
            (metric_lower[0] + metric_upper[0]) * 0.5,
            (metric_lower[1] + metric_upper[1]) * 0.5,
        ],
        dtype=np.float64,
    )
    individual_edge_distances = []
    individual_edge_clearances = []
    half_extent = np.asarray(
        [(metric_upper[0] - metric_lower[0]) * 0.5, (metric_upper[1] - metric_lower[1]) * 0.5],
        dtype=np.float64,
    )
    for candidate_path, box, _, polygons in candidates:
        if candidate_path not in supporting_paths:
            continue
        segments = _mesh_top_boundary_segments(polygons)
        boundary = _nearest_boundary_clearance(
            metric_center,
            half_extent,
            segments,
        )
        if boundary is not None:
            individual_edge_distances.append(boundary[0])
            individual_edge_clearances.append(boundary[1])
            continue
        lower_xy = np.asarray(box[0][:2], dtype=np.float64)
        upper_xy = np.asarray(box[1][:2], dtype=np.float64)
        outside = np.maximum(
            np.maximum(lower_xy - metric_center, metric_center - upper_xy), 0.0
        )
        if np.any(outside > 0.0):
            distance = float(np.linalg.norm(outside))
            individual_edge_distances.append(distance)
            individual_edge_clearances.append(distance - float(np.linalg.norm(half_extent)))
        else:
            distances = np.r_[metric_center - lower_xy, upper_xy - metric_center]
            nearest_axis = int(np.argmin(distances)) % 2
            individual_edge_distances.append(float(np.min(distances)))
            individual_edge_clearances.append(float(np.min(distances)) - float(half_extent[nearest_axis]))
    if supporting_boxes:
        support_lower = [
            min(box[0][axis] for box in supporting_boxes) for axis in range(3)
        ]
        support_upper = [
            max(box[1][axis] for box in supporting_boxes) for axis in range(3)
        ]
        horizontal_aabb_clearance_m = (
            min(individual_edge_clearances) if individual_edge_clearances else -math.inf
        )
        center = [
            (metric_lower[axis] + metric_upper[axis]) * 0.5 for axis in range(3)
        ]
        center_to_nearest_support_edge_m = (
            min(individual_edge_distances) if individual_edge_distances else math.inf
        )
    else:
        horizontal_aabb_clearance_m = -math.inf
        center_to_nearest_support_edge_m = math.inf
    return {
        "supported": all(covered),
        "probe_coverage": covered,
        "support_entity_path": path,
        "supporting_colliders": sorted(supporting_paths),
        "bottom_z_m": lower[2],
        "metric_path": metric_path or path,
        "metric_center_to_nearest_support_collider_edge_m": (
            min(individual_edge_distances) if individual_edge_distances else math.inf
        ),
        "horizontal_aabb_clearance_m": horizontal_aabb_clearance_m,
        "center_to_nearest_support_edge_m": center_to_nearest_support_edge_m,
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
    # Some distractors must be physically movable but retain their authored
    # initial pose (for example objects already placed inside a cabinet).
    fixed_pose_roots = list(task.get("pose_fixed_objects", []))
    if fixed_pose_roots:
        dynamic_bodies = [
            path for path in dynamic_bodies
            if not any(_under(path, root) for root in fixed_pose_roots)
        ]
    containers = list(dict.fromkeys(task.get("static_targets", [])))
    articulated = list(dict.fromkeys(target["asset_root"] for target in task["articulated_targets"]))
    fixed_articulated = set(task.get("pose_fixed_articulated", []))
    articulated = [path for path in articulated if path not in fixed_articulated]
    return containers, articulated, dynamic_bodies


def extraction_gap(stage, spec, object_path, Usd, UsdGeom):
    """Minimum extraction clearance in the drawer frame, using mesh vertices."""
    cache = UsdGeom.XformCache()
    inverse = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(spec["frame"])).GetInverse()

    def bounds(path):
        points = []
        for prim in Usd.PrimRange(stage.GetPrimAtPath(path)):
            if prim.IsA(UsdGeom.Mesh):
                matrix = np.asarray(cache.GetLocalToWorldTransform(prim) * inverse)
                vertices = np.asarray(UsdGeom.Mesh(prim).GetPointsAttr().Get())
                points.append(vertices @ matrix[:3, :2] + matrix[3, :2])
        xy = np.concatenate(points)
        return xy.min(axis=0), xy.max(axis=0)

    lo, hi = bounds(object_path)
    return float(min(lo[0] - bounds(spec["left"])[1][0],
                     bounds(spec["right"])[0][0] - hi[0],
                     lo[1] - bounds(spec["front"])[1][1],
                     bounds(spec["top"])[0][1] - hi[1]))


def _sample_root_states(stage, task, group, rng, randomization, clearance, modules):
    Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics = modules
    containers, articulated, dynamic_bodies = _entities(stage, task, UsdPhysics)
    # Navigation targets are landmarks, not manipulation variables.  Moving a
    # small round landmark (for example Task47's apple) can place it on a
    # sloped dish and make it roll during an otherwise unrelated navigation
    # episode; moving a cabinet or table is equally inappropriate.  Navigation
    # diversity comes from the base start and lighting, so preserve every
    # landmark at its authored, validated pose.
    if group == "navigation":
        containers, articulated, objects = [], [], []
    else:
        objects = dynamic_bodies
    paths = list(dict.fromkeys(containers + articulated + objects))
    base = {path: _world_pose(stage, path, Gf, Usd, UsdGeom) for path in paths}
    # Combo tasks may need both the correlated placement behavior and an
    # initial open/close articulation state.  Keep the legacy exact name and
    # accept the prefixed variants used by the combo seed catalog.
    linked = group == "correlated_pick_place" or group.endswith("_correlated") or group == "correlated"
    lateral_only = bool(randomization.get("container_lateral_only", False))
    lateral_only_paths = set(randomization.get("container_lateral_only_paths", []))
    rejection_counts = {
        "unsupported": 0,
        "below_minimum_edge_clearance": 0,
        "above_maximum_center_to_edge": 0,
        "interaction_anchor_out_of_range": 0,
        "pair_overlap": 0,
    }
    last_support: dict[str, Any] = {}
    support_geometry_cache: dict[str, list[tuple[float, np.ndarray]]] = {}
    collision_prims: list[tuple[str, Any]] = []

    def sample_container(path, base_pose):
        if lateral_only or path in lateral_only_paths:
            return _sample_container_lateral(rng, randomization["articulated_asset"], base_pose, Gf)
        return _sample_container(rng, randomization["articulated_asset"])

    max_sampling_attempts = 40 if task.get("accessible_layouts") else 500
    for _ in range(max_sampling_attempts):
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
            object_cfg = dict(randomization["ordinary_object"])
            if "object_xy_jitter_m" in task:
                object_cfg["xy_jitter_m"] = task["object_xy_jitter_m"]
            for path in objects:
                dx, dy, yaw, yaw_base, yaw_jitter = _sample_object(rng, object_cfg)
                states[path] = _transform_state(base[path], base[path]["position"], dx, dy, yaw, Gf)
                states[path].update({"yaw_base_deg": yaw_base, "yaw_jitter_deg": yaw_jitter, "randomization_class": "object"})

        # Contents authored inside a randomized drawer/container follow the
        # same sampled root transform, preserving their relative placement.
        for child_path, parent_path in task.get("pose_follow_objects", {}).items():
            if child_path not in base or parent_path not in states:
                continue
            parent_base = base[parent_path]["position"]
            parent_state = states[parent_path]
            parent_world = parent_state["position_world_m"]
            dx = float(parent_world[0] - parent_base[0])
            dy = float(parent_world[1] - parent_base[1])
            yaw = float(parent_state.get("yaw_delta_deg", 0.0))
            followed = _transform_state(base[child_path], parent_base, dx, dy, yaw, Gf)
            followed.update({"yaw_base_deg": 0.0, "yaw_jitter_deg": yaw,
                             "randomization_class": "object_follow"})
            states[child_path] = followed

        for path, state in states.items():
            _set_world_pose(stage, path, state, Gf, Sdf, Usd, UsdGeom)

        # Benchmark v8 places interaction entities relative to a declared,
        # robot-accessible support edge.  A small jitter around an authored
        # pose is not sufficient: an object can be close to the back/side edge
        # of a counter while remaining more than a metre from the edge the
        # robot can actually approach (the old Task07 failure).  Each layout
        # moves the declared group together and leaves yaw randomization intact.
        accessible_layout_ok = True
        for layout in task.get("accessible_layouts", ()):
            anchor_path = str(layout["anchor_path"])
            anchor_box = _aabb(stage, anchor_path, Usd, UsdGeom)
            anchor_center = np.asarray(
                [(anchor_box[0][0] + anchor_box[1][0]) * 0.5,
                 (anchor_box[0][1] + anchor_box[1][1]) * 0.5],
                dtype=np.float64,
            )
            jitter = np.asarray(layout.get("jitter_xy_m", (0.0, 0.0)), dtype=np.float64)
            desired = np.asarray(layout["target_center_xy"], dtype=np.float64)
            desired += np.asarray(
                [rng.uniform(-float(jitter[0]), float(jitter[0])),
                 rng.uniform(-float(jitter[1]), float(jitter[1]))],
                dtype=np.float64,
            )
            translation = desired - anchor_center
            move_roots = tuple(str(item) for item in layout["move_roots"])
            moved = []
            for path, state in states.items():
                if not any(_under(path, root) for root in move_roots):
                    continue
                state["position_world_m"][0] += float(translation[0])
                state["position_world_m"][1] += float(translation[1])
                state["position_delta_m"] = [
                    state["position_world_m"][axis] - base[path]["position"][axis]
                    for axis in range(3)
                ]
                state["accessible_layout"] = {
                    "anchor_path": anchor_path,
                    "target_center_xy": desired.tolist(),
                    "interaction_edge_xy": layout["interaction_edge_xy"],
                }
                _set_world_pose(stage, path, state, Gf, Sdf, Usd, UsdGeom)
                moved.append(path)
            if not moved:
                raise ValueError(
                    f"{task['task_id']} accessible layout did not match any randomized root: "
                    f"{move_roots}"
                )
            # Validate against the declared approachable edge, never against
            # the nearest arbitrary edge of the support mesh.
            updated_box = _aabb(stage, anchor_path, Usd, UsdGeom)
            updated_center = np.asarray(
                [(updated_box[0][0] + updated_box[1][0]) * 0.5,
                 (updated_box[0][1] + updated_box[1][1]) * 0.5],
                dtype=np.float64,
            )
            updated_half_extent = np.asarray(
                [(updated_box[1][0] - updated_box[0][0]) * 0.5,
                 (updated_box[1][1] - updated_box[0][1]) * 0.5],
                dtype=np.float64,
            )
            edge = np.asarray(layout["interaction_edge_xy"], dtype=np.float64)
            metric = _nearest_boundary_clearance(
                updated_center, updated_half_extent, [(edge[0], edge[1])]
            )
            minimum = float(randomization["ordinary_object"]["minimum_support_edge_clearance_m"])
            maximum = float(randomization["ordinary_object"]["maximum_center_to_support_edge_m"])
            if metric is None or metric[1] < minimum or metric[0] > maximum:
                rejection_counts["interaction_anchor_out_of_range"] += 1
                accessible_layout_ok = False
                break
            for path in moved:
                states[path]["accessible_edge"] = {
                    "anchor_path": anchor_path,
                    "edge_world_xy": edge.tolist(),
                    "center_distance_m": float(metric[0]),
                    "aabb_clearance_m": float(metric[1]),
                }
        if not accessible_layout_ok:
            continue
        spec = task.get("extraction_clearance")
        if spec and extraction_gap(stage, spec, task["dynamic_objects"][0], Usd, UsdGeom) < spec["minimum_m"]:
            continue

        # Cached support faces are in world coordinates.  Invalidate only
        # colliders below roots moved by this sampling attempt; the rest of the
        # house is static and reparsing all of it for every rejected proposal
        # makes seed construction needlessly quadratic.
        for cached_path in list(support_geometry_cache):
            if any(_under(cached_path, moved_path) for moved_path in paths):
                support_geometry_cache.pop(cached_path, None)

        constrained_targets = set(task.get("edge_constrained_static_targets", []))
        declared_layout_roots = {
            str(root)
            for layout in task.get("accessible_layouts", ())
            for root in layout.get("move_roots", ())
        }
        # Declared layouts are checked against their explicit accessible edge
        # above and later by composed-stage physics playback. Avoid reparsing
        # complex container meshes (plates/baskets) for every seed; that old
        # path could take minutes per candidate and still measured the wrong,
        # nearest arbitrary support edge.
        support_paths = [
            path
            for path in dict.fromkeys(dynamic_bodies + list(constrained_targets))
            if not any(
                _under(path, root) or _under(root, path)
                for root in declared_layout_roots
            )
        ]
        if group == "navigation":
            # Navigation targets are semantic landmarks, not manipulation
            # contacts. Their stability is checked by Isaac playback; parsing
            # a complex bowl/apple support mesh for every seed adds minutes
            # without validating any navigation-specific property.
            support_paths = []
        if task.get("skip_support_validation"):
            # Some multi-room combo layouts intentionally move an object
            # between separate supports.  Their authored task geometry is
            # validated by the scene/playback checker; avoid repeatedly
            # tessellating large furniture colliders during seed sampling.
            support_paths = []
        support = {
            path: _support_coverage(
                stage,
                path,
                Usd,
                UsdGeom,
                UsdPhysics,
                geometry_cache=support_geometry_cache,
                collision_prims=collision_prims,
            )
            for path in support_paths
        }
        object_cfg = randomization["ordinary_object"]
        minimum_edge_clearance = float(
            object_cfg.get("minimum_support_edge_clearance_m", 0.0)
        )
        maximum_center_to_edge = float(
            object_cfg.get("maximum_center_to_support_edge_m", math.inf)
        )
        last_support = support
        for result in support.values():
            if not result["supported"]:
                rejection_counts["unsupported"] += 1
            if group != "navigation" and result["horizontal_aabb_clearance_m"] < minimum_edge_clearance:
                rejection_counts["below_minimum_edge_clearance"] += 1
            if group != "navigation" and result["center_to_nearest_support_edge_m"] > maximum_center_to_edge:
                rejection_counts["above_maximum_center_to_edge"] += 1
        if not all(
            result["supported"]
            and (
                group == "navigation"
                or (
                    result["horizontal_aabb_clearance_m"] >= minimum_edge_clearance
                    and result["center_to_nearest_support_edge_m"] <= maximum_center_to_edge
                )
            )
            for result in support.values()
        ):
            continue
        for path, result in support.items():
            states[path]["support"] = result

        interaction_cfg = randomization.get("interaction_anchor", object_cfg)
        interaction_minimum = float(
            interaction_cfg.get("minimum_support_edge_clearance_m", 0.0)
        )
        interaction_maximum = float(
            interaction_cfg.get("maximum_center_to_support_edge_m", math.inf)
        )
        # Joint rebasing is authored after root sampling and can move a child
        # handle by a few centimetres even at a nominally closed initial state.
        # Reserve that amount during root sampling; the composed-seed validator
        # still enforces the user-facing 0.20 m limit on the final geometry.
        interaction_sampling_maximum = max(
            interaction_minimum, interaction_maximum - 0.03
        )
        interaction_ok = True
        for target in task["articulated_targets"]:
            anchor = target.get("tabletop_interaction_anchor")
            # Close tasks intentionally start with the articulated part open.
            # Its handle may have swept well beyond the support edge even when
            # the appliance itself is correctly installed.  Constraining that
            # transient world position would bias joint-state sampling and, for
            # a normal microwave door, make the task geometrically impossible.
            if not anchor or group.startswith("close_"):
                continue
            root = target["asset_root"]
            # Opening a door expands the articulated root AABB beyond the
            # tabletop even though the appliance's fixed body remains fully
            # supported.  Probe that fixed footprint, while measuring the
            # separately supplied handle/interaction anchor against the same
            # supporting collision boundary.
            support_entity = next(iter(target.get("fixed_bodies", ())), root)
            result = _support_coverage(
                stage,
                support_entity,
                Usd,
                UsdGeom,
                UsdPhysics,
                metric_path=anchor,
                geometry_cache=support_geometry_cache,
                collision_prims=collision_prims,
            )
            if not (
                result["metric_center_to_nearest_support_collider_edge_m"]
                >= interaction_minimum
                and result["metric_center_to_nearest_support_collider_edge_m"]
                <= interaction_sampling_maximum
            ):
                rejection_counts["interaction_anchor_out_of_range"] += 1
                interaction_ok = False
                break
            states[root]["interaction_support"] = result
        if not interaction_ok:
            continue

        overlap_paths = [path for path in paths if path not in task.get("pose_follow_objects", {})]
        if linked or len(overlap_paths) < 2:
            return states
        boxes = {path: _aabb(stage, path, Usd, UsdGeom) for path in overlap_paths}
        dynamic_set = set(dynamic_bodies)
        target_set = set(task.get("static_targets", []))
        overlapping = any(
            _aabb_overlap(boxes[left], boxes[right], clearance)
            for index, left in enumerate(overlap_paths)
            for right in overlap_paths[index + 1 :]
            if task.get("separate_static_targets") or not ((left in dynamic_set and right in target_set) or (right in dynamic_set and left in target_set))
        )
        if not overlapping:
            return states
        rejection_counts["pair_overlap"] += 1
    compact_support = {
        path: {
            "supported": result["supported"],
            "horizontal_aabb_clearance_m": result["horizontal_aabb_clearance_m"],
            "center_to_nearest_support_edge_m": result["center_to_nearest_support_edge_m"],
            "supporting_colliders": result["supporting_colliders"],
        }
        for path, result in last_support.items()
    }
    raise RuntimeError(
        f"{task['task_id']}: could not sample a valid task layout after "
        f"{max_sampling_attempts} attempts; "
        f"rejections={rejection_counts}; last_support={compact_support}"
    )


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
        initial = config["randomization"]["open_task_initial_state"]
        closed_max = (travel * initial["closed_success_fraction"] if joint_type == "prismatic"
                      else initial["closed_success_threshold_deg"])
        if low > closed_max:
            raise ValueError("Initial opening range excludes the closed state")
        opening = rng.uniform(low, min(high, travel, closed_max))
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
    if group != "navigation" and not cfg.get("all_tasks"):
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
    # Never truncate a valid seed before its replacement is complete.  USD's
    # first Save() writes only the layer header; an exception later in sampling
    # used to leave that 91-byte header at the final path while Isaac's fast
    # shutdown could make the failed command look successful.
    temporary_path = layer_path.with_name(
        f".{layer_path.stem}.{os.getpid()}.tmp.usda"
    )
    if temporary_path.exists():
        temporary_path.unlink()
    layer = Sdf.Layer.CreateNew(str(temporary_path))
    layer.subLayerPaths = [Path(os.path.relpath(base_scene, temporary_path.parent)).as_posix()]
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
    # Articulated interaction anchors (drawer fronts, handles, doors) move with
    # the sampled joint state.  Author that state before validating randomized
    # root placement; otherwise the 3--20 cm edge constraint is checked on the
    # closed/default handle pose and can become false once the door is opened.
    joint_states = _sample_joint_states(stage, task, group, rng, config, modules)
    root_states = _sample_root_states(
        stage,
        task,
        group,
        rng,
        config["randomization"],
        float(config["validation"]["pair_clearance_m"]),
        modules,
    )
    # Root randomization moves each recorded joint body in world space after
    # _sample_joint_states captured it.  Refresh only that diagnostic snapshot;
    # limits and authored joint values remain unchanged.
    for state in joint_states.values():
        state["body1_pose"] = _world_pose(
            stage, state["body1"], Gf, Usd, UsdGeom
        )
    navigation = _sample_navigation(stage, group, rng, config["randomization"]["navigation_start"], modules)
    lighting = _sample_lighting(stage, rng, config["randomization"]["lighting"], modules)
    layer.Save()
    # Drop stages before replacing the file so no USD layer registry entry can
    # subsequently flush stale content back onto the destination.
    stage = None
    source_stage = None
    layer = None
    os.replace(temporary_path, layer_path)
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
        seed_root = task_dir / task.get("seed_directory", "seeds")
        if clean and seed_root.exists():
            shutil.rmtree(seed_root)
        records = []
        for seed_id, partition, split_index in schedule:
            layer_path = seed_root / partition / f"seed_{seed_id:04d}.usda"
            try:
                record = _build_seed_layer(
                    base_scene, layer_path, task, group, seed_id, config, modules
                )
            except BaseException:
                for temporary_path in layer_path.parent.glob(
                    f".{layer_path.stem}.*.tmp.usda"
                ):
                    temporary_path.unlink(missing_ok=True)
                raise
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
        if "seed_directory" in task:
            manifest["seed_release"] = task["seed_directory"]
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

    if selected:
        # A targeted rebuild must not replace the global catalogue with only
        # the selected subset.  Reconstruct it from every complete manifest so
        # downstream campaign discovery continues to see the canonical 24 tasks.
        rebuilt = {item["task_id"]: item for item in summary["tasks"]}
        for raw_task in catalog["tasks"]:
            task_id = raw_task["task_id"]
            if task_id in rebuilt:
                continue
            manifest_path = (
                scene_root / Path(raw_task["source"]).stem / raw_task.get("seed_directory", "seeds") / "manifest.json"
            )
            if not manifest_path.is_file():
                continue
            manifest = _load_json(manifest_path)
            rebuilt[task_id] = {
                "task_id": task_id,
                "task_name": manifest["task_name"],
                "task_group": manifest["task_group"],
                "manifest": _project_path(manifest_path),
                "num_seeds": int(manifest["num_seeds"]),
            }
        summary["tasks"] = [
            rebuilt[raw_task["task_id"]]
            for raw_task in catalog["tasks"]
            if raw_task["task_id"] in rebuilt
        ]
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
    app = None
    failure: BaseException | None = None
    try:
        try:
            from pxr import Usd  # noqa: F401
        except ModuleNotFoundError:
            os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")
            from isaacsim import SimulationApp
            app = SimulationApp({"headless": True})
        try:
            summary = build(config_path, set(args.task or []) or None, args.clean)
            print(
                f"[seed-build] complete: {summary['num_tasks']} tasks, "
                f"{summary['num_seeds']} fixed seeds",
                flush=True,
            )
        except BaseException as exc:
            # Print before SimulationApp.close(): Kit fast shutdown can swallow
            # an exception that is still unwinding and return status 0.
            failure = exc
            traceback.print_exc()
            try:
                failed_config = _load_json(config_path)
                _write_json(
                    _resolve(failed_config["scene_root"]) / "seed_build_failure.json",
                    {
                        "config": _project_path(config_path),
                        "selected_tasks": list(args.task or []),
                        "exception_type": type(exc).__name__,
                        "exception": str(exc),
                        "traceback": traceback.format_exc(),
                    },
                )
            except Exception:
                traceback.print_exc()
    finally:
        if app is not None:
            if failure is None:
                app.close()
            else:
                # SimulationApp.close() performs a fast process shutdown and
                # reports status 0 even while a Python exception is unwinding.
                # A failed seed build must be machine-detectable by callers.
                sys.stdout.flush()
                sys.stderr.flush()
                os._exit(1)
    if failure is not None:
        raise failure


if __name__ == "__main__":
    main()

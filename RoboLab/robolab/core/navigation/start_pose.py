# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import math
import re
from pathlib import Path

LIFT2_MOUNT_NAME_PRIORITY = (
    "lift2_mount",
    "lift2_mount_bbox",
    "arx_lift2_mount",
    "mobile_dual_arm_mount",
    "robot_mount",
)

# Keep this consistent with robolab.registrations.routes.arx_lift2_dual_arm_mounted.
LIFT2_MOUNT_REL_ROT = (0.70710678, 0.0, 0.0, 0.70710678)


def find_lift2_start_pose(
    scene_usd_path: str | Path,
    *,
    preferred_name: str | None = None,
) -> tuple[tuple[float, float], float]:
    """Return the default mobile-base start x/y/yaw from the transparent Lift2 mount marker."""
    mount_pos, mount_rot = find_mount_pose(scene_usd_path, preferred_name=preferred_name)
    robot_rot = _quat_mul_wxyz(mount_rot, LIFT2_MOUNT_REL_ROT)
    return (float(mount_pos[0]), float(mount_pos[1])), _yaw_from_quat_wxyz(robot_rot)


def find_mount_pose(
    scene_usd_path: str | Path,
    *,
    preferred_name: str | None = None,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    scene_usd_path = Path(scene_usd_path)
    try:
        return _find_mount_pose_with_pxr(scene_usd_path, preferred_name=preferred_name)
    except ModuleNotFoundError as exc:
        if exc.name != "pxr":
            raise
    return _find_mount_pose_from_ascii_usda(scene_usd_path, preferred_name=preferred_name)


def _find_mount_pose_with_pxr(
    scene_usd_path: Path,
    *,
    preferred_name: str | None,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    from pxr import Usd, UsdGeom

    stage = Usd.Stage.Open(str(scene_usd_path))
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")

    prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Xformable)]
    by_name = {prim.GetName(): prim for prim in prims}
    names = _candidate_names(preferred_name)
    for name in names:
        prim = by_name.get(name)
        if prim is not None:
            return _world_pose_from_prim(prim)

    for prim in prims:
        lower_name = prim.GetName().lower()
        if "lift2" in lower_name and "mount" in lower_name:
            return _world_pose_from_prim(prim)

    raise ValueError(_missing_mount_message(scene_usd_path, names))


def _find_mount_pose_from_ascii_usda(
    scene_usd_path: Path,
    *,
    preferred_name: str | None,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    text = scene_usd_path.read_text()
    names = _candidate_names(preferred_name)
    for name in names:
        block = _extract_named_prim_block(text, name)
        if block is not None:
            return _pose_from_prim_block(block, scene_usd_path, name)

    for match in re.finditer(r'\b(?:def|over)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?"([^"]*lift2[^"]*mount[^"]*)"', text, re.IGNORECASE):
        block = _extract_block_from_open_brace(text, match.end())
        if block is not None:
            return _pose_from_prim_block(block, scene_usd_path, match.group(1))

    raise ValueError(_missing_mount_message(scene_usd_path, names))


def _world_pose_from_prim(prim) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    from pxr import Usd, UsdGeom

    matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    translation = matrix.ExtractTranslation()
    quat = matrix.ExtractRotationQuat()
    imag = quat.GetImaginary()
    pos = (float(translation[0]), float(translation[1]), float(translation[2]))
    rot = (float(quat.GetReal()), float(imag[0]), float(imag[1]), float(imag[2]))
    return pos, rot


def _candidate_names(preferred_name: str | None) -> tuple[str, ...]:
    if preferred_name:
        return (preferred_name, *LIFT2_MOUNT_NAME_PRIORITY)
    return LIFT2_MOUNT_NAME_PRIORITY


def _extract_named_prim_block(text: str, name: str) -> str | None:
    pattern = re.compile(rf'\b(?:def|over)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)?"{re.escape(name)}"')
    match = pattern.search(text)
    if match is None:
        return None
    return _extract_block_from_open_brace(text, match.end())


def _extract_block_from_open_brace(text: str, search_start: int) -> str | None:
    open_index = text.find("{", search_start)
    if open_index < 0:
        return None
    depth = 0
    for index in range(open_index, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[open_index + 1:index]
    return None


def _pose_from_prim_block(
    block: str,
    scene_usd_path: Path,
    prim_name: str,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    translate = _parse_tuple_attr(block, "xformOp:translate", expected=3)
    orient = _parse_tuple_attr(block, "xformOp:orient", expected=4)
    if translate is None:
        raise ValueError(f"Mount prim {prim_name!r} in {scene_usd_path} has no xformOp:translate.")
    if orient is None:
        orient = (1.0, 0.0, 0.0, 0.0)
    return (
        (float(translate[0]), float(translate[1]), float(translate[2])),
        (float(orient[0]), float(orient[1]), float(orient[2]), float(orient[3])),
    )


def _parse_tuple_attr(block: str, attr_name: str, *, expected: int) -> tuple[float, ...] | None:
    match = re.search(rf"\b(?:double3|float3|quatd|quatf)\s+{re.escape(attr_name)}\s*=\s*\(([^)]*)\)", block)
    if match is None:
        return None
    values = tuple(float(part.strip()) for part in match.group(1).split(",") if part.strip())
    if len(values) != expected:
        raise ValueError(f"{attr_name} expected {expected} values, got {len(values)}: {values}")
    return values


def _quat_mul_wxyz(
    lhs: tuple[float, float, float, float],
    rhs: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    lw, lx, ly, lz = lhs
    rw, rx, ry, rz = rhs
    return (
        lw * rw - lx * rx - ly * ry - lz * rz,
        lw * rx + lx * rw + ly * rz - lz * ry,
        lw * ry - lx * rz + ly * rw + lz * rx,
        lw * rz + lx * ry - ly * rx + lz * rw,
    )


def _yaw_from_quat_wxyz(rot: tuple[float, float, float, float]) -> float:
    w, x, y, z = rot
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _missing_mount_message(scene_usd_path: Path, names: tuple[str, ...]) -> str:
    expected = ", ".join(names)
    return f"No Lift2 mount prim found in {scene_usd_path}. Add an Xform named one of: {expected}."

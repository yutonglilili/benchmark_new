# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy
from isaaclab.sensors import CameraCfg
from isaaclab.utils import configclass
from pxr import Usd, UsdGeom

from robolab.core.task.task_utils import load_task_from_file

LIGHT_TYPES = {
    "DistantLight",
    "DomeLight",
    "DiskLight",
    "RectLight",
    "SphereLight",
    "CylinderLight",
}


def task_scene_path(task_file: str) -> str:
    task_class = load_task_from_file(task_file)
    task_scene = getattr(task_class, "scene", None)
    scene_asset = getattr(task_scene, "scene", None)
    if scene_asset is None and task_scene is not None:
        try:
            scene_asset = getattr(task_scene(), "scene", None)
        except Exception:
            scene_asset = None
    if scene_asset is None or scene_asset.spawn is None:
        raise ValueError(f"Task {task_file} does not define a scene asset")
    return str(scene_asset.spawn.usd_path)


def world_pose_from_prim(prim) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    translation = matrix.ExtractTranslation()
    quat = matrix.ExtractRotationQuat()
    imag = quat.GetImaginary()
    pos = (float(translation[0]), float(translation[1]), float(translation[2]))
    rot = (float(quat.GetReal()), float(imag[0]), float(imag[1]), float(imag[2]))
    return pos, rot


def scene_has_light(scene_usd_path: str) -> bool:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")
    return any(prim.GetTypeName() in LIGHT_TYPES for prim in stage.Traverse())


def find_prim_pose_by_name(scene_usd_path: str, prim_name: str) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")
    for prim in stage.Traverse():
        if prim.GetName() == prim_name and prim.IsA(UsdGeom.Xformable):
            return world_pose_from_prim(prim)
    raise ValueError(f"No Xformable prim named '{prim_name}' found in {scene_usd_path}")



def quat_mul_wxyz(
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


def quat_conjugate_wxyz(rot: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (rot[0], -rot[1], -rot[2], -rot[3])


def quat_rotate_vector_wxyz(
    rot: tuple[float, float, float, float],
    vec: tuple[float, float, float],
) -> tuple[float, float, float]:
    rotated = quat_mul_wxyz(quat_mul_wxyz(rot, (0.0, vec[0], vec[1], vec[2])), quat_conjugate_wxyz(rot))
    return (rotated[1], rotated[2], rotated[3])


def compose_pose(
    base_pos: tuple[float, float, float],
    base_rot: tuple[float, float, float, float],
    rel_pos: tuple[float, float, float],
    rel_rot: tuple[float, float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    rotated_rel_pos = quat_rotate_vector_wxyz(base_rot, rel_pos)
    pos = tuple(base_pos[i] + rotated_rel_pos[i] for i in range(3))
    rot = quat_mul_wxyz(base_rot, rel_rot)
    return pos, rot


def transform_camera_offset(
    camera_cfg: CameraCfg,
    mount_pos: tuple[float, float, float],
    mount_rot_wxyz: tuple[float, float, float, float],
) -> CameraCfg:
    mounted_camera = copy.deepcopy(camera_cfg)
    local_pos = tuple(float(v) for v in mounted_camera.offset.pos)
    rotated_pos = quat_rotate_vector_wxyz(mount_rot_wxyz, local_pos)
    mounted_camera.offset.pos = tuple(mount_pos[i] + rotated_pos[i] for i in range(3))
    mounted_camera.offset.rot = quat_mul_wxyz(mount_rot_wxyz, tuple(float(v) for v in mounted_camera.offset.rot))
    return mounted_camera


def make_mounted_camera_cfg(
    camera_cfg_class: type,
    mount_pos: tuple[float, float, float],
    mount_rot: tuple[float, float, float, float],
) -> type:
    camera_cfg = camera_cfg_class()
    attrs = {}
    for attr_name in dir(camera_cfg):
        if attr_name.startswith("_"):
            continue
        attr_value = getattr(camera_cfg, attr_name)
        if isinstance(attr_value, CameraCfg):
            attrs[attr_name] = transform_camera_offset(attr_value, mount_pos, mount_rot)

    if not attrs:
        return camera_cfg_class

    class_name = f"Mounted{camera_cfg_class.__name__}"
    mounted_cfg = type(class_name, (), attrs)
    return configclass(mounted_cfg)

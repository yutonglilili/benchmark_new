# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import isaaclab.sim as sim_utils
from isaaclab.sensors import TiledCameraCfg
from isaaclab.utils import configclass
from pxr import Usd, UsdGeom

from robolab.registrations.routes.common import compose_pose, quat_rotate_vector_wxyz, world_pose_from_prim
from robolab.robots.lift2 import (
    LIFT2_CAMERA_HEIGHT,
    LIFT2_CAMERA_WIDTH,
    LIFT2_LEFT_HEAD_RIGHT_CAMERAS,
    Lift2JointPositionActionCfg,
    Lift2ProprioceptionObservationCfg,
    make_lift2_contact_gripper,
    make_mounted_lift2_cfg,
)

LIFT2_MOUNT_NAME_PRIORITY = (
    "lift2_mount",
    "lift2_mount_bbox",
    "arx_lift2_mount",
    "mobile_dual_arm_mount",
    "robot_mount",
)

# The Lift2 USD root is slightly above its lowest geometry. The mount marker is
# treated as the footprint origin on the floor, so the robot root gets a small z
# offset before spawning. The rotation is a +90 degree yaw correction from the
# scene mount frame to the Lift2 USD frame; it does not fix or lock the base.
LIFT2_MOUNT_REL_POS = (0.0, 0.0, 0.168)
LIFT2_MOUNT_REL_ROT = (0.70710678, 0.0, 0.0, 0.70710678)


def _normalize(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    length = sum(v * v for v in vec) ** 0.5
    if length < 1e-8:
        raise ValueError("Cannot normalize near-zero vector.")
    return tuple(v / length for v in vec)


def _cross(lhs: tuple[float, float, float], rhs: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        lhs[1] * rhs[2] - lhs[2] * rhs[1],
        lhs[2] * rhs[0] - lhs[0] * rhs[2],
        lhs[0] * rhs[1] - lhs[1] * rhs[0],
    )


def _quat_from_matrix_wxyz(matrix: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]) -> tuple[float, float, float, float]:
    m00, m01, m02 = matrix[0]
    m10, m11, m12 = matrix[1]
    m20, m21, m22 = matrix[2]
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = (trace + 1.0) ** 0.5 * 2.0
        return (0.25 * s, (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s)
    if m00 > m11 and m00 > m22:
        s = (1.0 + m00 - m11 - m22) ** 0.5 * 2.0
        return ((m21 - m12) / s, 0.25 * s, (m01 + m10) / s, (m02 + m20) / s)
    if m11 > m22:
        s = (1.0 + m11 - m00 - m22) ** 0.5 * 2.0
        return ((m02 - m20) / s, (m01 + m10) / s, 0.25 * s, (m12 + m21) / s)
    s = (1.0 + m22 - m00 - m11) ** 0.5 * 2.0
    return ((m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s, 0.25 * s)


def _look_at_opengl_quat(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, float, float, float]:
    forward = _normalize(tuple(target[i] - eye[i] for i in range(3)))
    world_up = (0.0, 0.0, 1.0)
    right = _cross(forward, world_up)
    if sum(v * v for v in right) < 1e-8:
        right = (0.0, 1.0, 0.0)
    right = _normalize(right)
    up = _normalize(_cross(right, forward))
    backward = tuple(-v for v in forward)
    matrix = (
        (right[0], up[0], backward[0]),
        (right[1], up[1], backward[1]),
        (right[2], up[2], backward[2]),
    )
    return _quat_from_matrix_wxyz(matrix)


def _add_vec(lhs: tuple[float, float, float], rhs: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(lhs[i] + rhs[i] for i in range(3))


def _world_from_robot(robot_pos, robot_rot, local_pos):
    return _add_vec(robot_pos, quat_rotate_vector_wxyz(robot_rot, local_pos))


def _make_lift2_camera_cfg(
    class_name: str,
    attr_name: str,
    local_eye: tuple[float, float, float],
    local_target: tuple[float, float, float],
    robot_pos: tuple[float, float, float],
    robot_rot: tuple[float, float, float, float],
    *,
    height: int,
    width: int,
    focal_length: float,
) -> type:
    eye = _world_from_robot(robot_pos, robot_rot, local_eye)
    target = _world_from_robot(robot_pos, robot_rot, local_target)
    camera = TiledCameraCfg(
        prim_path=f"{{ENV_REGEX_NS}}/{attr_name}",
        height=height,
        width=width,
        data_types=["rgb"],
        debug_vis=False,
        spawn=sim_utils.PinholeCameraCfg(
            focal_length=focal_length,
            focus_distance=400.0,
            horizontal_aperture=20.955,
            vertical_aperture=15.29,
        ),
        offset=TiledCameraCfg.OffsetCfg(
            pos=eye,
            rot=_look_at_opengl_quat(eye, target),
            convention="opengl",
        ),
    )
    return configclass(type(class_name, (), {attr_name: camera}))


def _lift2_initial_joint(robot_profile, joint_name: str, default: float) -> float:
    joints = getattr(robot_profile, "initial_joint_positions", None) or {}
    return float(joints.get(joint_name, default))


def find_lift2_mount_pose(
    scene_usd_path: str,
    preferred_name: str | None = None,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")

    prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Xformable)]
    by_name = {prim.GetName(): prim for prim in prims}
    names = ((preferred_name,) if preferred_name else ()) + LIFT2_MOUNT_NAME_PRIORITY

    for name in names:
        prim = by_name.get(name)
        if prim is not None:
            return world_pose_from_prim(prim)

    for prim in prims:
        lower_name = prim.GetName().lower()
        if "lift2" in lower_name and "mount" in lower_name:
            return world_pose_from_prim(prim)

    expected = ", ".join(names)
    raise ValueError(f"No Lift2 mount prim found in {scene_usd_path}. Add an Xform named one of: {expected}.")


def build_route(scene_path: str, cameras: list[type], robot_profile) -> dict:
    if robot_profile.active_base:
        raise NotImplementedError("Lift2 base xyyaw control is reserved for a later phase; set active_base=False for now.")

    mount_pos, mount_rot = find_lift2_mount_pose(scene_path, getattr(robot_profile, "mount_name", None))
    robot_pos, robot_rot = compose_pose(mount_pos, mount_rot, LIFT2_MOUNT_REL_POS, LIFT2_MOUNT_REL_ROT)
    robot_cfg = make_mounted_lift2_cfg(
        robot_pos,
        robot_rot,
        initial_joint_positions=getattr(robot_profile, "initial_joint_positions", None),
    )

    lift_height = _lift2_initial_joint(robot_profile, "joint4", 0.46)
    camera_target = (0.8, 0.0, 0.0 + lift_height)
    mounted_scene_cameras = [
        _make_lift2_camera_cfg(
            "Lift2OverShoulderLeftCameraCfg",
            "over_shoulder_left_camera",
            local_eye=(-1.0, 1.0, 1.0 + lift_height),
            local_target=camera_target,
            robot_pos=robot_pos,
            robot_rot=robot_rot,
            height=LIFT2_CAMERA_HEIGHT,
            width=LIFT2_CAMERA_WIDTH,
            focal_length=18.0,
        )
    ]
    mounted_viewport_camera = _make_lift2_camera_cfg(
        "Lift2EgocentricMirroredCameraCfg",
        "egocentric_mirrored_camera",
        local_eye=(1.4, 0.0, 1.5 + lift_height),
        local_target=camera_target,
        robot_pos=robot_pos,
        robot_rot=robot_rot,
        height=LIFT2_CAMERA_HEIGHT,
        width=LIFT2_CAMERA_WIDTH,
        focal_length=20.0,
    )
    image_cameras = [*LIFT2_LEFT_HEAD_RIGHT_CAMERAS]
    viewport_cameras = [*mounted_scene_cameras, mounted_viewport_camera]

    return {
        "route_name": "arx_lift2_dual_arm_mounted",
        "debug": {
            "mount_pos": mount_pos,
            "mount_rot": mount_rot,
            "robot_pos": robot_pos,
            "robot_rot": robot_rot,
            "camera_cfg": [c.__name__ for c in viewport_cameras],
            "image_cameras": [c.__name__ for c in image_cameras],
            "viewport_cameras": [c.__name__ for c in viewport_cameras],
        },
        "robot_cfg": robot_cfg,
        "actions_cfg": Lift2JointPositionActionCfg(),
        "proprioception_cfg": Lift2ProprioceptionObservationCfg,
        "camera_cfg": viewport_cameras,
        "image_cameras": image_cameras,
        "viewport_cameras": viewport_cameras,
        "contact_gripper": make_lift2_contact_gripper(),
    }

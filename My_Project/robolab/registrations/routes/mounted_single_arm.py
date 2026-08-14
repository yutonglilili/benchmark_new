# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import copy

from isaaclab.utils import configclass
from pxr import Usd, UsdGeom

from robolab.registrations.routes.common import compose_pose, make_mounted_camera_cfg, world_pose_from_prim
from robolab.robots.droid import (
    DroidCfg,
    DROID_ABSIK_SCHEMA,
    DROID_JOINT_POSITION_SCHEMA,
    DROID_RELIK_SCHEMA,
    DroidIKActionCfg,
    DroidJointPositionActionCfg,
    DroidRelIKActionCfg,
    ProprioceptionObservationCfg,
    WristCameraCfg,
    contact_gripper,
)
from robolab.variations.camera import EgocentricMirroredCameraCfg

MOUNT_NAME_PRIORITY = (
    "robot_mount",
    "franka_mount",
    "arm_mount",
    "franka_table",
    "robot_stand",
    "stand",
)
ROBOT_MOUNT_REL_POS = (0.0, 0.0, 0.0)
ROBOT_MOUNT_REL_ROT = (0.0, 0.0, 0.0, 1.0)


def find_robot_mount_pose(
    scene_usd_path: str,
    preferred_names: tuple[str, ...] | None = None,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")

    prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Xformable)]
    by_name = {prim.GetName(): prim for prim in prims}

    names = tuple(preferred_names or ()) + MOUNT_NAME_PRIORITY

    for name in names:
        prim = by_name.get(name)
        if prim is not None:
            return world_pose_from_prim(prim)

    for prim in prims:
        lower_name = prim.GetName().lower()
        if any(name in lower_name for name in MOUNT_NAME_PRIORITY):
            return world_pose_from_prim(prim)

    expected = ", ".join(names)
    raise ValueError(f"No robot mount prim found in {scene_usd_path}. Add an Xform named one of: {expected}.")


def make_mounted_droid_cfg(
    pos: tuple[float, float, float],
    rot: tuple[float, float, float, float],
) -> type:
    base_cfg = DroidCfg()
    robot_cfg = copy.deepcopy(base_cfg.robot)
    init_state = copy.deepcopy(base_cfg.robot.init_state)
    init_state.pos = pos
    init_state.rot = rot
    robot_cfg.init_state = init_state

    @configclass
    class MountedDroidCfg(DroidCfg):
        robot = robot_cfg

    return MountedDroidCfg


def build_route(scene_path: str, cameras: list[type], robot_profile=None) -> dict:
    preferred_names = (robot_profile.mount_name,) if getattr(robot_profile, "mount_name", None) else None
    mount_pos, mount_rot = find_robot_mount_pose(scene_path, preferred_names)
    robot_pos, robot_rot = compose_pose(mount_pos, mount_rot, ROBOT_MOUNT_REL_POS, ROBOT_MOUNT_REL_ROT)
    robot_cfg = make_mounted_droid_cfg(robot_pos, robot_rot)
    scene_cameras = [c for c in cameras if c is not WristCameraCfg]
    mounted_scene_cameras = [make_mounted_camera_cfg(c, robot_pos, robot_rot) for c in scene_cameras]
    mounted_viewport_camera = make_mounted_camera_cfg(EgocentricMirroredCameraCfg, robot_pos, robot_rot)

    action_mode = getattr(robot_profile, "action_mode", "joint_position") if robot_profile is not None else "joint_position"
    if action_mode == "relative_ik":
        actions_cfg = DroidRelIKActionCfg()
        action_schema = DROID_RELIK_SCHEMA
    elif action_mode == "absolute_ik":
        actions_cfg = DroidIKActionCfg()
        action_schema = DROID_ABSIK_SCHEMA
    elif action_mode == "joint_position":
        actions_cfg = DroidJointPositionActionCfg()
        action_schema = DROID_JOINT_POSITION_SCHEMA
    else:
        raise ValueError(f"Unsupported mounted_single_arm action_mode: {action_mode}")

    return {
        "route_name": "mounted_single_arm",
        "debug": {
            "mount_pos": mount_pos,
            "mount_rot": mount_rot,
            "robot_pos": robot_pos,
            "robot_rot": robot_rot,
            "camera_cfg": [c.__name__ for c in mounted_scene_cameras + [mounted_viewport_camera]],
        },
        "robot_cfg": robot_cfg,
        "actions_cfg": actions_cfg,
        "action_schema": action_schema,
        "proprioception_cfg": ProprioceptionObservationCfg,
        "camera_cfg": [*mounted_scene_cameras, mounted_viewport_camera],
        "image_cameras": cameras,
        "viewport_cameras": [EgocentricMirroredCameraCfg],
        "contact_gripper": contact_gripper,
    }

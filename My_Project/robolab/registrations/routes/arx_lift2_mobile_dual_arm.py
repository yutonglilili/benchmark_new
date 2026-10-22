# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import replace

from robolab.registrations.routes.arx_lift2_dual_arm_mounted import (
    LIFT2_MOUNT_REL_POS,
    LIFT2_MOUNT_REL_ROT,
    _lift2_initial_joint,
    _make_lift2_camera_cfg,
    compose_pose,
    find_lift2_mount_pose,
)
from robolab.robots.lift2 import (
    LIFT2_CAMERA_HEIGHT,
    LIFT2_CAMERA_WIDTH,
    LIFT2_LEFT_HEAD_RIGHT_CAMERAS,
    LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA,
    LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA,
    LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA,
    Lift2MobileDualArmJointPositionActionCfg,
    Lift2MobileDualArmAbsIKActionCfg,
    Lift2MobileDualArmRelIKActionCfg,
    Lift2ProprioceptionObservationCfg,
    make_lift2_contact_gripper,
    make_mounted_lift2_cfg,
)


def _make_action_parts(robot_profile):
    action_mode = getattr(robot_profile, "action_mode", "relative_ik")
    if action_mode == "relative_ik":
        schema = replace(
            LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA,
            arms=tuple(getattr(robot_profile, "active_arms", None) or LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA.arms),
            default_arm=getattr(robot_profile, "default_arm", None) or LIFT2_MOBILE_DUAL_ARM_RELIK_SCHEMA.default_arm,
            has_base=True,
        )
        return Lift2MobileDualArmRelIKActionCfg(), schema
    if action_mode == "absolute_ik":
        schema = replace(
            LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA,
            arms=tuple(getattr(robot_profile, "active_arms", None) or LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA.arms),
            default_arm=getattr(robot_profile, "default_arm", None) or LIFT2_MOBILE_DUAL_ARM_ABSIK_SCHEMA.default_arm,
            has_base=True,
        )
        return Lift2MobileDualArmAbsIKActionCfg(), schema
    if action_mode == "joint_position":
        schema = replace(
            LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA,
            arms=tuple(
                getattr(robot_profile, "active_arms", None)
                or LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA.arms
            ),
            default_arm=(
                getattr(robot_profile, "default_arm", None)
                or LIFT2_MOBILE_DUAL_ARM_JOINT_POSITION_SCHEMA.default_arm
            ),
            has_base=True,
        )
        return Lift2MobileDualArmJointPositionActionCfg(), schema
    raise ValueError(f"Unsupported Lift2 action_mode: {action_mode}")


def build_route(
    scene_path: str,
    cameras: list[type],
    robot_profile,
    *,
    evaluation_mode: str = "full",
) -> dict:
    if getattr(robot_profile, "base_command_mode", None) not in (None, "xyyaw"):
        raise ValueError(f"Unsupported Lift2 base_command_mode: {robot_profile.base_command_mode}")

    mount_pos, mount_rot = find_lift2_mount_pose(scene_path, getattr(robot_profile, "mount_name", None))
    robot_pos, robot_rot = compose_pose(mount_pos, mount_rot, LIFT2_MOUNT_REL_POS, LIFT2_MOUNT_REL_ROT)
    robot_cfg = make_mounted_lift2_cfg(
        robot_pos,
        robot_rot,
        initial_joint_positions=getattr(robot_profile, "initial_joint_positions", None),
    )

    lift_height = _lift2_initial_joint(robot_profile, "joint4", 0.46)
    camera_target = (0.8, 0.0, 0.0 + lift_height)
    if evaluation_mode not in {"fast", "diagnostic", "full"}:
        raise ValueError(
            f"Unsupported Lift2 evaluation_mode {evaluation_mode!r}; "
            "expected fast, diagnostic or full"
        )
    # External viewport cameras are artifact/debug views.  Keep them out of
    # the scene entirely for fast and diagnostic runs so Isaac does not render
    # sensors that the Agent and tools do not consume.
    mounted_scene_cameras = []
    mounted_viewport_camera = []
    if evaluation_mode == "full":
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
        mounted_viewport_camera = [
            _make_lift2_camera_cfg(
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
        ]
    actions_cfg, action_schema = _make_action_parts(robot_profile)
    image_cameras = [*LIFT2_LEFT_HEAD_RIGHT_CAMERAS]
    viewport_cameras = [*mounted_scene_cameras, *mounted_viewport_camera]

    return {
        "route_name": "arx_lift2_mobile_dual_arm",
        "debug": {
            "mount_pos": mount_pos,
            "mount_rot": mount_rot,
            "robot_pos": robot_pos,
            "robot_rot": robot_rot,
            "action_mode": action_schema.mode,
            "base_command_mode": getattr(robot_profile, "base_command_mode", None),
            "camera_cfg": [c.__name__ for c in viewport_cameras],
            "image_cameras": [c.__name__ for c in image_cameras],
            "viewport_cameras": [c.__name__ for c in viewport_cameras],
        },
        "robot_cfg": robot_cfg,
        "actions_cfg": actions_cfg,
        "action_schema": action_schema,
        "proprioception_cfg": Lift2ProprioceptionObservationCfg,
        "camera_cfg": viewport_cameras,
        "image_cameras": image_cameras,
        "viewport_cameras": viewport_cameras,
        "contact_gripper": make_lift2_contact_gripper(),
    }

# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass


MOUNTED_SINGLE_ARM_ROUTE = "mounted_single_arm"
ARX_LIFT2_DUAL_ARM_MOUNTED_ROUTE = "arx_lift2_dual_arm_mounted"
ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE = "arx_lift2_mobile_dual_arm"


@dataclass(frozen=True)
class RobotProfileCfg:
    """Task-level robot selection.

    The task owns this choice. Examples and CLI entry points should register the
    task and let the registration route read the profile.
    """

    route: str
    name: str
    mount_name: str | None = None
    default_arm: str | None = None
    active_arms: tuple[str, ...] = ()
    active_base: bool = False
    base_command_mode: str | None = None
    action_mode: str = "joint_position"
    camera_mode: str = "fixed"
    initial_joint_positions: dict[str, float] | None = None


DEFAULT_SINGLE_ARM_PROFILE = RobotProfileCfg(
    route=MOUNTED_SINGLE_ARM_ROUTE,
    name="droid",
    default_arm="arm",
    active_arms=("arm",),
    active_base=False,
    camera_mode="wrist_and_fixed",
)


def get_robot_profile(task_class: type) -> RobotProfileCfg:
    return getattr(task_class, "robot_profile", DEFAULT_SINGLE_ARM_PROFILE)


# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from robolab.core.task.robot_profile import (
    ARX_LIFT2_DUAL_ARM_MOUNTED_ROUTE,
    ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE,
    MOUNTED_SINGLE_ARM_ROUTE,
)
from robolab.registrations.routes import arx_lift2_dual_arm_mounted, arx_lift2_mobile_dual_arm, mounted_single_arm


def build_robot_route(
    scene_path: str,
    cameras: list[type],
    robot_profile,
    *,
    evaluation_mode: str = "full",
) -> dict:
    if robot_profile.route == MOUNTED_SINGLE_ARM_ROUTE:
        return mounted_single_arm.build_route(scene_path, cameras, robot_profile)
    if robot_profile.route == ARX_LIFT2_DUAL_ARM_MOUNTED_ROUTE:
        return arx_lift2_dual_arm_mounted.build_route(scene_path, cameras, robot_profile)
    if robot_profile.route == ARX_LIFT2_MOBILE_DUAL_ARM_ROUTE:
        return arx_lift2_mobile_dual_arm.build_route(
            scene_path,
            cameras,
            robot_profile,
            evaluation_mode=evaluation_mode,
        )
    raise ValueError(f"Unsupported robot route: {robot_profile.route}")

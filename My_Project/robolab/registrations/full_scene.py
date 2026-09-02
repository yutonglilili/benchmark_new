# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Registration for complete user-authored scenes.

The public entry point stays task-file oriented. Each task may declare a
``robot_profile``; the registration then dispatches to a robot route while
sharing scene, lighting, background, camera, and EnvCfg assembly logic.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from robolab.constants import TASK_DIR
from robolab.core.environments.factory import create_env_cfg
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg
from robolab.core.task.robot_profile import get_robot_profile
from robolab.core.task.skills import validate_skill_plan
from robolab.core.task.task_utils import load_task_from_file
from robolab.registrations.droid.camera_presets import WRIST_LEFT
from robolab.registrations.routes import build_robot_route
from robolab.registrations.routes.common import (
    compose_pose as _compose_pose,
    make_mounted_camera_cfg,
    scene_has_light,
    task_scene_path as _task_scene_path,
)
from robolab.registrations.routes.mounted_single_arm import find_robot_mount_pose, make_mounted_droid_cfg
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg
from robolab.variations.lighting import SphereLightCfg

_ROBOT_MOUNT_REL_POS = (0.0, 0.0, 0.0)
_ROBOT_MOUNT_REL_ROT = (0.0, 0.0, 0.0, 1.0)


def register_full_scene_envs(
    task: str | list[str],
    cameras=None,
    add_background: bool = False,
    force_light: bool = False,
    action_mode: str | None = None,
    decimation: int = 8,
    evaluation_mode: str = "full",
):
    """Register complete-scene tasks.

    Robot selection is owned by the task file via ``task.robot_profile``. If the
    task does not define one, it falls back to the mounted single-arm route.
    """
    if task is None:
        raise ValueError("register_full_scene_envs requires --task-file / task path(s).")

    tasks = task if isinstance(task, list) else [task]
    cameras = WRIST_LEFT if cameras is None else cameras
    generated = {}

    for task_file in tasks:
        task_path = str(Path(task_file).expanduser().resolve())
        task_class = load_task_from_file(task_path)
        scene_path = _task_scene_path(task_path)
        robot_profile = get_robot_profile(task_class)
        if action_mode is not None:
            robot_profile = replace(robot_profile, action_mode=action_mode)
        skill_plan = getattr(task_class, "skill_plan", None) or []
        validate_skill_plan(skill_plan, robot_profile)

        route_parts = build_robot_route(
            scene_path,
            cameras,
            robot_profile,
            evaluation_mode=evaluation_mode,
        )
        lighting_cfg = SphereLightCfg if (force_light or not scene_has_light(scene_path)) else None
        background_cfg = HomeOfficeBackgroundCfg if add_background else None

        ImageObsCfg = generate_image_obs_from_cameras(route_parts["image_cameras"])
        ViewportCameraCfg = generate_image_obs_from_cameras(route_parts["viewport_cameras"])
        ObservationCfg = generate_obs_cfg({
            "image_obs": ImageObsCfg(),
            "proprio_obs": route_parts["proprioception_cfg"](),
            "viewport_cam": ViewportCameraCfg(),
        })

        debug = route_parts.get("debug", {})
        print(
            f"[RoboLab] Full-scene registration: task={task_path}, "
            f"scene={scene_path}, route={route_parts['route_name']}, "
            f"robot={robot_profile.name}, debug={debug}, "
            f"lighting={'SphereLightCfg' if lighting_cfg else 'scene'}, "
            f"background={'HomeOfficeBackgroundCfg' if background_cfg else 'none'}"
        )

        env_cfg = create_env_cfg(
            task_path,
            task_dir=TASK_DIR,
            tags="all",
            env_prefix="",
            env_postfix="",
            observations_cfg=ObservationCfg(),
            actions_cfg=route_parts["actions_cfg"],
            robot_cfg=route_parts["robot_cfg"],
            camera_cfg=route_parts["camera_cfg"],
            lighting_cfg=lighting_cfg,
            background_cfg=background_cfg,
            contact_gripper=route_parts["contact_gripper"],
            dt=1 / (60 * 2),
            render_interval=max(1, int(decimation)),
            decimation=max(1, int(decimation)),
            seed=1,
        )
        env_cfg.robot_action_schema = route_parts.get("action_schema")
        env_cfg.robot_profile = robot_profile
        env_cfg.skill_plan = tuple(skill_plan)
        generated[Path(task_path).stem] = env_cfg

    return generated

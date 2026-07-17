# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Registration for complete user-authored scenes.

This registration treats the task USD as a full scene: room, table, fixtures,
and task objects are expected to already be present. RoboLab adds only the
robot, cameras, and optionally a fallback light. No background dome is added
unless explicitly requested.
"""

from __future__ import annotations

import copy
from pathlib import Path

from isaaclab.sensors import CameraCfg
from isaaclab.utils import configclass
from pxr import Usd, UsdGeom

from robolab.constants import TASK_DIR
from robolab.core.environments.factory import create_env_cfg
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg
from robolab.core.task.task_utils import load_task_from_file
from robolab.registrations.droid.camera_presets import WRIST_LEFT
from robolab.robots.droid import (
    DroidCfg,
    DroidJointPositionActionCfg,
    ProprioceptionObservationCfg,
    WristCameraCfg,
    contact_gripper,
)
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg
from robolab.variations.camera import EgocentricMirroredCameraCfg
from robolab.variations.lighting import SphereLightCfg

_MOUNT_NAME_PRIORITY = (
    "robot_mount",
    "franka_mount",
    "arm_mount",
    "franka_table",
    "robot_stand",
    "stand",
)
_LIGHT_TYPES = {
    "DistantLight",
    "DomeLight",
    "DiskLight",
    "RectLight",
    "SphereLight",
    "CylinderLight",
}

# Robot installation pose relative to the detected fixture. IsaacLab uses
# quaternions in wxyz order. This is a 180-degree yaw around the fixture's Z axis.
_ROBOT_MOUNT_REL_POS = (0.0, 0.0, 0.0)
_ROBOT_MOUNT_REL_ROT = (0.0, 0.0, 0.0, 1.0)


def _task_scene_path(task_file: str) -> str:
    task_class = load_task_from_file(task_file)
    scene_asset = getattr(task_class.scene, "scene", None)
    if scene_asset is None or scene_asset.spawn is None:
        raise ValueError(f"Task {task_file} does not define a scene asset")
    return str(scene_asset.spawn.usd_path)


def _world_pose_from_prim(prim) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    matrix = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
    translation = matrix.ExtractTranslation()
    quat = matrix.ExtractRotationQuat()
    imag = quat.GetImaginary()
    pos = (float(translation[0]), float(translation[1]), float(translation[2]))
    rot = (float(quat.GetReal()), float(imag[0]), float(imag[1]), float(imag[2]))
    return pos, rot


def find_robot_mount_pose(scene_usd_path: str) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")

    prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Xformable)]
    by_name = {prim.GetName(): prim for prim in prims}

    for name in _MOUNT_NAME_PRIORITY:
        prim = by_name.get(name)
        if prim is not None:
            return _world_pose_from_prim(prim)

    for prim in prims:
        lower_name = prim.GetName().lower()
        if any(name in lower_name for name in _MOUNT_NAME_PRIORITY):
            return _world_pose_from_prim(prim)

    expected = ", ".join(_MOUNT_NAME_PRIORITY)
    raise ValueError(
        f"No robot mount prim found in {scene_usd_path}. "
        f"Add an Xform named one of: {expected}."
    )


def scene_has_light(scene_usd_path: str) -> bool:
    stage = Usd.Stage.Open(scene_usd_path)
    if stage is None:
        raise FileNotFoundError(f"Could not open scene USD: {scene_usd_path}")
    return any(prim.GetTypeName() in _LIGHT_TYPES for prim in stage.Traverse())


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


def _quat_conjugate_wxyz(rot: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (rot[0], -rot[1], -rot[2], -rot[3])


def _quat_rotate_vector_wxyz(
    rot: tuple[float, float, float, float],
    vec: tuple[float, float, float],
) -> tuple[float, float, float]:
    rotated = _quat_mul_wxyz(_quat_mul_wxyz(rot, (0.0, vec[0], vec[1], vec[2])), _quat_conjugate_wxyz(rot))
    return (rotated[1], rotated[2], rotated[3])


def _compose_pose(
    base_pos: tuple[float, float, float],
    base_rot: tuple[float, float, float, float],
    rel_pos: tuple[float, float, float],
    rel_rot: tuple[float, float, float, float],
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    rotated_rel_pos = _quat_rotate_vector_wxyz(base_rot, rel_pos)
    pos = tuple(base_pos[i] + rotated_rel_pos[i] for i in range(3))
    rot = _quat_mul_wxyz(base_rot, rel_rot)
    return pos, rot


def _transform_camera_offset(
    camera_cfg: CameraCfg,
    mount_pos: tuple[float, float, float],
    mount_rot_wxyz: tuple[float, float, float, float],
) -> CameraCfg:
    mounted_camera = copy.deepcopy(camera_cfg)
    local_pos = tuple(float(v) for v in mounted_camera.offset.pos)
    rotated_pos = _quat_rotate_vector_wxyz(mount_rot_wxyz, local_pos)
    mounted_camera.offset.pos = tuple(mount_pos[i] + rotated_pos[i] for i in range(3))
    mounted_camera.offset.rot = _quat_mul_wxyz(mount_rot_wxyz, tuple(float(v) for v in mounted_camera.offset.rot))
    return mounted_camera


def make_mounted_camera_cfg(
    camera_cfg_class: type,
    mount_pos: tuple[float, float, float],
    mount_rot: tuple[float, float, float, float],
) -> type:
    camera_cfg = camera_cfg_class()
    attrs = {}
    camera_names = []
    for attr_name in dir(camera_cfg):
        if attr_name.startswith("_"):
            continue
        attr_value = getattr(camera_cfg, attr_name)
        if isinstance(attr_value, CameraCfg):
            attrs[attr_name] = _transform_camera_offset(attr_value, mount_pos, mount_rot)
            camera_names.append(attr_name)

    if not attrs:
        return camera_cfg_class

    class_name = f"Mounted{camera_cfg_class.__name__}"
    mounted_cfg = type(class_name, (), attrs)
    return configclass(mounted_cfg)


def auto_register_full_scene_envs(
    task: str | list[str],
    cameras=None,
    add_background: bool = False,
    force_light: bool = False,
):
    """Register complete-scene tasks.

    Args:
        task: Task file path or list of task file paths. This registration is
            intentionally task-file oriented so each scene can provide its own
            robot mount pose.
        cameras: Policy camera configs. Defaults to WRIST_LEFT.
        add_background: Add HomeOfficeBackgroundCfg. Defaults to False because
            user-authored scenes are assumed to be complete.
        force_light: Add SphereLightCfg even if the scene already contains a USD light.
    """
    if task is None:
        raise ValueError("auto_register_full_scene_envs requires --task-file / task path(s).")

    tasks = task if isinstance(task, list) else [task]
    if cameras is None:
        cameras = WRIST_LEFT

    ImageObsCfg = generate_image_obs_from_cameras(cameras)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })

    scene_cameras = [c for c in cameras if c is not WristCameraCfg]
    generated = {}

    for task_file in tasks:
        task_path = str(Path(task_file).expanduser().resolve())
        scene_path = _task_scene_path(task_path)
        mount_pos, mount_rot = find_robot_mount_pose(scene_path)
        robot_pos, robot_rot = _compose_pose(mount_pos, mount_rot, _ROBOT_MOUNT_REL_POS, _ROBOT_MOUNT_REL_ROT)
        robot_cfg = make_mounted_droid_cfg(robot_pos, robot_rot)
        mounted_scene_cameras = [make_mounted_camera_cfg(c, robot_pos, robot_rot) for c in scene_cameras]
        mounted_viewport_camera = make_mounted_camera_cfg(EgocentricMirroredCameraCfg, robot_pos, robot_rot)
        lighting_cfg = SphereLightCfg if (force_light or not scene_has_light(scene_path)) else None
        background_cfg = HomeOfficeBackgroundCfg if add_background else None

        print(
            f"[RoboLab] Full-scene registration: task={task_path}, "
            f"scene={scene_path}, mount_pos={mount_pos}, mount_rot={mount_rot}, "
            f"robot_pos={robot_pos}, robot_rot={robot_rot}, "
            f"fixed_cameras={[c.__name__ for c in mounted_scene_cameras + [mounted_viewport_camera]]}, "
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
            actions_cfg=DroidJointPositionActionCfg(),
            robot_cfg=robot_cfg,
            camera_cfg=[*mounted_scene_cameras, mounted_viewport_camera],
            lighting_cfg=lighting_cfg,
            background_cfg=background_cfg,
            contact_gripper=contact_gripper,
            dt=1 / (60 * 2),
            render_interval=8,
            decimation=8,
            seed=1,
        )
        generated[Path(task_path).stem] = env_cfg

    return generated

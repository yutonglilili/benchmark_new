# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

# isort: skip_file
"""
Run a relative-IK motion sweep against registered tasks.

The action sequence is generated procedurally: each end-effector DOF is moved
positive, then negative, by a small relative delta. This is useful for checking
the relative IK action path on a task/scene without replaying recorded data.

Usage:
    $ python examples/run_rel_ik_demo.py
    $ python examples/run_rel_ik_demo.py --task KitchenOrangePlateTask
    $ python examples/run_rel_ik_demo.py --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate.py

Output:
    Per-env videos saved to output/run_rel_ik_demo/<timestamp>/<task_env>/<instruction>[_envN][_viewport].mp4
    fps follows env_cfg.sim render rate.
"""

import argparse
import cv2  # Must import before isaaclab. Do not remove.
import os
import re
import sys
import traceback

import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm

parser = argparse.ArgumentParser(description="Run relative IK motion sweep on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None,
                    help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None,
                    help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None,
                    help="List of tags of tasks to run on.")
parser.add_argument("--num-steps", "--num_steps", type=int, default=360,
                    help="Number of steps per episode.")
parser.add_argument("--delta", type=float, default=0.005,
                    help="Relative translation delta per step (m).")
parser.add_argument("--rot-scale", "--rot_scale", type=float, default=1.0,
                    help="Multiplier applied to --delta for rotation DOFs.")
parser.add_argument("--phase-steps", "--phase_steps", type=int, default=30,
                    help="Steps per +/- phase per DOF.")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all",
                    choices=["all", "viewport", "sensor", "none"],
                    help="Which videos to save: 'all' (sensor + viewport), 'viewport' only, "
                         "'sensor' only, or 'none' (default: all)")
parser.add_argument("--add-background", action="store_true",
                    help="For --task-file full-scene registration, also add the default background dome.")
parser.add_argument("--force-light", action="store_true",
                    help="For --task-file full-scene registration, add RoboLab fallback light even if the USD has lights.")
parser.add_argument("--output-folder-name", type=str, default=None,
                    help="Folder name under output/run_rel_ik_demo; defaults to a timestamp.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa
from robolab.constants import PACKAGE_DIR, TASK_DIR, get_timestamp, set_output_dir  # noqa
from robolab.core.environments.factory import auto_discover_and_create_cfgs, create_env_cfg, get_envs  # noqa
from robolab.core.environments.runtime import create_env, end_episode  # noqa
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg, unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.registrations.droid.camera_presets import WRIST_LEFT  # noqa
from robolab.registrations.example.full_scene_auto_env_registration import (  # noqa
    _ROBOT_MOUNT_REL_POS,
    _ROBOT_MOUNT_REL_ROT,
    _compose_pose,
    _task_scene_path,
    find_robot_mount_pose,
    make_mounted_camera_cfg,
    make_mounted_droid_cfg,
    scene_has_light,
)
from robolab.robots.droid import DroidCfg, DroidRelIKActionCfg, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


def register_rel_ik_envs(task=None):
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })
    scene_cameras = [c for c in WRIST_LEFT if c is not WristCameraCfg]
    auto_discover_and_create_cfgs(
        task_dir=TASK_DIR,
        task_subdirs=["benchmark"],
        tasks=task,
        pattern="*.py",
        env_prefix="",
        env_postfix="RelIK",
        observations_cfg=ObservationCfg(),
        actions_cfg=DroidRelIKActionCfg(),
        robot_cfg=DroidCfg,
        camera_cfg=[*scene_cameras, EgocentricMirroredCameraCfg],
        lighting_cfg=SphereLightCfg,
        background_cfg=HomeOfficeBackgroundCfg,
        contact_gripper=contact_gripper,
        dt=1 / (60 * 2),
        render_interval=8,
        decimation=8,
        seed=1,
    )


def register_full_scene_rel_ik_envs(task_files, *, add_background=False, force_light=False):
    ImageObsCfg = generate_image_obs_from_cameras(WRIST_LEFT)
    ViewportCameraCfg = generate_image_obs_from_cameras([EgocentricMirroredCameraCfg])
    ObservationCfg = generate_obs_cfg({
        "image_obs": ImageObsCfg(),
        "proprio_obs": ProprioceptionObservationCfg(),
        "viewport_cam": ViewportCameraCfg(),
    })
    scene_cameras = [c for c in WRIST_LEFT if c is not WristCameraCfg]

    for task_file in task_files:
        task_path = os.path.abspath(os.path.expanduser(task_file))
        scene_path = _task_scene_path(task_path)
        mount_pos, mount_rot = find_robot_mount_pose(scene_path)
        robot_pos, robot_rot = _compose_pose(mount_pos, mount_rot, _ROBOT_MOUNT_REL_POS, _ROBOT_MOUNT_REL_ROT)
        robot_cfg = make_mounted_droid_cfg(robot_pos, robot_rot)
        mounted_scene_cameras = [make_mounted_camera_cfg(c, robot_pos, robot_rot) for c in scene_cameras]
        mounted_viewport_camera = make_mounted_camera_cfg(EgocentricMirroredCameraCfg, robot_pos, robot_rot)
        lighting_cfg = SphereLightCfg if (force_light or not scene_has_light(scene_path)) else None
        background_cfg = HomeOfficeBackgroundCfg if add_background else None

        print(
            f"[RoboLab] Full-scene RelIK registration: task={task_path}, "
            f"scene={scene_path}, robot_pos={robot_pos}, robot_rot={robot_rot}, "
            f"lighting={'SphereLightCfg' if lighting_cfg else 'scene'}, "
            f"background={'HomeOfficeBackgroundCfg' if background_cfg else 'none'}"
        )

        create_env_cfg(
            task_path,
            task_dir=TASK_DIR,
            tags="all",
            env_prefix="",
            env_postfix="RelIK",
            observations_cfg=ObservationCfg(),
            actions_cfg=DroidRelIKActionCfg(),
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


def run_rel_ik_episode(env, env_cfg=None, *, save_videos=True, video_mode="all",
                       headless=False, num_steps=360, delta=0.005,
                       rot_scale=1.0, phase_steps=30):
    obs, _ = env.reset()

    instruction = getattr(env_cfg, "instruction", None) or "rel_ik_demo"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "rel_ik_demo")
    cleaned_instruction = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")

    video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt) if env_cfg is not None else 15
    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")

    video_writers_obs = []
    video_writers_viewport = []
    if save_videos:
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            if save_sensor:
                p = os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}.mp4")
                video_writers_obs.append(VideoWriter(p, video_fps))
            if save_viewport:
                p = os.path.join(robolab.constants.get_output_dir(), f"{cleaned_instruction}{suffix}_viewport.mp4")
                video_writers_viewport.append(VideoWriter(p, video_fps))

    dof_names = ["x", "y", "z", "euler_x", "euler_y", "euler_z"]
    dof_deltas = [delta] * 3 + [delta * rot_scale] * 3
    steps_per_dof = 2 * phase_steps
    cycle_len = len(dof_names) * steps_per_dof
    action = torch.zeros(env.num_envs, 7, device=env.device)

    print(f"delta={delta}  rot_scale={rot_scale}  phase_steps={phase_steps}")
    try:
        for step in tqdm(range(num_steps)):
            cycle_step = step % cycle_len
            dof_idx = cycle_step // steps_per_dof
            within_dof = cycle_step % steps_per_dof
            direction = 1 if within_dof < phase_steps else -1
            if within_dof == 0:
                print(f"[{step:04d}] --- DOF {dof_idx} ({dof_names[dof_idx]}) {'+ ' if direction == 1 else '- '} ---")

            action.zero_()
            action[:, dof_idx] = direction * dof_deltas[dof_idx]
            obs, _, term, trunc, _ = env.step(action)

            proprio = obs.get("proprio_obs", {})
            ee_pos = proprio.get("ee_pos")
            ee_quat = proprio.get("ee_quat")
            if ee_pos is not None and ee_quat is not None:
                p = ee_pos[0].cpu()
                q = ee_quat[0].cpu()
                print(f"[{step:04d}] pos({p[0]:.3f},{p[1]:.3f},{p[2]:.3f})  quat({q[0]:.3f},{q[1]:.3f},{q[2]:.3f},{q[3]:.3f})")

            if save_videos:
                for env_id in range(env.num_envs):
                    if save_sensor:
                        frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
                        if frame is not None:
                            video_writers_obs[env_id].write(frame)
                    if save_viewport:
                        frame_vp = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
                        if frame_vp is not None:
                            video_writers_viewport[env_id].write(frame_vp)

            if not headless:
                viz = unpack_image_obs(obs).get("combined_image")
                if viz is not None:
                    cv2.imshow("camera", cv2.cvtColor(viz, cv2.COLOR_RGB2BGR))
                    cv2.waitKey(1)

            if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                obs, _ = env.reset()
    finally:
        for vw in video_writers_obs + video_writers_viewport:
            try:
                vw.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_rel_ik_demo", run_folder)
    os.makedirs(output_dir, exist_ok=True)

    if args_cli.task_file and args_cli.tag:
        raise ValueError("--task-file cannot be combined with --tag.")

    if args_cli.task_file:
        register_full_scene_rel_ik_envs(
            args_cli.task_file,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
        )
    else:
        register_rel_ik_envs(args_cli.task)

    if args_cli.task:
        task_envs = get_envs(task=args_cli.task)
    elif args_cli.task_file:
        task_envs = get_envs()
    elif args_cli.tag:
        task_envs = get_envs(tag=args_cli.tag)
    else:
        task_envs = get_envs(task="BananaInBowlTask")

    if not task_envs:
        print("No environments found. Check --task, --task-file, or --tag.")
        simulation_app.close()
        return

    print(f"Running relative IK demo on {len(task_envs)} environments: {task_envs}")

    for task_env in task_envs:
        scene_output_dir = os.path.join(output_dir, task_env)
        os.makedirs(scene_output_dir, exist_ok=True)
        set_output_dir(scene_output_dir)

        env, env_cfg = create_env(
            task_env,
            device=args_cli.device,
            num_envs=args_cli.num_envs,
            use_fabric=True,
        )
        try:
            print(f"Running {task_env}: '{env_cfg.instruction}'")
            run_rel_ik_episode(
                env,
                env_cfg,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                num_steps=args_cli.num_steps,
                delta=args_cli.delta,
                rot_scale=args_cli.rot_scale,
                phase_steps=args_cli.phase_steps,
            )
            end_episode(env)
        finally:
            env.close()

    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Terminated with error: {e}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)

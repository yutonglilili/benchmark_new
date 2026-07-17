# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

# isort: skip_file
"""
Run absolute IK controller target tests against registered tasks.

The test sequence is generated procedurally from the reset eef_frame pose: hold
the initial target, translate along world axes, then rotate around world axes.
Each target is sent as an absolute IK pose command and measured against the
actual eef_frame pose.

Usage:
    $ python examples/run_abs_ik_demo.py
    $ python examples/run_abs_ik_demo.py --task BananaInBowlTask
    $ python examples/run_abs_ik_demo.py --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate.py

Output:
    Per-env videos saved to output/run_abs_ik_demo/<timestamp>/<task_env>/<instruction>[_envN][_viewport].mp4
    fps follows env_cfg.sim render rate.
"""

import argparse
import cv2  # Must import before isaaclab. Do not remove.
import math
import os
import re
import sys
import traceback

import torch
from isaaclab.app import AppLauncher
from tqdm import tqdm

parser = argparse.ArgumentParser(description="Run absolute IK controller target tests on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None,
                    help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None,
                    help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None,
                    help="List of tags of tasks to run on.")
parser.add_argument("--hold-steps", "--hold_steps", type=int, default=30,
                    help="Steps to hold each target before measuring.")
parser.add_argument("--pos-delta", "--pos_delta", type=float, default=0.05,
                    help="Translation magnitude per test (m).")
parser.add_argument("--rot-deg", "--rot_deg", type=float, default=20.0,
                    help="Rotation magnitude per test (degrees).")
parser.add_argument("--pos-tol-mm", "--pos_tol_mm", type=float, default=5.0,
                    help="Position pass/fail tolerance (mm).")
parser.add_argument("--rot-tol-deg", "--rot_tol_deg", type=float, default=2.0,
                    help="Rotation pass/fail tolerance (degrees).")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all",
                    choices=["all", "viewport", "sensor", "none"],
                    help="Which videos to save: 'all' (sensor + viewport), 'viewport' only, "
                         "'sensor' only, or 'none' (default: all)")
parser.add_argument("--add-background", action="store_true",
                    help="For --task-file full-scene registration, also add the default background dome.")
parser.add_argument("--force-light", action="store_true",
                    help="For --task-file full-scene registration, add RoboLab fallback light even if the USD has lights.")
parser.add_argument("--output-folder-name", type=str, default=None,
                    help="Folder name under output/run_abs_ik_demo; defaults to a timestamp.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True
args_cli.save_videos = args_cli.video_mode != "none"
app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa
from robolab.constants import PACKAGE_DIR, TASK_DIR, get_timestamp, set_output_dir  # noqa
from robolab.core.environments.factory import create_env_cfg, get_envs  # noqa
from robolab.core.environments.runtime import create_env, end_episode  # noqa
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg, unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.core.utils.vis_utils import visualize_axes  # noqa
from robolab.registrations.droid.auto_env_registrations_abs_ik import auto_register_droid_abs_ik_envs  # noqa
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
from robolab.robots.droid import DroidIKActionCfg, EEF_OFFSET_ROT, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False

# DroidIKActionCfg tracks base_link (body_offset = identity). To let the user
# specify targets in eef_frame coordinates, the demo converts on the command side:
# target_base_quat = target_eef_quat * R_offset^-1. See DroidIKActionCfg's docstring
# for why we don't put R_offset in body_offset.
_EEF_OFFSET_ROT_T = torch.tensor(EEF_OFFSET_ROT, dtype=torch.float32)


def quat_mul(q1: torch.Tensor, q2: torch.Tensor) -> torch.Tensor:
    """Hamilton product q1 * q2, both in (w, x, y, z)."""
    w1, x1, y1, z1 = q1.unbind(-1)
    w2, x2, y2, z2 = q2.unbind(-1)
    return torch.stack((
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ), dim=-1)


def quat_inv(q: torch.Tensor) -> torch.Tensor:
    out = q.clone()
    out[..., 1:] *= -1
    return out


def quat_rotate(q: torch.Tensor, v: torch.Tensor) -> torch.Tensor:
    qv = torch.cat((torch.zeros_like(v[..., :1]), v), dim=-1)
    return quat_mul(quat_mul(q, qv), quat_inv(q))[..., 1:]


def world_pose_to_robot_root(robot, pos_w: torch.Tensor, quat_w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    root_pos_w = robot.data.root_pos_w[0, :3].cpu()
    root_quat_w = robot.data.root_quat_w[0].cpu()
    root_quat_inv = quat_inv(root_quat_w)
    pos_b = quat_rotate(root_quat_inv, pos_w - root_pos_w)
    quat_b = quat_mul(root_quat_inv, quat_w)
    return pos_b, quat_b


def quat_about_axis(angle_rad: float, axis_idx: int) -> torch.Tensor:
    """Unit quaternion for rotation by angle_rad about world x/y/z."""
    q = torch.zeros(4, dtype=torch.float32)
    q[0] = math.cos(angle_rad / 2)
    q[1 + axis_idx] = math.sin(angle_rad / 2)
    return q


def quat_angle_mag(q: torch.Tensor) -> float:
    """Shortest-path rotation angle of a unit quaternion, in radians in [0, pi]."""
    w = abs(q[0].item())
    return 2.0 * math.acos(max(-1.0, min(1.0, w)))


def make_video_writers(env, env_cfg, instruction, save_videos, video_mode):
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

    return video_writers_obs, video_writers_viewport, save_sensor, save_viewport


def write_video_frames(obs, video_ctx, num_envs):
    video_writers_obs, video_writers_viewport, save_sensor, save_viewport = video_ctx
    for env_id in range(num_envs):
        if save_sensor:
            frame = unpack_image_obs(obs, scale=0.5, env_id=env_id).get("combined_image")
            if frame is not None:
                video_writers_obs[env_id].write(frame)
        if save_viewport:
            frame_vp = unpack_viewport_cams(obs, env_id=env_id).get("combined_image")
            if frame_vp is not None:
                video_writers_viewport[env_id].write(frame_vp)


def show_camera(obs, headless):
    if headless:
        return
    viz = unpack_image_obs(obs).get("combined_image")
    if viz is not None:
        cv2.imshow("camera", cv2.cvtColor(viz, cv2.COLOR_RGB2BGR))
        cv2.waitKey(1)


def register_full_scene_abs_ik_envs(task_files, *, add_background=False, force_light=False):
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
            f"[RoboLab] Full-scene AbsIK registration: task={task_path}, "
            f"scene={scene_path}, robot_pos={robot_pos}, robot_rot={robot_rot}, "
            f"lighting={'SphereLightCfg' if lighting_cfg else 'scene'}, "
            f"background={'HomeOfficeBackgroundCfg' if background_cfg else 'none'}"
        )

        create_env_cfg(
            task_path,
            task_dir=TASK_DIR,
            tags="all",
            env_prefix="",
            env_postfix="AbsIK",
            observations_cfg=ObservationCfg(),
            actions_cfg=DroidIKActionCfg(),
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


def run_abs_ik_tests(env, env_cfg=None, *, save_videos=True, video_mode="all",
                     headless=False, hold_steps=30, pos_delta=0.05,
                     rot_deg=20.0, pos_tol_mm=5.0, rot_tol_deg=2.0):
    obs, _ = env.reset()

    instruction = getattr(env_cfg, "instruction", None) or "abs_ik_demo"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "abs_ik_demo")
    video_ctx = make_video_writers(env, env_cfg, instruction, save_videos, video_mode)

    # Read eef_frame's world pose from the FrameTransformer; this is the same frame
    # the IK action drives after command-side orientation conversion.
    frames = env.scene["frames"]
    eef_idx = frames.data.target_frame_names.index("eef_frame")

    def read_eef_pose():
        return (
            frames.data.target_pos_w[0, eef_idx, :].cpu().clone(),
            frames.data.target_quat_w[0, eef_idx, :].cpu().clone(),
        )

    initial_pos, initial_quat = read_eef_pose()
    print(f"initial eef_frame pos:  ({initial_pos[0]:.3f}, {initial_pos[1]:.3f}, {initial_pos[2]:.3f})")
    print(f"initial eef_frame quat: ({initial_quat[0]:.3f}, {initial_quat[1]:.3f}, {initial_quat[2]:.3f}, {initial_quat[3]:.3f})")

    d = pos_delta
    rot_rad = math.radians(rot_deg)
    pos_zero = torch.zeros(3, dtype=torch.float32)
    rot_id = torch.tensor([1.0, 0.0, 0.0, 0.0], dtype=torch.float32)
    test_cases = [
        ("hold initial",          pos_zero,                                          rot_id),
        ("translate +x",          torch.tensor([+d, 0.0, 0.0], dtype=torch.float32), rot_id),
        ("translate -x",          torch.tensor([-d, 0.0, 0.0], dtype=torch.float32), rot_id),
        ("translate +y",          torch.tensor([0.0, +d, 0.0], dtype=torch.float32), rot_id),
        ("translate -y",          torch.tensor([0.0, -d, 0.0], dtype=torch.float32), rot_id),
        ("translate +z",          torch.tensor([0.0, 0.0, +d], dtype=torch.float32), rot_id),
        ("translate -z",          torch.tensor([0.0, 0.0, -d], dtype=torch.float32), rot_id),
        ("rotate world +X",       pos_zero,                                          quat_about_axis(+rot_rad, 0)),
        ("rotate world -X",       pos_zero,                                          quat_about_axis(-rot_rad, 0)),
        ("rotate world +Y",       pos_zero,                                          quat_about_axis(+rot_rad, 1)),
        ("rotate world -Y",       pos_zero,                                          quat_about_axis(-rot_rad, 1)),
        ("rotate world +Z",       pos_zero,                                          quat_about_axis(+rot_rad, 2)),
        ("rotate world -Z",       pos_zero,                                          quat_about_axis(-rot_rad, 2)),
    ]

    action = torch.zeros(env.num_envs, 8, device=env.device)
    pos_tol = pos_tol_mm / 1000.0
    rot_tol = math.radians(rot_tol_deg)
    n_pass = n_fail = 0

    robot = env.scene["robot"]
    panda_joint_indices = [i for i, n in enumerate(robot.data.joint_names) if n.startswith("panda_joint")]
    panda_joint_names = [robot.data.joint_names[i] for i in panda_joint_indices]
    verbose_tests = {"translate +x"}

    try:
        for name, dpos, dquat_world in test_cases:
            target_pos = initial_pos + dpos
            target_quat = quat_mul(dquat_world, initial_quat)

            print()
            print(f"=== TEST: {name} ===")
            print(f"  target_pos:  ({target_pos[0]:.3f}, {target_pos[1]:.3f}, {target_pos[2]:.3f})")
            print(f"  target_quat: ({target_quat[0]:.3f}, {target_quat[1]:.3f}, {target_quat[2]:.3f}, {target_quat[3]:.3f})")

            visualize_axes(target_pos, target_quat, "target_goal", axis_length=0.2)

            # IsaacLab's DifferentialInverseKinematicsAction compares commands
            # against the current end-effector pose expressed in the robot root
            # frame. Keep targets/measurements in world frame for readability,
            # but convert the action command into robot-root coordinates.
            action_pos, action_eef_quat = world_pose_to_robot_root(robot, target_pos, target_quat)
            action_quat = quat_mul(action_eef_quat, quat_inv(_EEF_OFFSET_ROT_T))
            action[:, :3] = action_pos.to(env.device)
            action[:, 3:7] = action_quat.to(env.device)
            action[:, 7] = 0.0

            verbose = name in verbose_tests
            if verbose:
                print(f"  per-step trace: joints={panda_joint_names}")

            terminated_during_test = False
            for step in tqdm(range(hold_steps), desc=name):
                obs, _, term, trunc, _ = env.step(action)
                write_video_frames(obs, video_ctx, env.num_envs)
                show_camera(obs, headless)

                if verbose:
                    eef_p, eef_q = read_eef_pose()
                    joint_pos = robot.data.joint_pos[0, panda_joint_indices].cpu().tolist()
                    joints_str = " ".join(f"{j:+.3f}" for j in joint_pos)
                    print(
                        f"  [s{step:03d}] eef pos=({eef_p[0]:+.3f},{eef_p[1]:+.3f},{eef_p[2]:+.3f}) "
                        f"quat=({eef_q[0]:+.3f},{eef_q[1]:+.3f},{eef_q[2]:+.3f},{eef_q[3]:+.3f}) "
                        f"q=[{joints_str}]"
                    )

                if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
                    print(f"  [step {step}] episode terminated/truncated; resetting and re-reading initial pose")
                    obs, _ = env.reset()
                    initial_pos, initial_quat = read_eef_pose()
                    terminated_during_test = True
                    break

            if terminated_during_test:
                print("  result: SKIPPED (episode reset mid-test)")
                continue

            actual_pos, actual_quat = read_eef_pose()
            pos_err = torch.norm(actual_pos - target_pos).item()
            quat_err = quat_angle_mag(quat_mul(actual_quat, quat_inv(target_quat)))

            pos_ok = pos_err <= pos_tol
            rot_ok = quat_err <= rot_tol
            passed = pos_ok and rot_ok
            n_pass += int(passed)
            n_fail += int(not passed)

            print(f"  actual_pos:  ({actual_pos[0]:.3f}, {actual_pos[1]:.3f}, {actual_pos[2]:.3f})")
            print(f"  actual_quat: ({actual_quat[0]:.3f}, {actual_quat[1]:.3f}, {actual_quat[2]:.3f}, {actual_quat[3]:.3f})")
            print(f"  pos_err = {pos_err * 1000:6.2f} mm   [{'PASS' if pos_ok else 'FAIL'}  tol={pos_tol_mm} mm]")
            print(f"  rot_err = {math.degrees(quat_err):6.2f} deg  [{'PASS' if rot_ok else 'FAIL'}  tol={rot_tol_deg} deg]")
            print(f"  result: {'PASS' if passed else 'FAIL'}")

        print()
        print(f"=== SUMMARY: {n_pass} pass / {n_fail} fail / {len(test_cases) - n_pass - n_fail} skipped ===")
    finally:
        for vw in video_ctx[0] + video_ctx[1]:
            try:
                vw.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_abs_ik_demo", run_folder)
    os.makedirs(output_dir, exist_ok=True)

    if args_cli.task_file and args_cli.tag:
        raise ValueError("--task-file cannot be combined with --tag.")

    if args_cli.task_file:
        register_full_scene_abs_ik_envs(
            args_cli.task_file,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
        )
    else:
        auto_register_droid_abs_ik_envs(task=args_cli.task)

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

    print(f"Running absolute IK demo on {len(task_envs)} environments: {task_envs}")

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
            run_abs_ik_tests(
                env,
                env_cfg,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                hold_steps=args_cli.hold_steps,
                pos_delta=args_cli.pos_delta,
                rot_deg=args_cli.rot_deg,
                pos_tol_mm=args_cli.pos_tol_mm,
                rot_tol_deg=args_cli.rot_tol_deg,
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

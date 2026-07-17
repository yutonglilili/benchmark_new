# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

# isort: skip_file
"""
Run a generic scripted pick-place episode with absolute IK.

The script reads object poses from env.scene, prints their positions in both
world and robot-base coordinates, then sends a small sequence of absolute IK
targets to pick one object and release it over another object/container. It is
procedural and does not replay recorded trajectory data.

Usage:
    $ python examples/run_abs_ik_pick_place.py
    $ python examples/run_abs_ik_pick_place.py --task RubiksCubeTask --pick-object rubiks_cube --place-object bowl
    $ python examples/run_abs_ik_pick_place.py --task-file robolab/lyt_tasks/test_tasks/kitchen_orange_plate.py --pick-object orange1 --place-object plate_small

Output:
    Per-env videos saved to output/run_abs_ik_pick_place/<timestamp>/<task_env>/<instruction>[_envN][_viewport].mp4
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

# Waypoint offsets in world coordinates, in meters. Tune these values when a
# scene needs a different approach direction or clearance. Each waypoint TCP
# target is object_position_world + OFFSET_W.
PRE_GRASP_OFFSET_W = [0.0, 0.0, 0.14]
GRASP_OFFSET_W = [0.0, 0.0, 0.035]
POST_GRASP_OFFSET_W = [0.0, 0.0, 0.14]
PRE_PLACE_OFFSET_W = [0.0, 0.0, 0.14]
PLACE_OFFSET_W = [0.0, 0.0, 0.08]
POST_PLACE_OFFSET_W = [0.0, 0.0, 0.14]

# TCP calibration. Waypoint markers are TCP targets. Before sending IK, the
# script computes the eef_frame pose whose TCP would land on that marker.
#
# NOTE: Robotiq inner-finger body origins are not reliable TCP points in this
# USD; they can coincide near eef_frame. Keep runtime measurement off by default
# and tune TCP_OFFSET_POS_IN_EEF manually. The default is along eef_frame -Y,
# matching Droid's eef_frame convention for the gripper closing direction.
USE_RUNTIME_FINGER_MIDPOINT_TCP = False
TCP_FINGER_BODY_NAME_HINTS = ["left_inner_finger", "right_inner_finger"]
TCP_OFFSET_POS_IN_EEF = [0.0, -0.10, 0.0]
TCP_OFFSET_ROT_IN_EEF = [1.0, 0.0, 0.0, 0.0]
TCP_EXTRA_OFFSET_IN_EEF = [0.0, 0.0, 0.0]

parser = argparse.ArgumentParser(description="Run scripted absolute-IK pick-place on registered task(s).")
parser.add_argument("--num_envs", type=int, default=1, help="Number of environments to spawn.")
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task", nargs="+", default=None,
                    help="List of tasks to run on (default: BananaInBowlTask).")
parser.add_argument("--task-file", nargs="+", default=None,
                    help="Path(s) to task .py file(s) to register and run directly.")
parser.add_argument("--tag", nargs="+", default=None,
                    help="List of tags of tasks to run on.")
parser.add_argument("--pick-object", type=str, default="banana",
                    help="Scene object to pick. Default matches BananaInBowlTask.")
parser.add_argument("--place-object", type=str, default="bowl",
                    help="Scene object/container to place over. Default matches BananaInBowlTask.")
parser.add_argument("--hold-steps", "--hold_steps", type=int, default=45,
                    help="Steps to hold each IK waypoint.")
parser.add_argument("--gripper-steps", "--gripper_steps", type=int, default=25,
                    help="Steps to hold gripper open/close commands.")
parser.add_argument("--video-mode", "--video_mode", type=str, default="all",
                    choices=["all", "viewport", "sensor", "none"],
                    help="Which videos to save: 'all' (sensor + viewport), 'viewport' only, "
                         "'sensor' only, or 'none' (default: all)")
parser.add_argument("--add-background", action="store_true",
                    help="For --task-file full-scene registration, also add the default background dome.")
parser.add_argument("--force-light", action="store_true",
                    help="For --task-file full-scene registration, add RoboLab fallback light even if the USD has lights.")
parser.add_argument("--output-folder-name", type=str, default=None,
                    help="Folder name under output/run_abs_ik_pick_place; defaults to a timestamp.")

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
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa
from robolab.core.utils.video_utils import VideoWriter  # noqa
from robolab.core.utils.vis_utils import visualize_axes  # noqa
from robolab.registrations.droid.auto_env_registrations_abs_ik import auto_register_droid_abs_ik_envs  # noqa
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
from robolab.core.observations.observation_utils import generate_image_obs_from_cameras, generate_obs_cfg  # noqa
from robolab.registrations.droid.camera_presets import WRIST_LEFT  # noqa
from robolab.robots.droid import DroidIKActionCfg, EEF_OFFSET_ROT, ProprioceptionObservationCfg, WristCameraCfg, contact_gripper  # noqa
from robolab.variations.backgrounds import HomeOfficeBackgroundCfg  # noqa
from robolab.variations.camera import EgocentricMirroredCameraCfg  # noqa
from robolab.variations.lighting import SphereLightCfg  # noqa

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False

_EEF_OFFSET_ROT_T = torch.tensor(EEF_OFFSET_ROT, dtype=torch.float32)


def quat_mul(q1: torch.Tensor, q2: torch.Tensor) -> torch.Tensor:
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


def world_to_robot_frame(pos_w: torch.Tensor, robot_pos_w: torch.Tensor, robot_quat_w: torch.Tensor) -> torch.Tensor:
    return quat_rotate(quat_inv(robot_quat_w), pos_w - robot_pos_w)


def world_pose_to_robot_root(robot, pos_w: torch.Tensor, quat_w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    root_pos_w = robot.data.root_pos_w[:, :3].cpu()
    root_quat_w = robot.data.root_quat_w.cpu()
    root_quat_inv = quat_inv(root_quat_w)
    pos_b = quat_rotate(root_quat_inv, pos_w - root_pos_w)
    quat_b = quat_mul(root_quat_inv, quat_w)
    return pos_b, quat_b


def tcp_pose_to_eef_pose(
    tcp_pos_w: torch.Tensor,
    tcp_quat_w: torch.Tensor,
    tcp_offset_pos_in_eef: torch.Tensor,
    tcp_offset_rot_in_eef: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor]:
    eef_quat_w = quat_mul(tcp_quat_w, quat_inv(tcp_offset_rot_in_eef))
    eef_pos_w = tcp_pos_w - quat_rotate(eef_quat_w, tcp_offset_pos_in_eef)
    return eef_pos_w, eef_quat_w


def find_body_index_by_hint(robot, hint: str) -> int:
    matches = [i for i, name in enumerate(robot.data.body_names) if hint in name]
    if not matches:
        raise ValueError(f"No robot body contains '{hint}'. Available bodies: {robot.data.body_names}")
    if len(matches) > 1:
        print(f"[WARN] Multiple bodies match '{hint}', using {robot.data.body_names[matches[0]]}: {[robot.data.body_names[i] for i in matches]}")
    return matches[0]


def resolve_tcp_offset_in_eef(robot, eef_pos_w: torch.Tensor, eef_quat_w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    fallback_pos = torch.tensor(TCP_OFFSET_POS_IN_EEF, dtype=torch.float32).repeat(eef_pos_w.shape[0], 1)
    extra_pos = torch.tensor(TCP_EXTRA_OFFSET_IN_EEF, dtype=torch.float32).repeat(eef_pos_w.shape[0], 1)
    offset_rot = torch.tensor(TCP_OFFSET_ROT_IN_EEF, dtype=torch.float32).repeat(eef_pos_w.shape[0], 1)

    if not USE_RUNTIME_FINGER_MIDPOINT_TCP:
        offset_pos = fallback_pos + extra_pos
        print(
            "Manual TCP offset in eef_frame: "
            f"({offset_pos[0,0]:+.4f}, {offset_pos[0,1]:+.4f}, {offset_pos[0,2]:+.4f})"
        )
        return offset_pos, offset_rot

    try:
        body_ids = [find_body_index_by_hint(robot, hint) for hint in TCP_FINGER_BODY_NAME_HINTS]
    except ValueError as exc:
        print(f"[WARN] {exc}; using TCP_OFFSET_POS_IN_EEF fallback")
        return fallback_pos + extra_pos, offset_rot

    finger_midpoint_w = robot.data.body_pos_w[:, body_ids, :].mean(dim=1).cpu()
    offset_pos = quat_rotate(quat_inv(eef_quat_w.cpu()), finger_midpoint_w - eef_pos_w.cpu()) + extra_pos
    print(
        "Runtime TCP offset in eef_frame from finger midpoint: "
        f"({offset_pos[0,0]:+.4f}, {offset_pos[0,1]:+.4f}, {offset_pos[0,2]:+.4f}) "
        f"using {[robot.data.body_names[i] for i in body_ids]}"
    )
    return offset_pos, offset_rot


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


def write_video_frames(obs, video_writers_obs, video_writers_viewport, save_sensor, save_viewport, num_envs):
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


def scene_entity_names(env):
    names = set()
    for attr in ("rigid_objects", "articulations", "sensors", "extras"):
        group = getattr(env.scene, attr, None)
        if hasattr(group, "keys"):
            names.update(group.keys())
    return sorted(names)


def read_object_pos_w(env, name):
    try:
        obj = env.scene[name]
    except KeyError as exc:
        raise KeyError(f"Object '{name}' is not in env.scene. Available scene keys: {scene_entity_names(env)}") from exc
    if not hasattr(obj, "data") or not hasattr(obj.data, "root_pos_w"):
        raise TypeError(f"Scene entity '{name}' does not expose data.root_pos_w")
    return obj.data.root_pos_w[:, :3].clone()


def set_abs_ik_action(action, robot, target_eef_pos_w, target_eef_quat_w, gripper_cmd):
    # DifferentialInverseKinematicsAction expects absolute pose commands in the
    # robot root frame. Convert world eef_frame target -> robot root target, then
    # convert eef_frame orientation -> base_link orientation.
    action_pos, action_eef_quat = world_pose_to_robot_root(robot, target_eef_pos_w.cpu(), target_eef_quat_w.cpu())
    action_quat = quat_mul(action_eef_quat, quat_inv(_EEF_OFFSET_ROT_T)).to(action.device)
    action[:, :3] = action_pos.to(action.device)
    action[:, 3:7] = action_quat
    action[:, 7] = gripper_cmd


def run_waypoint(
    env, robot, action, obs, name, target_tcp_pos_w, target_tcp_quat_w, gripper_cmd,
    steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef,
):
    video_writers_obs, video_writers_viewport, save_sensor, save_viewport = video_ctx
    target_eef_pos_w, target_eef_quat_w = tcp_pose_to_eef_pose(
        target_tcp_pos_w.cpu(), target_tcp_quat_w.cpu(), tcp_offset_pos_in_eef, tcp_offset_rot_in_eef
    )
    set_abs_ik_action(action, robot, target_eef_pos_w, target_eef_quat_w, gripper_cmd)
    visualize_axes(target_tcp_pos_w[0].cpu(), target_tcp_quat_w[0].cpu(), f"abs_ik_pick_place_{name}_tcp", axis_length=0.12)
    print(
        f"Waypoint {name}: tcp=({target_tcp_pos_w[0,0]:.3f},{target_tcp_pos_w[0,1]:.3f},{target_tcp_pos_w[0,2]:.3f}) "
        f"eef=({target_eef_pos_w[0,0]:.3f},{target_eef_pos_w[0,1]:.3f},{target_eef_pos_w[0,2]:.3f}) "
        f"gripper={'close' if gripper_cmd > 0.5 else 'open'} steps={steps}"
    )

    for _ in tqdm(range(steps), desc=name):
        obs, _, term, trunc, _ = env.step(action)
        write_video_frames(obs, video_writers_obs, video_writers_viewport, save_sensor, save_viewport, env.num_envs)
        show_camera(obs, headless)
        if torch.as_tensor(term).any() or torch.as_tensor(trunc).any():
            obs, _ = env.reset()
    return obs


def run_abs_ik_pick_place_episode(env, env_cfg, *, pick_object, place_object, save_videos=True,
                                  video_mode="all", headless=False, hold_steps=45,
                                  gripper_steps=25):
    obs, _ = env.reset()

    instruction = getattr(env_cfg, "instruction", None) or "abs_ik_pick_place"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "abs_ik_pick_place")
    video_ctx = make_video_writers(env, env_cfg, instruction, save_videos, video_mode)

    frames = env.scene["frames"]
    eef_idx = frames.data.target_frame_names.index("eef_frame")
    eef_pos_w = frames.data.target_pos_w[:, eef_idx, :].cpu().clone()
    eef_quat_w = frames.data.target_quat_w[:, eef_idx, :].cpu().clone()
    target_tcp_quat_w = eef_quat_w.clone()

    pick_pos_w = read_object_pos_w(env, pick_object).cpu()
    place_pos_w = read_object_pos_w(env, place_object).cpu()
    robot = env.scene["robot"]
    robot_pos_w = robot.data.root_pos_w[:, :3].cpu().clone()
    robot_quat_w = robot.data.root_quat_w.cpu().clone()
    tcp_offset_pos_in_eef, tcp_offset_rot_in_eef = resolve_tcp_offset_in_eef(robot, eef_pos_w, eef_quat_w)

    pick_pos_robot = world_to_robot_frame(pick_pos_w, robot_pos_w, robot_quat_w)
    place_pos_robot = world_to_robot_frame(place_pos_w, robot_pos_w, robot_quat_w)
    print(f"{pick_object} world: ({pick_pos_w[0,0]:.3f}, {pick_pos_w[0,1]:.3f}, {pick_pos_w[0,2]:.3f})")
    print(f"{pick_object} robot: ({pick_pos_robot[0,0]:.3f}, {pick_pos_robot[0,1]:.3f}, {pick_pos_robot[0,2]:.3f})")
    print(f"{place_object} world: ({place_pos_w[0,0]:.3f}, {place_pos_w[0,1]:.3f}, {place_pos_w[0,2]:.3f})")
    print(f"{place_object} robot: ({place_pos_robot[0,0]:.3f}, {place_pos_robot[0,1]:.3f}, {place_pos_robot[0,2]:.3f})")

    def offset_tensor(offset):
        return torch.tensor(offset, dtype=torch.float32).repeat(env.num_envs, 1)

    pre_grasp = pick_pos_w + offset_tensor(PRE_GRASP_OFFSET_W)
    grasp = pick_pos_w + offset_tensor(GRASP_OFFSET_W)
    post_grasp = pick_pos_w + offset_tensor(POST_GRASP_OFFSET_W)
    pre_place = place_pos_w + offset_tensor(PRE_PLACE_OFFSET_W)
    place = place_pos_w + offset_tensor(PLACE_OFFSET_W)
    post_place = place_pos_w + offset_tensor(POST_PLACE_OFFSET_W)

    action = torch.zeros(env.num_envs, 8, device=env.device)
    try:
        obs = run_waypoint(env, robot, action, obs, "pre_grasp", pre_grasp, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "open_gripper", pre_grasp, target_tcp_quat_w, 0.0, gripper_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "grasp", grasp, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "close_gripper", grasp, target_tcp_quat_w, 1.0, gripper_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "post_grasp", post_grasp, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "pre_place", pre_place, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "place", place, target_tcp_quat_w, 1.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "open_release", place, target_tcp_quat_w, 0.0, gripper_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
        obs = run_waypoint(env, robot, action, obs, "post_place", post_place, target_tcp_quat_w, 0.0, hold_steps, video_ctx, headless, tcp_offset_pos_in_eef, tcp_offset_rot_in_eef)
    finally:
        for vw in video_ctx[0] + video_ctx[1]:
            try:
                vw.release()
            except Exception:
                pass


def main():
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(PACKAGE_DIR, "output", "run_abs_ik_pick_place", run_folder)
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

    print(f"Running absolute IK pick-place on {len(task_envs)} environments: {task_envs}")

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
            run_abs_ik_pick_place_episode(
                env,
                env_cfg,
                pick_object=args_cli.pick_object,
                place_object=args_cli.place_object,
                save_videos=args_cli.save_videos,
                video_mode=args_cli.video_mode,
                headless=args_cli.headless,
                hold_steps=args_cli.hold_steps,
                gripper_steps=args_cli.gripper_steps,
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

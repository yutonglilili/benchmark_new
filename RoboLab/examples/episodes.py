# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Episode running utilities for RoboLab examples.

This module contains utility functions for running different types of episodes:
- run_gripper_toggle_episode: Test gripper toggling
- run_prerecorded_episode: Replay from numpy file
- run_prerecorded_episode_hdf5: Replay from HDF5 file
- run_empty_episode: Run with random actions (for testing)

Note: For policy-controlled episodes, see policy/episode.py
"""

import os
import re

import cv2
import numpy as np
import torch
from isaaclab.envs.utils.spaces import sample_space
from tqdm import tqdm

from robolab.constants import PACKAGE_DIR, get_output_dir
from robolab.core.logging.results import extract_initial_state_info, extract_subtask_info
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams
from robolab.core.utils.video_utils import VideoWriter


_CV2_DISPLAY_AVAILABLE = True


def _show_camera_frame(window_name: str, frame) -> None:
    global _CV2_DISPLAY_AVAILABLE
    if frame is None or not _CV2_DISPLAY_AVAILABLE:
        return
    try:
        cv2.imshow(window_name, cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
        cv2.waitKey(1)
    except cv2.error as exc:
        _CV2_DISPLAY_AVAILABLE = False
        first_line = str(exc).splitlines()[0]
        print(f"[WARN] OpenCV imshow unavailable; continuing without cv2 preview. {first_line}")


def _action_term_slices(action_manager):
    start = 0
    slices = {}
    for name, dim in zip(action_manager.active_terms, action_manager.action_term_dim):
        slices[name] = slice(start, start + dim)
        start += dim
    return slices


def _is_gripper_term(name: str) -> bool:
    lowered = name.lower()
    return "gripper" in lowered or "finger" in lowered


def _select_gripper_terms(term_names: list[str], selector: str) -> list[str]:
    gripper_terms = [name for name in term_names if _is_gripper_term(name)]
    if not gripper_terms:
        raise ValueError(f"No gripper/finger action terms found. Active action terms: {term_names}")

    selector = selector.lower()
    if selector in ("all", "both"):
        return gripper_terms

    selected = [name for name in gripper_terms if selector in name.lower()]
    if selected:
        return selected
    if len(gripper_terms) == 1:
        return gripper_terms

    raise ValueError(
        f"No '{selector}' gripper action term found. "
        f"Available gripper terms: {gripper_terms}. Use --gripper left, right, or both."
    )


def _make_joint_hold_action(env, robot, selected_gripper_terms: list[str]) -> torch.Tensor:
    actions = torch.zeros((env.num_envs, env.action_manager.total_action_dim), device=env.device)
    term_slices = _action_term_slices(env.action_manager)
    default_joint_pos = getattr(robot.data, "default_joint_pos", None)

    for term_name in env.action_manager.active_terms:
        action_slice = term_slices[term_name]
        if _is_gripper_term(term_name):
            actions[:, action_slice] = 0.0
            continue

        term = env.action_manager.get_term(term_name)
        joint_ids = getattr(term, "_joint_ids", None)
        if joint_ids is None:
            continue
        source_joint_pos = default_joint_pos if default_joint_pos is not None else robot.data.joint_pos
        joint_pos = source_joint_pos[:, joint_ids]
        if joint_pos.ndim == 1:
            joint_pos = joint_pos.unsqueeze(-1)
        actions[:, action_slice] = joint_pos

    return actions


def _set_selected_gripper_action(actions, action_manager, selected_gripper_terms: list[str], close_gripper: bool) -> None:
    term_slices = _action_term_slices(action_manager)
    for term_name in selected_gripper_terms:
        actions[:, term_slices[term_name]] = 1.0 if close_gripper else 0.0


def run_gripper_toggle_episode(env, env_cfg=None, *, save_videos=True, video_mode="all",
                               headless=False, num_steps=100, toggle_every=5, gripper="left"):
    """Toggle selected gripper action terms while holding joint-position terms fixed."""
    robot = env.scene["robot"]
    obs, _ = env.reset()
    selected_gripper_terms = _select_gripper_terms(env.action_manager.active_terms, gripper)
    print(f"[GripperToggle] Active action terms: {env.action_manager.active_terms}")
    print(f"[GripperToggle] Toggling gripper terms: {selected_gripper_terms}")

    instruction = getattr(env_cfg, "instruction", None) or "gripper_toggle"
    if isinstance(instruction, dict):
        instruction = instruction.get("default", "gripper_toggle")
    cleaned_instruction = re.sub(r"[^\w\s]", "", instruction).replace(" ", "_")

    if env_cfg is not None:
        video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt)
    else:
        video_fps = 15

    save_sensor = save_videos and video_mode in ("all", "sensor")
    save_viewport = save_videos and video_mode in ("all", "viewport")

    video_writers_obs: list[VideoWriter] = []
    video_writers_viewport: list[VideoWriter] = []
    if save_videos:
        for env_id in range(env.num_envs):
            suffix = f"_env{env_id}" if env.num_envs > 1 else ""
            if save_sensor:
                p = os.path.join(get_output_dir(), f"{cleaned_instruction}{suffix}.mp4")
                video_writers_obs.append(VideoWriter(p, video_fps))
            if save_viewport:
                p = os.path.join(get_output_dir(), f"{cleaned_instruction}{suffix}_viewport.mp4")
                video_writers_viewport.append(VideoWriter(p, video_fps))

    close_gripper = False
    hold_actions = _make_joint_hold_action(env, robot, selected_gripper_terms)
    print("[Step 0000] Gripper state: open")
    subtask_status = []
    try:
        for count in tqdm(range(num_steps)):
            if count > 0 and count % toggle_every == 0:
                close_gripper = not close_gripper
                print(f"[Step {count:04d}] Gripper state: {'closed' if close_gripper else 'open'}")

            actions = hold_actions.clone()
            _set_selected_gripper_action(actions, env.action_manager, selected_gripper_terms, close_gripper)
            obs, _, term, trunc, info = env.step(actions)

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
                    _show_camera_frame("camera", viz)
    finally:
        for vw in video_writers_obs + video_writers_viewport:
            try:
                vw.release()
            except Exception:
                pass

    return True, subtask_status


def run_prerecorded_episode(env, episode, save_videos=True, headless=False):

    obs, _ = env.reset()
    data = np.load(os.path.join(PACKAGE_DIR, 'fake_data', 'actions.npz'))
    actions = data.get('arr_0')
    max_steps = len(actions)

    if save_videos:
        video_path = os.path.join(get_output_dir(), f"video_{episode}.mp4")
        video_writer = VideoWriter(video_path, fps=15)

    for i in tqdm(range(max_steps)):
        action = actions[i]
        print(f"gripper: {action[-1]}")
        action = torch.tensor(action)[None]

        obs, _, term, trunc, _ = env.step(action)

        # Generate video
        combined_image = unpack_image_obs(obs).get("combined_image")
        if save_videos:
            video_writer.write(combined_image)
        if not headless:
            _show_camera_frame("camera", combined_image)

        if term or trunc:
            break

    if save_videos:
        video_writer.release()


def run_prerecorded_episode_hdf5(env, hdf5_path: str, episode=0, save_videos=True, headless=False):

    obs, _ = env.reset()

    # Set up per-run HDF5 file and per-env demo indices
    if env.recorder_manager is not None and hasattr(env.recorder_manager, 'set_hdf5_file'):
        env.recorder_manager.set_hdf5_file(f"run_{episode}.hdf5")
        for env_id in range(env.num_envs):
            env.recorder_manager.set_episode_index(env_id, env_ids=[env_id])

    from robolab.core.utils.file_utils import load_hdf5_episode_data
    print(f"Loading actions from {hdf5_path} for episode {episode}")
    actions = load_hdf5_episode_data(hdf5_path, episode, 'actions')

    max_steps = len(actions)

    if save_videos:
        video_writers = []
        for env_id in range(env.num_envs):
            if env.num_envs == 1:
                video_path = os.path.join(get_output_dir(), f"video_{episode}.mp4")
            else:
                video_path = os.path.join(get_output_dir(), f"video_{episode}_env{env_id}.mp4")
            video_writers.append(VideoWriter(video_path, fps=15))

    subtask_status = []

    for i in tqdm(range(max_steps+10)):
        action = actions[min(i, len(actions)-1)]
        # Repeat action for multiple environments
        action = torch.tensor(action).unsqueeze(0).repeat(env.num_envs, 1)

        obs, _, term, trunc, info = env.step(action)

        status = extract_subtask_info(info)
        if status.get('status') != 0:
            print(f"status: {status}")
        subtask_status.append(status)

        if save_videos:
            for env_id in range(env.num_envs):
                combined_image = unpack_image_obs(obs, env_id=env_id).get("combined_image")
                video_writers[env_id].write(combined_image)
        if not headless:
            combined_image = unpack_image_obs(obs, env_id=0).get("combined_image")
            _show_camera_frame("camera", combined_image)

        # RobolabEnv freezes terminated envs and exports recordings automatically
        if env.all_terminated:
            break

    if save_videos:
        for vw in video_writers:
            vw.release()

    # Get per-env results from the env (success/truncated tracking is in RobolabEnv)
    return env.get_env_results(), subtask_status


def run_empty_episode(env, env_cfg, num_envs, num_steps=50, episode=0, save_videos=False, save_image=False):
    obs, _ = env.reset()
    success = False
    subtask_status = []
    init_state_poses = {}
    video_fps = 1 / (env_cfg.sim.render_interval * env_cfg.sim.dt) # Hz

    if save_videos:
        video_path = os.path.join(get_output_dir(), f"empty_{episode}_numsteps{num_steps}.mp4")
        video_writer = VideoWriter(video_path, fps=video_fps)

    last_frame = None
    init_state_data = None
    for i in tqdm(range(num_steps)):

        actions = sample_space(env.single_action_space, device=env.device, batch_size=num_envs)

        obs, _, term, trunc, info = env.step(actions)
        frame = unpack_image_obs(obs, obs_group_name="image_obs", camera_suffix="_camera").get("over_shoulder_left_camera")
        if save_videos:
            video_writer.write(frame)
        if save_image:
            last_frame = frame

        init_state_data = extract_initial_state_info(info)
        status = extract_subtask_info(info)
        subtask_status.append(status)

    for object, values in init_state_data.items():
        init_state_poses[object] = values["root_pose"].squeeze(0).cpu().numpy()

    if save_image and last_frame is not None:
        image_path = os.path.join(get_output_dir(), f"empty_{episode}.png")
        cv2.imwrite(image_path, cv2.cvtColor(last_frame, cv2.COLOR_RGB2BGR))

    if save_videos:
        video_writer.release()

    return success, subtask_status

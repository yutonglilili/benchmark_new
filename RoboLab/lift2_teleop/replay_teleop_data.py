# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import argparse
import os
import sys
import traceback

try:
    import cv2  # Must import before isaaclab when available.
except ModuleNotFoundError:
    cv2 = None
import h5py
import numpy as np
import torch
import torch.nn.functional as F
from isaaclab.app import AppLauncher

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(THIS_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

DEFAULT_LIFT2_TASK_FILE = os.path.join(
    PROJECT_ROOT,
    "robolab",
    "lyt_tasks",
    "test_tasks",
    "kitchen_pnp_lift2.py",
)

parser = argparse.ArgumentParser(description="Replay Lift2 teleop_data.hdf5 actions and save observation video.")
parser.add_argument("--hdf5", required=True, help="Path to teleop_data.hdf5 saved by lift2_teleop/run_lift2_teleop.py.")
parser.add_argument("--episode", type=int, default=0, help="Replay /data/demo_<episode> from the HDF5 file.")
parser.add_argument("--task", nargs="+", default=None, help="Registered task env name(s).")
parser.add_argument("--task-file", nargs="+", default=None, help="Task file(s) to register directly. Use the same one used for collection.")
parser.add_argument("--tag", nargs="+", default=None, help="Registered task tag(s).")
parser.add_argument("--mode", choices=["relative_ik", "absolute_ik"], default="relative_ik", help="Action mode used when the data was collected.")
parser.add_argument("--video-view", choices=["saved", "teleop", "all"], default="saved", help="Which observation mosaic to save: saved=head+wrist cameras, teleop=third-person views, all=both.")
parser.add_argument("--output-folder-name", type=str, default=None)
parser.add_argument("--output-video", type=str, default=None, help="Optional exact .mp4 output path.")
parser.add_argument("--fps", type=float, default=0.0, help="Video FPS. 0 uses env render FPS.")
parser.add_argument("--max-steps", type=int, default=0, help="Replay at most this many action steps. 0 means all steps.")
parser.add_argument("--num_envs", type=int, default=1, help="Replay expects one env; values >1 repeat the same action across envs.")
parser.add_argument("--add-background", action="store_true")
parser.add_argument("--force-light", action="store_true")
parser.add_argument("--renderer", choices=["realtime", "pathtracing"], default="realtime")
parser.add_argument("--rendering-mode", choices=["performance", "balanced", "quality"], default=None)
parser.add_argument("--teleop-decimation", type=int, default=2, help="Use the same decimation as collection for timing/action semantics.")
AppLauncher.add_app_launcher_args(parser)

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa: E402
from robolab.constants import PACKAGE_DIR, get_timestamp, set_output_dir  # noqa: E402
from robolab.core.environments.factory import get_envs  # noqa: E402
from robolab.core.environments.runtime import create_env, end_episode  # noqa: E402
from robolab.core.observations.observation_utils import unpack_image_obs, unpack_viewport_cams  # noqa: E402
from robolab.core.utils.video_utils import VideoWriter  # noqa: E402
from robolab.registrations.example.full_scene_auto_env_registration import auto_register_full_scene_envs  # noqa: E402

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


def _load_actions(hdf5_path: str, episode: int) -> np.ndarray:
    if not os.path.exists(hdf5_path):
        raise FileNotFoundError(f"HDF5 file not found: {hdf5_path}")
    with h5py.File(hdf5_path, "r") as handle:
        demo_path = f"data/demo_{episode}"
        if demo_path not in handle:
            available = sorted(handle.get("data", {}).keys()) if "data" in handle else []
            raise ValueError(f"{demo_path} not found in {hdf5_path}. Available demos: {available}")
        demo = handle[demo_path]
        if "actions" not in demo:
            raise ValueError(f"No actions dataset in {hdf5_path}/{demo_path}")
        actions = demo["actions"][()]
    if actions.ndim == 3 and actions.shape[1] == 1:
        actions = actions[:, 0, :]
    if actions.ndim != 2:
        raise ValueError(f"Expected actions with shape (T, action_dim) or (T, 1, action_dim), got {actions.shape}")
    return actions.astype(np.float32, copy=False)


def _resize_to_height(frame, height):
    if frame is None:
        return None
    if frame.shape[0] == height:
        return frame
    width = max(1, int(round(frame.shape[1] * (height / frame.shape[0]))))
    if cv2 is not None:
        return cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    tensor = torch.as_tensor(frame).permute(2, 0, 1).unsqueeze(0).float()
    resized = F.interpolate(tensor, size=(height, width), mode="bilinear", align_corners=False)
    return resized.squeeze(0).permute(1, 2, 0).clamp(0, 255).to(torch.uint8).cpu().numpy()


def _hstack_to_height(frames, height=480):
    valid = [_resize_to_height(frame, height) for frame in frames if frame is not None]
    if not valid:
        return None
    if cv2 is not None:
        return cv2.hconcat(valid)
    return np.concatenate(valid, axis=1)


def _make_all_view(viewport, image):
    top = _hstack_to_height([viewport.get("over_shoulder_left_camera"), viewport.get("egocentric_mirrored_camera")], 360)
    bottom = _hstack_to_height([image.get("head_camera"), image.get("left_wrist_camera"), image.get("right_wrist_camera")], 360)
    if top is None:
        return bottom
    if bottom is None:
        return top
    width = max(top.shape[1], bottom.shape[1])

    def pad(frame):
        if frame.shape[1] == width:
            return frame
        pad_left = (width - frame.shape[1]) // 2
        pad_right = width - frame.shape[1] - pad_left
        if cv2 is not None:
            return cv2.copyMakeBorder(frame, 0, 0, pad_left, pad_right, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        return np.pad(frame, ((0, 0), (pad_left, pad_right), (0, 0)), mode="constant", constant_values=0)

    if cv2 is not None:
        return cv2.vconcat([pad(top), pad(bottom)])
    return np.concatenate([pad(top), pad(bottom)], axis=0)


def _collect_frames(obs):
    viewport = unpack_viewport_cams(obs, env_id=0)
    image = unpack_image_obs(obs, env_id=0)
    teleop_frame = viewport.get("combined_image")
    if teleop_frame is None:
        teleop_frame = image.get("combined_image")
    return {
        "teleop": teleop_frame,
        "saved": image.get("combined_image"),
        "all": _make_all_view(viewport, image),
    }


def _select_frame(obs, view_name: str):
    frames = _collect_frames(obs)
    frame = frames.get(view_name)
    if frame is None and view_name != "saved":
        frame = frames.get("saved")
    return frame


def _register_envs():
    if args_cli.task_file:
        task_files = args_cli.task_file
    elif args_cli.task is None and args_cli.tag is None:
        task_files = [DEFAULT_LIFT2_TASK_FILE]
        print(f"[Lift2Replay] No task selected; using default task file: {task_files[0]}")
    else:
        task_files = None

    if task_files:
        auto_register_full_scene_envs(
            task=task_files,
            add_background=args_cli.add_background,
            force_light=args_cli.force_light,
            action_mode=args_cli.mode,
            decimation=max(1, int(args_cli.teleop_decimation)),
        )
        return get_envs() if args_cli.task is None else get_envs(task=args_cli.task)
    if args_cli.task:
        return get_envs(task=args_cli.task)
    if args_cli.tag:
        return get_envs(tag=args_cli.tag)
    return get_envs()


def _video_fps(env_cfg) -> float:
    if args_cli.fps > 0:
        return args_cli.fps
    try:
        return 1.0 / (env_cfg.sim.render_interval * env_cfg.sim.dt)
    except Exception:
        return 30.0


def _replay_task(task_env: str, hdf5_path: str, actions: np.ndarray, output_dir: str):
    set_output_dir(output_dir)
    env, env_cfg = create_env(
        task_env,
        device=args_cli.device,
        num_envs=args_cli.num_envs,
        use_fabric=True,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_mode,
        defer_success_termination=True,
    )
    writer = None
    frames_written = 0
    video_path = args_cli.output_video
    if video_path is None:
        video_path = os.path.join(output_dir, f"demo_{args_cli.episode}_{args_cli.video_view}.mp4")

    try:
        expected_dim = env.action_manager.total_action_dim
        if actions.shape[1] != expected_dim:
            raise ValueError(
                f"Action dim mismatch: HDF5 has {actions.shape[1]}, env expects {expected_dim}. "
                "Use the same --task-file, --mode, and --teleop-decimation settings as collection."
            )

        os.makedirs(os.path.dirname(os.path.abspath(video_path)), exist_ok=True)
        fps = _video_fps(env_cfg)
        writer = VideoWriter(video_path, fps=fps)
        total_steps = len(actions) if args_cli.max_steps <= 0 else min(len(actions), args_cli.max_steps)
        print(f"[Lift2Replay] Task: {task_env}")
        print(f"[Lift2Replay] HDF5: {hdf5_path}")
        print(f"[Lift2Replay] Demo: demo_{args_cli.episode}, actions={actions.shape}, replay_steps={total_steps}")
        print(f"[Lift2Replay] Video: {video_path} ({args_cli.video_view}, fps={fps:.2f})")

        obs, _ = env.reset()
        first_frame = _select_frame(obs, args_cli.video_view)
        if first_frame is not None:
            writer.write(first_frame)
            frames_written += 1

        for step_idx in range(total_steps):
            if not simulation_app.is_running():
                break
            action = torch.as_tensor(actions[step_idx], dtype=torch.float32, device=env.device)
            if action.ndim == 1:
                action = action.unsqueeze(0)
            if action.shape[0] == 1 and env.num_envs > 1:
                action = action.repeat(env.num_envs, 1)
            obs, _, _, _, _ = env.step(action)
            frame = _select_frame(obs, args_cli.video_view)
            if frame is not None:
                writer.write(frame)
                frames_written += 1
            if (step_idx + 1) % 100 == 0:
                print(f"[Lift2Replay] replayed {step_idx + 1}/{total_steps} steps")
    finally:
        if writer is not None:
            writer.release()
        try:
            end_episode(env)
        finally:
            env.close()
    if frames_written == 0:
        print(f"[Lift2Replay] WARNING: no frames were available for view '{args_cli.video_view}', no video was written.")
    else:
        print(f"[Lift2Replay] Done: {video_path} ({frames_written} frames)")


def main():
    hdf5_path = os.path.abspath(args_cli.hdf5)
    actions = _load_actions(hdf5_path, args_cli.episode)
    task_envs = _register_envs()
    if not task_envs:
        raise ValueError("No environments found. Use --task-file with the same Lift2 task used for collection.")
    if args_cli.output_video and len(task_envs) > 1:
        raise ValueError("--output-video can only be used when replaying one task env.")

    run_folder = args_cli.output_folder_name or get_timestamp()
    base_output_dir = os.path.join(PACKAGE_DIR, "output", "lift2_teleop_replay", run_folder)
    for task_env in task_envs:
        _replay_task(task_env, hdf5_path, actions, os.path.join(base_output_dir, task_env))
    simulation_app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Terminated with error: {exc}")
        traceback.print_exc()
        simulation_app.close()
        sys.exit(1)

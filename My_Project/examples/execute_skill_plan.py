# SPDX-License-Identifier: Apache-2.0

"""Execute a task-defined absolute-IK skill plan and save episode artifacts."""

import argparse
import os
import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import cv2  # Must import before isaaclab. Do not remove.
from isaaclab.app import AppLauncher


def _existing_task_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"task file does not exist: {value}")
    return str(path.resolve())


parser = argparse.ArgumentParser(description="Execute a task-defined scripted skill plan.")
parser.add_argument("--num-envs", type=int, default=1)
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task-file", nargs="+", type=_existing_task_file, required=True)
parser.add_argument("--hold-steps", type=int, default=60)
parser.add_argument("--arrive-hold-steps", type=int, default=15)
parser.add_argument("--position-tolerance", type=float, default=0.015)
parser.add_argument("--rotation-tolerance-deg", type=float, default=8.0)
parser.add_argument("--gripper-steps", type=int, default=15)
parser.add_argument("--base-linear-speed", type=float, default=3.0)
parser.add_argument("--base-angular-speed", type=float, default=3.0)
parser.add_argument("--allow-success-termination", action="store_true")
parser.add_argument("--show-target-frames", action="store_true")
parser.add_argument("--full-navigation-debug", action="store_true")
parser.add_argument("--video-mode", choices=("all", "viewport", "sensor", "none"), default="all")
parser.add_argument("--add-background", action="store_true")
parser.add_argument("--force-light", action="store_true")
parser.add_argument("--output-folder-name", default=None)
parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
parser.add_argument(
    "--tcp-offset",
    type=float,
    nargs=3,
    default=None,
    metavar=("X", "Y", "Z"),
    help="Flange-to-TCP translation in the flange frame.",
)

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa: E402
from robolab.constants import DEFAULT_OUTPUT_DIR, get_timestamp, set_output_dir  # noqa: E402
from robolab.core.environments.factory import get_envs  # noqa: E402
from robolab.core.environments.runtime import create_env, end_episode  # noqa: E402
from robolab.core.execution import ScriptedSkillOptions, run_scripted_skill_episode  # noqa: E402
from robolab.core.task.task_utils import load_task_from_file  # noqa: E402
from robolab.registrations.full_scene import register_full_scene_envs  # noqa: E402

robolab.constants.VERBOSE = False
robolab.constants.RECORD_IMAGE_DATA = False


def _register_tasks() -> list[str]:
    task_files = [str(Path(path).expanduser().resolve()) for path in args_cli.task_file]
    register_full_scene_envs(
        task=task_files,
        add_background=args_cli.add_background,
        force_light=args_cli.force_light,
        action_mode="absolute_ik",
    )
    requested = [load_task_from_file(path).__name__ for path in task_files]
    task_envs = get_envs(task=requested)
    if not task_envs:
        raise ValueError(f"No registered environments for tasks: {requested}")
    return task_envs


def _options() -> ScriptedSkillOptions:
    return ScriptedSkillOptions(
        save_videos=args_cli.video_mode != "none",
        video_mode=args_cli.video_mode,
        headless=args_cli.headless,
        hold_steps=args_cli.hold_steps,
        gripper_steps=args_cli.gripper_steps,
        arrive_hold_steps=args_cli.arrive_hold_steps,
        position_tolerance=args_cli.position_tolerance,
        rotation_tolerance_deg=args_cli.rotation_tolerance_deg,
        tcp_offset=tuple(args_cli.tcp_offset) if args_cli.tcp_offset is not None else None,
        base_linear_speed=args_cli.base_linear_speed,
        base_angular_speed=args_cli.base_angular_speed,
        show_target_frames=args_cli.show_target_frames,
        full_navigation_debug=args_cli.full_navigation_debug,
    )


def main() -> None:
    run_folder = args_cli.output_folder_name or get_timestamp()
    output_dir = os.path.join(DEFAULT_OUTPUT_DIR, "scripted_skill", run_folder)
    os.makedirs(output_dir, exist_ok=True)
    options = _options()

    for task_env in _register_tasks():
        scene_output_dir = os.path.join(output_dir, task_env)
        set_output_dir(scene_output_dir)
        env, env_cfg = create_env(
            task_env,
            device=args_cli.device,
            num_envs=args_cli.num_envs,
            use_fabric=True,
            renderer=args_cli.renderer,
            rendering_mode=args_cli.rendering_type,
            defer_success_termination=not args_cli.allow_success_termination,
        )
        try:
            print(f"Running {task_env}: {env_cfg.instruction!r}")
            run_scripted_skill_episode(env, env_cfg, options=options)
            end_episode(env)
        finally:
            env.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Terminated with error: {error}")
        traceback.print_exc()
        sys.exit(1)
    finally:
        simulation_app.close()

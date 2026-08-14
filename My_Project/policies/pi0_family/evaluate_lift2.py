# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Evaluate a pi0-family backend on Lift2 full-scene task files."""

import argparse
import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import cv2  # noqa: F401 -- must import this before isaaclab. Do not remove
from isaaclab.app import AppLauncher

PI0_VARIANTS = [
    "pi0",
    "pi0_fast",
    "pi05",
    "paligemma",
    "paligemma_fast",
    "pi0_aloha_tupperware",
]


def _existing_task_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"task file does not exist: {value}")
    return str(path.resolve())


parser = argparse.ArgumentParser(description="Evaluate a Pi0-family backend on Lift2 full-scene task files.")
parser.add_argument("--policy", choices=PI0_VARIANTS, default="pi05",
                    help=("Which Pi0-family variant to evaluate (default: pi05). "
                          "pi0_aloha_tupperware selects the dual-arm ALOHA adapter."))
parser.add_argument("--remote-host", type=str, default="localhost",
                    help="Remote host for policy server (default: localhost).")
parser.add_argument("--remote-port", type=int, default=8000,
                    help="Remote port for policy server (default: 8000).")
parser.add_argument("--remote-uri", type=str, default=None,
                    help=("Full WebSocket URI for policy server, e.g. wss://host.lepton.run. "
                          "Overrides --remote-host and --remote-port when set."))
parser.add_argument("--open-loop-horizon", type=int, default=None,
                    help=("Number of actions to execute from each predicted chunk before "
                          "requesting a new one. If omitted, the adapter uses its per-variant "
                          "default. The ALOHA adapter defaults to 15 after 50-to-15 Hz resampling."))
parser.add_argument("--enable-verbose", action="store_true",
                    help="Verbose output (default: False).")
parser.add_argument("--enable-debug", action="store_true",
                    help="Debug output (default: False).")
parser.add_argument("--record-image-data", action="store_true",
                    help="Enable proprio image data recording (default: False).")
parser.add_argument("--add-background", action="store_true",
                    help="Add the default dome background during full-scene registration.")
parser.add_argument("--force-light", action="store_true",
                    help="Force a sphere light even if the scene already contains lights.")
parser.add_argument("--registration-decimation", type=int, default=8,
                    help="Decimation used when registering the Lift2 full-scene envs (default: 8).")

from robolab.eval.runner import add_common_eval_args, run_evaluation  # noqa: E402

add_common_eval_args(parser)
AppLauncher.add_app_launcher_args(parser)
parser.add_argument("--task-file", nargs="+", type=_existing_task_file, required=True,
                    help="Full-scene Lift2 task file(s) to register directly.")

args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app

import robolab.constants  # noqa: E402
from robolab.core.task.task_utils import load_task_from_file  # noqa: E402
from robolab.registrations.full_scene import register_full_scene_envs  # noqa: E402

from policies.pi0_family.aloha_adapter import Pi0AlohaLift2Agent  # noqa: E402
from policies.pi0_family.droid_adapter import Pi0DroidLift2Agent  # noqa: E402

robolab.constants.ENABLE_SUBTASK_PROGRESS_CHECKING = args_cli.enable_subtask
robolab.constants.RECORD_IMAGE_DATA = args_cli.record_image_data
robolab.constants.VERBOSE = args_cli.enable_verbose
robolab.constants.DEBUG = args_cli.enable_debug


def _normalize_task_files(task_files: list[str]) -> list[str]:
    return [str(Path(task_file).expanduser().resolve()) for task_file in task_files]


def _register_envs() -> None:
    task_files = _normalize_task_files(args_cli.task_file)
    register_full_scene_envs(
        task=task_files,
        add_background=args_cli.add_background,
        force_light=args_cli.force_light,
        action_mode="joint_position",
        decimation=args_cli.registration_decimation,
    )

    if args_cli.task is None:
        args_cli.task = [load_task_from_file(task_file).__name__ for task_file in task_files]


def make_agent(args: argparse.Namespace) -> Pi0DroidLift2Agent | Pi0AlohaLift2Agent:
    if args.policy == "pi0_aloha_tupperware":
        kwargs = dict(
            remote_host=args.remote_host,
            remote_port=args.remote_port,
            remote_uri=args.remote_uri,
            open_loop_horizon=args.open_loop_horizon,
        )
        return Pi0AlohaLift2Agent(**{k: v for k, v in kwargs.items() if v is not None})

    kwargs = dict(
        remote_host=args.remote_host,
        remote_port=args.remote_port,
        remote_uri=args.remote_uri,
        open_loop_horizon=args.open_loop_horizon,
        policy_variant=args.policy,
    )
    return Pi0DroidLift2Agent(**{k: v for k, v in kwargs.items() if v is not None})


def main() -> None:
    _register_envs()
    run_evaluation(args_cli, policy=f"{args_cli.policy}_lift2", agent_factory=make_agent)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\033[96m[RoboLab] Terminated with error: {e}\033[0m")
        traceback.print_exc()
        sys.exit(1)
    finally:
        simulation_app.close()

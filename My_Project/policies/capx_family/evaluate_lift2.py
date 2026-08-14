#!/usr/bin/env python3
"""Run the native CaP-X trial loop on a RoboLab Lift2 task file."""

from __future__ import annotations

import argparse
import os
import sys
import traceback
import types
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
CAPX_ROOT = PROJECT_ROOT / "policies" / "cap-x"
for path in (PROJECT_ROOT, CAPX_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def _install_minimal_capx_packages() -> None:
    """Avoid importing simulator/API families that this Lift2 adapter never uses.

    CaP-X eagerly imports every built-in simulator from ``capx.envs`` and every
    built-in robot API from ``capx.integrations``.  That is useful for its native
    benchmark launcher, but it also pulls Robosuite, LIBERO, local PyRoKi/JAX,
    and real-Franka visualization dependencies into the Isaac/RoboLab process.
    This launcher registers its simulator and sole API explicitly, so namespace
    packages are sufficient and keep the RoboLab environment dependency-minimal.
    """

    package_paths = {
        "capx.envs.simulators": CAPX_ROOT / "capx" / "envs" / "simulators",
        "capx.integrations": CAPX_ROOT / "capx" / "integrations",
    }
    for package_name, package_path in package_paths.items():
        if package_name in sys.modules:
            continue
        package = types.ModuleType(package_name)
        package.__package__ = package_name
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package


_install_minimal_capx_packages()


def _existing_file(value: str) -> str:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file does not exist: {value}")
    return str(path.resolve())


parser = argparse.ArgumentParser(description="Evaluate CaP-X on one RoboLab Lift2 task.")
parser.add_argument("--task-file", type=_existing_file, required=True)
parser.add_argument(
    "--config-path",
    type=_existing_file,
    default=str(Path(__file__).with_name("lift2_capx.yaml")),
)
parser.add_argument("--model", default="google/gemini-3.1-pro-preview")
parser.add_argument("--server-url", default="http://127.0.0.1:8110/chat/completions")
parser.add_argument("--api-key", default=None)
parser.add_argument("--temperature", type=float, default=1.0)
parser.add_argument("--max-tokens", type=int, default=20480)
parser.add_argument("--reasoning-effort", default="medium")
parser.add_argument("--total-trials", type=int, default=None)
parser.add_argument("--output-dir", default=None)
parser.add_argument("--instruction-type", default="default")
parser.add_argument("--registration-decimation", type=int, default=8)
parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
parser.add_argument("--debug", action="store_true")

# Importing and launching Isaac must precede the RoboLab and CaP-X runtime imports.
import cv2  # noqa: E402, F401
from isaaclab.app import AppLauncher  # noqa: E402

AppLauncher.add_app_launcher_args(parser)
args_cli, unknown_args = parser.parse_known_args()
if unknown_args:
    parser.error("Unrecognized arguments: " + " ".join(unknown_args))
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app


def _resolve_instruction(task_class: type, variant: str) -> str:
    instruction = getattr(task_class, "instruction", "Complete the task.")
    if isinstance(instruction, dict):
        if variant not in instruction:
            available = ", ".join(sorted(instruction))
            raise KeyError(f"Instruction variant {variant!r} not found; available: {available}")
        instruction = instruction[variant]
    return str(instruction)

def _register_model_capabilities(model: str) -> None:
    """Map provider-local model aliases to CaP-X capability lists.

    RightCode requires the outbound model name ``gpt-5.4``, while CaP-X
    registers the same model as ``openai/gpt-5.4``. Keep the outbound name
    unchanged, but let CaP-X know that this alias supports visual input.
    """

    from capx.llm.client import VLM_MODELS

    if model in VLM_MODELS:
        return

    canonical_model = f"openai/{model}"
    if canonical_model in VLM_MODELS:
        VLM_MODELS.append(model)
        print(
            f"[RoboLab/CaP-X] Registered VLM alias: "
            f"{model!r} -> {canonical_model!r}"
        )

def main() -> None:
    # Must happen before capx.envs.trial imports VLM_MODELS.
    _register_model_capabilities(args_cli.model)
    
    from capx.envs.launch import LaunchArgs, main as run_capx

    from policies.capx_family.bridge import configure_bridge, register_lift2_capx_api
    from robolab.core.task.task_utils import load_task_from_file
    from robolab.registrations.full_scene import register_full_scene_envs

    task_file = str(Path(args_cli.task_file).resolve())
    task_class = load_task_from_file(task_file)
    generated = register_full_scene_envs(
        task=task_file,
        action_mode="absolute_ik",
        decimation=args_cli.registration_decimation,
    )
    env_cfg_type = generated[Path(task_file).stem]

    configure_bridge(
        env_cfg_type,
        device=args_cli.device,
        instruction_type=args_cli.instruction_type,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_type,
    )
    register_lift2_capx_api()

    os.environ["CAPX_TASK_INSTRUCTION"] = _resolve_instruction(task_class, args_cli.instruction_type)
    if args_cli.output_dir:
        os.environ["CAPX_OUTPUT_DIR"] = str(Path(args_cli.output_dir).expanduser().resolve())
    else:
        os.environ.setdefault(
            "CAPX_OUTPUT_DIR",
            str(PROJECT_ROOT / "outputs" / f"capx_{Path(task_file).stem}"),
        )

    capx_args = LaunchArgs(
        config_path=args_cli.config_path,
        server_url=args_cli.server_url,
        model=args_cli.model,
        temperature=args_cli.temperature,
        max_tokens=args_cli.max_tokens,
        reasoning_effort=args_cli.reasoning_effort,
        api_key=args_cli.api_key,
        total_trials=args_cli.total_trials,
        num_workers=1,
        output_dir=args_cli.output_dir,
        debug=args_cli.debug,
    )
    run_capx(capx_args)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\033[96m[RoboLab/CaP-X] Terminated with error: {error}\033[0m")
        traceback.print_exc()
        raise
    finally:
        simulation_app.close()

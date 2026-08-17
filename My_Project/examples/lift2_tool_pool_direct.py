"""Run the project-owned Lift2 Tool Pool without an agent framework."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _existing_task_file(value: str) -> str:
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"task file does not exist: {value}")
    return str(path)


parser = argparse.ArgumentParser(
    description="Call the Lift2 Tool Pool directly in one RoboLab task."
)
parser.add_argument("--task-file", type=_existing_task_file)
parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "outputs/direct_tools"))
parser.add_argument(
    "--service-config",
    default=str(PROJECT_ROOT / "configs/agent_tools/services.yaml"),
)
parser.add_argument("--instruction-type", default="default")
parser.add_argument("--registration-decimation", type=int, default=8)
parser.add_argument(
    "--all-tools",
    action="store_true",
    help="Bind all project Lift2 tools instead of the task allowlist.",
)
parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
parser.add_argument(
    "--rendering-type", choices=("performance", "balanced", "quality"), default=None
)

import cv2  # noqa: E402, F401 -- import before Isaac Lab
from isaaclab.app import AppLauncher  # noqa: E402


AppLauncher.add_app_launcher_args(parser)
args_cli = parser.parse_args()
if args_cli.task_file is None:
    parser.error("--task-file is required")
args_cli.enable_cameras = True

app_launcher = AppLauncher(args_cli)
simulation_app = app_launcher.app


def run_tools(tools) -> None:
    """Example composition point; ``tools`` contains only task-allowed APIs."""

    rgb, depth = tools["get_env_observation"]()
    print(f"get_env_observation: rgb={rgb.shape}/{rgb.dtype}, depth={depth.shape}/{depth.dtype}")
    print("available tools:", ", ".join(tools))


def main() -> None:
    import robolab.constants as robolab_constants
    from robolab.agent_tools import create_default_registry
    from robolab.agent_tools.adapters import PythonFunctionAdapter
    from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
    from robolab.core.task.task_utils import load_task_from_file
    from robolab.eval.tool_session import Lift2ToolSession
    from robolab.registrations.full_scene import register_full_scene_envs

    output_dir = Path(args_cli.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    os.environ["LYT_OUTPUT_DIR"] = str(output_dir)
    robolab_constants.set_output_dir(str(output_dir))

    task_file = str(Path(args_cli.task_file).resolve())
    task_class = load_task_from_file(task_file)
    tool_ids = (
        tuple(sorted(create_default_registry().ids))
        if args_cli.all_tools
        else tuple(task_class.agent_tools)
    )
    generated = register_full_scene_envs(
        task=task_file,
        action_mode="joint_position",
        decimation=args_cli.registration_decimation,
    )
    configure_lift2_runtime(
        generated[Path(task_file).stem],
        device=args_cli.device,
        instruction_type=args_cli.instruction_type,
        renderer=args_cli.renderer,
        rendering_mode=args_cli.rendering_type,
    )

    backend = IsaacLift2Runtime()
    session = None
    try:
        session = Lift2ToolSession.create(
            backend,
            tool_ids,
            output_dir=output_dir,
            service_config=args_cli.service_config,
            device=args_cli.device,
        )
        backend.set_termination_callback(session.mark_terminated)
        backend.reset()
        session.begin_episode()
        adapter = PythonFunctionAdapter(session.bound_tools)
        run_tools(adapter.functions())
    finally:
        if session is not None:
            session.close()
        backend.close()


if __name__ == "__main__":
    try:
        main()
    finally:
        simulation_app.close()

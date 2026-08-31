"""Run ASPIRE's native trial loop with RoboLab's evaluation tool session.

The launcher is intentionally a separate entry point from ``capx_family``.
It registers only ``Lift2ToolPoolApi`` and delegates trial accounting,
timeouts, videos, and summaries to ``aspire.sim.cap.envs.launch``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# ``aspire`` is the package directory under ``policies/ASPIRE``; Python must
# receive its parent, not ``aspire/sim`` itself.
ASPIRE_ROOT = PROJECT_ROOT / "policies" / "ASPIRE"
for p in (PROJECT_ROOT, ASPIRE_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate ASPIRE on RoboLab.")
    parser.add_argument(
        "--config-path", type=Path,
        default=Path(__file__).with_name("aspire_lift2.yaml"),
        help="ASPIRE runner config (defaults to the family-wide Lift2 config).",
    )
    parser.add_argument("--task-file", type=Path, default=None,
                        help="Optional RoboLab task file; validates its agent_tools allow-list.")
    parser.add_argument("--model", default="google/gemini-3.1-pro-preview")
    parser.add_argument("--server-url", default="http://127.0.0.1:8110/chat/completions")
    parser.add_argument("--api-key", default=None)
    parser.add_argument("--service-config", type=Path,
                        default=PROJECT_ROOT / "configs/agent_tools/services.yaml")
    parser.add_argument("--total-trials", type=int, default=None)
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--max-tokens", type=int, default=20480)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--reasoning-effort", default="medium")
    parser.add_argument("--skill-library-path", default=None)
    parser.add_argument("--evolve-skill-library", action="store_true",
                        help="Extract functions from successful trials into a persistent library.")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--replay-code", type=Path, default=None,
        help="Execute a frozen Python program instead of querying the model (Stage 2/replay).",
    )
    parser.add_argument(
        "--prompt-context-file", type=Path, default=None,
        help="Optional coordinator context appended to the agent prompt.",
    )
    parser.add_argument("--instruction-type", choices=("default", "vague", "specific"), default="default")
    parser.add_argument("--registration-decimation", type=int, default=8)
    parser.add_argument("--renderer", choices=("realtime", "pathtracing"), default="realtime")
    parser.add_argument("--rendering-type", choices=("performance", "balanced", "quality"), default=None)
    parser.add_argument(
        "--evaluation-mode", choices=("fast", "diagnostic", "full"), default="fast",
        help="Recording profile; does not change agent observations or tool APIs.",
    )
    # Keep Isaac flags on the ASPIRE entry point so the RoboLab backend uses
    # the same launcher contract as cap-x.
    import cv2  # noqa: F401 -- Isaac camera extensions expect cv2 loaded first
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(parser)
    return parser


def _prepare_config(
    args: argparse.Namespace,
    tool_ids: tuple[str, ...] | None,
    output_root: Path | None = None,
) -> Path:
    """Create a run-local config, preserving the source YAML untouched."""
    from omegaconf import OmegaConf

    cfg = OmegaConf.load(args.config_path)
    if tool_ids is not None:
        cfg.env.cfg.apis = ["Lift2ToolPoolApi"]
    if args.total_trials is not None:
        cfg.trials = args.total_trials
    if args.output_dir is not None:
        cfg.output_dir = args.output_dir
    if args.evolve_skill_library or args.skill_library_path:
        cfg.evolve_skill_library = bool(args.evolve_skill_library)
        if args.skill_library_path:
            cfg.skill_library_path = args.skill_library_path
    # Retrieval is explicit: a campaign passes the frozen snapshot path and
    # the prompt receives only skills promoted in that snapshot.  This keeps
    # the ASPIRE trial runner reusable while making library visibility
    # auditable in the generated task config.
    if args.skill_library_path:
        try:
            from aspire.sim.cap.skills import SkillLibrary
            skill_lib = SkillLibrary(path=args.skill_library_path)
            # Recompute promotion from occurrence counts before formatting the
            # prompt.  A snapshot loaded by a later task must expose skills
            # that crossed the admission threshold in a previous task.
            skill_lib.get_promoted_skills()
            skill_docs = skill_lib.get_skill_docs()
            existing = str(cfg.env.cfg.prompt or "")
            cfg.env.cfg.prompt = f"{existing.rstrip()}\n\n{skill_docs}"
        except Exception as exc:
            print(f"[ASPIRE] Warning: unable to load skill snapshot: {exc}", flush=True)
    if args.replay_code is not None:
        if not args.replay_code.is_file():
            raise FileNotFoundError(args.replay_code)
        # A frozen replay must not ask the model for a regeneration.  The
        # replay program itself is still executed by ASPIRE's native trial
        # recorder, so traces and videos use the same path as normal trials.
        cfg.use_oracle_code = True
        cfg.env.cfg.oracle_code = args.replay_code.read_text(encoding="utf-8")
        cfg.env.cfg.multi_turn_prompt = None
    if args.prompt_context_file is not None:
        if not args.prompt_context_file.is_file():
            raise FileNotFoundError(args.prompt_context_file)
        context = args.prompt_context_file.read_text(encoding="utf-8")
        cfg.env.cfg.prompt = f"{str(cfg.env.cfg.prompt or '').rstrip()}\n\n# Coordinator context\n{context}"
    # All RoboLab trials retain the complete camera stream, including fast
    # mode.  ``evaluation_mode`` controls auxiliary diagnostics/profile data;
    # disabling capture here would make ASPIRE videos empty unlike CaP-X.
    cfg.record_video = True
    out = Path(output_root or args.output_dir or cfg.get("output_dir") or "./outputs/aspire")
    out.mkdir(parents=True, exist_ok=True)
    generated = out / "aspire_task_config.yaml"
    OmegaConf.save(cfg, generated, resolve=False)
    return generated


def _safe_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-") or "unnamed"


def _resolve_output_dirs(args: argparse.Namespace) -> tuple[Path, Path]:
    """Match ASPIRE native runner's model insertion while giving RoboLab the final path."""
    if args.output_dir:
        base = Path(args.output_dir).expanduser().resolve()
    else:
        task_stem = _safe_component(Path(args.task_file).stem if args.task_file else "lift2")
        base = (
            PROJECT_ROOT
            / "outputs"
            / f"aspire_{task_stem}"
            / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        ).resolve()
    model = _safe_component(args.model)
    final = (base.parent / model / base.name).resolve()
    return base, final


def _resolve_instruction(task_class: type, variant: str) -> str:
    instruction = getattr(task_class, "instruction", "Complete the task.")
    if isinstance(instruction, dict):
        if variant not in instruction:
            available = ", ".join(sorted(instruction))
            raise KeyError(f"Instruction variant {variant!r} not found; available: {available}")
        instruction = instruction[variant]
    return str(instruction)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    # ASPIRE RoboLab evaluations are batch jobs, matching cap-x's default
    # launcher contract. Keep IsaacSim headless even when the wrapper omits
    # the flag; cameras still render for observations and video capture.
    args.headless = True
    if not args.config_path.is_file():
        raise FileNotFoundError(args.config_path)

    tool_ids = None
    if args.task_file is not None:
        from robolab.agent_tools import create_default_registry, read_literal_agent_tools, resolve_tool_selection
        from .tool_profile import ASPIRE_LIFT2_PROFILE
        tool_ids = resolve_tool_selection(
            read_literal_agent_tools(args.task_file), ASPIRE_LIFT2_PROFILE,
            create_default_registry(),
        )

    # Isaac must be launched before constructing the RoboLab low-level env.
    args.enable_cameras = True
    from isaaclab.app import AppLauncher
    app_launcher = AppLauncher(args)
    simulation_app = app_launcher.app

    base_output_dir, run_output_dir = _resolve_output_dirs(args)
    run_output_dir.mkdir(parents=True, exist_ok=True)
    print(f"[ASPIRE] Base output directory: {base_output_dir}", flush=True)
    print(f"[ASPIRE] Final output directory: {run_output_dir}", flush=True)
    # Keep project-owned traces and ASPIRE artifacts in one model-scoped root.
    os.environ["LYT_OUTPUT_DIR"] = str(run_output_dir)
    os.environ["LYT_EVALUATION_MODE"] = args.evaluation_mode
    try:
        import robolab.constants as robolab_constants
        robolab_constants.set_output_dir(str(run_output_dir))
    except Exception as exc:
        print(f"[ASPIRE] Warning: unable to set RoboLab output directory: {exc}")
    profile = {
        "evaluation_mode": args.evaluation_mode,
        "agent_observation_cameras": ["head_camera", "left_wrist_camera", "right_wrist_camera"],
        "recorded_video_cameras": ["head_camera", "left_wrist_camera", "right_wrist_camera",
                                    *(["over_shoulder_left_camera"] if args.evaluation_mode == "full" else [])],
        "tool_trace_level": args.evaluation_mode,
        "debug_artifacts": args.evaluation_mode in {"diagnostic", "full"},
        "third_person_video": args.evaluation_mode == "full",
    }
    (run_output_dir / "evaluation_profile.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")

    from aspire.sim.cap.integrations.base_api import register_api
    from aspire.sim.cap.envs.base import register_env
    from .tool_adapter import Lift2ToolPoolApi
    from aspire.sim.cap.envs.launch import LaunchArgs, main as aspire_main
    from robolab.core.runtime import configure_lift2_runtime
    from robolab.registrations.full_scene import register_full_scene_envs
    from robolab.core.task.task_utils import load_task_from_file

    register_api("Lift2ToolPoolApi", Lift2ToolPoolApi)
    if args.task_file is not None:
        generated = register_full_scene_envs(
            task=str(args.task_file), action_mode="joint_position",
            decimation=args.registration_decimation,
        )
        env_cfg_type = generated[args.task_file.stem]
        configure_lift2_runtime(
            env_cfg_type, device=args.device,
            instruction_type=args.instruction_type, renderer=args.renderer,
            rendering_mode=args.rendering_type, evaluation_mode=args.evaluation_mode,
        )
        from .bridge import configure_tool_session
        configure_tool_session(
            tool_ids,
            service_config=str(args.service_config),
            output_dir=str(run_output_dir),
            device=args.device,
            evaluation_mode=args.evaluation_mode,
        )
        from .bridge import RoboLabLift2Env
        register_env("robolab_lift2", RoboLabLift2Env)
        task_class = load_task_from_file(str(args.task_file))
    else:
        task_class = None
    # Keep the generated config alongside the final model-scoped artifacts,
    # matching CaP-X's task config placement.  Its internal output_dir remains
    # the pre-insertion base so ASPIRE's native runner resolves it once.
    config_path = _prepare_config(args, tool_ids, run_output_dir)
    if task_class is not None:
        from omegaconf import OmegaConf
        cfg = OmegaConf.load(config_path)
        base_prompt = str(cfg.env.cfg.prompt or "")
        instruction = _resolve_instruction(task_class, args.instruction_type)
        cfg.task_name = task_class.__name__
        cfg.output_dir = str(base_output_dir)
        cfg.env.cfg.prompt = f"{base_prompt.rstrip()}\nGoal: {instruction}"
        OmegaConf.save(cfg, config_path, resolve=False)
    os.environ["ASPIRE_ROBOLAB_TOOL_IDS"] = ",".join(tool_ids or ())
    try:
        aspire_main(LaunchArgs(
        config_path=str(config_path), model=args.model, server_url=args.server_url,
        api_key=args.api_key, total_trials=args.total_trials, output_dir=str(base_output_dir),
        max_tokens=args.max_tokens, temperature=args.temperature,
        reasoning_effort=args.reasoning_effort, debug=args.debug,
        replay_code=str(args.replay_code) if args.replay_code is not None else None,
        # RoboLab evaluations always retain the complete trial camera stream.
        # Do not rely on a YAML default that can be overridden by ASPIRE's
        # native CLI merge.
        record_video=True,
        ))
    finally:
        simulation_app.close()


if __name__ == "__main__":
    main()

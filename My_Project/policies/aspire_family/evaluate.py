"""Run ASPIRE's native trial loop with RoboLab's evaluation tool session.

The launcher is intentionally a separate entry point from ``capx_family``.
It registers only ``Lift2ToolPoolApi`` and delegates trial accounting,
timeouts, videos, and summaries to ``aspire.sim.cap.envs.launch``.
"""
from __future__ import annotations

import os

# This module may be invoked directly, bypassing scripts/evaluate.py.  Set the
# non-interactive Isaac contract before AppLauncher/Isaac imports occur.
os.environ["OMNI_KIT_ACCEPT_EULA"] = "YES"
os.environ["ACCEPT_EULA"] = "Y"
os.environ["PRIVACY_CONSENT"] = "Y"

import argparse
import json
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# ``aspire`` is the package directory under ``policies/ASPIRE``; Python must
# receive its parent, not ``aspire/sim`` itself.
ASPIRE_ROOT = PROJECT_ROOT / "policies" / "ASPIRE"
for p in (PROJECT_ROOT, ASPIRE_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from robolab.benchmark.aspire_protocol import ASPIRE_PROTOCOL_CHOICES


_APP_LAUNCHER_FIELDS = (
    "headless", "livestream", "enable_cameras", "xr", "device", "cpu",
    "verbose", "info", "experience", "rendering_mode", "kit_args",
    "anim_recording_enabled", "anim_recording_start_time",
    "anim_recording_stop_time",
)


def _app_launcher_namespace(args: argparse.Namespace) -> argparse.Namespace:
    """Copy only public parser fields understood by Isaac Lab's launcher.

    ``device_explicit`` is an AppLauncher-internal dictionary key, not an
    argparse option in Isaac Lab 2.2 / Isaac Sim 5.0.  Requiring it on the
    evaluator namespace makes every native frozen replay fail before Kit is
    started.
    """
    launcher = argparse.Namespace(
        **{
            key: getattr(args, key)
            for key in _APP_LAUNCHER_FIELDS
            if hasattr(args, key)
        }
    )
    # Kit's path-stat cache retains FileNotFoundError tracebacks from imports,
    # including completed planner construction frames and their CUDA tensors.
    # Resident replays need those objects to die when a scene is closed.
    from robolab.eval.runtime_setup import evaluation_kit_args
    launcher.kit_args = evaluation_kit_args(getattr(launcher, 'kit_args', ''))
    return launcher


def build_parser(*, result_architecture: str = 'aspire') -> argparse.ArgumentParser:
    if result_architecture not in {'aspire', 'ours'}:
        raise ValueError('unsupported result architecture')
    protocols = ASPIRE_PROTOCOL_CHOICES
    if result_architecture == 'ours':
        from policies.ours.config import PROTOCOLS
        protocols = PROTOCOLS
    parser = argparse.ArgumentParser(description="Evaluate ASPIRE on RoboLab.")
    parser.set_defaults(result_architecture=result_architecture)
    parser.add_argument(
        "--config-path", type=Path,
        default=(
            ASPIRE_ROOT
            / "aspire/sim/env_configs/lift2/lift2_agent.yaml"
        ),
        help="ASPIRE runner config (defaults to the vendored Lift2 suite config).",
    )
    parser.add_argument(
        "--task-file",
        type=Path,
        required=True,
        help="RoboLab task file supplying the Lift2 scene and agent_tools allow-list.",
    )
    parser.add_argument("--model", default="google/gemini-3.1-pro-preview")
    parser.add_argument("--server-url", default="http://127.0.0.1:8110/chat/completions")
    parser.add_argument("--api-key", default=None)
    # The coordinator exports ASPIRE_SERVICE_CONFIG after resolving the
    # campaign's .env.  Honour that value so an omitted CLI flag cannot
    # silently fall back to the legacy localhost/managed configuration.
    parser.add_argument(
        "--service-config",
        type=Path,
        default=Path(
            os.environ.get(
                "ASPIRE_SERVICE_CONFIG",
                str(PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"),
            )
        ),
    )
    parser.add_argument(
        "--seed-file", type=Path, default=None,
        help="Project benchmark seed manifest used by the Lift2 reset hook.",
    )
    parser.add_argument("--total-trials", type=int, default=None)
    parser.add_argument(
        "--instance-ids",
        type=int,
        nargs="+",
        default=None,
        help=(
            "Ordered Lift2 instance IDs. ASPIRE trial N resets instance_ids[N-1]; "
            "the list length determines trials unless --total-trials is given."
        ),
    )
    parser.add_argument("--output-dir", default=None)
    parser.add_argument(
        "--protocol",
        choices=protocols,
        default="aspire_native" if result_architecture == 'aspire' else 'ours_heldout',
        help="Architecture protocol label used to isolate structured results.",
    )
    parser.add_argument("--max-tokens", type=int, default=20480)
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--reasoning-effort", default="low")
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
    video_group = parser.add_mutually_exclusive_group()
    video_group.add_argument(
        "--record-video", dest="record_video", action="store_true",
        help="Persist the active camera streams for this run.",
    )
    video_group.add_argument(
        "--no-record-video", dest="record_video", action="store_false",
        help="Run without writing video files (camera observations remain available).",
    )
    parser.set_defaults(record_video=False)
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
    if cfg.env.cfg.prompt is None:
        from robolab.eval.lift2_prompt import ASPIRE_CODE_PROMPT
        cfg.env.cfg.prompt = ASPIRE_CODE_PROMPT
    if tool_ids is None:
        raise ValueError("ASPIRE Lift2 requires a task-selected tool allow-list")
    # Alternate configs may change native ASPIRE feature flags, but the formal
    # benchmark suite, low-level environment, and generated-code API boundary
    # are fixed to Lift2 and the project Tool API.
    cfg.env._target_ = "aspire.sim.cap.envs.tasks.lift2.lift2_behavior.Lift2CodeEnv"
    cfg.env.cfg._target_ = "aspire.sim.cap.envs.tasks.base.CodeExecEnvConfig"
    cfg.env.cfg.low_level = "robolab_lift2"
    cfg.env.cfg.privileged = False
    cfg.env.cfg.expose_backend_globals = False
    cfg.env.cfg.apis = ["Lift2ToolPoolApi"]
    if "api_servers" in cfg:
        del cfg["api_servers"]
    if args.instance_ids is not None:
        if args.total_trials is not None and args.total_trials != len(args.instance_ids):
            raise ValueError(
                "--total-trials must equal the number of --instance-ids "
                f"({args.total_trials} != {len(args.instance_ids)})"
            )
        cfg.trials = len(args.instance_ids)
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
    # The runtime selects camera observations from ``evaluation_mode``.  Video
    # persistence is a separate explicit switch so fast scoring can retain
    # observations without writing media artifacts.
    cfg.record_video = bool(getattr(args, "record_video", False))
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
        from robolab.benchmark.storage import OUTPUT_ROOT
        base = (
            OUTPUT_ROOT
            / f"{getattr(args, 'result_architecture', 'aspire')}_{task_stem}"
            / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        ).resolve()
    # Match aspire.sim.cap.envs.runner._setup_output_dir(), which rewrites the
    # model namespace to "oracle" whenever native oracle-code replay is used.
    model = "oracle" if args.replay_code is not None else _safe_component(args.model)
    final = (base.parent / model / base.name).resolve()
    return base, final


def _kit_log_path(args: argparse.Namespace) -> Path:
    """Keep each process's native log beside, outside, public trial evidence."""
    base, run = _resolve_output_dirs(args)
    # Resolve timestamp-based default output only once, before slow Kit startup.
    args.output_dir = base
    run.parent.mkdir(parents=True, exist_ok=True)
    return run.parent / f"isaac-kit-{os.getpid()}.log"


def _resolve_instruction(task_class: type, variant: str) -> str:
    instruction = getattr(task_class, "instruction", "Complete the task.")
    if isinstance(instruction, dict):
        if variant not in instruction:
            available = ", ".join(sorted(instruction))
            raise KeyError(f"Instruction variant {variant!r} not found; available: {available}")
        instruction = instruction[variant]
    return str(instruction)


def _git_state() -> tuple[str, bool]:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=PROJECT_ROOT,
            stderr=subprocess.STDOUT,
            text=True,
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"],
                cwd=PROJECT_ROOT,
                stderr=subprocess.STDOUT,
                text=True,
            ).strip()
        )
        return commit, dirty
    except (FileNotFoundError, subprocess.CalledProcessError):
        return "unknown", False


def _artifact_entry(path: Path) -> dict[str, Any] | None:
    from robolab.eval.benchmark_results import file_sha256

    if not path.is_file():
        return None
    return {"path": str(path.resolve()), "sha256": file_sha256(path)}


def _write_benchmark_results(
    *,
    args: argparse.Namespace,
    task_name: str,
    run_output_dir: Path,
    generated_config: Path,
    elapsed_time_s: float,
    run_error: BaseException | None,
) -> Path:
    """Write one architecture/protocol-scoped ASPIRE result document."""

    from robolab.eval.benchmark_results import (
        file_sha256,
        load_instance_map,
        parse_native_trial_artifacts,
        single_task_document,
    )

    instance_map_path = run_output_dir / "instance_map.json"
    instance_map: dict[int, int] = {}
    if instance_map_path.is_file():
        instance_map = load_instance_map(instance_map_path)
    elif args.instance_ids is not None:
        instance_map = {
            trial: int(instance_id)
            for trial, instance_id in enumerate(args.instance_ids, start=1)
        }

    trials = parse_native_trial_artifacts(
        run_output_dir,
        instance_map=instance_map,
    )
    if {'combo_skill_tasks', 'frozen_tasks'}.intersection(args.task_file.parts) and trials:
        from robolab.tasks.combo_skill_tasks.progress_recording import progress_fractions
        progress_path = run_output_dir / 'subtask_progress.json'
        if not progress_path.is_file():
            raise RuntimeError(f'Combination-task progress was not recorded: {progress_path}')
        progress = json.loads(progress_path.read_text())
        environments = progress['environments']
        if len(trials) != 1 or len(environments) != 1:
            raise RuntimeError('Combination-task progress must map to exactly one trial and environment')
        trial = trials[0]
        environment = environments[0]
        if 'combo_skill_tasks' in args.task_file.parts:
            from robolab.tasks.combo_skill_tasks.progress_recording import read_combo_result
            trial['progress'] = read_combo_result(progress, args.task_file, task_name, trial)
        else:
            scored = environment['scored_stages']
            rows = environment['stages']
            completed = sum(bool(rows[name]['completed']) for name in scored)
            terminal_completed = sum(
                bool(rows[name]['completed']) and
                (not progress['stage_definitions'][name].get('final') or bool(rows[name]['current']))
                for name in scored
            )
            definitions = progress['stage_definitions']
            if 'frozen_tasks' in args.task_file.parts:
                from robolab.tasks.frozen_tasks.plans import stages
                expected = stages(int(args.task_file.stem.split('_')[1]))
                if definitions != expected or scored != list(expected):
                    raise RuntimeError('Frozen progress stage definitions differ from the benchmark')
            fraction, score = progress_fractions(definitions, scored, rows)
            if (not scored
                    or progress['task'].casefold() != task_name.casefold()
                    or str(progress['seed']) != str(trial['instance_id'])
                    or environment['env_id'] != 0
                    or environment['task_success'] is not trial['task_completed']
                    or len(scored) != len(set(scored))
                    or environment['completed'] != completed
                    or environment['terminal_completed'] != terminal_completed
                    or environment['total'] != len(scored)
                    or environment['fraction'] != fraction
                    or environment['score'] != score
                    or (trial['task_completed'] and terminal_completed != len(scored))):
                raise RuntimeError('Combination-task progress differs from the native trial result')
            trial['progress'] = {
                'score': environment['score'],
                'historical_fraction': environment['fraction'],
                'completed': environment['completed'],
                'terminal_completed': environment['terminal_completed'],
                'total': environment['total'],
                'stages': {name: {'completed': row['completed'], 'current': row['current']}
                           for name, row in environment['stages'].items()},
                'scored_stages': environment['scored_stages'],
            }
    replay_code = getattr(args, "replay_code", None)
    if replay_code is not None:
        runtime_code = run_output_dir / "oracle_code.py"
        replay_code = Path(replay_code).expanduser().resolve()
        if not runtime_code.is_file() or runtime_code.read_bytes() != replay_code.read_bytes():
            raise RuntimeError(
                "native oracle_code.py does not match the requested replay policy"
            )
        for trial in trials:
            artifact_dir = Path(str(trial["artifact_dir"]))
            executed_code = artifact_dir / "executed_code.py"
            shutil.copy2(runtime_code, executed_code)
            trial["code_path"] = str(executed_code)
            trial["executed_code_sha256"] = file_sha256(executed_code)
            if getattr(args, 'program_workspace', None) is not None:
                trial['program_workspace'] = str(args.program_workspace)
    found_trials = {int(item["trial"]) for item in trials}
    for trial, instance_id in sorted(instance_map.items()):
        if trial not in found_trials:
            trials.append(
                {
                    "trial": trial,
                    "instance_id": instance_id,
                    "task_completed": False,
                    "reward": 0.0,
                    "execution_success": False,
                    "sandbox_rc": None,
                    "artifact_dir": None,
                    "code_path": None,
                    "summary_path": None,
                    "missing_result": True,
                }
            )
    trials.sort(key=lambda item: int(item["trial"]))

    manifest_path = run_output_dir / "agent_tool_manifest.json"
    evaluation_profile_path = run_output_dir / "evaluation_profile.json"
    artifact_paths = {
        "agent_tool_manifest": _artifact_entry(manifest_path),
        "task_config": _artifact_entry(generated_config),
        "evaluation_profile": _artifact_entry(evaluation_profile_path),
        "instance_map": _artifact_entry(instance_map_path),
    }
    artifacts = {
        key: value for key, value in artifact_paths.items() if value is not None
    }
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    git_commit, git_dirty = _git_state()
    result = single_task_document(
        task_name=task_name,
        model=args.model,
        trials=trials,
        git_commit=git_commit,
        git_dirty=git_dirty,
        elapsed_time_s=elapsed_time_s,
        architecture=getattr(args, 'result_architecture', 'aspire'),
        protocol=args.protocol,
        artifacts=artifacts,
    )
    result.update(
        run_status="complete" if run_error is None else "failed",
        evaluation_mode=args.evaluation_mode,
        requested_instance_ids=(
            None if args.instance_ids is None else list(args.instance_ids)
        ),
        task_file=str(args.task_file.resolve()),
        task_file_sha256=file_sha256(args.task_file),
        service_config=str(args.service_config.resolve()),
        service_config_sha256=file_sha256(args.service_config),
        tool_schema_sha256=manifest.get("tool_schema_sha256"),
        tool_implementation_sha256=manifest.get(
            "lift2_tool_implementation_sha256"
        ),
        error=(
            None
            if run_error is None
            else {
                "type": type(run_error).__name__,
                "message": str(run_error),
            }
        ),
    )
    result_path = run_output_dir / "benchmark_results.json"
    result_path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return result_path


def main(argv: list[str] | None = None) -> None:
    started_at = time.monotonic()
    parser = build_parser()
    args = parser.parse_args(argv)
    # ASPIRE RoboLab evaluations are batch jobs, matching cap-x's default
    # launcher contract. Keep IsaacSim headless even when the wrapper omits
    # the flag; cameras still render for observations and video capture.
    args.headless = True
    if not args.config_path.is_file():
        raise FileNotFoundError(args.config_path)
    if not args.task_file.is_file():
        raise FileNotFoundError(args.task_file)
    if not args.service_config.is_file():
        raise FileNotFoundError(args.service_config)
    if args.instance_ids is not None:
        if len(set(args.instance_ids)) != len(args.instance_ids):
            parser.error("--instance-ids must not contain duplicates")
        if (
            args.total_trials is not None
            and args.total_trials != len(args.instance_ids)
        ):
            parser.error(
                "--total-trials must equal the number of --instance-ids "
                f"({args.total_trials} != {len(args.instance_ids)})"
            )

    # Launch Kit before importing the project tool registry.  Several tool
    # modules transitively import CUDA/Omniverse packages; loading those first
    # can leave Kit's CUDA device discovery in an invalid state and make
    # SimulationApp segfault during startup.
    args.enable_cameras = True
    # Persistent residents already own an experiment scope and a private /tmp
    # mount. Standalone invocations need the same host storage setup before Kit.
    if not os.environ.get('ROBOLAB_EXPERIMENT_STORAGE_DIR'):
        from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
        base, _ = _resolve_output_dirs(args)
        args.output_dir = output_path(base)
        os.environ.update(prepare_storage(storage_environment(args.output_dir)))
    from isaaclab.app import AppLauncher

    # Do not pass the evaluator's complete argparse namespace into Kit.  Isaac
    # Sim 5.0 interprets some unrelated project fields as launcher settings
    # and may segfault in SimulationApp._start_app.  Keep the evaluator args
    # intact for the runtime and provide AppLauncher only its own contract.
    launcher_args = _app_launcher_namespace(args)
    # Kit also reparses the process argv internally.  In particular, its own
    # ``--config-path`` flag collides with this evaluator's ASPIRE YAML flag;
    # handing Kit that YAML made the native startup code segfault.  AppLauncher
    # already has all intended settings in ``launcher_args``, so hide project
    # CLI arguments only for SimulationApp construction.
    process_argv = sys.argv[:]
    sys.argv[:] = [sys.argv[0], f"--/log/file={_kit_log_path(args)}"]
    try:
        from robolab.eval.runtime_setup import evaluation_app_startup
        with evaluation_app_startup():
            app_launcher = AppLauncher(launcher_args)
    finally:
        sys.argv[:] = process_argv
    simulation_app = app_launcher.app
    # SimulationApp installs a SIGINT handler that shuts down Kit. ASPIRE's
    # policy watchdog uses interrupt_main() and must reach its KeyboardInterrupt
    # handler to save the timed-out trial before the application is closed.
    signal.signal(signal.SIGINT, signal.default_int_handler)

    try:
        from robolab.agent_tools import (
            create_default_registry,
            read_literal_agent_tools,
            resolve_tool_selection,
        )
        from .tool_profile import ASPIRE_LIFT2_PROFILE

        tool_ids = resolve_tool_selection(
            read_literal_agent_tools(args.task_file),
            ASPIRE_LIFT2_PROFILE,
            create_default_registry(),
        )

        base_output_dir, run_output_dir = _resolve_output_dirs(args)
        run_output_dir.mkdir(parents=True, exist_ok=True)
    except BaseException:
        # ``SimulationApp.close()`` may terminate Kit before Python gets a
        # chance to render the active exception.  Emit it first so startup
        # failures cannot masquerade as a clean, artifact-free exit.
        traceback.print_exc(file=sys.stderr)
        try:
            simulation_app.close()
        finally:
            raise

    print(f"[ASPIRE] Base output directory: {base_output_dir}", flush=True)
    print(f"[ASPIRE] Final output directory: {run_output_dir}", flush=True)
    # Keep project-owned traces and ASPIRE artifacts in one model-scoped root.
    os.environ["LYT_OUTPUT_DIR"] = str(run_output_dir)
    os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = str(run_output_dir / 'public')
    os.environ["LYT_EVALUATION_MODE"] = args.evaluation_mode
    try:
        import robolab.constants as robolab_constants
        robolab_constants.set_output_dir(str(run_output_dir))
    except Exception as exc:
        print(f"[ASPIRE] Warning: unable to set RoboLab output directory: {exc}")
    from robolab.agent_tools.agent_evidence import SCHEMA_VERSION as evidence_schema_version
    profile = {
        "evaluation_mode": args.evaluation_mode,
        "record_video": bool(getattr(args, "record_video", False)),
        "agent_evidence_schema_version": evidence_schema_version,
        "agent_evidence_mode_invariant": True,
        "agent_observation_cameras": ["head_camera", "left_wrist_camera", "right_wrist_camera"],
        "recorded_video_cameras": [
            "head_camera",
            "left_wrist_camera",
            "right_wrist_camera",
            *(
                ["over_shoulder_left_camera", "egocentric_mirrored_camera"]
                if args.evaluation_mode == "full"
                else []
            ),
        ],
        "tool_trace_level": args.evaluation_mode,
        "debug_artifacts": args.evaluation_mode in {"diagnostic", "full"},
        "third_person_video": args.evaluation_mode == "full",
    }
    (run_output_dir / "evaluation_profile.json").write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")

    from aspire.sim.cap.envs.base import register_env
    from aspire.sim.cap.envs.simulators.lift2_robolab import (
        RoboLabLift2LowLevel,
        close_active_lift2_envs,
        configure_lift2_suite,
    )
    from aspire.sim.cap.envs.launch import LaunchArgs, main as aspire_main
    from aspire.sim.cap.integrations.base_api import register_api
    from aspire.sim.cap.integrations.lift2.control import TracedLift2ToolPoolApi
    from robolab.core.runtime import configure_lift2_runtime
    from robolab.registrations.full_scene import register_full_scene_envs
    from robolab.core.task.task_utils import load_task_from_file

    register_api("Lift2ToolPoolApi", TracedLift2ToolPoolApi)
    generated = register_full_scene_envs(
        task=str(args.task_file),
        action_mode="joint_position",
        decimation=args.registration_decimation,
        evaluation_mode=args.evaluation_mode,
    )
    env_cfg_type = generated[args.task_file.stem]
    task_class = load_task_from_file(str(args.task_file))
    object_prim_paths = getattr(task_class, "object_prim_paths", {})
    configure_lift2_runtime(
        env_cfg_type,
        device=args.device,
        instruction_type=args.instruction_type,
        renderer=args.renderer,
        rendering_mode=args.rendering_type,
        evaluation_mode=args.evaluation_mode,
        dynamic_object_names=tuple(object_prim_paths),
        dynamic_object_prim_paths=tuple(object_prim_paths.values()),
    )
    configure_lift2_suite(
        tool_ids,
        service_config=str(args.service_config),
        output_dir=str(run_output_dir),
        device=args.device,
        evaluation_mode=args.evaluation_mode,
        instance_ids=(
            None if args.instance_ids is None else tuple(args.instance_ids)
        ),
        seed_file=(None if args.seed_file is None else str(args.seed_file.resolve())),
    )
    register_env("robolab_lift2", RoboLabLift2LowLevel)
    # Keep the generated config alongside the final model-scoped artifacts,
    # matching CaP-X's task config placement.  Its internal output_dir remains
    # the pre-insertion base so ASPIRE's native runner resolves it once.
    config_path = _prepare_config(args, tool_ids, run_output_dir)
    from omegaconf import OmegaConf

    cfg = OmegaConf.load(config_path)
    base_prompt = str(cfg.env.cfg.prompt or "")
    instruction = _resolve_instruction(task_class, args.instruction_type)
    cfg.task_name = task_class.__name__
    cfg.output_dir = str(base_output_dir)
    cfg.env.cfg.prompt = f"{base_prompt.rstrip()}\nGoal: {instruction}"
    OmegaConf.save(cfg, config_path, resolve=False)
    run_error: BaseException | None = None
    try:
        try:
            aspire_main(LaunchArgs(
                config_path=str(config_path),
                model=args.model,
                server_url=args.server_url,
                api_key=args.api_key,
                total_trials=args.total_trials,
                output_dir=str(base_output_dir),
                max_tokens=args.max_tokens,
                temperature=args.temperature,
                reasoning_effort=args.reasoning_effort,
                debug=args.debug,
                use_oracle_code=args.replay_code is not None,
                # Recording is explicit.  The Lift2 runtime still exposes the
                # same cameras to the policy when recording is disabled.
                record_video=bool(args.record_video),
            ))
        except BaseException as error:
            run_error = error
            raise
        finally:
            try:
                result_path = _write_benchmark_results(
                    args=args,
                    task_name=args.task_file.stem,
                    run_output_dir=run_output_dir,
                    generated_config=config_path,
                    elapsed_time_s=time.monotonic() - started_at,
                    run_error=run_error,
                )
                print(f"[ASPIRE] Structured results: {result_path}", flush=True)
            except Exception as result_error:
                if run_error is None:
                    raise
                print(
                    "[ASPIRE] Failed to write partial structured results after "
                    f"{type(run_error).__name__}: {result_error}",
                    file=sys.stderr,
                    flush=True,
                )
    finally:
        try:
            close_active_lift2_envs()
        finally:
            simulation_app.close()


if __name__ == "__main__":
    main()

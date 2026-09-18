"""Resident Isaac evaluator used by durable simulation workers.

The process owns one SimulationApp and one Lift2 environment.  Each request
changes only policy/instance/output state and executes a normal ASPIRE trial;
the trial begins with ``env.reset``.  A schema-v2 scene change is rejected so
the supervising queue worker can recycle this process safely.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any

from robolab.benchmark import resolve_seed_scene

from . import evaluate as evaluation


RESULT_PREFIX = "__ROBOLAB_PERSISTENT_RESULT__="
EVENT_PREFIX = "__ROBOLAB_PERSISTENT_EVENT__="


def _frozen_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--replay-code", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path, default=None)
    parser.add_argument("--model", default="frozen-replay")
    parser.add_argument("--protocol", default="aspire_fix_loop")
    parser.add_argument("--evaluation-mode", default="diagnostic")
    parser.add_argument("--seed-timeout-seconds", type=int, default=600)
    parser.add_argument("--headless", action="store_true")
    return parser


def parse_frozen_command(command: list[str]) -> tuple[argparse.Namespace, list[str]]:
    if len(command) < 3 or Path(command[1]).name != "run_frozen_program.py":
        raise ValueError("persistent evaluator accepts only run_frozen_program.py")
    args, passthrough = _frozen_parser().parse_known_args(command[2:])
    if len(args.instance_ids) != 1:
        raise ValueError("persistent queue jobs must contain exactly one instance id")
    for path in (args.task_file, args.replay_code, args.service_config):
        if not path.expanduser().resolve().is_file():
            raise FileNotFoundError(path)
    if args.seed_file is not None and not args.seed_file.expanduser().resolve().is_file():
        raise FileNotFoundError(args.seed_file)
    return args, passthrough


def scene_for(args: argparse.Namespace) -> Path | None:
    if args.seed_file is None:
        return None
    return resolve_seed_scene(args.seed_file, args.instance_ids[0])


def fingerprint(
    args: argparse.Namespace, passthrough: list[str] | None = None
) -> tuple[str, ...]:
    scene = scene_for(args)
    return (
        str(args.task_file.expanduser().resolve()),
        str(args.service_config.expanduser().resolve()),
        "" if scene is None else str(scene),
        str(args.evaluation_mode),
        *[
            item for item in (passthrough or [])
            if item not in {"--record-video", "--no-record-video", "--headless"}
        ],
    )


def evaluator_args(args: argparse.Namespace, passthrough: list[str]) -> argparse.Namespace:
    argv = [
        "--task-file", str(args.task_file.expanduser().resolve()),
        "--replay-code", str(args.replay_code.expanduser().resolve()),
        "--instance-ids", str(args.instance_ids[0]),
        "--output-dir", str(args.output_dir.expanduser().resolve()),
        "--service-config", str(args.service_config.expanduser().resolve()),
        "--model", str(args.model),
        "--protocol", str(args.protocol),
        "--evaluation-mode", str(args.evaluation_mode),
        "--headless",
        *passthrough,
    ]
    # A complete schema-v2 USD is selected before environment construction;
    # do not also pass it to the legacy object-state reset adapter.
    if args.seed_file is not None and scene_for(args) is None:
        argv.extend(["--seed-file", str(args.seed_file.expanduser().resolve())])
    # Isaac Lab's argument-registration helper eagerly inspects process argv.
    # Present the per-job argv while constructing the parser, then restore the
    # request-stream process arguments before Kit is launched.
    process_argv = sys.argv[:]
    sys.argv[:] = [sys.argv[0], *argv]
    try:
        parser = evaluation.build_parser()
    finally:
        sys.argv[:] = process_argv
    return parser.parse_args(argv)


class ResidentLift2Evaluator:
    def __init__(self, first_args: argparse.Namespace, passthrough: list[str]) -> None:
        initial_fingerprint = fingerprint(first_args, passthrough)
        self.fingerprint = initial_fingerprint[:2] + initial_fingerprint[3:]
        self.scene = scene_for(first_args)
        self.args = evaluator_args(first_args, passthrough)
        self.args.headless = True
        self.args.enable_cameras = True
        scene = scene_for(first_args)
        if scene is not None:
            os.environ["ROBOLAB_TASK_SCENE_USD"] = str(scene)
            os.environ["ASPIRE_SCENE_USD"] = str(scene)

        from isaaclab.app import AppLauncher

        process_argv = sys.argv[:]
        sys.argv[:] = [sys.argv[0]]
        try:
            self.app = AppLauncher(evaluation._app_launcher_namespace(self.args)).app
        finally:
            sys.argv[:] = process_argv

        from robolab.agent_tools import (
            create_default_registry,
            read_literal_agent_tools,
            resolve_tool_selection,
        )
        from .tool_profile import ASPIRE_LIFT2_PROFILE
        from aspire.sim.cap.envs.base import register_env
        from aspire.sim.cap.envs.configs.instantiate import instantiate
        from aspire.sim.cap.envs.simulators.lift2_robolab import (
            RoboLabLift2LowLevel,
            configure_lift2_suite,
        )
        from aspire.sim.cap.integrations.base_api import register_api
        from aspire.sim.cap.integrations.lift2.control import TracedLift2ToolPoolApi
        from robolab.core.runtime import configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs
        from aspire.sim.cap.envs.launch import LaunchArgs
        from aspire.sim.cap.utils.launch_utils import _load_config
        from omegaconf import OmegaConf

        self.tool_ids = resolve_tool_selection(
            read_literal_agent_tools(self.args.task_file),
            ASPIRE_LIFT2_PROFILE,
            create_default_registry(),
        )
        register_api("Lift2ToolPoolApi", TracedLift2ToolPoolApi)
        generated = register_full_scene_envs(
            task=str(self.args.task_file), action_mode="joint_position",
            decimation=self.args.registration_decimation,
            evaluation_mode=self.args.evaluation_mode,
        )
        env_cfg_type = generated[self.args.task_file.stem]
        self.task_class = load_task_from_file(str(self.args.task_file))
        object_prim_paths = getattr(self.task_class, "object_prim_paths", {})
        configure_lift2_runtime(
            env_cfg_type, device=self.args.device,
            instruction_type=self.args.instruction_type,
            renderer=self.args.renderer, rendering_mode=self.args.rendering_type,
            evaluation_mode=self.args.evaluation_mode,
            dynamic_object_names=tuple(object_prim_paths),
            dynamic_object_prim_paths=tuple(object_prim_paths.values()),
        )
        _, first_run_dir = evaluation._resolve_output_dirs(self.args)
        first_run_dir.mkdir(parents=True, exist_ok=True)
        os.environ["LYT_OUTPUT_DIR"] = str(first_run_dir)
        os.environ["LYT_EVALUATION_MODE"] = self.args.evaluation_mode
        import robolab.constants as constants
        constants.set_output_dir(str(first_run_dir))
        configure_lift2_suite(
            self.tool_ids, service_config=str(self.args.service_config),
            output_dir=str(first_run_dir), device=self.args.device,
            evaluation_mode=self.args.evaluation_mode,
            instance_ids=(first_args.instance_ids[0],), seed_file=(
                None if self.args.seed_file is None else str(self.args.seed_file.resolve())
            ),
        )
        register_env("robolab_lift2", RoboLabLift2LowLevel)
        config_path = evaluation._prepare_config(self.args, self.tool_ids, first_run_dir)
        cfg = OmegaConf.load(config_path)
        base_prompt = str(cfg.env.cfg.prompt or "")
        instruction = evaluation._resolve_instruction(
            self.task_class, self.args.instruction_type
        )
        cfg.task_name = self.task_class.__name__
        cfg.output_dir = str(first_run_dir)
        cfg.env.cfg.prompt = f"{base_prompt.rstrip()}\nGoal: {instruction}"
        OmegaConf.save(cfg, config_path, resolve=False)
        launch_args = LaunchArgs(
            config_path=str(config_path), model=self.args.model,
            server_url=self.args.server_url, api_key=self.args.api_key,
            total_trials=1, output_dir=str(first_run_dir),
            max_tokens=self.args.max_tokens, temperature=self.args.temperature,
            reasoning_effort=self.args.reasoning_effort, debug=self.args.debug,
            use_oracle_code=True, record_video=bool(self.args.record_video),
        )
        self.env_factory, self.config, _ = _load_config(launch_args)
        original = sys.argv[:]
        try:
            sys.argv = sys.argv[:1]
            self.env = instantiate(self.env_factory)
        finally:
            sys.argv = original
        self.multi_turn_prompt = self.env_factory["cfg"].get("multi_turn_prompt", None)

    def _rebuild_for_scene(
        self, frozen: argparse.Namespace, passthrough: list[str]
    ) -> None:
        """Load another complete seed USD without restarting SimulationApp.

        A complete USD cannot be injected into an already constructed
        InteractiveScene by ``env.reset``. Destroying only the task/runtime
        layer keeps Kit, Vulkan, CUDA context, shader cache, and Python process
        resident while giving the next job a correctly authored scene.
        """
        from aspire.sim.cap.envs.base import register_env
        from aspire.sim.cap.envs.configs.instantiate import instantiate
        from aspire.sim.cap.envs.simulators.lift2_robolab import (
            RoboLabLift2LowLevel,
            close_active_lift2_envs,
            configure_lift2_suite,
        )
        from robolab.core.runtime import configure_lift2_runtime
        from robolab.core.task.task_utils import clear_task_cache, load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs
        from aspire.sim.cap.envs.launch import LaunchArgs
        from aspire.sim.cap.utils.launch_utils import _load_config
        from omegaconf import OmegaConf

        close_active_lift2_envs()
        self.args = evaluator_args(frozen, passthrough)
        self.args.headless = True
        self.args.enable_cameras = True
        self.scene = scene_for(frozen)
        if self.scene is None:
            os.environ.pop("ROBOLAB_TASK_SCENE_USD", None)
            os.environ.pop("ASPIRE_SCENE_USD", None)
        else:
            os.environ["ROBOLAB_TASK_SCENE_USD"] = str(self.scene)
            os.environ["ASPIRE_SCENE_USD"] = str(self.scene)
        # Single-skill task modules materialize Scene/SCENE_PATH at import
        # time. Reload after changing the override or a nominal seed-2 reset
        # would silently reconstruct seed 1 again.
        clear_task_cache()
        self.task_class = load_task_from_file(str(self.args.task_file))
        generated = register_full_scene_envs(
            task=str(self.args.task_file), action_mode="joint_position",
            decimation=self.args.registration_decimation,
            evaluation_mode=self.args.evaluation_mode,
        )
        env_cfg_type = generated[self.args.task_file.stem]
        object_prim_paths = getattr(self.task_class, "object_prim_paths", {})
        configure_lift2_runtime(
            env_cfg_type, device=self.args.device,
            instruction_type=self.args.instruction_type,
            renderer=self.args.renderer, rendering_mode=self.args.rendering_type,
            evaluation_mode=self.args.evaluation_mode,
            dynamic_object_names=tuple(object_prim_paths),
            dynamic_object_prim_paths=tuple(object_prim_paths.values()),
        )
        _, run_dir = evaluation._resolve_output_dirs(self.args)
        run_dir.mkdir(parents=True, exist_ok=True)
        os.environ["LYT_OUTPUT_DIR"] = str(run_dir)
        os.environ["LYT_EVALUATION_MODE"] = self.args.evaluation_mode
        import robolab.constants as constants
        constants.set_output_dir(str(run_dir))
        configure_lift2_suite(
            self.tool_ids, service_config=str(self.args.service_config),
            output_dir=str(run_dir), device=self.args.device,
            evaluation_mode=self.args.evaluation_mode,
            instance_ids=(frozen.instance_ids[0],), seed_file=(
                None if self.args.seed_file is None else str(self.args.seed_file.resolve())
            ),
        )
        register_env("robolab_lift2", RoboLabLift2LowLevel)
        config_path = evaluation._prepare_config(self.args, self.tool_ids, run_dir)
        cfg = OmegaConf.load(config_path)
        base_prompt = str(cfg.env.cfg.prompt or "")
        instruction = evaluation._resolve_instruction(
            self.task_class, self.args.instruction_type
        )
        cfg.task_name = self.task_class.__name__
        cfg.output_dir = str(run_dir)
        cfg.env.cfg.prompt = f"{base_prompt.rstrip()}\nGoal: {instruction}"
        OmegaConf.save(cfg, config_path, resolve=False)
        launch_args = LaunchArgs(
            config_path=str(config_path), model=self.args.model,
            server_url=self.args.server_url, api_key=self.args.api_key,
            total_trials=1, output_dir=str(run_dir),
            max_tokens=self.args.max_tokens, temperature=self.args.temperature,
            reasoning_effort=self.args.reasoning_effort, debug=self.args.debug,
            use_oracle_code=True, record_video=bool(self.args.record_video),
        )
        self.env_factory, self.config, _ = _load_config(launch_args)
        original = sys.argv[:]
        try:
            sys.argv = sys.argv[:1]
            self.env = instantiate(self.env_factory)
        finally:
            sys.argv = original
        self.multi_turn_prompt = self.env_factory["cfg"].get("multi_turn_prompt", None)

    def run(
        self,
        frozen: argparse.Namespace,
        passthrough: list[str],
        max_attempts: int,
        *,
        request_id: str,
    ) -> None:
        requested_fingerprint = fingerprint(frozen, passthrough)
        if requested_fingerprint[:2] + requested_fingerprint[3:] != self.fingerprint:
            raise RuntimeError("PERSISTENT_FINGERPRINT_CHANGED")
        requested_scene = scene_for(frozen)
        if requested_scene != self.scene:
            self._rebuild_for_scene(frozen, passthrough)
        args = evaluator_args(frozen, passthrough)
        started = time.monotonic()
        base_dir, run_dir = evaluation._resolve_output_dirs(args)
        run_dir.mkdir(parents=True, exist_ok=True)
        from policies.agent_tool_preflight import write_agent_preflight_report
        preflight = run_dir / "preflight_report.json"
        write_agent_preflight_report(
            preflight, task_file=args.task_file, service_config=args.service_config,
            model=args.model, evaluation_mode=args.evaluation_mode,
            instance_ids=args.instance_ids,
        )
        profile = {
            "evaluation_mode": args.evaluation_mode,
            "record_video": bool(args.record_video),
            "agent_evidence_schema_version": 1,
            "agent_evidence_mode_invariant": True,
            "agent_observation_cameras": [
                "head_camera", "left_wrist_camera", "right_wrist_camera"
            ],
            "recorded_video_cameras": [
                "head_camera", "left_wrist_camera", "right_wrist_camera",
                *(
                    ["over_shoulder_left_camera", "egocentric_mirrored_camera"]
                    if args.evaluation_mode == "full" else []
                ),
            ],
            "tool_trace_level": args.evaluation_mode,
            "debug_artifacts": args.evaluation_mode in {"diagnostic", "full"},
            "third_person_video": args.evaluation_mode == "full",
            "resident_isaac_worker": True,
            "reset_before_job": True,
        }
        (run_dir / "evaluation_profile.json").write_text(
            json.dumps(profile, indent=2) + "\n", encoding="utf-8"
        )
        generated = evaluation._prepare_config(args, self.tool_ids, run_dir)
        os.environ["LYT_OUTPUT_DIR"] = str(run_dir)
        os.environ["LYT_EVALUATION_MODE"] = args.evaluation_mode
        import robolab.constants as constants
        constants.set_output_dir(str(run_dir))
        low = self.env.low_level_env
        low.configure_episode(
            instance_id=frozen.instance_ids[0], output_dir=str(run_dir),
            evaluation_mode=args.evaluation_mode, preflight_report=str(preflight),
            seed_file=None if args.seed_file is None else str(args.seed_file.resolve()),
        )
        self.env.oracle_code = args.replay_code.read_text(encoding="utf-8")
        from aspire.sim.cap.envs.launch import LaunchArgs
        from aspire.sim.cap.envs.runner import _run_single_trial_with_timeout
        from aspire.sim.cap.utils.launch_utils import _print_and_save_summary
        launch_args = LaunchArgs(
            config_path=str(generated), model=args.model,
            server_url=args.server_url, api_key=args.api_key,
            total_trials=1, output_dir=str(base_dir), max_tokens=args.max_tokens,
            temperature=args.temperature, reasoning_effort=args.reasoning_effort,
            debug=args.debug, use_oracle_code=True,
            record_video=bool(args.record_video),
        )
        config = dict(self.config)
        config.update(
            total_trials=1, num_workers=1, output_dir=str(run_dir),
            use_oracle_code=True, record_video=bool(args.record_video),
        )
        summary = None
        # The supervising process must not charge Kit startup, USD loading, or
        # scene reconstruction against the policy's execution budget.  Emit a
        # per-request readiness boundary immediately before the timed trial.
        print(
            EVENT_PREFIX
            + json.dumps(
                {
                    "request_id": request_id,
                    "event": "trial_started",
                    "instance_id": frozen.instance_ids[0],
                    "scene": None if self.scene is None else str(self.scene),
                },
                sort_keys=True,
            ),
            flush=True,
        )
        for attempt in range(1, max(1, int(max_attempts)) + 1):
            summary = _run_single_trial_with_timeout(
                self.env, 1, launch_args, config, self.multi_turn_prompt,
                timeout_s=frozen.seed_timeout_seconds,
            )
            if not summary.timed_out:
                break
            print(f"Trial 1: timeout on attempt {attempt}/{max_attempts}, retrying", flush=True)
        assert summary is not None
        _print_and_save_summary([summary], launch_args, config, time.time() - (time.monotonic() - started))
        from robolab.eval.agent_preflight import validate_runtime_tool_manifest
        validate_runtime_tool_manifest(
            architecture="aspire", preflight_report=preflight,
            runtime_manifest=run_dir / "agent_tool_manifest.json",
        )
        result = evaluation._write_benchmark_results(
            args=args, task_name=args.task_file.stem, run_output_dir=run_dir,
            generated_config=generated, preflight_report=preflight,
            elapsed_time_s=time.monotonic() - started, run_error=None,
        )
        print(f"[ASPIRE] Structured results: {result}", flush=True)

    def close(self) -> None:
        from aspire.sim.cap.envs.simulators.lift2_robolab import close_active_lift2_envs
        try:
            close_active_lift2_envs()
        finally:
            self.app.close()


def main() -> int:
    resident: ResidentLift2Evaluator | None = None
    try:
        for line in sys.stdin:
            request: dict[str, Any] = json.loads(line)
            request_id = str(request["request_id"])
            try:
                frozen, passthrough = parse_frozen_command(list(request["command"]))
                if resident is None:
                    resident = ResidentLift2Evaluator(frozen, passthrough)
                resident.run(
                    frozen,
                    passthrough,
                    int(request.get("max_attempts") or 1),
                    request_id=request_id,
                )
                response = {"request_id": request_id, "status": "succeeded", "returncode": 0}
            except RuntimeError as exc:
                if str(exc) == "PERSISTENT_FINGERPRINT_CHANGED":
                    response = {"request_id": request_id, "status": "recycle"}
                else:
                    traceback.print_exc()
                    response = {"request_id": request_id, "status": "failed", "returncode": 1, "error": str(exc), "fatal": True}
            except BaseException as exc:
                traceback.print_exc()
                response = {"request_id": request_id, "status": "failed", "returncode": 1, "error": f"{type(exc).__name__}: {exc}", "fatal": True}
            print(RESULT_PREFIX + json.dumps(response, sort_keys=True), flush=True)
            if response.get("status") == "recycle" or response.get("fatal"):
                break
    finally:
        if resident is not None:
            resident.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

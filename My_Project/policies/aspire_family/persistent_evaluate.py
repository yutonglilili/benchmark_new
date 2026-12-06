"""Resident Isaac evaluator used by durable simulation workers.

The process owns one SimulationApp and one Lift2 environment.  Each request
changes policy/instance/output state and executes a normal ASPIRE trial;
the trial begins with ``env.reset``. A schema-v2 scene change releases the old
task environment before constructing the new one inside the same SimulationApp.
"""

from __future__ import annotations

import argparse
import faulthandler
import gc
import json
import os
import signal
import tempfile
from pathlib import Path
import sys
import time
import traceback
from typing import Any

from robolab.benchmark import resolve_seed_scene

from . import evaluate as evaluation


RESULT_PREFIX = "__ROBOLAB_PERSISTENT_RESULT__="
EVENT_PREFIX = "__ROBOLAB_PERSISTENT_EVENT__="


def preparation_event(request_id: str, phase: str) -> None:
    print(EVENT_PREFIX + json.dumps({'request_id': request_id, 'event': phase,
                                    'time': time.time(), 'pid': os.getpid()}), flush=True)


def _frozen_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--replay-code", type=Path, required=True)
    parser.add_argument("--working-directory", type=Path)
    parser.add_argument("--import-directory", type=Path)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path, default=None)
    parser.add_argument("--model", default="frozen-replay")
    parser.add_argument("--protocol", default="aspire_fix_loop")
    parser.add_argument("--result-architecture", choices=('aspire', 'ours'), default='aspire')
    parser.add_argument("--evaluation-mode", default="diagnostic")
    parser.add_argument("--seed-timeout-seconds", type=int, default=600)
    parser.add_argument("--capture-keyframes", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--headless", action="store_true")
    return parser


def parse_frozen_command(command: list[str]) -> tuple[argparse.Namespace, list[str]]:
    if len(command) < 3 or Path(command[1]).name != "run_frozen_program.py":
        raise ValueError("persistent evaluator accepts only run_frozen_program.py")
    args, passthrough = _frozen_parser().parse_known_args(command[2:])
    context_file = args.replay_code.with_name(args.replay_code.name + '.context.json')
    if context_file.is_file():
        context = json.loads(context_file.read_text())
        for name in ('working_directory', 'import_directory'):
            if getattr(args, name) is None:
                setattr(args, name, Path(context[name]))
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


def program_context(args: argparse.Namespace, task_tmp: Path):
    """Each replay can write its own files without modifying an evaluated version."""
    source = args.working_directory
    if source is None or source.stat().st_mode & 0o222:
        return source, args.import_directory
    # Link immutable inputs through their host mount, then execute through the
    # task-visible /tmp mount. Linux rejects hardlinks across bind mounts even
    # when they refer to the same underlying filesystem.
    storage = Path(tempfile.mkdtemp(prefix='aspire-program-', dir=task_tmp))
    from robolab.benchmark.aspire_execution import prepare_program_files
    prepare_program_files(source, storage)
    working = Path('/tmp') / storage.name
    imports = args.import_directory
    if imports is not None and imports.is_relative_to(source):
        imports = working / imports.relative_to(source)
    return working, imports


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
        architecture = getattr(args, 'result_architecture', 'aspire')
        parser = (evaluation.build_parser() if architecture == 'aspire'
                  else evaluation.build_parser(result_architecture=architecture))
    finally:
        sys.argv[:] = process_argv
    return parser.parse_args(argv)


class ResidentLift2Evaluator:
    def __init__(self, first_args: argparse.Namespace, passthrough: list[str], task_tmp: Path) -> None:
        self.task_tmp = task_tmp
        os.environ["ASPIRE_CAPTURE_KEYFRAMES"] = "1" if first_args.capture_keyframes else "0"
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

        self.kit_log_path = evaluation._kit_log_path(self.args)
        process_argv = sys.argv[:]
        sys.argv[:] = [sys.argv[0], f"--/log/file={self.kit_log_path}"]
        try:
            from robolab.eval.runtime_setup import evaluation_app_startup
            with evaluation_app_startup():
                self.app = AppLauncher(evaluation._app_launcher_namespace(self.args)).app
        finally:
            sys.argv[:] = process_argv
        # Keep ASPIRE's soft policy timeout inside the trial runner. Kit's
        # SIGINT handler would shut down the application before results save.
        signal.signal(signal.SIGINT, signal.default_int_handler)
        # Kit installs native signal handlers during startup. Reinstall the
        # controller's diagnostic handler afterwards so a timed-out resident
        # can still report its blocking stack before it is terminated.
        faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True)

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
        from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress
        os.environ['SEED_ID'] = str(first_args.instance_ids[0])
        configure_progress(first_run_dir, seed=first_args.instance_ids[0], phase=first_args.protocol)
        os.environ["LYT_OUTPUT_DIR"] = str(first_run_dir)
        os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = str(first_run_dir / 'public')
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

        from omni.replicator.core.scripts.utils.viewport_manager import destroy_hydra_textures

        self.env._init_exec_globals()
        close_active_lift2_envs()
        # destroy() releases CuRobo graphs, but closed environments still own
        # tensors through APIs, bound callbacks and runtime/session cycles.
        # Drop that object graph before allocating the next scene's planners.
        self.env = None
        gc.collect()
        # Camera deletion detaches annotators, but Replicator's process-global
        # manager still owns the old scene's render products and GPU buffers.
        # This resident owns one scene; release its products before replacing it.
        destroy_hydra_textures()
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
        from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress
        os.environ['SEED_ID'] = str(frozen.instance_ids[0])
        configure_progress(run_dir, seed=frozen.instance_ids[0], phase=frozen.protocol)
        os.environ["LYT_OUTPUT_DIR"] = str(run_dir)
        os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = str(run_dir / 'public')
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
        *,
        request_id: str,
        policy_task_tmp: Path | None = None,
    ) -> None:
        self.inspection_session = None
        print(f"[ASPIRE] Resident Isaac log: {self.kit_log_path}", flush=True)
        requested_fingerprint = fingerprint(frozen, passthrough)
        if requested_fingerprint[:2] + requested_fingerprint[3:] != self.fingerprint:
            raise RuntimeError("PERSISTENT_FINGERPRINT_CHANGED")
        requested_scene = scene_for(frozen)
        if requested_scene != self.scene:
            preparation_event(request_id, 'scene_rebuild_started')
            self._rebuild_for_scene(frozen, passthrough)
            preparation_event(request_id, 'scene_rebuild_finished')
        os.environ["ASPIRE_CAPTURE_KEYFRAMES"] = "1" if frozen.capture_keyframes else "0"
        args = evaluator_args(frozen, passthrough)
        started = time.monotonic()
        base_dir, run_dir = evaluation._resolve_output_dirs(args)
        run_dir.mkdir(parents=True, exist_ok=True)
        from robolab.tasks.combo_skill_tasks.progress_recording import configure_progress, flush_progress
        os.environ['SEED_ID'] = str(frozen.instance_ids[0])
        configure_progress(run_dir, seed=frozen.instance_ids[0], phase=frozen.protocol)
        from robolab.agent_tools.agent_evidence import SCHEMA_VERSION as evidence_schema_version
        profile = {
            "evaluation_mode": args.evaluation_mode,
            "record_video": bool(args.record_video),
            "agent_evidence_schema_version": evidence_schema_version,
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
        os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = str(run_dir / 'public')
        os.environ["LYT_EVALUATION_MODE"] = args.evaluation_mode
        import robolab.constants as constants
        constants.set_output_dir(str(run_dir))
        low = self.env.low_level_env
        low.configure_episode(
            instance_id=frozen.instance_ids[0], output_dir=str(run_dir),
            evaluation_mode=args.evaluation_mode,
            seed_file=None if args.seed_file is None else str(args.seed_file.resolve()),
        )
        preparation_event(request_id, 'program_files_started')
        self.env.execution_directory, self.env.import_directory = program_context(frozen, policy_task_tmp or self.task_tmp)
        self.env.execution_task_tmp = policy_task_tmp or self.task_tmp
        preparation_event(request_id, 'program_files_finished')
        args.program_workspace = self.env.execution_directory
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
        # The supervising process must not charge Kit startup, USD loading, or
        # scene reconstruction against the policy's execution budget.  Emit a
        # per-request readiness boundary immediately before the timed trial.
        print(
            EVENT_PREFIX
            + json.dumps(
                {
                    "request_id": request_id,
                    "event": "trial_started",
                    "policy_activity_events": True,
                    "instance_id": frozen.instance_ids[0],
                    "scene": None if self.scene is None else str(self.scene),
                },
                sort_keys=True,
            ),
            flush=True,
        )
        try:
            summary = _run_single_trial_with_timeout(
                self.env, 1, launch_args, config, self.multi_turn_prompt,
                timeout_s=frozen.seed_timeout_seconds,
                execution_activity_callback=lambda active: preparation_event(
                    request_id, 'policy_execution_started' if active else 'policy_execution_finished'),
                cancellation_signal=signal.SIGUSR2,
            )
        finally:
            flush_progress(phase=frozen.protocol, boundary='trial_finished')
        _print_and_save_summary([summary], launch_args, config, time.time() - (time.monotonic() - started))
        result = evaluation._write_benchmark_results(
            args=args, task_name=args.task_file.stem, run_output_dir=run_dir,
            generated_config=generated,
            elapsed_time_s=time.monotonic() - started, run_error=None,
        )
        print(f"[ASPIRE] Structured results: {result}", flush=True)
        return {'policy_timed_out': bool(summary.timed_out)}

    def inspect(self, frozen, passthrough, inspection, *, request_id):
        """A real REPL over the existing code environment, without resetting each snippet."""
        print(f"[ASPIRE] Resident Isaac log: {self.kit_log_path}", flush=True)
        session = inspection['session']
        if inspection['start']:
            requested = fingerprint(frozen, passthrough)
            if requested[:2] + requested[3:] != self.fingerprint:
                raise RuntimeError('PERSISTENT_FINGERPRINT_CHANGED')
            if scene_for(frozen) != self.scene:
                self._rebuild_for_scene(frozen, passthrough)
            args = evaluator_args(frozen, passthrough)
            _, run_dir = evaluation._resolve_output_dirs(args)
            run_dir.mkdir(parents=True, exist_ok=True)
            os.environ['LYT_OUTPUT_DIR'] = str(run_dir)
            os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = str(run_dir / 'public')
            os.environ['ASPIRE_CAPTURE_KEYFRAMES'] = '1'
            import robolab.constants as constants
            constants.set_output_dir(str(run_dir))
            self.env.low_level_env.configure_episode(instance_id=frozen.instance_ids[0],
                output_dir=str(run_dir), evaluation_mode=args.evaluation_mode,
                seed_file=None if args.seed_file is None else str(args.seed_file.resolve()))
            self.env.reset(options={'trial': 1}, seed=1)
            self.inspection_session = session
            self.inspection_seed = frozen.instance_ids[0]
            self.inspection_root = run_dir
        if getattr(self, 'inspection_session', None) != session or self.inspection_seed != frozen.instance_ids[0]:
            raise RuntimeError('Inspection session is no longer live; explicitly start a new one')
        print(EVENT_PREFIX + json.dumps({'request_id': request_id, 'event': 'trial_started'}), flush=True)
        self.env.execution_directory = frozen.working_directory
        self.env.import_directory = frozen.import_directory
        self.env.execution_task_tmp = self.task_tmp
        result = self.env._exec_user_code(frozen.replay_code.read_text())
        # RESULT may be an array or another Python object. The REPL exposes its
        # printed output; it never attempts to serialize the persistent namespace.
        answer = {key: result[key] for key in ('ok', 'stdout', 'stderr')}
        for api in self.env._apis.values():
            if hasattr(api, 'get_trace_logger'):
                api.get_trace_logger().save(self.inspection_root)
        with (self.inspection_root / 'stdout.txt').open('a') as out:
            out.write(answer['stdout'])
        with (self.inspection_root / 'stderr.txt').open('a') as out:
            out.write(answer['stderr'])
        return answer

    def close(self) -> None:
        from aspire.sim.cap.envs.simulators.lift2_robolab import close_active_lift2_envs
        try:
            self.env.close()
            close_active_lift2_envs()
        finally:
            self.app.close()


def main() -> int:
    # The controller can preserve the blocked Python/native call boundary before
    # terminating this owned worker. No debugger or host-wide process inspection.
    faulthandler.enable(file=sys.stderr, all_threads=True)
    faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True)
    parser = argparse.ArgumentParser()
    parser.add_argument('--task-tmp', type=Path, required=True)
    task_tmp = parser.parse_args().task_tmp.resolve()
    from robolab.benchmark.landlock_exec import enter_task_tmp
    # The simulator needs its owned MPS socket and campaign files. Publish only
    # those exact mounts if they live under host /tmp; never expose host /tmp.
    bindings = {task_tmp.parent: task_tmp.parent}
    if os.environ.get('CUDA_MPS_PIPE_DIRECTORY'):
        pipe = Path(os.environ['CUDA_MPS_PIPE_DIRECTORY'])
        bindings[pipe] = pipe
    enter_task_tmp(task_tmp, bindings)
    os.environ['TMPDIR'] = '/tmp'
    tempfile.tempdir = '/tmp'
    resident: ResidentLift2Evaluator | None = None
    requests = sys.stdin
    try:
        for line in requests:
            request: dict[str, Any] = json.loads(line)
            request_id = str(request["request_id"])
            # Policy code is non-interactive. Its exit()/quit() may close stdin;
            # it must neither close nor consume the resident's request channel.
            policy_stdin = open(os.devnull, 'r')
            sys.stdin = policy_stdin
            try:
                frozen, passthrough = parse_frozen_command(list(request["command"]))
                if resident is None:
                    preparation_event(request_id, 'application_startup_started')
                    resident = ResidentLift2Evaluator(frozen, passthrough, task_tmp)
                    preparation_event(request_id, 'application_startup_finished')
                response = {"request_id": request_id, "status": "succeeded", "returncode": 0}
                if 'inspection' in request:
                    response['inspection'] = resident.inspect(frozen, passthrough, request['inspection'], request_id=request_id)
                else:
                    response.update(resident.run(frozen, passthrough, request_id=request_id))
            except RuntimeError as exc:
                if str(exc) == "PERSISTENT_FINGERPRINT_CHANGED":
                    response = {"request_id": request_id, "status": "recycle"}
                elif "remote procedural call between the MPS server and the MPS client failed" in str(exc):
                    # Isaac can lose its MPS client context while resetting an
                    # episode.  The resident is no longer safe to reuse, but
                    # this is an infrastructure boundary failure, not a
                    # policy result.  Let the owner recycle this resident and
                    # retry the same request once.
                    response = {"request_id": request_id, "status": "recycle",
                                "returncode": 1, "error": str(exc)}
                else:
                    traceback.print_exc()
                    response = {"request_id": request_id, "status": "failed", "returncode": 1, "error": str(exc), "fatal": True}
            except BaseException as exc:
                traceback.print_exc()
                response = {"request_id": request_id, "status": "failed", "returncode": 1, "error": f"{type(exc).__name__}: {exc}", "fatal": True}
            finally:
                sys.stdin = requests
                policy_stdin.close()
            print(RESULT_PREFIX + json.dumps(response, sort_keys=True), flush=True)
            if response.get("status") == "recycle" or response.get("fatal"):
                break
    finally:
        if resident is not None:
            resident.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

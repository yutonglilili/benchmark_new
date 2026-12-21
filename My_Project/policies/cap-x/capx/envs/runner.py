"""Trial orchestration for CaP-X environments.

Handles batch execution, parallel worker dispatch, retry logic, and
wall-clock timeouts for running code-generation trials.  The actual
single-trial execution lives in :mod:`capx.envs.trial`.
"""

from __future__ import annotations

import functools
import json
import os
import signal
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tqdm import tqdm

from capx.envs.configs.instantiate import instantiate
from capx.envs.tasks.base import CodeExecutionEnvBase
from capx.envs.timeouts import (
    TRIAL_TIMEOUT_SECONDS,
    TrialTimeout,
    clear_trial_timeout,
    in_simulation_step,
    mark_trial_timed_out,
)
from capx.envs.trial import (
    _annotate_code_blocks,
    _build_log_lines,
    _finalize_streaming_video,
    _run_single_trial,
    _trial_video_dir,
)
from capx.utils.launch_utils import (
    TrialSummary,
    _print_and_save_summary,
    _save_trial_artifacts,
    run_server_proc,
)
from capx.utils.parallel_eval import run_parallel_with_setup
from capx.utils.video_utils import _write_video

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_TRIAL_RETRIES = 3


# ---------------------------------------------------------------------------
# API server helpers
# ---------------------------------------------------------------------------

def _start_api_servers(
    api_servers: list | None, wait_timeout: float = 120.0
) -> list:
    """Launch any API server sub-processes defined in the config.

    Skips servers whose port is already in use (e.g. started externally).
    After launching, waits until all servers are accepting connections.
    """
    import socket
    import time

    procs = []
    ports_to_wait: list[tuple[str, int]] = []
    if api_servers is not None:
        for api_server in api_servers:
            port = api_server.get("port")
            host = api_server.get("host", "127.0.0.1")
            if port is not None:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    if s.connect_ex((host, int(port))) == 0:
                        print(f"API server on {host}:{port} already running, skipping")
                        continue
            proc = run_server_proc(api_server)
            procs.append(proc)
            print(f"API server {api_server} started")
            if port is not None:
                ports_to_wait.append((host, int(port)))

    # Wait for all launched servers to accept connections
    if ports_to_wait:
        deadline = time.time() + wait_timeout
        for host, port in ports_to_wait:
            while time.time() < deadline:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    if s.connect_ex((host, port)) == 0:
                        print(f"API server on {host}:{port} is ready")
                        break
                time.sleep(1.0)
            else:
                print(f"WARNING: API server on {host}:{port} not ready after {wait_timeout}s")

    return procs


def _stop_api_servers(server_procs: list) -> None:
    """Terminate API server sub-processes."""
    for proc in server_procs:
        proc.terminate()
        proc.join(timeout=5.0)


# ---------------------------------------------------------------------------
# Output directory setup
# ---------------------------------------------------------------------------

def _setup_output_dir(args, config: dict[str, Any]) -> None:
    """Create and normalize the output directory path.

    Inserts the model name into the output path so that results from
    different models are stored separately.
    """
    if args.use_oracle_code:
        args.model = "oracle"
    if config["output_dir"]:
        parts = config["output_dir"].split("/")
        parts.insert(-1, str(args.model).replace("/", "_"))
        new_out_dir = "/".join(parts)
        Path(new_out_dir).mkdir(parents=True, exist_ok=True)
        config["output_dir"] = new_out_dir


# ---------------------------------------------------------------------------
# Headless trial runner
# ---------------------------------------------------------------------------

def _run_headless_trials(
    args,
    env_factory: dict[str, Any],
    config: dict[str, Any],
    start_time: float,
) -> None:
    """Run all trials in headless CLI mode, then print a summary.

    Dispatches to parallel or sequential execution depending on ``num_workers``.
    """
    if config["total_trials"] <= 0:
        print("No trials requested; exiting.")
        return

    if config["record_video"] and not config["output_dir"]:
        raise ValueError("record_video requires --output-dir to save generated videos")

    _setup_output_dir(args, config)

    # Determine which trials to run (supports resume)
    trial_ids = list(range(1, config["total_trials"] + 1))
    if config.get("resume_idx") is not None:
        trial_ids = list(range(config["resume_idx"], config["total_trials"] + 1))

    # Execute trials
    if config["num_workers"] > 1:
        setup_fn = functools.partial(_worker_setup, env_factory=env_factory)
        trial_fn = functools.partial(_run_single_trial_worker, args=args, config=config)
        summaries = run_parallel_with_setup(
            trial_ids,
            num_workers=config["num_workers"],
            setup_fn=setup_fn,
            trial_fn=trial_fn,
            teardown_fn=_worker_teardown,
        )
    else:
        summaries = _run_trial_batch(trial_ids, args=args, env_factory=env_factory, config=config)

    summaries.sort(key=lambda s: s.trial)
    _print_and_save_summary(summaries, args, config, start_time)

    # Write completion flag
    os.makedirs(os.path.join(config["output_dir"], "aaa_done_flag"), exist_ok=True)
    with open(os.path.join(config["output_dir"], "aaa_done_flag", "aaa_done_flag.txt"), "w") as f:
        f.write("1")


# ---------------------------------------------------------------------------
# Worker setup and trial dispatch
# ---------------------------------------------------------------------------

def _worker_setup(*, env_factory: dict[str, Any]) -> tuple[Any, str | None]:
    """Create the environment once per parallel worker.

    Returns:
        Tuple of (environment, multi_turn_prompt).
    """
    env = instantiate(env_factory)
    multi_turn_prompt = env_factory["cfg"].get("multi_turn_prompt", None)
    return (env, multi_turn_prompt)


def _run_single_trial_worker(
    state: tuple[Any, str | None],
    trial: int,
    *,
    args,
    config: dict[str, Any],
) -> TrialSummary:
    """Run a single trial using pre-initialized worker state (for parallel mode)."""
    env, multi_turn_prompt = state
    return _run_trial_with_retries(env, trial, args, config, multi_turn_prompt)


def _worker_teardown(state: tuple[Any, str | None]) -> None:
    """Close a parallel worker's environment after its complete trial batch."""

    env, _ = state
    env.close()


def _run_trial_with_retries(
    env: CodeExecutionEnvBase,
    trial: int,
    args,
    config: dict[str, Any],
    multi_turn_prompt: str | None,
) -> TrialSummary:
    """Attempt a trial up to the configured timeout-attempt limit."""
    if os.environ.get("CAPX_REPLAY_SOURCE") or os.environ.get("CAPX_BOUNDED_ROUNDS") == "1":
        from robolab.tasks.combo_skill_tasks.progress_recording import active_combo_result
        if os.environ.get("CAPX_REPLAY_SOURCE"):
            from capx.envs.replay_trial import run
        else:
            from capx.envs.bounded_trial import run
        # Include the last reached milestones on a watchdog timeout as well.
        summary = _run_single_trial_with_timeout(
            env, trial, args, config, multi_turn_prompt,
            timeout_s=TRIAL_TIMEOUT_SECONDS, trial_runner=run,
        )
        summary.progress = active_combo_result(bool(summary.task_completed))
        return summary
    configured_attempts = config.get("max_trial_attempts")
    if configured_attempts is None:
        max_attempts = MAX_TRIAL_RETRIES
    else:
        if isinstance(configured_attempts, bool) or not isinstance(configured_attempts, int):
            raise TypeError("max_trial_attempts must be an integer")
        if configured_attempts < 1:
            raise ValueError("max_trial_attempts must be at least 1")
        max_attempts = configured_attempts

    for attempt in range(max_attempts):
        try:
            is_last_attempt = attempt == max_attempts - 1
            summary = _run_single_trial_with_timeout(
                env=env,
                trial=trial,
                args=args,
                config=config,
                multi_turn_prompt=multi_turn_prompt,
                timeout_s=TRIAL_TIMEOUT_SECONDS,
                raise_on_timeout=not is_last_attempt,
            )
            summary.attempts = attempt + 1
            return summary
        except TrialTimeout:
            if not is_last_attempt:
                print(f"Trial {trial} timed out (attempt {attempt + 1}/{max_attempts}). Retrying...")

    # All retries exhausted
    return TrialSummary(
        trial=trial,
        success=False,
        reward=0.0,
        terminated=False,
        truncated=True,
        sandbox_rc=1,
        log=f"Trial {trial} failed after {max_attempts} timeout attempt(s)",
        task_completed=False,
        code_path=None,
        num_regenerations=0,
        num_finishes=0,
        num_code_blocks=0,
        attempts=max_attempts,
    )


def _run_trial_batch(
    trial_ids: Iterable[int],
    *,
    args,
    env_factory: dict[str, Any],
    config: dict[str, Any],
) -> list[TrialSummary]:
    """Run a batch of trials sequentially (single-worker mode).

    Creates one environment instance and reuses it for all trials.
    """
    trial_indices = list(trial_ids)
    if not trial_indices:
        return []

    # OmniGibson / Isaac Sim reads sys.argv and can crash on unknown flags.
    # Strip our CLI args while instantiating the env.
    original_sys_argv = sys.argv[:]
    try:
        sys.argv = sys.argv[:1]
        env = instantiate(env_factory)
    finally:
        sys.argv = original_sys_argv

    multi_turn_prompt = env_factory["cfg"].get("multi_turn_prompt", None)

    try:
        summaries: list[TrialSummary] = []
        # A benchmark worker runs one seed. Creating tqdm for it would start
        # a multiprocessing resource tracker and allocate a process-shared lock.
        trials = trial_indices if len(trial_indices) == 1 else tqdm(trial_indices, desc="Running Trials")
        for trial in trials:
            summary = _run_trial_with_retries(env, trial, args, config, multi_turn_prompt)
            summaries.append(summary)

        summaries.sort(key=lambda s: s.trial)
        return summaries
    finally:
        env.close()


# ---------------------------------------------------------------------------
# Timeout wrapper
# ---------------------------------------------------------------------------

def _run_single_trial_with_timeout(
    env: CodeExecutionEnvBase,
    trial: int,
    args,
    config: dict[str, Any],
    multi_turn_prompt: str | None,
    timeout_s: float,
    raise_on_timeout: bool = False,
    trial_runner=None,
) -> TrialSummary:
    """Run a single trial with a wall-clock timeout via SIGALRM."""
    timeout_seconds = max(1, int(timeout_s))
    timed_out = False
    timeout_timing_written = False

    def _record_watchdog_timing() -> None:
        nonlocal timeout_timing_written
        if timeout_timing_written:
            return
        started_at = partial_artifacts.get("trial_started_at")
        if started_at is None:
            return
        timing_root = Path(config.get("output_dir", "")) / "timing"
        timing_file = timing_root / "execution.jsonl"
        if not timing_file.exists():
            return
        try:
            ended_at = time.time()
            duration = ended_at - float(started_at)
            existing = [json.loads(line) for line in timing_file.read_text().splitlines() if line.strip()]
            open_generations = {}
            closed_generations = set()
            open_executions = {}
            closed_executions = set()
            for event in existing:
                key = (event.get("attempt"), event.get("generation"))
                if event.get("event") == "generation_start":
                    open_generations[key] = event
                elif event.get("event") == "generation_end":
                    closed_generations.add(key)
                elif event.get("event") == "code_start":
                    open_executions[(event.get("attempt"), event.get("index"))] = event
                elif event.get("event") == "code_end":
                    closed_executions.add((event.get("attempt"), event.get("index")))
            with timing_file.open("a", encoding="utf-8") as stream:
                for key, event in open_generations.items():
                    if key not in closed_generations:
                        stream.write(json.dumps({
                            "event": "generation_end",
                            "time": ended_at,
                            "attempt": event.get("attempt"),
                            "kind": event.get("kind"),
                            "generation": event.get("generation"),
                            "status": "timeout",
                            "duration_s": ended_at - float(event.get("started_at", event.get("time", ended_at))),
                            "ended_at": ended_at,
                        }) + "\n")
                for key, event in open_executions.items():
                    if key not in closed_executions:
                        stream.write(json.dumps({
                            "event": "code_end",
                            "time": ended_at,
                            "attempt": event.get("attempt"),
                            "index": event.get("index"),
                            "generation": event.get("generation"),
                            "duration_s": ended_at - float(event.get("time", ended_at)),
                            "status": "timeout",
                        }) + "\n")
                stream.write(json.dumps({
                    "event": "trial_end",
                    "time": ended_at,
                    "attempt": "watchdog",
                    "duration_s": duration,
                    "status": "timeout",
                    "trial": trial,
                }) + "\n")
            events = [json.loads(line) for line in timing_file.read_text().splitlines() if line.strip()]
            timing_root.joinpath("timing_summary.json").write_text(json.dumps({
                "schema": "capx_timing_v1",
                "status": "timeout",
                "trial": trial,
                "trial_duration_s": duration,
                "generations": [e for e in events if e.get("event") == "generation_end"],
                "code_deliveries": [e for e in events if e.get("event") == "code_delivered"],
                "executions": [e for e in events if e.get("event") == "code_end"],
            }, indent=2) + "\n")
            timeout_timing_written = True
        except (OSError, ValueError):
            pass

    def _timeout_handler(signum: int, frame) -> None:  # type: ignore[override]
        nonlocal timed_out
        timed_out = True
        _record_watchdog_timing()
        message = f"Trial {trial} exceeded {timeout_seconds} seconds"
        mark_trial_timed_out(message)
        if not in_simulation_step():  # The guarded step propagates it after PhysX returns.
            raise TrialTimeout(message)

    previous_handler = signal.signal(signal.SIGALRM, _timeout_handler)
    clear_trial_timeout()
    # Reset can include simulator/JIT initialisation and is deliberately
    # outside the trial budget.  _run_single_trial arms this alarm after
    # env.reset() has completed.
    def _arm_after_reset() -> None:
        signal.alarm(timeout_seconds)
        status_path = os.environ.get("CAPX_STAGE_STATUS")
        if status_path:
            path = Path(status_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "phase": "trial",
                "status": "running",
                "initialized_at": time.time(),
                "deadline": time.time() + timeout_seconds,
            }
            temporary = path.with_name(path.name + ".initializing.tmp")
            temporary.write_text(json.dumps(payload), encoding="utf-8")
            temporary.replace(path)
    def _finish_trial_timeout(*, expired: bool = False) -> None:
        # No robot or model work remains. The parent must not kill a worker
        # while it saves a completed or timed-out trial.
        signal.alarm(0)
        if timed_out and not expired:
            raise TrialTimeout(f"Trial {trial} exceeded {timeout_seconds} seconds")
        if status_path:
            path = Path(status_path)
            status = json.loads(path.read_text())
            status.update(status="timed_out" if expired else "finished", finished_at=time.time())
            temporary = path.with_suffix(".finished.tmp")
            temporary.write_text(json.dumps(status), encoding="utf-8")
            temporary.replace(path)

    partial_artifacts: dict[str, Any] = {}
    config = dict(config)
    config["_arm_trial_timeout"] = _arm_after_reset
    config["_finish_trial_timeout"] = _finish_trial_timeout
    # Clear a status file left by an earlier interrupted process.  The parent
    # watchdog must treat simulator initialisation as an unbounded startup
    # phase until _arm_after_reset publishes the real post-reset deadline.
    status_path = os.environ.get("CAPX_STAGE_STATUS")
    if status_path:
        path = Path(status_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".startup.tmp")
        temporary.write_text(json.dumps({"phase": "trial", "status": "initializing"}), encoding="utf-8")
        temporary.replace(path)
    try:
        runner = trial_runner or _run_single_trial
        summary = runner(
            env, trial, args, config, multi_turn_prompt, partial_artifacts=partial_artifacts
        )
        # A generated program would have to catch BaseException explicitly to
        # swallow TrialTimeout.  Do not accept its eventual return as a valid
        # completion if that happens.
        if timed_out:
            raise TrialTimeout(f"Trial {trial} exceeded {timeout_seconds} seconds")
        return summary
    except BaseException as exc:
        is_timeout = timed_out or isinstance(exc, (TrialTimeout, TimeoutError))
        try:
            import requests as _requests
            is_timeout = is_timeout or isinstance(exc, _requests.exceptions.Timeout)
        except Exception:
            pass

        if not is_timeout:
            raise
        if not raise_on_timeout and os.environ.get("CAPX_BOUNDED_ROUNDS") == "1":
            _finish_trial_timeout(expired=True)

        # Native trial timing is append-only.  If the watchdog interrupts the
        # trial before _run_single_trial can emit its normal terminal event,
        # close the same timing stream with the reset-to-timeout duration.
        started_at = partial_artifacts.get("trial_started_at")
        timing_root = Path(config.get("output_dir", "")) / "timing"
        timing_file = timing_root / "execution.jsonl"
        if not timeout_timing_written and started_at is not None and timing_file.exists():
            try:
                with timing_file.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps({
                        "event": "trial_end",
                        "time": time.time(),
                        "attempt": "watchdog",
                        "duration_s": time.time() - float(started_at),
                        "status": "timeout",
                        "trial": trial,
                    }) + "\n")
                events = [json.loads(line) for line in timing_file.read_text().splitlines() if line.strip()]
                (timing_root / "timing_summary.json").write_text(json.dumps({
                    "schema": "capx_timing_v1",
                    "status": "timeout",
                    "trial": trial,
                    "trial_duration_s": time.time() - float(started_at),
                    "generations": [e for e in events if e.get("event") == "generation_end"],
                    "code_deliveries": [e for e in events if e.get("event") == "code_delivered"],
                    "executions": [e for e in events if e.get("event") == "code_end"],
                }, indent=2) + "\n")
            except (OSError, ValueError):
                pass
        if raise_on_timeout:
            raise TrialTimeout(f"Trial {trial} timed out") from exc

        print(f"Trial {trial} timed out after {timeout_seconds} seconds")
        return _build_timeout_summary(trial, timeout_seconds, partial_artifacts, config, exc)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous_handler)
        clear_trial_timeout()
        # The normal trial path drains the frame buffer after writing its
        # videos.  If anything escaped before that point (LLM/API failure,
        # timeout, Ctrl-C, simulator exception, etc.), preserve the frames
        # here before the next retry/reset clears them.
        _save_buffered_trial_video(env, trial, config, partial_artifacts)


def _save_buffered_trial_video(
    env: CodeExecutionEnvBase,
    trial: int,
    config: dict[str, Any],
    partial_artifacts: dict[str, Any],
) -> None:
    """Flush an unfinished trial's remaining frames to ``video_combined.mp4``.

    This is intentionally a no-op after a normally completed trial because
    the regular video saver has already consumed the frame buffer.  Keeping
    this at the timeout/exception boundary guarantees that every started
    recorded trial leaves a playable video, including failed trials.
    """
    if partial_artifacts.get("trial_video_saved"):
        return
    if not config.get("record_video") or not config.get("output_dir"):
        return
    if hasattr(env, "has_streaming_video_capture") and env.has_streaming_video_capture():
        info_step = dict(partial_artifacts.get("info_step") or {})
        if int(info_step.get("sandbox_rc", 1)) < 0:
            info_step["sandbox_rc"] = 1
        info_step.setdefault("sandbox_rc", 1)
        info_step.setdefault("task_completed", False)
        reward = float(partial_artifacts.get("reward", 0.0))
        base_dir = _trial_video_dir(config, trial, info_step, reward)
        _finalize_streaming_video(env, base_dir)
        partial_artifacts["trial_video_saved"] = True
        return
    if not hasattr(env, "get_video_frames"):
        return

    try:
        multi_camera = False
        frames = None
        if hasattr(env, "get_video_frames_by_camera"):
            candidate_frames = env.get_video_frames_by_camera(clear=False)
            if candidate_frames:
                frames = candidate_frames
                multi_camera = True
        if frames is None:
            frames = env.get_video_frames(clear=False)
        if not frames:
            return

        info_step = dict(partial_artifacts.get("info_step") or {})
        if int(info_step.get("sandbox_rc", 1)) < 0:
            info_step["sandbox_rc"] = 1
        info_step.setdefault("sandbox_rc", 1)
        info_step.setdefault("task_completed", False)
        reward = float(partial_artifacts.get("reward", 0.0))
        base_dir = _trial_video_dir(config, trial, info_step, reward)

        if isinstance(frames, dict):
            for camera_name, camera_frames in frames.items():
                if camera_frames:
                    camera_suffix = "" if camera_name == "rgb" else f"_{camera_name}"
                    _write_video(
                        camera_frames,
                        base_dir,
                        suffix=f"combined{camera_suffix}",
                    )
        else:
            _write_video(frames, base_dir, suffix="combined")

        if (
            not multi_camera
            and config.get("use_wrist_camera")
            and hasattr(env, "get_wrist_video_frames")
        ):
            wrist_frames = env.get_wrist_video_frames(clear=False)
            if wrist_frames:
                _write_video(wrist_frames, base_dir, suffix="combined_wrist")
                env.get_wrist_video_frames(clear=True)
        if multi_camera:
            env.get_video_frames_by_camera(clear=True)
        else:
            env.get_video_frames(clear=True)
    except Exception as exc:
        # Video diagnostics must never hide the original trial result/error.
        print(f"WARNING: Failed to save fallback video for trial {trial}: {exc}")


def _build_timeout_summary(
    trial: int,
    timeout_seconds: int,
    pa: dict[str, Any],
    config: dict[str, Any],
    exc: BaseException,
) -> TrialSummary:
    """Build a TrialSummary from partial artifacts after a timeout."""
    raw_code = pa.get("raw_code", "")
    code_blocks = pa.get("code_blocks", [])
    code_block_metadata = pa.get("code_block_metadata", [])
    final_code = _annotate_code_blocks(code_blocks, code_block_metadata)

    info_step = pa.get("info_step", {"sandbox_rc": 1, "stdout": "", "stderr": str(exc)})
    if info_step.get("stderr") == "":
        info_step["stderr"] = str(exc)
    else:
        info_step["stderr"] += f"\n\nTimeout Error: {exc}"

    reward = pa.get("reward", 0.0)
    terminated = pa.get("terminated", False)
    truncated = pa.get("truncated", False)
    num_regenerations = pa.get("num_regenerations", 0)
    num_finishes = pa.get("num_finishes", 0)
    num_code_blocks = pa.get("num_code_blocks", len(code_blocks))

    log_lines = _build_log_lines(
        final_code, info_step, reward, terminated, truncated,
        num_regenerations, num_finishes, num_code_blocks,
        prefix=f"Trial {trial} timed out after {timeout_seconds} seconds.",
    )

    code_path = _save_trial_artifacts(
        config, trial,
        sandbox_rc=1,
        reward=reward,
        task_completed=info_step.get("task_completed", False),
        final_code=final_code,
        raw_code=raw_code,
        all_responses=pa.get("all_responses", []),
        log_lines=log_lines,
        visual_feedback_imgs=pa.get("visual_feedback_imgs", []),
        ensemble_data=pa.get("ensemble_data"),
        multiturn_ensemble_data=pa.get("multiturn_ensemble_data", []),
    )

    return TrialSummary(
        trial=trial,
        success=False,
        reward=reward,
        terminated=terminated,
        truncated=truncated,
        sandbox_rc=1,
        log="\n".join(log_lines),
        task_completed=info_step.get("task_completed", False),
        code_path=code_path,
        num_regenerations=num_regenerations,
        num_finishes=num_finishes,
        num_code_blocks=num_code_blocks,
    )

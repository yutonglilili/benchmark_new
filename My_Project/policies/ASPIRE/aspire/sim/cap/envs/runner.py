# SPDX-FileCopyrightText: Copyright (c) 2026 Max Fu
# SPDX-License-Identifier: MIT
#
# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Trial orchestration for ASPIRE environments.

Handles batch execution, parallel worker dispatch, retry logic, and
wall-clock timeouts for running code-generation trials.  The actual
single-trial execution lives in :mod:`aspire.sim.cap.envs.trial`.
"""

from __future__ import annotations

import functools
import os
import signal
import sys
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tqdm import tqdm

from aspire.sim.cap.envs.configs.instantiate import instantiate
from aspire.sim.cap.envs.tasks.base import CodeExecutionEnvBase
from aspire.sim.cap.envs.trial import (
    _annotate_code_blocks,
    _build_log_lines,
    _run_single_trial,
    _save_turn_and_combined_videos,
    _save_trial_video,
    _save_trial_trace,
)
from aspire.sim.cap.utils.launch_utils import (
    TrialSummary,
    _print_and_save_summary,
    _save_trial_artifacts,
    run_server_proc,
)
from aspire.sim.cap.utils.parallel_eval import run_parallel_with_setup

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

def _positive_env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    value = default if raw is None else int(raw)
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


TRIAL_TIMEOUT_SECONDS = _positive_env_int("ASPIRE_TRIAL_TIMEOUT_SECONDS", 1000)
MAX_TRIAL_RETRIES = _positive_env_int("ASPIRE_MAX_TRIAL_ATTEMPTS", 2)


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
            result_watchdog_s=TRIAL_TIMEOUT_SECONDS * 3,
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


def _run_trial_with_retries(
    env: CodeExecutionEnvBase,
    trial: int,
    args,
    config: dict[str, Any],
    multi_turn_prompt: str | None,
) -> TrialSummary:
    """Run a trial with a soft wall-clock timeout, retrying on timeout only.

    Each attempt gets its own TRIAL_TIMEOUT_SECONDS budget. Non-timeout
    outcomes (success, legitimate failure) return immediately. Timed-out
    attempts are retried up to MAX_TRIAL_RETRIES total attempts; the final
    attempt's summary is returned regardless of outcome."""
    summary: TrialSummary | None = None
    for attempt in range(1, MAX_TRIAL_RETRIES + 1):
        summary = _run_single_trial_with_timeout(
            env=env,
            trial=trial,
            args=args,
            config=config,
            multi_turn_prompt=multi_turn_prompt,
            timeout_s=TRIAL_TIMEOUT_SECONDS,
        )
        if not summary.timed_out:
            return summary
        if attempt < MAX_TRIAL_RETRIES:
            print(f"Trial {trial}: timeout on attempt {attempt}/{MAX_TRIAL_RETRIES}, retrying")
    assert summary is not None
    return summary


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

    summaries: list[TrialSummary] = []
    for trial in tqdm(trial_indices, desc="Running Trials"):
        summary = _run_trial_with_retries(env, trial, args, config, multi_turn_prompt)
        summaries.append(summary)

    summaries.sort(key=lambda s: s.trial)
    return summaries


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
    execution_activity_callback=None,
    cancellation_signal=None,
) -> TrialSummary:
    """Run a single trial with a cumulative policy-execution timeout.

    When the deadline elapses, the environment interrupts policy execution.
    Lift2 checks cancellation at RPC and synchronous simulation boundaries;
    in-process environments use a main-thread interrupt. The trial catches
    it, saves a failure-marked artifact folder via _build_timeout_summary,
    and returns a TrialSummary with success=False so the worker loop can
    proceed to the next trial. Artifact finalization has its own supervisor
    deadline; exhausting the execution budget must not kill its writer.

    Caveat: if the trial is inside a C extension (numpy/BLAS, MuJoCo step,
    cuRobo), the KeyboardInterrupt is queued until that call returns, so
    real wall-clock duration can exceed timeout_s by the length of the C
    call. The parent result-watchdog in parallel_eval acts as a nuclear
    backstop for genuinely hung workers.
    """
    timeout_seconds = max(1, int(timeout_s))
    timed_out = threading.Event()
    cancel = threading.Event()
    execution_active = threading.Event()
    execution_complete = threading.Event()
    env.policy_timeout_event = timed_out
    budget_lock = threading.Lock()
    remaining = float(timeout_seconds)
    active_since = None

    def request_timeout():
        if not timed_out.is_set():
            env.request_policy_timeout()

    def check_budget():
        with budget_lock:
            exhausted = active_since is not None and time.monotonic() - active_since >= remaining
        if exhausted:
            request_timeout()

    def activity(active):
        nonlocal remaining, active_since
        with budget_lock:
            if active:
                active_since = time.monotonic()
                execution_active.set()
            else:
                if active_since is not None:
                    remaining -= time.monotonic() - active_since
                active_since = None
                execution_active.clear()
        if execution_activity_callback is not None:
            execution_activity_callback(active)

    # Synchronous checks at RPC/physics boundaries enforce the actual deadline,
    # independent of watchdog scheduling. The thread also stops a policy that
    # is waiting/computing without issuing another robot API request.
    previous_check = getattr(env, '_policy_budget_check', None)
    env._policy_budget_check = check_budget
    previous_handler = None
    if cancellation_signal is not None:
        previous_handler = signal.signal(cancellation_signal, lambda *_: (
            request_timeout() if execution_active.is_set() and not execution_complete.is_set() else None
        ))

    def _watchdog() -> None:
        # Charge only time spent inside env.step(code). Reset, observation
        # preparation, model calls, replay feedback, and artifact/video I/O
        # are infrastructure work. Multi-turn trials may enter env.step more
        # than once, so accumulate active intervals instead of keeping one
        # wall-clock deadline running between code blocks.
        while not execution_complete.is_set() and not cancel.is_set():
            if not execution_active.wait(0.05):
                continue
            check_budget()
            if timed_out.is_set():
                return
            cancel.wait(0.01)

    watchdog = threading.Thread(target=_watchdog, daemon=True)
    watchdog.start()
    partial_artifacts: dict[str, Any] = {
        "execution_active_event": execution_active,
        "execution_activity_callback": activity,
        "execution_complete_event": execution_complete,
    }
    try:
        return _run_single_trial(
            env, trial, args, config, multi_turn_prompt, partial_artifacts=partial_artifacts
        )
    except KeyboardInterrupt:
        if not timed_out.is_set():
            raise
        execution_complete.set()
        signal.alarm(0)
        exc = TimeoutError(
            f"Trial {trial} exceeded {timeout_seconds}s policy-code execution limit"
        )
        if raise_on_timeout:
            raise exc from None
        try:
            return _build_timeout_summary(
                trial, timeout_seconds, partial_artifacts, config, exc
            )
        except Exception as save_err:
            return TrialSummary(
                trial=trial,
                success=False,
                reward=0.0,
                terminated=False,
                truncated=True,
                sandbox_rc=1,
                log=f"Trial {trial} timed out after {timeout_seconds}s; artifact save failed: {save_err}",
                task_completed=False,
                code_path=None,
                num_regenerations=0,
                num_finishes=0,
                num_code_blocks=0,
                timed_out=True,
            )
    finally:
        cancel.set()
        watchdog.join()
        env.policy_timeout_event = None
        env._policy_budget_check = previous_check
        if cancellation_signal is not None:
            signal.signal(cancellation_signal, previous_handler)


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

    env = pa.get("env")
    info_step = dict(pa.get("info_step", {"sandbox_rc": 1, "stdout": "", "stderr": ""}))
    info_step.update(getattr(env, "last_execution_output", {}))
    info_step["sandbox_rc"] = 1
    if info_step.get("stderr") == "":
        info_step["stderr"] = str(exc)
    else:
        info_step["stderr"] += f"\n\nTimeout Error: {exc}"

    reward = pa.get("reward", 0.0)
    terminated = pa.get("terminated", False)
    truncated = True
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

    _save_trial_trace(env, code_path)
    if env is not None:
        info_step["sandbox_rc"] = 1
        recording_frames = pa.get("recording_frames", False)
        turn_frame_ranges = pa.get("turn_frame_ranges", [])
        if recording_frames and turn_frame_ranges:
            _save_turn_and_combined_videos(
                env, config, trial, info_step, reward, turn_frame_ranges,
            )
        else:
            _save_trial_video(env, config, trial, info_step, reward, num_code_blocks)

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
        timed_out=True,
    )

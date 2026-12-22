#!/usr/bin/env python3
"""Run Qwen CaP-X pilots across four evaluation GPUs and model endpoints.

The default wave contains all eight evaluation seeds for five representative
numbered single-skill tasks (40 trials).  The controller gives each of GPUs 2, 3, 4, and 5 four
worker slots and can route each GPU slot to a different Qwen endpoint.  Each
child is isolated to one CUDA device and one output directory.
"""

from __future__ import annotations

import argparse
import atexit
import concurrent.futures
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from typing import Iterable


_ACTIVE_PROCESSES: set[subprocess.Popen] = set()
_ACTIVE_PROCESSES_LOCK = threading.Lock()
_STOP_REQUESTED = threading.Event()


def _reap_stalled_process(process) -> None:
    process.wait()
    with _ACTIVE_PROCESSES_LOCK:
        _ACTIVE_PROCESSES.discard(process)


def _watchdog_stalled(status, now):
    deadline = status.get("deadline")
    return (status.get("status") == "running" and deadline is not None
            and now > float(deadline) + 15.0)


def _kill_stalled_process(process, output_dir, status) -> int:
    # Persist the diagnosis BEFORE touching a possibly uninterruptible process.
    failure = {"reason": "trial watchdog expired before native process unwound", "stage": status,
               "pid": process.pid, "observed_at": time.time()}
    # The native process may be killed before its normal trial summary is
    # flushed.  Capture the last atomic progress checkpoint so regeneration
    # counts and other completed steps remain auditable after a watchdog kill.
    progress_path = output_dir / "trial-progress.json"
    if progress_path.exists():
        try:
            failure["trial_progress"] = json.loads(progress_path.read_text())
        except (OSError, ValueError) as exc:
            failure["trial_progress_read_error"] = str(exc)
    target = output_dir / "infrastructure-failure.json"
    target.write_text(json.dumps(failure))
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # Exit between poll and kill is harmless.
    try:
        process.wait(timeout=5)
        # 124 is the controller's explicit timeout result.  Preserve the
        # distinction from infrastructure failures and signal exits.
        return 124
    except subprocess.TimeoutExpired:
        failure["cleanup"] = "reap_pending_after_sigkill"
        target.write_text(json.dumps(failure))
        # Do not reuse capacity while an unreaped worker may still own GPU state.
        _STOP_REQUESTED.set()
        threading.Thread(target=_reap_stalled_process, args=(process,), daemon=True).start()
        return 124


def _terminate_active_processes() -> None:
    _STOP_REQUESTED.set()
    with _ACTIVE_PROCESSES_LOCK:
        processes = list(_ACTIVE_PROCESSES)
    for process in processes:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    settlement_deadline = time.monotonic() + 60
    for process in processes:
        try:
            process.wait(timeout=max(.1, settlement_deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                threading.Thread(target=_reap_stalled_process, args=(process,), daemon=True).start()


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
from robolab.benchmark.cuda_mps import MpsPool, gpu_environment, cleanup_on_exit
from robolab.benchmark.unified import capx_protocol, capx_trial_environment

GPUS = tuple(int(x) for x in os.environ.get("CAPX_GPUS", "2,3,4,5").split(",") if x.strip())
WORKERS_PER_GPU = int(os.environ.get("CAPX_WORKERS_PER_GPU", "4"))
QWEN_ENDPOINTS = tuple(
    value.strip()
    for value in os.environ.get("CAPX_QWEN_ENDPOINTS", "").split(",")
    if value.strip()
)
QWEN_SERVED_MODELS = tuple(
    value.strip()
    for value in os.environ.get("CAPX_QWEN_SERVED_MODELS", "").split(",")
    if value.strip()
)
TASKS = (
    (
        "task_03",
        "robolab/tasks/single_skill_tasks/task_03_banana_plate.py",
        "assets/optimized_single_skill_tasks/Task_03_banana_plate/seeds/manifest.json",
    ),
    (
        "task_04",
        "robolab/tasks/single_skill_tasks/task_04_bowl_basket.py",
        "assets/optimized_single_skill_tasks/Task_04_bowl_basket/seeds/manifest.json",
    ),
    (
        "task_17",
        "robolab/tasks/single_skill_tasks/task_17_open_airfryerA.py",
        "assets/optimized_single_skill_tasks/Task_17_open_airfryerA/seeds_joint_limits_v3/manifest.json",
    ),
    (
        "task_06",
        "robolab/tasks/single_skill_tasks/task_06_open_doorA1.py",
        "assets/optimized_single_skill_tasks/Task_06_open_doorA1/seeds_joint_limits_v3/manifest.json",
    ),
    (
        "task_01",
        "robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py",
        "assets/optimized_single_skill_tasks/Task_01_nav2_microwave/seeds/manifest.json",
    ),
)
SEEDS = tuple(
    int(value)
    for value in os.environ.get("CAPX_SEEDS", "9,10,11,12,13,14,15,16").split(",")
    if value.strip()
)

_FATAL_LOG_MARKERS = (
    "CUDA out of memory",
    "CUDA error: out of memory",
    "Terminated with error:",
    "Read timed out",
    "HTTP 400",
    "HTTP 500",
)


def _validate_finished_job(
    output_dir: Path, log_path: Path, seed_id: int, model: str
) -> tuple[bool, str]:
    """Reject evaluator failures that its shell wrapper reports as exit code 0."""
    log_text = log_path.read_text(errors="ignore") if log_path.exists() else ""
    markers = _FATAL_LOG_MARKERS
    if (output_dir / "stage-status.json").exists():
        # A bounded round may recover from a model request timeout; its final
        # result is authoritative. CUDA/process failures remain infrastructure errors.
        markers = _FATAL_LOG_MARKERS[:3]
    matched = [marker for marker in markers if marker in log_text]
    if matched:
        return False, f"fatal log marker: {matched[0]}"

    # Mirror the native runner's model namespace. Never scan sibling trials
    # (possibly still being written) or accept another model's result on resume.
    result_path = output_dir.parent / model.replace("/", "_") / output_dir.name / "benchmark_results.json"
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        tasks = result["tasks"]
        if (result["architecture"] != "capx" or result["model"] != model
                or result["benchmark_seed"]["seed_id"] != seed_id
                or result["trial_count"] != 1 or len(tasks) != 1):
            return False, f"{result_path}: mismatched CAP-X result"
        task, = tasks
        binding=output_dir/'series-job.json'
        if binding.exists():
            expected=json.loads(binding.read_text())
            scene=result['benchmark_seed']['seed_scene']
            if (task!=expected['task_name'] or not scene or Path(scene).resolve()!=Path(expected['scene']).resolve()
                    or expected['model']!=model or result.get('ensemble_mode')!='single_sample'):
                return False,f'{result_path}: wrong Frozen model, task or scene'
        trial, = tasks[task]["trials"]
        if trial["instance_id"] != seed_id or trial["task"] != task:
            return False, f"{result_path}: mismatched trial"
    except (OSError, KeyError, TypeError, ValueError) as exc:
        return False, f"{result_path}: invalid CAP-X result: {exc}"
    return True, str(result_path)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=("Qwen3.8-27B",))
    parser.add_argument("--output-root", default="/data-training/lyt/outputs/capx_qwen_5_tasks")
    parser.add_argument("--service-config", default="configs/agent_tools/services_local_models.yaml")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--tasks",
        nargs="+",
        default=None,
        help="Task IDs to run (default: all tasks in TASKS).",
    )
    parser.add_argument("evaluation_args", nargs=argparse.REMAINDER)
    return parser.parse_args()


def _jobs(
    model: str, output_root: Path, selected_tasks: set[str] | None = None
) -> list[tuple[str, str, str, int, Path]]:
    jobs = []
    for task_id, task_file, seed_file in TASKS:
        if selected_tasks is not None and task_id not in selected_tasks:
            continue
        for seed_id in SEEDS:
            resume_root = os.environ.get("CAPX_QWEN_RESUME_ROOT", "").strip()
            if resume_root:
                old_log = Path(resume_root) / model / task_id / f"seed_{seed_id}" / "pilot.log"
                if old_log.exists():
                    text = old_log.read_text(errors="ignore")
                    if ("Task Completed:" in text and "Arrearage" not in text
                            and "Read timed out" not in text and "HTTP 400" not in text):
                        continue
            output_dir = output_root / model / task_id / f"seed_{seed_id}"
            jobs.append((task_id, task_file, seed_file, seed_id, output_dir))
    return jobs


def _run_job(
    model: str,
    job: tuple[str, str, str, int, Path],
    gpu: int,
    qwen_endpoint: str | None,
    qwen_served_model: str | None,
    service_config: str,
    extra_args: Iterable[str],
    dry_run: bool,
    *,
    model_provider: str = "qwen",
    benchmark_model_config: dict | None = None,
    base_environment: dict[str, str] | None = None,
) -> int:
    task_id, task_file, seed_file, seed_id, output_dir = job
    if _STOP_REQUESTED.is_set():
        return 130
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
    env = dict(base_environment) if base_environment is not None else os.environ.copy()
    # Bind the actual task for both the standalone launcher and controller jobs.
    env.update(capx_trial_environment(capx_protocol(task_file)))
    qwen_thinking = env.get("CAPX_QWEN_ENABLE_THINKING", "true")
    qwen_thinking_budget = env.get("CAPX_QWEN_THINKING_BUDGET", env.get("DSH_QWEN_THINKING_BUDGET", "4096"))
    qwen_reasoning_effort = env.get("CAPX_QWEN_REASONING_EFFORT", "low").strip()
    qwen_timeout = env.get("CAPX_MODEL_REQUEST_TIMEOUT_SECONDS", "200")
    # Completion length is a model-serving parameter.  Keep the benchmark's
    # original 20480-token default unless a capacity run explicitly overrides it.
    model_max_tokens = env.get("QWEN_MAX_TOKENS", "20480")
    env.update(
        {
            "ROBOLAB_ENV_LOADED": "1",
            "CAPX_MODEL_PROVIDER": model_provider,
            "QWEN_MODEL": model,
            "ARCHITECTURE": "capx",
            "TASK_FILE": str(PROJECT_ROOT / task_file),
            "SEED_FILE": str(PROJECT_ROOT / seed_file),
            "SEED_ID": str(seed_id),
            "TOTAL_TRIALS": "1",
            "SERVICE_CONFIG": str(PROJECT_ROOT / service_config),
            "MAX_TRIAL_ATTEMPTS": env["CAPX_MAX_TRIAL_ATTEMPTS"],
            "MAX_TOKENS": model_max_tokens,
            "TEMPERATURE": "1.0",
            "CAPX_MODEL_REQUEST_TIMEOUT_SECONDS": qwen_timeout,
            "CAPX_QWEN_ENABLE_THINKING": qwen_thinking,
            "CAPX_QWEN_THINKING_BUDGET": qwen_thinking_budget,
            "CAPX_QWEN_REASONING_EFFORT": qwen_reasoning_effort,
            "REASONING_EFFORT": qwen_reasoning_effort or "low",
            "EVALUATION_MODE": env.get("ROBOLAB_BENCHMARK_EVALUATION_MODE", "fast"),
            "RECORD_VIDEO": env.get("RECORD_VIDEO", "true"),
            "RECORD_AGENT_EVIDENCE": env.get("RECORD_AGENT_EVIDENCE", "true"),
            "OUTPUT_DIR": str(output_dir),
            "CUDA_VISIBLE_DEVICES": str(gpu),
            "PYTHONUNBUFFERED": "1",
            "OMNI_KIT_ACCEPT_EULA": "YES",
            "ACCEPT_EULA": "Y",
            "PRIVACY_CONSENT": "Y",
        }
    )
    env["CAPX_AGENT_PROVIDER"] = model_provider
    if model_provider == "codex_cli":
        # run_evaluation.sh selects the Codex command-line defaults from these
        # variables; keep them aligned with the unified Aspire model profile.
        env["GPT_MODEL"] = model
        env["GPT_SERVER_URL"] = qwen_endpoint or "https://api.deepseek.com"
    if benchmark_model_config is not None:
        env["BENCHMARK_MODEL_CONFIG"] = json.dumps(benchmark_model_config)
    if env.get("CAPX_BOUNDED_ROUNDS") == "1":
        env["CAPX_STAGE_STATUS"] = str(output_dir / "stage-status.json")
    env["CAPX_MODEL_ROOT"] = str(output_dir / "model-requests")
    env = gpu_environment(env, gpu)
    if base_environment is None and qwen_endpoint is not None:
        env["QWEN_BASE_URL"] = qwen_endpoint
    if qwen_served_model is not None:
        env["QWEN_MODEL"] = qwen_served_model
    command = ["bash", str(PROJECT_ROOT / "scripts/run_evaluation.sh"), "--device", "cuda:0"]
    command.extend(extra_args)
    log_path = output_dir / "pilot.log"
    print(
        f"[qwen-pilot] START model={env['QWEN_MODEL']} endpoint="
        f"{(env.get('GPT_SERVER_URL') if model_provider == 'codex_cli' else env.get('QWEN_BASE_URL', 'inherited'))} task={task_id} "
        f"seed={seed_id} gpu={gpu}",
        flush=True,
    )
    if dry_run:
        print("[qwen-pilot] DRY", " ".join(command), flush=True)
        return 0
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            text=True,
        )
        with _ACTIVE_PROCESSES_LOCK:
            _ACTIVE_PROCESSES.add(process)
            stop_now = _STOP_REQUESTED.is_set()
        if stop_now:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            if env.get("CAPX_BOUNDED_ROUNDS") != "1":
                returncode = process.wait()
            else:
                # The child owns the trial watchdog.  The parent only needs a
                # kill fallback for a process that cannot unwind after that
                # watchdog fires; never impose the old 900-second startup cap.
                killed_for_timeout = False
                while process.poll() is None:
                    status_file = Path(env["CAPX_STAGE_STATUS"])
                    status = json.loads(status_file.read_text()) if status_file.exists() else {}
                    # The native runner publishes the deadline only after
                    # env.reset() completes.  Initialization is intentionally
                    # outside the trial budget, so an absent status must not
                    # fall back to a process-start deadline.
                    # SIGALRM and the model deadline still end trial work at the
                    # original deadline. Allow the child to unwind a PhysX call
                    # and atomically publish its terminal state before SIGKILL.
                    if _watchdog_stalled(status, time.time()):
                        returncode = _kill_stalled_process(process, output_dir, status)
                        killed_for_timeout = True
                        break
                    try: process.wait(timeout=1)
                    except subprocess.TimeoutExpired: pass
                if process.returncode is not None and not killed_for_timeout:
                    returncode = process.returncode
        except KeyboardInterrupt:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            raise
        finally:
            with _ACTIVE_PROCESSES_LOCK:
                if process.poll() is not None:
                    _ACTIVE_PROCESSES.discard(process)
    if returncode == 0:
        valid, detail = _validate_finished_job(output_dir, log_path, seed_id, model)
        if not valid:
            print(
                f"[qwen-pilot] INVALID model={model} task={task_id} seed={seed_id} "
                f"gpu={gpu}: {detail}",
                file=sys.stderr,
                flush=True,
            )
            returncode = 2
    print(
        f"[qwen-pilot] END model={model} task={task_id} seed={seed_id} "
        f"gpu={gpu} returncode={returncode}",
        flush=True,
    )
    return returncode


def _run_model(
    model: str,
    output_root: Path,
    service_config: str,
    extra_args: list[str],
    dry_run: bool,
    selected_tasks: set[str] | None,
) -> int:
    jobs = _jobs(model, output_root, selected_tasks)
    # Round-robin assignment keeps at most eight children on each GPU and its
    # paired model endpoint.
    assignments = []
    for index, job in enumerate(jobs):
        slot = index % len(GPUS)
        assignments.append(
            (
                job,
                GPUS[slot],
                QWEN_ENDPOINTS[slot] if QWEN_ENDPOINTS else None,
                QWEN_SERVED_MODELS[slot] if QWEN_SERVED_MODELS else None,
            )
        )
    failures: list[str] = []
    lock = threading.Lock()

    def worker(
        item: tuple[tuple[str, str, str, int, Path], int, str | None, str | None]
    ) -> int:
        if _STOP_REQUESTED.is_set():
            return 143
        job, gpu, endpoint, served_model = item
        return _run_job(
            model, job, gpu, endpoint, served_model,
            service_config, extra_args, dry_run,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(GPUS) * WORKERS_PER_GPU) as pool:
        futures = {pool.submit(worker, item): item for item in assignments}
        for future in concurrent.futures.as_completed(futures):
            item = futures[future]
            try:
                code = future.result()
            except BaseException as exc:
                code = 1
                with lock:
                    failures.append(f"{item[0][0]}/seed_{item[0][3]}: {type(exc).__name__}: {exc}")
            if code != 0:
                failures.append(f"{item[0][0]}/seed_{item[0][3]} returncode={code}")
    if failures:
        print(f"[qwen-pilot] model={model} failed jobs: {failures}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    handling_stop = False
    def _handle_termination(signum, frame):
        nonlocal handling_stop
        if handling_stop:
            return
        handling_stop = True
        _terminate_active_processes()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGINT, _handle_termination)
    signal.signal(signal.SIGTERM, _handle_termination)
    signal.signal(signal.SIGHUP, _handle_termination)
    args = _parse_args()
    if not GPUS:
        raise SystemExit("CAPX_GPUS must contain at least one GPU")
    if WORKERS_PER_GPU < 1:
        raise SystemExit("CAPX_WORKERS_PER_GPU must be >= 1")
    if QWEN_ENDPOINTS and len(QWEN_ENDPOINTS) != len(GPUS):
        raise SystemExit("CAPX_QWEN_ENDPOINTS must contain one URL per CAPX_GPUS slot")
    if QWEN_SERVED_MODELS and len(QWEN_SERVED_MODELS) != len(GPUS):
        raise SystemExit("CAPX_QWEN_SERVED_MODELS must contain one name per CAPX_GPUS slot")
    if bool(QWEN_ENDPOINTS) != bool(QWEN_SERVED_MODELS):
        raise SystemExit("CAPX_QWEN_ENDPOINTS and CAPX_QWEN_SERVED_MODELS must be set together")
    output_root = (PROJECT_ROOT / args.output_root).resolve()
    qwen_thinking = os.environ.get("CAPX_QWEN_ENABLE_THINKING", "true")
    qwen_thinking_budget = os.environ.get("CAPX_QWEN_THINKING_BUDGET", os.environ.get("DSH_QWEN_THINKING_BUDGET", "4096"))
    qwen_reasoning_effort = os.environ.get("CAPX_QWEN_REASONING_EFFORT", "low").strip()
    protocol = capx_protocol()
    qwen_timeout = protocol["model_request_seconds"]
    selected_tasks = set(args.tasks) if args.tasks else None
    if selected_tasks:
        known_tasks = {task_id for task_id, _, _ in TASKS}
        unknown = selected_tasks - known_tasks
        if unknown:
            raise SystemExit(f"Unknown task IDs: {sorted(unknown)}")
    from contextlib import ExitStack
    with ExitStack() as stack:
        if not args.dry_run and os.environ.get("CAPX_CUDA_MPS", "1") == "1":
            mps = MpsPool(GPUS, output_root / "mps")
            stack.enter_context(cleanup_on_exit(mps.close))
            os.environ.update(mps.environment(dict(os.environ)))
            # Registered after MPS so clients stop before their controller.
            stack.enter_context(cleanup_on_exit(_terminate_active_processes))
        for model in args.models:
            print(
                f"[qwen-pilot] MODEL WAVE model={model} thinking={qwen_thinking} "
                f"thinking_budget={qwen_thinking_budget} "
                f"reasoning_effort={qwen_reasoning_effort or 'unset'} "
                f"request_timeout_seconds={qwen_timeout} "
                f"provider_concurrency={len(GPUS) * WORKERS_PER_GPU} "
                f"ensemble_temperatures={os.environ.get('CAPX_SINGLE_ENSEMBLE_TEMPERATURES', '0.1..0.9')} "
                f"ensemble_parallel_requests_per_trial="
                f"{os.environ.get('CAPX_SINGLE_ENSEMBLE_PARALLELISM', '9')} "
                f"multiturn_limit={protocol['max_rounds']} "
                f"trials_parallel={len(GPUS) * WORKERS_PER_GPU} "
                f"max_completion_tokens={os.environ.get('QWEN_MAX_TOKENS', '20480')} "
                f"max_trial_attempts={protocol['trial_attempts']} trial_timeout_seconds={protocol['trial_timeout_seconds']} "
                f"gpus={GPUS} workers_per_gpu={WORKERS_PER_GPU} "
                f"endpoints={QWEN_ENDPOINTS or ('inherited',)}",
                flush=True,
            )
            if _run_model(
                model,
                output_root,
                args.service_config,
                args.evaluation_args,
                args.dry_run,
                selected_tasks,
            ):
                return 1
        print("[qwen-pilot] all model waves complete", flush=True)
        return 0


if __name__ == "__main__":
    if os.environ.get("ROBOLAB_BENCHMARK_ENTRY") != "1" and os.environ.get("ROBOLAB_ALLOW_LEGACY_LAUNCH") != "1":
        raise SystemExit("Legacy entry disabled. Use scripts/benchmark.py run --architecture aspire|capx; historical reproduction requires ROBOLAB_ALLOW_LEGACY_LAUNCH=1.")
    raise SystemExit(main())

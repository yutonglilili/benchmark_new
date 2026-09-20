#!/usr/bin/env python3
"""Run one Qwen pilot model in parallel across the evaluation GPUs.

The pilot has 15 independent seed trials per model.  This controller gives
each of GPUs 4 and 5 eight worker slots, waits for all trials of one model to
finish, and only then starts the other model.  Each child is isolated to one
CUDA device and one output directory.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
from typing import Iterable


_ACTIVE_PROCESSES: set[subprocess.Popen] = set()
_ACTIVE_PROCESSES_LOCK = threading.Lock()


def _terminate_active_processes() -> None:
    with _ACTIVE_PROCESSES_LOCK:
        processes = list(_ACTIVE_PROCESSES)
    for process in processes:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


PROJECT_ROOT = Path(__file__).resolve().parents[1]
GPUS = tuple(int(x) for x in os.environ.get("CAPX_GPUS", "2,3,4,5").split(",") if x.strip())
WORKERS_PER_GPU = int(os.environ.get("CAPX_WORKERS_PER_GPU", "8"))
TASKS = (
    (
        "task_42_nav2_apple",
        "robolab/tasks/single_skill_tasks/task_42_nav2_apple.py",
        "assets/optimized_sinle_skill_tasks_small/Task_42_nav2_apple/seeds/manifest.json",
    ),
    (
        "task_01_banana_plate",
        "robolab/tasks/single_skill_tasks/task_01_banana_plate.py",
        "assets/optimized_sinle_skill_tasks_small/Task_01_banana_plate/seeds/manifest.json",
    ),
    (
        "task_16_bowl_basket",
        "robolab/tasks/single_skill_tasks/task_16_bowl_basket.py",
        "assets/optimized_sinle_skill_tasks_small/Task_16_bowl_basket/seeds/manifest.json",
    ),
    (
        "task_31_open_doorA1",
        "robolab/tasks/single_skill_tasks/task_31_open_doorA1.py",
        "assets/optimized_sinle_skill_tasks_small/Task_31_open_doorA1/seeds/manifest.json",
    ),
    (
        "task_26_close_drawerA1",
        "robolab/tasks/single_skill_tasks/task_26_close_drawerA1.py",
        "assets/optimized_sinle_skill_tasks_small/Task_26_close_drawerA1/seeds/manifest.json",
    ),
    (
        "task_41_nav2_microwave",
        "robolab/tasks/single_skill_tasks/task_41_nav2_microwave.py",
        "assets/optimized_sinle_skill_tasks_small/Task_41_nav2_microwave/seeds/manifest.json",
    ),
    (
        "task_05_coke_opened_basket",
        "robolab/tasks/single_skill_tasks/task_05_coke_opened_basket.py",
        "assets/optimized_sinle_skill_tasks_small/Task_05_coke_opened_basket/seeds/manifest.json",
    ),
    (
        "task_25_open_airfryerA",
        "robolab/tasks/single_skill_tasks/task_25_open_airfryerA.py",
        "assets/optimized_sinle_skill_tasks_small/Task_25_open_airfryerA/seeds/manifest.json",
    ),
    (
        "task_30_close_airfryerA",
        "robolab/tasks/single_skill_tasks/task_30_close_airfryerA.py",
        "assets/optimized_sinle_skill_tasks_small/Task_30_close_airfryerA/seeds/manifest.json",
    ),
    (
        "task_28_close_drawerB1",
        "robolab/tasks/single_skill_tasks/task_28_close_drawerB1.py",
        "assets/optimized_sinle_skill_tasks_small/Task_28_close_drawerB1/seeds/manifest.json",
    ),
)
SEEDS = (9, 13, 16)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", default=("qwen3.8-flash", "qwen3.8-27b"))
    parser.add_argument("--output-root", default="outputs/capx_qwen_pilot_5x3")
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
    service_config: str,
    extra_args: Iterable[str],
    dry_run: bool,
) -> int:
    task_id, task_file, seed_file, seed_id, output_dir = job
    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    qwen_thinking = os.environ.get("CAPX_QWEN_ENABLE_THINKING", "false")
    qwen_thinking_budget = os.environ.get("CAPX_QWEN_THINKING_BUDGET", "2048")
    qwen_reasoning_effort = os.environ.get("CAPX_QWEN_REASONING_EFFORT", "").strip()
    qwen_timeout = os.environ.get("CAPX_QWEN_REQUEST_TIMEOUT_SECONDS", "200")
    model_max_tokens = "20480"
    env.update(
        {
            "ROBOLAB_ENV_LOADED": "1",
            "CAPX_MODEL_PROVIDER": "qwen",
            "QWEN_MODEL": model,
            "ARCHITECTURE": "capx",
            "TASK_FILE": str(PROJECT_ROOT / task_file),
            "SEED_FILE": str(PROJECT_ROOT / seed_file),
            "SEED_ID": str(seed_id),
            "TOTAL_TRIALS": "1",
            "SERVICE_CONFIG": str(PROJECT_ROOT / service_config),
            "MAX_TRIAL_ATTEMPTS": "1",
            "MAX_TOKENS": model_max_tokens,
            "TEMPERATURE": "1.0",
            "ENSEMBLE_MODE": "single",
            "CAPX_QWEN_REQUEST_TIMEOUT_SECONDS": qwen_timeout,
            "CAPX_QWEN_ENABLE_THINKING": qwen_thinking,
            "CAPX_QWEN_THINKING_BUDGET": qwen_thinking_budget,
            "CAPX_QWEN_REASONING_EFFORT": qwen_reasoning_effort,
            "REASONING_EFFORT": qwen_reasoning_effort or "medium",
            "EVALUATION_MODE": "fast",
            "RECORD_VIDEO": "true",
            "RECORD_AGENT_EVIDENCE": "true",
            "OUTPUT_DIR": str(output_dir),
            "CUDA_VISIBLE_DEVICES": str(gpu),
            "PYTHONUNBUFFERED": "1",
            "OMNI_KIT_ACCEPT_EULA": "YES",
            "ACCEPT_EULA": "Y",
            "PRIVACY_CONSENT": "Y",
        }
    )
    command = ["bash", str(PROJECT_ROOT / "scripts/run_evaluation.sh"), "--device", "cuda:0"]
    command.extend(extra_args)
    log_path = output_dir / "pilot.log"
    print(f"[qwen-pilot] START model={model} task={task_id} seed={seed_id} gpu={gpu}", flush=True)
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
        try:
            returncode = process.wait()
        except KeyboardInterrupt:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            raise
        finally:
            with _ACTIVE_PROCESSES_LOCK:
                _ACTIVE_PROCESSES.discard(process)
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
    # Round-robin assignment keeps at most eight children on either GPU.
    assignments = [(job, GPUS[index % len(GPUS)]) for index, job in enumerate(jobs)]
    failures: list[str] = []
    lock = threading.Lock()

    def worker(item: tuple[tuple[str, str, str, int, Path], int]) -> int:
        job, gpu = item
        return _run_job(model, job, gpu, service_config, extra_args, dry_run)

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
    def _handle_termination(signum, frame):
        _terminate_active_processes()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, _handle_termination)
    signal.signal(signal.SIGHUP, _handle_termination)
    args = _parse_args()
    output_root = (PROJECT_ROOT / args.output_root).resolve()
    if not os.environ.get("DASHSCOPE_API_KEY") and not os.environ.get("QWEN_API_KEY"):
        raise SystemExit("Set DASHSCOPE_API_KEY or QWEN_API_KEY before starting the pilot")
    qwen_thinking = os.environ.get("CAPX_QWEN_ENABLE_THINKING", "false")
    qwen_thinking_budget = os.environ.get("CAPX_QWEN_THINKING_BUDGET", "2048")
    qwen_reasoning_effort = os.environ.get("CAPX_QWEN_REASONING_EFFORT", "").strip()
    qwen_timeout = os.environ.get("CAPX_QWEN_REQUEST_TIMEOUT_SECONDS", "200")
    selected_tasks = set(args.tasks) if args.tasks else None
    if selected_tasks:
        known_tasks = {task_id for task_id, _, _ in TASKS}
        unknown = selected_tasks - known_tasks
        if unknown:
            raise SystemExit(f"Unknown task IDs: {sorted(unknown)}")
    for model in args.models:
        print(
            f"[qwen-pilot] MODEL WAVE model={model} thinking={qwen_thinking} "
            f"thinking_budget={qwen_thinking_budget} "
            f"reasoning_effort={qwen_reasoning_effort or 'unset'} "
            f"request_timeout_seconds={qwen_timeout} provider_concurrency=unbounded "
            f"ensemble_parallel_requests_per_trial=9 trials_parallel=15 "
            f"max_completion_tokens=20480 "
            f"max_trial_attempts=1 temperature=1.0 "
            f"gpus={GPUS} workers_per_gpu={WORKERS_PER_GPU}",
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
    raise SystemExit(main())

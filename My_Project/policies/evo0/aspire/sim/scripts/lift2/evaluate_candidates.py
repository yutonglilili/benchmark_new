#!/usr/bin/env python3
"""Execute frozen Lift2 candidate programs and write an EvoSearch leaderboard."""

from __future__ import annotations

import argparse
import atexit
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import os
import queue
import re
import selectors
import signal
import subprocess
import sys
import threading

from robolab.benchmark.cuda_mps import gpu_environment
import time
from pathlib import Path
from typing import Any


TRIAL_PATTERN = re.compile(
    r"^trial_(?P<trial>\d+)_sandboxrc_(?P<sandbox>-?\d+)_"
    r"reward_(?P<reward>-?\d+(?:\.\d+)?)_taskcompleted_(?P<completed>[01])$"
)
PERSISTENT_RESULT_PREFIX = "__ROBOLAB_PERSISTENT_RESULT__="
PERSISTENT_EVENT_PREFIX = "__ROBOLAB_PERSISTENT_EVENT__="
_RESIDENT_PROCESSES: set[subprocess.Popen[str]] = set()
_RESIDENT_LOCK = threading.Lock()
_POLICY_RESULT_GRACE_SECONDS = 120
_RESIDENT_STARTUP_TIMEOUT_SECONDS = 600


class ResidentInfrastructureError(RuntimeError):
    """The resident failed before the policy execution boundary."""


class ResidentInfrastructureTimeout(ResidentInfrastructureError):
    """The resident did not reach the policy execution boundary in time."""


class _ResidentReplayExecutor:
    """One reusable Isaac process owned by one candidate worker thread."""

    def __init__(self, *, cwd: Path, gpu_id: str | None = None) -> None:
        self.cwd = cwd
        self.gpu_id = gpu_id
        self.process: subprocess.Popen[str] | None = None

    def _start(self) -> subprocess.Popen[str]:
        if self.process is not None and self.process.poll() is None:
            return self.process
        self.process = subprocess.Popen(
            [sys.executable, "-m", "policies.aspire_family.persistent_evaluate"],
            cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
            start_new_session=True,
            env=gpu_environment(dict(os.environ), self.gpu_id)
            if self.gpu_id is not None else None,
        )
        with _RESIDENT_LOCK:
            _RESIDENT_PROCESSES.add(self.process)
        return self.process

    def close(self, *, force: bool = False) -> None:
        process = self.process
        self.process = None
        if process is None:
            return
        with _RESIDENT_LOCK:
            _RESIDENT_PROCESSES.discard(process)
        if process.poll() is not None:
            return
        if not force and process.stdin is not None:
            try:
                process.stdin.close()
                process.wait(timeout=10)
                return
            except (BrokenPipeError, subprocess.TimeoutExpired):
                pass
        try:
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()

    def run(
        self,
        command: list[str],
        *,
        log,
        timeout_seconds: int,
        startup_timeout_seconds: int = _RESIDENT_STARTUP_TIMEOUT_SECONDS,
    ) -> subprocess.CompletedProcess[str]:
        request_id = hashlib.sha256(
            (json.dumps(command) + str(time.time_ns())).encode()
        ).hexdigest()
        request = {
            "request_id": request_id,
            "command": command,
            "max_attempts": int(os.environ.get("ASPIRE_MAX_TRIAL_ATTEMPTS", "1")),
        }
        recycled = False
        while True:
            process = self._start()
            startup_deadline = time.monotonic() + max(
                1, int(startup_timeout_seconds)
            )
            policy_deadline: float | None = None
            assert process.stdin is not None and process.stdout is not None
            try:
                process.stdin.write(json.dumps(request, sort_keys=True) + "\n")
                process.stdin.flush()
            except BrokenPipeError:
                self.close(force=True)
                if recycled:
                    return subprocess.CompletedProcess(command, 1)
                recycled = True
                continue
            selector = selectors.DefaultSelector()
            selector.register(process.stdout, selectors.EVENT_READ)
            stdout_buffer = bytearray()
            response: dict[str, Any] | None = None
            trial_started = False
            try:
                while response is None:
                    deadline = (
                        startup_deadline
                        if policy_deadline is None
                        else policy_deadline
                    )
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        self.close(force=True)
                        if policy_deadline is None:
                            raise ResidentInfrastructureTimeout(
                                "resident Isaac startup/scene preparation exceeded "
                                f"{startup_timeout_seconds}s before trial_started"
                            )
                        raise subprocess.TimeoutExpired(command, timeout_seconds)
                    events = selector.select(timeout=min(0.5, remaining))
                    if not events:
                        if process.poll() is not None:
                            if not trial_started:
                                self.close(force=True)
                                raise ResidentInfrastructureError(
                                    "resident Isaac exited before trial_started "
                                    f"with status {process.returncode}"
                                )
                            return subprocess.CompletedProcess(command, process.returncode or 1)
                        continue
                    # TextIOWrapper.readline() can prefetch the result line
                    # together with ordinary Kit output.  The result then sits
                    # in Python's private buffer while select() waits forever
                    # for new fd readiness.  Consume the pipe fd directly and
                    # split complete lines ourselves.
                    chunk = os.read(process.stdout.fileno(), 64 * 1024)
                    if not chunk:
                        if not trial_started:
                            self.close(force=True)
                            raise ResidentInfrastructureError(
                                "resident Isaac closed stdout before trial_started"
                            )
                        return subprocess.CompletedProcess(
                            command, process.poll() or 1
                        )
                    stdout_buffer.extend(chunk)
                    while b"\n" in stdout_buffer:
                        raw_line, _, remainder = stdout_buffer.partition(b"\n")
                        stdout_buffer[:] = remainder
                        line = raw_line.decode("utf-8", errors="replace") + "\n"
                        if line.startswith(PERSISTENT_RESULT_PREFIX):
                            candidate = json.loads(
                                line[len(PERSISTENT_RESULT_PREFIX):]
                            )
                            if candidate.get("request_id") == request_id:
                                response = candidate
                                break
                        elif line.startswith(PERSISTENT_EVENT_PREFIX):
                            event = json.loads(
                                line[len(PERSISTENT_EVENT_PREFIX):]
                            )
                            if (
                                event.get("request_id") == request_id
                                and event.get("event") == "trial_started"
                            ):
                                trial_started = True
                                policy_deadline = time.monotonic() + max(
                                    1, int(timeout_seconds)
                                ) + _POLICY_RESULT_GRACE_SECONDS
                            log.write(line)
                            log.flush()
                        else:
                            log.write(line)
                            log.flush()
            finally:
                selector.close()
            if response.get("status") == "recycle":
                self.close(force=False)
                if recycled:
                    return subprocess.CompletedProcess(command, 1)
                recycled = True
                continue
            if response.get("fatal"):
                self.close(force=False)
            if response.get("status") != "succeeded" and not trial_started:
                raise ResidentInfrastructureError(
                    "resident Isaac failed before trial_started: "
                    + str(response.get("error") or response.get("status"))
                )
            return subprocess.CompletedProcess(
                command, int(response.get("returncode") or 0)
                if response.get("status") == "succeeded" else 1,
            )


def _close_resident_executors() -> None:
    with _RESIDENT_LOCK:
        processes = list(_RESIDENT_PROCESSES)
        _RESIDENT_PROCESSES.clear()
    for process in processes:
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                continue
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()


atexit.register(_close_resident_executors)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def native_replay_output_dir(base_output_dir: Path) -> Path:
    """Match ASPIRE runner's forced ``oracle`` directory for replay code."""

    base = base_output_dir.expanduser().resolve()
    return base.parent / "oracle" / base.name


def discover_candidates(iteration_dir: Path) -> dict[str, Path]:
    found = {
        path.name: path / "code.py"
        for path in sorted(iteration_dir.iterdir())
        if path.is_dir()
        and path.name.startswith("candidate_")
        and (path / "code.py").is_file()
    }
    if not found:
        raise FileNotFoundError(
            f"no candidate_*/code.py programs found in {iteration_dir}"
        )
    return found


def _trial_records(output_root: Path, instance_ids: list[int]) -> list[dict[str, Any]]:
    by_trial: dict[int, dict[str, Any]] = {}
    for path in sorted(output_root.rglob("trial_*_taskcompleted_*")):
        if not path.is_dir():
            continue
        match = TRIAL_PATTERN.fullmatch(path.name)
        if match is None:
            continue
        trial = int(match.group("trial"))
        if trial in by_trial:
            raise RuntimeError(
                f"multiple terminal directories found for trial {trial}: "
                f"{by_trial[trial]['artifact_dir']} and {path}"
            )
        if trial < 1 or trial > len(instance_ids):
            raise RuntimeError(f"unexpected trial {trial} under {output_root}")
        sandbox_rc = int(match.group("sandbox"))
        by_trial[trial] = {
            "trial": trial,
            "instance_id": instance_ids[trial - 1],
            "task_completed": match.group("completed") == "1",
            "reward": float(match.group("reward")),
            "execution_success": sandbox_rc == 0,
            "sandbox_rc": sandbox_rc,
            "artifact_dir": str(path.resolve()),
        }
    return [by_trial[trial] for trial in sorted(by_trial)]


def _candidate_summary(
    candidate: str,
    code_path: Path,
    instance_ids: list[int],
    output_root: Path,
    returncode: int,
    log_path: Path,
    *,
    protocol: str | None = None,
) -> dict[str, Any]:
    benchmark_results = output_root / "benchmark_results.json"
    native_result: dict[str, Any] | None = None
    if benchmark_results.is_file():
        native_result = json.loads(benchmark_results.read_text(encoding="utf-8"))
        if protocol is not None and native_result.get("protocol") != protocol:
            raise RuntimeError(
                f"native protocol mismatch for {candidate}: "
                f"{native_result.get('protocol')!r} != {protocol!r}"
            )
        if native_result.get("requested_instance_ids") != instance_ids:
            raise RuntimeError(
                f"native instance mapping mismatch for {candidate}: "
                f"{native_result.get('requested_instance_ids')!r} != {instance_ids!r}"
            )
        trials = []
        for task_payload in (native_result.get("tasks") or {}).values():
            trials.extend(task_payload.get("trials") or [])
        trial_ids = [trial.get("instance_id") for trial in trials]
        if trial_ids != instance_ids or len(trial_ids) != len(set(trial_ids)):
            raise RuntimeError(
                f"native trials do not map one-to-one to requested instances for {candidate}"
            )
        for trial in trials:
            executed = Path(str(trial.get("code_path") or ""))
            if not executed.is_file() or _sha256(executed) != _sha256(code_path):
                raise RuntimeError(
                    f"native executed code mismatch for {candidate}, "
                    f"instance {trial.get('instance_id')}"
                )
    else:
        # Preserve explicit missing results when the native wrapper itself fails
        # before it can emit its structured result document.
        trials = _trial_records(output_root, instance_ids)
    found = {trial["trial"] for trial in trials}
    for trial, instance_id in enumerate(instance_ids, start=1):
        if trial not in found:
            trials.append(
                {
                    "trial": trial,
                    "instance_id": instance_id,
                    "task_completed": False,
                    "reward": 0.0,
                    "execution_success": False,
                    "sandbox_rc": None,
                    "artifact_dir": None,
                    "missing_result": True,
                }
            )
    trials.sort(key=lambda item: item["trial"])
    success_count = sum(bool(item["task_completed"]) for item in trials)
    execution_error_count = sum(
        not bool(item["execution_success"]) for item in trials
    )
    return {
        "candidate": candidate,
        "code_path": str(code_path.resolve()),
        "code_sha256": _sha256(code_path),
        "command_returncode": int(returncode),
        "runner_log": str(log_path.resolve()),
        "benchmark_results": (
            str(benchmark_results.resolve()) if benchmark_results.is_file() else None
        ),
        "evaluation_output_dir": str(output_root.resolve()),
        "trial_count": len(trials),
        "success_count": success_count,
        "success_rate": success_count / len(trials) if trials else 0.0,
        "average_reward": (
            sum(float(item["reward"]) for item in trials) / len(trials)
            if trials
            else 0.0
        ),
        "execution_error_count": execution_error_count,
        "trials": trials,
    }


def _input_record(
    *,
    candidate: str,
    code_path: Path,
    task_file: Path,
    service_config: Path,
    seed_file: Path | None,
    instance_ids: list[int],
    protocol: str,
    evaluation_mode: str,
) -> dict[str, Any]:
    return {
        "candidate": candidate,
        "code_sha256": _sha256(code_path),
        "task_file_sha256": _sha256(task_file),
        "service_config_sha256": _sha256(service_config),
        "seed_file_sha256": _sha256(seed_file) if seed_file is not None else None,
        "instance_ids": instance_ids,
        "protocol": protocol,
        "evaluation_mode": evaluation_mode,
    }


def _result_matches_inputs(result: dict[str, Any], expected: dict[str, Any]) -> bool:
    return (
        result.get("input") == expected
        and result.get("candidate") == expected["candidate"]
        and result.get("code_sha256") == expected["code_sha256"]
        and [trial.get("instance_id") for trial in result.get("trials", [])]
        == expected["instance_ids"]
    )


def _recover_attempt(
    attempt_manifest: Path,
    *,
    expected: dict[str, Any],
    code_path: Path,
) -> dict[str, Any] | None:
    """Finalize an interrupted attempt only when all native results are present."""

    record = json.loads(attempt_manifest.read_text(encoding="utf-8"))
    if record.get("input") != expected:
        return None
    attempt = attempt_manifest.parent
    output_root = Path(record["evaluation_output_dir"])
    log_path = attempt / "runner.log"
    try:
        native = json.loads(
            (output_root / "benchmark_results.json").read_text(encoding="utf-8")
        )
        recovered_returncode = 0 if native.get("run_status") == "complete" else 1
        result = _candidate_summary(
            expected["candidate"],
            code_path,
            expected["instance_ids"],
            output_root,
            recovered_returncode,
            log_path,
            protocol=expected["protocol"],
        )
        if recovered_returncode != 0 or any(
            trial.get("missing_result") for trial in result["trials"]
        ):
            raise RuntimeError("interrupted native replay has no complete result")
    except Exception as error:
        record.update(
            status="abandoned",
            error=str(error),
            abandoned_at=_now(),
        )
        _write_json(attempt_manifest, record)
        return None
    result["input"] = expected
    result["attempt_manifest"] = str(attempt_manifest.resolve())
    record.update(
        status="complete",
        command_returncode=recovered_returncode,
        result_sha256=None,
        recovered_at=_now(),
    )
    return {"record": record, "result": result}


def rank_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        candidates,
        key=lambda item: (
            -float(item["success_rate"]),
            -float(item["average_reward"]),
            int(item["execution_error_count"]),
            str(item["candidate"]),
        ),
    )


def _write_json(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _run_candidate_process(
    command: list[str],
    *,
    cwd: Path,
    log,
    timeout_seconds: int | None,
    resident_executor: _ResidentReplayExecutor | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one candidate in its own process group and enforce its hard timeout."""
    if (
        timeout_seconds is not None
        and len(command) >= 2
        and Path(command[1]).name == "run_frozen_program.py"
    ):
        executor = resident_executor or _ResidentReplayExecutor(cwd=cwd)
        try:
            return executor.run(
                command, log=log, timeout_seconds=timeout_seconds
            )
        finally:
            if resident_executor is None:
                executor.close(force=False)
    # Keep the no-timeout path as a normal ``subprocess.run`` call.  Besides
    # avoiding needless process-group setup for standalone users, this keeps
    # the helper straightforward to replace in controller/fault-injection
    # tests.
    if timeout_seconds is None:
        return subprocess.run(
            command,
            cwd=cwd,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    process = subprocess.Popen(
        command,
        cwd=cwd,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        text=True,
    )
    try:
        returncode = process.wait(
            timeout=None if timeout_seconds is None else max(1, int(timeout_seconds))
        )
    except subprocess.TimeoutExpired as error:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        raise error
    return subprocess.CompletedProcess(command, returncode)


def _terminal_trial(
    instance_id: int, *, status: str, error: str, artifact_dir: Path | None
) -> dict[str, Any]:
    return {
        "trial": 1,
        "instance_id": instance_id,
        "task_completed": False,
        "reward": 0.0,
        "execution_success": False,
        "sandbox_rc": None,
        "artifact_dir": None if artifact_dir is None else str(artifact_dir.resolve()),
        "terminal_status": status,
        "terminal_error": error,
    }


def _attempt_stalled_on_eula(attempt: Path) -> bool:
    """Return whether an old terminal attempt was blocked before Isaac started.

    This is deliberately narrower than a generic timeout: an EULA prompt is a
    harness configuration interruption, never a scored policy outcome.  The
    raw attempt is retained and marked abandoned; a resume creates a new,
    append-only attempt for the same candidate/seed.
    """
    try:
        log = (attempt / "runner.log").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return False
    return "Do you accept the EULA?" in log


def _evaluate_one_seed(
    candidate: str,
    code_path: Path,
    instance_id: int,
    *,
    args: argparse.Namespace,
    passthrough: list[str],
    iteration_dir: Path,
    task_file: Path,
    service_config: Path,
    runner: Path,
    resident_executor: _ResidentReplayExecutor | None = None,
) -> dict[str, Any]:
    """Evaluate one isolated ``(candidate, seed)`` job without aborting a wave.

    Policy timeouts and non-zero policy executions are scored terminal trials,
    not evaluator failures.  Only this job's process group is killed.
    """
    candidate_dir = code_path.parent
    seed_root = candidate_dir / "evaluation_attempts" / f"seed_{instance_id:04d}"
    seed_root.mkdir(parents=True, exist_ok=True)
    input_record = _input_record(
        candidate=candidate, code_path=code_path, task_file=task_file,
        service_config=service_config,
        seed_file=None if args.seed_file is None else args.seed_file.expanduser().resolve(),
        instance_ids=[instance_id], protocol=args.protocol,
        evaluation_mode=args.evaluation_mode,
    )
    for prior in sorted(seed_root.glob("attempt_*/attempt-manifest.json"), reverse=True):
        record = json.loads(prior.read_text(encoding="utf-8"))
        trial_path = prior.with_name("trial-result.json")
        if (
            args.retry_eula_terminal
            and record.get("input") == input_record
            and record.get("status") in {
                "complete", "policy_timeout", "policy_execution_error"
            }
            and _attempt_stalled_on_eula(prior.parent)
        ):
            record.update(
                status="abandoned",
                error="invalidated: Isaac EULA prompt blocked the native replay",
                abandoned_at=_now(),
            )
            _write_json(prior, record)
            continue
        if (
            args.resume and record.get("input") == input_record
            and record.get("status") in {"complete", "policy_timeout", "policy_execution_error"}
            and trial_path.is_file()
        ):
            return json.loads(trial_path.read_text(encoding="utf-8"))
        if args.resume and record.get("input") == input_record and record.get("status") == "running":
            record.update(
                status="abandoned",
                error="interrupted seed job has no terminal trial record",
                abandoned_at=_now(),
            )
            _write_json(prior, record)

    attempt = seed_root / f"attempt_{len(list(seed_root.glob('attempt_*'))) + 1:03d}"
    attempt.mkdir()
    base_output_root = attempt / "run"
    output_root = native_replay_output_dir(base_output_root)
    log_path = attempt / "runner.log"
    attempt_manifest = attempt / "attempt-manifest.json"
    command = [
        sys.executable,
        str(runner),
        "--task-file", str(task_file),
        "--replay-code", str(code_path),
        "--instance-ids", str(instance_id),
        "--output-dir", str(base_output_root),
        "--service-config", str(service_config),
        *(
            []
            if args.seed_file is None
            else ["--seed-file", str(args.seed_file.expanduser().resolve())]
        ),
        "--protocol", args.protocol,
        "--evaluation-mode", args.evaluation_mode,
        "--seed-timeout-seconds", str(args.seed_timeout_seconds),
        "--headless",
        *passthrough,
    ]
    attempt_record = {
        "schema_version": 2,
        "status": "running",
        "input": input_record,
        "command": command,
        "evaluation_output_dir": str(output_root.resolve()),
        "started_at": _now(),
    }
    _write_json(attempt_manifest, attempt_record)
    with log_path.open("w", encoding="utf-8") as log:
        try:
            completed = _run_candidate_process(
                command,
                cwd=iteration_dir,
                log=log,
                timeout_seconds=args.seed_timeout_seconds,
                resident_executor=resident_executor,
            )
        except subprocess.TimeoutExpired as error:
            message = (
                f"native replay timed out after {args.seed_timeout_seconds}s for "
                f"{candidate} instance {instance_id}"
            )
            log.write(f"\n{message}\n")
            attempt_record.update(
                status="policy_timeout",
                command_returncode=None,
                error=message,
                finished_at=_now(),
            )
            _write_json(attempt_manifest, attempt_record)
            _write_json(
                attempt / "terminal_status.json",
                {
                    "schema_version": 1,
                    "status": "timeout",
                    "error": message,
                    "recorded_at": _now(),
                },
            )
            trial = _terminal_trial(
                instance_id, status="policy_timeout", error=message,
                artifact_dir=output_root,
            )
            trial.update({
                "attempt_manifest": str(attempt_manifest.resolve()),
                "runner_log": str(log_path.resolve()),
                "evaluation_output_dir": str(output_root.resolve()),
            })
            _write_json(attempt / "trial-result.json", trial)
            return trial
        except ResidentInfrastructureError as error:
            message = str(error)
            log.write(f"\n{message}\n")
            attempt_record.update(
                status="infrastructure_failed",
                command_returncode=None,
                error=message,
                finished_at=_now(),
            )
            _write_json(attempt_manifest, attempt_record)
            raise
    try:
        result = _candidate_summary(
            candidate,
            code_path,
            [instance_id],
            output_root,
            completed.returncode,
            log_path,
            protocol=args.protocol,
        )
        trial = result["trials"][0]
        if completed.returncode != 0 or trial.get("missing_result"):
            raise RuntimeError(
                f"native replay returned {completed.returncode} with no complete "
                f"trial result"
            )
        attempt_record.update(
            status="complete",
            command_returncode=completed.returncode,
            finished_at=_now(),
        )
    except Exception as error:
        # ASPIRE's watchdog writes this marker before delivering a
        # KeyboardInterrupt.  When the interrupt lands just after the inner
        # trial wrapper returns (most often while unwinding a CUDA/Kit call),
        # the resident reports a non-zero process result without a benchmark
        # summary.  That is still a policy timeout, not an execution error.
        # Preserve the distinction because diagnosis and aggregate timing
        # statistics consume this terminal status.
        runner_text = (
            log_path.read_text(encoding="utf-8", errors="replace")
            if log_path.is_file()
            else ""
        )
        watchdog_timeout = "soft timeout after" in runner_text
        terminal_status = (
            "policy_timeout" if watchdog_timeout else "policy_execution_error"
        )
        terminal_error = (
            f"native replay timed out after {args.seed_timeout_seconds}s for "
            f"{candidate} instance {instance_id}"
            if watchdog_timeout
            else str(error)
        )
        attempt_record.update(
            status=terminal_status,
            command_returncode=getattr(completed, "returncode", None),
            error=terminal_error,
            finished_at=_now(),
        )
        trial = _terminal_trial(
            instance_id,
            status=terminal_status,
            error=terminal_error,
            artifact_dir=output_root,
        )
        _write_json(attempt / "terminal_status.json", {
            "schema_version": 1,
            "status": "timeout" if watchdog_timeout else terminal_status,
            "error": terminal_error,
            "recorded_at": _now(),
        })
    trial.update({
        "attempt_manifest": str(attempt_manifest.resolve()),
        "runner_log": str(log_path.resolve()),
        "evaluation_output_dir": str(output_root.resolve()),
    })
    _write_json(attempt_manifest, attempt_record)
    _write_json(attempt / "trial-result.json", trial)
    return trial


def _assemble_candidate_result(
    candidate: str, code_path: Path, trials: list[dict[str, Any]], *, args: argparse.Namespace,
    task_file: Path, service_config: Path,
) -> dict[str, Any]:
    ordered = []
    for ordinal, instance_id in enumerate(args.instance_ids, start=1):
        trial = next(item for item in trials if item["instance_id"] == instance_id).copy()
        trial["trial"] = ordinal
        ordered.append(trial)
    errors = sum(not bool(item["execution_success"]) for item in ordered)
    return {
        "schema_version": 2,
        "candidate": candidate,
        "code_path": str(code_path.resolve()),
        "code_sha256": _sha256(code_path),
        "command_returncode": 0 if errors == 0 else 1,
        "trial_count": len(ordered),
        "success_count": sum(bool(item["task_completed"]) for item in ordered),
        "success_rate": sum(bool(item["task_completed"]) for item in ordered) / len(ordered),
        "average_reward": sum(float(item["reward"]) for item in ordered) / len(ordered),
        "execution_error_count": errors,
        "trials": ordered,
        "input": {
            **_input_record(
                candidate=candidate, code_path=code_path, task_file=task_file,
                service_config=service_config,
                seed_file=None if args.seed_file is None else args.seed_file.expanduser().resolve(),
                instance_ids=list(args.instance_ids), protocol=args.protocol,
                evaluation_mode=args.evaluation_mode,
            ),
            "evaluation_schema": 2,
            "seed_timeout_seconds": args.seed_timeout_seconds,
        },
    }


def _evaluate_seed_bundle(
    instance_id: int,
    candidates: dict[str, Path],
    *,
    args: argparse.Namespace,
    passthrough: list[str],
    iteration_dir: Path,
    task_file: Path,
    service_config: Path,
    runner: Path,
    gpu_id: str | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Load one seed once, then evaluate every candidate via environment reset.

    A bundle owns exactly one resident process.  This makes worker-to-seed
    affinity explicit instead of relying on ThreadPoolExecutor scheduling.
    Scene construction is therefore paid once per seed, while candidates are
    isolated by the normal per-trial reset in ``persistent_evaluate``.
    """

    resident = _ResidentReplayExecutor(cwd=iteration_dir, gpu_id=gpu_id)
    results: list[tuple[str, dict[str, Any]]] = []
    try:
        candidate_items = list(candidates.items())
        for candidate_index, (candidate, code_path) in enumerate(candidate_items):
            # Infrastructure startup failure is not a scored policy outcome.
            # Recreate the resident once and repeat the still-unexecuted job.
            for infrastructure_attempt in range(2):
                try:
                    trial = _evaluate_one_seed(
                        candidate,
                        code_path,
                        instance_id,
                        args=args,
                        passthrough=passthrough,
                        iteration_dir=iteration_dir,
                        task_file=task_file,
                        service_config=service_config,
                        runner=runner,
                        resident_executor=resident,
                    )
                    results.append((candidate, trial))
                    break
                except ResidentInfrastructureError:
                    resident.close(force=True)
                    if infrastructure_attempt == 1:
                        message = (
                            "resident infrastructure failed twice before policy "
                            f"execution for seed {instance_id}"
                        )
                        for pending_candidate, _ in candidate_items[candidate_index:]:
                            results.append((
                                pending_candidate,
                                _terminal_trial(
                                    instance_id,
                                    status="evaluator_infrastructure_error",
                                    error=message,
                                    artifact_dir=None,
                                ),
                            ))
                        return results
    finally:
        resident.close(force=False)
    return results


def _evaluate_seed_with_gpu(gpu_slots, instance_id, candidates, **kwargs):
    # Hold a resident slot until its bundle closes. Slots may share a GPU;
    # --parallel-workers, not physical GPU count, bounds active residents.
    gpu_id = gpu_slots.get()
    try:
        return _evaluate_seed_bundle(instance_id, candidates, gpu_id=gpu_id, **kwargs)
    finally:
        gpu_slots.put(gpu_id)


def _candidate_seed_bundles(instance_ids, candidates, parallel_workers):
    """Partition every candidate/seed pair once, retaining resident seed affinity.

    Four seeds and eight workers yield two residents per seed, each executing
    four of eight candidates. GPU count does not constrain resident count.
    """
    count = min(parallel_workers, len(instance_ids) * len(candidates))
    items = list(candidates.items())
    bundles = []
    for index, seed in enumerate(instance_ids):
        parts = min(len(items), max(1, count // len(instance_ids)
                                   + (index < count % len(instance_ids))))
        for part in range(parts):
            bundles.append((seed, dict(items[part::parts])))
    return count, bundles


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iteration-dir", type=Path, required=True)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--instance-ids", type=int, nargs="+", required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--seed-file", type=Path, default=None)
    parser.add_argument("--protocol", required=True)
    parser.add_argument(
        "--evaluation-mode",
        choices=("fast", "diagnostic", "full"),
        default="diagnostic",
    )
    parser.add_argument("--expected-candidates", type=int, default=8)
    parser.add_argument("--gpu-ids", nargs="+", default=None,
                        help="Physical GPUs; residents are assigned round-robin, including multiple per GPU.")
    parser.add_argument(
        "--parallel-workers",
        type=int,
        default=1,
        help=(
            "Number of seed-affine single-env Isaac residents to run "
            "concurrently on the visible GPU; each resident evaluates every "
            "candidate sequentially with an environment reset between jobs."
        ),
    )
    parser.add_argument(
        "--seed-timeout-seconds",
        type=int,
        default=600,
        help="Hard timeout for one isolated native (candidate, seed) replay.",
    )
    # Kept parseable for frozen older manifests. It no longer controls the
    # candidate evaluation unit; ``--seed-timeout-seconds`` does.
    parser.add_argument("--timeout-seconds", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--retry-eula-terminal",
        action="store_true",
        help=(
            "invalidate prior terminal attempts whose runner log proves they "
            "were blocked at the Isaac EULA prompt"
        ),
    )
    parser.add_argument("--headless", action="store_true", default=True)
    args, passthrough = parser.parse_known_args()

    iteration_dir = args.iteration_dir.expanduser().resolve()
    task_file = args.task_file.expanduser().resolve()
    service_config = args.service_config.expanduser().resolve()
    if not iteration_dir.is_dir():
        raise FileNotFoundError(iteration_dir)
    for path in (task_file, service_config):
        if not path.is_file():
            raise FileNotFoundError(path)
    if len(args.instance_ids) != len(set(args.instance_ids)):
        parser.error("--instance-ids must not contain duplicates")
    if args.parallel_workers < 1:
        parser.error("--parallel-workers must be >= 1")
    if args.gpu_ids is not None and len(set(args.gpu_ids)) != len(args.gpu_ids):
        parser.error("--gpu-ids must not contain duplicates")
    if args.seed_timeout_seconds < 1:
        parser.error("--seed-timeout-seconds must be >= 1")

    # Original ASPIRE's bulk EvoSearch path clears buffered keyframes under
    # --no-highlights.  This evaluator is also used for held-out validation,
    # where media must not flow back into development.  Selected diagnostic
    # replays use run_frozen_program.py directly and retain the default.
    os.environ["ASPIRE_CAPTURE_KEYFRAMES"] = "0"

    candidates = discover_candidates(iteration_dir)
    if len(candidates) != args.expected_candidates:
        raise ValueError(
            f"expected {args.expected_candidates} candidates, found "
            f"{len(candidates)}: {sorted(candidates)}"
        )
    summary_path = iteration_dir / "iter_summary.json"
    if summary_path.exists() and not args.resume:
        raise FileExistsError(summary_path)

    runner = Path(__file__).with_name("run_frozen_program.py")
    worker_count, bundles = _candidate_seed_bundles(
        list(args.instance_ids), candidates, args.parallel_workers,
    )
    gpu_slots = queue.Queue()
    for index in range(worker_count):
        gpu_slots.put(args.gpu_ids[index % len(args.gpu_ids)] if args.gpu_ids else None)
    trials_by_candidate: dict[str, list[dict[str, Any]]] = {
        candidate: [] for candidate in candidates
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = {
            executor.submit(
                _evaluate_seed_with_gpu,
                gpu_slots,
                instance_id,
                bundle_candidates,
                args=args,
                passthrough=passthrough,
                iteration_dir=iteration_dir,
                task_file=task_file,
                service_config=service_config,
                runner=runner,
            ): (instance_id, bundle_candidates)
            for instance_id, bundle_candidates in bundles
        }
        for future in concurrent.futures.as_completed(futures):
            instance_id, bundle_candidates = futures[future]
            try:
                for candidate, trial in future.result():
                    trials_by_candidate[candidate].append(trial)
            except Exception as error:
                # A seed resident failure must not abort the other seed
                # bundles.  It is recorded as infrastructure evidence for
                # every candidate not completed on this seed, never as a
                # policy timeout.
                completed = {
                    candidate
                    for candidate, trials in trials_by_candidate.items()
                    if any(t["instance_id"] == instance_id for t in trials)
                }
                for candidate in bundle_candidates:
                    if candidate not in completed:
                        trials_by_candidate[candidate].append(_terminal_trial(
                            instance_id,
                            status="evaluator_infrastructure_error",
                            error=str(error),
                            artifact_dir=None,
                        ))

    results = []
    for candidate, code_path in candidates.items():
        result = _assemble_candidate_result(
            candidate, code_path, trials_by_candidate[candidate], args=args,
            task_file=task_file, service_config=service_config,
        )
        _write_json(code_path.parent / "candidate_result.json", result)
        results.append(result)

    ranked = rank_candidates(results)
    summary = {
        "schema_version": 2,
        "protocol": args.protocol,
        "task_file": str(task_file),
        "instance_ids": list(args.instance_ids),
        "candidate_count": len(ranked),
        "configured_parallel_workers": args.parallel_workers,
        "parallel_workers": worker_count,
        "gpu_ids": args.gpu_ids,
        "seed_timeout_seconds": args.seed_timeout_seconds,
        "scheduling_unit": "candidate_seed_bundle",
        "scheduling_order": "seed_affine_candidate_shards",
        "ranking_rule": [
            "success_rate_desc",
            "average_reward_desc",
            "execution_error_count_asc",
            "candidate_name_asc",
        ],
        "best_candidate": ranked[0]["candidate"],
        "best_success_rate": ranked[0]["success_rate"],
        "candidates": ranked,
    }
    _write_json(summary_path, summary)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run durable Isaac simulation jobs in one long-lived worker.

The worker is deliberately a small boundary around the queue.  Jobs are
claimed from a persistent queue and contain a controller-created argv list;
they are never interpreted by a shell and no job-supplied environment is
accepted.  The worker inherits its own environment (which is where Isaac and
service credentials are configured) and uses a fresh process group for every
job so timeout/shutdown cleanup cannot leave descendants behind.

This module supports both the current ``SimulationQueue`` API and the initial
queue API used by early campaign controllers.  The compatibility code is kept
here so queue state transitions remain owned by the queue implementation.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import inspect
import json
import logging
import math
import os
from pathlib import Path
import re
import selectors
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Iterable, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:  # Current queue implementation.
    from robolab.benchmark.sim_queue import SimulationQueue
except ImportError:  # pragma: no cover - compatibility with an older branch.
    from robolab.benchmark.sim_queue import SQLiteSimulationQueue as SimulationQueue


LOGGER = logging.getLogger("isaac_sim_worker")
_ACTIVE_STATUSES = frozenset({"leased", "running"})
_FORBIDDEN_ENV_KEYS = frozenset({"env", "environment", "environ", "child_env"})
_MAX_COMMAND_ITEMS = 256
_MAX_COMMAND_ITEM_LENGTH = 16 * 1024
_MAX_ERROR_LENGTH = 4000
_SENSITIVE_ENV_RE = re.compile(
    r"(?:^|_)(?:API_KEY|ACCESS_TOKEN|REFRESH_TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTHORIZATION|COOKIE|PRIVATE_KEY)(?:_|$)",
    re.IGNORECASE,
)
_TRUSTED_ENTRYPOINTS = (
    PROJECT_ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2/evaluate_candidates.py",
    PROJECT_ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py",
)
_FROZEN_ENTRYPOINT = _TRUSTED_ENTRYPOINTS[1]
_PERSISTENT_RESULT_PREFIX = "__ROBOLAB_PERSISTENT_RESULT__="
_PERSISTENT_SOFT_TIMEOUT_RE = re.compile(
    r"Trial\s+\d+:\s+soft timeout after\s+(\d+)s"
)
_PERSISTENT_TIMEOUT_RESULT_GRACE_SECONDS = 15.0


class WorkerConfigurationError(ValueError):
    """A job cannot be executed under the worker's path/command policy."""


@dataclass(frozen=True)
class JobContext:
    """Normalized view of a leased queue item."""

    job_id: str
    owner: str
    token: str | None
    job: Any
    record: Any
    attempt: int
    max_attempts: int | None


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    returncode: int | None
    duration_seconds: float
    error: str | None = None


def _attr(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _path_has_symlink(path: Path, stop: Path) -> bool:
    current = path
    while True:
        try:
            if current.is_symlink():
                return True
        except OSError:
            return True
        if current == stop or current.parent == current:
            return False
        current = current.parent


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _resolve_under(path: str | Path, roots: Sequence[Path], *, kind: str,
                   must_exist: bool = False, directory: bool = False) -> Path:
    if not roots:
        raise WorkerConfigurationError(f"no allowed roots configured for {kind}")
    candidate = Path(path).expanduser()
    resolved = candidate.resolve(strict=False)
    matching_root: Path | None = None
    for root in roots:
        try:
            resolved.relative_to(root)
        except ValueError:
            continue
        matching_root = root
        break
    if matching_root is None:
        raise WorkerConfigurationError(f"{kind} escapes worker allowed roots: {candidate}")
    if _path_has_symlink(candidate, matching_root):
        raise WorkerConfigurationError(f"{kind} contains a symlink: {candidate}")
    if must_exist:
        if directory and (not candidate.is_dir() or candidate.is_symlink()):
            raise WorkerConfigurationError(f"{kind} must be a regular directory: {candidate}")
        if not directory and (not candidate.is_file() or candidate.is_symlink()):
            raise WorkerConfigurationError(f"{kind} must be a regular file: {candidate}")
    return resolved


def _normalize_roots(values: Iterable[str | Path]) -> tuple[Path, ...]:
    roots: list[Path] = []
    for raw in values:
        root = Path(raw).expanduser()
        if root.is_symlink():
            raise WorkerConfigurationError(f"allowed root must not be a symlink: {root}")
        root = root.resolve(strict=False)
        if not root.exists() or not root.is_dir():
            raise WorkerConfigurationError(f"allowed root must be an existing directory: {root}")
        roots.append(root)
    return tuple(sorted(set(roots), key=lambda item: len(item.parts), reverse=True))


def _safe_error(error: BaseException | str) -> str:
    text = str(error).strip()
    if not text and isinstance(error, BaseException):
        text = error.__class__.__name__
    return text[:_MAX_ERROR_LENGTH]


def _strict_command(job: Any) -> tuple[str, ...]:
    """Read only a controller-owned argv list; reject opaque payload commands.

    New queue records expose ``job.command``.  During the transition, the
    command may be carried in the immutable payload; this is accepted only as
    an argv list, never as a string, and all environment-shaped fields are
    rejected.  Agents cannot submit jobs directly because queue path and
    payload validation is performed before this worker sees a record.
    """
    command = _attr(job, "command")
    payload = _attr(job, "payload", {})
    if isinstance(payload, Mapping):
        forbidden = _FORBIDDEN_ENV_KEYS.intersection(str(key).lower() for key in payload)
        if forbidden:
            raise WorkerConfigurationError("job payload contains a forbidden environment field")
        if command is None:
            command = payload.get("command") or payload.get("argv")
    if isinstance(command, str) or not isinstance(command, (list, tuple)):
        raise WorkerConfigurationError("job command must be an argv list, not a shell string")
    if not command or len(command) > _MAX_COMMAND_ITEMS:
        raise WorkerConfigurationError("job command must contain 1..256 argv items")
    normalized: list[str] = []
    for item in command:
        if not isinstance(item, str) or not item or len(item) > _MAX_COMMAND_ITEM_LENGTH:
            raise WorkerConfigurationError("job command contains an invalid argv item")
        # NUL cannot be passed to exec and is commonly a sign of malformed
        # serialized payloads.  Keep all other characters intact for paths.
        if "\x00" in item:
            raise WorkerConfigurationError("job command contains NUL")
        normalized.append(item)
    return tuple(normalized)


def _call_variants(method: Any, variants: Sequence[tuple[tuple[Any, ...], dict[str, Any]]]) -> Any:
    """Call a queue method using the first signature-compatible variant."""
    try:
        signature = inspect.signature(method)
    except (TypeError, ValueError):
        signature = None
    last_error: TypeError | None = None
    for args, kwargs in variants:
        if signature is not None:
            try:
                signature.bind(*args, **kwargs)
            except TypeError as error:
                last_error = error
                continue
        try:
            return method(*args, **kwargs)
        except TypeError as error:
            # A C-extension/mock may expose no useful signature.  In that
            # case try the next shape, but never retry a successful transition.
            last_error = error
            if signature is not None:
                raise
    if last_error is not None:
        raise last_error
    raise TypeError("no compatible queue method signature")


class IsaacSimulationWorker:
    """Single-consumer worker for a durable simulation queue."""

    def __init__(self, queue: Any, *, owner_id: str, allowed_roots: Iterable[str | Path],
                 lease_seconds: float = 300.0, poll_seconds: float = 1.0,
                 shutdown_grace_seconds: float = 10.0,
                 resident_idle_seconds: float = 30.0,
                 parent_pid: int | None = None,
                 allowed_entrypoints: Iterable[str | Path] | None = None,
                 health_path: str | Path | None = None) -> None:
        if not owner_id:
            raise ValueError("owner_id must not be empty")
        try:
            lease_value = float(lease_seconds)
            poll_value = float(poll_seconds)
            grace_value = float(shutdown_grace_seconds)
            resident_idle_value = float(resident_idle_seconds)
        except (TypeError, ValueError) as exc:
            raise ValueError("lease/poll/shutdown values are invalid") from exc
        if (
            not math.isfinite(lease_value)
            or not math.isfinite(poll_value)
            or not math.isfinite(grace_value)
            or not math.isfinite(resident_idle_value)
            or lease_value <= 0
            or poll_value < 0
            or grace_value <= 0
            or resident_idle_value < 0
        ):
            raise ValueError("lease/poll/shutdown values are invalid")
        self.queue = queue
        self.owner_id = owner_id
        self.allowed_roots = _normalize_roots(allowed_roots)
        self.lease_seconds = lease_value
        self.poll_seconds = poll_value
        self.shutdown_grace_seconds = grace_value
        self.resident_idle_seconds = resident_idle_value
        if parent_pid is not None and (isinstance(parent_pid, bool) or int(parent_pid) <= 1):
            raise ValueError("parent_pid must be a process id greater than 1")
        self.parent_pid = None if parent_pid is None else int(parent_pid)
        self.allowed_entrypoints = (
            None
            if allowed_entrypoints is None
            else frozenset(Path(path).expanduser().resolve() for path in allowed_entrypoints)
        )
        self._health_path_root: Path | None = None
        self._health_path_lexical: Path | None = None
        self.health_path = (
            None
            if health_path is None
            else _resolve_under(health_path, self.allowed_roots, kind="health_file")
        )
        if health_path is not None:
            lexical = Path(health_path).expanduser()
            if not lexical.is_absolute():
                lexical = Path.cwd() / lexical
            lexical = lexical.absolute()
            resolved = lexical.resolve(strict=False)
            self._health_path_root = next(
                root for root in self.allowed_roots
                if _is_relative_to(resolved, root)
            )
            self._health_path_lexical = lexical
        self.stop_event = threading.Event()
        self._active_proc: subprocess.Popen[str] | None = None
        self._persistent_proc: subprocess.Popen[str] | None = None
        self._active_lock = threading.Lock()

    def _write_health(self, status: str, *, job_id: str | None = None) -> None:
        if self.health_path is None:
            return
        path = self._health_path_lexical or self.health_path
        assert path is not None
        if self._health_path_root is not None and _path_has_symlink(
            path, self._health_path_root
        ):
            raise WorkerConfigurationError("health_file path contains a symlink")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise WorkerConfigurationError("health_file must not be a symlink")
        temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
        payload = {
            "schema_version": 1,
            "pid": os.getpid(),
            "owner_id": self.owner_id,
            "status": status,
            "job_id": job_id,
            "updated_at": time.time(),
        }
        try:
            with temporary.open("x", encoding="utf-8") as stream:
                json.dump(payload, stream, sort_keys=True, ensure_ascii=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _validated_command(self, job: Any) -> tuple[str, ...]:
        command = _strict_command(job)
        if self.allowed_entrypoints is None:
            return command
        if len(command) < 2:
            raise WorkerConfigurationError("simulation command is missing its entrypoint")
        if Path(command[0]).expanduser().resolve() != Path(sys.executable).resolve():
            raise WorkerConfigurationError("simulation command uses an untrusted Python executable")
        entrypoint = _resolve_under(
            command[1], self.allowed_roots, kind="simulation entrypoint", must_exist=True
        )
        if entrypoint not in self.allowed_entrypoints:
            raise WorkerConfigurationError(f"untrusted simulation entrypoint: {entrypoint}")
        return command

    @staticmethod
    def _child_environment(
        *,
        timeout_seconds: float | None = None,
        max_attempts: int | None = None,
    ) -> dict[str, str]:
        """Build the tightly filtered environment for one native replay.

        Controller-owned ``ASPIRE_*`` values are deliberately not copied from
        the worker's own environment: doing that would let a queued command
        inherit scheduler/queue state and accidentally submit another job.
        The two values below are different.  They are execution-contract
        values, not routing state, and must reach the native ASPIRE runner so
        its soft trial watchdog agrees with the queue's hard job deadline.
        They are derived from the immutable queue job, never from arbitrary
        job-provided environment data.
        """
        environment = {}
        for key, value in os.environ.items():
            if key.startswith("ASPIRE_") or key.startswith("CODEX_"):
                continue
            if _SENSITIVE_ENV_RE.search(key):
                continue
            environment[key] = value
        environment.setdefault("PYTHONUNBUFFERED", "1")
        if timeout_seconds is not None:
            # Queue unit tests and compatibility callers may use a fractional
            # timeout.  The native ASPIRE runner accepts an integer contract,
            # so round up rather than turning a sub-second value into zero.
            timeout = max(1, math.ceil(float(timeout_seconds)))
            if timeout <= 0:
                raise WorkerConfigurationError(
                    "native trial timeout must be a positive integer"
                )
            environment["ASPIRE_TRIAL_TIMEOUT_SECONDS"] = str(timeout)
        if max_attempts is not None:
            attempts = int(max_attempts)
            if attempts <= 0:
                raise WorkerConfigurationError(
                    "native trial attempt budget must be positive"
                )
            environment["ASPIRE_MAX_TRIAL_ATTEMPTS"] = str(attempts)
        return environment

    def request_stop(self, *_signal_args: Any) -> None:
        self.stop_event.set()
        with self._active_lock:
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            self._terminate_process_group(proc, force=False)
        persistent = self._persistent_proc
        if persistent is not None and persistent.poll() is None:
            self._terminate_process_group(persistent, force=False)

    def _claim(self) -> JobContext | None:
        method = getattr(self.queue, "claim_next", None) or getattr(self.queue, "lease_next", None)
        if method is None:
            method = getattr(self.queue, "claim", None) or getattr(self.queue, "lease", None)
        if method is None:
            raise RuntimeError("queue does not expose claim_next/lease_next")
        lease = _call_variants(method, [
            ((self.owner_id,), {"lease_seconds": self.lease_seconds}),
            ((self.owner_id, self.lease_seconds), {}),
            ((), {"owner_id": self.owner_id, "lease_seconds": self.lease_seconds}),
            ((), {"owner": self.owner_id, "lease_seconds": self.lease_seconds}),
        ])
        if lease is None:
            return None
        record = _attr(lease, "record", lease)
        job = _attr(lease, "job", record)
        job_id = _attr(lease, "job_id") or _attr(record, "job_id") or _attr(job, "job_id")
        if not isinstance(job_id, str) or not job_id:
            raise RuntimeError("queue returned a job without job_id")
        token = _attr(lease, "lease_token") or _attr(lease, "token") or _attr(record, "lease_token")
        attempt_raw = _attr(lease, "attempt", _attr(record, "attempt", 1))
        try:
            attempt = int(attempt_raw)
        except (TypeError, ValueError):
            attempt = 1
        max_attempts_raw = _attr(job, "max_attempts", _attr(record, "max_attempts"))
        if max_attempts_raw is None:
            payload = _attr(job, "payload", _attr(record, "payload", {}))
            if isinstance(payload, Mapping):
                max_attempts_raw = payload.get("max_attempts")
        try:
            max_attempts = None if max_attempts_raw is None else int(max_attempts_raw)
        except (TypeError, ValueError):
            max_attempts = None
        return JobContext(job_id, self.owner_id, token, job, record, attempt, max_attempts)

    def _mark_running(self, context: JobContext) -> None:
        method = getattr(self.queue, "mark_running", None) or getattr(self.queue, "start_running", None)
        if method is None:
            return
        variants = [
            ((context.job_id, context.owner, context.token), {}),
            ((context.job_id, context.owner), {"lease_token": context.token}),
            ((context.job_id, context.owner, self.lease_seconds), {}),
            ((context.job_id, context.owner), {"lease_seconds": self.lease_seconds}),
        ]
        _call_variants(method, variants)

    def _heartbeat(self, context: JobContext) -> None:
        method = getattr(self.queue, "heartbeat", None)
        if method is None:
            return
        variants = [
            ((context.job_id, context.owner, context.token), {"lease_seconds": self.lease_seconds}),
            ((context.job_id, context.owner), {"lease_token": context.token, "lease_seconds": self.lease_seconds}),
            ((context.job_id, context.owner, self.lease_seconds), {}),
            ((context.job_id, context.owner), {"lease_seconds": self.lease_seconds}),
        ]
        _call_variants(method, variants)

    def _mark_success(self, context: JobContext, summary: Mapping[str, Any], artifacts: Sequence[Path]) -> None:
        method = getattr(self.queue, "complete", None)
        if method is not None:
            _call_variants(method, [
                ((context.job_id, context.owner, context.token, dict(summary)), {}),
                ((context.job_id, context.owner, dict(summary)), {}),
                ((context.job_id, context.owner), {"lease_token": context.token, "result": dict(summary)}),
                ((context.job_id, context.owner), {"result": dict(summary)}),
            ])
            return
        method = getattr(self.queue, "complete_success", None)
        if method is None:
            raise RuntimeError("queue does not expose complete/complete_success")
        _call_variants(method, [
            ((context.job_id, context.owner, context.token, dict(summary)), {"artifacts": artifacts}),
            ((context.job_id, context.owner, context.token), {"result_summary": dict(summary), "artifacts": artifacts}),
            ((context.job_id, context.owner, context.token, dict(summary)), {}),
        ])

    def _mark_failure(self, context: JobContext, error: str, *, timed_out: bool = False) -> None:
        if timed_out:
            method = getattr(self.queue, "complete_timed_out", None)
            if method is not None:
                _call_variants(method, [
                    ((context.job_id, context.owner, context.token, error), {"retry": True}),
                    ((context.job_id, context.owner, context.token), {"error": error, "retry": True}),
                    ((context.job_id, context.owner, context.token, error), {}),
                    ((context.job_id, context.owner, context.token), {"error": error}),
                ])
                return
        method = getattr(self.queue, "fail", None) or getattr(self.queue, "complete_failed", None)
        if method is None:
            raise RuntimeError("queue does not expose fail/complete_failed")
        _call_variants(method, [
            ((context.job_id, context.owner, context.token, error), {"retry": True}),
            ((context.job_id, context.owner, error), {"retry": True}),
            ((context.job_id, context.owner, context.token, error), {}),
            ((context.job_id, context.owner, error), {}),
            ((context.job_id, context.owner), {"lease_token": context.token, "error": error, "retry": True}),
        ])

    @staticmethod
    def _terminate_process_group(proc: subprocess.Popen[str], *, force: bool) -> None:
        sig = signal.SIGKILL if force else signal.SIGTERM
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass

    def _collect_artifacts(self, output_dir: Path) -> list[Path]:
        if not output_dir.exists() or output_dir.is_symlink():
            return []
        artifacts: list[Path] = []
        for path in output_dir.rglob("*"):
            if path.name == "result.json" or path.name.startswith(".result."):
                continue
            try:
                if path.is_file() and not path.is_symlink():
                    path.resolve().relative_to(output_dir.resolve())
                    artifacts.append(path)
            except (OSError, ValueError):
                continue
        return artifacts

    def _write_worker_summary(self, output_dir: Path, summary: Mapping[str, Any]) -> None:
        """Leave a small audit record without trusting job-provided filenames."""
        output_dir.mkdir(parents=True, exist_ok=True)
        target = output_dir / "worker_result.json"
        if target.is_symlink():
            raise WorkerConfigurationError("worker_result.json is a symlink")
        temporary = output_dir / f".worker_result.{uuid.uuid4().hex}.tmp"
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(dict(summary), stream, sort_keys=True, ensure_ascii=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)

    @staticmethod
    def _is_resident_replay(command: Sequence[str]) -> bool:
        return len(command) >= 2 and Path(command[1]).resolve() == _FROZEN_ENTRYPOINT.resolve()

    def _stop_persistent_executor(self, *, force: bool = False) -> None:
        proc = self._persistent_proc
        self._persistent_proc = None
        if proc is None or proc.poll() is not None:
            return
        if not force and proc.stdin is not None:
            try:
                proc.stdin.close()
                proc.wait(timeout=self.shutdown_grace_seconds)
                return
            except (BrokenPipeError, subprocess.TimeoutExpired):
                pass
        self._terminate_process_group(proc, force=force)
        try:
            proc.wait(timeout=self.shutdown_grace_seconds)
        except subprocess.TimeoutExpired:
            self._terminate_process_group(proc, force=True)
            proc.wait()

    def _start_persistent_executor(
        self, command: Sequence[str], *, cwd: Path, child_env: Mapping[str, str]
    ) -> subprocess.Popen[str]:
        proc = self._persistent_proc
        if proc is not None and proc.poll() is None:
            return proc
        proc = subprocess.Popen(
            [command[0], "-m", "policies.aspire_family.persistent_evaluate"],
            cwd=str(cwd), env=dict(child_env), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            bufsize=1, start_new_session=True,
        )
        self._persistent_proc = proc
        return proc

    def _execute_resident_replay(
        self,
        context: JobContext,
        command: Sequence[str],
        *,
        cwd: Path,
        log_path: Path,
        timeout: float,
        child_env: Mapping[str, str],
    ) -> ExecutionResult:
        """Execute one queue item in a reusable Isaac child.

        The child emits one prefixed JSON response. All other stdout is copied
        into this job's runner log. A scene fingerprint change asks us to
        recycle once and resend the still-unexecuted request.
        """
        started = time.monotonic()
        deadline = started + timeout
        request_id = uuid.uuid4().hex
        request = {
            "request_id": request_id,
            "command": list(command),
            "max_attempts": context.max_attempts or 1,
        }
        recycle_count = 0
        with log_path.open("a", encoding="utf-8", buffering=1) as log:
            log.write(
                f"\n[{time.time():.3f}] resident worker dispatch "
                f"job={context.job_id} attempt={context.attempt}\n"
            )
            while True:
                proc = self._start_persistent_executor(
                    command, cwd=cwd, child_env=child_env
                )
                assert proc.stdin is not None and proc.stdout is not None
                with self._active_lock:
                    self._active_proc = proc
                try:
                    proc.stdin.write(json.dumps(request, sort_keys=True) + "\n")
                    proc.stdin.flush()
                except BrokenPipeError:
                    self._stop_persistent_executor(force=True)
                    if recycle_count < 1:
                        recycle_count += 1
                        continue
                    return ExecutionResult(
                        "failed", proc.returncode, time.monotonic() - started,
                        "resident Isaac executor closed its request stream",
                    )

                selector = selectors.DefaultSelector()
                selector.register(proc.stdout, selectors.EVENT_READ)
                # Do not mix selector readiness with TextIOWrapper.readline().
                # readline() may read several OS-pipe lines into its private
                # buffer while returning only the first one; the result line
                # then has no remaining fd readiness event and the queue job
                # waits until its outer timeout.  Read the fd directly and
                # split complete UTF-8 lines ourselves.
                stdout_buffer = bytearray()
                policy_timeout_seconds: int | None = None
                policy_timeout_observed_at: float | None = None
                heartbeat_interval = max(1.0, min(30.0, self.lease_seconds / 3.0))
                next_heartbeat = time.monotonic() + heartbeat_interval
                response: dict[str, Any] | None = None
                try:
                    while response is None:
                        now = time.monotonic()
                        if self.stop_event.is_set():
                            self._stop_persistent_executor(force=False)
                            return ExecutionResult(
                                "interrupted", proc.returncode,
                                time.monotonic() - started,
                                "worker shutdown interrupted simulation",
                            )
                        if now >= deadline:
                            self._stop_persistent_executor(force=True)
                            return ExecutionResult(
                                "timed_out", None, time.monotonic() - started,
                                f"simulation timed out after {timeout:g}s",
                            )
                        if (
                            policy_timeout_observed_at is not None
                            and now - policy_timeout_observed_at
                            >= _PERSISTENT_TIMEOUT_RESULT_GRACE_SECONDS
                        ):
                            # Isaac/Kit may replace Python's SIGINT handler.
                            # In that case ASPIRE's soft-timeout watchdog can
                            # terminate or wedge the resident evaluator before
                            # it emits its structured result.  The timeout is a
                            # scored policy outcome, not a queue failure: recycle
                            # the resident child and let the next job proceed.
                            self._stop_persistent_executor(force=True)
                            return ExecutionResult(
                                "timed_out", proc.returncode,
                                time.monotonic() - started,
                                "policy execution soft timeout after "
                                f"{policy_timeout_seconds}s; resident executor "
                                "did not emit a result within the shutdown grace",
                            )
                        if now >= next_heartbeat:
                            try:
                                self._heartbeat(context)
                            except sqlite3.OperationalError as exc:
                                if "locked" not in str(exc).lower():
                                    raise
                            self._write_health("running", job_id=context.job_id)
                            next_heartbeat = now + heartbeat_interval
                        events = selector.select(
                            timeout=min(0.5, max(0.01, deadline - now))
                        )
                        if not events:
                            if proc.poll() is not None:
                                returncode = proc.returncode
                                self._stop_persistent_executor(force=True)
                                if self.stop_event.is_set():
                                    return ExecutionResult(
                                        "interrupted", returncode,
                                        time.monotonic() - started,
                                        "worker shutdown interrupted simulation",
                                    )
                                if policy_timeout_seconds is not None:
                                    return ExecutionResult(
                                        "timed_out", returncode,
                                        time.monotonic() - started,
                                        "policy execution soft timeout after "
                                        f"{policy_timeout_seconds}s; resident executor "
                                        "exited before emitting its result",
                                    )
                                if recycle_count < 1:
                                    recycle_count += 1
                                    break
                                return ExecutionResult(
                                    "failed", returncode,
                                    time.monotonic() - started,
                                    f"resident Isaac executor exited with status {returncode}",
                                )
                            continue
                        chunk = os.read(proc.stdout.fileno(), 64 * 1024)
                        if not chunk:
                            returncode = proc.poll()
                            # EOF can race process-state publication: keeping
                            # this Popen object lets every following queue job
                            # redispatch to an already-dead stdout stream.
                            # Clear/reap it immediately, and give one fresh
                            # resident process the still-unreported request.
                            self._stop_persistent_executor(force=True)
                            if self.stop_event.is_set():
                                return ExecutionResult(
                                    "interrupted", returncode,
                                    time.monotonic() - started,
                                    "worker shutdown interrupted simulation",
                                )
                            if policy_timeout_seconds is not None:
                                return ExecutionResult(
                                    "timed_out", returncode,
                                    time.monotonic() - started,
                                    "policy execution soft timeout after "
                                    f"{policy_timeout_seconds}s; resident executor "
                                    "closed stdout before emitting its result",
                                )
                            if recycle_count < 1:
                                recycle_count += 1
                                break
                            return ExecutionResult(
                                "failed", returncode, time.monotonic() - started,
                                "resident Isaac executor closed stdout before its result",
                            )
                        stdout_buffer.extend(chunk)
                        while b"\n" in stdout_buffer:
                            raw_line, _, remainder = stdout_buffer.partition(b"\n")
                            stdout_buffer[:] = remainder
                            line = raw_line.decode("utf-8", errors="replace") + "\n"
                            if line.startswith(_PERSISTENT_RESULT_PREFIX):
                                candidate = json.loads(
                                    line[len(_PERSISTENT_RESULT_PREFIX):]
                                )
                                if candidate.get("request_id") == request_id:
                                    response = candidate
                                    break
                            else:
                                log.write(line)
                                timeout_match = _PERSISTENT_SOFT_TIMEOUT_RE.search(line)
                                if timeout_match is not None:
                                    policy_timeout_seconds = int(timeout_match.group(1))
                                    policy_timeout_observed_at = time.monotonic()
                finally:
                    selector.close()
                    with self._active_lock:
                        self._active_proc = None

                # The resident died without a structured response and was
                # recycled above.  Re-enter the outer loop and resend once.
                if response is None:
                    continue

                status = str(response.get("status"))
                if status == "recycle":
                    self._stop_persistent_executor(force=False)
                    if recycle_count >= 1:
                        return ExecutionResult(
                            "failed", None, time.monotonic() - started,
                            "resident executor repeatedly rejected the job fingerprint",
                        )
                    recycle_count += 1
                    continue
                returncode = response.get("returncode")
                error = response.get("error")
                if response.get("fatal"):
                    self._stop_persistent_executor(force=False)
                log.write(
                    f"[{time.time():.3f}] resident worker result status={status} "
                    f"returncode={returncode}\n"
                )
                return ExecutionResult(
                    "succeeded" if status == "succeeded" else "failed",
                    None if returncode is None else int(returncode),
                    time.monotonic() - started,
                    None if error is None else str(error),
                )

    def _execute(self, context: JobContext) -> ExecutionResult:
        job = context.job
        command = self._validated_command(job)
        payload = _attr(job, "payload", {})
        if not isinstance(payload, Mapping):
            payload = {}
        output_raw = _attr(job, "output_dir")
        if output_raw is None:
            raise WorkerConfigurationError("job output_dir is required")
        output_dir = _resolve_under(output_raw, self.allowed_roots, kind="output_dir", must_exist=False)
        if output_dir.exists() and not output_dir.is_dir():
            raise WorkerConfigurationError("output_dir must be a directory")
        output_dir.mkdir(parents=True, exist_ok=True)
        cwd_raw = _attr(job, "cwd") or _attr(job, "working_dir") or _attr(job, "workdir")
        if cwd_raw is None:
            cwd_raw = payload.get("cwd") or payload.get("working_dir") or payload.get("workdir") or payload.get("wd")
        if cwd_raw is None:
            cwd_raw = output_dir
        cwd = _resolve_under(cwd_raw, self.allowed_roots, kind="cwd", must_exist=True, directory=True)
        log_raw = _attr(job, "log_path") or _attr(job, "log")
        if log_raw is None:
            log_raw = payload.get("log_path") or payload.get("log")
        if log_raw is None:
            log_raw = output_dir / "worker.log"
        log_path = _resolve_under(log_raw, self.allowed_roots, kind="log_path", must_exist=False)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.is_symlink():
            raise WorkerConfigurationError("log_path must not be a symlink")
        timeout_raw = _attr(job, "timeout_seconds")
        if timeout_raw is None:
            timeout_raw = _attr(job, "payload", {}).get("timeout_seconds", 1800.0)
        try:
            timeout = float(timeout_raw)
        except (TypeError, ValueError) as error:
            raise WorkerConfigurationError("timeout_seconds must be numeric") from error
        if not (timeout > 0) or timeout > 7 * 24 * 3600:
            raise WorkerConfigurationError("timeout_seconds is outside worker limits")

        start = time.monotonic()
        status = "succeeded"
        returncode: int | None = None
        error: str | None = None
        child_env = self._child_environment(
            timeout_seconds=timeout,
            max_attempts=context.max_attempts,
        )
        proc: subprocess.Popen[str] | None = None
        if self._is_resident_replay(command):
            result = self._execute_resident_replay(
                context, command, cwd=cwd, log_path=log_path, timeout=timeout,
                child_env=child_env,
            )
            summary = {
                "schema_version": 1, "job_id": context.job_id,
                "attempt": context.attempt, "status": result.status,
                "returncode": result.returncode,
                "duration_seconds": round(result.duration_seconds, 6),
                "resident_isaac_worker": True,
            }
            if result.error:
                summary["error"] = _safe_error(result.error)
            self._write_worker_summary(output_dir, summary)
            return result
        # An aggregate evaluator owns its own bounded resident pool.  Never
        # keep this queue worker's previous single-replay Isaac process alive
        # underneath it, otherwise one configured worker becomes two GPU
        # processes for the entire EvoSearch/validation job.
        self._stop_persistent_executor(force=False)
        try:
            with log_path.open("a", encoding="utf-8", buffering=1) as log:
                log.write(f"\n[{time.time():.3f}] worker launch job={context.job_id} attempt={context.attempt}\n")
                proc = subprocess.Popen(
                    list(command), cwd=str(cwd), env=child_env, stdout=log,
                    stderr=subprocess.STDOUT, text=True, start_new_session=True,
                )
                with self._active_lock:
                    self._active_proc = proc
                heartbeat_interval = max(1.0, min(30.0, self.lease_seconds / 3.0))
                next_heartbeat = time.monotonic() + heartbeat_interval
                deadline = time.monotonic() + timeout
                while proc.poll() is None:
                    if self.stop_event.is_set():
                        self._terminate_process_group(proc, force=False)
                    now = time.monotonic()
                    if now >= deadline:
                        status = "timed_out"
                        error = f"simulation timed out after {timeout:g}s"
                        self._terminate_process_group(proc, force=False)
                        try:
                            proc.wait(timeout=self.shutdown_grace_seconds)
                        except subprocess.TimeoutExpired:
                            self._terminate_process_group(proc, force=True)
                            proc.wait()
                        break
                    if now >= next_heartbeat:
                        try:
                            self._heartbeat(context)
                        except sqlite3.OperationalError as heartbeat_error:
                            message = str(heartbeat_error).lower()
                            if (
                                "database is locked" not in message
                                and "database table is locked" not in message
                            ):
                                raise
                            # A transient queue writer collision is not a
                            # simulation failure. Keep the child alive and
                            # retry shortly; the lease has a much larger
                            # safety window than this retry interval.
                            LOGGER.warning(
                                "queue heartbeat busy job=%s; will retry",
                                context.job_id,
                            )
                            self._write_health("running", job_id=context.job_id)
                            next_heartbeat = time.monotonic() + 1.0
                            continue
                        # Queue heartbeats keep the lease alive; publish the
                        # same liveness signal so a controller does not
                        # mistake a long-running native job for a dead worker.
                        self._write_health("running", job_id=context.job_id)
                        next_heartbeat = now + heartbeat_interval
                    try:
                        proc.wait(timeout=min(0.5, max(0.01, deadline - now)))
                    except subprocess.TimeoutExpired:
                        continue
                returncode = proc.returncode
                if status == "succeeded" and (self.stop_event.is_set() or returncode != 0):
                    status = "interrupted" if self.stop_event.is_set() else "failed"
                    error = "worker shutdown interrupted simulation" if self.stop_event.is_set() else f"simulation exited with status {returncode}"
                log.write(f"[{time.time():.3f}] worker exit status={status} returncode={returncode}\n")
        except BaseException:
            if proc is not None and proc.poll() is None:
                self._terminate_process_group(proc, force=False)
                try:
                    proc.wait(timeout=self.shutdown_grace_seconds)
                except subprocess.TimeoutExpired:
                    self._terminate_process_group(proc, force=True)
                    proc.wait()
            raise
        finally:
            with self._active_lock:
                self._active_proc = None
        duration = time.monotonic() - start
        summary = {"schema_version": 1, "job_id": context.job_id, "attempt": context.attempt, "status": status, "returncode": returncode, "duration_seconds": round(duration, 6)}
        if error:
            summary["error"] = _safe_error(error)
        self._write_worker_summary(output_dir, summary)
        return ExecutionResult(status, returncode, duration, error)

    def run_once(self) -> bool:
        try:
            context = self._claim()
        except Exception:
            LOGGER.exception("failed to claim simulation job")
            return False
        if context is None:
            self._write_health("idle")
            return False
        self._write_health("running", job_id=context.job_id)
        try:
            self._mark_running(context)
            result = self._execute(context)
            summary = {"status": result.status, "returncode": result.returncode, "duration_seconds": round(result.duration_seconds, 6), "attempt": context.attempt}
            artifacts = self._collect_artifacts(_resolve_under(_attr(context.job, "output_dir"), self.allowed_roots, kind="output_dir"))
            if result.status == "succeeded":
                self._mark_success(context, summary, artifacts)
            else:
                self._mark_failure(context, _safe_error(result.error or result.status), timed_out=result.status == "timed_out")
        except Exception as error:
            LOGGER.exception("simulation job failed job=%s", context.job_id)
            try:
                self._mark_failure(context, _safe_error(error))
            except Exception:
                LOGGER.exception("failed to record simulation failure job=%s", context.job_id)
        finally:
            self._write_health("idle")
        return True

    def run(self, *, once: bool = False) -> int:
        self._write_health("starting")
        watchdog: threading.Thread | None = None
        idle_wait = self.poll_seconds
        last_job_finished_at = time.monotonic()
        if self.parent_pid is not None:
            watchdog = threading.Thread(
                target=self._watch_parent, name="parent-watchdog", daemon=True
            )
            watchdog.start()
        try:
            while not self.stop_event.is_set():
                had_job = self.run_once()
                if once or self.stop_event.is_set():
                    break
                if had_job:
                    last_job_finished_at = time.monotonic()
                    idle_wait = self.poll_seconds
                else:
                    persistent = self._persistent_proc
                    if (
                        persistent is not None
                        and persistent.poll() is None
                        and time.monotonic() - last_job_finished_at
                        >= self.resident_idle_seconds
                    ):
                        # Release CUDA/RTX state while the Actor reasons or a
                        # sibling worker runs an aggregate seed-bundle job.
                        self._stop_persistent_executor(force=False)
                    self.stop_event.wait(idle_wait)
                    idle_wait = min(2.0, max(self.poll_seconds, idle_wait * 1.5))
        finally:
            self.stop_event.set()
            self._stop_persistent_executor(force=False)
            self._write_health("stopped")
        return 0

    def _watch_parent(self) -> None:
        assert self.parent_pid is not None
        while not self.stop_event.wait(0.5):
            if os.getppid() != self.parent_pid:
                LOGGER.warning(
                    "parent controller %s exited; stopping worker", self.parent_pid
                )
                self.request_stop()
                return


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", required=True, type=Path, help="SQLite simulation queue path")
    parser.add_argument(
        "--campaign-id", default="default",
        help="campaign namespace whose jobs this worker may claim",
    )
    parser.add_argument(
        "--queue-namespace", default=None,
        help="optional queue namespace (defaults to --campaign-id)",
    )
    parser.add_argument("--wave-id", default="default")
    parser.add_argument("--controller-id", default="default")
    parser.add_argument("--worker-pool-id", default="default")
    parser.add_argument("--allowed-root", action="append", required=True, type=Path, help="root allowed for job cwd/log/output paths (repeatable)")
    parser.add_argument("--owner-id", default=None, help="stable worker lease owner id")
    parser.add_argument("--lease-seconds", type=float, default=300.0)
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    parser.add_argument("--shutdown-grace-seconds", type=float, default=10.0)
    parser.add_argument(
        "--resident-idle-seconds",
        type=float,
        default=30.0,
        help="release an idle resident Isaac child after this many seconds",
    )
    parser.add_argument("--parent-pid", type=int, default=None, help="controller PID; worker exits when it disappears")
    parser.add_argument("--health-file", type=Path, default=None, help="optional atomic worker health JSON path")
    parser.add_argument("--once", action="store_true", help="process at most one job and exit")
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    owner_id = args.owner_id or f"isaac-worker-{os.getpid()}-{uuid.uuid4().hex[:12]}"
    roots = _normalize_roots(args.allowed_root)
    queue = SimulationQueue(
        args.queue,
        allowed_roots=roots,
        campaign_id=args.campaign_id,
        queue_namespace=args.queue_namespace,
        wave_id=args.wave_id,
        controller_id=args.controller_id,
        worker_pool_id=args.worker_pool_id,
        lease_seconds=args.lease_seconds,
    )
    worker = IsaacSimulationWorker(queue, owner_id=owner_id, allowed_roots=roots, lease_seconds=args.lease_seconds, poll_seconds=args.poll_seconds, shutdown_grace_seconds=args.shutdown_grace_seconds, resident_idle_seconds=args.resident_idle_seconds, parent_pid=args.parent_pid, allowed_entrypoints=_TRUSTED_ENTRYPOINTS, health_path=args.health_file)
    signal.signal(signal.SIGTERM, worker.request_stop)
    signal.signal(signal.SIGINT, worker.request_stop)
    return worker.run(once=args.once)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

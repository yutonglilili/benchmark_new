"""Controller-side execution boundary for serialized simulation work."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time
from typing import Mapping, Sequence

from .sim_queue import (
    JobRecord,
    QueueCapacityError,
    SimulationJob,
    SimulationQueue,
    file_sha256,
)


TERMINAL_STATUSES = frozenset({"succeeded", "failed", "timed_out"})


def _absolute_lexical(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _contains_symlink(path: Path) -> bool:
    current = _absolute_lexical(path)
    while True:
        if current.is_symlink():
            return True
        if current.parent == current:
            return False
        current = current.parent


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def is_simulation_command(command: Sequence[str]) -> bool:
    """Return whether argv enters the Lift2/Isaac evaluation path."""
    simulation_entrypoints = {
        "evaluate_candidates.py",
        "run_frozen_program.py",
        "evaluate.py",
    }
    return any(Path(item).name in simulation_entrypoints for item in command)


def _option(command: Sequence[str], name: str) -> str | None:
    try:
        index = command.index(name)
    except ValueError:
        return None
    if index + 1 >= len(command):
        raise ValueError(f"{name} has no value in simulation command")
    return command[index + 1]


def _input_files(command: Sequence[str]) -> list[Path]:
    files: list[Path] = []
    for option in ("--task-file", "--replay-code", "--seed-file", "--service-config"):
        value = _option(command, option)
        if value is not None:
            files.append(_absolute_lexical(value))
    iteration = _option(command, "--iteration-dir")
    if iteration is not None:
        root = _absolute_lexical(iteration)
        files.extend(sorted(root.glob("candidate_*/code.py")))
        files.extend(sorted(root.glob("candidate_*/candidate-manifest.json")))
    unique: dict[Path, None] = {}
    for path in files:
        if not path.is_file() or _contains_symlink(path):
            raise FileNotFoundError(f"simulation command input is not a regular file: {path}")
        unique[path] = None
    return list(unique)


def _command_identity(command: Sequence[str], inputs: Mapping[str, str]) -> str:
    value = json.dumps(
        {"command": list(command), "inputs": dict(inputs)},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return "sim-" + hashlib.sha256(value.encode("utf-8")).hexdigest()


class QueuedSimulationExecutor:
    """Submit one native evaluation command and wait for its durable result."""

    def __init__(
        self,
        db_path: Path,
        *,
        campaign_root: Path,
        project_root: Path,
        poll_interval_seconds: float,
        lease_seconds: float,
        campaign_id: str = "default",
        queue_namespace: str | None = None,
        wave_id: str = "default",
        controller_id: str = "default",
        worker_pool_id: str = "default",
        worker_health_path: Path | None = None,
        worker_liveness_deadline_seconds: float | None = None,
        max_queue_depth: int | None = None,
        submit_timeout_seconds: float = 300.0,
    ) -> None:
        if _contains_symlink(campaign_root) or _contains_symlink(project_root):
            raise ValueError("campaign/project roots must not contain symlinks")
        self.campaign_root = _absolute_lexical(campaign_root).resolve()
        self.project_root = _absolute_lexical(project_root).resolve()
        self.queue = SimulationQueue(
            db_path,
            input_roots=(self.project_root, self.campaign_root),
            output_roots=(self.project_root, self.campaign_root),
            lease_seconds=lease_seconds,
            campaign_id=campaign_id,
            queue_namespace=queue_namespace,
            wave_id=wave_id,
            controller_id=controller_id,
            worker_pool_id=worker_pool_id,
            max_queue_depth=max_queue_depth,
        )
        self.poll_interval_seconds = float(poll_interval_seconds)
        if (
            not math.isfinite(self.poll_interval_seconds)
            or self.poll_interval_seconds <= 0
        ):
            raise ValueError("poll_interval_seconds must be positive")
        self.campaign_id = str(campaign_id)
        self.queue_namespace = None if queue_namespace is None else str(queue_namespace)
        self.wave_id = str(wave_id)
        self.controller_id = str(controller_id)
        self.worker_pool_id = str(worker_pool_id)
        self.worker_health_path = None
        if worker_health_path is not None:
            health_path = _absolute_lexical(worker_health_path).absolute()
            if _contains_symlink(health_path):
                raise ValueError("worker health path must not contain symlinks")
            health_resolved = health_path.resolve(strict=False)
            if not any(
                _is_relative_to(health_resolved, root)
                for root in (self.project_root, self.campaign_root)
            ):
                raise ValueError("worker health path must be inside project or campaign root")
            # Preserve lexical spelling so a later symlink replacement is
            # visible to _check_worker_liveness instead of being hidden by
            # resolve().
            self.worker_health_path = health_path
        self.worker_liveness_deadline_seconds = float(
            worker_liveness_deadline_seconds
            if worker_liveness_deadline_seconds is not None
            else 60.0
        )
        if (
            not math.isfinite(self.worker_liveness_deadline_seconds)
            or self.worker_liveness_deadline_seconds <= 0
        ):
            raise ValueError("worker_liveness_deadline_seconds must be positive")
        self.submit_timeout_seconds = float(submit_timeout_seconds)
        if (
            not math.isfinite(self.submit_timeout_seconds)
            or self.submit_timeout_seconds <= 0
        ):
            raise ValueError("submit_timeout_seconds must be positive")
        self._health_wait_started = time.monotonic()

    def execute(
        self,
        command: Sequence[str],
        log_path: Path,
        *,
        timeout_seconds: int,
        max_attempts: int,
        task_id: str | None = None,
        phase: str | None = None,
        scene_usd: Path | None = None,
    ) -> JobRecord:
        if not is_simulation_command(command):
            raise ValueError("queued executor accepts only simulation commands")
        command = tuple(str(item) for item in command)
        task_file_value = _option(command, "--task-file")
        if task_file_value is None:
            raise ValueError("simulation command is missing --task-file")
        task_file = _absolute_lexical(task_file_value)
        replay = _option(command, "--replay-code")
        iteration = _option(command, "--iteration-dir")
        if replay is not None:
            code_path = _absolute_lexical(replay)
        elif iteration is not None:
            candidates = sorted(_absolute_lexical(iteration).glob("candidate_*/code.py"))
            if not candidates:
                raise FileNotFoundError("queued candidate evaluation has no candidate code")
            code_path = candidates[0]
        else:
            raise ValueError("simulation command has neither replay code nor candidate directory")
        inputs = {
            str(path): file_sha256(path)
            for path in _input_files(command)
        }
        command_key = _command_identity(command, inputs)
        output_value = _option(command, "--output-dir")
        if output_value is not None:
            output_dir = _absolute_lexical(output_value)
        elif iteration is not None:
            # ``evaluate_candidates.py`` writes its real artifacts below the
            # iteration directory and has no output-dir flag.  The queue only
            # needs a durable ownership key, not that artifact directory
            # itself.  Using the whole iteration as that key made a corrected
            # resume conflict with a prior evaluator command (for example an
            # EULA-blocked replay) solely because the command changed.
            output_dir = (
                _absolute_lexical(iteration)
                / ".simulation-queue"
                / command_key
            )
        else:
            output_dir = _absolute_lexical(log_path).parent
        instance_values: list[int] = []
        if "--instance-ids" in command:
            index = command.index("--instance-ids") + 1
            while index < len(command) and not command[index].startswith("--"):
                instance_values.append(int(command[index]))
                index += 1
        protocol = _option(command, "--protocol") or "unknown"
        task_id = task_id or task_file.stem
        phase = phase or protocol
        tool_schema = self.project_root / "configs/agent_tools/contracts/lift2_tool_contract.json"
        if not tool_schema.is_file() or _contains_symlink(tool_schema):
            raise FileNotFoundError(f"simulation Tool API contract is unavailable: {tool_schema}")
        job = SimulationJob(
            task_id=task_id,
            phase=phase,
            instance_id=instance_values[0] if instance_values else 0,
            task_file=task_file,
            scene_usd=scene_usd,
            code_path=code_path,
            output_dir=output_dir,
            service_config=(
                _absolute_lexical(_option(command, "--service-config"))
                if _option(command, "--service-config") is not None
                else None
            ),
            tool_schema=tool_schema,
            job_key=command_key,
            timeout_seconds=float(timeout_seconds),
            payload={
                "argv": list(command),
                "wd": str(self.project_root),
                "log": str(_absolute_lexical(log_path)),
                "inputs": inputs,
                "instance_ids": instance_values,
                "max_attempts": int(max_attempts),
            },
            campaign_id=self.campaign_id,
            queue_namespace=self.queue_namespace,
            wave_id=self.wave_id,
            controller_id=self.controller_id,
            worker_pool_id=self.worker_pool_id,
        )
        enqueue_deadline = time.monotonic() + self.submit_timeout_seconds
        while True:
            try:
                record = self.queue.enqueue(job)
                break
            except QueueCapacityError:
                if time.monotonic() >= enqueue_deadline:
                    raise RuntimeError(
                        "simulation queue submit timeout: queue depth remains at capacity"
                    )
                self._check_worker_liveness()
                time.sleep(self.poll_interval_seconds)
        while record.status not in TERMINAL_STATUSES:
            time.sleep(self.poll_interval_seconds)
            self._check_worker_liveness()
            current = self.queue.get(record.job_id)
            if current is None:
                raise RuntimeError(f"simulation job disappeared from queue: {record.job_id}")
            record = current
        if record.status != "succeeded":
            raise RuntimeError(
                f"queued simulation {record.job_id} ended as {record.status}: "
                f"{record.error or 'no worker error'}"
            )
        return record

    def _check_worker_liveness(self) -> None:
        """Fail promptly when a managed worker has stopped or gone stale.

        A missing health file is tolerated during worker startup and for
        compatibility with externally managed workers.  Once a health file
        exists, an explicit ``stopped`` state, dead PID, or stale heartbeat is
        an infrastructure failure instead of an infinite queue wait.
        """
        path = self.worker_health_path
        if path is None:
            return
        if path.is_symlink():
            raise RuntimeError("simulation worker health file is a symlink")
        if not path.is_file():
            if (
                time.monotonic() - self._health_wait_started
                > self.worker_liveness_deadline_seconds
            ):
                raise RuntimeError("simulation worker health file did not appear")
            return
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            updated = float(payload.get("updated_at"))
            status = payload.get("status")
            pid = int(payload.get("pid"))
            if pid <= 1 or status not in {"starting", "idle", "running", "stopped"}:
                raise ValueError("invalid worker health payload")
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            if (
                time.monotonic() - self._health_wait_started
                > self.worker_liveness_deadline_seconds
            ):
                raise RuntimeError("simulation worker health payload is invalid or stale")
            return
        if status == "stopped":
            raise RuntimeError("simulation worker reported stopped while job was queued")
        if time.time() - updated > self.worker_liveness_deadline_seconds:
            raise RuntimeError("simulation worker health heartbeat is stale")
        try:
            os.kill(pid, 0)
        except ProcessLookupError as exc:
            raise RuntimeError("simulation worker process is no longer alive") from exc
        except PermissionError:
            # The process exists but is not inspectable by this user.
            return


def run_local_native(
    command: Sequence[str],
    log: Path,
    env: Mapping[str, str],
    *,
    timeout_seconds: int | None,
) -> None:
    """Run one native command in an isolated process group."""
    log.parent.mkdir(parents=True, exist_ok=True)
    child_env = dict(env)
    child_env.setdefault("PYTHONUNBUFFERED", "1")
    with log.open("a", encoding="utf-8", buffering=1) as stream:
        proc = subprocess.Popen(
            list(command),
            cwd=Path(__file__).resolve().parents[2],
            env=child_env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            returncode = proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            raise
    if returncode != 0:
        raise subprocess.CalledProcessError(returncode, list(command))


__all__ = [
    "QueuedSimulationExecutor",
    "TERMINAL_STATUSES",
    "is_simulation_command",
    "run_local_native",
]

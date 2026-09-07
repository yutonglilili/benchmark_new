"""Start, health-check, and stop project-owned model service processes."""

from __future__ import annotations

import os
import fcntl
from pathlib import Path
import signal
import subprocess
import time
from typing import Iterable

import requests

from .contracts import ServiceHandle, ServiceSpec


def service_health_url(spec: ServiceSpec) -> str:
    if spec.health_path.startswith(("http://", "https://")):
        return spec.health_path
    return f"{spec.base_url.rstrip('/')}/{spec.health_path.lstrip('/')}"


def probe_service_health(
    spec: ServiceSpec, *, timeout_s: float | None = None
) -> None:
    """Perform one runtime-equivalent health check without retrying."""
    timeout = min(
        2.0 if timeout_s is None else timeout_s,
        spec.request_timeout_s,
    )
    response = requests.get(service_health_url(spec), timeout=timeout)
    response.raise_for_status()
    # vLLM's standard /health endpoint intentionally returns an empty 200
    # response rather than the RoboLab JSON envelope.
    if spec.service_id == "molmo" and response.status_code == 200:
        return
    payload = response.json()
    if not (
        payload.get("status") == "ok"
        and str(payload.get("protocol_version")) == spec.protocol_version
        and str(payload.get("model_revision")) == spec.model_revision
    ):
        raise RuntimeError(f"unexpected health payload: {payload!r}")


class ServiceSupervisor:
    def __init__(self, specs: Iterable[ServiceSpec], log_dir: str | Path) -> None:
        items = tuple(specs)
        if len({item.service_id for item in items}) != len(items):
            raise ValueError("Service specifications contain duplicate IDs")
        self._specs = {item.service_id: item for item in items}
        self._log_dir = Path(log_dir)
        self._processes: dict[str, tuple[subprocess.Popen, object]] = {}
        self._handles: dict[str, ServiceHandle] = {}
        self._locks: dict[str, object] = {}

    @property
    def handles(self) -> dict[str, ServiceHandle]:
        return dict(self._handles)

    def start(self, required_service_ids: Iterable[str]) -> dict[str, ServiceHandle]:
        required = tuple(sorted(set(required_service_ids)))
        unknown = sorted(set(required) - self._specs.keys())
        if unknown:
            raise ValueError(f"No service specification for: {unknown}")
        self._log_dir.mkdir(parents=True, exist_ok=True)
        try:
            for service_id in required:
                spec = self._specs[service_id]
                if spec.mode == "managed":
                    # A campaign can be resumed while a previous native
                    # session is still unwinding.  Serialize ownership by
                    # service id/endpoint across processes before spawning;
                    # otherwise the second process races for (e.g.) 8122.
                    # The lock must be outside the per-attempt log directory:
                    # every replay gets a different output path, but all
                    # sessions contend for the same loopback endpoint.
                    lock_root = Path(
                        os.environ.get("ROBOLAB_SERVICE_LOCK_DIR", "/tmp/robolab-services")
                    )
                    lock_root.mkdir(parents=True, exist_ok=True)
                    lock_path = lock_root / f"{service_id}.lock"
                    lock = lock_path.open("a+")
                    try:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError as exc:
                        lock.close()
                        raise RuntimeError(
                            f"Managed service {service_id!r} is already owned by "
                            f"another native session (lock: {lock_path})"
                        ) from exc
                    self._locks[service_id] = lock
                    log = (self._log_dir / f"{service_id}.log").open(
                        "ab", buffering=0
                    )
                    environment = os.environ.copy()
                    environment.update(spec.environment)
                    try:
                        process = subprocess.Popen(
                            spec.command,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                            env=environment,
                            start_new_session=True,
                        )
                    except Exception:
                        log.close()
                        raise
                    self._processes[service_id] = (process, log)
                self._wait_healthy(spec)
                self._handles[service_id] = ServiceHandle.from_spec(spec)
        except Exception:
            self.stop()
            raise
        return self.handles

    @staticmethod
    def _health_url(spec: ServiceSpec) -> str:
        return service_health_url(spec)

    def _wait_healthy(self, spec: ServiceSpec) -> None:
        deadline = time.monotonic() + spec.startup_timeout_s
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            process_entry = self._processes.get(spec.service_id)
            if process_entry is not None and process_entry[0].poll() is not None:
                raise RuntimeError(
                    f"Service {spec.service_id!r} exited with code "
                    f"{process_entry[0].returncode}; see its service log"
                )
            try:
                probe_service_health(spec)
                return
            except Exception as error:
                last_error = error
            time.sleep(0.25)
        raise TimeoutError(
            f"Service {spec.service_id!r} failed health check at "
            f"{self._health_url(spec)}: {last_error}"
        )

    def stop(self) -> None:
        for process, _ in self._processes.values():
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
        deadline = time.monotonic() + 10.0
        for process, _ in self._processes.values():
            remaining = max(0.0, deadline - time.monotonic())
            try:
                process.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5.0)
        for _, log in self._processes.values():
            log.close()
        for lock in self._locks.values():
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            finally:
                lock.close()
        self._locks.clear()
        self._processes.clear()
        self._handles.clear()

    def __enter__(self) -> "ServiceSupervisor":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.stop()

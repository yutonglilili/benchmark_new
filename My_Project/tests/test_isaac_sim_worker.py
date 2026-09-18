from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from robolab.benchmark.sim_queue import SimulationJob, SimulationQueue
from scripts.isaac_sim_worker import (
    IsaacSimulationWorker,
    JobContext,
    WorkerConfigurationError,
    _TRUSTED_ENTRYPOINTS,
    _strict_command,
)


def test_resident_soft_timeout_exit_is_scored_as_policy_timeout(
    monkeypatch, tmp_path: Path
):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    worker = IsaacSimulationWorker(
        queue, owner_id="resident-timeout-worker", allowed_roots=[tmp_path]
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "print('Trial 1: soft timeout after 300s, interrupting worker', flush=True)",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    worker._persistent_proc = proc
    monkeypatch.setattr(worker, "_start_persistent_executor", lambda *_a, **_k: proc)
    context = JobContext(
        job_id="job", owner="owner", token=None, job={}, record={},
        attempt=0, max_attempts=1,
    )

    result = worker._execute_resident_replay(
        context,
        [sys.executable, str(_TRUSTED_ENTRYPOINTS[1])],
        cwd=tmp_path,
        log_path=tmp_path / "runner.log",
        timeout=5.0,
        child_env={},
    )

    assert result.status == "timed_out"
    assert "policy execution soft timeout after 300s" in str(result.error)
    assert "soft timeout after 300s" in (tmp_path / "runner.log").read_text()


def test_resident_unexpected_eof_recycles_and_resends_once(monkeypatch, tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    worker = IsaacSimulationWorker(
        queue, owner_id="resident-recycle-worker", allowed_roots=[tmp_path]
    )
    dead = subprocess.Popen(
        [sys.executable, "-c", "pass"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    responder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import json,sys; "
                "request=json.loads(sys.stdin.readline()); "
                "print('__ROBOLAB_PERSISTENT_RESULT__='+json.dumps({"
                "'request_id':request['request_id'],'status':'succeeded',"
                "'returncode':0,'error':None}),flush=True)"
            ),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    processes = iter((dead, responder))

    def start(*_args, **_kwargs):
        proc = next(processes)
        worker._persistent_proc = proc
        return proc

    monkeypatch.setattr(worker, "_start_persistent_executor", start)
    context = JobContext(
        job_id="job", owner="owner", token=None, job={}, record={},
        attempt=0, max_attempts=1,
    )
    result = worker._execute_resident_replay(
        context,
        [sys.executable, str(_TRUSTED_ENTRYPOINTS[1])],
        cwd=tmp_path,
        log_path=tmp_path / "runner.log",
        timeout=5.0,
        child_env={},
    )

    assert result.status == "succeeded"
    assert result.returncode == 0
    worker._stop_persistent_executor(force=True)


def _queue_job(
    tmp_path: Path,
    command: list[str],
    *,
    timeout_seconds: float = 5.0,
    payload: dict | None = None,
) -> tuple[SimulationQueue, str]:
    inputs = tmp_path / "inputs"
    output = tmp_path / "output"
    inputs.mkdir()
    task = inputs / "task.py"
    code = inputs / "code.py"
    task.write_text("TASK = True\n", encoding="utf-8")
    code.write_text("RESULT = True\n", encoding="utf-8")
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    record = queue.enqueue(
        SimulationJob(
            task_id="worker-test",
            phase="development",
            instance_id=1,
            task_file=task,
            scene_usd=None,
            code_path=code,
            output_dir=output,
            timeout_seconds=timeout_seconds,
            payload={"command": command, **(payload or {})},
        )
    )
    return queue, record.job_id


def test_worker_completes_job_and_records_artifacts(tmp_path: Path):
    queue, job_id = _queue_job(
        tmp_path,
        [sys.executable, "-c", "from pathlib import Path; Path('native.txt').write_text('ok')"],
    )
    worker = IsaacSimulationWorker(queue, owner_id="worker", allowed_roots=[tmp_path])

    assert worker.run_once() is True

    record = queue.get(job_id)
    assert record is not None
    assert record.status == "succeeded"
    assert record.result_summary["returncode"] == 0
    assert (tmp_path / "output" / "native.txt").read_text(encoding="utf-8") == "ok"
    assert (tmp_path / "output" / "worker_result.json").is_file()


def test_worker_times_out_process_group(tmp_path: Path):
    queue, job_id = _queue_job(
        tmp_path,
        [sys.executable, "-c", "import time; time.sleep(10)"],
        timeout_seconds=0.05,
    )
    worker = IsaacSimulationWorker(
        queue,
        owner_id="worker",
        allowed_roots=[tmp_path],
        shutdown_grace_seconds=0.05,
    )

    assert worker.run_once() is True

    record = queue.get(job_id)
    assert record is not None
    assert record.status == "timed_out"
    assert "timed out" in record.error


def test_worker_refreshes_health_while_long_job_runs(tmp_path: Path):
    queue, job_id = _queue_job(
        tmp_path,
        [sys.executable, "-c", "import time; time.sleep(1.25)"],
        timeout_seconds=3.0,
    )
    health = tmp_path / "worker-health.json"
    worker = IsaacSimulationWorker(
        queue,
        owner_id="health-worker",
        allowed_roots=[tmp_path],
        lease_seconds=3.0,
        poll_seconds=0.01,
        health_path=health,
    )
    assert worker.run_once() is True
    record = queue.get(job_id)
    assert record is not None and record.status == "succeeded"
    payload = json.loads(health.read_text(encoding="utf-8"))
    assert payload["status"] == "idle"
    assert payload["owner_id"] == "health-worker"


def test_transient_locked_heartbeat_does_not_fail_running_job(
    monkeypatch, tmp_path: Path
):
    queue, job_id = _queue_job(
        tmp_path,
        [sys.executable, "-c", "import time; time.sleep(1.25)"],
        timeout_seconds=3.0,
    )
    worker = IsaacSimulationWorker(
        queue,
        owner_id="busy-heartbeat-worker",
        allowed_roots=[tmp_path],
        lease_seconds=3.0,
        poll_seconds=0.01,
    )
    original_heartbeat = queue.heartbeat
    calls = 0

    def heartbeat_once_busy(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sqlite3.OperationalError("database is locked")
        return original_heartbeat(*args, **kwargs)

    monkeypatch.setattr(queue, "heartbeat", heartbeat_once_busy)
    assert worker.run_once() is True
    record = queue.get(job_id)
    assert record is not None and record.status == "succeeded"
    assert calls == 1


def test_worker_passes_only_derived_native_timeout_contract(tmp_path: Path):
    output = tmp_path / "output"
    queue, job_id = _queue_job(
        tmp_path,
        [
            sys.executable,
            "-c",
            (
                "import os; from pathlib import Path; "
                f"Path({str(output / 'env.txt')!r}).write_text(os.environ['ASPIRE_TRIAL_TIMEOUT_SECONDS'] + ':' + "
                "os.environ['ASPIRE_MAX_TRIAL_ATTEMPTS'])"
            ),
        ],
        timeout_seconds=3.2,
        payload={"max_attempts": 4},
    )
    # The queue payload is the only source for the retry contract.  Arbitrary
    # ASPIRE_* values from the worker environment must remain filtered.
    record = queue.get(job_id)
    assert record is not None
    worker = IsaacSimulationWorker(queue, owner_id="contract-worker", allowed_roots=[tmp_path])
    assert worker.run_once() is True
    assert (output / "env.txt").read_text(encoding="utf-8") == "4:4"


def test_worker_health_path_replacement_with_symlink_is_rejected(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    health = tmp_path / "worker-health.json"
    worker = IsaacSimulationWorker(
        queue,
        owner_id="health-worker",
        allowed_roots=[tmp_path],
        health_path=health,
    )
    target = tmp_path / "outside-health.json"
    target.write_text("{}", encoding="utf-8")
    health.symlink_to(target)
    with pytest.raises(WorkerConfigurationError, match="symlink"):
        worker._write_health("idle")


def test_worker_rejects_shell_strings_and_environment_payloads():
    with pytest.raises(WorkerConfigurationError, match="argv list"):
        _strict_command({"command": "python task.py", "payload": {}})
    with pytest.raises(WorkerConfigurationError, match="environment"):
        _strict_command({"command": [sys.executable, "task.py"], "payload": {"env": {"X": "1"}}})


def test_cli_worker_restricts_entrypoints_and_strips_sensitive_environment(
    monkeypatch, tmp_path: Path
):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path, Path(__file__).resolve().parents[1]])
    worker = IsaacSimulationWorker(
        queue,
        owner_id="restricted-worker",
        allowed_roots=[tmp_path, Path(__file__).resolve().parents[1]],
        allowed_entrypoints=_TRUSTED_ENTRYPOINTS,
    )
    with pytest.raises(WorkerConfigurationError, match="entrypoint"):
        worker._validated_command({"command": [sys.executable, "-c", "pass"], "payload": {}})

    trusted = worker._validated_command(
        {"command": [sys.executable, str(_TRUSTED_ENTRYPOINTS[0]), "--help"], "payload": {}}
    )
    assert Path(trusted[1]).resolve() == _TRUSTED_ENTRYPOINTS[0].resolve()

    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    monkeypatch.setenv("CODEX_ACCESS_TOKEN", "must-not-leak")
    monkeypatch.setenv("ASPIRE_TASK_ID", "other-task")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    child = worker._child_environment()
    assert "OPENAI_API_KEY" not in child
    assert "CODEX_ACCESS_TOKEN" not in child
    assert "ASPIRE_TASK_ID" not in child
    assert child["CUDA_VISIBLE_DEVICES"] == "0"

from __future__ import annotations

from pathlib import Path
import json
import math
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from robolab.benchmark.sim_queue import SimulationQueue
from robolab.benchmark.simulation_executor import QueuedSimulationExecutor
from scripts.isaac_sim_worker import IsaacSimulationWorker


ROOT = Path(__file__).resolve().parents[1]


def test_controller_queue_worker_round_trip(tmp_path: Path):
    task = tmp_path / "task.py"
    code = tmp_path / "code.py"
    task.write_text("TASK = True\n", encoding="utf-8")
    code.write_text("RESULT = True\n", encoding="utf-8")
    output = tmp_path / "output"
    log = tmp_path / "logs" / "native.log"
    db = tmp_path / "queue.db"
    executor = QueuedSimulationExecutor(
        db,
        campaign_root=tmp_path,
        project_root=ROOT,
        poll_interval_seconds=0.01,
        lease_seconds=2,
    )
    queue = SimulationQueue(db, allowed_roots=[ROOT, tmp_path], lease_seconds=2)
    worker = IsaacSimulationWorker(
        queue,
        owner_id="round-trip-worker",
        allowed_roots=[ROOT, tmp_path],
        poll_seconds=0.01,
        lease_seconds=2,
    )
    script = (
        "from pathlib import Path; import sys; "
        "out=Path(sys.argv[sys.argv.index('--output-dir')+1]); "
        "out.mkdir(parents=True, exist_ok=True); "
        "(out/'benchmark_results.json').write_text('{}')"
    )
    command = [
        sys.executable,
        "-c",
        script,
        "evaluate.py",
        "--task-file",
        str(task),
        "--replay-code",
        str(code),
        "--instance-ids",
        "7",
        "--output-dir",
        str(output),
    ]
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    try:
        record = executor.execute(
            command,
            log,
            timeout_seconds=5,
            max_attempts=1,
            task_id="round-trip",
            phase="validation",
        )
    finally:
        worker.request_stop()
        thread.join(timeout=2)

    assert not thread.is_alive()
    assert record.status == "succeeded"
    assert record.task_id == "round-trip"
    assert record.payload["instance_ids"] == [7]
    assert record.input_hashes["tool_schema"]
    assert record.artifact_hashes["benchmark_results.json"]
    assert (output / "result.json").is_file()


def test_iteration_evaluator_uses_command_specific_queue_output_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    task = tmp_path / "task.py"
    task.write_text("TASK = True\n", encoding="utf-8")
    iteration = tmp_path / "iteration"
    candidate = iteration / "candidate_A"
    candidate.mkdir(parents=True)
    (candidate / "code.py").write_text("RESULT = True\n", encoding="utf-8")
    (candidate / "candidate-manifest.json").write_text("{}", encoding="utf-8")
    executor = QueuedSimulationExecutor(
        tmp_path / "queue.db",
        campaign_root=tmp_path,
        project_root=ROOT,
        poll_interval_seconds=0.01,
        lease_seconds=2,
    )
    captured = []
    monkeypatch.setattr(
        executor.queue,
        "enqueue",
        lambda job: (captured.append(job) or SimpleNamespace(status="succeeded")),
    )
    command = [
        sys.executable,
        str(ROOT / "policies/ASPIRE/aspire/sim/scripts/lift2/evaluate_candidates.py"),
        "--iteration-dir", str(iteration),
        "--task-file", str(task),
        "--instance-ids", "1",
    ]
    executor.execute(command, tmp_path / "logs/evaluation.log", timeout_seconds=5, max_attempts=1)
    assert len(captured) == 1
    assert captured[0].output_dir.parent.name == ".simulation-queue"
    assert captured[0].output_dir.parent.parent == iteration


def _executor_for_health(tmp_path: Path, **kwargs) -> QueuedSimulationExecutor:
    kwargs.setdefault("poll_interval_seconds", 0.01)
    kwargs.setdefault("lease_seconds", 2)
    return QueuedSimulationExecutor(
        tmp_path / "queue.db",
        campaign_root=tmp_path,
        project_root=ROOT,
        worker_health_path=tmp_path / "worker-health.json",
        **kwargs,
    )


def test_worker_health_missing_is_tolerated_during_startup_then_fails_stale(
    tmp_path: Path,
):
    executor = _executor_for_health(tmp_path, worker_liveness_deadline_seconds=0.05)
    executor._check_worker_liveness()
    executor._health_wait_started = time.monotonic() - 1
    with pytest.raises(RuntimeError, match="did not appear"):
        executor._check_worker_liveness()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"status": "stopped", "pid": 99999, "updated_at": time.time()}, "stopped"),
        ({"status": "idle", "pid": 99999, "updated_at": time.time()}, "no longer alive"),
    ],
)
def test_worker_health_stopped_or_dead_pid_fails_fast(
    tmp_path: Path, payload: dict[str, object], message: str
):
    executor = _executor_for_health(tmp_path)
    executor.worker_health_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError, match=message):
        executor._check_worker_liveness()


def test_worker_health_stale_and_symlink_are_rejected(tmp_path: Path):
    executor = _executor_for_health(tmp_path, worker_liveness_deadline_seconds=0.1)
    executor.worker_health_path.write_text(
        json.dumps({"status": "idle", "pid": 99999, "updated_at": time.time() - 1}),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="stale"):
        executor._check_worker_liveness()

    target = tmp_path / "target-health.json"
    target.write_text("{}", encoding="utf-8")
    executor.worker_health_path.unlink()
    executor.worker_health_path.symlink_to(target)
    with pytest.raises(RuntimeError, match="symlink"):
        executor._check_worker_liveness()


def test_executor_rejects_non_finite_monitoring_values(tmp_path: Path):
    with pytest.raises(ValueError, match="poll_interval"):
        _executor_for_health(tmp_path, poll_interval_seconds=math.inf)
    with pytest.raises(ValueError, match="liveness"):
        _executor_for_health(tmp_path, worker_liveness_deadline_seconds=math.nan)
    with pytest.raises(ValueError, match="submit_timeout"):
        _executor_for_health(tmp_path, submit_timeout_seconds=math.inf)


def test_executor_rejects_health_path_outside_trusted_roots(tmp_path: Path):
    with pytest.raises(ValueError, match="inside project or campaign root"):
        QueuedSimulationExecutor(
            tmp_path / "queue.db",
            campaign_root=tmp_path,
            project_root=ROOT,
            poll_interval_seconds=0.01,
            lease_seconds=2,
            worker_health_path=tmp_path.parent / "outside-worker-health.json",
        )

from __future__ import annotations

import json
import math
from pathlib import Path
import sqlite3
import time

import pytest

from robolab.benchmark.sim_queue import (
    IntegrityError,
    JobConflictError,
    LeaseError,
    PathPolicyError,
    SimulationJob,
    SimulationQueue,
    QueueCapacityError,
)


def _job(
    tmp_path: Path,
    name: str,
    *,
    payload=None,
    job_key=None,
    worker_pool_id=None,
) -> SimulationJob:
    inputs = tmp_path / "inputs"
    output = tmp_path / "outputs" / name
    inputs.mkdir(exist_ok=True)
    task = inputs / f"{name}.py"
    code = inputs / f"{name}-code.py"
    scene = inputs / f"{name}.usda"
    for path, value in ((task, "task"), (code, "code"), (scene, "scene")):
        path.write_text(value, encoding="utf-8")
    return SimulationJob(
        task_id=name,
        phase="development",
        instance_id=1,
        task_file=task,
        scene_usd=scene,
        code_path=code,
        output_dir=output,
        payload=payload or {},
        job_key=job_key,
        worker_pool_id=worker_pool_id,
    )


def test_enqueue_is_idempotent_and_fifo_with_concurrent_leases(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    first = queue.enqueue(_job(tmp_path, "first", job_key="same"))
    again = queue.enqueue(_job(tmp_path, "first", job_key="same" ,))
    assert again.job_id == first.job_id
    queue.enqueue(_job(tmp_path, "second", job_key="second"))

    leased = queue.lease_next("worker")
    assert leased is not None and leased.job.task_id == "first"
    next_job = queue.lease_next("worker-2")
    assert next_job is not None and next_job.job.task_id == "second"
    queue.start_running(leased.job.job_id, "worker", leased.lease_token)
    queue.complete_failed(leased.job.job_id, "worker", leased.lease_token, "test failure")
    queue.complete_failed(next_job.job.job_id, "worker-2", next_job.lease_token, "test failure")


def test_enqueue_requeues_only_managed_worker_shutdown_interruption(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    job = _job(tmp_path, "interrupted", job_key="stable")
    record = queue.enqueue(job)
    leased = queue.lease_next("worker")
    assert leased is not None
    queue.start_running(record.job_id, "worker", leased.lease_token)
    failed = queue.complete_failed(
        record.job_id,
        "worker",
        leased.lease_token,
        "worker shutdown interrupted simulation",
    )
    assert failed.status == "failed"

    resumed = queue.enqueue(job)
    assert resumed.job_id == record.job_id
    assert resumed.status == "queued"
    assert resumed.error is None
    next_lease = queue.lease_next("worker-2")
    assert next_lease is not None and next_lease.attempt == 2

    queue.complete_failed(
        record.job_id, "worker-2", next_lease.lease_token, "ordinary failure"
    )
    terminal = queue.enqueue(job)
    assert terminal.status == "failed"
    assert terminal.error == "ordinary failure"


def test_enqueue_requeues_and_refunds_transient_database_lock_failure(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    job = _job(tmp_path, "locked", job_key="stable")
    record = queue.enqueue(job)
    leased = queue.lease_next("worker")
    assert leased is not None and leased.attempt == 1
    queue.complete_failed(
        record.job_id, "worker", leased.lease_token, "database is locked"
    )

    resumed = queue.enqueue(job)
    assert resumed.status == "queued"
    assert resumed.attempt == 0
    retry = queue.lease_next("worker-2")
    assert retry is not None and retry.attempt == 1


def test_campaign_namespaces_isolate_concurrent_claims(tmp_path: Path):
    queue_a = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-a", queue_namespace="shared",
    )
    queue_b = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-b", queue_namespace="shared",
    )
    first = queue_a.enqueue(_job(tmp_path, "namespace-a", job_key="same-key"))
    second = queue_b.enqueue(_job(tmp_path, "namespace-b", job_key="same-key"))
    leased_a = queue_a.lease_next("worker-a")
    assert leased_a is not None and leased_a.job.job_id == first.job_id
    leased_b = queue_b.lease_next("worker-b")
    assert leased_b is not None and leased_b.job.job_id == second.job_id


def test_worker_pools_only_lease_their_own_jobs_and_allow_parallelism(tmp_path: Path):
    queue_a = SimulationQueue(
        tmp_path / "queue.db",
        allowed_roots=[tmp_path],
        campaign_id="campaign",
        queue_namespace="shared",
        worker_pool_id="pool-a",
    )
    queue_b = SimulationQueue(
        tmp_path / "queue.db",
        allowed_roots=[tmp_path],
        campaign_id="campaign",
        queue_namespace="shared",
        worker_pool_id="pool-b",
    )
    first_a = queue_a.enqueue(_job(tmp_path, "a-one", worker_pool_id="pool-a"))
    second_a = queue_a.enqueue(_job(tmp_path, "a-two", worker_pool_id="pool-a"))
    only_b = queue_b.enqueue(_job(tmp_path, "b-one", worker_pool_id="pool-b"))

    leased_a1 = queue_a.lease_next("worker-a-1")
    leased_a2 = queue_a.lease_next("worker-a-2")
    leased_b = queue_b.lease_next("worker-b-1")

    assert leased_a1 is not None and leased_a1.job.job_id == first_a.job_id
    assert leased_a2 is not None and leased_a2.job.job_id == second_a.job_id
    assert leased_b is not None and leased_b.job.job_id == only_b.job_id
    assert queue_a.lease_next("worker-a-3") is None
    assert queue_b.lease_next("worker-b-2") is None


def test_idle_lease_check_does_not_compete_for_sqlite_writer(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    blocker = sqlite3.connect(tmp_path / "queue.db", isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    try:
        assert queue.lease_next("idle-worker") is None
    finally:
        blocker.rollback()
        blocker.close()
    assert time.monotonic() - started < 1.0


def test_job_timing_metrics_are_persisted(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    record = queue.enqueue(_job(tmp_path, "timing"))
    assert record.queued_at == record.created_at
    leased = queue.lease_next("worker")
    assert leased is not None
    running = queue.start_running(leased.job.job_id, "worker", leased.lease_token)
    assert running.leased_at is not None and running.started_at is not None
    finished = queue.complete_failed(leased.job.job_id, "worker", leased.lease_token, "done")
    assert finished.finished_at is not None
    assert finished.queue_wait_seconds is not None and finished.queue_wait_seconds >= 0
    assert finished.runtime_seconds is not None and finished.runtime_seconds >= 0


def test_queue_depth_limit_is_enforced(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path], max_queue_depth=1)
    queue.enqueue(_job(tmp_path, "depth-one"))
    with pytest.raises(QueueCapacityError):
        queue.enqueue(_job(tmp_path, "depth-two"))


def test_queue_depth_limit_is_scoped_to_campaign_namespace(tmp_path: Path):
    queue_a = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-a", queue_namespace="shared", max_queue_depth=1,
    )
    queue_b = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-b", queue_namespace="shared", max_queue_depth=1,
    )
    queue_a.enqueue(_job(tmp_path, "depth-a"))
    # An unrelated namespace must not be blocked by campaign-a's queued row.
    queue_b.enqueue(_job(tmp_path, "depth-b"))


def test_metrics_and_terminal_purge_are_namespace_scoped(tmp_path: Path):
    queue_a = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-a", queue_namespace="shared",
    )
    queue_b = SimulationQueue(
        tmp_path / "queue.db", allowed_roots=[tmp_path],
        campaign_id="campaign-b", queue_namespace="shared",
    )
    first = queue_a.enqueue(_job(tmp_path, "purge-a", job_key="same"))
    second = queue_b.enqueue(_job(tmp_path, "purge-b", job_key="same"))
    leased = queue_a.lease_next("worker-a")
    assert leased is not None
    queue_a.complete_failed(first.job_id, "worker-a", leased.lease_token, "done")
    assert queue_a.metrics()["statuses"]["failed"]["count"] == 1
    assert queue_b.metrics()["statuses"]["queued"]["count"] == 1

    assert queue_a.purge_terminal() == 1
    assert queue_a.list() == ()
    assert queue_b.get(second.job_id) is not None
    assert queue_b.purge_terminal() == 0


def test_terminal_purge_before_filter_and_status_validation(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    record = queue.enqueue(_job(tmp_path, "purge-before"))
    leased = queue.lease_next("worker")
    assert leased is not None
    finished = queue.complete_failed(record.job_id, "worker", leased.lease_token, "done")
    assert finished.finished_at is not None
    assert queue.purge_terminal(before=finished.finished_at) == 0
    assert queue.get(record.job_id) is not None
    assert queue.purge_terminal(before=finished.finished_at + 1) == 1
    with pytest.raises(ValueError, match="terminal"):
        queue.purge_terminal(statuses=("queued",))
    with pytest.raises(ValueError, match="finite"):
        queue.purge_terminal(before=math.inf)


def test_conflicting_idempotency_key_is_rejected(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    queue.enqueue(_job(tmp_path, "one", job_key="same"))
    with pytest.raises(JobConflictError):
        queue.enqueue(_job(tmp_path, "two", job_key="same"))


def test_heartbeat_and_expired_lease_recovery(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path], lease_seconds=0.05)
    queue.enqueue(_job(tmp_path, "one"))
    leased = queue.lease_next("worker")
    assert leased is not None
    expires = queue.heartbeat(leased.job.job_id, "worker", leased.lease_token, lease_seconds=0.2)
    assert expires > time.time()
    with pytest.raises(LeaseError):
        queue.heartbeat(leased.job.job_id, "other", leased.lease_token)
    time.sleep(0.25)
    assert queue.recover_expired() == 1
    assert queue.get(leased.job.job_id).status == "queued"
    recovered = queue.lease_next("worker-2")
    assert recovered is not None and recovered.attempt == 2


def test_timeout_retries_until_attempt_budget_then_becomes_terminal(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    record = queue.enqueue(_job(tmp_path, "timeout-retry", payload={"max_attempts": 2}))

    first = queue.lease_next("worker")
    assert first is not None and first.attempt == 1
    queued = queue.complete_timed_out(
        record.job_id, "worker", first.lease_token, "first timeout", retry=True
    )
    assert queued.status == "queued"
    assert queued.attempt == 1
    second = queue.lease_next("worker")
    assert second is not None and second.attempt == 2
    terminal = queue.complete_timed_out(
        record.job_id, "worker", second.lease_token, "second timeout", retry=True
    )
    assert terminal.status == "timed_out"
    assert terminal.error == "second timeout"


def test_expired_lease_honors_explicit_attempt_budget(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path], lease_seconds=0.02)
    record = queue.enqueue(_job(tmp_path, "expired-budget", payload={"max_attempts": 1}))
    leased = queue.lease_next("worker")
    assert leased is not None and leased.attempt == 1
    time.sleep(0.04)
    assert queue.recover_expired() == 1
    recovered = queue.get(record.job_id)
    assert recovered is not None
    assert recovered.status == "timed_out"
    assert "budget exhausted" in (recovered.error or "")
    assert queue.lease_next("worker-2") is None


def test_payload_max_attempts_must_be_positive_integer(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    with pytest.raises(ValueError, match="max_attempts"):
        queue.enqueue(_job(tmp_path, "bad-attempts", payload={"max_attempts": 0}))
    with pytest.raises(ValueError, match="max_attempts"):
        queue.enqueue(_job(tmp_path, "float-attempts", payload={"max_attempts": 1.5}))
    with pytest.raises(ValueError, match="non-finite"):
        queue.enqueue(_job(tmp_path, "nan-payload", payload={"score": math.nan}))
    with pytest.raises(ValueError, match="timeout_seconds"):
        queue.enqueue(SimulationJob(**{**_job(tmp_path, "nan-timeout").__dict__, "timeout_seconds": math.nan}))


def test_db_symlink_and_symlinked_parent_are_rejected(tmp_path: Path):
    target = tmp_path / "real.db"
    target.touch()
    link = tmp_path / "queue.db"
    link.symlink_to(target)
    with pytest.raises(PathPolicyError, match="queue database"):
        SimulationQueue(link, allowed_roots=[tmp_path])

    outside = tmp_path / "outside"
    outside.mkdir()
    parent_link = tmp_path / "linked-output"
    parent_link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(PathPolicyError, match="queue database"):
        SimulationQueue(parent_link / "queue.db", allowed_roots=[tmp_path])


def test_db_symlink_replacement_is_rejected_on_reconnect(tmp_path: Path):
    db = tmp_path / "queue.db"
    queue = SimulationQueue(db, allowed_roots=[tmp_path])
    replacement = tmp_path / "replacement.db"
    replacement.touch()
    db.unlink()
    db.symlink_to(replacement)
    with pytest.raises(PathPolicyError, match="queue database"):
        queue.list()


def test_v1_queue_is_migrated_into_default_namespace(tmp_path: Path):
    db = tmp_path / "legacy.db"
    connection = sqlite3.connect(db)
    connection.executescript(
        """
        CREATE TABLE simulation_jobs (
            job_id TEXT PRIMARY KEY,
            job_key TEXT NOT NULL,
            task_id TEXT NOT NULL,
            phase TEXT NOT NULL,
            instance_id INTEGER NOT NULL,
            candidate_id TEXT,
            task_file TEXT NOT NULL,
            scene_usd TEXT,
            code_path TEXT NOT NULL,
            output_dir TEXT NOT NULL,
            service_config TEXT,
            tool_schema TEXT,
            input_hashes TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            lease_owner TEXT,
            lease_token TEXT,
            lease_expires_at REAL,
            attempt INTEGER NOT NULL DEFAULT 0,
            result_summary TEXT,
            artifact_hashes TEXT NOT NULL DEFAULT '{}',
            error TEXT
        );
        CREATE UNIQUE INDEX simulation_jobs_key ON simulation_jobs(job_key);
        """
    )
    task = tmp_path / "legacy-task.py"
    code = tmp_path / "legacy-code.py"
    task.write_text("task", encoding="utf-8")
    code.write_text("code", encoding="utf-8")
    now = time.time()
    values = (
        "legacy-job", "legacy-key", "legacy", "development", 1, None,
        str(task), None, str(code), str(tmp_path / "legacy-output"), None, None,
        json.dumps({"task_file": "legacy"}), json.dumps({}), "queued", now, now,
        None, None, None, 0, None, "{}", None,
    )
    connection.execute(
        "INSERT INTO simulation_jobs VALUES (" + ",".join("?" * len(values)) + ")",
        values,
    )
    connection.commit()
    connection.close()

    queue = SimulationQueue(db, allowed_roots=[tmp_path])
    record = queue.get("legacy-job")
    assert record is not None
    assert record.campaign_id == "default"
    assert record.queue_namespace == "default"
    assert record.queued_at == record.created_at
    assert queue.schema_version == 2


def test_input_tampering_is_failed_before_lease(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    job = _job(tmp_path, "tamper")
    record = queue.enqueue(job)
    job.code_path.write_text("changed", encoding="utf-8")
    with pytest.raises(IntegrityError):
        queue.lease_next("worker")
    assert queue.get(record.job_id).status == "failed"


def test_payload_rejects_environment_and_secret_fields(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    with pytest.raises(ValueError, match="forbidden"):
        queue.enqueue(_job(tmp_path, "env", payload={"environment": {"X": "1"}}))
    with pytest.raises(ValueError, match="environment-variable"):
        queue.enqueue(_job(tmp_path, "env2", payload={"args": "${HOME}"}))
    with pytest.raises(ValueError, match="forbidden"):
        queue.enqueue(_job(tmp_path, "secret", payload={"api_key": "redacted"}))


def test_result_is_atomic_and_artifacts_are_hashed(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    enqueued = queue.enqueue(_job(tmp_path, "result"))
    leased = queue.lease_next("worker")
    assert leased is not None
    output = leased.job.output_dir
    output.mkdir(parents=True)
    artifact = output / "benchmark_results.json"
    artifact.write_text(json.dumps({"success": True}), encoding="utf-8")
    record = queue.complete_success(
        leased.job.job_id,
        "worker",
        leased.lease_token,
        {"success": True},
        {"benchmark_results.json": artifact},
    )
    assert record.status == "succeeded"
    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert result["job_id"] == leased.job.job_id
    assert result["provenance"]["task_id"] == "result"
    assert result["provenance"]["scene_usd_sha256"] == enqueued.input_hashes["scene_usd"]
    assert record.artifact_hashes["benchmark_results.json"]


def test_provenance_covers_scene_tool_and_task_identity(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    job = _job(tmp_path, "provenance", job_key="stable")
    service = tmp_path / "inputs" / "service.json"
    tool = tmp_path / "inputs" / "tool.json"
    service.write_text("service-v1", encoding="utf-8")
    tool.write_text("tool-v1", encoding="utf-8")
    job = SimulationJob(
        **{**job.__dict__, "service_config": service, "tool_schema": tool}
    )
    record = queue.enqueue(job)
    assert record.payload["provenance"]["task_id"] == "provenance"
    assert record.payload["provenance"]["scene_usd_sha256"] == record.input_hashes["scene_usd"]
    assert record.payload["provenance"]["tool_schema_sha256"] == record.input_hashes["tool_schema"]
    assert record.payload["provenance"]["service_config_sha256"] == record.input_hashes["service_config"]
    resumed = queue.enqueue(record.as_job())
    assert resumed.job_id == record.job_id


def test_explicit_key_cannot_be_reused_for_another_task_or_schema(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    first = queue.enqueue(_job(tmp_path, "key-one", job_key="stable"))
    conflicting = _job(tmp_path, "key-two", job_key="stable")
    with pytest.raises(JobConflictError):
        queue.enqueue(conflicting)

    tool = tmp_path / "inputs" / "key-tool.json"
    tool.write_text("schema", encoding="utf-8")
    with pytest.raises(JobConflictError):
        queue.enqueue(SimulationJob(
            **{**_job(tmp_path, "key-one", job_key="stable").__dict__, "tool_schema": tool}
        ))
    assert queue.get(first.job_id).status == "queued"


def test_symlink_escape_is_rejected(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "task.py").write_text("task", encoding="utf-8")
    (inputs / "code.py").write_text("code", encoding="utf-8")
    (inputs / "scene.usda").write_text("scene", encoding="utf-8")
    link = tmp_path / "link"
    link.symlink_to(outside, target_is_directory=True)
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    with pytest.raises(PathPolicyError, match="symlink"):
        queue.enqueue(
            SimulationJob(
                task_id="escape",
                phase="development",
                instance_id=1,
                task_file=inputs / "task.py",
                scene_usd=inputs / "scene.usda",
                code_path=inputs / "code.py",
                output_dir=link / "output",
            )
        )


def test_output_path_must_be_directory_when_already_present(tmp_path: Path):
    queue = SimulationQueue(tmp_path / "queue.db", allowed_roots=[tmp_path])
    output_file = tmp_path / "output-file"
    output_file.write_text("not a directory", encoding="utf-8")
    job = _job(tmp_path, "output-file-job")
    job = SimulationJob(**{**job.__dict__, "output_dir": output_file})
    with pytest.raises(PathPolicyError, match="output_dir must be a directory"):
        queue.enqueue(job)

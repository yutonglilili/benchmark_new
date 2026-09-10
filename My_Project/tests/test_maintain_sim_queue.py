from __future__ import annotations

import json
from pathlib import Path

import pytest

from robolab.benchmark.sim_queue import SimulationJob, SimulationQueue
from scripts import maintain_sim_queue as maintain


def _job(tmp_path: Path, name: str, *, campaign_id: str, namespace: str) -> SimulationJob:
    inputs = tmp_path / "inputs"
    inputs.mkdir(exist_ok=True)
    task = inputs / f"{name}.py"
    code = inputs / f"{name}-code.py"
    scene = inputs / f"{name}.usda"
    task.write_text("task", encoding="utf-8")
    code.write_text("code", encoding="utf-8")
    scene.write_text("scene", encoding="utf-8")
    return SimulationJob(
        task_id=name,
        phase="development",
        instance_id=1,
        task_file=task,
        scene_usd=scene,
        code_path=code,
        output_dir=tmp_path / "outputs" / name,
        job_key=f"key-{name}",
        campaign_id=campaign_id,
        queue_namespace=namespace,
    )


def _finish(queue: SimulationQueue, record_id: str) -> None:
    leased = queue.lease_next("worker")
    assert leased is not None
    queue.complete_failed(record_id, "worker", leased.lease_token, "done")


def _args(db: Path, root: Path, *extra: str) -> list[str]:
    return ["--queue", str(db), "--allowed-root", str(root), *extra]


def test_default_command_is_read_only_metrics_and_list_is_namespace_scoped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    db = tmp_path / "queue.db"
    queue_a = SimulationQueue(db, allowed_roots=[tmp_path], campaign_id="a", queue_namespace="shared")
    queue_b = SimulationQueue(db, allowed_roots=[tmp_path], campaign_id="b", queue_namespace="shared")
    record_a = queue_a.enqueue(_job(tmp_path, "a-job", campaign_id="a", namespace="shared"))
    queue_b.enqueue(_job(tmp_path, "b-job", campaign_id="b", namespace="shared"))
    _finish(queue_a, record_a.job_id)

    assert maintain.main(_args(db, tmp_path, "--campaign-id", "a", "--queue-namespace", "shared")) == 0
    metrics = json.loads(capsys.readouterr().out)
    assert metrics["campaign_id"] == "a"
    assert metrics["statuses"]["failed"]["count"] == 1
    assert queue_a.get(record_a.job_id) is not None

    assert maintain.main(
        _args(db, tmp_path, "--campaign-id", "a", "--queue-namespace", "shared", "--list")
    ) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [item["job_id"] for item in listed["records"]] == [record_a.job_id]


def test_delete_terminal_requires_confirmation_and_preserves_files_and_other_namespace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    db = tmp_path / "queue.db"
    queue_a = SimulationQueue(db, allowed_roots=[tmp_path], campaign_id="a", queue_namespace="shared")
    queue_b = SimulationQueue(db, allowed_roots=[tmp_path], campaign_id="b", queue_namespace="shared")
    record_a = queue_a.enqueue(_job(tmp_path, "a-delete", campaign_id="a", namespace="shared"))
    record_b = queue_b.enqueue(_job(tmp_path, "b-keep", campaign_id="b", namespace="shared"))
    _finish(queue_a, record_a.job_id)
    output_dir = record_a.output_dir
    output_dir.mkdir(parents=True)
    artifact = output_dir / "artifact.txt"
    artifact.write_text("keep", encoding="utf-8")

    with pytest.raises(SystemExit):
        maintain.main(
            _args(
                db, tmp_path, "--campaign-id", "a", "--queue-namespace", "shared",
                "--delete-terminal",
            )
        )
    assert queue_a.get(record_a.job_id) is not None

    assert maintain.main(
        _args(
            db, tmp_path, "--campaign-id", "a", "--queue-namespace", "shared",
            "--delete-terminal", "--confirm",
        )
    ) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == {
        "campaign_id": "a", "deleted_terminal_records": 1,
        "queue_namespace": "shared",
    }
    assert queue_a.get(record_a.job_id) is None
    assert queue_b.get(record_b.job_id) is not None
    assert artifact.read_text(encoding="utf-8") == "keep"


def test_maintenance_rejects_sidecar_target_and_missing_queue_without_creating_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    db = tmp_path / "not-created.db"
    assert maintain.main(_args(db, tmp_path)) == 2
    assert not db.exists()
    assert "does not exist" in capsys.readouterr().err

    real = tmp_path / "queue.db"
    SimulationQueue(real, allowed_roots=[tmp_path])
    sidecar = Path(f"{real}-wal")
    sidecar.touch()
    assert maintain.main(_args(sidecar, tmp_path)) == 2
    assert "WAL/SHM/journal" in capsys.readouterr().err

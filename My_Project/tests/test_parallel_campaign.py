from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml

from scripts import run_aspire_parallel_campaign as parallel


ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(path: Path) -> None:
    tasks = []
    for task_id, task_file in (
        ("first", ROOT / "robolab/tasks/apple_plate.py"),
        ("second", ROOT / "robolab/tasks/open_airfryer.py"),
    ):
        tasks.append(
            {
                "task_id": task_id,
                "task_file": str(task_file),
                "instances": {
                    "development": [1],
                    "validation": [2],
                    "evaluation": [3],
                },
            }
        )
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "tasks": tasks,
                "execution": {
                    "gpu_ids": [0],
                    "isaac_processes": 1,
                    "envs_per_process": 1,
                    "max_parallel_jobs": 2,
                    "timeout_seconds": 30,
                    "retries": 0,
                },
                "scheduler": {
                    "backend": "sqlite",
                    "agent_workers": 2,
                    "queue_path": "outputs/shared/test-parallel-campaign.db",
                    "skill_sharing": "isolated",
                },
                "protocol": {
                    "fix_loop": True,
                    "evolutionary_search": False,
                    "model": "gpt-5.5",
                    "max_tokens": 2048,
                    "reasoning_effort": "medium",
                },
                "experiment": {"fix_attempts_per_seed": 1},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def _write_child_result(child_root: Path, task_id: str, *, complete: bool) -> None:
    parallel._write_json(
        child_root / "controller-state.json",
        {"status": "complete" if complete else "failed"},
    )
    if not complete:
        return
    task_root = child_root / "tasks" / task_id
    structured = task_root / "final-report.json"
    narrative = task_root / "final-report.md"
    parallel._write_json(structured, {"task_id": task_id, "status": "complete"})
    parallel._write_text(narrative, f"# {task_id}\n")
    parallel._write_json(
        task_root / "final-report-manifest.json",
        {
            "structured_report_sha256": _sha256(structured),
            "narrative_report_sha256": _sha256(narrative),
        },
    )


def test_parallel_failure_waits_for_siblings_and_resume_skips_complete(monkeypatch, tmp_path: Path):
    manifest = tmp_path / "campaign.yaml"
    root = tmp_path / "campaign"
    _manifest(manifest)
    monkeypatch.setattr(
        parallel.base,
        "build_preflight_report",
        lambda _args, _manifest: {"status": "passed", "issues": []},
    )
    monkeypatch.setattr(parallel, "_launch_worker", lambda *_args: None)
    launches: list[str] = []
    fail_second = True

    class FakeProcess:
        _pid = 10000

        def __init__(self, command, **_kwargs):
            nonlocal fail_second
            FakeProcess._pid += 1
            self.pid = FakeProcess._pid
            child_root = Path(command[command.index("--campaign-root") + 1])
            task_id = child_root.name
            launches.append(task_id)
            complete = task_id != "second" or not fail_second
            if task_id == "second" and fail_second:
                fail_second = False
            _write_child_result(child_root, task_id, complete=complete)
            self.returncode = 0 if complete else 2

        def poll(self):
            return self.returncode

    monkeypatch.setattr(parallel.subprocess, "Popen", FakeProcess)
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"
    args = [str(manifest), "--campaign-root", str(root), "--service-config", str(service_config)]

    assert parallel.main(args) == 2
    failed = json.loads((root / "parallel-controller-state.json").read_text())
    assert failed["children"]["first"]["status"] == "complete"
    assert failed["children"]["second"]["status"] == "failed"
    assert launches == ["first", "second"]
    assert json.loads((root / "final-report.json").read_text())["status"] == "failed"

    assert parallel.main([*args, "--resume"]) == 0
    assert launches == ["first", "second", "second"]
    report = json.loads((root / "final-report.json").read_text())
    assert report["status"] == "complete"
    assert [child["status"] for child in report["children"]] == ["complete", "complete"]


def test_one_per_category_scheduler_interleaves_and_does_not_start_busy_category():
    from types import SimpleNamespace

    manifest = SimpleNamespace(
        tasks=(
            SimpleNamespace(task_id="a1", category="a"),
            SimpleNamespace(task_id="a2", category="a"),
            SimpleNamespace(task_id="b1", category="b"),
            SimpleNamespace(task_id="c1", category="c"),
        )
    )
    scheduler = {
        "strategy": "one_per_category",
        "category_order": ["a", "b", "c"],
    }
    assert parallel._ordered_pending_tasks(
        manifest, ["a1", "a2", "b1", "c1"], scheduler
    ) == ["a1", "b1", "c1", "a2"]
    active = {"a1": object(), "b1": object(), "c1": object()}
    assert parallel._pick_pending_task(["a2"], active, manifest, scheduler) is None
    selected = parallel._pick_pending_task(["a2"], {"b1": object()}, manifest, scheduler)
    assert selected == ("a2", 0)


def test_one_per_category_without_task_category_uses_default_bucket():
    from types import SimpleNamespace

    manifest = SimpleNamespace(
        tasks=(
            SimpleNamespace(task_id="first", category=None),
            SimpleNamespace(task_id="second", category=None),
        )
    )
    scheduler = {"strategy": "one_per_category"}
    assert parallel._ordered_pending_tasks(
        manifest, ["first", "second"], scheduler
    ) == ["first", "second"]
    active = {"first": object()}
    assert parallel._pick_pending_task(["second"], active, manifest, scheduler) is None

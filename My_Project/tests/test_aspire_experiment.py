from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest
import yaml

from robolab.benchmark.aspire_experiment_manifest import load_experiment_manifest
from robolab.benchmark.aspire_transfer_manifest import load_transfer_manifest
from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import snapshot_content_sha256
from scripts import run_aspire_experiment as experiment


ROOT = Path(__file__).resolve().parents[1]


def _execution() -> dict:
    return {
        "gpu_ids": [0],
        "isaac_processes": 1,
        "envs_per_process": 1,
        "max_parallel_jobs": 1,
        "timeout_seconds": 30,
        "retries": 0,
    }


def _adaptive(path: Path, task_id: str) -> None:
    path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "tasks": [
                    {
                        "task_id": task_id,
                        "task_file": str(ROOT / "robolab/tasks/apple_plate.py"),
                        "instances": {
                            "development": [1],
                            "validation": [2],
                            "evaluation": [3],
                        },
                    }
                ],
                "execution": _execution(),
                "protocol": {
                    "fix_loop": True,
                    "evolutionary_search": False,
                    "model": "gpt-5.5",
                    "max_tokens": 2048,
                    "reasoning_effort": "medium",
                },
                "experiment": {"fix_attempts_per_seed": 1},
            }
        ),
        encoding="utf-8",
    )


def _files(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    single = tmp_path / "single.yaml"
    multi = tmp_path / "multi.yaml"
    transfer = tmp_path / "zero.yaml"
    _adaptive(single, "single_task")
    _adaptive(multi, "multi_task")
    scene = tmp_path / "scene.usda"
    scene.write_text("#usda 1.0\n", encoding="utf-8")
    import hashlib

    seeds = tmp_path / "seeds.json"
    seeds.write_text(
        json.dumps(
            {
                "scene_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
                "seeds": [{"seed_id": 11}, {"seed_id": 12}],
            }
        ),
        encoding="utf-8",
    )
    transfer.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "campaign_type": "zero_shot_transfer",
                "source_snapshot": "previous_batch",
                "tasks": [
                    {
                        "task_id": "zero_task",
                        "task_file": str(ROOT / "robolab/tasks/apple_plate.py"),
                        "scene_usd": str(scene),
                        "seed_file": str(seeds),
                        "instances": {"evaluation": [11, 12]},
                    }
                ],
                "execution": _execution(),
                "protocol": {
                    "mode": "zero_shot_transfer",
                    "model": "gpt-5.5",
                    "max_tokens": 2048,
                    "reasoning_effort": "medium",
                },
            }
        ),
        encoding="utf-8",
    )
    top = tmp_path / "experiment.yaml"
    top.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "experiment_type": "aspire_skill_evolution",
                "batches": {
                    "single_skill": str(single),
                    "multi_skill": str(multi),
                    "zero_shot": str(transfer),
                },
            }
        ),
        encoding="utf-8",
    )
    return top, single, multi, transfer


def _write_snapshot(path: Path, snapshot_id: str) -> str:
    path.mkdir(parents=True)
    (path / "skills.md").write_text(f"# {snapshot_id}\n", encoding="utf-8")
    content_hash = snapshot_content_sha256(path)
    (path / "snapshot-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "snapshot_id": snapshot_id,
                "content_tree_sha256": content_hash,
            }
        ),
        encoding="utf-8",
    )
    return content_hash


def _write_task_reports(campaign_root: Path, task_ids: list[str]) -> None:
    for task_id in task_ids:
        task_root = campaign_root / "tasks" / task_id
        task_root.mkdir(parents=True, exist_ok=True)
        structured = task_root / "final-report.json"
        narrative = task_root / "final-report.md"
        structured.write_text(
            json.dumps({"task_id": task_id, "status": "complete"}),
            encoding="utf-8",
        )
        narrative.write_text(f"# {task_id}\n", encoding="utf-8")
        experiment.base.write_json(
            task_root / "final-report-manifest.json",
            {
                "structured_report_sha256": experiment.file_sha256(structured),
                "narrative_report_sha256": experiment.file_sha256(narrative),
            },
        )


def test_three_batch_manifest_has_fixed_order_and_deferred_transfer_source(tmp_path):
    top, _, _, _ = _files(tmp_path)

    manifest = load_experiment_manifest(top)

    assert [task.task_id for task in manifest.tasks] == [
        "single_task",
        "multi_task",
        "zero_task",
    ]
    assert manifest.zero_shot.source_snapshot.snapshot_id == "previous_batch"


def test_three_batch_manifest_rejects_a_preselected_multi_skill_snapshot(tmp_path):
    top, _, multi, _ = _files(tmp_path)
    payload = yaml.safe_load(multi.read_text(encoding="utf-8"))
    payload["initial_skill_snapshot"] = {"path": "not-allowed"}
    multi.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises((ValueError, FileNotFoundError), match="snapshot"):
        load_experiment_manifest(top)


def test_fake_three_batch_flow_chains_hashes_and_resumes_idempotently(
    monkeypatch, tmp_path
):
    top, _, _, _ = _files(tmp_path)
    root = tmp_path / "run"
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"
    calls: list[tuple[str, bool]] = []

    monkeypatch.setattr(
        experiment.base,
        "build_preflight_report",
        lambda _args, _manifest: {
            "schema_version": 1,
            "status": "passed",
            "issues": [],
            "source_sha256": {},
        },
    )

    def fake_child(**kwargs):
        batch = kwargs["batch"]
        campaign_root = kwargs["campaign_root"]
        calls.append((batch, campaign_root.exists()))
        campaign_root.mkdir(parents=True, exist_ok=True)
        if batch == "zero_shot":
            loaded = load_transfer_manifest(kwargs["manifest_path"])
            assert loaded.source_snapshot.snapshot_id == "library_multi_skill"
            _write_task_reports(campaign_root, [task.task_id for task in loaded.tasks])
            experiment.base.write_json(
                campaign_root / "controller-state.json",
                {"status": "complete", "tasks": {"zero_task": {"status": "complete"}}},
            )
            experiment.base.write_json(
                campaign_root / "final-report.json",
                {"status": "complete", "campaign_type": "zero_shot_transfer"},
            )
            return
        loaded = load_campaign_manifest(kwargs["manifest_path"])
        if batch == "single_skill":
            assert loaded.initial_skill_snapshot is None
        else:
            assert loaded.initial_skill_snapshot is not None
            assert loaded.initial_skill_snapshot.snapshot_id == "library_single_skill"
        _write_task_reports(campaign_root, [task.task_id for task in loaded.tasks])
        snapshot = campaign_root / "skill-library/snapshots/library_001"
        content_hash = _write_snapshot(snapshot, f"library_{batch}")
        last_task = loaded.tasks[-1].task_id
        experiment.base.write_json(
            campaign_root / "controller-state.json",
            {
                "status": "complete",
                "tasks": {
                    last_task: {
                        "status": "complete",
                        "library_snapshot": str(snapshot),
                        "library_snapshot_sha256": content_hash,
                    }
                },
            },
        )

    monkeypatch.setattr(experiment, "_run_child", fake_child)
    argv = [
        "run_aspire_experiment.py",
        str(top),
        "--experiment-root",
        str(root),
        "--service-config",
        str(service_config),
    ]
    monkeypatch.setattr(sys, "argv", argv)

    assert experiment.main() == 0
    assert [name for name, _ in calls] == ["single_skill", "multi_skill", "zero_shot"]
    state_before = (root / "controller-state.json").read_bytes()
    report_before = (root / "final-report.json").read_bytes()
    state = json.loads(state_before)
    single_output = state["batches"]["single_skill"]["output_snapshot"]
    multi_input = state["batches"]["multi_skill"]["input_snapshot"]
    multi_output = state["batches"]["multi_skill"]["output_snapshot"]
    zero_input = state["batches"]["zero_shot"]["input_snapshot"]
    assert single_output == multi_input
    assert multi_output == zero_input
    aggregate = json.loads(report_before)
    assert aggregate["schema_version"] == 2
    assert aggregate["batches"][0]["reports"]["campaign"] is None
    assert [
        report["task_id"]
        for report in aggregate["batches"][0]["reports"]["tasks"]
    ] == ["single_task"]
    assert aggregate["batches"][2]["reports"]["campaign"]["path"].endswith(
        "zero_shot/campaign/final-report.json"
    )

    monkeypatch.setattr(sys, "argv", [*argv, "--resume"])
    assert experiment.main() == 0
    assert len(calls) == 3
    assert (root / "controller-state.json").read_bytes() == state_before
    assert (root / "final-report.json").read_bytes() == report_before

    single_narrative = (
        root
        / "batches/single_skill/campaign/tasks/single_task/final-report.md"
    )
    single_narrative.write_text("# changed\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="narrative report hash mismatch"):
        experiment.main()


def test_three_batch_resume_does_not_repeat_completed_batch_after_failure(
    monkeypatch, tmp_path
):
    top, _, _, _ = _files(tmp_path)
    root = tmp_path / "run"
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"
    _write_snapshot(tmp_path / "single_snapshot", "library_single_skill")
    _write_snapshot(tmp_path / "multi_snapshot", "library_multi_skill")
    references = {
        "single_skill": experiment._snapshot_reference(
            tmp_path / "single_snapshot"
        ),
        "multi_skill": experiment._snapshot_reference(tmp_path / "multi_snapshot"),
    }
    calls: list[str] = []
    fail_multi = True

    monkeypatch.setattr(
        experiment.base,
        "build_preflight_report",
        lambda _args, _manifest: {
            "schema_version": 1,
            "status": "passed",
            "issues": [],
            "source_sha256": {},
        },
    )
    monkeypatch.setattr(
        experiment,
        "_completed_child_state",
        lambda _root: {"status": "complete"},
    )
    monkeypatch.setattr(
        experiment,
        "_adaptive_output_snapshot",
        lambda resolved, _root: references[
            "single_skill" if "single_skill" in str(resolved) else "multi_skill"
        ],
    )

    def fake_validate(batch, _entry, _resolved, _campaign_root):
        return references.get(batch)

    monkeypatch.setattr(experiment, "_validate_completed_stage", fake_validate)

    def fake_child(**kwargs):
        nonlocal fail_multi
        batch = kwargs["batch"]
        calls.append(batch)
        if batch == "multi_skill" and fail_multi:
            fail_multi = False
            raise RuntimeError("injected batch failure")
        if batch != "zero_shot":
            _write_task_reports(
                kwargs["campaign_root"],
                ["single_task" if batch == "single_skill" else "multi_task"],
            )
        if batch == "zero_shot":
            kwargs["campaign_root"].mkdir(parents=True, exist_ok=True)
            _write_task_reports(kwargs["campaign_root"], ["zero_task"])
            experiment.base.write_json(
                kwargs["campaign_root"] / "final-report.json",
                {"status": "complete", "campaign_type": "zero_shot_transfer"},
            )

    monkeypatch.setattr(experiment, "_run_child", fake_child)
    argv = [
        "run_aspire_experiment.py",
        str(top),
        "--experiment-root",
        str(root),
        "--service-config",
        str(service_config),
    ]
    monkeypatch.setattr(sys, "argv", argv)

    assert experiment.main() == 2
    interrupted = json.loads((root / "controller-state.json").read_text())
    assert interrupted["batches"]["single_skill"]["status"] == "complete"
    assert interrupted["batches"]["multi_skill"]["status"] == "blocked"
    assert calls == ["single_skill", "multi_skill"]

    monkeypatch.setattr(sys, "argv", [*argv, "--resume"])
    assert experiment.main() == 0
    assert calls == ["single_skill", "multi_skill", "multi_skill", "zero_shot"]
    assert json.loads((root / "controller-state.json").read_text())["status"] == (
        "complete"
    )

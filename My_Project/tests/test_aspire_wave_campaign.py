from __future__ import annotations

import json
from pathlib import Path

import pytest

from robolab.benchmark.aspire_wave_manifest import AspireWave, load_wave_manifest
from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import (
    file_sha256,
    load_skill_snapshot_reference,
    snapshot_content_sha256,
)
from scripts import run_aspire_wave_campaign as wave_runner


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "campaigns/aspire_single_skill_24_waves.yaml"


def _snapshot(path: Path, snapshot_id: str, files: dict[str, str]):
    path.mkdir(parents=True)
    for relative, content in files.items():
        target = path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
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
    return load_skill_snapshot_reference(
        {
            "path": str(path),
            "snapshot_manifest_sha256": file_sha256(path / "snapshot-manifest.json"),
            "content_tree_sha256": content_hash,
        },
        project_root=ROOT,
    )


def test_single_skill_manifest_is_four_waves_with_four_workers_and_180s_timeout(tmp_path):
    manifest = load_wave_manifest(MANIFEST)

    assert len(manifest.waves) == 4
    assert len(manifest.tasks) == 24
    assert manifest.payload["execution"]["isaac_processes_per_task"] == 4
    assert manifest.payload["execution"]["seed_timeout_seconds"] == 180

    resolved = wave_runner.materialize_wave_manifest(
        manifest,
        manifest.waves[0],
        root=tmp_path,
        output=tmp_path / "wave.yaml",
        input_snapshot=None,
    )
    flat = load_campaign_manifest(resolved)
    assert len(flat.tasks) == 6
    assert flat.execution["isaac_processes"] == 4
    assert flat.execution["seed_timeout_seconds"] == 180
    assert flat.scheduler["agent_workers"] == 6
    assert flat.scheduler["skill_sharing"] == "isolated"
    assert flat.scheduler["strategy"] == "fifo"


def test_wave_merge_combines_independent_deltas_and_records_sources(tmp_path):
    base = _snapshot(tmp_path / "base", "base", {"README.md": "base\n"})
    first = _snapshot(
        tmp_path / "first", "first",
        {"README.md": "base\n", "skills/first.md": "first\n"},
    )
    second = _snapshot(
        tmp_path / "second", "second",
        {"README.md": "base\n", "skills/second.md": "second\n"},
    )
    wave = AspireWave("wave_test", "test", "base", "merged", tuple())

    merged = wave_runner.merge_wave_snapshots(
        root=tmp_path / "run",
        wave=wave,
        wave_index=1,
        base_library=base.path,
        input_snapshot=base,
        task_snapshots=[("task_a", first), ("task_b", second)],
    )

    assert (merged.path / "skills/first.md").read_text() == "first\n"
    assert (merged.path / "skills/second.md").read_text() == "second\n"
    payload = json.loads((merged.path / "snapshot-manifest.json").read_text())
    assert payload["source_tasks"] == ["task_a", "task_b"]
    assert [item["source_task"] for item in payload["merged_operations"]] == [
        "task_a", "task_b"
    ]

    # Publishing is idempotent and validates the original provenance.
    resumed = wave_runner.merge_wave_snapshots(
        root=tmp_path / "run",
        wave=wave,
        wave_index=1,
        base_library=base.path,
        input_snapshot=base,
        task_snapshots=[("task_a", first), ("task_b", second)],
    )
    assert resumed.content_tree_sha256 == merged.content_tree_sha256


def test_wave_merge_rejects_different_edits_to_the_same_skill(tmp_path):
    base = _snapshot(tmp_path / "base", "base", {"shared.md": "base\n"})
    first = _snapshot(tmp_path / "first", "first", {"shared.md": "one\n"})
    second = _snapshot(tmp_path / "second", "second", {"shared.md": "two\n"})
    wave = AspireWave("wave_test", "test", "base", "merged", tuple())

    with pytest.raises(RuntimeError, match="merge conflict"):
        wave_runner.merge_wave_snapshots(
            root=tmp_path / "run",
            wave=wave,
            wave_index=1,
            base_library=base.path,
            input_snapshot=base,
            task_snapshots=[("task_a", first), ("task_b", second)],
        )


def test_wave_controller_enforces_barriers_and_resumes_without_rerunning(
    monkeypatch, tmp_path
):
    root = tmp_path / "experiment"
    launches: list[str] = []

    def fake_wave_child(manifest_path, campaign_root, _service_config, _log_path):
        flat = load_campaign_manifest(manifest_path)
        launches.append(flat.scheduler["wave_id"])
        campaign_root.mkdir(parents=True, exist_ok=True)
        for task in flat.tasks:
            child = campaign_root / "children" / task.task_id
            if flat.initial_skill_snapshot is None:
                source_path = wave_runner.REPOSITORY_SKILLS
                source_record = {
                    "kind": "repository_seed",
                    "path": str(source_path),
                    "content_tree_sha256": snapshot_content_sha256(source_path),
                }
            else:
                source_path = flat.initial_skill_snapshot.path
                from robolab.benchmark.skill_snapshot import skill_snapshot_reference_to_dict

                source_record = {
                    "kind": "campaign_snapshot",
                    **skill_snapshot_reference_to_dict(flat.initial_skill_snapshot),
                }
            source_files = {
                relative: path.read_text(encoding="utf-8")
                for relative, path in wave_runner._content_files(source_path).items()
            }
            source_files[f"skills/{task.task_id}.md"] = f"# {task.task_id}\n"
            snapshot = _snapshot(
                child / "skill-library/snapshots/library_001",
                f"library_{task.task_id}",
                source_files,
            )
            (child / "skill-library").mkdir(parents=True, exist_ok=True)
            (child / "skill-library/source-snapshot.json").write_text(
                json.dumps(source_record), encoding="utf-8"
            )
            (child / "controller-state.json").write_text(
                json.dumps(
                    {
                        "status": "complete",
                        "tasks": {
                            task.task_id: {
                                "status": "complete",
                                "library_snapshot": str(snapshot.path),
                                "library_snapshot_sha256": snapshot.content_tree_sha256,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
        (campaign_root / "parallel-controller-state.json").write_text(
            json.dumps({"status": "complete"}), encoding="utf-8"
        )

    monkeypatch.setattr(wave_runner, "_run_wave_child", fake_wave_child)
    service = ROOT / "configs/agent_tools/services_remote_models.yaml"
    args = [
        str(MANIFEST), "--experiment-root", str(root),
        "--service-config", str(service),
    ]
    assert wave_runner.main(args) == 0
    assert len(launches) == 4
    state = json.loads((root / "controller-state.json").read_text())
    assert state["status"] == "complete"
    assert len(state["waves"]) == 4
    final_path = Path(state["final_skill_snapshot"]["path"])
    assert len(list((final_path / "skills").glob("task_*.md"))) == 24

    assert wave_runner.main([*args, "--resume"]) == 0
    assert len(launches) == 4

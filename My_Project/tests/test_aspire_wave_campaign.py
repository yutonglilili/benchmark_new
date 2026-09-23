from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from robolab.benchmark.aspire_wave_manifest import AspireWave, load_wave_manifest
from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import (
    file_sha256,
    load_skill_snapshot_reference,
    snapshot_content_sha256,
)
from scripts import run_aspire_wave_campaign as wave_runner


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "campaigns/archive/20260923/aspire_single_skill_24_waves.yaml"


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
    assert manifest.payload["evolution"]["fix_mode"] == "failed_seed_repair"
    assert manifest.payload["evolution"]["evolutionary_search"] is True
    assert manifest.payload["evolution"]["run_exact_iterations"] is True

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
    assert flat.execution["cuda_mps"] is False
    assert flat.execution["seed_timeout_seconds"] == 180
    assert flat.scheduler["agent_workers"] == 6
    assert flat.scheduler["skill_sharing"] == "isolated"
    assert flat.scheduler["strategy"] == "fifo"
    assert flat.experiment["run_exact_iterations"] is True
    repository_skills = ROOT / "policies/ASPIRE/aspire/sim/.claude/lift2/skills"
    assert {
        "localize.md", "navigation.md", "grasp.md", "transport.md",
        "manipulation.md", "motion-efficiency.md",
    } <= {path.name for path in repository_skills.glob("*.md")}


def test_campaign_long_curator_publishes_evidence_backed_snapshot(monkeypatch, tmp_path):
    base_snapshot = _snapshot(tmp_path / "base", "base", {"navigation.md": "# Old\n"})
    task_snapshot = _snapshot(
        tmp_path / "task", "task", {"navigation.md": "# Old\n"}
    )
    wave = AspireWave(
        "wave_test",
        "mixed",
        "repository_seed",
        "curated",
        ({"task_id": "task_a"},),
    )
    workspace = tmp_path / "workspace"
    evidence = workspace / "evidence/tasks/task_a"
    evidence.mkdir(parents=True)
    (evidence / "findings.md").write_text("navigation finding\n", encoding="utf-8")
    (workspace / "outputs").mkdir(parents=True)

    monkeypatch.setattr(
        wave_runner,
        "_prepare_curator_workspace",
        lambda **_kwargs: workspace,
    )

    def fake_agent_turn(**kwargs):
        entry = kwargs["entry"]
        session = entry.setdefault("agent_sessions", {}).setdefault(
            "skill-curator", {"session_id": "curator", "turns": 0}
        )
        session["turns"] += 1
        (workspace / "outputs/skill-update.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "wave_id": "wave_test",
                    "base_skill_content_sha256": snapshot_content_sha256(
                        base_snapshot.path
                    ),
                    "task_ids": ["task_a"],
                    "decisions": [
                        {
                            "decision": "promote",
                            "target_skill": "navigation.md",
                            "content": "# Curated navigation\n",
                            "evidence": ["evidence/tasks/task_a/findings.md"],
                            "reason": "supported",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    monkeypatch.setattr(wave_runner.base, "_agent_turn", fake_agent_turn)
    manifest = SimpleNamespace(
        payload={
            "agent": {
                "model": "test",
                "reasoning_effort": "low",
                "max_tokens": 100,
                "agent_budgets": {"skill-curator": 100},
                "agent_timeouts": {"skill-curator": 30},
            },
            "execution": {"task_timeout_seconds": 60},
        }
    )
    state: dict = {}
    state_path = tmp_path / "state.json"
    state_path.write_text("{}", encoding="utf-8")
    curated = wave_runner.curate_wave_snapshot(
        manifest=manifest,
        root=tmp_path / "run",
        state=state,
        state_path=state_path,
        wave=wave,
        wave_index=1,
        campaign_root=tmp_path / "campaign",
        base_library=base_snapshot.path,
        input_snapshot=base_snapshot,
        task_snapshots=[("task_a", task_snapshot)],
    )

    assert (curated.path / "navigation.md").read_text() == "# Curated navigation\n"
    snapshot_manifest = json.loads(
        (curated.path / "snapshot-manifest.json").read_text()
    )
    assert snapshot_manifest["merge_policy"] == "campaign_long_skill_curator"
    assert snapshot_manifest["curated_operations"][0]["evidence"] == [
        "evidence/tasks/task_a/findings.md"
    ]
    assert state["skill_curator"]["agent_sessions"]["skill-curator"]["turns"] == 1


def test_curator_workspace_accepts_sealed_campaign_snapshot(tmp_path):
    base_snapshot = _snapshot(
        tmp_path / "base", "base", {"navigation.md": "# Navigation\n"}
    )
    wave_runner._seal_tree(base_snapshot.path)
    wave = AspireWave("wave_02", "mixed", "wave_01", "wave_02", ())
    partial_inputs = (
        tmp_path / "run/reasoning/skill-curator/wave_002_wave_02/inputs"
    )
    (partial_inputs / "skills").mkdir(parents=True)
    (partial_inputs / "skills/stale.md").write_text("partial\n", encoding="utf-8")
    wave_runner._seal_tree(partial_inputs)

    workspace = wave_runner._prepare_curator_workspace(
        root=tmp_path / "run",
        wave=wave,
        wave_index=2,
        campaign_root=tmp_path / "campaign",
        base_library=base_snapshot.path,
    )

    copied = workspace / "inputs/skills"
    assert (copied / "navigation.md").read_text() == "# Navigation\n"
    assert not (copied / "stale.md").exists()
    assert not (copied / "snapshot-manifest.json").exists()
    assert copied.stat().st_mode & 0o222 == 0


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
    def fake_curator(**kwargs):
        files = {
            relative: path.read_text(encoding="utf-8")
            for relative, path in wave_runner._content_files(
                kwargs["base_library"]
            ).items()
        }
        for _, reference in kwargs["task_snapshots"]:
            for relative, path in wave_runner._content_files(reference.path).items():
                files[relative] = path.read_text(encoding="utf-8")
        return _snapshot(
            kwargs["root"] / "skill-library/snapshots"
            / f"wave_{kwargs['wave_index']:03d}_{kwargs['wave'].output_skill_snapshot}",
            kwargs["wave"].output_skill_snapshot,
            files,
        )

    monkeypatch.setattr(wave_runner, "curate_wave_snapshot", fake_curator)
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


def test_formal_qwen_waves_use_shared_fix_and_current_deadlines(tmp_path):
    manifest = load_wave_manifest(ROOT / "campaigns/archive/20260923/aspire_single_skill_24_waves_harness_qwen.yaml")
    resolved = wave_runner.materialize_wave_manifest(manifest, manifest.waves[0], root=tmp_path,
        output=tmp_path/"formal.yaml", input_snapshot=None)
    flat = load_campaign_manifest(resolved)
    assert flat.experiment["fix_strategy"] == "shared_batch"
    assert flat.experiment["fix_rounds"] == 3
    assert flat.execution["seed_timeout_seconds"] == 300
    assert flat.execution["isaac_processes"] == 8
    assert flat.execution["cuda_mps"] is True
    assert flat.protocol["agent_timeouts"]["evosearch-generation"] == 900
    entry = {}
    first = wave_runner.base._report_stage_deadline(entry, {}, "skill-curator:wave01")
    second = wave_runner.base._report_stage_deadline(entry, {}, "skill-curator:wave02")
    assert first is not second
    assert first["limit_seconds"] == second["limit_seconds"] == 900

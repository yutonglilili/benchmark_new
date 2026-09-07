from pathlib import Path
import hashlib
import json
import subprocess
import sys

import pytest
import yaml

from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import snapshot_content_sha256


ROOT = Path(__file__).resolve().parents[1]


def complete_manifest(task_file: Path) -> dict:
    return {
        "schema_version": 1,
        "suite": "lift2",
        "tasks": [
            {
                "task_id": "arbitrary_task",
                "task_file": str(task_file),
                "instances": {
                    "development": [26, 42],
                    "validation": [105],
                    "evaluation": [901, 902, 1001],
                },
            }
        ],
        "execution": {
            "gpu_ids": [0],
            "isaac_processes": 1,
            "envs_per_process": 1,
            "max_parallel_jobs": 1,
            "timeout_seconds": 1800,
            "retries": 0,
        },
        "protocol": {
            "fix_loop": True,
            "evolutionary_search": False,
            "model": "gpt-5.5",
            "max_tokens": 20480,
            "reasoning_effort": "medium",
        },
        "experiment": {"fix_attempts_per_seed": 3},
    }


def make_snapshot(path: Path) -> dict[str, str]:
    path.mkdir()
    (path / "skill.md").write_text("# Frozen skill\n", encoding="utf-8")
    content_hash = snapshot_content_sha256(path)
    manifest = {
        "schema_version": 1,
        "snapshot_id": "library_012",
        "content_tree_sha256": content_hash,
    }
    manifest_path = path / "snapshot-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return {
        "path": str(path),
        "snapshot_manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest(),
        "content_tree_sha256": content_hash,
    }


def test_load_apple_plate_manifest():
    manifest = load_campaign_manifest(ROOT / "campaigns/aspire_apple_plate.yaml")
    task = manifest.tasks[0]
    assert task.task_id == "apple_plate"
    assert task.development == (1, 2, 3, 4, 5, 6, 7, 8)
    assert task.validation == (9, 10, 11, 12)
    assert task.evaluation == (13, 14, 15, 16, 17, 18)
    assert task.task_file.is_file()
    assert task.scene_usd is not None and task.scene_usd.is_file()
    assert task.seed_file is not None and task.seed_file.is_file()


def test_manifest_does_not_assume_seed_846(tmp_path):
    task_file = ROOT / "robolab/tasks/apple_plate.py"
    manifest_path = tmp_path / "custom.yaml"
    manifest_path.write_text(
        yaml.safe_dump(complete_manifest(task_file)),
        encoding="utf-8",
    )
    task = load_campaign_manifest(manifest_path).tasks[0]
    assert task.development == (26, 42)
    assert task.validation == (105,)
    assert task.evaluation == (901, 902, 1001)


def test_manifest_accepts_verified_initial_skill_snapshot(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["initial_skill_snapshot"] = make_snapshot(tmp_path / "snapshot")
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.initial_skill_snapshot is not None
    assert manifest.initial_skill_snapshot.snapshot_id == "library_012"
    assert (
        manifest.initial_skill_snapshot.content_tree_sha256
        == payload["initial_skill_snapshot"]["content_tree_sha256"]
    )


def test_manifest_rejects_changed_initial_skill_snapshot(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    reference = make_snapshot(tmp_path / "snapshot")
    payload["initial_skill_snapshot"] = reference
    (tmp_path / "snapshot/skill.md").write_text("changed\n", encoding="utf-8")
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="content hash"):
        load_campaign_manifest(path)


def test_prepare_campaign_imports_snapshot_as_writable_working_library(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["initial_skill_snapshot"] = make_snapshot(tmp_path / "snapshot")
    snapshot_skill = tmp_path / "snapshot/skill.md"
    snapshot_skill.chmod(0o444)
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    campaign = tmp_path / "campaign"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/prepare_aspire_campaign.py"),
            str(manifest_path),
            str(campaign),
            "--service-config",
            str(ROOT / "configs/agent_tools/services_remote_models.yaml"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    working = campaign / "skill-library/working"
    assert (working / "skill.md").read_bytes() == snapshot_skill.read_bytes()
    assert not (working / "snapshot-manifest.json").exists()
    assert (working / "skill.md").stat().st_mode & 0o200
    source = json.loads(
        (campaign / "skill-library/source-snapshot.json").read_text(encoding="utf-8")
    )
    assert source["snapshot_id"] == "library_012"


def test_manifest_requires_every_partition_for_a_runnable_campaign(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["tasks"][0]["instances"]["validation"] = []
    path = tmp_path / "empty-partition.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    try:
        load_campaign_manifest(path)
    except ValueError as exc:
        assert "validation must not be empty" in str(exc)
    else:
        raise AssertionError("empty validation partition was accepted")


def test_manifest_validates_execution_parameters(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["execution"]["timeout_seconds"] = 0
    path = tmp_path / "bad-execution.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    try:
        load_campaign_manifest(path)
    except ValueError as exc:
        assert "execution.timeout_seconds" in str(exc)
    else:
        raise AssertionError("invalid timeout was accepted")


def test_manifest_rejects_unsupported_generation_parameters(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["temperature"] = 0.2
    path = tmp_path / "unsupported-protocol.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    try:
        load_campaign_manifest(path)
    except ValueError as exc:
        assert "unsupported fields" in str(exc)
        assert "temperature" in str(exc)
    else:
        raise AssertionError("unsupported generation parameter was accepted")


def test_manifest_pins_gpt_5_4_and_supported_reasoning_effort(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["model"] = "gpt-5.3"
    path = tmp_path / "wrong-model.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="protocol.model must be 'gpt-5.5'"):
        load_campaign_manifest(path)

    payload["protocol"]["model"] = "gpt-5.5"
    payload["protocol"]["reasoning_effort"] = "max"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="reasoning_effort"):
        load_campaign_manifest(path)


def test_evosearch_manifest_requires_original_population_and_iteration_count(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["evolutionary_search"] = True
    payload["experiment"].update(
        {"candidates": 7, "max_iterations": 5, "success_threshold": 0.8}
    )
    path = tmp_path / "bad-evo.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    try:
        load_campaign_manifest(path)
    except ValueError as exc:
        assert "experiment.candidates must be 8" in str(exc)
    else:
        raise AssertionError("non-ASPIRE EvoSearch population was accepted")


def test_evosearch_smoke_manifest_requires_one_full_population_iteration(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["evolutionary_search"] = True
    payload["experiment"].update(
        {
            "candidates": 8,
            "max_iterations": 1,
            "smoke_run": True,
            "success_threshold": 0.8,
        }
    )
    path = tmp_path / "evo-smoke.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.experiment["smoke_run"] is True
    assert manifest.experiment["max_iterations"] == 1


def test_production_evosearch_rejects_smoke_iteration_budget(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["evolutionary_search"] = True
    payload["experiment"].update(
        {"candidates": 8, "max_iterations": 1, "success_threshold": 0.8}
    )
    path = tmp_path / "short-production-evo.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    try:
        load_campaign_manifest(path)
    except ValueError as exc:
        assert "max_iterations must be 5" in str(exc)
    else:
        raise AssertionError("production EvoSearch accepted a smoke iteration budget")


def test_prepare_resume_rejects_changed_manifest_contract(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"
    campaign_root = tmp_path / "campaign"
    command = [
        sys.executable,
        str(ROOT / "scripts/prepare_aspire_campaign.py"),
        str(manifest_path),
        str(campaign_root),
        "--service-config",
        str(service_config),
        "--resume",
    ]
    first = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    frozen_protocol = (campaign_root / "protocol-manifest.json").read_bytes()

    payload["execution"]["timeout_seconds"] = 99
    manifest_path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    resumed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)

    assert resumed.returncode != 0
    assert "resume contract differs" in resumed.stderr
    assert (campaign_root / "protocol-manifest.json").read_bytes() == frozen_protocol

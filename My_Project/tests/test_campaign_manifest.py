from pathlib import Path
import hashlib
import json
import subprocess
import sys

import pytest
import yaml

from robolab.benchmark.campaign_manifest import (
    campaign_manifest_to_dict,
    load_campaign_manifest,
)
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
    manifest = load_campaign_manifest(ROOT / "campaigns/archive/20260923/aspire_apple_plate.yaml")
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


def test_manifest_accepts_distinct_model_routes(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["model"] = "Qwen-primary"
    payload["protocol"]["model_routes"] = [
        {"base_url": "http://127.0.0.1:8000/v1", "model": "Qwen-primary"},
        {"base_url": "http://127.0.0.1:8001/v1", "model": "Qwen-secondary"},
    ]
    path = tmp_path / "routes.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.protocol["model_routes"][1]["model"] == "Qwen-secondary"


def test_manifest_rejects_model_routes_whose_primary_model_differs(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["model_routes"] = [
        {"base_url": "http://127.0.0.1:8000/v1", "model": "other"}
    ]
    path = tmp_path / "bad-routes.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="model_routes\\[0\\]\\.model"):
        load_campaign_manifest(path)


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
    (tmp_path / "snapshot/snapshot-manifest.json").chmod(0o444)
    # Real wave snapshots freeze the directory itself, so unlinking a copied
    # source manifest before making the destination writable must still work.
    (tmp_path / "snapshot").chmod(0o555)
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


def test_prepare_campaign_recovers_partial_readonly_snapshot_copy(tmp_path):
    import shutil

    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["initial_skill_snapshot"] = make_snapshot(tmp_path / "snapshot")
    for item in (tmp_path / "snapshot").iterdir():
        item.chmod(0o444)
    (tmp_path / "snapshot").chmod(0o555)
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    campaign = tmp_path / "campaign"
    working = campaign / "skill-library/working"
    working.parent.mkdir(parents=True)
    shutil.copytree(tmp_path / "snapshot", working)

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/prepare_aspire_campaign.py"),
            str(manifest_path),
            str(campaign),
            "--service-config",
            str(ROOT / "configs/agent_tools/services_remote_models.yaml"),
            "--resume",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
    assert not (working / "snapshot-manifest.json").exists()
    assert (working / "skill.md").stat().st_mode & 0o200
    assert (campaign / "protocol-manifest.json").is_file()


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


def test_manifest_defaults_to_local_sequential_scheduler(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    path = tmp_path / "defaults.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.scheduler == {
        "backend": "local",
        "agent_workers": 1,
        "queue_path": None,
        "poll_interval_seconds": 0.25,
        "lease_seconds": 300,
        "skill_sharing": "sequential",
    }
    serialized = campaign_manifest_to_dict(manifest)
    assert serialized["scheduler"] == manifest.scheduler


def test_manifest_accepts_isolated_sqlite_scheduler_and_normalizes_queue_path(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["execution"]["max_parallel_jobs"] = 3
    payload["scheduler"] = {
        "backend": "sqlite",
        "agent_workers": 3,
        "queue_path": "outputs/shared/simulation-queue.db",
        "poll_interval_seconds": 0.5,
        "lease_seconds": 90,
        "skill_sharing": "isolated",
    }
    path = tmp_path / "sqlite.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.scheduler["backend"] == "sqlite"
    assert manifest.scheduler["agent_workers"] == 3
    assert manifest.scheduler["poll_interval_seconds"] == 0.5
    assert manifest.scheduler["queue_path"] == str(
        (ROOT / "outputs/shared/simulation-queue.db").resolve()
    )


def test_manifest_accepts_multi_gpu_single_env_worker_pools(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["execution"].update(
        gpu_ids=[0, 1, 2, 3, 4],
        isaac_processes=4,
        envs_per_process=1,
    )
    path = tmp_path / "multi-gpu.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.execution["gpu_ids"] == [0, 1, 2, 3, 4]
    assert manifest.execution["isaac_processes"] == 4
    assert manifest.execution["envs_per_process"] == 1


def test_manifest_rejects_vectorized_lift2_tool_environments(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["execution"]["envs_per_process"] = 4
    path = tmp_path / "vectorized-envs.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="envs_per_process: 1"):
        load_campaign_manifest(path)


def test_manifest_accepts_category_wave_scheduler_and_task_categories(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["tasks"][0]["category"] = "category_a"
    payload["scheduler"] = {
        "backend": "sqlite",
        "agent_workers": 1,
        "queue_path": "outputs/shared/category-wave.db",
        "skill_sharing": "isolated",
        "strategy": "one_per_category",
        "category_order": ["category_a"],
        "campaign_id": "campaign-a",
        "queue_namespace": "lift2-wave",
    }
    path = tmp_path / "category.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    manifest = load_campaign_manifest(path)
    assert manifest.tasks[0].category == "category_a"
    assert manifest.scheduler["strategy"] == "one_per_category"
    assert manifest.scheduler["category_order"] == ["category_a"]
    assert manifest.scheduler["campaign_id"] == "campaign-a"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("strategy", "round_robin", "strategy"),
        ("category_order", [], "category_order"),
        ("category_order", ["a", "a"], "category_order"),
        ("category_order", ["../escape"], "category_order"),
        ("max_queue_depth", 0, "max_queue_depth"),
        ("max_queue_depth", 1.5, "max_queue_depth"),
        ("submit_timeout_seconds", 0, "submit_timeout_seconds"),
        ("submit_timeout_seconds", float("inf"), "submit_timeout_seconds"),
    ],
)
def test_manifest_rejects_invalid_category_and_backpressure_scheduler_values(
    tmp_path, field, value, message
):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["scheduler"] = {
        "backend": "sqlite",
        "queue_path": "outputs/shared/invalid-values.db",
        "skill_sharing": "isolated",
        field: value,
    }
    path = tmp_path / f"invalid-{field}.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises((TypeError, ValueError), match=message):
        load_campaign_manifest(path)


def test_manifest_rejects_invalid_task_category(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["tasks"][0]["category"] = "../escape"
    path = tmp_path / "invalid-category.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="category"):
        load_campaign_manifest(path)


def test_manifest_serializes_category_and_backpressure_fields(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["tasks"][0]["category"] = "category_a"
    payload["scheduler"] = {
        "backend": "sqlite",
        "queue_path": "outputs/shared/serialized-fields.db",
        "skill_sharing": "isolated",
        "strategy": "one_per_category",
        "category_order": ["category_a", "default"],
        "max_queue_depth": 7,
        "submit_timeout_seconds": 12.5,
    }
    path = tmp_path / "serialized-fields.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    manifest = load_campaign_manifest(path)
    serialized = campaign_manifest_to_dict(manifest)
    assert serialized["tasks"][0]["category"] == "category_a"
    assert serialized["scheduler"]["max_queue_depth"] == 7
    assert serialized["scheduler"]["submit_timeout_seconds"] == 12.5


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("unknown", True, "unsupported fields"),
        ("agent_workers", 0, "agent_workers"),
        ("poll_interval_seconds", 0, "poll_interval_seconds"),
        ("lease_seconds", 0, "lease_seconds"),
        ("skill_sharing", "shared", "skill_sharing"),
    ],
)
def test_manifest_rejects_invalid_scheduler_fields(tmp_path, field, value, message):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["scheduler"] = {field: value}
    path = tmp_path / "bad-scheduler.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises((TypeError, ValueError), match=message):
        load_campaign_manifest(path)


def test_manifest_requires_queue_path_for_sqlite_and_rejects_local_queue(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["scheduler"] = {"backend": "sqlite", "skill_sharing": "isolated"}
    path = tmp_path / "missing-queue.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="queue_path is required"):
        load_campaign_manifest(path)

    payload["scheduler"] = {
        "backend": "local",
        "queue_path": "outputs/queue.db",
    }
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="only supported"):
        load_campaign_manifest(path)


def test_manifest_requires_isolated_sharing_for_parallel_agents(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["execution"]["max_parallel_jobs"] = 2
    payload["scheduler"] = {"agent_workers": 2}
    path = tmp_path / "shared-agents.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="skill_sharing must be 'isolated'"):
        load_campaign_manifest(path)


def test_manifest_rejects_execution_capacity_below_agent_workers(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["scheduler"] = {"agent_workers": 2, "skill_sharing": "isolated"}
    path = tmp_path / "small-capacity.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="max_parallel_jobs must be >="):
        load_campaign_manifest(path)


def test_manifest_scheduler_defaults_are_not_shared_between_loads(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    path = tmp_path / "mutable-defaults.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    first = load_campaign_manifest(path)
    second = load_campaign_manifest(path)
    first.scheduler["agent_workers"] = 99

    assert second.scheduler["agent_workers"] == 1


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


def test_manifest_accepts_provider_model_and_checks_reasoning_effort(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["model"] = "deepseek-v4-flash"
    path = tmp_path / "provider-model.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    assert load_campaign_manifest(path).protocol["model"] == "deepseek-v4-flash"

    payload["protocol"]["reasoning_effort"] = "max"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="reasoning_effort"):
        load_campaign_manifest(path)


def test_evosearch_manifest_requires_original_population(tmp_path):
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


def test_production_evosearch_accepts_configurable_iteration_budget(tmp_path):
    payload = complete_manifest(ROOT / "robolab/tasks/apple_plate.py")
    payload["protocol"]["evolutionary_search"] = True
    payload["experiment"].update(
        {"candidates": 8, "max_iterations": 3, "success_threshold": 0.8}
    )
    path = tmp_path / "three-iteration-production-evo.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    manifest = load_campaign_manifest(path)

    assert manifest.experiment.get("smoke_run", False) is False
    assert manifest.experiment["max_iterations"] == 3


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


def test_prepare_resume_contract_ignores_preflight_provenance_only():
    from scripts.prepare_aspire_campaign import resume_protocol_contract

    first = {
        "preflight_report_sha256": "before",
        "model": "deepseek-v4-flash",
        "execution": {"timeout_seconds": 1800},
    }
    controller_repaired = {**first, "preflight_report_sha256": "after"}
    changed_execution = {
        **controller_repaired,
        "execution": {"timeout_seconds": 3600},
    }

    assert resume_protocol_contract(first) == resume_protocol_contract(controller_repaired)
    assert resume_protocol_contract(first) != resume_protocol_contract(changed_execution)


@pytest.mark.parametrize('rounds', [0, 4, True, 1.5])
def test_shared_fix_rejects_invalid_task_round_budget(tmp_path, rounds):
    task_file = tmp_path/'task.py'
    task_file.write_text('pass\n')
    m = complete_manifest(task_file)
    m['experiment'].update(fix_strategy='shared_batch', fix_rounds=rounds)
    path = tmp_path/'campaign.yaml'
    path.write_text(yaml.safe_dump(m))
    with pytest.raises(ValueError, match='fix_rounds'):
        load_campaign_manifest(path)


def test_shared_fix_manifest_preserves_explicit_strategy(tmp_path):
    task_file=tmp_path/'task.py';task_file.write_text('pass\n')
    m=complete_manifest(task_file)
    m['experiment'].pop('fix_attempts_per_seed')
    m['experiment'].update(fix_strategy='shared_batch', fix_rounds=3)
    path=tmp_path/'campaign.yaml';path.write_text(yaml.safe_dump(m))
    manifest=load_campaign_manifest(path)
    assert manifest.experiment['fix_strategy']=='shared_batch'
    assert manifest.experiment['fix_rounds']==3

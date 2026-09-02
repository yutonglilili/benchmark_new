import json

import pytest

from robolab.eval.benchmark_results import (
    aggregate_documents,
    load_instance_map,
    parse_native_trial_artifacts,
    single_task_document,
)


def test_aggregate_documents_reports_per_task_micro_and_macro_rates():
    documents = [
        {
            "model": "model-a",
            "tasks": {
                "task_a": {
                    "trials": [
                        {"trial": 1, "task_completed": True, "reward": 1.0},
                        {"trial": 2, "task_completed": False, "reward": 0.0},
                    ]
                }
            },
        },
        {
            "model": "model-a",
            "tasks": {
                "task_b": {
                    "trials": [
                        {"trial": 1, "task_completed": True, "reward": 1.0}
                    ]
                }
            },
        },
    ]

    result = aggregate_documents(documents)

    assert result["task_count"] == 2
    assert result["trial_count"] == 3
    assert result["success_count"] == 2
    assert result["micro_trial_success_rate"] == 2 / 3
    assert result["macro_task_success_rate"] == 0.75
    assert result["tasks"]["task_a"]["success_rate"] == 0.5
    assert result["tasks"]["task_b"]["success_rate"] == 1.0


def test_single_task_document_uses_task_completed_as_success():
    result = single_task_document(
        task_name="apple_plate",
        model="model-a",
        trials=[
            {"trial": 1, "task_completed": True, "execution_success": False, "reward": 1.0},
            {"trial": 2, "task_completed": False, "execution_success": True, "reward": 0.0},
        ],
        git_commit="abc123",
        git_dirty=True,
        elapsed_time_s=12.0,
    )
    assert result["success_count"] == 1
    assert result["micro_trial_success_rate"] == 0.5
    assert result["macro_task_success_rate"] == 0.5


def test_aggregation_never_mixes_architectures_or_aspire_protocols():
    documents = [
        {
            "architecture": "capx",
            "protocol": "cap_agent0",
            "model": "same-model",
            "tasks": {
                "apple_plate": {
                    "trials": [
                        {"trial": 1, "task_completed": True, "reward": 1.0}
                    ]
                }
            },
        },
        {
            "architecture": "aspire",
            "protocol": "aspire_fix_loop",
            "model": "same-model",
            "tasks": {
                "apple_plate": {
                    "trials": [
                        {"trial": 1, "task_completed": False, "reward": 0.0}
                    ]
                }
            },
        },
        {
            "architecture": "aspire",
            "protocol": "aspire_evosearch_heldout",
            "model": "same-model",
            "tasks": {
                "apple_plate": {
                    "trials": [
                        {"trial": 1, "task_completed": True, "reward": 0.5}
                    ]
                }
            },
        },
    ]

    result = aggregate_documents(documents)

    assert "tasks" not in result
    assert result["architecture_count"] == 2
    assert result["protocol_count"] == 3
    assert result["task_count"] == 3
    capx = result["architectures"]["capx"]["protocols"]["cap_agent0"]
    fix = result["architectures"]["aspire"]["protocols"][
        "aspire_fix_loop"
    ]
    evo = result["architectures"]["aspire"]["protocols"][
        "aspire_evosearch_heldout"
    ]
    assert capx["tasks"]["apple_plate"]["success_count"] == 1
    assert fix["tasks"]["apple_plate"]["success_count"] == 0
    assert evo["tasks"]["apple_plate"]["average_reward"] == 0.5
    assert capx["tasks"]["apple_plate"]["trials"][0]["architecture"] == "capx"
    assert fix["tasks"]["apple_plate"]["trials"][0]["protocol"] == "aspire_fix_loop"


def test_native_artifact_parser_uses_explicit_instance_map(tmp_path):
    first = tmp_path / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
    second = tmp_path / "trial_02_sandboxrc_3_reward_0.250_taskcompleted_0"
    first.mkdir()
    second.mkdir()
    (first / "code.py").write_text("pass\n", encoding="utf-8")
    (second / "summary.txt").write_text("failed\n", encoding="utf-8")

    records = parse_native_trial_artifacts(
        tmp_path,
        instance_map={1: 7, 2: 42},
    )

    assert records[0] == {
        "trial": 1,
        "instance_id": 7,
        "task_completed": True,
        "reward": 1.0,
        "execution_success": True,
        "sandbox_rc": 0,
        "artifact_dir": str(first),
        "code_path": str(first / "code.py"),
        "summary_path": None,
    }
    assert records[1]["instance_id"] == 42
    assert records[1]["execution_success"] is False
    assert records[1]["summary_path"] == str(second / "summary.txt")


def test_load_instance_map_rejects_duplicate_trials(tmp_path):
    path = tmp_path / "instance_map.json"
    path.write_text(
        json.dumps(
            {
                "trials": [
                    {"trial": 1, "instance_id": 7},
                    {"trial": 1, "instance_id": 42},
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate trial"):
        load_instance_map(path)

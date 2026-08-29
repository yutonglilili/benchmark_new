from robolab.eval.benchmark_results import aggregate_documents, single_task_document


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

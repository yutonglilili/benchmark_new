"""Structured benchmark result construction and cross-run aggregation."""

from __future__ import annotations

from typing import Any, Iterable


def aggregate_documents(documents: list[dict[str, Any]]) -> dict[str, Any]:
    tasks: dict[str, dict[str, Any]] = {}
    models = sorted({str(document.get("model", "unknown")) for document in documents})
    for document in documents:
        for task_name, task in document.get("tasks", {}).items():
            target = tasks.setdefault(
                task_name,
                {"task_name": task_name, "trials": [], "source_run_count": 0},
            )
            target["source_run_count"] += 1
            target["trials"].extend(task.get("trials", []))

    for task in tasks.values():
        trials = task["trials"]
        count = len(trials)
        successes = sum(bool(trial.get("task_completed")) for trial in trials)
        task.update(
            trial_count=count,
            success_count=successes,
            failure_count=count - successes,
            success_rate=successes / count if count else 0.0,
            average_reward=(
                sum(float(trial.get("reward", 0.0)) for trial in trials) / count
                if count
                else 0.0
            ),
        )

    task_count = len(tasks)
    trial_count = sum(task["trial_count"] for task in tasks.values())
    success_count = sum(task["success_count"] for task in tasks.values())
    total_reward = sum(
        float(trial.get("reward", 0.0))
        for task in tasks.values()
        for trial in task["trials"]
    )
    return {
        "schema_version": 1,
        "models": models,
        "task_count": task_count,
        "trial_count": trial_count,
        "success_count": success_count,
        "failure_count": trial_count - success_count,
        "micro_trial_success_rate": (
            success_count / trial_count if trial_count else 0.0
        ),
        "macro_task_success_rate": (
            sum(task["success_rate"] for task in tasks.values()) / task_count
            if task_count
            else 0.0
        ),
        "average_reward": total_reward / trial_count if trial_count else 0.0,
        "tasks": dict(sorted(tasks.items())),
    }


def single_task_document(
    *,
    task_name: str,
    model: str,
    trials: Iterable[dict[str, Any]],
    git_commit: str,
    git_dirty: bool,
    elapsed_time_s: float,
) -> dict[str, Any]:
    trial_list = list(trials)
    result = aggregate_documents(
        [{"model": model, "tasks": {task_name: {"trials": trial_list}}}]
    )
    result.update(
        model=model,
        git_commit=git_commit,
        git_dirty=bool(git_dirty),
        elapsed_time_s=float(elapsed_time_s),
    )
    return result

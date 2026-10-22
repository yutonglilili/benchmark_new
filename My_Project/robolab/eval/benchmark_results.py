"""Structured benchmark results and architecture-isolated aggregation."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Iterable


TRIAL_DIRECTORY_PATTERN = re.compile(
    r"^trial_(?P<trial>\d+)_sandboxrc_(?P<sandbox>-?\d+)_"
    r"reward_(?P<reward>-?\d+(?:\.\d+)?)_taskcompleted_(?P<completed>[01])$"
)


def file_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_instance_map(path: str | Path) -> dict[int, int]:
    import json

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    result: dict[int, int] = {}
    for item in payload.get("trials", []):
        trial = int(item["trial"])
        instance_id = int(item["instance_id"])
        if trial in result:
            raise ValueError(f"duplicate trial in instance map: {trial}")
        result[trial] = instance_id
    return result


def parse_native_trial_artifacts(
    output_root: str | Path,
    *,
    instance_map: dict[int, int] | None = None,
) -> list[dict[str, Any]]:
    root = Path(output_root).expanduser().resolve()
    records: dict[int, dict[str, Any]] = {}
    for directory in sorted(root.rglob("trial_*_taskcompleted_*")):
        if not directory.is_dir():
            continue
        match = TRIAL_DIRECTORY_PATTERN.fullmatch(directory.name)
        if match is None:
            continue
        trial = int(match.group("trial"))
        if trial in records:
            raise ValueError(
                f"multiple native trial directories for trial {trial}: "
                f"{records[trial]['artifact_dir']} and {directory}"
            )
        sandbox_rc = int(match.group("sandbox"))
        code_path = directory / "code.py"
        summary_path = directory / "summary.txt"
        record = {
            "trial": trial,
            "instance_id": (
                None if instance_map is None else instance_map.get(trial)
            ),
            "task_completed": match.group("completed") == "1",
            "reward": float(match.group("reward")),
            "execution_success": sandbox_rc == 0,
            "sandbox_rc": sandbox_rc,
            "artifact_dir": str(directory),
            "code_path": str(code_path) if code_path.is_file() else None,
            "summary_path": str(summary_path) if summary_path.is_file() else None,
        }
        records[trial] = record
    return [records[key] for key in sorted(records)]


def _summarize_tasks(tasks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    normalized: dict[str, dict[str, Any]] = {}
    for task_name, task in sorted(tasks.items()):
        trials = list(task.get("trials", []))
        count = len(trials)
        successes = sum(bool(trial.get("task_completed")) for trial in trials)
        execution_successes = sum(
            bool(trial.get("execution_success")) for trial in trials
        )
        progress_scores = [float(trial['progress']['score']) if 'progress' in trial
                           else float(bool(trial.get('task_completed'))) for trial in trials]
        normalized[task_name] = {
            **{key: value for key, value in task.items() if key != "trials"},
            "task_name": task_name,
            "trials": trials,
            "trial_count": count,
            "success_count": successes,
            "failure_count": count - successes,
            "success_rate": successes / count if count else 0.0,
            "mean_progress_score": round(sum(progress_scores) / count, 2) if count else 0.0,
            "execution_success_count": execution_successes,
            "execution_success_rate": execution_successes / count if count else 0.0,
            "average_reward": (
                sum(float(trial.get("reward", 0.0)) for trial in trials) / count
                if count
                else 0.0
            ),
        }
    task_count = len(normalized)
    trial_count = sum(task["trial_count"] for task in normalized.values())
    success_count = sum(task["success_count"] for task in normalized.values())
    total_reward = sum(
        float(trial.get("reward", 0.0))
        for task in normalized.values()
        for trial in task["trials"]
    )
    total_progress = sum(task['mean_progress_score'] * task['trial_count'] for task in normalized.values())
    return {
        "task_count": task_count,
        "trial_count": trial_count,
        "success_count": success_count,
        "failure_count": trial_count - success_count,
        "micro_trial_success_rate": (
            success_count / trial_count if trial_count else 0.0
        ),
        "macro_task_success_rate": (
            sum(task["success_rate"] for task in normalized.values()) / task_count
            if task_count
            else 0.0
        ),
        "average_reward": total_reward / trial_count if trial_count else 0.0,
        "mean_progress_score": round(total_progress / trial_count, 2) if trial_count else 0.0,
        "tasks": normalized,
    }


def aggregate_documents(documents: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    all_models: set[str] = set()
    for document in documents:
        architecture = str(document.get("architecture") or "unknown")
        protocol = str(document.get("protocol") or "legacy")
        model = str(document.get("model", "unknown"))
        all_models.add(model)
        group = groups.setdefault(
            (architecture, protocol),
            {"models": set(), "tasks": {}},
        )
        group["models"].add(model)
        for task_name, task in document.get("tasks", {}).items():
            target = group["tasks"].setdefault(
                task_name,
                {"task_name": task_name, "trials": [], "source_run_count": 0},
            )
            target["source_run_count"] += 1
            for trial in task.get("trials", []):
                target["trials"].append(
                    {
                        **trial,
                        "architecture": architecture,
                        "protocol": protocol,
                        "task": task_name,
                        "model": str(trial.get("model", model)),
                    }
                )

    architectures: dict[str, Any] = {}
    group_summaries: list[dict[str, Any]] = []
    for (architecture, protocol), group in sorted(groups.items()):
        summary = _summarize_tasks(group["tasks"])
        summary["models"] = sorted(group["models"])
        architectures.setdefault(architecture, {"protocols": {}})["protocols"][
            protocol
        ] = summary
        group_summaries.append(summary)

    task_count = sum(group["task_count"] for group in group_summaries)
    trial_count = sum(group["trial_count"] for group in group_summaries)
    success_count = sum(group["success_count"] for group in group_summaries)
    total_reward = sum(
        group["average_reward"] * group["trial_count"] for group in group_summaries
    )
    total_progress = sum(group['mean_progress_score'] * group['trial_count'] for group in group_summaries)
    result = {
        "schema_version": 2,
        "models": sorted(all_models),
        "architecture_count": len(architectures),
        "protocol_count": len(group_summaries),
        "task_count": task_count,
        "trial_count": trial_count,
        "success_count": success_count,
        "failure_count": trial_count - success_count,
        "micro_trial_success_rate": (
            success_count / trial_count if trial_count else 0.0
        ),
        "macro_task_success_rate": (
            sum(
                task["success_rate"]
                for group in group_summaries
                for task in group["tasks"].values()
            )
            / task_count
            if task_count
            else 0.0
        ),
        "average_reward": total_reward / trial_count if trial_count else 0.0,
        "mean_progress_score": round(total_progress / trial_count, 2) if trial_count else 0.0,
        "architectures": architectures,
    }
    # A per-run document has one architecture/protocol and keeps this alias for
    # native CaP-X summary metadata without creating a cross-protocol flat view.
    if len(group_summaries) == 1:
        result["tasks"] = group_summaries[0]["tasks"]
    return result


def single_task_document(
    *,
    task_name: str,
    model: str,
    trials: Iterable[dict[str, Any]],
    git_commit: str,
    git_dirty: bool,
    elapsed_time_s: float,
    architecture: str = "capx",
    protocol: str = "cap_agent0",
    artifacts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    trial_list = list(trials)
    result = aggregate_documents(
        [
            {
                "architecture": architecture,
                "protocol": protocol,
                "model": model,
                "tasks": {task_name: {"trials": trial_list}},
            }
        ]
    )
    result.update(
        architecture=architecture,
        protocol=protocol,
        model=model,
        git_commit=git_commit,
        git_dirty=bool(git_dirty),
        elapsed_time_s=float(elapsed_time_s),
        artifacts=dict(artifacts or {}),
    )
    return result

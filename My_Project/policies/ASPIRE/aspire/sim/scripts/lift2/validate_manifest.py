#!/usr/bin/env python3
"""Validate a Lift2 task/instance manifest without starting Isaac."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml


PARTITIONS = ("development", "validation", "evaluation")


def _project_root() -> Path:
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "robolab").is_dir() and (candidate / "policies").is_dir():
            return candidate
    raise RuntimeError("Unable to locate My_Project root")


def validate_manifest(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest root must be a mapping")
    if data.get("schema_version") != 1 or data.get("suite") != "lift2":
        raise ValueError("manifest requires schema_version: 1 and suite: lift2")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("manifest tasks must be a non-empty list")

    root = _project_root()
    seen_task_ids: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            raise TypeError(f"tasks[{index}] must be a mapping")
        task_id = task.get("task_id")
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError(f"tasks[{index}].task_id must be a non-empty string")
        if task_id in seen_task_ids:
            raise ValueError(f"duplicate task_id: {task_id}")
        seen_task_ids.add(task_id)

        task_file_value = task.get("task_file")
        if not isinstance(task_file_value, str):
            raise TypeError(f"{task_id}.task_file must be a string")
        task_file = Path(task_file_value)
        resolved_task_file = task_file if task_file.is_absolute() else root / task_file
        if not resolved_task_file.is_file():
            raise FileNotFoundError(f"{task_id}.task_file does not exist: {resolved_task_file}")

        partitions = task.get("instances")
        if not isinstance(partitions, dict):
            raise TypeError(f"{task_id}.instances must be a mapping")
        unknown = set(partitions) - set(PARTITIONS)
        if unknown:
            raise ValueError(f"{task_id}.instances has unknown partitions: {sorted(unknown)}")
        all_instances: list[int] = []
        normalized_partitions: dict[str, list[int]] = {}
        for name in PARTITIONS:
            values = partitions.get(name, [])
            if not isinstance(values, list) or any(
                isinstance(item, bool) or not isinstance(item, int) for item in values
            ):
                raise TypeError(f"{task_id}.instances.{name} must be a list of integers")
            if len(values) != len(set(values)):
                raise ValueError(f"{task_id}.instances.{name} contains duplicates")
            normalized_partitions[name] = values
            all_instances.extend(values)
        if len(all_instances) != len(set(all_instances)):
            raise ValueError(f"{task_id} instance partitions must be disjoint")
        if not all_instances:
            raise ValueError(f"{task_id} must declare at least one instance")
        normalized.append(
            {
                "task_id": task_id,
                "task_file": str(resolved_task_file.resolve()),
                "instances": normalized_partitions,
            }
        )
    return {"schema_version": 1, "suite": "lift2", "tasks": normalized}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    result = validate_manifest(args.manifest.expanduser().resolve())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

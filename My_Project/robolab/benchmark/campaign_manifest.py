"""Manifest-driven configuration for ASPIRE campaigns.

This module deliberately contains no protocol orchestration.  It normalizes
the task and partition data selected by a campaign manifest so launchers and
artifact gates never need task-specific or seed-range constants.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


PARTITIONS = ("development", "validation", "evaluation")


@dataclass(frozen=True)
class CampaignTask:
    task_id: str
    task_file: Path
    scene_usd: Path | None
    seed_file: Path | None
    instances: dict[str, tuple[int, ...]]

    @property
    def development(self) -> tuple[int, ...]:
        return self.instances["development"]

    @property
    def validation(self) -> tuple[int, ...]:
        return self.instances["validation"]

    @property
    def evaluation(self) -> tuple[int, ...]:
        return self.instances["evaluation"]


@dataclass(frozen=True)
class CampaignManifest:
    path: Path
    schema_version: int
    suite: str
    tasks: tuple[CampaignTask, ...]
    execution: dict[str, Any]
    protocol: dict[str, Any]


def load_campaign_manifest(path: str | Path) -> CampaignManifest:
    """Load and validate a manifest without starting services or Isaac."""

    manifest_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("campaign manifest requires schema_version: 1")
    if payload.get("suite") != "lift2":
        raise ValueError("campaign manifest requires suite: lift2")
    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("campaign manifest tasks must be a non-empty list")

    root = manifest_path.parent.parent
    tasks: list[CampaignTask] = []
    seen_task_ids: set[str] = set()
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            raise TypeError("each campaign task must be a mapping")
        task_id = str(raw.get("task_id", "")).strip()
        if not task_id or task_id in seen_task_ids:
            raise ValueError(f"invalid or duplicate task_id: {task_id!r}")
        seen_task_ids.add(task_id)

        def resolve_optional(key: str) -> Path | None:
            value = raw.get(key)
            if value is None:
                return None
            candidate = Path(str(value))
            resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"{key} for {task_id!r}: {resolved}")
            return resolved

        task_file = resolve_optional("task_file")
        if task_file is None or not task_file.is_file():
            raise FileNotFoundError(f"task_file for {task_id!r}: {task_file}")
        raw_instances = raw.get("instances")
        if not isinstance(raw_instances, dict):
            raise ValueError(f"instances missing for task {task_id!r}")
        instances: dict[str, tuple[int, ...]] = {}
        all_ids: list[int] = []
        for partition in PARTITIONS:
            values = raw_instances.get(partition, [])
            if not isinstance(values, list) or any(
                isinstance(value, bool) or not isinstance(value, int) for value in values
            ):
                raise TypeError(f"{task_id}.{partition} must be a list of integers")
            if len(values) != len(set(values)):
                raise ValueError(f"{task_id}.{partition} contains duplicate IDs")
            instances[partition] = tuple(values)
            all_ids.extend(values)
        if len(all_ids) != len(set(all_ids)):
            raise ValueError(f"task {task_id!r} partitions must be disjoint")
        if not all_ids:
            raise ValueError(f"task {task_id!r} has no instances")
        tasks.append(
            CampaignTask(
                task_id=task_id,
                task_file=task_file,
                scene_usd=resolve_optional("scene_usd"),
                seed_file=resolve_optional("seed_file"),
                instances=instances,
            )
        )
    return CampaignManifest(
        path=manifest_path,
        schema_version=1,
        suite="lift2",
        tasks=tuple(tasks),
        execution=dict(payload.get("execution") or {}),
        protocol=dict(payload.get("protocol") or {}),
    )


__all__ = ["CampaignManifest", "CampaignTask", "PARTITIONS", "load_campaign_manifest"]

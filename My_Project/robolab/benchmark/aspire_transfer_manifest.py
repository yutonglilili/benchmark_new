"""Manifest contract for frozen ASPIRE zero-shot transfer campaigns."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import yaml

from robolab.benchmark.campaign_manifest import (
    ASPIRE_AGENT_MODEL,
    CampaignTask,
    PROJECT_ROOT,
    _validate_execution,
)
from robolab.benchmark.skill_snapshot import (
    SkillSnapshotReference,
    file_sha256,
    load_skill_snapshot_reference,
    skill_snapshot_reference_to_dict,
)


PROTOCOL_FIELDS = {"mode", "model", "max_tokens", "reasoning_effort"}
TOP_LEVEL_FIELDS = {
    "schema_version",
    "suite",
    "campaign_type",
    "source_snapshot",
    "tasks",
    "execution",
    "protocol",
}


@dataclass(frozen=True)
class TransferManifest:
    path: Path
    schema_version: int
    suite: str
    campaign_type: str
    source_snapshot: SkillSnapshotReference
    tasks: tuple[CampaignTask, ...]
    execution: dict[str, Any]
    protocol: dict[str, Any]
    experiment: dict[str, Any]


def _mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"transfer manifest {key} must be a mapping")
    return dict(value)


def _resolve_file(raw: dict[str, Any], key: str, task_id: str) -> Path:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} is required for zero-shot task {task_id!r}")
    path = Path(value).expanduser()
    path = (path if path.is_absolute() else PROJECT_ROOT / path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"{key} for {task_id!r}: {path}")
    return path


def _validate_seed_contract(
    *, task_id: str, scene_usd: Path, seed_file: Path, evaluation: tuple[int, ...]
) -> None:
    try:
        payload = json.loads(seed_file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid seed file for {task_id!r}: {exc}") from exc
    seeds = payload.get("seeds")
    if not isinstance(seeds, list):
        raise ValueError(f"seed file for {task_id!r} has no seeds list")
    seed_ids = [item.get("seed_id") for item in seeds if isinstance(item, dict)]
    if len(seed_ids) != len(seeds) or len(seed_ids) != len(set(seed_ids)):
        raise ValueError(f"seed file for {task_id!r} has invalid or duplicate seed IDs")
    missing = sorted(set(evaluation) - set(seed_ids))
    if missing:
        raise ValueError(f"zero-shot task {task_id!r} is missing evaluation seeds: {missing}")
    if payload.get("scene_sha256") != file_sha256(scene_usd):
        raise ValueError(f"zero-shot task {task_id!r} scene hash differs from seed contract")


def load_transfer_manifest(
    path: str | Path,
    *,
    source_snapshot_override: SkillSnapshotReference | None = None,
) -> TransferManifest:
    manifest_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("transfer manifest must be a mapping")
    unknown = set(payload) - TOP_LEVEL_FIELDS
    if unknown:
        raise ValueError(f"transfer manifest has unsupported fields: {sorted(unknown)}")
    if payload.get("schema_version") != 1:
        raise ValueError("transfer manifest requires schema_version: 1")
    if payload.get("suite") != "lift2":
        raise ValueError("transfer manifest requires suite: lift2")
    if payload.get("campaign_type") != "zero_shot_transfer":
        raise ValueError("transfer manifest requires campaign_type: zero_shot_transfer")

    execution = _mapping(payload, "execution")
    _validate_execution(execution)
    protocol = _mapping(payload, "protocol")
    missing_protocol = PROTOCOL_FIELDS - set(protocol)
    unknown_protocol = set(protocol) - PROTOCOL_FIELDS
    if missing_protocol:
        raise ValueError(f"transfer protocol is missing fields: {sorted(missing_protocol)}")
    if unknown_protocol:
        raise ValueError(f"transfer protocol has unsupported fields: {sorted(unknown_protocol)}")
    if protocol["mode"] != "zero_shot_transfer":
        raise ValueError("transfer protocol.mode must be zero_shot_transfer")
    if protocol["model"] != ASPIRE_AGENT_MODEL:
        raise ValueError(
            f"transfer protocol.model must be {ASPIRE_AGENT_MODEL!r}"
        )
    if protocol["reasoning_effort"] not in {
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
    }:
        raise ValueError(
            "transfer protocol.reasoning_effort is not supported by "
            f"{ASPIRE_AGENT_MODEL}"
        )
    max_tokens = protocol["max_tokens"]
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise ValueError("transfer protocol.max_tokens must be an integer >= 1")

    source_snapshot = source_snapshot_override or load_skill_snapshot_reference(
        payload.get("source_snapshot"), project_root=PROJECT_ROOT
    )
    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("transfer manifest tasks must be a non-empty list")
    tasks: list[CampaignTask] = []
    seen_task_ids: set[str] = set()
    for raw in raw_tasks:
        if not isinstance(raw, dict):
            raise TypeError("each transfer task must be a mapping")
        allowed_task_fields = {"task_id", "task_file", "scene_usd", "seed_file", "instances"}
        unknown_task_fields = set(raw) - allowed_task_fields
        if unknown_task_fields:
            raise ValueError(
                f"transfer task has unsupported fields: {sorted(unknown_task_fields)}"
            )
        task_id = str(raw.get("task_id", "")).strip()
        if not task_id or task_id in seen_task_ids:
            raise ValueError(f"invalid or duplicate transfer task_id: {task_id!r}")
        seen_task_ids.add(task_id)
        instances = raw.get("instances")
        if not isinstance(instances, dict) or set(instances) != {"evaluation"}:
            raise ValueError(
                f"zero-shot task {task_id!r} must declare only instances.evaluation"
            )
        values = instances["evaluation"]
        if (
            not isinstance(values, list)
            or not values
            or any(isinstance(item, bool) or not isinstance(item, int) for item in values)
            or len(values) != len(set(values))
        ):
            raise ValueError(
                f"zero-shot task {task_id!r} evaluation IDs must be non-empty unique integers"
            )
        task_file = _resolve_file(raw, "task_file", task_id)
        scene_usd = _resolve_file(raw, "scene_usd", task_id)
        seed_file = _resolve_file(raw, "seed_file", task_id)
        evaluation = tuple(values)
        _validate_seed_contract(
            task_id=task_id,
            scene_usd=scene_usd,
            seed_file=seed_file,
            evaluation=evaluation,
        )
        tasks.append(
            CampaignTask(
                task_id=task_id,
                task_file=task_file,
                scene_usd=scene_usd,
                seed_file=seed_file,
                instances={
                    "development": (),
                    "validation": (),
                    "evaluation": evaluation,
                },
            )
        )
    return TransferManifest(
        path=manifest_path,
        schema_version=1,
        suite="lift2",
        campaign_type="zero_shot_transfer",
        source_snapshot=source_snapshot,
        tasks=tuple(tasks),
        execution=execution,
        protocol=protocol,
        experiment={},
    )


def transfer_manifest_to_dict(manifest: TransferManifest) -> dict[str, Any]:
    return {
        "schema_version": manifest.schema_version,
        "suite": manifest.suite,
        "campaign_type": manifest.campaign_type,
        "source_snapshot": skill_snapshot_reference_to_dict(manifest.source_snapshot),
        "tasks": [
            {
                "task_id": task.task_id,
                "task_file": str(task.task_file),
                "scene_usd": str(task.scene_usd),
                "seed_file": str(task.seed_file),
                "instances": {"evaluation": list(task.evaluation)},
            }
            for task in manifest.tasks
        ],
        "execution": manifest.execution,
        "protocol": manifest.protocol,
    }


__all__ = ["TransferManifest", "load_transfer_manifest", "transfer_manifest_to_dict"]

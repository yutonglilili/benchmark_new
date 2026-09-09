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

from robolab.benchmark.skill_snapshot import (
    SkillSnapshotReference,
    load_skill_snapshot_reference,
    skill_snapshot_reference_to_dict,
)


PARTITIONS = ("development", "validation", "evaluation")
ASPIRE_AGENT_MODEL = "gpt-5.5"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXECUTION_FIELDS = {
    "gpu_ids",
    "isaac_processes",
    "envs_per_process",
    "max_parallel_jobs",
    "timeout_seconds",
    "retries",
}
PROTOCOL_FIELDS = {
    "fix_loop",
    "evolutionary_search",
    "model",
    "max_tokens",
    "reasoning_effort",
    # Optional per-role limits.  ``max_tokens`` remains the compatibility
    # fallback for older manifests and transfer fixtures.
    "agent_budgets",
    "agent_timeouts",
    "instruction_type",
}
REQUIRED_PROTOCOL_FIELDS = {
    "fix_loop",
    "evolutionary_search",
    "model",
    "max_tokens",
    "reasoning_effort",
}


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
    experiment: dict[str, Any]
    initial_skill_snapshot: SkillSnapshotReference | None = None


def _require_mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"campaign manifest {key} must be a mapping")
    return dict(value)


def _require_int(
    mapping: dict[str, Any], key: str, *, minimum: int, section: str
) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{section}.{key} must be an integer >= {minimum}")
    return value


def _validate_execution(execution: dict[str, Any]) -> None:
    missing = EXECUTION_FIELDS - set(execution)
    if missing:
        raise ValueError(f"execution is missing required fields: {sorted(missing)}")
    gpu_ids = execution["gpu_ids"]
    if (
        not isinstance(gpu_ids, list)
        or not gpu_ids
        or any(isinstance(item, bool) or not isinstance(item, int) or item < 0 for item in gpu_ids)
        or len(gpu_ids) != len(set(gpu_ids))
    ):
        raise ValueError("execution.gpu_ids must be a non-empty list of unique non-negative integers")
    for key in ("isaac_processes", "envs_per_process", "max_parallel_jobs", "timeout_seconds"):
        _require_int(execution, key, minimum=1, section="execution")
    _require_int(execution, "retries", minimum=0, section="execution")
    if len(gpu_ids) != 1:
        raise ValueError("current Lift2 controller requires exactly one execution GPU")
    for key in ("isaac_processes", "envs_per_process", "max_parallel_jobs"):
        if execution[key] != 1:
            raise ValueError(f"current Lift2 controller requires execution.{key}: 1")


def _validate_protocol(protocol: dict[str, Any], experiment: dict[str, Any]) -> None:
    missing = REQUIRED_PROTOCOL_FIELDS - set(protocol)
    if missing:
        raise ValueError(f"protocol is missing required fields: {sorted(missing)}")
    unknown = set(protocol) - PROTOCOL_FIELDS
    if unknown:
        raise ValueError(f"protocol has unsupported fields: {sorted(unknown)}")
    if protocol["fix_loop"] is not True:
        raise ValueError("protocol.fix_loop must be true")
    if not isinstance(protocol["evolutionary_search"], bool):
        raise TypeError("protocol.evolutionary_search must be a boolean")
    for key in ("model", "reasoning_effort"):
        if not isinstance(protocol[key], str) or not protocol[key].strip():
            raise ValueError(f"protocol.{key} must be a non-empty string")
    if protocol["model"] != ASPIRE_AGENT_MODEL:
        raise ValueError(
            f"protocol.model must be {ASPIRE_AGENT_MODEL!r} for this experiment"
        )
    if protocol["reasoning_effort"] not in {
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
    }:
        raise ValueError(
            f"protocol.reasoning_effort is not supported by {ASPIRE_AGENT_MODEL}"
        )
    _require_int(protocol, "max_tokens", minimum=1, section="protocol")
    for field in ("agent_budgets", "agent_timeouts"):
        value = protocol.get(field)
        if value is None:
            continue
        if not isinstance(value, dict):
            raise TypeError(f"protocol.{field} must be a mapping")
        for role, budget in value.items():
            if not isinstance(role, str) or not role.strip():
                raise ValueError(f"protocol.{field} keys must be non-empty role names")
            if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
                raise ValueError(f"protocol.{field}.{role} must be an integer >= 1")
    instruction_type = protocol.get("instruction_type", "default")
    if not isinstance(instruction_type, str) or not instruction_type.strip():
        raise ValueError("protocol.instruction_type must be a non-empty string")
    _require_int(
        experiment, "fix_attempts_per_seed", minimum=1, section="experiment"
    )

    if protocol["evolutionary_search"]:
        if _require_int(experiment, "candidates", minimum=1, section="experiment") != 8:
            raise ValueError("experiment.candidates must be 8 for ASPIRE EvoSearch")
        smoke_run = experiment.get("smoke_run", False)
        if not isinstance(smoke_run, bool):
            raise TypeError("experiment.smoke_run must be a boolean")
        max_iterations = _require_int(
            experiment, "max_iterations", minimum=1, section="experiment"
        )
        expected_iterations = 1 if smoke_run else 5
        if max_iterations != expected_iterations:
            raise ValueError(
                f"experiment.max_iterations must be {expected_iterations} for "
                f"{'an EvoSearch smoke run' if smoke_run else 'ASPIRE EvoSearch'}"
            )
        threshold = experiment.get("success_threshold")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 < threshold <= 1:
            raise ValueError("experiment.success_threshold must be a number in (0, 1]")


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

    execution = _require_mapping(payload, "execution")
    protocol = _require_mapping(payload, "protocol")
    raw_experiment = payload.get("experiment")
    if raw_experiment is not None and not isinstance(raw_experiment, dict):
        raise TypeError("campaign manifest experiment must be a mapping")
    experiment = dict(raw_experiment or {})
    _validate_execution(execution)
    _validate_protocol(protocol, experiment)

    initial_skill_snapshot = None
    if payload.get("initial_skill_snapshot") is not None:
        initial_skill_snapshot = load_skill_snapshot_reference(
            payload["initial_skill_snapshot"], project_root=PROJECT_ROOT
        )

    root = PROJECT_ROOT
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
        unknown_partitions = set(raw_instances) - set(PARTITIONS)
        if unknown_partitions:
            raise ValueError(
                f"task {task_id!r} has unknown partitions: {sorted(unknown_partitions)}"
            )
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
            if not values:
                raise ValueError(f"{task_id}.{partition} must not be empty")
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
        execution=execution,
        protocol=protocol,
        experiment=experiment,
        initial_skill_snapshot=initial_skill_snapshot,
    )


def campaign_manifest_to_dict(manifest: CampaignManifest) -> dict[str, Any]:
    """Return a JSON-compatible normalized representation."""
    return {
        "schema_version": manifest.schema_version,
        "suite": manifest.suite,
        "tasks": [
            {
                "task_id": task.task_id,
                "task_file": str(task.task_file),
                "scene_usd": str(task.scene_usd) if task.scene_usd else None,
                "seed_file": str(task.seed_file) if task.seed_file else None,
                "instances": {
                    partition: list(task.instances[partition])
                    for partition in PARTITIONS
                },
            }
            for task in manifest.tasks
        ],
        "execution": manifest.execution,
        "protocol": manifest.protocol,
        "experiment": manifest.experiment,
        "initial_skill_snapshot": (
            skill_snapshot_reference_to_dict(manifest.initial_skill_snapshot)
            if manifest.initial_skill_snapshot is not None
            else None
        ),
    }


__all__ = [
    "ASPIRE_AGENT_MODEL",
    "CampaignManifest",
    "CampaignTask",
    "PARTITIONS",
    "campaign_manifest_to_dict",
    "load_campaign_manifest",
]

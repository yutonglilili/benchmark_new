"""Manifest-driven configuration for ASPIRE campaigns.

This module deliberately contains no protocol orchestration.  It normalizes
the task and partition data selected by a campaign manifest so launchers and
artifact gates never need task-specific or seed-range constants.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import re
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
    "model_routes",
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
SCHEDULER_FIELDS = {
    "backend",
    "agent_workers",
    "queue_path",
    "poll_interval_seconds",
    "lease_seconds",
    "skill_sharing",
    # Optional stable namespace/ownership labels.  When omitted, controllers
    # derive deterministic values from the manifest and campaign root.
    "campaign_id",
    "queue_namespace",
    "wave_id",
    "controller_id",
    "worker_pool_id",
    "strategy",
    "category_order",
    "max_queue_depth",
    "submit_timeout_seconds",
}
DEFAULT_SCHEDULER = {
    "backend": "local",
    "agent_workers": 1,
    "poll_interval_seconds": 0.25,
    "lease_seconds": 300,
    "skill_sharing": "sequential",
    "queue_path": None,
}


@dataclass(frozen=True)
class CampaignTask:
    task_id: str
    task_file: Path
    scene_usd: Path | None
    seed_file: Path | None
    instances: dict[str, tuple[int, ...]]
    category: str | None = None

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
    scheduler: dict[str, Any]
    initial_skill_snapshot: SkillSnapshotReference | None = None


def _require_mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"campaign manifest {key} must be a mapping")
    return dict(value)


def _absolute_lexical(value: str | Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else Path.cwd() / path


def _contains_symlink(path: str | Path) -> bool:
    current = _absolute_lexical(path)
    while True:
        if current.is_symlink():
            return True
        if current.parent == current:
            return False
        current = current.parent


def _require_int(
    mapping: dict[str, Any], key: str, *, minimum: int, section: str
) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{section}.{key} must be an integer >= {minimum}")
    return value


def _validate_execution(
    execution: dict[str, Any], *, agent_workers: int = 1
) -> None:
    missing = EXECUTION_FIELDS - set(execution)
    if missing:
        raise ValueError(f"execution is missing required fields: {sorted(missing)}")
    if "cuda_mps" in execution and not isinstance(execution["cuda_mps"], bool):
        raise ValueError("execution.cuda_mps must be a boolean")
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
    if "seed_timeout_seconds" in execution:
        _require_int(execution, "seed_timeout_seconds", minimum=1, section="execution")
    _require_int(execution, "retries", minimum=0, section="execution")
    if "tasks_per_gpu" in execution:
        _require_int(execution, "tasks_per_gpu", minimum=1, section="execution")
        if execution["tasks_per_gpu"] > 1 and (not execution.get("cuda_mps") or
                execution["tasks_per_gpu"] * execution["isaac_processes"] > 8):
            raise ValueError("shared GPUs require MPS and at most eight Isaac workers per GPU")
    # A parallel parent may expose several execution GPUs and assign one GPU
    # to each child task.  Each child still receives exactly one visible GPU.
    # Lift2's generated-code Tool API is scalar, so vectorized environments
    # remain deliberately disabled; concurrency is provided by independent
    # single-env Isaac processes instead.
    if execution["envs_per_process"] != 1:
        raise ValueError(
            "current Lift2 Tool runtime requires execution.envs_per_process: 1"
        )
    if execution["max_parallel_jobs"] < agent_workers:
        raise ValueError(
            "execution.max_parallel_jobs must be >= scheduler.agent_workers"
        )


def _validate_scheduler(
    raw_scheduler: Any,
) -> dict[str, Any]:
    """Normalize scheduler settings and enforce isolation-sensitive defaults.

    Scheduler state is intentionally returned as a new dictionary for every
    manifest load.  This prevents one task/controller from mutating another
    task's scheduling policy through a shared default object.
    """

    if raw_scheduler is None:
        return dict(DEFAULT_SCHEDULER)
    if not isinstance(raw_scheduler, dict):
        raise TypeError("campaign manifest scheduler must be a mapping")
    unknown = set(raw_scheduler) - SCHEDULER_FIELDS
    if unknown:
        raise ValueError(f"scheduler has unsupported fields: {sorted(unknown)}")

    scheduler = dict(DEFAULT_SCHEDULER)

    backend = raw_scheduler.get("backend", scheduler["backend"])
    if backend not in {"local", "sqlite"}:
        raise ValueError("scheduler.backend must be 'local' or 'sqlite'")
    scheduler["backend"] = backend

    agent_workers = raw_scheduler.get("agent_workers", scheduler["agent_workers"])
    if (
        isinstance(agent_workers, bool)
        or not isinstance(agent_workers, int)
        or agent_workers < 1
    ):
        raise ValueError("scheduler.agent_workers must be an integer >= 1")
    scheduler["agent_workers"] = agent_workers

    poll_interval = raw_scheduler.get(
        "poll_interval_seconds", scheduler["poll_interval_seconds"]
    )
    if (
        isinstance(poll_interval, bool)
        or not isinstance(poll_interval, (int, float))
        or not math.isfinite(float(poll_interval))
        or poll_interval <= 0
    ):
        raise ValueError("scheduler.poll_interval_seconds must be a positive number")
    scheduler["poll_interval_seconds"] = float(poll_interval)

    lease_seconds = raw_scheduler.get("lease_seconds", scheduler["lease_seconds"])
    if (
        isinstance(lease_seconds, bool)
        or not isinstance(lease_seconds, int)
        or lease_seconds < 1
    ):
        raise ValueError("scheduler.lease_seconds must be an integer >= 1")
    scheduler["lease_seconds"] = lease_seconds

    skill_sharing = raw_scheduler.get(
        "skill_sharing", scheduler["skill_sharing"]
    )
    if skill_sharing not in {"sequential", "isolated"}:
        raise ValueError(
            "scheduler.skill_sharing must be 'sequential' or 'isolated'"
        )
    scheduler["skill_sharing"] = skill_sharing

    for field in (
        "campaign_id",
        "queue_namespace",
        "wave_id",
        "controller_id",
        "worker_pool_id",
    ):
        if field not in raw_scheduler or raw_scheduler[field] is None:
            continue
        value = raw_scheduler[field]
        if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", value
        ):
            raise ValueError(
                f"scheduler.{field} must be a short non-empty identifier"
            )
        scheduler[field] = value

    if "strategy" in raw_scheduler:
        strategy = raw_scheduler["strategy"]
        if strategy not in {"fifo", "one_per_category"}:
            raise ValueError(
                "scheduler.strategy must be 'fifo' or 'one_per_category'"
            )
        scheduler["strategy"] = strategy
    if "category_order" in raw_scheduler:
        order = raw_scheduler["category_order"]
        if (
            not isinstance(order, list)
            or not order
            or any(
                not isinstance(item, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", item)
                for item in order
            )
            or len(order) != len(set(order))
        ):
            raise ValueError(
                "scheduler.category_order must be a unique list of identifiers"
            )
        scheduler["category_order"] = list(order)
    if "max_queue_depth" in raw_scheduler:
        depth = raw_scheduler["max_queue_depth"]
        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1:
            raise ValueError("scheduler.max_queue_depth must be an integer >= 1")
        scheduler["max_queue_depth"] = depth
    if "submit_timeout_seconds" in raw_scheduler:
        timeout = raw_scheduler["submit_timeout_seconds"]
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(float(timeout))
            or timeout <= 0
        ):
            raise ValueError(
                "scheduler.submit_timeout_seconds must be a positive number"
            )
        scheduler["submit_timeout_seconds"] = float(timeout)

    queue_path = raw_scheduler.get("queue_path")
    if queue_path is not None:
        if not isinstance(queue_path, str) or not queue_path.strip():
            raise ValueError("scheduler.queue_path must be a non-empty string")
        if "\x00" in queue_path:
            raise ValueError("scheduler.queue_path must not contain NUL bytes")
        candidate = _absolute_lexical(
            queue_path if Path(queue_path).is_absolute() else PROJECT_ROOT / queue_path
        )
        if _contains_symlink(candidate):
            raise ValueError("scheduler.queue_path must not contain symlinks")
        resolved = candidate.resolve()
        try:
            resolved.relative_to(PROJECT_ROOT)
        except ValueError as exc:
            raise ValueError(
                "scheduler.queue_path must be inside the project root"
            ) from exc
        if resolved.exists() and not resolved.is_file():
            raise ValueError(f"scheduler.queue_path must identify a file: {resolved}")
        scheduler["queue_path"] = str(resolved)
    elif backend == "sqlite":
        raise ValueError(
            "scheduler.queue_path is required when scheduler.backend is 'sqlite'"
        )
    else:
        scheduler["queue_path"] = None

    if backend == "local" and scheduler["queue_path"] is not None:
        raise ValueError(
            "scheduler.queue_path is only supported when scheduler.backend is 'sqlite'"
        )
    if (backend == "sqlite" or agent_workers > 1) and skill_sharing != "isolated":
        raise ValueError(
            "scheduler.skill_sharing must be 'isolated' for queued or parallel agents"
        )
    return scheduler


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
    model_routes = protocol.get("model_routes")
    if model_routes is not None:
        if not isinstance(model_routes, list) or not model_routes:
            raise ValueError("protocol.model_routes must be a non-empty list")
        seen_base_urls: set[str] = set()
        for index, route in enumerate(model_routes):
            if not isinstance(route, dict) or set(route) != {"base_url", "model"}:
                raise ValueError(
                    f"protocol.model_routes[{index}] must contain only base_url and model"
                )
            base_url = route["base_url"]
            route_model = route["model"]
            if (
                not isinstance(base_url, str)
                or not re.fullmatch(r"https?://[^\s]+", base_url)
                or not isinstance(route_model, str)
                or not route_model.strip()
            ):
                raise ValueError(
                    f"protocol.model_routes[{index}] requires a valid HTTP base_url and model"
                )
            if base_url in seen_base_urls:
                raise ValueError("protocol.model_routes base_url values must be unique")
            seen_base_urls.add(base_url)
        if protocol["model"] != model_routes[0]["model"]:
            raise ValueError(
                "protocol.model must match protocol.model_routes[0].model"
            )
    if protocol["reasoning_effort"] not in {
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
    }:
        raise ValueError(
            "protocol.reasoning_effort must be one of: none, low, medium, high, xhigh"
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
    fix_strategy = experiment.get("fix_strategy", "per_seed")
    if fix_strategy not in ("per_seed", "shared_batch"):
        raise ValueError("experiment.fix_strategy must be per_seed or shared_batch")
    if fix_strategy == "shared_batch":
        rounds = experiment.setdefault("fix_rounds", 3)
        if type(rounds) is not int or not 1 <= rounds <= 3:
            raise ValueError("experiment.fix_rounds must be an integer in 1..3")
    elif "fix_rounds" in experiment:
        raise ValueError("experiment.fix_rounds requires fix_strategy=shared_batch")
    if fix_strategy == "per_seed" or "fix_attempts_per_seed" in experiment:
        _require_int(experiment, "fix_attempts_per_seed", minimum=1, section="experiment")

    if protocol["evolutionary_search"]:
        if _require_int(experiment, "candidates", minimum=1, section="experiment") != 8:
            raise ValueError("experiment.candidates must be 8 for ASPIRE EvoSearch")
        smoke_run = experiment.get("smoke_run", False)
        if not isinstance(smoke_run, bool):
            raise TypeError("experiment.smoke_run must be a boolean")
        _require_int(
            experiment, "max_iterations", minimum=1, section="experiment"
        )
        threshold = experiment.get("success_threshold")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 < threshold <= 1:
            raise ValueError("experiment.success_threshold must be a number in (0, 1]")
        run_exact_iterations = experiment.get("run_exact_iterations", False)
        if not isinstance(run_exact_iterations, bool):
            raise TypeError("experiment.run_exact_iterations must be a boolean")


def load_campaign_manifest(path: str | Path) -> CampaignManifest:
    """Load and validate a manifest without starting services or Isaac."""

    raw_manifest_path = _absolute_lexical(path)
    if _contains_symlink(raw_manifest_path):
        raise ValueError("campaign manifest path must not contain symlinks")
    manifest_path = raw_manifest_path.resolve()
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
    scheduler = _validate_scheduler(
        payload.get("scheduler"),
    )
    _validate_execution(execution, agent_workers=scheduler["agent_workers"])
    # Check execution capacity first so an undersized manifest reports the
    # actionable capacity error even when it also omitted the parallel queue
    # backend.  This ordering preserves compatibility with existing manifests
    # while still enforcing the backend contract for valid capacities.
    if scheduler["agent_workers"] > 1 and scheduler["backend"] != "sqlite":
        raise ValueError(
            "scheduler.backend must be 'sqlite' when scheduler.agent_workers > 1"
        )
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
        if (
            not task_id
            or task_id in {".", ".."}
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", task_id)
            or task_id in seen_task_ids
        ):
            raise ValueError(f"invalid or duplicate task_id: {task_id!r}")
        seen_task_ids.add(task_id)

        def resolve_optional(key: str) -> Path | None:
            value = raw.get(key)
            if value is None:
                return None
            candidate = _absolute_lexical(
                str(value) if Path(str(value)).is_absolute() else root / str(value)
            )
            if _contains_symlink(candidate):
                raise ValueError(f"{key} for {task_id!r} must not contain symlinks")
            resolved = candidate.resolve()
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
        category = raw.get("category")
        if category is not None and (
            not isinstance(category, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", category)
        ):
            raise ValueError(f"category for {task_id!r} must be a short identifier")
        tasks.append(
            CampaignTask(
                task_id=task_id,
                task_file=task_file,
                scene_usd=resolve_optional("scene_usd"),
                seed_file=resolve_optional("seed_file"),
                instances=instances,
                category=category,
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
        scheduler=scheduler,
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
                "category": task.category,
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
        "scheduler": dict(manifest.scheduler),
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

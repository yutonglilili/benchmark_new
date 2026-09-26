"""Validated manifest for wave-wise parallel ASPIRE skill evolution."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import yaml

from robolab.benchmark.campaign_manifest import PROJECT_ROOT


TOP_LEVEL_FIELDS = {
    "schema_version", "suite", "experiment_type", "stage", "task_count",
    "wave_size", "seed_protocol", "execution", "agent", "evolution",
    "skill_library", "scheduler", "outputs", "waves",
}
TASK_FIELDS = {"task_id", "task_file", "scene_usd", "seed_file", "instances"}
PARTITIONS = ("development", "validation", "evaluation")


@dataclass(frozen=True)
class AspireWave:
    wave_id: str
    skill_family: str
    input_skill_snapshot: str
    output_skill_snapshot: str
    tasks: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class AspireWaveManifest:
    path: Path
    payload: dict[str, Any]
    waves: tuple[AspireWave, ...]

    @property
    def tasks(self) -> tuple[dict[str, Any], ...]:
        return tuple(task for wave in self.waves for task in wave.tasks)


def _mapping(payload: dict[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"wave manifest {key} must be a mapping")
    return dict(value)


def _positive_int(mapping: dict[str, Any], key: str, *, minimum: int = 1) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{key} must be an integer >= {minimum}")
    return value


def _path(value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty path")
    candidate = Path(value).expanduser()
    resolved = (candidate if candidate.is_absolute() else PROJECT_ROOT / candidate).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"{label} does not exist: {resolved}")
    return resolved


def load_wave_manifest(path: str | Path) -> AspireWaveManifest:
    manifest_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("ASPIRE wave manifest must be a mapping")
    unknown = set(payload) - TOP_LEVEL_FIELDS
    missing = TOP_LEVEL_FIELDS - set(payload)
    if unknown or missing:
        raise ValueError(
            f"wave manifest fields differ: missing={sorted(missing)}, unknown={sorted(unknown)}"
        )
    if payload["schema_version"] != 1 or payload["suite"] != "lift2":
        raise ValueError("wave manifest requires schema_version: 1 and suite: lift2")
    if payload["experiment_type"] != "aspire_single_skill_wave_evolution":
        raise ValueError("invalid wave experiment_type")

    wave_size = _positive_int(payload, "wave_size")
    task_count = _positive_int(payload, "task_count")
    execution = _mapping(payload, "execution")
    if _positive_int(execution, "tasks_per_wave") != wave_size:
        raise ValueError("execution.tasks_per_wave must equal wave_size")
    if _positive_int(execution, "tasks_parallel") != wave_size:
        raise ValueError("execution.tasks_parallel must equal wave_size")
    if "cuda_mps" in execution and not isinstance(execution["cuda_mps"], bool):
        raise ValueError("execution.cuda_mps must be a boolean")
    gpu_ids = execution.get("gpu_ids")
    slots = execution.get("tasks_per_gpu", 1)
    if type(slots) is not int or slots < 1:
        raise ValueError("execution.tasks_per_gpu must be a positive integer")
    if not isinstance(gpu_ids, list) or not gpu_ids or len(gpu_ids) * slots < wave_size:
        raise ValueError("execution.gpu_ids/tasks_per_gpu do not provide enough task slots")
    if slots > 1 and (not execution.get("cuda_mps") or
                      slots * execution.get("isaac_processes_per_task", 0) > 8):
        raise ValueError("shared GPUs require MPS and at most eight Isaac workers per GPU")
    if any(isinstance(gpu, bool) or not isinstance(gpu, int) or gpu < 0 for gpu in gpu_ids):
        raise ValueError("execution.gpu_ids must contain non-negative integers")
    if len(gpu_ids) != len(set(gpu_ids)):
        raise ValueError("execution.gpu_ids must be unique")
    for key in (
        "isaac_processes_per_task", "envs_per_process", "seed_timeout_seconds",
        "task_timeout_seconds",
    ):
        _positive_int(execution, key)
    if execution["envs_per_process"] != 1:
        raise ValueError("Lift2 wave execution requires envs_per_process: 1")
    _positive_int(execution, "retries", minimum=0)

    evolution = _mapping(payload, "evolution")
    if evolution.get("fix_loop") is not True:
        raise ValueError("ASPIRE wave evaluation requires fix_loop: true")
    if evolution.get("fix_mode") not in {"failed_seed_repair", "shared_batch"}:
        raise ValueError("ASPIRE wave evaluation requires a supported fix_mode")
    if evolution.get("fix_mode") == "shared_batch":
        if not 1 <= _positive_int(evolution, "fix_rounds") <= 3:
            raise ValueError("shared Fix requires 1..3 task-level rounds")
    if evolution.get("evolutionary_search") is not True:
        raise ValueError("ASPIRE wave evaluation requires evolutionary_search: true")
    if evolution.get("run_exact_iterations") is not True:
        raise ValueError("ASPIRE wave evaluation requires run_exact_iterations: true")
    if _positive_int(evolution, "candidates") != 8:
        raise ValueError("ASPIRE EvoSearch requires exactly 8 candidates")
    _positive_int(evolution, "fix_attempts_per_seed")
    _positive_int(evolution, "max_iterations")

    selected = _mapping(_mapping(payload, "seed_protocol"), "selected_instances")
    if set(selected) != set(PARTITIONS):
        raise ValueError("seed_protocol.selected_instances must define all three partitions")
    for partition in PARTITIONS:
        ids = selected[partition]
        if not isinstance(ids, list) or not ids or any(
            isinstance(item, bool) or not isinstance(item, int) or item < 1 for item in ids
        ):
            raise ValueError(f"selected {partition} instances must be positive integers")
    flattened_selected = [item for partition in PARTITIONS for item in selected[partition]]
    if len(flattened_selected) != len(set(flattened_selected)):
        raise ValueError("selected seed partitions must be disjoint")

    raw_waves = payload.get("waves")
    if not isinstance(raw_waves, list) or not raw_waves:
        raise ValueError("waves must be a non-empty list")
    waves: list[AspireWave] = []
    task_ids: list[str] = []
    expected_input = "repository_seed"
    for index, raw_wave in enumerate(raw_waves, start=1):
        if not isinstance(raw_wave, dict):
            raise TypeError(f"wave {index} must be a mapping")
        required = {
            "wave_id", "skill_family", "input_skill_snapshot",
            "output_skill_snapshot", "tasks",
        }
        if set(raw_wave) != required:
            raise ValueError(f"wave {index} fields must be exactly {sorted(required)}")
        wave_id = raw_wave["wave_id"]
        family = raw_wave["skill_family"]
        if not isinstance(wave_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", wave_id
        ):
            raise ValueError(f"wave {index} has invalid wave_id")
        if not isinstance(family, str) or not family:
            raise ValueError(f"wave {wave_id} has invalid skill_family")
        if raw_wave["input_skill_snapshot"] != expected_input:
            raise ValueError(
                f"wave {wave_id} must consume {expected_input!r}, got "
                f"{raw_wave['input_skill_snapshot']!r}"
            )
        output_name = raw_wave["output_skill_snapshot"]
        if not isinstance(output_name, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", output_name
        ):
            raise ValueError(f"wave {wave_id} has invalid output_skill_snapshot")
        expected_input = output_name
        raw_tasks = raw_wave["tasks"]
        if not isinstance(raw_tasks, list) or not 1 <= len(raw_tasks) <= wave_size:
            raise ValueError(f"wave {wave_id} must contain 1..{wave_size} tasks")
        tasks: list[dict[str, Any]] = []
        for raw_task in raw_tasks:
            if not isinstance(raw_task, dict) or set(raw_task) != TASK_FIELDS:
                raise ValueError(f"wave {wave_id} has an invalid task mapping")
            task = dict(raw_task)
            task_id = task.get("task_id")
            if not isinstance(task_id, str) or not task_id:
                raise ValueError(f"wave {wave_id} has an invalid task_id")
            task["task_file"] = str(_path(task["task_file"], f"{task_id}.task_file"))
            task["scene_usd"] = str(_path(task["scene_usd"], f"{task_id}.scene_usd"))
            task["seed_file"] = str(_path(task["seed_file"], f"{task_id}.seed_file"))
            if task.get("instances") != selected:
                raise ValueError(f"{task_id}.instances must equal selected_instances")
            task["category"] = family
            tasks.append(task)
            task_ids.append(task_id)
        waves.append(
            AspireWave(
                wave_id=wave_id,
                skill_family=family,
                input_skill_snapshot=raw_wave["input_skill_snapshot"],
                output_skill_snapshot=output_name,
                tasks=tuple(tasks),
            )
        )
    if len(task_ids) != task_count or len(task_ids) != len(set(task_ids)):
        raise ValueError("task_count or task ID uniqueness does not match the wave inventory")

    scheduler = _mapping(payload, "scheduler")
    if _positive_int(scheduler, "agent_workers_per_wave") != wave_size:
        raise ValueError("scheduler.agent_workers_per_wave must equal wave_size")
    skill_library = _mapping(payload, "skill_library")
    expected_library = {
        "mode": "cumulative_between_waves",
        "initial_snapshot": "repository_seed",
        "wave_barrier": "strict",
        "within_wave_visibility": "prior_wave_snapshot_only",
        "merge_after_wave": "campaign_long_skill_curator",
        "conflict_policy": "promotion_review_required",
        "snapshot_after_each_wave": True,
        "final_snapshot_frozen": True,
    }
    rolling_library = {
        "mode": "cumulative_on_task_completion", "initial_snapshot": "repository_seed",
        "update_trigger": "task_complete", "running_task_visibility": "frozen_at_start",
        "merge": "campaign_long_skill_curator", "conflict_policy": "promotion_review_required",
        "snapshot_after_each_task": True, "final_snapshot_frozen": True,
    }
    if skill_library not in (expected_library, rolling_library):
        raise ValueError("skill_library does not match a supported scheduling protocol")
    return AspireWaveManifest(path=manifest_path, payload=payload, waves=tuple(waves))


__all__ = ["AspireWave", "AspireWaveManifest", "load_wave_manifest"]

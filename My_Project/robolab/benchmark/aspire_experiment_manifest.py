"""Three-batch manifest for the Lift2 ASPIRE skill-evolution experiment."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from robolab.benchmark.aspire_transfer_manifest import (
    TransferManifest,
    load_transfer_manifest,
)
from robolab.benchmark.campaign_manifest import (
    CampaignManifest,
    PROJECT_ROOT,
    load_campaign_manifest,
)
from robolab.benchmark.skill_snapshot import SkillSnapshotReference


BATCH_ORDER = ("single_skill", "multi_skill", "zero_shot")
TOP_LEVEL_FIELDS = {"schema_version", "suite", "experiment_type", "batches"}


@dataclass(frozen=True)
class AspireExperimentManifest:
    path: Path
    single_skill_path: Path
    multi_skill_path: Path
    zero_shot_path: Path
    single_skill: CampaignManifest
    multi_skill: CampaignManifest
    zero_shot: TransferManifest

    @property
    def tasks(self):
        return (
            *self.single_skill.tasks,
            *self.multi_skill.tasks,
            *self.zero_shot.tasks,
        )

    @property
    def execution(self) -> dict[str, Any]:
        return self.single_skill.execution

    @property
    def protocol(self) -> dict[str, Any]:
        return self.single_skill.protocol


def _resolve_manifest(value: Any, batch: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"batches.{batch} must be a manifest path")
    candidate = Path(value).expanduser()
    path = (candidate if candidate.is_absolute() else PROJECT_ROOT / candidate).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"manifest for batch {batch!r}: {path}")
    return path


def load_experiment_manifest(path: str | Path) -> AspireExperimentManifest:
    manifest_path = Path(path).expanduser().resolve()
    payload = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("ASPIRE experiment manifest must be a mapping")
    unknown = set(payload) - TOP_LEVEL_FIELDS
    if unknown:
        raise ValueError(f"experiment manifest has unsupported fields: {sorted(unknown)}")
    if payload.get("schema_version") != 1:
        raise ValueError("experiment manifest requires schema_version: 1")
    if payload.get("suite") != "lift2":
        raise ValueError("experiment manifest requires suite: lift2")
    if payload.get("experiment_type") != "aspire_skill_evolution":
        raise ValueError("experiment_type must be aspire_skill_evolution")
    batches = payload.get("batches")
    if not isinstance(batches, dict) or set(batches) != set(BATCH_ORDER):
        raise ValueError(
            "experiment batches must be exactly single_skill, multi_skill, and zero_shot"
        )
    paths = {name: _resolve_manifest(batches[name], name) for name in BATCH_ORDER}
    single_skill = load_campaign_manifest(paths["single_skill"])
    multi_skill = load_campaign_manifest(paths["multi_skill"])
    if single_skill.initial_skill_snapshot is not None:
        raise ValueError("single_skill template must start from the repository seed")
    if multi_skill.initial_skill_snapshot is not None:
        raise ValueError(
            "multi_skill template source is injected from the single_skill output"
        )

    zero_payload = yaml.safe_load(paths["zero_shot"].read_text(encoding="utf-8"))
    if not isinstance(zero_payload, dict) or zero_payload.get("source_snapshot") != "previous_batch":
        raise ValueError("zero_shot template source_snapshot must be previous_batch")
    deferred_snapshot = SkillSnapshotReference(
        path=PROJECT_ROOT,
        snapshot_id="previous_batch",
        snapshot_manifest_sha256="deferred",
        content_tree_sha256="deferred",
    )
    zero_shot = load_transfer_manifest(
        paths["zero_shot"], source_snapshot_override=deferred_snapshot
    )
    if not (
        single_skill.execution == multi_skill.execution == zero_shot.execution
    ):
        raise ValueError("all three batches must use the same execution configuration")
    task_ids = [task.task_id for task in (*single_skill.tasks, *multi_skill.tasks, *zero_shot.tasks)]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("task IDs must be unique across all experiment batches")
    return AspireExperimentManifest(
        path=manifest_path,
        single_skill_path=paths["single_skill"],
        multi_skill_path=paths["multi_skill"],
        zero_shot_path=paths["zero_shot"],
        single_skill=single_skill,
        multi_skill=multi_skill,
        zero_shot=zero_shot,
    )


__all__ = ["AspireExperimentManifest", "BATCH_ORDER", "load_experiment_manifest"]

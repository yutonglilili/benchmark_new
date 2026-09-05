"""Read-only artifact gates for manifest-driven ASPIRE campaigns.

The gate never creates or edits campaign artifacts and never decides policy,
promotion, or success.  It only prevents a Coordinator from advancing when
the native Actor/evaluator did not leave the required evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .campaign_manifest import CampaignManifest, CampaignTask


@dataclass(frozen=True)
class ArtifactIssue:
    task_id: str
    instance_id: int
    message: str


def _nonempty(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def _has_native_attempts(attempts: Path) -> bool:
    if not attempts.is_dir():
        return False
    # Native replay attempts always emit structured benchmark results.  Do
    # not treat an empty attempts directory or a policy file as completion.
    return any(p.is_file() and p.name == "benchmark_results.json" for p in attempts.rglob("benchmark_results.json"))


def check_partition_complete(
    campaign_root: str | Path,
    manifest: CampaignManifest,
    partition: str,
) -> tuple[ArtifactIssue, ...]:
    if partition not in ("development", "validation", "evaluation"):
        raise ValueError(f"unknown partition: {partition}")
    root = Path(campaign_root).expanduser().resolve()
    issues: list[ArtifactIssue] = []
    for task in manifest.tasks:
        for instance_id in task.instances[partition]:
            instance = root / ("stage1" if partition == "development" else "stage2") / task.task_id / f"instance_{instance_id}"
            required = ("policy.py", "instance-summary.md") if partition == "development" else ("instance-summary.md",)
            for name in required:
                path = instance / name
                if not _nonempty(path):
                    issues.append(ArtifactIssue(task.task_id, instance_id, f"missing or empty {path.relative_to(root)}"))
            if partition == "development" and not _nonempty(instance / "findings.md"):
                issues.append(ArtifactIssue(task.task_id, instance_id, f"missing or empty {(instance / 'findings.md').relative_to(root)}"))
            if not _has_native_attempts(instance / "attempts"):
                issues.append(ArtifactIssue(task.task_id, instance_id, f"no native benchmark_results.json under {(instance / 'attempts').relative_to(root)}"))
    return tuple(issues)


def check_stage1_complete(campaign_root: str | Path, manifest: CampaignManifest) -> tuple[ArtifactIssue, ...]:
    return check_partition_complete(campaign_root, manifest, "development")


__all__ = ["ArtifactIssue", "check_partition_complete", "check_stage1_complete"]

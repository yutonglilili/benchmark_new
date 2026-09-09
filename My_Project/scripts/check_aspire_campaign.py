#!/usr/bin/env python3
"""Check artifacts using the same gates as the ASPIRE campaign controller.

The controller has two different layouts: development replays live under
``development/seed_*`` while EvoSearch validation lives under
``validation/candidates``.  This command used to assume one old native layout
for all partitions, which made a valid completed campaign appear incomplete.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.campaign_manifest import load_campaign_manifest
from scripts.run_aspire_campaign import (
    completed_task_gate,
    development_gate,
    evaluation_gate,
    validation_gate,
    winner_gate,
)


def _partition_issues(root: Path, manifest, partition: str) -> list[str]:
    issues: list[str] = []
    expected = (
        ["candidate_fix", "candidate_evosearch"]
        if manifest.protocol.get("evolutionary_search", False)
        else ["candidate_fix"]
    )
    for task in manifest.tasks:
        td = root / "tasks" / task.task_id
        if partition == "development":
            task_issues = development_gate(td, task, manifest)
        elif partition == "validation":
            validation_dir = td / "validation" / "candidates"
            task_issues = validation_gate(validation_dir, expected, task.validation)
            task_issues.extend(
                winner_gate(
                    td / "validation" / "winner-record.json",
                    td / "frozen" / "winner-policy.py",
                    validation_dir / "iter_summary.json",
                    expected,
                    task.validation,
                )
            )
        else:
            task_issues = evaluation_gate(td, task, bool(manifest.protocol.get("evolutionary_search", False)))
        issues.extend(f"{task.task_id}: {issue}" for issue in task_issues)
    return issues


def _campaign_issues(root: Path, manifest) -> list[str]:
    state_path = root / "controller-state.json"
    if not state_path.is_file():
        return ["missing controller-state.json"]
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"invalid controller-state.json: {exc}"]
    entries = state.get("tasks")
    if not isinstance(entries, dict):
        return ["controller-state.json has no task entries"]
    issues: list[str] = []
    for index, task in enumerate(manifest.tasks):
        entry = entries.get(task.task_id)
        if not isinstance(entry, dict):
            issues.append(f"{task.task_id}: missing controller task entry")
            continue
        next_task_id = (
            manifest.tasks[index + 1].task_id
            if index + 1 < len(manifest.tasks)
            else None
        )
        task_issues = completed_task_gate(
            root,
            root / "tasks" / task.task_id,
            task,
            manifest,
            entry,
            next_task_id=next_task_id,
        )
        issues.extend(f"{task.task_id}: {issue}" for issue in task_issues)
    return issues


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "manifest_or_campaign_root",
        help="campaign root (uses its manifest.yaml) or a manifest path",
    )
    parser.add_argument("campaign_root", nargs="?")
    parser.add_argument(
        "partition",
        nargs="?",
        choices=("development", "validation", "evaluation"),
    )
    args = parser.parse_args()

    if args.campaign_root is None:
        root = Path(args.manifest_or_campaign_root).expanduser().resolve()
        manifest_path = root / "manifest.yaml"
    else:
        manifest_path = Path(args.manifest_or_campaign_root).expanduser().resolve()
        root = Path(args.campaign_root).expanduser().resolve()
        if args.partition is None:
            parser.error("partition is required when manifest and campaign root are separate")
    manifest = load_campaign_manifest(manifest_path)
    issues = (
        _campaign_issues(root, manifest)
        if args.partition is None
        else _partition_issues(root, manifest, args.partition)
    )
    if issues:
        for issue in issues:
            print(issue)
        return 1
    print(f"{args.partition or 'campaign'}: complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Archive contaminated EvoSearch state and restore the completed Fix boundary."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil


EVO_DEVELOPMENT_NAMES = (
    "iterations",
    "evosearch-progress.json",
    "evosearch-actor.log",
    "evosearch_best_code.py",
    "evosearch-selection.json",
    "evosearch-selection-history",
    "evosearch-manifest.json",
    "findings.md",
    "task_analysis.md",
    "findings-provenance.json",
)
EVO_AGENT_ROLES = {
    "evosearch-analysis",
    "evosearch-generation",
    "evosearch-findings",
}


def _write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _move_if_present(source: Path, destination: Path) -> None:
    if not source.exists() and not source.is_symlink():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(destination)
    shutil.move(str(source), str(destination))


def reset_task(child: Path, archive_root: Path) -> str:
    task_dirs = list((child / "tasks").glob("*"))
    if len(task_dirs) != 1:
        raise RuntimeError(f"expected one task directory under {child}, got {task_dirs}")
    task_dir = task_dirs[0]
    development = task_dir / "development"
    fix_code = development / "fix_code.py"
    fix_findings = development / "fix-findings.md"
    fix_analysis = development / "fix-task-analysis.md"
    for required in (fix_code, fix_findings, fix_analysis):
        if not required.is_file() or required.stat().st_size == 0:
            raise RuntimeError(f"cannot reset past incomplete Fix artifact: {required}")

    task_archive = archive_root / child.name
    for name in EVO_DEVELOPMENT_NAMES:
        _move_if_present(development / name, task_archive / "development" / name)
    _move_if_present(
        task_dir / "reasoning" / "evosearch",
        task_archive / "reasoning" / "evosearch",
    )

    shutil.copy2(fix_findings, development / "findings.md")
    shutil.copy2(fix_analysis, development / "task_analysis.md")

    state_path = child / "controller-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    shutil.copy2(state_path, task_archive / "controller-state.before-reset.json")
    entry = (state.get("tasks") or {}).get(task_dir.name)
    if not isinstance(entry, dict):
        raise RuntimeError(f"missing controller task state for {task_dir.name}")
    sessions = entry.get("agent_sessions")
    if isinstance(sessions, dict):
        for role in EVO_AGENT_ROLES:
            sessions.pop(role, None)
    recoveries = entry.get("agent_recoveries")
    if isinstance(recoveries, list):
        entry["agent_recoveries"] = [
            item
            for item in recoveries
            if not str((item or {}).get("role") or "").startswith("evosearch-")
        ]
    entry["status"] = "development_running"
    entry.pop("resume_status", None)
    entry.pop("reason", None)
    state["status"] = "running"
    state["evosearch_reset_at"] = datetime.now(timezone.utc).isoformat()
    _write_json(state_path, state)
    return task_dir.name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign_root", type=Path)
    parser.add_argument("--queue", type=Path, required=True)
    args = parser.parse_args()

    campaign_root = args.campaign_root.expanduser().resolve()
    children = campaign_root / "children"
    if not children.is_dir():
        raise FileNotFoundError(children)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    experiment_root = campaign_root.parents[2]
    archive_root = experiment_root / "recovery_archive" / f"evosearch_before_runtime_fix_{timestamp}"
    archive_root.mkdir(parents=True)

    reset_tasks = [
        reset_task(child, archive_root)
        for child in sorted(children.iterdir())
        if child.is_dir()
    ]

    queue = args.queue.expanduser().resolve()
    queue_archive = archive_root / "simulation_queue"
    for suffix in ("", "-wal", "-shm"):
        _move_if_present(
            Path(str(queue) + suffix),
            queue_archive / (queue.name + suffix),
        )

    _write_json(
        archive_root / "reset-manifest.json",
        {
            "schema_version": 1,
            "reset_at": datetime.now(timezone.utc).isoformat(),
            "campaign_root": str(campaign_root),
            "queue": str(queue),
            "tasks": reset_tasks,
            "resume_boundary": "evosearch_start_after_completed_fix",
        },
    )
    print(archive_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

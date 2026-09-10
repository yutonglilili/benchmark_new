#!/usr/bin/env python3
"""Inspect or safely prune terminal records from an ASPIRE simulation queue.

The queue database is shared scheduling state, so this command is deliberately
conservative: inspection is the default, deletion requires both
``--delete-terminal`` and ``--confirm``, and only terminal rows belonging to
the selected campaign/queue namespace are removed.  Job output directories,
artifacts, WAL/SHM files, and the database file itself are never deleted.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.sim_queue import (  # noqa: E402
    PathPolicyError,
    SimulationQueue,
)


_DB_SIBLING_SUFFIXES = ("-wal", "-shm", "-journal")


def _absolute_lexical(path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    return candidate if candidate.is_absolute() else Path.cwd() / candidate


def _path_has_symlink(path: Path, stop: Path) -> bool:
    current = path
    while True:
        if current.is_symlink():
            return True
        if current == stop or current.parent == current:
            return False
        current = current.parent


def _validate_existing_queue(path: Path, roots: list[Path]) -> Path:
    """Validate a queue target without creating it or following symlinks."""

    candidate = _absolute_lexical(path).absolute()
    if candidate.name.endswith(_DB_SIBLING_SUFFIXES):
        raise PathPolicyError(
            "--queue must point to the SQLite database, not a WAL/SHM/journal sibling"
        )
    if not roots:
        raise PathPolicyError("at least one --allowed-root is required")
    normalized_roots: list[Path] = []
    for raw_root in roots:
        root = _absolute_lexical(raw_root).absolute()
        if root.is_symlink():
            raise PathPolicyError(f"allowed root must not be a symlink: {root}")
        root = root.resolve(strict=False)
        if not root.exists() or not root.is_dir():
            raise PathPolicyError(f"allowed root must be an existing directory: {root}")
        normalized_roots.append(root)
    resolved = candidate.resolve(strict=False)
    matching_root = next(
        (root for root in normalized_roots if _is_relative_to(resolved, root)), None
    )
    if matching_root is None:
        raise PathPolicyError("queue database escapes configured allow roots")
    if _path_has_symlink(candidate, matching_root):
        raise PathPolicyError("queue database path contains a symlink")
    if not candidate.exists():
        raise FileNotFoundError(f"queue database does not exist: {candidate}")
    if not candidate.is_file() or candidate.is_symlink():
        raise PathPolicyError("queue database must be a regular file")
    # Do not accept a command aimed at a sidecar.  Existing sidecars are fine;
    # SimulationQueue will check that none of them is a symlink before opening.
    for suffix in _DB_SIBLING_SUFFIXES:
        sibling = Path(f"{candidate}{suffix}")
        if sibling.is_symlink():
            raise PathPolicyError(f"queue database sidecar is a symlink: {sibling}")
    return candidate


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _record_view(record: Any) -> dict[str, Any]:
    """Return a bounded, JSON-safe view suitable for operator inspection."""

    return {
        "job_id": record.job_id,
        "job_key": record.job_key,
        "campaign_id": record.campaign_id,
        "queue_namespace": record.queue_namespace,
        "wave_id": record.wave_id,
        "controller_id": record.controller_id,
        "worker_pool_id": record.worker_pool_id,
        "task_id": record.task_id,
        "phase": record.phase,
        "instance_id": record.instance_id,
        "candidate_id": record.candidate_id,
        "status": record.status,
        "attempt": record.attempt,
        "created_at": record.created_at,
        "queued_at": record.queued_at,
        "leased_at": record.leased_at,
        "started_at": record.started_at,
        "finished_at": record.finished_at,
        "queue_wait_seconds": record.queue_wait_seconds,
        "runtime_seconds": record.runtime_seconds,
        "output_dir": str(record.output_dir),
        "error": record.error,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--queue", required=True, type=Path,
        help="existing SQLite simulation queue database",
    )
    parser.add_argument(
        "--allowed-root", action="append", required=True, type=Path,
        help="explicit root containing the queue (repeatable)",
    )
    parser.add_argument("--campaign-id", default="default")
    parser.add_argument(
        "--queue-namespace", default=None,
        help="queue namespace (defaults to --campaign-id)",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--list", action="store_true",
        help="print records in this campaign/namespace as JSON",
    )
    actions.add_argument(
        "--delete-terminal", action="store_true",
        help="delete terminal records in this campaign/namespace",
    )
    parser.add_argument(
        "--before", type=float, default=None,
        help="with --delete-terminal, delete rows finished before this Unix timestamp",
    )
    parser.add_argument(
        "--confirm", action="store_true",
        help="required together with --delete-terminal; does not delete files",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.before is not None and (
        not math.isfinite(args.before) or args.before < 0
    ):
        parser.error("--before must be a finite non-negative Unix timestamp")
    if args.delete_terminal and not args.confirm:
        parser.error("--delete-terminal requires --confirm")
    if args.confirm and not args.delete_terminal:
        parser.error("--confirm is only valid with --delete-terminal")
    if args.before is not None and not args.delete_terminal:
        parser.error("--before is only valid with --delete-terminal")

    try:
        queue_path = _validate_existing_queue(args.queue, args.allowed_root)
        queue = SimulationQueue(
            queue_path,
            allowed_roots=args.allowed_root,
            campaign_id=args.campaign_id,
            queue_namespace=args.queue_namespace,
        )
        namespace = {
            "campaign_id": queue.campaign_id,
            "queue_namespace": queue.queue_namespace,
        }
        if args.delete_terminal:
            deleted = queue.purge_terminal(before=args.before)
            print(json.dumps({**namespace, "deleted_terminal_records": deleted}, sort_keys=True))
            return 0
        if args.list:
            records = [_record_view(record) for record in queue.list()]
            print(json.dumps({**namespace, "records": records}, indent=2, sort_keys=True))
            return 0
        print(json.dumps(queue.metrics(), indent=2, sort_keys=True))
        return 0
    except (OSError, PathPolicyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["build_parser", "main"]

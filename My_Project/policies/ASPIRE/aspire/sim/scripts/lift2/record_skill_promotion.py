#!/usr/bin/env python3
"""Record an already-reviewed skill promotion decision and evidence hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-file", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, nargs="+", required=True)
    parser.add_argument("--approved-by", required=True)
    parser.add_argument("--decision", choices=("promote", "reject"), required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    paths = [args.skill_file, *args.evidence]
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
    record = {
        "schema_version": 1,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "decision": args.decision,
        "approved_by": args.approved_by,
        "reason": args.reason,
        "skill_file": str(args.skill_file.resolve()),
        "skill_sha256": _hash(args.skill_file),
        "evidence": [
            {"path": str(path.resolve()), "sha256": _hash(path)}
            for path in args.evidence
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

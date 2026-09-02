#!/usr/bin/env python3
"""Read ASPIRE Lift2 artifacts and report completed native trial records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path)
    args = parser.parse_args()
    root = args.output_root.expanduser().resolve()
    rows = []
    for path in sorted(root.rglob("trial_*_taskcompleted_*")):
        if not path.is_dir():
            continue
        rows.append(
            {
                "trial_dir": str(path),
                "task_completed": path.name.rsplit("_taskcompleted_", 1)[-1] == "1",
                "has_code": any(path.glob("*.py")),
                "has_log": any(path.glob("*.txt")),
                "videos": len(list(path.glob("*.mp4"))),
            }
        )
    print(json.dumps({"output_root": str(root), "trials": rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

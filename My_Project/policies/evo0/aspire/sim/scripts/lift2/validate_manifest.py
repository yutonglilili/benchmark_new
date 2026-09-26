#!/usr/bin/env python3
"""Validate a Lift2 task/instance manifest without starting Isaac."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def _project_root() -> Path:
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "robolab").is_dir() and (candidate / "policies").is_dir():
            return candidate
    raise RuntimeError("Unable to locate My_Project root")


def validate_manifest(path: Path) -> dict[str, object]:
    root = _project_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from robolab.benchmark.campaign_manifest import (
        campaign_manifest_to_dict,
        load_campaign_manifest,
    )

    return campaign_manifest_to_dict(load_campaign_manifest(path))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    result = validate_manifest(args.manifest.expanduser().resolve())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

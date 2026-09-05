#!/usr/bin/env python3
"""Check native campaign artifacts for a manifest-declared partition."""
from __future__ import annotations

import argparse

from robolab.benchmark import check_partition_complete, load_campaign_manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    parser.add_argument("campaign_root")
    parser.add_argument("partition", choices=("development", "validation", "evaluation"))
    args = parser.parse_args()
    issues = check_partition_complete(args.campaign_root, load_campaign_manifest(args.manifest), args.partition)
    if issues:
        for issue in issues:
            print(f"{issue.task_id}/{issue.instance_id}: {issue.message}")
        return 1
    print(f"{args.partition}: complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

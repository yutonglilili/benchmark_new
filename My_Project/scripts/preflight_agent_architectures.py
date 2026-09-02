#!/usr/bin/env python3
"""Check that CaP-X and ASPIRE resolve one identical project Lift2 Tool API."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from policies.agent_tool_preflight import write_agent_preflight_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--service-config", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--evaluation-mode",
        choices=("fast", "diagnostic", "full"),
        required=True,
    )
    parser.add_argument("--instance-ids", type=int, nargs="+", default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = write_agent_preflight_report(
        args.output,
        task_file=args.task_file,
        service_config=args.service_config,
        model=args.model,
        evaluation_mode=args.evaluation_mode,
        instance_ids=args.instance_ids,
    )
    report = json.loads(output.read_text(encoding="utf-8"))
    print(
        json.dumps(
            {
                "status": report["status"],
                "output": str(output),
                "tool_ids": report["common_contract"]["tool_ids"],
                "tool_schema_sha256": report["common_contract"][
                    "tool_schema_sha256"
                ],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

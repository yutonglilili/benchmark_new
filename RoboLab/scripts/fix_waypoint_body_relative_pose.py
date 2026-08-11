#!/usr/bin/env python3
"""Create a waypoint JSON whose selected TCP poses stay fixed to a target body."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.skills.rigid_pose_fix import (  # noqa: E402
    fix_body_relative_waypoints,
    patch_fixed_tcp_fields,
)
from robolab.core.skills.waypoints import load_waypoint_skill  # noqa: E402


def _fixed_path(source: Path) -> Path:
    suffix = source.suffix or ".json"
    return source.with_name(f"{source.stem}_fixed{suffix}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Use one anchor waypoint's target-body-to-TCP transform to repair an "
            "inclusive range of TCP poses. The source JSON is never modified."
        )
    )
    parser.add_argument("--input", required=True, help="Captured waypoint JSON.")
    parser.add_argument("--anchor", required=True, help="Waypoint defining the fixed body-to-TCP transform.")
    parser.add_argument("--start", required=True, help="First waypoint to replace (inclusive).")
    parser.add_argument("--end", required=True, help="Last waypoint to replace (inclusive).")
    parser.add_argument("--output", default=None, help="Output JSON; default is <input_stem>_fixed.json.")
    parser.add_argument("--report", default=None, help="Optional path for a JSON change report.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    source = Path(args.input).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else _fixed_path(source)
    if source == output:
        raise ValueError("Output must differ from input; the source file is never overwritten.")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    report_path = Path(args.report).expanduser().resolve() if args.report else None
    if report_path is not None and report_path in (source, output):
        raise ValueError("Report path must differ from both input and output JSON paths.")
    if report_path is not None and report_path.exists():
        raise FileExistsError(f"Report already exists: {report_path}")

    template = load_waypoint_skill(source)
    fixed, report = fix_body_relative_waypoints(
        template,
        anchor_name=args.anchor,
        start_name=args.start,
        end_name=args.end,
    )
    source_payload = json.loads(source.read_text(encoding="utf-8"))
    output_payload = patch_fixed_tcp_fields(source_payload, fixed, report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(output_payload, indent=2) + "\n", encoding="utf-8")

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    largest_translation = max((item["translation_change_m"] for item in report["changes"]), default=0.0)
    largest_rotation = max((item["rotation_change_deg"] for item in report["changes"]), default=0.0)
    print(f"Wrote {output}")
    print(
        f"Fixed {report['range']['count']} waypoints for {report['arm']} arm; "
        f"max change={largest_translation:.6f} m, {largest_rotation:.3f} deg."
    )


if __name__ == "__main__":
    main()

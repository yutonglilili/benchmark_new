# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Correct captured TCP poses by keeping a fixed TCP-to-body transform."""

from __future__ import annotations

import argparse
import json
import math
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import torch

from robolab.core.skills.frames import (
    compose_transform,
    invert_transform,
    pose_from_position_quaternion,
    pose_to_position_quaternion,
)
from robolab.core.skills.waypoints import (
    PoseRecord,
    WaypointRecord,
    WaypointSkillTemplate,
    load_waypoint_skill,
)


def _transform(pose: PoseRecord) -> torch.Tensor:
    return pose_from_position_quaternion(
        torch.tensor(pose.position, dtype=torch.float64),
        torch.tensor(pose.quaternion_wxyz, dtype=torch.float64),
    )


def _pose(transform: torch.Tensor) -> PoseRecord:
    position, quaternion = pose_to_position_quaternion(transform)
    return PoseRecord(
        position=tuple(float(value) for value in position.tolist()),
        quaternion_wxyz=tuple(float(value) for value in quaternion.tolist()),
    )


def _rotation_angle_deg(first: torch.Tensor, second: torch.Tensor) -> float:
    relative_rotation = first[:3, :3].transpose(0, 1) @ second[:3, :3]
    cosine = torch.clamp((torch.trace(relative_rotation) - 1.0) / 2.0, -1.0, 1.0)
    return math.degrees(math.acos(float(cosine)))


def _waypoint_indices(template: WaypointSkillTemplate) -> dict[str, int]:
    indices: dict[str, int] = {}
    duplicates: set[str] = set()
    for index, waypoint in enumerate(template.waypoints):
        if waypoint.name in indices:
            duplicates.add(waypoint.name)
        indices[waypoint.name] = index
    if duplicates:
        raise ValueError(f"Waypoint names must be unique; duplicates: {tuple(sorted(duplicates))}.")
    return indices


def correct_body_relative_waypoints(
    template: WaypointSkillTemplate,
    *,
    anchor_name: str,
    start_name: str,
    end_name: str,
) -> tuple[WaypointSkillTemplate, dict]:
    """Replace an inclusive waypoint range with body-relative TCP poses.

    The transform from target body to TCP is measured at ``anchor_name`` and
    held constant for every waypoint from ``start_name`` through ``end_name``.
    Only ``tcp_world`` and ``tcp_reference`` are changed.
    """

    indices = _waypoint_indices(template)
    missing = [name for name in (anchor_name, start_name, end_name) if name not in indices]
    if missing:
        raise KeyError(f"Unknown waypoint name(s): {tuple(missing)}.")
    start_index = indices[start_name]
    end_index = indices[end_name]
    if start_index > end_index:
        raise ValueError(
            f"Waypoint range is reversed: {start_name!r} occurs after {end_name!r}."
        )

    anchor = template.waypoints[indices[anchor_name]]
    if anchor.target_body_world is None:
        raise ValueError(f"Anchor waypoint {anchor_name!r} has no target_body_world pose.")
    anchor_body_world = _transform(anchor.target_body_world)
    anchor_tcp_world = _transform(anchor.tcp_world)
    body_tcp = compose_transform(invert_transform(anchor_body_world), anchor_tcp_world)

    corrected_waypoints: list[WaypointRecord] = list(template.waypoints)
    changes = []
    skipped_other_arm = []
    body_translation_from_anchor = []
    body_rotation_from_anchor = []
    for index in range(start_index, end_index + 1):
        waypoint = template.waypoints[index]
        if waypoint.arm != anchor.arm:
            skipped_other_arm.append(waypoint.name)
            continue
        if waypoint.target_body_world is None:
            raise ValueError(f"Waypoint {waypoint.name!r} has no target_body_world pose.")

        old_tcp_world = _transform(waypoint.tcp_world)
        body_world = _transform(waypoint.target_body_world)
        body_translation_from_anchor.append(
            float(torch.linalg.vector_norm(body_world[:3, 3] - anchor_body_world[:3, 3]))
        )
        body_rotation_from_anchor.append(_rotation_angle_deg(anchor_body_world, body_world))
        new_tcp_world = compose_transform(body_world, body_tcp)

        # Recover this waypoint's reference frame from its original world and
        # reference TCP pair, then express the corrected TCP in that same frame.
        old_tcp_reference = _transform(waypoint.tcp_reference)
        reference_world = compose_transform(old_tcp_world, invert_transform(old_tcp_reference))
        new_tcp_reference = compose_transform(invert_transform(reference_world), new_tcp_world)

        corrected_waypoints[index] = replace(
            waypoint,
            tcp_world=_pose(new_tcp_world),
            tcp_reference=_pose(new_tcp_reference),
        )
        changes.append(
            {
                "name": waypoint.name,
                "translation_change_m": float(
                    torch.linalg.vector_norm(new_tcp_world[:3, 3] - old_tcp_world[:3, 3])
                ),
                "rotation_change_deg": _rotation_angle_deg(old_tcp_world, new_tcp_world),
            }
        )

    if not changes:
        raise ValueError(
            f"Selected range {start_name!r}..{end_name!r} contains no {anchor.arm!r}-arm waypoints."
        )
    max_body_translation = max(body_translation_from_anchor)
    max_body_rotation = max(body_rotation_from_anchor)
    if len(changes) > 1 and max_body_translation < 1.0e-5 and max_body_rotation < 1.0e-3:
        raise ValueError(
            "Target-body pose is unchanged across the selected range. This usually means the collector "
            "saved a static USD pose instead of the live PhysX pose; refusing to create a degenerate trajectory."
        )

    report = {
        "anchor": anchor_name,
        "range": {"start": start_name, "end": end_name, "count": len(changes)},
        "arm": anchor.arm,
        "body_tcp": _pose(body_tcp).to_dict(),
        "changes": changes,
        "skipped_other_arm": skipped_other_arm,
        "max_body_translation_from_anchor_m": max_body_translation,
        "max_body_rotation_from_anchor_deg": max_body_rotation,
    }
    return replace(template, waypoints=tuple(corrected_waypoints)), report


def patch_corrected_tcp_fields(source_payload: dict, corrected: WaypointSkillTemplate, report: dict) -> dict:
    """Copy only corrected TCP fields into the original JSON value tree.

    Loading a waypoint template normalizes quaternions. Re-serializing the
    complete dataclass would therefore make tiny numeric changes to base,
    target-body, and unselected waypoint poses. This patcher deliberately
    retains every original JSON value except ``tcp_world`` and
    ``tcp_reference`` for names listed in the correction report.
    """
    payload = deepcopy(source_payload)
    raw_waypoints = payload.get("waypoints")
    if not isinstance(raw_waypoints, list):
        raise ValueError("Source waypoint JSON must contain a waypoints list.")

    corrected_by_name = {waypoint.name: waypoint for waypoint in corrected.waypoints}
    if len(corrected_by_name) != len(corrected.waypoints):
        raise ValueError("Corrected waypoint names must be unique.")
    changed_names = {str(item["name"]) for item in report.get("changes", ())}
    seen_names = set()
    for raw_waypoint in raw_waypoints:
        if not isinstance(raw_waypoint, dict) or "name" not in raw_waypoint:
            raise ValueError("Every source waypoint must be an object with a name.")
        name = str(raw_waypoint["name"])
        if name not in changed_names:
            continue
        if name not in corrected_by_name:
            raise KeyError(f"Corrected waypoint {name!r} is missing from the template.")
        corrected_waypoint = corrected_by_name[name]
        raw_waypoint["tcp_world"] = corrected_waypoint.tcp_world.to_dict()
        raw_waypoint["tcp_reference"] = corrected_waypoint.tcp_reference.to_dict()
        seen_names.add(name)

    missing = changed_names - seen_names
    if missing:
        raise KeyError(f"Changed waypoint names are missing from source JSON: {tuple(sorted(missing))}.")
    return payload


def _corrected_path(source: Path) -> Path:
    suffix = source.suffix or ".json"
    return source.with_name(f"{source.stem}_corrected{suffix}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Use one anchor waypoint's target-body-to-TCP transform to correct an "
            "inclusive range of recorded TCP poses."
        )
    )
    parser.add_argument("--input", required=True, help="Recorded waypoint JSON.")
    parser.add_argument("--anchor", required=True, help="Waypoint defining the fixed body-to-TCP transform.")
    parser.add_argument("--start", required=True, help="First waypoint to correct (inclusive).")
    parser.add_argument("--end", required=True, help="Last waypoint to correct (inclusive).")
    parser.add_argument("--output", default=None, help="Output JSON; default is <input_stem>_corrected.json.")
    parser.add_argument("--report", default=None, help="Optional path for a JSON change report.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    source = Path(args.input).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else _corrected_path(source)
    if source == output:
        raise ValueError("Output must differ from input; the recorded source is never overwritten.")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")

    report_path = Path(args.report).expanduser().resolve() if args.report else None
    if report_path is not None and report_path in (source, output):
        raise ValueError("Report path must differ from both input and output JSON paths.")
    if report_path is not None and report_path.exists():
        raise FileExistsError(f"Report already exists: {report_path}")

    template = load_waypoint_skill(source)
    corrected, report = correct_body_relative_waypoints(
        template,
        anchor_name=args.anchor,
        start_name=args.start,
        end_name=args.end,
    )
    source_payload = json.loads(source.read_text(encoding="utf-8"))
    output_payload = patch_corrected_tcp_fields(source_payload, corrected, report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(output_payload, indent=2) + "\n", encoding="utf-8")

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    largest_translation = max((item["translation_change_m"] for item in report["changes"]), default=0.0)
    largest_rotation = max((item["rotation_change_deg"] for item in report["changes"]), default=0.0)
    print(f"Wrote {output}")
    print(
        f"Corrected {report['range']['count']} waypoints for {report['arm']} arm; "
        f"max change={largest_translation:.6f} m, {largest_rotation:.3f} deg."
    )


if __name__ == "__main__":
    main()

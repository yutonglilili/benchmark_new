#!/usr/bin/env python3
"""Fail-fast audit for the production Lift2 CuRobo collision model."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile

import yaml

from curobo.robot_builder import RobotDebugger
from curobo.types import DeviceCfg


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROBOT_ROOT = PROJECT_ROOT / "assets/robots/ARX-lift2"
ROBOT_YAML = ROBOT_ROOT / "curobo/robot.yaml"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", default="cuda:0")
    args = parser.parse_args()

    data = yaml.safe_load(ROBOT_YAML.read_text(encoding="utf-8"))
    kinematics = data["robot_cfg"]["kinematics"]
    kinematics["asset_root_path"] = str(ROBOT_ROOT)
    kinematics["urdf_path"] = str(ROBOT_ROOT / "urdf/lift2.urdf")

    cross_arm = []
    for link, ignored_links in kinematics["self_collision_ignore"].items():
        for ignored in ignored_links:
            if (
                link.startswith("left_") and ignored.startswith("right_")
            ) or (
                link.startswith("right_") and ignored.startswith("left_")
            ):
                cross_arm.append((link, ignored))
    if cross_arm:
        raise SystemExit(f"cross-arm pairs are ignored: {cross_arm}")

    body_arm_pairs = []
    for link, ignored_links in kinematics["self_collision_ignore"].items():
        for ignored in ignored_links:
            if "body4" in (link, ignored) and (
                "left_link11" in (link, ignored) or "right_link21" in (link, ignored)
            ):
                body_arm_pairs.append((link, ignored))
    if body_arm_pairs:
        raise SystemExit(
            "body4 shoulder collision pairs are ignored: "
            f"{body_arm_pairs}"
        )

    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as stream:
        yaml.safe_dump(data, stream, sort_keys=False)
        stream.flush()
        debugger = RobotDebugger(stream.name, device_cfg=DeviceCfg(device=args.device))
        expected_joints = [
            *[f"left_joint1{i}" for i in range(1, 7)],
            *[f"right_joint2{i}" for i in range(1, 7)],
        ]
        if debugger._robot_model.joint_names != expected_joints:
            raise SystemExit(
                "unexpected active cspace: "
                f"{debugger._robot_model.joint_names} != {expected_joints}"
            )
        home = debugger.check_collision_at_config([0.0] * 12)
        if home["has_collision"]:
            raise SystemExit(f"Lift2 legal home is in self-collision: {home}")

    sphere_count = sum(
        len(spheres) for spheres in kinematics["collision_spheres"].values()
    )
    print(f"Active cspace: {len(expected_joints)} DoF")
    print(f"Collision spheres: {sphere_count}")
    print("Cross-arm ignored pairs: 0")
    print("Body4 shoulder ignored pairs: 0")
    print("Legal home self-collision: none")


if __name__ == "__main__":
    main()

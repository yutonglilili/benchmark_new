#!/usr/bin/env python3
"""Generate Lift2 collision spheres without weakening self-collision checks.

The generated ignore list contains only URDF parent/child pairs and local
gripper/attachment structure. In particular, no left/right-arm pair is ever
ignored. The script writes only when ``--output`` is supplied.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import torch
import yaml

from curobo.robot_builder import RobotBuilder
from curobo.sphere_fit import SphereFitType


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROBOT_ROOT = PROJECT_ROOT / "assets/robots/ARX-lift2"
ROBOT_YAML = ROBOT_ROOT / "curobo/robot.yaml"
URDF = ROBOT_ROOT / "urdf/lift2.urdf"

SPHERE_COUNTS = {
    "left_link16": 6,
    "left_link17": 4,
    "left_link18": 4,
    "right_link26": 6,
    "right_link27": 4,
    "right_link28": 4,
}

# Public R5a/Lift2 arm spheres from InternRobotics/GenManip. Only links 1--5
# are reused; their mesh geometry matches Lift2 after the explicit local-frame
# transforms below. The gripper and mobile body use this project's own meshes.
R5A_ARM_SPHERES = {
    1: [([-0.002, 0.003, 0.037], 0.02000)],
    2: [
        ([-0.008, 0.000, -0.001], 0.02929),
        ([-0.264, -0.001, 0.010], 0.02864),
        ([-0.272, 0.003, -0.009], 0.02602),
        ([-0.178, 0.002, -0.002], 0.02733),
        ([-0.100, -0.003, -0.005], 0.02080),
    ],
    3: [
        ([0.025, 0.001, -0.063], 0.02861),
        ([0.085, -0.003, -0.062], 0.02274),
        ([0.165, -0.008, -0.057], 0.02144),
        ([-0.005, -0.019, -0.014], 0.02013),
        ([0.091, -0.004, -0.072], 0.01883),
        ([0.239, 0.012, -0.073], 0.01883),
    ],
    4: [([0.016, -0.001, 0.001], 0.02437), ([0.071, 0.003, -0.052], 0.02302)],
    5: [([-0.002, 0.006, 0.021], 0.02754), ([0.003, 0.009, 0.080], 0.02697)],
}

R5A_TO_LIFT2 = {
    1: (np.eye(3), np.array([0.0, 0.0, 0.0])),
    2: (np.eye(3), np.array([0.0, 0.0, 0.0])),
    3: (np.diag([1.0, -1.0, -1.0]), np.array([0.00875, 0.0, -0.00545])),
    4: (np.diag([1.0, -1.0, -1.0]), np.array([-0.0022, 0.0004, 0.0001])),
    5: (np.diag([1.0, -1.0, -1.0]), np.array([0.0041, 0.0, -0.0014])),
}


def _neighbor_ignore(collision_links: set[str]) -> dict[str, list[str]]:
    root = ET.parse(URDF).getroot()
    pairs: set[tuple[str, str]] = set()
    for joint in root.findall("joint"):
        parent = joint.find("parent")
        child = joint.find("child")
        if parent is None or child is None:
            continue
        a, b = parent.attrib["link"], child.attrib["link"]
        if a in collision_links and b in collision_links:
            pairs.add(tuple(sorted((a, b))))

    # The two fingers and their attachment proxy are one local gripper
    # assembly. They may touch while closing and are ignored only locally.
    for prefix, wrist, finger_a, finger_b, attached in (
        ("left", "left_link16", "left_link17", "left_link18", "left_attached_object"),
        ("right", "right_link26", "right_link27", "right_link28", "right_attached_object"),
    ):
        del prefix
        pairs.add(tuple(sorted((finger_a, finger_b))))
        for local_link in (wrist, finger_a, finger_b):
            pairs.add(tuple(sorted((attached, local_link))))

    result: dict[str, list[str]] = {}
    for a, b in sorted(pairs):
        result.setdefault(a, []).append(b)
        result.setdefault(b, []).append(a)
    return result


def _validate_ignore(ignore: dict[str, list[str]]) -> None:
    for link, ignored in ignore.items():
        for other in ignored:
            cross_arm = (
                link.startswith("left_") and other.startswith("right_")
            ) or (
                link.startswith("right_") and other.startswith("left_")
            )
            if cross_arm:
                raise RuntimeError(f"cross-arm collision pair was ignored: {link}, {other}")


def generate(iterations: int) -> dict:
    np.random.seed(123)
    torch.manual_seed(123)
    builder = RobotBuilder(
        str(URDF),
        str(ROBOT_ROOT),
        tool_frames=["left_gripper_center", "right_gripper_center"],
    )
    data = yaml.safe_load(ROBOT_YAML.read_text(encoding="utf-8"))
    existing = data["robot_cfg"]["kinematics"]["collision_spheres"]
    spheres: dict[str, list[dict]] = {
        "base_link": deepcopy(existing["base_link"]),
        "body4": deepcopy(existing["body4"]),
    }
    # This sphere lies at the right shoulder boundary. Its old 20 mm radius
    # overlaps the legal zero-pose upper-arm sphere by 0.41 mm; 15 mm retains
    # the body shell coverage without invalidating the reset pose.
    spheres["body4"][5]["radius"] = 0.015

    for side, tens in (("left", 1), ("right", 2)):
        for link_index, reference in R5A_ARM_SPHERES.items():
            rotation, translation = R5A_TO_LIFT2[link_index]
            link_name = f"{side}_link{tens}{link_index}"
            spheres[link_name] = [
                {
                    "center": (
                        rotation @ np.asarray(center, dtype=np.float64) + translation
                    ).tolist(),
                    "radius": radius,
                }
                for center, radius in reference
            ]

    for link, count in SPHERE_COUNTS.items():
        spheres[link] = builder.refit_link_spheres(
            link,
            num_spheres=count,
            fit_type=SphereFitType.MORPHIT,
            use_collision_mesh=True,
            iterations=iterations,
            coverage_weight=2000.0,
            protrusion_weight=20.0,
            compute_metrics=True,
        )

    output = deepcopy(data)
    kin = output["robot_cfg"]["kinematics"]
    kin["collision_spheres"] = spheres
    collision_links = set(spheres) | {"left_attached_object", "right_attached_object"}
    kin["collision_link_names"] = list(spheres) + [
        "left_attached_object",
        "right_attached_object",
    ]
    kin["collision_sphere_buffer"] = 0.0
    kin["self_collision_buffer"] = {name: 0.0 for name in collision_links}
    kin["self_collision_ignore"] = _neighbor_ignore(collision_links)
    _validate_ignore(kin["self_collision_ignore"])
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = generate(args.iterations)
    sphere_count = sum(
        len(value)
        for value in data["robot_cfg"]["kinematics"]["collision_spheres"].values()
    )
    print(f"Generated {sphere_count} Lift2 collision spheres")
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        print(f"Wrote {args.output.resolve()}")


if __name__ == "__main__":
    main()

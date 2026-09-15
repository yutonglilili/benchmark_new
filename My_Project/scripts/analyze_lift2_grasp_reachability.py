#!/usr/bin/env python3
"""Offline IK reachability matrix from persisted Lift2 tool traces.

This does not launch Isaac Sim or move the robot. It reconstructs the robot
base frame and sampled grasp targets from a completed diagnostic run, then
compares fixed-platform and arm+joint4 IK across configurable standoff values.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from scipy.spatial.transform import Rotation


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.motion.frames import pose_matrix, world_pose_to_base
from robolab.core.motion.lift2_model import Lift2Kinematics


_MODEL: Lift2Kinematics | None = None


def _model() -> Lift2Kinematics:
    global _MODEL
    if _MODEL is None:
        _MODEL = Lift2Kinematics()
    return _MODEL


def _operation_number(path: Path) -> int:
    match = re.search(r"_(\d+)\.json$", path.name)
    if match is None:
        raise ValueError(f"unrecognized tool trace name: {path}")
    return int(match.group(1))


def _rotation_from_approach(approach: np.ndarray, jaw_axis: np.ndarray) -> np.ndarray:
    x_axis = np.asarray(approach, dtype=np.float64)
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.asarray(jaw_axis, dtype=np.float64)
    y_axis -= x_axis * float(np.dot(x_axis, y_axis))
    y_axis /= np.linalg.norm(y_axis)
    z_axis = np.cross(x_axis, y_axis)
    z_axis /= np.linalg.norm(z_axis)
    y_axis = np.cross(z_axis, x_axis)
    return Rotation.from_matrix(np.column_stack((x_axis, y_axis, z_axis))).as_quat()


def _load_cases(run: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for task_dir in sorted((run / "oracle").glob("task*")):
        trace_dir = task_dir / "tool_trace"
        samples = sorted(trace_dir.glob("sample_grasp_pose_*.json"))
        if not samples:
            continue
        sample_path = samples[0]
        sample_op = _operation_number(sample_path)
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        event = next(
            item for item in sample.get("capability_events", [])
            if item.get("phase") == "grasp_sampling"
        )
        robot_paths = sorted(
            trace_dir.glob("get_robot_position_*.json"), key=_operation_number
        )
        robot_path = next(
            path for path in robot_paths if _operation_number(path) > sample_op
        )
        robot = json.loads(robot_path.read_text(encoding="utf-8"))["result"]
        base_position = np.asarray(robot[0], dtype=np.float64)
        base_quaternion = np.asarray(robot[1], dtype=np.float64)
        current = np.asarray(sample["state_before"]["joint_positions_rad"], dtype=np.float64)

        grasp_paths = sorted(
            (
                path for path in trace_dir.glob("grasp_object_*.json")
                if sample_op < _operation_number(path) < _operation_number(robot_path)
            ),
            key=_operation_number,
        )
        if not grasp_paths:
            continue
        original = json.loads(grasp_paths[0].read_text(encoding="utf-8"))["arguments"]["grasp_pose"]
        center = np.asarray(event["simple_grasp_world"]["xyz_m"], dtype=np.float64)
        radial = center[:2] - base_position[:2]
        radial /= np.linalg.norm(radial)
        forward = np.array([radial[0], radial[1], 0.0])
        lateral = np.array([-radial[1], radial[0], 0.0])
        geometric = {
            "simple_top_down": _rotation_from_approach([0.0, 0.0, -1.0], lateral),
            "simple_front_down": _rotation_from_approach(
                0.72 * forward + np.array([0.0, 0.0, -0.69]), lateral
            ),
            "simple_forward_horizontal": _rotation_from_approach(forward, lateral),
            "simple_left_side": _rotation_from_approach(lateral, forward),
            "simple_right_side": _rotation_from_approach(-lateral, forward),
        }
        poses = {
            "graspnet_best": (
                np.asarray(original[0], dtype=np.float64),
                np.asarray(original[1], dtype=np.float64),
            ),
            **{name: (center.copy(), quat) for name, quat in geometric.items()},
        }
        for name, (position, quaternion_xyzw) in poses.items():
            position_base, quaternion_base = world_pose_to_base(
                position,
                np.roll(quaternion_xyzw, 1),
                base_position,
                base_quaternion,
            )
            cases.append(
                {
                    "task": task_dir.name,
                    "candidate": name,
                    "position_base": np.asarray(position_base).tolist(),
                    "quaternion_base_wxyz": np.asarray(quaternion_base).tolist(),
                    "initial_arm": current[4:10].tolist(),
                    "initial_q4": float(current[3]),
                }
            )
    return cases


def _solve(job: dict[str, Any]) -> dict[str, Any]:
    model = _model()
    rotation = Rotation.from_quat(np.roll(job["quaternion_base_wxyz"], -1))
    approach = rotation.apply([1.0, 0.0, 0.0])
    position = np.asarray(job["position_base"], dtype=np.float64)
    pregrasp = position - float(job["standoff_m"]) * approach
    target = pose_matrix(pregrasp, job["quaternion_base_wxyz"])
    result = {key: value for key, value in job.items() if key not in {"initial_arm"}}
    for include_lift in (False, True):
        key = "arm_lift" if include_lift else "arm_fixed_lift"
        try:
            if include_lift:
                _, q4 = model.solve_arm_and_lift(
                    0, target, job["initial_arm"], job["initial_q4"]
                )
            else:
                model.solve(0, target, job["initial_arm"], job["initial_q4"])
                q4 = float(job["initial_q4"])
            result[key] = {
                "reachable": True,
                "joint4_m": q4,
                "diagnostics": model.last_solve_diagnostics,
            }
        except Exception as error:
            result[key] = {
                "reachable": False,
                "error": f"{type(error).__name__}: {error}",
                "diagnostics": model.last_solve_diagnostics,
            }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--standoffs", default="0.04,0.06,0.08,0.10,0.12")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    standoffs = [float(value) for value in args.standoffs.split(",")]
    jobs = [
        {**case, "standoff_m": distance}
        for case in _load_cases(args.run.resolve())
        for distance in standoffs
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(_solve, jobs))
    summary: dict[str, Any] = {}
    for mode in ("arm_fixed_lift", "arm_lift"):
        summary[mode] = {}
        for distance in standoffs:
            selected = [item for item in results if item["standoff_m"] == distance]
            summary[mode][str(distance)] = {
                "reachable": sum(item[mode]["reachable"] for item in selected),
                "total": len(selected),
            }
    payload = {"summary": summary, "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

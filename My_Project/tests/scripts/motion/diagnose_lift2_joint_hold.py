#!/usr/bin/env python3
"""Record real Lift2 joint-drive behavior during one-arm position motion.

This is a diagnostic utility, not another motion implementation.  It invokes
IsaacLift2Runtime.move_to_joint_positions(), records the actual PhysX position
targets after every simulation step, and writes raw samples plus a summary.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--task-file", default=str(PROJECT_ROOT / "robolab/tasks/apple_plate.py")
    )
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "outputs/joint_hold_diagnosis"))
    parser.add_argument("--arm", choices=("0", "1"), default="0")
    parser.add_argument("--joint-index", type=int, default=0)
    parser.add_argument("--joint-delta", type=float, default=-0.4)
    parser.add_argument("--max-steps", type=int, default=240)
    parser.add_argument("--settle-steps", type=int, default=10)
    parser.add_argument(
        "--post-settle-steps",
        type=int,
        default=60,
        help="Additional hold steps after the public motion returns.",
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--registration-decimation", type=int, default=8)
    from isaaclab.app import AppLauncher

    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    # Keep the environment launch identical to the final acceptance runner.
    # The task owns camera sensors even though this diagnostic does not save RGB.
    args.enable_cameras = True
    return args


def _summary(samples: list[dict[str, object]], commanded_arm: int) -> dict[str, object]:
    if not samples:
        return {"sample_count": 0}
    first = samples[0]
    last = samples[-1]
    position = np.asarray([sample["position"] for sample in samples], dtype=np.float64)
    target = np.asarray([sample["position_target"] for sample in samples], dtype=np.float64)
    error = target - position
    velocity = np.asarray([sample["velocity"] for sample in samples], dtype=np.float64)
    estimate = np.asarray(
        [sample["estimated_pd_effort"] for sample in samples], dtype=np.float64
    )
    limit = np.asarray(first["effort_limit"], dtype=np.float64)
    joint_names = list(first["joint_names"])
    active_prefix = "left_joint" if commanded_arm == 0 else "right_joint"
    auxiliary_prefix = "right_joint" if commanded_arm == 0 else "left_joint"
    active = [
        index
        for index, name in enumerate(joint_names)
        if name.startswith(active_prefix) and name[-2:] in {"11", "12", "13", "14", "15", "16", "21", "22", "23", "24", "25", "26"}
    ]
    auxiliary = [
        index
        for index, name in enumerate(joint_names)
        if name.startswith(auxiliary_prefix) and name[-2:] in {"11", "12", "13", "14", "15", "16", "21", "22", "23", "24", "25", "26"}
    ]
    if len(active) != 6 or len(auxiliary) != 6:
        raise RuntimeError(
            f"Expected six active and auxiliary arm joints, got {active}, {auxiliary}"
        )
    return {
        "sample_count": len(samples),
        "joint_names": joint_names,
        "active_joint_indices": active,
        "auxiliary_joint_indices": auxiliary,
        "active_arm_max_target_error_rad": float(np.max(np.abs(error[:, active]))),
        "auxiliary_arm_max_target_error_rad": float(np.max(np.abs(error[:, auxiliary]))),
        "auxiliary_arm_max_position_drift_rad": float(
            np.max(np.abs(position[:, auxiliary] - position[0, auxiliary]))
        ),
        "auxiliary_arm_max_velocity_rad_s": float(np.max(np.abs(velocity[:, auxiliary]))),
        "auxiliary_arm_max_estimated_effort_nm": float(
            np.max(np.abs(estimate[:, auxiliary]))
        ),
        "auxiliary_arm_final_target_error_rad": float(
            np.max(np.abs(error[-1, auxiliary]))
        ),
        "auxiliary_arm_final_velocity_rad_s": float(
            np.max(np.abs(velocity[-1, auxiliary]))
        ),
        "auxiliary_arm_effort_limit_nm": limit[auxiliary].tolist(),
        "initial_position": first["position"],
        "final_position": last["position"],
        "final_target": last["position_target"],
    }


def main() -> int:
    args = _parse_args()
    from isaaclab.app import AppLauncher

    simulation_app = AppLauncher(args).app
    runtime = None
    try:
        from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime
        from robolab.core.task.task_utils import load_task_from_file
        from robolab.registrations.full_scene import register_full_scene_envs

        output_dir = Path(args.output_dir).expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        os.environ["LYT_OUTPUT_DIR"] = str(output_dir)
        task_file = Path(args.task_file).expanduser().resolve()
        load_task_from_file(str(task_file))
        generated = register_full_scene_envs(
            task=str(task_file),
            action_mode="joint_position",
            decimation=args.registration_decimation,
        )
        configure_lift2_runtime(
            generated[task_file.stem], device=args.device, renderer="realtime"
        )
        runtime = IsaacLift2Runtime(enable_render=False, camera_warmup_steps=0)
        runtime.reset(seed=args.seed)

        arm = int(args.arm)
        if not 0 <= args.joint_index < 6:
            raise ValueError("joint-index must be in [0, 5]")
        before = runtime.get_joint_positions()
        target = before.copy()
        target[4 + arm * 6 + args.joint_index] += args.joint_delta
        if args.post_settle_steps < 0:
            raise ValueError("post-settle-steps must be non-negative")
        runtime.start_joint_control_trace(
            max_samples=args.max_steps + args.post_settle_steps + 2
        )
        reached = runtime.move_to_joint_positions(
            target, max_steps=args.max_steps, settle_steps=args.settle_steps
        )
        # Deliberately use the existing hold path: this adds no custom
        # controller and shows whether the measured drift is transient.
        runtime._settle_robot(args.post_settle_steps)
        samples = runtime.stop_joint_control_trace()
        result = {
            "commanded_arm": arm,
            "commanded_joint_index": args.joint_index,
            "commanded_joint_delta_rad": args.joint_delta,
            "post_settle_steps": args.post_settle_steps,
            "move_returned": bool(reached),
            "summary": _summary(samples, arm),
            "samples": samples,
        }
        path = output_dir / "lift2_joint_hold_diagnosis.json"
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result["summary"], indent=2))
        print(f"Wrote diagnostic: {path}")
        return 0 if reached else 1
    finally:
        if runtime is not None:
            runtime.close()
        simulation_app.close()


if __name__ == "__main__":
    raise SystemExit(main())

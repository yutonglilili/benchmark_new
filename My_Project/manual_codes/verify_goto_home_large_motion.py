"""Deterministically verify the public Lift2 go-home Tool on the left arm.

This file is executed by ``evaluate_lift2.py --code-file``.  It deliberately
uses only the Tool API exposed to CaP-X/ASPIRE, never the private runtime.
"""

import json
import time

import numpy as np


ARM = 0
ARM_SLICE = slice(4, 10)
TEST_JOINT_INDEX = 4  # left_joint11 in the public 20D joint order
TEST_JOINT_TARGET_RAD = 0.8
MIN_REQUIRED_DISPLACEMENT_RAD = 0.5
HOME_TOLERANCE_RAD = 0.01


def _joint_state():
    joints = np.asarray(get_current_joint_positions(), dtype=float).reshape(20)
    if not np.all(np.isfinite(joints)):
        raise RuntimeError("get_current_joint_positions returned a non-finite value")
    return joints


def _timed_call(function, *args, **kwargs):
    started = time.perf_counter()
    result = function(*args, **kwargs)
    return result, time.perf_counter() - started


# Establish a measured home baseline through the same public Tool under test.
initial = _joint_state()
initial_home_result, initial_home_duration_s = _timed_call(
    goto_home_joint_position,
    arm=ARM,
    max_steps=300,
    settle_steps=10,
)
home_baseline = _joint_state()
if not initial_home_result:
    raise RuntimeError(
        "Initial goto_home_joint_position returned False; inspect its Tool trace"
    )

# Move only left_joint11 by a large, legal amount.  Every other entry is copied
# from the measured state so the full-joint public Tool receives no hidden goal.
displacement_target = home_baseline.copy()
displacement_target[TEST_JOINT_INDEX] = TEST_JOINT_TARGET_RAD
move_result, move_duration_s = _timed_call(
    move_to_joint_positions,
    displacement_target,
    max_steps=180,
    settle_steps=10,
)
displaced = _joint_state()
measured_displacement_rad = abs(
    float(displaced[TEST_JOINT_INDEX] - home_baseline[TEST_JOINT_INDEX])
)
if measured_displacement_rad < MIN_REQUIRED_DISPLACEMENT_RAD:
    raise RuntimeError(
        "The setup motion did not produce a large arm displacement: "
        f"move_result={move_result}, measured={measured_displacement_rad:.6f} rad"
    )

# This is the actual regression check: a substantially displaced arm must move
# back to the measured home baseline through the public single-arm Tool.
home_result, home_duration_s = _timed_call(
    goto_home_joint_position,
    arm=ARM,
    max_steps=300,
    settle_steps=10,
)
after_home = _joint_state()
home_error = after_home[ARM_SLICE] - home_baseline[ARM_SLICE]
max_home_error_rad = float(np.max(np.abs(home_error)))

report = {
    "arm": ARM,
    "joint_name": "left_joint11",
    "initial_joint_rad": float(initial[TEST_JOINT_INDEX]),
    "baseline_joint_rad": float(home_baseline[TEST_JOINT_INDEX]),
    "commanded_displacement_target_rad": TEST_JOINT_TARGET_RAD,
    "displaced_joint_rad": float(displaced[TEST_JOINT_INDEX]),
    "measured_displacement_rad": measured_displacement_rad,
    "initial_home_result": bool(initial_home_result),
    "initial_home_duration_s": initial_home_duration_s,
    "move_result": bool(move_result),
    "move_duration_s": move_duration_s,
    "home_result": bool(home_result),
    "home_duration_s": home_duration_s,
    "home_baseline_arm_rad": home_baseline[ARM_SLICE].tolist(),
    "after_home_arm_rad": after_home[ARM_SLICE].tolist(),
    "home_error_rad": home_error.tolist(),
    "max_home_error_rad": max_home_error_rad,
    "home_tolerance_rad": HOME_TOLERANCE_RAD,
    "passed": bool(home_result and max_home_error_rad <= HOME_TOLERANCE_RAD),
}
print("MANUAL_GO_HOME_RESULT=" + json.dumps(report, sort_keys=True))

if not report["passed"]:
    raise RuntimeError(
        "Public goto_home_joint_position failed after a verified large motion: "
        f"result={home_result}, max_error={max_home_error_rad:.6f} rad, "
        f"duration={home_duration_s:.3f} s"
    )

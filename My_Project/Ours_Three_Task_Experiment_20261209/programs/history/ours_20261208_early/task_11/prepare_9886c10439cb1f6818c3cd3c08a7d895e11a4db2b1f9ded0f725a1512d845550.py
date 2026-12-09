"""Extract one recorded Lift2 navigate_relative context into the declared input.

The recorded request, the recorded base pose before and after the call and the
recorded tolerances are copied verbatim; the recorded world goal pose is
deliberately withheld because it is the answer the candidate must recompute.
"""
import numpy as np

try:  # published public signal that one observation lacks required inputs
    from ours_public_api import InputUnavailable
except ImportError:  # keep the same ValueError base if the module is absent
    class InputUnavailable(ValueError):
        pass


def _observation(context):
    if not isinstance(context, dict):
        raise ValueError("decoded public context must be an object")
    if context.get("operation") not in (None, "navigate_relative"):
        raise ValueError("context operation is not navigate_relative")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise ValueError("navigate_relative context has no decoded observation mapping")
    return observation


def _pose3(value, label):
    array = np.asarray(value, dtype=np.float64).reshape(-1)
    if array.shape != (3,) or not np.isfinite(array).all():
        raise ValueError("recorded " + label + " is not a finite (x, y, yaw) pose")
    return [float(array[0]), float(array[1]), float(array[2])]


def _number(value, label):
    number = float(value)
    if not np.isfinite(number):
        raise ValueError("recorded " + label + " is not finite")
    return number


def prepare_inputs(context):
    observation = _observation(context)
    planner = observation.get("planner")
    if not isinstance(planner, dict) or "start_pose" not in planner:
        raise InputUnavailable("recorded planner block has no start_pose")
    delta = observation.get("requested_local_delta")
    tolerances = observation.get("requested_tolerances")
    if not isinstance(delta, dict) or not isinstance(tolerances, dict):
        raise ValueError("recorded request has no local delta or tolerances")
    if "final_pose" not in observation:
        raise InputUnavailable("recorded observation has no final_pose")
    xy_tolerance = _number(tolerances["xy_m"], "xy_m tolerance")
    yaw_tolerance = _number(tolerances["yaw_rad"], "yaw_rad tolerance")
    if xy_tolerance <= 0.0 or yaw_tolerance <= 0.0:
        raise ValueError("recorded stopping tolerances are not positive")
    return {
        "base_pose_world": _pose3(planner["start_pose"], "start_pose"),
        "requested_local_delta": {
            "forward_m": _number(delta["forward_m"], "forward_m"),
            "lateral_m": _number(delta["lateral_m"], "lateral_m"),
            "delta_yaw": _number(delta["delta_yaw"], "delta_yaw"),
        },
        "achieved_pose_world": _pose3(observation["final_pose"], "final_pose"),
        "xy_tolerance_m": xy_tolerance,
        "yaw_tolerance_rad": yaw_tolerance,
    }

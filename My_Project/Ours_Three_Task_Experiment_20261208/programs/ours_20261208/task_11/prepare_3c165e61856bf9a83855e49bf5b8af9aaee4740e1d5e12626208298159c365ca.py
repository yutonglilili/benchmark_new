"""Extract one recorded Lift2 navigate_relative context into the declared input.

The recorded request, the recorded base pose before and after the call and the
recorded tolerances are copied verbatim; the recorded world goal pose is
deliberately withheld because it is the answer the candidate must recompute.
"""
import numpy as np

try:
    from ours_public_api import InputUnavailable
except ImportError:  # same ValueError base if the published module is absent
    class InputUnavailable(ValueError):
        pass


def _observation(context):
    if not isinstance(context, dict):
        raise InputUnavailable("decoded public context must be an object")
    if context.get("operation") not in (None, "navigate_relative"):
        raise InputUnavailable("context operation is not navigate_relative")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("navigate_relative context has no decoded observation mapping")
    return observation


def _pose3(value, label):
    try:
        array = np.asarray(value, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + label + " is not numeric")
    if array.shape != (3,) or not np.isfinite(array).all():
        raise InputUnavailable("recorded " + label + " is not a finite (x, y, yaw) pose")
    return [float(array[0]), float(array[1]), float(array[2])]


def _scalar(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InputUnavailable("recorded " + label + " is not numeric")
    if not np.isfinite(number):
        raise InputUnavailable("recorded " + label + " is not finite")
    return number


def prepare_inputs(context):
    observation = _observation(context)
    planner = observation.get("planner")
    if not isinstance(planner, dict) or "start_pose" not in planner:
        raise InputUnavailable("recorded planner block has no start_pose")
    delta = observation.get("requested_local_delta")
    tolerances = observation.get("requested_tolerances")
    if not isinstance(delta, dict) or not isinstance(tolerances, dict):
        raise InputUnavailable("recorded request has no local delta or tolerances")
    if "final_pose" not in observation:
        raise InputUnavailable("recorded observation has no final_pose")
    for key in ("forward_m", "lateral_m", "delta_yaw"):
        if key not in delta:
            raise InputUnavailable("recorded local delta lacks " + key)
    for key in ("xy_m", "yaw_rad"):
        if key not in tolerances:
            raise InputUnavailable("recorded tolerances lack " + key)
    xy_tolerance = _scalar(tolerances["xy_m"], "xy tolerance")
    yaw_tolerance = _scalar(tolerances["yaw_rad"], "yaw tolerance")
    if xy_tolerance <= 0.0 or yaw_tolerance <= 0.0:
        raise InputUnavailable("recorded tolerances are not positive")
    return {
        "base_pose_world": _pose3(planner["start_pose"], "start_pose"),
        "requested_local_delta": {
            "forward_m": _scalar(delta["forward_m"], "forward_m"),
            "lateral_m": _scalar(delta["lateral_m"], "lateral_m"),
            "delta_yaw": _scalar(delta["delta_yaw"], "delta_yaw"),
        },
        "achieved_pose_world": _pose3(observation["final_pose"], "final_pose"),
        "xy_tolerance_m": xy_tolerance,
        "yaw_tolerance_rad": yaw_tolerance,
    }

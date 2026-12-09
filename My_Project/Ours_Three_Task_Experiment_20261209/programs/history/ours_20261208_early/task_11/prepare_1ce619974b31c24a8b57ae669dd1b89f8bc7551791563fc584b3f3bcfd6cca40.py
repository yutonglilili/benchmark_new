"""Extract one recorded Lift2 navigate_relative record into the declared input.

The recorded base pose before the call, the recorded local request, the recorded
base pose after the call and the recorded tolerances are copied verbatim. The
world goal pose and every reported error are deliberately withheld because they
are the quantities under evaluation. A record whose residual cannot be expressed
as one bounded local adjustment is an unavailable input, not a candidate
rejection.
"""
import math

import numpy as np

try:  # published public signal that one observation lacks required inputs
    from ours_public_api import InputUnavailable
except ImportError:  # keep the same ValueError base if the module is absent
    class InputUnavailable(ValueError):
        pass

MAX_TRANSLATION_PER_CALL_M = 1.0
MAX_YAW_PER_CALL_RAD = math.pi / 4.0
RESIDUAL_SLACK_M = 1e-09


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
    if not math.isfinite(number):
        raise InputUnavailable("recorded " + label + " is not finite")
    return number


def _wrap(angle):
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle <= -math.pi:
        angle += 2.0 * math.pi
    return angle


def _residual(base, delta, achieved):
    cos_yaw, sin_yaw = math.cos(base[2]), math.sin(base[2])
    goal_x = base[0] + delta["forward_m"] * cos_yaw - delta["lateral_m"] * sin_yaw
    goal_y = base[1] + delta["forward_m"] * sin_yaw + delta["lateral_m"] * cos_yaw
    goal_yaw = _wrap(base[2] + delta["delta_yaw"])
    offset_x = goal_x - achieved[0]
    offset_y = goal_y - achieved[1]
    cos_ach, sin_ach = math.cos(achieved[2]), math.sin(achieved[2])
    return (offset_x * cos_ach + offset_y * sin_ach,
            -offset_x * sin_ach + offset_y * cos_ach,
            _wrap(goal_yaw - achieved[2]))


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
    base = _pose3(planner["start_pose"], "start_pose")
    achieved = _pose3(observation["final_pose"], "final_pose")
    request = {
        "forward_m": _scalar(delta["forward_m"], "forward_m"),
        "lateral_m": _scalar(delta["lateral_m"], "lateral_m"),
        "delta_yaw": _scalar(delta["delta_yaw"], "delta_yaw"),
    }
    forward, lateral, delta_yaw = _residual(base, request, achieved)
    limit = MAX_TRANSLATION_PER_CALL_M + RESIDUAL_SLACK_M
    if (abs(forward) > limit or abs(lateral) > limit
            or abs(delta_yaw) > MAX_YAW_PER_CALL_RAD + RESIDUAL_SLACK_M):
        raise InputUnavailable("recorded residual does not fit one bounded local adjustment")
    return {
        "base_pose_world": base,
        "requested_local_delta": request,
        "achieved_pose_world": achieved,
        "xy_tolerance_m": xy_tolerance,
        "yaw_tolerance_rad": yaw_tolerance,
        "max_translation_per_call_m": MAX_TRANSLATION_PER_CALL_M,
        "max_yaw_per_call_rad": MAX_YAW_PER_CALL_RAD,
    }

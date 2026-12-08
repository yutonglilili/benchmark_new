"""Decode one recorded lift2.navigate_to_pose context into the frozen docking-audit input.

Only recorded public values are copied: the requested world goal pose from the
recorded call argument, the reported final base pose, the reported success /
goal-reached / movement flags and the recorded distance from the requested goal.
Nothing is re-measured, repaired or defaulted; a context that did not record a
finite goal pose, final pose or distance is refused instead of being filled with
an invented value.
"""
import math

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "navigate_to_pose"


def _argument(context, name, position):
    kwargs = context.get("kwargs") or {}
    if isinstance(kwargs, dict) and name in kwargs:
        return kwargs[name]
    args = context.get("args") or []
    if isinstance(args, (list, tuple)) and len(args) > position:
        return args[position]
    return None


def _pose(value, field):
    """Recorded (x, y, yaw) triple in world metres/radians, copied unchanged."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise InputUnavailable("recorded " + field + " is not a 3-value (x, y, yaw) pose")
    numbers = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise InputUnavailable("recorded " + field + " contains a non-numeric entry")
        number = float(item)
        if not math.isfinite(number):
            raise InputUnavailable("recorded " + field + " contains a non-finite entry")
        numbers.append(number)
    return numbers


def _distance(observation):
    value = observation.get("distance_from_requested_goal_m")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputUnavailable("recorded distance_from_requested_goal_m is missing or not numeric")
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise InputUnavailable("recorded distance_from_requested_goal_m is not a finite nonnegative distance")
    return number


def _flag(observation, name):
    value = observation.get(name)
    if not isinstance(value, bool):
        raise InputUnavailable("recorded " + name + " is missing or not a boolean")
    return value


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("recorded " + OPERATION + " result is not a mapping")
    requested = _pose(_argument(context, "pose_2d", 0), "pose_2d")
    final = _pose(observation.get("final_pose"), "final_pose")
    return {
        "goal_x": requested[0],
        "goal_y": requested[1],
        "goal_yaw": requested[2],
        "final_x": final[0],
        "final_y": final[1],
        "final_yaw": final[2],
        "reported_success": _flag(observation, "success"),
        "reported_requested_goal_reached": _flag(observation, "requested_goal_reached"),
        "movement_performed": _flag(observation, "movement_performed"),
        "reported_distance_from_requested_goal_m": _distance(observation),
    }

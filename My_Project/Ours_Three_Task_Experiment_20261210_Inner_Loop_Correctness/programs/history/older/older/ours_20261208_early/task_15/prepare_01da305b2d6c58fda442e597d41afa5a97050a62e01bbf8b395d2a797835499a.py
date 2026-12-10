"""Decode one recorded lift2.navigate_relative context into the frozen audit input.

Only recorded public values are copied: the recorded call arguments, the
recorded requested (x, y, yaw) goal pose, the recorded final base pose, the
recorded requested tolerances, the recorded planner holding_payload flag, the
recorded success / failure_code flags and the recorded reported errors.
Nothing is re-measured, repaired or defaulted: a context that did not record a
finite pose, delta or tolerance is refused instead of being filled in.
"""
import math

try:  # published public signal, shared with the Host
    from ours_public_api import InputUnavailable
except ImportError:  # offline copy so the preparer stays importable on its own
    class InputUnavailable(ValueError):
        pass

OPERATION = "navigate_relative"


def _argument(context, name, position):
    kwargs = context.get("kwargs") or {}
    if isinstance(kwargs, dict) and name in kwargs:
        return kwargs[name]
    args = context.get("args") or []
    if isinstance(args, (list, tuple)) and len(args) > position:
        return args[position]
    return None


def _number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputUnavailable("recorded " + field + " is missing or not numeric")
    number = float(value)
    if not math.isfinite(number):
        raise InputUnavailable("recorded " + field + " is not finite")
    return number


def _optional_number(mapping, field):
    if not isinstance(mapping, dict) or field not in mapping or mapping[field] is None:
        return None
    return _number(mapping[field], field)


def _pose(value, field):
    """Recorded (x, y, yaw) triple in world metres/radians, copied unchanged."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise InputUnavailable("recorded " + field + " is not a 3-value (x, y, yaw) pose")
    return tuple(_number(item, field) for item in value)


def _flag(mapping, field):
    value = mapping.get(field)
    if not isinstance(value, bool):
        raise InputUnavailable("recorded " + field + " is missing or not a boolean")
    return value


def _failure_code(observation):
    value = observation.get("failure_code")
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise InputUnavailable("recorded failure_code is not a nonempty string or null")
    return value


def prepare_inputs(context):
    if not isinstance(context, dict):
        raise InputUnavailable("public context must be an object")
    if context.get("operation") != OPERATION:
        raise InputUnavailable("context is not a recorded " + OPERATION + " call")
    observation = context.get("observation")
    if not isinstance(observation, dict):
        raise InputUnavailable("recorded " + OPERATION + " result is not a mapping")
    planner = observation.get("planner") if isinstance(observation.get("planner"), dict) else {}

    delta = observation.get("requested_local_delta")
    forward = _argument(context, "forward_m", 0)
    if forward is None and isinstance(delta, dict):
        forward = delta.get("forward_m")
    lateral = _argument(context, "lateral_m", 1)
    if lateral is None and isinstance(delta, dict):
        lateral = delta.get("lateral_m")
    delta_yaw = _argument(context, "delta_yaw", 2)
    if delta_yaw is None and isinstance(delta, dict):
        delta_yaw = delta.get("delta_yaw")

    goal = observation.get("requested_goal_pose")
    if goal is None:
        goal = planner.get("requested_goal_pose")
    goal_pose = _pose(goal, "requested_goal_pose")
    final_pose = _pose(observation.get("final_pose"), "final_pose")

    tolerances = observation.get("requested_tolerances")
    if not isinstance(tolerances, dict):
        tolerances = {"xy_m": planner.get("stop_xy_tolerance"),
                      "yaw_rad": planner.get("stop_yaw_tolerance")}

    return {
        "final_x": final_pose[0],
        "final_y": final_pose[1],
        "final_yaw_rad": final_pose[2],
        "goal_x": goal_pose[0],
        "goal_y": goal_pose[1],
        "goal_yaw_rad": goal_pose[2],
        "requested_forward_m": _number(forward, "forward_m"),
        "requested_lateral_m": _number(lateral, "lateral_m"),
        "requested_delta_yaw_rad": _number(delta_yaw, "delta_yaw"),
        "tolerance_xy_m": _number(tolerances.get("xy_m"), "requested_tolerances.xy_m"),
        "tolerance_yaw_rad": _number(tolerances.get("yaw_rad"), "requested_tolerances.yaw_rad"),
        "reported_success": _flag(observation, "success"),
        "holding_payload": _flag(planner, "holding_payload") if isinstance(planner.get("holding_payload"), bool) else _flag(observation, "holding_payload"),
        "reported_failure_code": _failure_code(observation),
        "reported_position_error_m": _optional_number(observation, "final_position_error_m"),
        "reported_yaw_error_rad": _optional_number(observation, "final_yaw_error_rad"),
    }

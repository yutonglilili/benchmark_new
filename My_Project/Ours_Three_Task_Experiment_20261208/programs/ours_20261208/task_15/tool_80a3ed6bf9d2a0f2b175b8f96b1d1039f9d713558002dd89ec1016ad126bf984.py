"""Candidate 01 - scalar (math only) docking audit of one recorded navigate_to_pose result.

Recomputes the world-frame planar / yaw residual between the recorded requested
goal pose and the recorded reported final base pose, expresses it in the
robot-local ``navigate_relative`` frame (+forward, +left lateral, +left yaw),
measures the agreement with the recorded ``distance_from_requested_goal_m`` and
emits the two documented verdicts (fine docking required under the default
0.01 m / 3 deg tolerances, single-call admissible under the 1 m / 45 deg
per-call limits).

Pure scalar arithmetic: every rotation term is expanded with explicit
``math.cos`` / ``math.sin`` calls and the yaw residual is canonicalised to
(-pi, pi] with an exact floating-point remainder, so no array library is used
and no state is shared between calls.
"""

from __future__ import annotations

import math

# Documented navigate_relative numbers (frozen contract, not tunables).
FINAL_XY_TOLERANCE_M = 0.01
FINAL_YAW_TOLERANCE_RAD = 0.05235987755982989  # 3 degrees
CALL_TRANSLATION_LIMIT_M = 1.0
CALL_YAW_LIMIT_RAD = 0.7853981633974483  # 45 degrees

_TWO_PI = 2.0 * math.pi

NUMERIC_FIELDS = ("goal_x", "goal_y", "goal_yaw", "final_x", "final_y", "final_yaw",
                  "reported_distance_from_requested_goal_m")
BOOLEAN_FIELDS = ("reported_success", "reported_requested_goal_reached", "movement_performed")


class InputDataError(ValueError):
    """Raised for malformed, missing or non-finite recorded values."""


def _transport(value):
    """Unwrap an encoded public dict wrapper if the caller did not decode it."""
    if isinstance(value, dict) and value.get("__ours_type__") == "dict":
        return {k: _transport(v) for k, v in value.get("items", {}).items()}
    if isinstance(value, dict) and value.get("__ours_type__") == "float":
        return float(value["value"])
    if isinstance(value, list):
        return [_transport(v) for v in value]
    return value


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputDataError("%s must be a plain finite number" % name)
    out = float(value)
    if not math.isfinite(out):
        raise InputDataError("%s must be finite" % name)
    return out


def _boolean(value, name):
    if not isinstance(value, bool):
        raise InputDataError("%s must be a recorded boolean" % name)
    return value


def _wrap_to_pi(angle):
    """Canonical yaw in (-pi, pi]. Zero maps to 0, +pi maps to +pi."""
    reduced = math.fmod(angle + math.pi, _TWO_PI)
    if reduced <= 0.0:
        reduced += _TWO_PI
    return reduced - math.pi


def _audit(values):
    dx = values["goal_x"] - values["final_x"]
    dy = values["goal_y"] - values["final_y"]
    yaw = values["final_yaw"]

    residual_xy = math.hypot(dx, dy)
    residual_yaw = _wrap_to_pi(values["goal_yaw"] - values["final_yaw"])

    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    forward = dx * cos_yaw + dy * sin_yaw
    lateral = -dx * sin_yaw + dy * cos_yaw
    translation = math.hypot(forward, lateral)

    distance_error = abs(values["reported_distance_from_requested_goal_m"] - residual_xy)

    fine = bool(residual_xy > FINAL_XY_TOLERANCE_M
                or abs(residual_yaw) > FINAL_YAW_TOLERANCE_RAD)
    admissible = bool(translation <= CALL_TRANSLATION_LIMIT_M
                      and abs(residual_yaw) <= CALL_YAW_LIMIT_RAD)

    return {
        "residual_xy_m": float(residual_xy),
        "residual_yaw_rad": float(residual_yaw),
        "correction_forward_m": float(forward),
        "correction_lateral_m": float(lateral),
        "correction_delta_yaw_rad": float(residual_yaw),
        "correction_translation_m": float(translation),
        "reported_distance_error_m": float(distance_error),
        "fine_docking_required": fine,
        "single_call_admissible": admissible,
    }


def _reject(reason):
    return {"error": "unusable_navigation_result", "reason": reason}


def run(inputs):
    raw = _transport(inputs)
    if not isinstance(raw, dict):
        return _reject("recorded navigate_to_pose context is not a mapping of recorded values")

    missing = [name for name in (*NUMERIC_FIELDS, *BOOLEAN_FIELDS) if name not in raw]
    if missing:
        return _reject("recorded navigation result is missing required values: "
                       + ", ".join(missing))

    values = {}
    try:
        for name in NUMERIC_FIELDS:
            values[name] = _number(raw[name], name)
        for name in BOOLEAN_FIELDS:
            values[name] = _boolean(raw[name], name)
    except InputDataError as exc:
        return _reject("recorded navigation result is unusable: %s" % exc)

    if values["reported_distance_from_requested_goal_m"] < 0.0:
        return _reject("recorded distance_from_requested_goal_m is negative, so the "
                       "recorded navigation result cannot be audited")

    try:
        result = _audit(values)
    except (ValueError, OverflowError) as exc:
        return _reject("recorded navigation result cannot be audited: %s" % exc)

    for name, value in result.items():
        if isinstance(value, float) and not math.isfinite(value):
            return _reject("audited value %s is not finite" % name)
    return result

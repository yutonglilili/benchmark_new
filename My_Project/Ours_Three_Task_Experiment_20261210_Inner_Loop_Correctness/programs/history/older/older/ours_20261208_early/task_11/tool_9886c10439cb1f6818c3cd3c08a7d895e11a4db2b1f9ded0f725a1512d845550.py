"""Candidate 01 - scalar closed-form planar SE(2) composition and inversion.

Method (no matrix algebra, no vector algebra; one trigonometric evaluation per
heading):

    goal_x   = x_b + cos(yaw_b) * forward_m - sin(yaw_b) * lateral_m
    goal_y   = y_b + sin(yaw_b) * forward_m + cos(yaw_b) * lateral_m
    goal_yaw = wrap(yaw_b + delta_yaw)

    dx, dy   = goal_x - x_a, goal_y - y_a
    forward  =  cos(yaw_a) * dx + sin(yaw_a) * dy        (projection on achieved +X)
    lateral  = -sin(yaw_a) * dx + cos(yaw_a) * dy        (projection on achieved +Y)
    dyaw     = wrap(goal_yaw - yaw_a)

The planar residual distance is the norm of the translation of
inv(achieved) * goal, which equals the norm of (dx, dy) because a planar
rotation preserves length; the heading residual is the magnitude of the wrapped
heading difference.  Angles are wrapped to (-pi, pi].  All arithmetic is float64.
"""

import math

_TWO_PI = 2.0 * math.pi


# --------------------------------------------------------------------------- #
# transport decoding (public values may arrive wrapped or already decoded)     #
# --------------------------------------------------------------------------- #
def _npy(payload):
    import base64
    import io

    import numpy as np

    data = base64.b64decode(payload["npy"], validate=True)
    return np.load(io.BytesIO(data), allow_pickle=False)


def _restore(value):
    """Recursively unwrap the public replay codec transport envelope."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return _restore(_npy(value).tolist())
        if kind == "float":
            return float(value["value"])
        if kind in ("list", "tuple"):
            return [_restore(item) for item in value["items"]]
        if kind == "dict":
            return {key: _restore(item) for key, item in value["items"].items()}
        if "__ours_array__" in value:
            return [_restore(item) for item in value["items"]]
        if "__ours_tuple__" in value:
            return [_restore(item) for item in value["__ours_tuple__"]]
        return {key: _restore(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_restore(item) for item in value]
    return value


def _number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("recorded " + label + " is not numeric") from exc
    if not math.isfinite(number):
        raise ValueError("recorded " + label + " is not finite")
    return number


def _pose(value, label):
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        items = list(value)
    else:
        raise ValueError("recorded " + label + " is not a pose triple")
    if len(items) != 3:
        raise ValueError("recorded " + label + " has the wrong length")
    return tuple(_number(item, label) for item in items)


def _wrap(angle):
    """Wrap an angle in radians to the half-open-closed interval (-pi, pi]."""
    wrapped = (float(angle) + math.pi) % _TWO_PI - math.pi
    if wrapped <= -math.pi:
        wrapped = math.pi
    return wrapped


def _zero_clean(value):
    value = float(value)
    return 0.0 if value == 0.0 else value


# --------------------------------------------------------------------------- #
# entry point                                                                 #
# --------------------------------------------------------------------------- #
def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be the declared object")
    data = _restore(inputs)

    base = _pose(data["base_pose_world"], "base_pose_world")
    achieved = _pose(data["achieved_pose_world"], "achieved_pose_world")

    request = data["requested_local_delta"]
    if not isinstance(request, dict):
        raise ValueError("recorded requested_local_delta is not an object")
    forward_m = _number(request["forward_m"], "requested_local_delta.forward_m")
    lateral_m = _number(request["lateral_m"], "requested_local_delta.lateral_m")
    delta_yaw = _number(request["delta_yaw"], "requested_local_delta.delta_yaw")

    xy_tolerance = _number(data["xy_tolerance_m"], "xy_tolerance_m")
    yaw_tolerance = _number(data["yaw_tolerance_rad"], "yaw_tolerance_rad")
    if not xy_tolerance > 0.0:
        raise ValueError("recorded xy_tolerance_m must be positive")
    if not yaw_tolerance > 0.0:
        raise ValueError("recorded yaw_tolerance_rad must be positive")

    x_b, y_b, yaw_b = base
    x_a, y_a, yaw_a = achieved

    cos_b = math.cos(yaw_b)
    sin_b = math.sin(yaw_b)
    goal_x = x_b + cos_b * forward_m - sin_b * lateral_m
    goal_y = y_b + sin_b * forward_m + cos_b * lateral_m
    goal_yaw = _wrap(yaw_b + delta_yaw)

    dx = goal_x - x_a
    dy = goal_y - y_a
    cos_a = math.cos(yaw_a)
    sin_a = math.sin(yaw_a)
    forward = cos_a * dx + sin_a * dy
    lateral = -sin_a * dx + cos_a * dy
    delta = _wrap(goal_yaw - yaw_a)

    xy_error = math.hypot(dx, dy)
    yaw_error = abs(delta)
    within = 1 if (xy_error <= xy_tolerance and yaw_error <= yaw_tolerance) else 0

    return {
        "requested_goal_world": [_zero_clean(goal_x), _zero_clean(goal_y),
                                 _zero_clean(goal_yaw)],
        "achieved_xy_error_m": _zero_clean(xy_error),
        "achieved_yaw_error_rad": _zero_clean(yaw_error),
        "within_tolerance": int(within),
        "corrective_local": [_zero_clean(forward), _zero_clean(lateral),
                             _zero_clean(delta)],
    }

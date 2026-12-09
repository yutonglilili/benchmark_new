"""Candidate 02 - SE(2) homogeneous-matrix composition with NumPy.

Method: build 3x3 homogeneous transforms and multiply them.

    T_goal      = T_base @ T_delta_local          (world goal)
    T_correct   = inv(T_achieved) @ T_goal        (robot-local correction)
    yaw(T)      = atan2(T[1, 0], T[0, 0])

The residual distance is the Euclidean norm of the translation part of
``T_goal_relative = inv(T_achieved) @ T_goal``; the heading residual uses the
2x2 rotation block.  All numeric work happens in float64.
"""

import math

import numpy as np

_TAU = 2.0 * math.pi
_DTYPE = np.float64


# --------------------------------------------------------------------------- #
# decoding of the public transport wrappers                                   #
# --------------------------------------------------------------------------- #
def _raw_ndarray(payload):
    import base64
    import io

    data = base64.b64decode(payload["npy"], validate=True)
    return np.load(io.BytesIO(data), allow_pickle=False)


def _as_array(value, label, size):
    """Coerce any accepted public form into a float64 vector of ``size``."""
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            value = _raw_ndarray(value)
        elif kind in ("list", "tuple"):
            value = value["items"]
        elif "__ours_array__" in value:
            value = value["items"]
        elif "__ours_tuple__" in value:
            value = value["__ours_tuple__"]
        else:
            raise ValueError("unsupported container for " + label)
    array = np.asarray(value, dtype=_DTYPE).reshape(-1)
    if array.size != size:
        raise ValueError("recorded " + label + " has the wrong length")
    if not np.isfinite(array).all():
        raise ValueError("recorded " + label + " is not finite")
    return array


def _as_number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("non-numeric " + label) from exc
    if not math.isfinite(number):
        raise ValueError("recorded " + label + " is not finite")
    return number


def _as_mapping(value, label):
    if isinstance(value, dict) and value.get("__ours_type__") == "dict":
        return dict(value["items"])
    if isinstance(value, dict):
        return value
    raise ValueError("recorded " + label + " is not an object")


# --------------------------------------------------------------------------- #
# SE(2) helpers                                                               #
# --------------------------------------------------------------------------- #
def _wrap(angle):
    """Wrap an angle to (-pi, pi]."""
    angle = float(angle)
    wrapped = (angle + math.pi) % _TAU - math.pi
    if wrapped <= -math.pi:
        wrapped = math.pi
    return wrapped


def _se2(x, y, theta):
    transform = np.eye(3, dtype=_DTYPE)
    cos_theta = math.cos(theta)
    sin_theta = math.sin(theta)
    transform[0, 0] = cos_theta
    transform[0, 1] = -sin_theta
    transform[1, 0] = sin_theta
    transform[1, 1] = cos_theta
    transform[0, 2] = x
    transform[1, 2] = y
    return transform


def _pose(transform):
    return (float(transform[0, 2]), float(transform[1, 2]),
            _wrap(math.atan2(float(transform[1, 0]), float(transform[0, 0]))))


def _inverse(transform):
    rotation = transform[:2, :2]
    inverse = np.eye(3, dtype=_DTYPE)
    inverse[:2, :2] = rotation.T
    inverse[:2, 2] = -(rotation.T @ transform[:2, 2])
    return inverse


def _clean(value):
    number = float(value)
    return 0.0 if number == 0.0 else number


# --------------------------------------------------------------------------- #
# entry point                                                                 #
# --------------------------------------------------------------------------- #
def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be the declared object")

    base = _as_array(inputs["base_pose_world"], "base_pose_world", 3)
    achieved = _as_array(inputs["achieved_pose_world"], "achieved_pose_world", 3)
    request = _as_mapping(inputs["requested_local_delta"], "requested_local_delta")
    delta = np.array([
        _as_number(request["forward_m"], "requested_local_delta.forward_m"),
        _as_number(request["lateral_m"], "requested_local_delta.lateral_m"),
        _as_number(request["delta_yaw"], "requested_local_delta.delta_yaw"),
    ], dtype=_DTYPE)
    xy_tolerance = _as_number(inputs["xy_tolerance_m"], "xy_tolerance_m")
    yaw_tolerance = _as_number(inputs["yaw_tolerance_rad"], "yaw_tolerance_rad")

    base_tf = _se2(base[0], base[1], base[2])
    delta_tf = _se2(delta[0], delta[1], delta[2])
    achieved_tf = _se2(achieved[0], achieved[1], achieved[2])

    goal_tf = base_tf @ delta_tf
    goal = np.array(_pose(goal_tf), dtype=_DTYPE)

    residual_tf = _inverse(achieved_tf) @ goal_tf
    translation = residual_tf[:2, 2]
    correction = np.array([
        float(translation[0]),
        float(translation[1]),
        _wrap(math.atan2(float(residual_tf[1, 0]), float(residual_tf[0, 0]))),
    ], dtype=_DTYPE)

    xy_error = float(np.hypot(goal[0] - achieved[0], goal[1] - achieved[1]))
    yaw_error = abs(_wrap(goal[2] - achieved[2]))
    within_tolerance = 1 if (xy_error <= xy_tolerance and yaw_error <= yaw_tolerance) else 0

    return {
        "requested_goal_world": np.array([_clean(v) for v in goal], dtype=_DTYPE),
        "achieved_xy_error_m": _clean(xy_error),
        "achieved_yaw_error_rad": _clean(yaw_error),
        "within_tolerance": int(within_tolerance),
        "corrective_local": np.array([_clean(v) for v in correction], dtype=_DTYPE),
    }

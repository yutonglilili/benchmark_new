"""Candidate 03 - planar poses as complex numbers (rotation by unit phasor).

Method: a level-base SE(2) pose is (z, yaw) with z = x + i*y in the complex
plane, so a robot-local translation is a complex multiplication by the unit
phasor exp(i*yaw) and an inverse rotation is a multiplication by its conjugate.

    u0     = cos(yaw0) + i*sin(yaw0)                 (unit phasor of the start pose)
    d      = forward_m + i*lateral_m                 (+real forward, +imag left)
    z_goal = z0 + u0 * d                             (world-frame requested goal)
    goal_yaw = wrap(yaw0 + delta_yaw)

    r      = (z_goal - z1) * conj(u1)                (residual in the achieved base frame)
    position_error = abs(z_goal - z1)
    yaw_error      = |wrap(goal_yaw - yaw1)|
    within_tolerance = position_error <= xy_tolerance_m
                       and yaw_error <= yaw_tolerance_rad
    forward_m = r.real,  lateral_m = r.imag,  delta_yaw = wrap(goal_yaw - yaw1)

Because the achieved-frame residual ``r`` is produced by the conjugate rotation
its real part is exactly the contract's cos/sin projection of the world offset
and its imaginary part the left projection. Units are metres and radians;
angles are wrapped into (-pi, pi].

Unusable input (missing key, non-finite or wrong-length pose, non-positive
tolerance, non-numeric delta) is unavailable evidence: the declared rejection
branch is returned instead of inventing a goal, verdict or command.
"""

import math

_PI = math.pi
_TAU = 2.0 * math.pi

_DELTA_KEYS = ("forward_m", "lateral_m", "delta_yaw")


# --------------------------------------------------------------------------- #
# decoding of the public value forms                                          #
# --------------------------------------------------------------------------- #
def _wrap(angle):
    """Wrap an angle in radians into (-pi, pi]."""
    wrapped = (float(angle) + _PI) % _TAU - _PI
    return _PI if wrapped <= -_PI else wrapped


def _phasor(angle):
    """Unit complex number exp(i*angle)."""
    return complex(math.cos(angle), math.sin(angle))


def _flatten(value, label):
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind in ("list", "tuple"):
            value = value.get("items")
        elif "__ours_array__" in value or "__ours_tuple__" in value:
            value = value.get("items", value.get("__ours_tuple__"))
        elif kind == "ndarray":
            raise ValueError("recorded " + label + " needs a decoded array value")
        else:
            raise ValueError("recorded " + label + " is not a sequence")
    if isinstance(value, (str, bytes)):
        raise ValueError("recorded " + label + " is not a numeric sequence")
    if isinstance(value, (list, tuple)):
        return list(value)
    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        listed = tolist()
        if isinstance(listed, (list, tuple)):
            return list(listed)
    try:
        return list(value)
    except TypeError as exc:
        raise ValueError("recorded " + label + " is not a sequence") from exc


def _real(value, label):
    if isinstance(value, bool):
        raise ValueError("recorded " + label + " is a boolean, not a number")
    if isinstance(value, dict):
        if value.get("__ours_type__") == "float":
            value = value.get("value")
        else:
            raise ValueError("recorded " + label + " is not a number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("recorded " + label + " is not a number") from exc
    if not math.isfinite(number):
        raise ValueError("recorded " + label + " is not finite")
    return number


def _object(value, label):
    if isinstance(value, dict):
        if value.get("__ours_type__") == "dict":
            inner = value.get("items")
            if not isinstance(inner, dict):
                raise ValueError("recorded " + label + " payload has no object items")
            return inner
        return value
    keys = getattr(value, "keys", None)
    if callable(keys):
        try:
            return {key: value[key] for key in value.keys()}
        except Exception as exc:  # noqa: BLE001
            raise ValueError("recorded " + label + " is not readable as an object") from exc
    raise ValueError("recorded " + label + " is not an object")


def _pose(value, label):
    items = _flatten(value, label)
    if len(items) != 3:
        raise ValueError("recorded " + label + " is not an (x, y, yaw) pose")
    return (_real(items[0], label + ".x"),
            _real(items[1], label + ".y"),
            _real(items[2], label + ".yaw_rad"))


def _clean(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("computed a non-finite value")
    return 0.0 if number == 0.0 else number


# --------------------------------------------------------------------------- #
# entry point                                                                 #
# --------------------------------------------------------------------------- #
def run(inputs):
    base_raw = None
    try:
        fields = _object(inputs, "inputs")
        for key in ("base_pose_world", "requested_local_delta", "achieved_pose_world",
                    "xy_tolerance_m", "yaw_tolerance_rad"):
            if key not in fields:
                raise ValueError("missing required key " + key)
        base_raw = fields["base_pose_world"]
        x0, y0, yaw0 = _pose(base_raw, "base_pose_world")
        x1, y1, yaw1 = _pose(fields["achieved_pose_world"], "achieved_pose_world")
        request = _object(fields["requested_local_delta"], "requested_local_delta")
        missing = [key for key in _DELTA_KEYS if key not in request]
        if missing:
            raise ValueError("recorded requested_local_delta is missing " + ", ".join(missing))
        forward_m = _real(request["forward_m"], "requested_local_delta.forward_m")
        lateral_m = _real(request["lateral_m"], "requested_local_delta.lateral_m")
        delta_yaw = _real(request["delta_yaw"], "requested_local_delta.delta_yaw")
        xy_tolerance = _real(fields["xy_tolerance_m"], "xy_tolerance_m")
        yaw_tolerance = _real(fields["yaw_tolerance_rad"], "yaw_tolerance_rad")
        if xy_tolerance <= 0.0:
            raise ValueError("recorded xy_tolerance_m is not a positive tolerance")
        if yaw_tolerance <= 0.0:
            raise ValueError("recorded yaw_tolerance_rad is not a positive tolerance")
    except (TypeError, ValueError, KeyError, IndexError, OverflowError) as exc:
        rejection = {"error": "unusable navigate_relative evidence: " + str(exc)}
        try:
            rejection["base_pose_world"] = list(_pose(base_raw, "base_pose_world"))
        except (TypeError, ValueError, KeyError, IndexError, OverflowError):
            pass
        return rejection

    z_start = complex(x0, y0)
    z_achieved = complex(x1, y1)

    z_goal = z_start + _phasor(yaw0) * complex(forward_m, lateral_m)
    goal_yaw = _wrap(yaw0 + delta_yaw)

    offset = z_goal - z_achieved
    residual = offset * _phasor(-yaw1)

    position_error = abs(offset)
    yaw_residual = _wrap(goal_yaw - yaw1)
    yaw_error = abs(yaw_residual)

    return {
        "requested_goal_world": {"x": _clean(z_goal.real),
                                 "y": _clean(z_goal.imag),
                                 "yaw_rad": _clean(goal_yaw)},
        "achieved_position_error_m": _clean(position_error),
        "achieved_yaw_error_rad": _clean(yaw_error),
        "within_tolerance": bool(position_error <= xy_tolerance
                                 and yaw_error <= yaw_tolerance),
        "corrective_local_delta": {"forward_m": _clean(residual.real),
                                   "lateral_m": _clean(residual.imag),
                                   "delta_yaw": _clean(yaw_residual)},
    }

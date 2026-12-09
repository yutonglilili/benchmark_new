"""Docking verification for one bounded Lift2 navigate_relative adjustment.

Complex-number planar SE(2) algebra.  A level-base pose (x, y, yaw) is treated
as the complex position z = x + i*y plus a heading yaw.  A robot-local
translation (forward_m, lateral_m) is the complex number d = forward + i*lateral
and is rotated into the world by the start unit phasor u0 = exp(i*yaw0), so the
world goal is z_goal = z0 + u0*d with goal yaw wrap(yaw0 + delta_yaw).  The
residual goal offset is rotated back into the achieved base frame by the
conjugate phasor exp(-i*yaw1); its real part is the forward correction and its
imaginary part the left correction.
"""

import math

_TWO_PI = 2.0 * math.pi
_PI = math.pi


def _wrap(angle):
    """Map an angle in radians into (-pi, pi] (an exact -pi becomes +pi)."""
    w = math.fmod(float(angle), _TWO_PI)
    if w <= -_PI:
        w += _TWO_PI
    elif w > _PI:
        w -= _TWO_PI
    return w + 0.0


def _number(value, name):
    if isinstance(value, bool) or isinstance(value, str) or value is None:
        raise ValueError("%s must be a finite number" % name)
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s must be a finite number" % name)
    if not math.isfinite(f):
        raise ValueError("%s must be finite" % name)
    return f


def _pose(value, name):
    if isinstance(value, (str, bytes, dict)) or value is None:
        raise ValueError("%s must be a sequence of three finite numbers" % name)
    try:
        items = list(value)
    except TypeError:
        raise ValueError("%s must be a sequence of three finite numbers" % name)
    if len(items) != 3:
        raise ValueError("%s must have exactly three components" % name)
    return tuple(_number(item, "%s[%d]" % (name, index))
                 for index, item in enumerate(items))


def _positive_tolerance(value, name, maximum=None):
    f = _number(value, name)
    if f <= 0.0:
        raise ValueError("%s must be strictly positive" % name)
    if maximum is not None and f > maximum:
        raise ValueError("%s must not exceed %r" % (name, maximum))
    return f


def _clamp(value, bound):
    if value > bound:
        return bound
    if value < -bound:
        return -bound
    return value + 0.0


def _nonnegative(value):
    return float(value) if value > 0.0 else 0.0


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be an object")

    x0, y0, yaw0 = _pose(inputs["base_pose_world"], "base_pose_world")
    x1, y1, yaw1 = _pose(inputs["achieved_pose_world"], "achieved_pose_world")

    requested = inputs["requested_local_delta"]
    if not isinstance(requested, dict):
        raise ValueError("requested_local_delta must be an object")
    forward = _number(requested["forward_m"], "requested_local_delta.forward_m")
    lateral = _number(requested["lateral_m"], "requested_local_delta.lateral_m")
    delta_yaw = _number(requested["delta_yaw"], "requested_local_delta.delta_yaw")

    xy_tolerance = _positive_tolerance(inputs["xy_tolerance_m"], "xy_tolerance_m")
    yaw_tolerance = _positive_tolerance(inputs["yaw_tolerance_rad"], "yaw_tolerance_rad")
    max_translation = _positive_tolerance(
        inputs["max_translation_per_call_m"], "max_translation_per_call_m")
    max_yaw = _positive_tolerance(
        inputs["max_yaw_per_call_rad"], "max_yaw_per_call_rad", maximum=_PI)

    # World goal implied by the recorded robot-local request.
    start = complex(x0, y0)
    heading = complex(math.cos(yaw0), math.sin(yaw0))
    goal = start + heading * complex(forward, lateral)
    goal_x = goal.real + 0.0
    goal_y = goal.imag + 0.0
    goal_yaw = _wrap(yaw0 + delta_yaw)

    # Residual of the achieved pose against that goal.
    achieved = complex(x1, y1)
    residual_world = goal - achieved
    residual_local = residual_world * complex(math.cos(yaw1), -math.sin(yaw1))
    forward_error = residual_local.real + 0.0
    lateral_error = residual_local.imag + 0.0
    yaw_error_signed = _wrap(goal_yaw - yaw1)

    position_error = _nonnegative(math.hypot(residual_world.real, residual_world.imag))
    yaw_error = _nonnegative(abs(yaw_error_signed))
    docking_met = bool(position_error <= xy_tolerance and yaw_error <= yaw_tolerance)

    if docking_met:
        correction_forward = 0.0
        correction_lateral = 0.0
        correction_yaw = 0.0
    else:
        correction_forward = _clamp(forward_error, max_translation)
        correction_lateral = _clamp(lateral_error, max_translation)
        correction_yaw = _clamp(yaw_error_signed, max_yaw)

    return {
        "docking_verified": True,
        "goal_pose_world": [float(goal_x), float(goal_y), float(goal_yaw)],
        "position_error_m": float(position_error),
        "yaw_error_rad": float(yaw_error),
        "docking_met": docking_met,
        "corrective_local_delta": {
            "forward_m": float(correction_forward),
            "lateral_m": float(correction_lateral),
            "delta_yaw": float(correction_yaw),
        },
    }

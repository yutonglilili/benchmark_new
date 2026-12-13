"""Observation-only post-docking seat verification (NumPy pose-primitive path).

Rigid-pose arithmetic on the measured Lift2 TCP pose, the requested solve_ik
seat pose and the measured joint4 coordinate.  No motion, no prediction, and a
null is never replaced by 0.0.
"""

import numpy as np

_GATE_ORDER = ("position_norm", "seat_depth", "roll", "pitch", "yaw")


def _vec(value, size):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size or not np.all(np.isfinite(arr)):
        return None
    return arr


def _unit(value):
    quat = _vec(value, 4)
    if quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not np.isfinite(norm) or norm <= 0.0:
        return None
    return quat / norm


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if np.isfinite(num) else None


def _arm(value):
    num = _number(value)
    if num is None or not float(num).is_integer():
        return None
    return int(num)


def _limit(value):
    num = _number(value)
    if num is None or num <= 0.0:
        return None
    return num


def _rotation(quat):
    w, x, y, z = (float(quat[0]), float(quat[1]),
                  float(quat[2]), float(quat[3]))
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z),
         2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z),
         2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x),
         1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def _relative(requested, measured):
    """conj(requested) (x) measured, Hamilton product in WXYZ order."""
    w1, x1, y1, z1 = (float(requested[0]), -float(requested[1]),
                      -float(requested[2]), -float(requested[3]))
    w2, x2, y2, z2 = (float(measured[0]), float(measured[1]),
                      float(measured[2]), float(measured[3]))
    return np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ], dtype=float)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    requested = data.get("requested_seat_pose")
    requested = requested if isinstance(requested, dict) else {}
    measured = data.get("measured_tcp_pose")
    measured = measured if isinstance(measured, dict) else {}
    limits = data.get("limits")
    limits = limits if isinstance(limits, dict) else {}

    requested_pos = _vec(requested.get("position_m"), 3)
    measured_pos = _vec(measured.get("position_m"), 3)
    requested_quat = _unit(requested.get("quaternion_wxyz"))
    measured_quat = _unit(measured.get("quaternion_wxyz"))
    requested_arm = _arm(requested.get("arm"))
    measured_arm = _arm(measured.get("arm"))
    mismatch = (requested_arm is not None and measured_arm is not None
                and requested_arm != measured_arm)

    def resolve(requested_missing, measured_reason, measured_missing):
        if mismatch:
            return "arm_mismatch"
        if requested_missing:
            return "requested_seat_pose_unavailable"
        if measured_missing:
            return measured_reason
        return None

    position_reason = resolve(requested_pos is None,
                              "measured_tcp_position_unavailable",
                              measured_pos is None)
    depth_reason = resolve(requested_pos is None or requested_quat is None,
                           "measured_tcp_position_unavailable",
                           measured_pos is None)
    rotation_reason = resolve(requested_quat is None,
                              "measured_tcp_orientation_unavailable",
                              measured_quat is None)

    delta = None
    residual = None
    if position_reason is None:
        delta = measured_pos - requested_pos
        residual = float(np.linalg.norm(delta))

    seat_depth = None
    if depth_reason is None:
        approach = _rotation(requested_quat)[:, 0]
        seat_depth = float(np.dot(delta, approach))

    roll = pitch = yaw = total = None
    if rotation_reason is None:
        relative = _relative(requested_quat, measured_quat)
        if float(relative[0]) < 0.0:
            relative = -relative
        axis_norm = float(np.linalg.norm(relative[1:]))
        total = float(2.0 * np.arctan2(axis_norm, float(relative[0])))
        if axis_norm > 0.0:
            rotation_vector = relative[1:] * (total / axis_norm)
        else:
            rotation_vector = np.zeros(3, dtype=float)
        roll = float(rotation_vector[0])
        pitch = float(rotation_vector[1])
        yaw = float(rotation_vector[2])

    joint4 = _number(data.get("joint4_m"))
    requested_joint4 = _number(data.get("requested_joint4_m"))
    if joint4 is None:
        joint4_delta_reason = "joint_state_unavailable"
    elif requested_joint4 is None:
        joint4_delta_reason = "requested_joint4_unavailable"
    else:
        joint4_delta_reason = None
    joint4_delta = None
    if joint4_delta_reason is None:
        joint4_delta = float(joint4 - requested_joint4)

    joint4_range = _vec(limits.get("joint4_range_m"), 2)
    joint4_limit_ok = None
    if joint4 is not None and joint4_range is not None:
        joint4_limit_ok = bool(joint4_range[0] <= joint4 <= joint4_range[1])

    position_limit = _limit(limits.get("position_m"))
    depth_limit = _limit(limits.get("seat_depth_m"))
    orientation_limit = _limit(limits.get("orientation_rad"))

    specs = [("position_norm", residual, position_limit, "m"),
             ("seat_depth", seat_depth, depth_limit, "m"),
             ("roll", roll, orientation_limit, "rad"),
             ("pitch", pitch, orientation_limit, "rad"),
             ("yaw", yaw, orientation_limit, "rad")]
    available = [(axis, float(value), float(limit), unit)
                 for axis, value, limit, unit in specs
                 if value is not None and limit is not None]

    outside = any(abs(value) > limit for _axis, value, limit, _unit in available)
    if outside:
        verdict = "not_seated"
    elif len(available) == len(_GATE_ORDER):
        verdict = "seated"
    else:
        verdict = "indeterminate"

    binding = None
    if available:
        ranked = sorted(available,
                        key=lambda item: -(abs(item[1]) / item[2]))
        axis, value, limit, unit = ranked[0]
        binding = {"axis": axis, "residual": float(value),
                   "limit": float(limit), "unit": unit,
                   "signed_margin": float(limit - abs(value))}

    return {
        "verdict": verdict,
        "position_delta_world_m": {
            "x_m": None if delta is None else float(delta[0]),
            "y_m": None if delta is None else float(delta[1]),
            "z_m": None if delta is None else float(delta[2]),
        },
        "position_residual_m": None if residual is None else float(residual),
        "seat_depth_delta_m": None if seat_depth is None else float(seat_depth),
        "orientation_delta_rad": {
            "roll_rad": None if roll is None else float(roll),
            "pitch_rad": None if pitch is None else float(pitch),
            "yaw_rad": None if yaw is None else float(yaw),
            "total_rad": None if total is None else float(total),
        },
        "joint4_m": None if joint4 is None else float(joint4),
        "requested_joint4_m": (None if requested_joint4 is None
                               else float(requested_joint4)),
        "joint4_delta_m": None if joint4_delta is None else float(joint4_delta),
        "joint4_limit_ok": joint4_limit_ok,
        "binding": binding,
        "unavailable_reason": {
            "position_residual_m": position_reason,
            "seat_depth_delta_m": depth_reason,
            "orientation_delta_rad": rotation_reason,
            "joint4_m": None if joint4 is not None else "joint_state_unavailable",
            "requested_joint4_m": (None if requested_joint4 is not None
                                   else "requested_joint4_unavailable"),
            "joint4_delta_m": joint4_delta_reason,
        },
    }

"""Observation-only post-docking seat verification (vectorised NaN-sentinel path).

Unavailable quantities are carried as NaN inside a fixed five-gate vector, so
availability, the outside-tolerance reduction and the binding argmax are one
expression each.  np.argmax returns the first maximum, which preserves the
published tie-break order.
"""

import numpy as np

_GATE_ORDER = ("position_norm", "seat_depth", "roll", "pitch", "yaw")
_GATE_UNITS = ("m", "m", "rad", "rad", "rad")


def _vector(value, size=None):
    if value is None:
        return None
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size == 0:
        return None
    if size is not None and arr.size != size:
        return None
    if not np.all(np.isfinite(arr)):
        return None
    return arr


def _scalar(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if np.isfinite(num) else None


def _unit_quat(value):
    arr = _vector(value, 4)
    if arr is None:
        return None
    magnitude = float(np.sqrt(np.dot(arr, arr)))
    if not np.isfinite(magnitude) or magnitude <= 0.0:
        return None
    return arr / magnitude


def _arm(value):
    num = _scalar(value)
    if num is None or not float(num).is_integer():
        return None
    return int(num)


def _limit(value):
    num = _scalar(value)
    if num is None or num <= 0.0:
        return None
    return num


def _rotation_vector(requested, measured):
    """Rotation vector of conj(requested) (x) measured in requested axes."""
    w1, x1, y1, z1 = (float(requested[0]), -float(requested[1]),
                      -float(requested[2]), -float(requested[3]))
    w2, x2, y2, z2 = (float(measured[0]), float(measured[1]),
                      float(measured[2]), float(measured[3]))
    relative = np.array([
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ], dtype=float)
    if float(relative[0]) < 0.0:
        relative = -relative
    axis_norm = float(np.sqrt(np.dot(relative[1:], relative[1:])))
    angle = 2.0 * float(np.arctan2(axis_norm, float(relative[0])))
    if axis_norm > 0.0:
        scale = angle / axis_norm
        return (float(relative[1] * scale), float(relative[2] * scale),
                float(relative[3] * scale), float(angle))
    return 0.0, 0.0, 0.0, float(angle)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    requested = data.get("requested_seat_pose")
    requested = requested if isinstance(requested, dict) else {}
    measured = data.get("measured_tcp_pose")
    measured = measured if isinstance(measured, dict) else {}
    limits = data.get("limits")
    limits = limits if isinstance(limits, dict) else {}

    requested_pos = _vector(requested.get("position_m"), 3)
    measured_pos = _vector(measured.get("position_m"), 3)
    requested_quat = _unit_quat(requested.get("quaternion_wxyz"))
    measured_quat = _unit_quat(measured.get("quaternion_wxyz"))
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
        w, x, y, z = (float(requested_quat[0]), float(requested_quat[1]),
                      float(requested_quat[2]), float(requested_quat[3]))
        approach = np.array([1.0 - 2.0 * (y * y + z * z),
                             2.0 * (x * y + w * z),
                             2.0 * (x * z - w * y)], dtype=float)
        seat_depth = float(np.dot(delta, approach))

    roll = pitch = yaw = total = None
    if rotation_reason is None:
        roll, pitch, yaw, total = _rotation_vector(requested_quat,
                                                  measured_quat)

    joint4 = _scalar(data.get("joint4_m"))
    requested_joint4 = _scalar(data.get("requested_joint4_m"))
    if joint4 is None:
        joint4_delta_reason = "joint_state_unavailable"
    elif requested_joint4 is None:
        joint4_delta_reason = "requested_joint4_unavailable"
    else:
        joint4_delta_reason = None
    joint4_delta = None
    if joint4_delta_reason is None:
        joint4_delta = float(joint4 - requested_joint4)

    joint4_range = _vector(limits.get("joint4_range_m"), 2)
    joint4_limit_ok = None
    if joint4 is not None and joint4_range is not None:
        joint4_limit_ok = bool(joint4_range[0] <= joint4 <= joint4_range[1])

    position_limit = _limit(limits.get("position_m"))
    depth_limit = _limit(limits.get("seat_depth_m"))
    orientation_limit = _limit(limits.get("orientation_rad"))

    values = np.full(5, np.nan, dtype=float)
    bounds = np.full(5, np.nan, dtype=float)
    for index, value in enumerate((residual, seat_depth, roll, pitch, yaw)):
        if value is not None:
            values[index] = float(value)
    for index, limit in enumerate((position_limit, depth_limit,
                                   orientation_limit, orientation_limit,
                                   orientation_limit)):
        if limit is not None:
            bounds[index] = float(limit)

    usable = np.isfinite(values) & np.isfinite(bounds) & (bounds > 0.0)
    if bool(np.any(np.abs(values[usable]) > bounds[usable])):
        verdict = "not_seated"
    elif bool(np.all(usable)):
        verdict = "seated"
    else:
        verdict = "indeterminate"

    binding = None
    if bool(np.any(usable)):
        ratios = np.full(5, -1.0, dtype=float)
        ratios[usable] = np.abs(values[usable]) / bounds[usable]
        pick = int(np.argmax(ratios))
        binding = {"axis": _GATE_ORDER[pick],
                   "residual": float(values[pick]),
                   "limit": float(bounds[pick]),
                   "unit": _GATE_UNITS[pick],
                   "signed_margin": float(bounds[pick] - abs(values[pick]))}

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

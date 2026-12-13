"""Observation-only post-docking seat verification (pure-Python scalar path).

dp = p_measured - p_requested in the shared world frame; the requested +X
approach axis is the first column of the active rotation matrix of the
normalized WXYZ requested quaternion; the angular residual is the rotation
vector of conj(normalize(q_requested)) (x) normalize(q_measured) expressed in
the requested TCP axes.  Five gates are then evaluated in the published
order.  Nothing here predicts a seat and no motion is commanded.
"""

import math


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vector(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        num = _number(item)
        if num is None:
            return None
        out.append(num)
    return out


def _unit_quat(value):
    quat = _vector(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(quat[0] * quat[0] + quat[1] * quat[1]
                     + quat[2] * quat[2] + quat[3] * quat[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [quat[0] / norm, quat[1] / norm, quat[2] / norm, quat[3] / norm]


def _arm(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return int(value)
    num = _number(value)
    if num is None or not float(num).is_integer():
        return None
    return int(num)


def _limit(value):
    num = _number(value)
    if num is None or num <= 0.0:
        return None
    return num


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

    # ------------------------------------------------------- translation term
    if mismatch:
        position_reason = "arm_mismatch"
    elif requested_pos is None:
        position_reason = "requested_seat_pose_unavailable"
    elif measured_pos is None:
        position_reason = "measured_tcp_position_unavailable"
    else:
        position_reason = None

    delta = None
    residual = None
    if position_reason is None:
        delta = [measured_pos[0] - requested_pos[0],
                 measured_pos[1] - requested_pos[1],
                 measured_pos[2] - requested_pos[2]]
        residual = math.sqrt(delta[0] * delta[0] + delta[1] * delta[1]
                             + delta[2] * delta[2])

    # ------------------------------------------------------------- seat depth
    if mismatch:
        depth_reason = "arm_mismatch"
    elif requested_pos is None or requested_quat is None:
        depth_reason = "requested_seat_pose_unavailable"
    elif measured_pos is None:
        depth_reason = "measured_tcp_position_unavailable"
    else:
        depth_reason = None

    seat_depth = None
    if depth_reason is None:
        w, x, y, z = requested_quat
        approach = (1.0 - 2.0 * (y * y + z * z),
                    2.0 * (x * y + w * z),
                    2.0 * (x * z - w * y))
        seat_depth = (delta[0] * approach[0] + delta[1] * approach[1]
                      + delta[2] * approach[2])

    # --------------------------------------------------------- angular terms
    if mismatch:
        rotation_reason = "arm_mismatch"
    elif requested_quat is None:
        rotation_reason = "requested_seat_pose_unavailable"
    elif measured_quat is None:
        rotation_reason = "measured_tcp_orientation_unavailable"
    else:
        rotation_reason = None

    roll = pitch = yaw = total = None
    if rotation_reason is None:
        a0, a1, a2, a3 = (requested_quat[0], -requested_quat[1],
                          -requested_quat[2], -requested_quat[3])
        b0, b1, b2, b3 = (measured_quat[0], measured_quat[1],
                          measured_quat[2], measured_quat[3])
        rw = a0 * b0 - a1 * b1 - a2 * b2 - a3 * b3
        rx = a0 * b1 + a1 * b0 + a2 * b3 - a3 * b2
        ry = a0 * b2 - a1 * b3 + a2 * b0 + a3 * b1
        rz = a0 * b3 + a1 * b2 - a2 * b1 + a3 * b0
        if rw < 0.0:
            rw = -rw
            rx = -rx
            ry = -ry
            rz = -rz
        axis_norm = math.sqrt(rx * rx + ry * ry + rz * rz)
        total = 2.0 * math.atan2(axis_norm, rw)
        if axis_norm > 0.0:
            scale = total / axis_norm
            roll = rx * scale
            pitch = ry * scale
            yaw = rz * scale
        else:
            roll = 0.0
            pitch = 0.0
            yaw = 0.0

    # -------------------------------------------------------------- lift term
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
        joint4_delta = joint4 - requested_joint4

    joint4_range = _vector(limits.get("joint4_range_m"), 2)
    joint4_limit_ok = None
    if joint4 is not None and joint4_range is not None:
        joint4_limit_ok = bool(joint4_range[0] <= joint4 <= joint4_range[1])

    position_limit = _limit(limits.get("position_m"))
    depth_limit = _limit(limits.get("seat_depth_m"))
    orientation_limit = _limit(limits.get("orientation_rad"))

    gates = []
    if residual is not None and position_limit is not None:
        gates.append(("position_norm", residual, position_limit, "m"))
    if seat_depth is not None and depth_limit is not None:
        gates.append(("seat_depth", seat_depth, depth_limit, "m"))
    if orientation_limit is not None:
        for name, value in (("roll", roll), ("pitch", pitch), ("yaw", yaw)):
            if value is not None:
                gates.append((name, value, orientation_limit, "rad"))

    outside = False
    for _axis, value, limit, _unit in gates:
        if abs(value) > limit:
            outside = True
            break
    if outside:
        verdict = "not_seated"
    elif len(gates) == 5:
        verdict = "seated"
    else:
        verdict = "indeterminate"

    binding = None
    best_ratio = None
    for axis, value, limit, unit in gates:
        ratio = abs(value) / limit
        if best_ratio is None or ratio > best_ratio:
            best_ratio = ratio
            binding = {"axis": axis,
                       "residual": float(value),
                       "limit": float(limit),
                       "unit": unit,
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

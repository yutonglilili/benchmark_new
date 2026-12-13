import math

try:
    InputUnavailable
except NameError:
    class InputUnavailable(Exception):
        """Public capture lacks a usable base pose or TCP pinch pose."""


_TAU = 2.0 * math.pi
_TINY = 1e-12
_REACH_ORDER = {"verified": 0, "unverified": 1, "refuted": 2}


def _wrap(a):
    a = math.fmod(float(a), _TAU)
    if a > math.pi:
        a -= _TAU
    elif a <= -math.pi:
        a += _TAU
    return a


def _yaw_matrix(theta):
    c = math.cos(theta)
    s = math.sin(theta)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


def _transpose(m):
    return ((m[0][0], m[1][0], m[2][0]),
            (m[0][1], m[1][1], m[2][1]),
            (m[0][2], m[1][2], m[2][2]))


def _compose(a, b):
    return tuple(tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j]
                       for j in range(3))
                 for i in range(3))


def _apply(m, v):
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


def _target_matrix(w, x, y, z):
    return (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)),
        (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)),
        (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)),
    )


def _quaternion_xyzw(m):
    m00, m01, m02 = m[0]
    m10, m11, m12 = m[1]
    m20, m21, m22 = m[2]
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = 2.0 * math.sqrt(trace + 1.0)
        w = 0.25 * s
        x = (m21 - m12) / s
        y = (m02 - m20) / s
        z = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = 2.0 * math.sqrt(1.0 + m00 - m11 - m22)
        w = (m21 - m12) / s
        x = 0.25 * s
        y = (m01 + m10) / s
        z = (m02 + m20) / s
    elif m11 > m22:
        s = 2.0 * math.sqrt(1.0 + m11 - m00 - m22)
        w = (m02 - m20) / s
        x = (m01 + m10) / s
        y = 0.25 * s
        z = (m12 + m21) / s
    else:
        s = 2.0 * math.sqrt(1.0 + m22 - m00 - m11)
        w = (m10 - m01) / s
        x = (m02 + m20) / s
        y = (m12 + m21) / s
        z = 0.25 * s
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(n) or n == 0.0:
        return [0.0, 0.0, 0.0, 1.0]
    return [x / n, y / n, z / n, w / n]


def _unit_wxyz(values):
    w = float(values[0])
    x = float(values[1])
    y = float(values[2])
    z = float(values[3])
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(n) or n == 0.0:
        return None
    return (w / n, x / n, y / n, z / n)


def _offsets(permitted):
    forward_bounds = [float(v) for v in permitted["forward_m"]]
    lateral_bounds = [float(v) for v in permitted["lateral_m"]]
    yaw_bounds = [float(v) for v in permitted["delta_yaw_rad"]]
    wanted = [
        (0.0, 0.0, 0.0),
        (forward_bounds[1], 0.0, 0.0),
        (forward_bounds[0], 0.0, 0.0),
        (0.0, lateral_bounds[1], 0.0),
        (0.0, lateral_bounds[0], 0.0),
        (0.0, 0.0, yaw_bounds[1]),
        (0.0, 0.0, yaw_bounds[0]),
    ]
    kept = []
    for candidate in wanted:
        if any(abs(candidate[0] - other[0]) <= _TINY
               and abs(candidate[1] - other[1]) <= _TINY
               and abs(candidate[2] - other[2]) <= _TINY
               for other in kept):
            continue
        kept.append(candidate)
    return kept


def _reasons(offset, attempt):
    recorded_here = max(abs(offset[0]), abs(offset[1]), abs(offset[2])) <= _TINY
    if not recorded_here:
        return {"reach": "unverified",
                "residual": "no_base_to_tcp_coupling",
                "joint4": "no_base_to_tcp_coupling",
                "joint4_value": None}
    if not isinstance(attempt, dict):
        return {"reach": "unverified",
                "residual": "no_recorded_seat_attempt",
                "joint4": "no_recorded_seat_attempt",
                "joint4_value": None}
    outcome = attempt.get("outcome")
    joint4 = attempt.get("joint4_m")
    if outcome == "solution_found" and joint4 is not None:
        return {"reach": "verified",
                "residual": "no_recorded_residual",
                "joint4": None,
                "joint4_value": float(joint4)}
    if outcome == "solution_found":
        return {"reach": "verified",
                "residual": "no_recorded_residual",
                "joint4": "no_recorded_solution",
                "joint4_value": None}
    if outcome == "request_raised":
        return {"reach": "refuted",
                "residual": "no_recorded_residual",
                "joint4": "no_recorded_solution",
                "joint4_value": None}
    return {"reach": "unverified",
            "residual": "no_recorded_residual",
            "joint4": "no_recorded_solution",
            "joint4_value": None}


def run(inputs):
    if not isinstance(inputs, dict):
        raise InputUnavailable("inputs mapping missing")
    base = inputs.get("base_pose")
    seat = inputs.get("seat_target")
    if not isinstance(base, dict) or not isinstance(seat, dict):
        raise InputUnavailable("base_pose or seat_target missing")
    try:
        bx0 = float(base["x_m"])
        by0 = float(base["y_m"])
        bz0 = float(base["z_m"])
        yaw0 = float(base["yaw_rad"])
        pos = seat["position_m"]
        target = (float(pos[0]), float(pos[1]), float(pos[2]))
        unit = _unit_wxyz(seat["quaternion_wxyz"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise InputUnavailable("base_pose or seat_target incomplete")
    if unit is None:
        raise InputUnavailable("TCP pinch quaternion has zero norm")
    for value in (bx0, by0, bz0, yaw0, target[0], target[1], target[2]):
        if not math.isfinite(value):
            raise InputUnavailable("non-finite base or pinch geometry")

    permitted = inputs.get("permitted_offsets")
    if not isinstance(permitted, dict):
        raise InputUnavailable("permitted_offsets missing")
    try:
        offsets = _offsets(permitted)
    except (KeyError, IndexError, TypeError, ValueError):
        raise InputUnavailable("permitted_offsets incomplete")
    attempt = inputs.get("recorded_seat_attempt")
    target_rot = _target_matrix(unit[0], unit[1], unit[2], unit[3])

    placements = []
    for offset in offsets:
        total_yaw = _wrap(yaw0 + offset[2])
        shift = _apply(_yaw_matrix(yaw0), (offset[0], offset[1], 0.0))
        origin = (bx0 + shift[0], by0 + shift[1], bz0 + shift[2])
        frame = _yaw_matrix(total_yaw)
        world_delta = (target[0] - origin[0],
                       target[1] - origin[1],
                       target[2] - origin[2])
        local = _apply(_transpose(frame), world_delta)
        distance = math.sqrt(local[0] * local[0] + local[1] * local[1] + local[2] * local[2])
        relative = _compose(_transpose(frame), target_rot)
        axis_x = relative[0][0]
        axis_y = relative[1][0]
        if axis_x * axis_x + axis_y * axis_y > _TINY * _TINY:
            heading = _wrap(math.atan2(axis_y, axis_x))
        else:
            heading = 0.0
        evidence = _reasons(offset, attempt)
        placements.append({
            "offset": {"forward_m": offset[0],
                       "lateral_m": offset[1],
                       "delta_yaw_rad": offset[2]},
            "base_pose": {"x_m": origin[0],
                          "y_m": origin[1],
                          "z_m": origin[2],
                          "yaw_rad": total_yaw},
            "target_in_base_frame": {
                "position_m": [local[0], local[1], local[2]],
                "quaternion_xyzw": _quaternion_xyzw(relative),
                "distance_m": distance,
                "heading_error_rad": heading,
            },
            "reach_state": evidence["reach"],
            "seat_residual": {"position_m": None, "orientation_rad": None},
            "predicted_joint4_m": evidence["joint4_value"],
            "clearance": {"predicted_m": None, "state": "unmeasured"},
            "unavailable_reason": {
                "seat_residual_position_m": evidence["residual"],
                "seat_residual_orientation_rad": evidence["residual"],
                "predicted_joint4_m": evidence["joint4"],
                "predicted_clearance_m": "no_chassis_footprint_model",
            },
        })

    # Least-significant-digit first: repeated stable sorts reproduce the
    # published lexicographic rank key without a composite key tuple.
    for key in (lambda p: p["offset"]["delta_yaw_rad"],
                lambda p: p["offset"]["lateral_m"],
                lambda p: p["offset"]["forward_m"],
                lambda p: abs(p["offset"]["delta_yaw_rad"]),
                lambda p: abs(p["offset"]["forward_m"]) + abs(p["offset"]["lateral_m"]),
                lambda p: p["target_in_base_frame"]["distance_m"],
                lambda p: _REACH_ORDER[p["reach_state"]]):
        placements.sort(key=key)

    verified = len([p for p in placements if p["reach_state"] == "verified"])
    verdict = "no_verified_placement_within_bounds_unmeasured"
    if isinstance(attempt, dict):
        outcome = attempt.get("outcome")
        if outcome == "solution_found":
            verdict = "verified_at_current_placement"
        elif outcome == "request_raised":
            verdict = "no_verified_placement_within_bounds_current_refuted"
    return {"verdict": verdict,
            "verified_placement_count": verified,
            "placements": placements}

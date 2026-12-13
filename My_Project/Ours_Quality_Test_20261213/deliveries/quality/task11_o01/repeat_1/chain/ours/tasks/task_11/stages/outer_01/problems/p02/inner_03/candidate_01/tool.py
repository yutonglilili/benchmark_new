import math

try:  # the runtime may inject the documented exception type
    InputUnavailable
except NameError:
    class InputUnavailable(Exception):
        """Public capture lacks a usable base pose or TCP pinch pose."""


_TAU = 2.0 * math.pi
_EPS = 1e-12


def _wrap_angle(a):
    a = math.fmod(float(a), _TAU)
    if a > math.pi:
        a -= _TAU
    elif a <= -math.pi:
        a += _TAU
    return a


def _unit_wxyz(values):
    w = float(values[0])
    x = float(values[1])
    y = float(values[2])
    z = float(values[3])
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(n) or n == 0.0:
        return None
    return (w / n, x / n, y / n, z / n)


def _required_offsets(permitted):
    fwd = (float(permitted["forward_m"][0]), float(permitted["forward_m"][1]))
    lat = (float(permitted["lateral_m"][0]), float(permitted["lateral_m"][1]))
    yaw = (float(permitted["delta_yaw_rad"][0]), float(permitted["delta_yaw_rad"][1]))
    proposed = (
        (0.0, 0.0, 0.0),
        (fwd[1], 0.0, 0.0),
        (fwd[0], 0.0, 0.0),
        (0.0, lat[1], 0.0),
        (0.0, lat[0], 0.0),
        (0.0, 0.0, yaw[1]),
        (0.0, 0.0, yaw[0]),
    )
    unique = []
    for offset in proposed:
        duplicate = False
        for kept in unique:
            if (abs(offset[0] - kept[0]) <= _EPS
                    and abs(offset[1] - kept[1]) <= _EPS
                    and abs(offset[2] - kept[2]) <= _EPS):
                duplicate = True
                break
        if not duplicate:
            unique.append(offset)
    return unique


def _evidence(offset, attempt):
    """Reach state and per-quantity availability for one placement."""
    at_recorded_placement = (abs(offset[0]) <= _EPS
                             and abs(offset[1]) <= _EPS
                             and abs(offset[2]) <= _EPS)
    if not at_recorded_placement:
        code = "no_base_to_tcp_coupling"
        return "unverified", (code, code), None, code
    if not isinstance(attempt, dict):
        code = "no_recorded_seat_attempt"
        return "unverified", (code, code), None, code
    outcome = attempt.get("outcome")
    joint4 = attempt.get("joint4_m")
    residual = "no_recorded_residual"
    if outcome == "solution_found":
        if joint4 is None:
            return "verified", (residual, residual), None, "no_recorded_solution"
        return "verified", (residual, residual), float(joint4), None
    if outcome == "request_raised":
        return "refuted", (residual, residual), None, "no_recorded_solution"
    return "unverified", (residual, residual), None, "no_recorded_solution"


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
        position = seat["position_m"]
        px = float(position[0])
        py = float(position[1])
        pz = float(position[2])
        unit = _unit_wxyz(seat["quaternion_wxyz"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise InputUnavailable("base_pose or seat_target incomplete")
    if unit is None:
        raise InputUnavailable("TCP pinch quaternion has zero norm")
    if not all(math.isfinite(v) for v in (bx0, by0, bz0, yaw0, px, py, pz)):
        raise InputUnavailable("non-finite base or pinch geometry")
    qw, qx, qy, qz = unit

    permitted = inputs.get("permitted_offsets")
    if not isinstance(permitted, dict):
        raise InputUnavailable("permitted_offsets missing")
    try:
        offsets = _required_offsets(permitted)
    except (KeyError, IndexError, TypeError, ValueError):
        raise InputUnavailable("permitted_offsets incomplete")
    attempt = inputs.get("recorded_seat_attempt")

    placements = []
    for forward, lateral, delta_yaw in offsets:
        cos0 = math.cos(yaw0)
        sin0 = math.sin(yaw0)
        bx = bx0 + forward * cos0 - lateral * sin0
        by = by0 + forward * sin0 + lateral * cos0
        bz = bz0
        yaw = _wrap_angle(yaw0 + delta_yaw)

        cos1 = math.cos(yaw)
        sin1 = math.sin(yaw)
        dx = px - bx
        dy = py - by
        dz = pz - bz
        xb = dx * cos1 + dy * sin1
        yb = -dx * sin1 + dy * cos1
        zb = dz
        distance = math.sqrt(xb * xb + yb * yb + zb * zb)

        half_cos = math.cos(0.5 * yaw)
        half_sin = math.sin(0.5 * yaw)
        rw = half_cos * qw + half_sin * qz
        rx = half_cos * qx + half_sin * qy
        ry = half_cos * qy - half_sin * qx
        rz = half_cos * qz - half_sin * qw
        qn = math.sqrt(rw * rw + rx * rx + ry * ry + rz * rz)
        if qn > 0.0 and math.isfinite(qn):
            rw /= qn
            rx /= qn
            ry /= qn
            rz /= qn
        else:
            rw, rx, ry, rz = 1.0, 0.0, 0.0, 0.0
        axis_x = 1.0 - 2.0 * (ry * ry + rz * rz)
        axis_y = 2.0 * (rx * ry + rw * rz)
        if axis_x * axis_x + axis_y * axis_y <= _EPS * _EPS:
            heading = 0.0
        else:
            heading = _wrap_angle(math.atan2(axis_y, axis_x))

        reach, residual_codes, joint4_value, joint4_code = _evidence(
            (forward, lateral, delta_yaw), attempt)

        placements.append({
            "offset": {
                "forward_m": float(forward),
                "lateral_m": float(lateral),
                "delta_yaw_rad": float(delta_yaw),
            },
            "base_pose": {
                "x_m": bx,
                "y_m": by,
                "z_m": bz,
                "yaw_rad": yaw,
            },
            "target_in_base_frame": {
                "position_m": [xb, yb, zb],
                "quaternion_xyzw": [rx, ry, rz, rw],
                "distance_m": distance,
                "heading_error_rad": heading,
            },
            "reach_state": reach,
            "seat_residual": {"position_m": None, "orientation_rad": None},
            "predicted_joint4_m": joint4_value,
            "clearance": {"predicted_m": None, "state": "unmeasured"},
            "unavailable_reason": {
                "seat_residual_position_m": residual_codes[0],
                "seat_residual_orientation_rad": residual_codes[1],
                "predicted_joint4_m": joint4_code,
                "predicted_clearance_m": "no_chassis_footprint_model",
            },
        })

    reach_rank = {"verified": 0, "unverified": 1, "refuted": 2}
    placements.sort(key=lambda item: (
        reach_rank[item["reach_state"]],
        item["target_in_base_frame"]["distance_m"],
        abs(item["offset"]["forward_m"]) + abs(item["offset"]["lateral_m"]),
        abs(item["offset"]["delta_yaw_rad"]),
        item["offset"]["forward_m"],
        item["offset"]["lateral_m"],
        item["offset"]["delta_yaw_rad"],
    ))

    verified = sum(1 for item in placements if item["reach_state"] == "verified")
    if not isinstance(attempt, dict):
        verdict = "no_verified_placement_within_bounds_unmeasured"
    elif attempt.get("outcome") == "solution_found":
        verdict = "verified_at_current_placement"
    elif attempt.get("outcome") == "request_raised":
        verdict = "no_verified_placement_within_bounds_current_refuted"
    else:
        verdict = "no_verified_placement_within_bounds_unmeasured"

    return {
        "verdict": verdict,
        "verified_placement_count": verified,
        "placements": placements,
    }

import math
from functools import cmp_to_key

try:
    InputUnavailable
except NameError:
    class InputUnavailable(Exception):
        """Public capture lacks a usable base pose or TCP pinch pose."""


_TAU = 2.0 * math.pi
_TINY = 1e-12
_REACH_RANK = {"verified": 0, "unverified": 1, "refuted": 2}


def _wrap(a):
    a = math.fmod(float(a), _TAU)
    if a > math.pi:
        a -= _TAU
    elif a <= -math.pi:
        a += _TAU
    return a


def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def _qconj(q):
    return (q[0], -q[1], -q[2], -q[3])


def _normalized(q):
    w, x, y, z = q
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(n) or n == 0.0:
        return None
    return (w / n, x / n, y / n, z / n)


def _approach_axis(q):
    """Target +X axis in the base frame via the quaternion sandwich product."""
    rotated = _qmul(_qmul(q, (0.0, 1.0, 0.0, 0.0)), _qconj(q))
    return rotated[1], rotated[2]


def _candidate_offsets(permitted):
    fwd_lo, fwd_hi = [float(v) for v in permitted["forward_m"]]
    lat_lo, lat_hi = [float(v) for v in permitted["lateral_m"]]
    yaw_lo, yaw_hi = [float(v) for v in permitted["delta_yaw_rad"]]
    specification = [
        ("zero", 0.0),
        ("forward", fwd_hi), ("forward", fwd_lo),
        ("lateral", lat_hi), ("lateral", lat_lo),
        ("yaw", yaw_hi), ("yaw", yaw_lo),
    ]
    offsets = []
    for kind, value in specification:
        if kind == "zero":
            candidate = (0.0, 0.0, 0.0)
        elif kind == "forward":
            candidate = (value, 0.0, 0.0)
        elif kind == "lateral":
            candidate = (0.0, value, 0.0)
        else:
            candidate = (0.0, 0.0, value)
        if any(abs(candidate[0] - seen[0]) <= _TINY
               and abs(candidate[1] - seen[1]) <= _TINY
               and abs(candidate[2] - seen[2]) <= _TINY
               for seen in offsets):
            continue
        offsets.append(candidate)
    return offsets


def _unavailable(offset, attempt):
    recorded_here = (abs(offset[0]) <= _TINY
                     and abs(offset[1]) <= _TINY
                     and abs(offset[2]) <= _TINY)
    if not recorded_here:
        return "unverified", "no_base_to_tcp_coupling", "no_base_to_tcp_coupling", None
    if not isinstance(attempt, dict):
        return "unverified", "no_recorded_seat_attempt", "no_recorded_seat_attempt", None
    outcome = attempt.get("outcome")
    joint4 = attempt.get("joint4_m")
    if outcome == "solution_found":
        if joint4 is None:
            return "verified", "no_recorded_residual", "no_recorded_solution", None
        return "verified", "no_recorded_residual", None, float(joint4)
    if outcome == "request_raised":
        return "refuted", "no_recorded_residual", "no_recorded_solution", None
    return "unverified", "no_recorded_residual", "no_recorded_solution", None


def _compare(a, b):
    rank_a = _REACH_RANK[a["reach_state"]]
    rank_b = _REACH_RANK[b["reach_state"]]
    if rank_a != rank_b:
        return -1 if rank_a < rank_b else 1
    dist_a = a["target_in_base_frame"]["distance_m"]
    dist_b = b["target_in_base_frame"]["distance_m"]
    if dist_a != dist_b:
        return -1 if dist_a < dist_b else 1
    off_a = a["offset"]
    off_b = b["offset"]
    mag_a = abs(off_a["forward_m"]) + abs(off_a["lateral_m"])
    mag_b = abs(off_b["forward_m"]) + abs(off_b["lateral_m"])
    if mag_a != mag_b:
        return -1 if mag_a < mag_b else 1
    yaw_a = abs(off_a["delta_yaw_rad"])
    yaw_b = abs(off_b["delta_yaw_rad"])
    if yaw_a != yaw_b:
        return -1 if yaw_a < yaw_b else 1
    if off_a["forward_m"] != off_b["forward_m"]:
        return -1 if off_a["forward_m"] < off_b["forward_m"] else 1
    if off_a["lateral_m"] != off_b["lateral_m"]:
        return -1 if off_a["lateral_m"] < off_b["lateral_m"] else 1
    if off_a["delta_yaw_rad"] != off_b["delta_yaw_rad"]:
        return -1 if off_a["delta_yaw_rad"] < off_b["delta_yaw_rad"] else 1
    return 0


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
        raw = seat["quaternion_wxyz"]
        q_unit = _normalized((float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])))
    except (KeyError, IndexError, TypeError, ValueError):
        raise InputUnavailable("base_pose or seat_target incomplete")
    if q_unit is None:
        raise InputUnavailable("TCP pinch quaternion has zero norm")
    if not all(math.isfinite(v) for v in (bx0, by0, bz0, yaw0, px, py, pz)):
        raise InputUnavailable("non-finite base or pinch geometry")

    permitted = inputs.get("permitted_offsets")
    if not isinstance(permitted, dict):
        raise InputUnavailable("permitted_offsets missing")
    try:
        offsets = _candidate_offsets(permitted)
    except (KeyError, ValueError, TypeError):
        raise InputUnavailable("permitted_offsets incomplete")
    attempt = inputs.get("recorded_seat_attempt")

    placements = []
    for forward, lateral, delta_yaw in offsets:
        total_yaw = _wrap(yaw0 + delta_yaw)
        start = complex(bx0, by0)
        moved = start + complex(math.cos(yaw0), math.sin(yaw0)) * complex(forward, lateral)
        bx = moved.real
        by = moved.imag
        bz = bz0
        frame = complex(math.cos(total_yaw), math.sin(total_yaw))
        local = (complex(px, py) - complex(bx, by)) * frame.conjugate()
        xb = local.real
        yb = local.imag
        zb = pz - bz
        distance = math.sqrt(xb * xb + yb * yb + zb * zb)

        half = complex(math.cos(0.5 * total_yaw), math.sin(0.5 * total_yaw))
        base_inverse = (half.real, 0.0, 0.0, -half.imag)
        relative = _normalized(_qmul(base_inverse, q_unit))
        if relative is None:
            relative = (1.0, 0.0, 0.0, 0.0)
        axis_x, axis_y = _approach_axis(relative)
        if axis_x * axis_x + axis_y * axis_y > _TINY * _TINY:
            heading = _wrap(math.atan2(axis_y, axis_x))
        else:
            heading = 0.0

        reach, residual_code, joint4_code, joint4_value = _unavailable(
            (forward, lateral, delta_yaw), attempt)

        placements.append({
            "offset": {"forward_m": forward,
                       "lateral_m": lateral,
                       "delta_yaw_rad": delta_yaw},
            "base_pose": {"x_m": bx,
                          "y_m": by,
                          "z_m": bz,
                          "yaw_rad": total_yaw},
            "target_in_base_frame": {
                "position_m": [xb, yb, zb],
                "quaternion_xyzw": [relative[1], relative[2], relative[3], relative[0]],
                "distance_m": distance,
                "heading_error_rad": heading,
            },
            "reach_state": reach,
            "seat_residual": {"position_m": None, "orientation_rad": None},
            "predicted_joint4_m": joint4_value,
            "clearance": {"predicted_m": None, "state": "unmeasured"},
            "unavailable_reason": {
                "seat_residual_position_m": residual_code,
                "seat_residual_orientation_rad": residual_code,
                "predicted_joint4_m": joint4_code,
                "predicted_clearance_m": "no_chassis_footprint_model",
            },
        })

    placements = sorted(placements, key=cmp_to_key(_compare))
    verified = 0
    for placement in placements:
        if placement["reach_state"] == "verified":
            verified += 1

    if not isinstance(attempt, dict):
        verdict = "no_verified_placement_within_bounds_unmeasured"
    elif attempt.get("outcome") == "solution_found":
        verdict = "verified_at_current_placement"
    elif attempt.get("outcome") == "request_raised":
        verdict = "no_verified_placement_within_bounds_current_refuted"
    else:
        verdict = "no_verified_placement_within_bounds_unmeasured"

    return {"verdict": verdict,
            "verified_placement_count": verified,
            "placements": placements}

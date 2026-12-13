import math

EPS = 1e-9
REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5


def _scalar(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = []
    for item in value:
        got = _scalar(item)
        if got is None:
            return None
        out.append(got)
    return out


def _measured_base(value):
    if not isinstance(value, dict):
        return None
    x = _scalar(value.get("x"))
    y = _scalar(value.get("y"))
    z = _scalar(value.get("z"))
    yaw = _scalar(value.get("yaw_rad"))
    if x is None or y is None or z is None or yaw is None:
        return None
    return (x, y, z, yaw)


def _unit_quaternion(raw):
    if raw is None:
        return None
    norm = math.sqrt(raw[0] * raw[0] + raw[1] * raw[1]
                     + raw[2] * raw[2] + raw[3] * raw[3])
    if norm <= EPS:
        return None
    return [c / norm for c in raw]


def _approach_axis(quat):
    if quat is None:
        return None
    x, y, z, w = quat
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + z * w),
            2.0 * (x * z - y * w))


def _probe_status(value):
    if not isinstance(value, dict):
        return None
    status = value.get("status")
    return status if status in ("found", "not_found", "unavailable") else None


def _residual(usable, probe, key):
    if not usable:
        return None, "pose_probe_unavailable"
    value = probe.get(key)
    if value is None:
        return None, "probe_residual_not_reported"
    got = _scalar(value)
    if got is None or got < 0.0:
        return None, "probe_residual_invalid"
    return got, None


def _retract_candidate(forward, lateral, axis, position, inset, min_inset):
    ax, ay, az = axis
    if math.hypot(ax, ay) < MIN_APPROACH_HORIZONTAL:
        return None
    dot = forward * ax + lateral * ay
    if dot <= 0.0:
        return None
    a_sq = ax * ax + ay * ay
    offset = forward * forward + lateral * lateral - REACH_MAX_M * REACH_MAX_M
    disc = dot * dot - a_sq * offset
    if disc < 0.0:
        return None
    travel = (dot - math.sqrt(disc)) / a_sq
    if not math.isfinite(travel) or travel <= 0.0:
        return None
    if inset is None or min_inset is None:
        within = False
    else:
        within = travel <= max(0.0, inset - min_inset) + EPS
    return {"kind": "approach_retract",
            "base_translation_robot_m": None,
            "retract_along_approach_m": travel,
            "resulting_target_position_world_m": [position[0] - travel * ax,
                                                  position[1] - travel * ay,
                                                  position[2] - travel * az],
            "resulting_radius_m": math.hypot(forward - travel * ax,
                                             lateral - travel * ay),
            "within_limits": bool(within)}


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    position = _vector(data.get("target_position_world_m"), 3)
    raw_quaternion = _vector(data.get("target_quaternion_xyzw"), 4)
    quaternion = _unit_quaternion(raw_quaternion)
    base = _measured_base(data.get("base"))
    joint4 = _scalar(data.get("joint4_position_m"))
    payload = data.get("payload_held")
    payload = payload if isinstance(payload, bool) else None
    commanded_inset = _scalar(data.get("commanded_inset_depth_m"))
    limits = data.get("correction_limits")
    limits = limits if isinstance(limits, dict) else {}
    shift_budget = _scalar(limits.get("base_translation_max_m"))
    min_inset = _scalar(limits.get("min_inset_depth_m"))
    probe = data.get("pose_probe")
    probe = probe if isinstance(probe, dict) else None
    probe_status = _probe_status(probe)
    usable_probe = probe_status in ("found", "not_found")

    joint4_ok = (joint4 is not None
                 and -JOINT4_RANGE_TOL_M - EPS <= joint4 <= JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS)
    remaining = max(0.0, JOINT4_MAX_M - joint4) if joint4_ok else None
    if joint4 is None:
        remaining_reason = "joint_state_unavailable"
    elif not joint4_ok:
        remaining_reason = "joint4_out_of_range"
    else:
        remaining_reason = None

    radius = None
    height = None
    forward = None
    lateral = None
    if position is not None and base is not None:
        dx = position[0] - base[0]
        dy = position[1] - base[1]
        cos_yaw = math.cos(base[3])
        sin_yaw = math.sin(base[3])
        forward = cos_yaw * dx + sin_yaw * dy
        lateral = -sin_yaw * dx + cos_yaw * dy
        radius = math.hypot(forward, lateral)
        height = position[2] - base[2]
    if position is None:
        radius_reason = "target_position_unavailable"
        height_reason = "target_position_unavailable"
    elif base is None:
        radius_reason = "base_pose_unavailable"
        height_reason = "base_pose_unavailable"
    else:
        radius_reason = None
        height_reason = None

    violation = None
    if radius is not None:
        if radius > REACH_MAX_M + EPS:
            violation = "beyond_max_reach"
        elif radius < REACH_MIN_M - EPS:
            violation = "inside_min_reach"
        elif height < TCP_MIN_ABOVE_BASE_M - EPS:
            violation = "below_min_tcp_height"
        elif remaining is not None and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS:
            violation = "joint4_headroom_insufficient"

    correction = None
    if violation in ("beyond_max_reach", "inside_min_reach") and radius is not None and radius > EPS:
        if violation == "beyond_max_reach":
            gap = radius - REACH_MAX_M
            sign = 1.0
        else:
            gap = REACH_MIN_M - radius
            sign = -1.0
        shift = [sign * gap * forward / radius, sign * gap * lateral / radius]
        base_candidate = {
            "kind": "base_translation",
            "base_translation_robot_m": shift,
            "retract_along_approach_m": None,
            "resulting_target_position_world_m": list(position),
            "resulting_radius_m": math.hypot(forward - shift[0], lateral - shift[1]),
            "within_limits": bool(shift_budget is not None
                                  and math.hypot(shift[0], shift[1]) <= shift_budget + EPS),
        }
        retract_candidate = None
        if violation == "beyond_max_reach":
            retract_candidate = _retract_candidate(forward, lateral,
                                                   _approach_axis(quaternion), position,
                                                   commanded_inset, min_inset)
        ordered = ([retract_candidate, base_candidate] if payload is True
                   else [base_candidate, retract_candidate])
        ordered = [candidate for candidate in ordered if candidate is not None]
        chosen = None
        for candidate in ordered:
            if candidate["within_limits"]:
                chosen = candidate
                break
        if chosen is None and ordered:
            chosen = ordered[0]
        correction = chosen

    if radius is None:
        status = "unknown"
    elif violation in ("beyond_max_reach", "inside_min_reach"):
        status = ("correction_required"
                  if correction is not None and correction["within_limits"] else "infeasible")
    elif violation is not None:
        status = "infeasible"
    elif remaining is None or not usable_probe:
        status = "unknown"
    elif probe_status == "not_found":
        status = "infeasible"
    elif position is not None and quaternion is not None and base is not None:
        status = "feasible"
    else:
        status = "unknown"

    if status in ("feasible", "unknown"):
        binding_limit = None
    elif violation is not None:
        binding_limit = violation
    else:
        binding_limit = "pose_probe_not_found"

    if status == "feasible":
        reachable_pose = {"position_world_m": list(position),
                          "quaternion_xyzw": list(raw_quaternion)}
        reachable_reason = None
    else:
        reachable_pose = None
        if position is None or quaternion is None:
            reachable_reason = "target_pose_unavailable"
        elif base is None:
            reachable_reason = "base_pose_unavailable"
        elif violation is not None:
            reachable_reason = "envelope_violation"
        elif remaining is None:
            reachable_reason = "joint_state_unavailable"
        elif not usable_probe:
            reachable_reason = "pose_probe_unavailable"
        else:
            reachable_reason = "pose_probe_not_found"

    residual_position, residual_position_reason = _residual(usable_probe, probe, "position_error_m")
    residual_orientation, residual_orientation_reason = _residual(usable_probe, probe, "orientation_error_deg")

    return {
        "status": status,
        "binding_limit": binding_limit,
        "joint4_travel_remaining_m": remaining,
        "target_radius_m": radius,
        "tcp_height_above_base_m": height,
        "reachable_pose": reachable_pose,
        "residual_position_error_m": residual_position,
        "residual_orientation_error_deg": residual_orientation,
        "correction": correction,
        "unavailable_reason": {
            "target_radius_m": radius_reason,
            "tcp_height_above_base_m": height_reason,
            "joint4_travel_remaining_m": remaining_reason,
            "reachable_pose": reachable_reason,
            "residual_position_error_m": residual_position_reason,
            "residual_orientation_error_deg": residual_orientation_reason,
            "correction": None if correction is not None else "no_admissible_correction",
        },
    }

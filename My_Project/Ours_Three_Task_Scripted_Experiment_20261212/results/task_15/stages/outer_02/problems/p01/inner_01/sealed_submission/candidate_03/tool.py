import math

EPS = 1e-9
REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5


def _float_or_none(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _fixed(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _float_or_none(item)
        if number is None:
            return None
        out.append(number)
    return out


def _read_base(value):
    if not isinstance(value, dict):
        return None
    out = {}
    for key in ("x", "y", "z", "yaw_rad"):
        number = _float_or_none(value.get(key))
        if number is None:
            return None
        out[key] = number
    return out


def _read_probe(value):
    if not isinstance(value, dict):
        return None, None, False
    status = value.get("status")
    if status not in ("found", "not_found", "unavailable"):
        return None, None, False
    return value, status, status in ("found", "not_found")


def _residual_value(probe, usable, key):
    if not usable:
        return None, "pose_probe_unavailable"
    raw = probe.get(key)
    if raw is None:
        return None, "probe_residual_not_reported"
    number = _float_or_none(raw)
    if number is None or number < 0.0:
        return None, "probe_residual_invalid"
    return number, None


def _axis_column(quaternion):
    qx, qy, qz, qw = quaternion
    return (1.0 - 2.0 * (qy * qy + qz * qz),
            2.0 * (qx * qy + qz * qw),
            2.0 * (qx * qz - qy * qw))


def _option(kind, base_shift, travel, target_position, resulting_radius, within):
    return {"kind": kind,
            "base_translation_robot_m": base_shift,
            "retract_along_approach_m": travel,
            "resulting_target_position_world_m": target_position,
            "resulting_radius_m": resulting_radius,
            "within_limits": bool(within)}


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    position = _fixed(data.get("target_position_world_m"), 3)
    raw_quaternion = _fixed(data.get("target_quaternion_xyzw"), 4)
    quaternion = None
    if raw_quaternion is not None:
        norm = math.sqrt(sum(item * item for item in raw_quaternion))
        if norm > EPS:
            quaternion = [item / norm for item in raw_quaternion]
    base = _read_base(data.get("base"))
    joint4 = _float_or_none(data.get("joint4_position_m"))
    raw_payload = data.get("payload_held")
    payload = raw_payload if isinstance(raw_payload, bool) else None
    inset = _float_or_none(data.get("commanded_inset_depth_m"))
    limits = data.get("correction_limits")
    limits = limits if isinstance(limits, dict) else {}
    shift_budget = _float_or_none(limits.get("base_translation_max_m"))
    min_inset = _float_or_none(limits.get("min_inset_depth_m"))
    probe, probe_status, probe_usable = _read_probe(data.get("pose_probe"))

    joint4_valid = (joint4 is not None
                    and -JOINT4_RANGE_TOL_M - EPS <= joint4
                    and joint4 <= JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS)
    remaining = max(0.0, JOINT4_MAX_M - joint4) if joint4_valid else None

    forward = None
    lateral = None
    radius = None
    height = None
    if position is not None and base is not None:
        dx = position[0] - base["x"]
        dy = position[1] - base["y"]
        cos_yaw = math.cos(base["yaw_rad"])
        sin_yaw = math.sin(base["yaw_rad"])
        forward = cos_yaw * dx + sin_yaw * dy
        lateral = -sin_yaw * dx + cos_yaw * dy
        radius = math.hypot(forward, lateral)
        height = position[2] - base["z"]

    checks = (
        ("beyond_max_reach", radius is not None and radius > REACH_MAX_M + EPS),
        ("inside_min_reach", radius is not None and radius < REACH_MIN_M - EPS),
        ("below_min_tcp_height", radius is not None and height < TCP_MIN_ABOVE_BASE_M - EPS),
        ("joint4_headroom_insufficient",
         radius is not None and remaining is not None
         and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS),
    )
    violation = None
    for name, holds in checks:
        if holds:
            violation = name
            break

    correction = None
    if violation in ("beyond_max_reach", "inside_min_reach") and radius is not None and radius > EPS:
        if violation == "beyond_max_reach":
            gap = radius - REACH_MAX_M
            sign = 1.0
        else:
            gap = REACH_MIN_M - radius
            sign = -1.0
        shift = [sign * gap * forward / radius, sign * gap * lateral / radius]
        base_option = _option(
            "base_translation",
            shift,
            None,
            list(position),
            math.hypot(forward - shift[0], lateral - shift[1]),
            shift_budget is not None and math.hypot(shift[0], shift[1]) <= shift_budget + EPS)
        retract_option = None
        if violation == "beyond_max_reach" and quaternion is not None:
            ax, ay, az = _axis_column(quaternion)
            if math.hypot(ax, ay) >= MIN_APPROACH_HORIZONTAL:
                projection = forward * ax + lateral * ay
                horizontal_sq = ax * ax + ay * ay
                constant = forward * forward + lateral * lateral - REACH_MAX_M * REACH_MAX_M
                discriminant = projection * projection - horizontal_sq * constant
                if projection > 0.0 and discriminant >= 0.0:
                    travel = (projection - math.sqrt(discriminant)) / horizontal_sq
                    if math.isfinite(travel) and travel > 0.0:
                        if inset is None or min_inset is None:
                            within = False
                        else:
                            within = travel <= max(0.0, inset - min_inset) + EPS
                        retract_option = _option(
                            "approach_retract",
                            None,
                            travel,
                            [position[0] - travel * ax,
                             position[1] - travel * ay,
                             position[2] - travel * az],
                            math.hypot(forward - travel * ax, lateral - travel * ay),
                            within)
        ordered = ([retract_option, base_option] if payload is True
                   else [base_option, retract_option])
        ordered = [option for option in ordered if option is not None]
        correction = next((option for option in ordered if option["within_limits"]),
                          ordered[0] if ordered else None)

    if radius is None:
        status = "unknown"
    elif violation in ("beyond_max_reach", "inside_min_reach"):
        status = ("correction_required"
                  if correction is not None and correction["within_limits"] else "infeasible")
    elif violation is not None:
        status = "infeasible"
    elif remaining is None or not probe_usable:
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
        elif not probe_usable:
            reachable_reason = "pose_probe_unavailable"
        else:
            reachable_reason = "pose_probe_not_found"

    residual_position, residual_position_reason = _residual_value(probe, probe_usable, "position_error_m")
    residual_orientation, residual_orientation_reason = _residual_value(probe, probe_usable, "orientation_error_deg")

    if position is None:
        radius_reason = "target_position_unavailable"
        height_reason = "target_position_unavailable"
    elif base is None:
        radius_reason = "base_pose_unavailable"
        height_reason = "base_pose_unavailable"
    else:
        radius_reason = None
        height_reason = None

    if joint4 is None:
        remaining_reason = "joint_state_unavailable"
    elif not joint4_valid:
        remaining_reason = "joint4_out_of_range"
    else:
        remaining_reason = None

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

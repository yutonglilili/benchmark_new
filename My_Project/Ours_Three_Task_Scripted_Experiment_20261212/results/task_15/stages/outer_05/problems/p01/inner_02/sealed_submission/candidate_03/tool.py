import math

PI = math.pi

# reason chains, highest priority first
SHORTFALL_REASONS = (
    "grasp_position_unavailable",
    "current_tcp_unavailable",
    "joint_state_unavailable",
    "joint4_not_finite",
)
CLOSING_ORDER = (
    "object_cloud_missing",
    "grasp_position_unavailable",
    "closing_axis_unavailable",
)


def _finite(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _index(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    number = _finite(value)
    if number is None or not float(number).is_integer() or number < 0:
        return None
    return int(number)


def _triple(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    numbers = [_finite(item) for item in value]
    if any(number is None for number in numbers):
        return None
    return numbers


def _quaternion(value):
    """Unit xyzw quaternion; None for absent, non-finite or zero-norm input."""
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    numbers = [_finite(item) for item in value]
    if any(number is None for number in numbers):
        return None
    norm = math.sqrt(sum(number * number for number in numbers))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [number / norm for number in numbers]


def _conjugate(quat):
    x, y, z, w = quat
    return [-x, -y, -z, w]


def _hamilton(left, right):
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return [lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
            lw * rw - lx * rx - ly * ry - lz * rz]


def _tcp_axes(quat):
    x, y, z, w = quat
    approach = [1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y + w * z),
                2.0 * (x * z - w * y)]
    opening = [2.0 * (x * y - w * z),
               1.0 - 2.0 * (x * x + z * z),
               2.0 * (y * z + w * x)]
    return approach, opening


def _shortest_angle(first, second):
    product = _hamilton(_conjugate(first), second)
    vector = math.sqrt(product[0] ** 2 + product[1] ** 2 + product[2] ** 2)
    angle = 2.0 * math.atan2(vector, abs(product[3]))
    return min(max(angle, 0.0), PI)


def _close_fields(points, grasp, raw_quat, span, slab):
    """Width/sigma/shortfall/status plus one reason slot per nullable closing field."""
    result = {
        "points": 0,
        "width": None, "sigma": None, "shortfall": None,
        "status": "unknown",
        "width_reason": None, "sigma_reason": None,
        "shortfall_reason": None, "status_reason": None,
    }
    blocking = None
    if not isinstance(points, (list, tuple)) or len(points) == 0:
        blocking = CLOSING_ORDER[0]
    elif grasp is None:
        blocking = CLOSING_ORDER[1]
    elif _quaternion(raw_quat) is None:
        blocking = CLOSING_ORDER[2]
    if blocking is not None:
        for key in ("width_reason", "sigma_reason", "shortfall_reason", "status_reason"):
            result[key] = blocking
        return result

    approach, opening = _tcp_axes(_quaternion(raw_quat))
    coordinates = []
    for raw in points:
        point = _triple(raw)
        if point is None:
            continue
        dx = point[0] - grasp[0]
        dy = point[1] - grasp[1]
        dz = point[2] - grasp[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            coordinates.append(dx * opening[0] + dy * opening[1] + dz * opening[2])

    count = len(coordinates)
    result["points"] = count
    if count == 0:
        for key in ("width_reason", "sigma_reason", "shortfall_reason", "status_reason"):
            result[key] = "object_cloud_too_sparse_at_grasp_plane"
        return result
    if count == 1:
        result["width"] = 0.0
        for key in ("sigma_reason", "shortfall_reason", "status_reason"):
            result[key] = "too_few_points_for_sigma"
        return result

    ordered = sorted(coordinates)
    result["width"] = ordered[-1] - ordered[0]
    mean = math.fsum(ordered) / count
    departed = math.fsum((coordinate - mean) ** 2 for coordinate in ordered)
    result["sigma"] = 2.0 * math.sqrt(departed / (count - 1)) / math.sqrt(count)

    if span is None:
        result["shortfall_reason"] = "finger_span_setting_unavailable"
        result["status_reason"] = "finger_span_setting_unavailable"
        return result
    shortfall = result["width"] - span
    result["shortfall"] = shortfall
    result["status"] = "exceeded" if shortfall > 0.0 else "ok"
    return result


def _shared_state(data):
    joints = data.get("joints_20d")
    position = None
    reason = None
    joint_index = _index(data.get("joint4_index"))
    if not isinstance(joints, (list, tuple)) or joint_index is None:
        reason = "joint_state_unavailable"
    elif joint_index >= len(joints):
        reason = "joint_state_unavailable"
    else:
        value = _finite(joints[joint_index])
        if value is None:
            reason = "joint4_not_finite"
        else:
            position = value

    upper = 0.46
    bounds = data.get("joint4_bounds_m")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        published = _finite(bounds[1])
        if published is not None:
            upper = published

    travel = None if position is None else upper - position
    margin = _finite(data.get("joint4_margin_tolerance_m"))
    if margin is None:
        margin = 1e-6
    at_upper = None if travel is None else bool(travel <= margin)
    return position, travel, at_upper, reason, margin


def _shortfall(grasp, tcp, travel, joint_reason, lift_m):
    """(shortfall, reason) with the published grasp -> tcp -> joints reason chain."""
    for reason in SHORTFALL_REASONS:
        if reason == "grasp_position_unavailable" and grasp is None:
            return None, reason
        if reason == "current_tcp_unavailable" and tcp is None:
            return None, reason
        if reason == "joint_state_unavailable" and joint_reason == "joint_state_unavailable":
            return None, reason
        if reason == "joint4_not_finite" and joint_reason == "joint4_not_finite":
            return None, reason
    rise = grasp[2] + lift_m - tcp[2]
    shortfall = rise - travel
    return (shortfall if shortfall > 0.0 else 0.0), None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    raw_candidates = data.get("candidates")
    if not isinstance(raw_candidates, (list, tuple)):
        raw_candidates = []

    lift_m = _finite(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = 0.10
    slab = _finite(data.get("grasp_plane_slab_m"))
    if slab is None:
        slab = 0.010
    transverse_tol = _finite(data.get("transverse_tolerance_m"))
    if transverse_tol is None:
        transverse_tol = 0.0
    orientation_tol = _finite(data.get("orientation_tolerance_rad"))
    if orientation_tol is None:
        orientation_tol = 0.0
    span = _finite(data.get("finger_span_max_m"))
    budget = _index(data.get("step_budget_steps"))

    joint_position, travel, at_upper, joint_reason, margin = _shared_state(data)
    tcp = _triple(data.get("current_tcp_position_m"))
    cloud = data.get("object_points")

    records = []
    for offset, raw in enumerate(raw_candidates):
        candidate = raw if isinstance(raw, dict) else {}
        label = _index(candidate.get("candidate_index"))
        if label is None:
            label = offset

        pregrasp = _triple(candidate.get("pregrasp_position_m"))
        grasp = _triple(candidate.get("grasp_position_m"))
        pregrasp_quat = _quaternion(candidate.get("pregrasp_quaternion_xyzw"))
        grasp_quat = _quaternion(candidate.get("grasp_quaternion_xyzw"))

        transverse = None
        if pregrasp is None:
            transverse_reason = "pregrasp_position_unavailable"
        elif grasp is None:
            transverse_reason = "grasp_position_unavailable"
        else:
            transverse = math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
            transverse_reason = None

        if pregrasp_quat is None:
            orientation = None
            orientation_reason = "pregrasp_quaternion_unavailable"
        elif grasp_quat is None:
            orientation = None
            orientation_reason = "grasp_quaternion_unavailable"
        else:
            orientation = _shortest_angle(pregrasp_quat, grasp_quat)
            orientation_reason = None

        if transverse is None or orientation is None:
            arm_motion = None
            arm_reason = "approach_geometry_unavailable"
        else:
            arm_motion = bool(transverse > transverse_tol or orientation > orientation_tol)
            arm_reason = None

        if grasp is None:
            rise = None
            rise_reason = "grasp_position_unavailable"
        elif tcp is None:
            rise = None
            rise_reason = "current_tcp_unavailable"
        else:
            rise = grasp[2] + lift_m - tcp[2]
            rise_reason = None

        shortfall, shortfall_reason = _shortfall(grasp, tcp, travel, joint_reason, lift_m)
        closing = _close_fields(cloud, grasp, candidate.get("grasp_quaternion_xyzw"), span, slab)

        if shortfall is not None and shortfall > margin:
            status, binding = "unrealizable", "joint4_travel_exceeded"
        elif closing["status"] == "exceeded":
            status, binding = "unrealizable", "closing_span_exceeded"
        elif shortfall is None:
            status = "unknown"
            if shortfall_reason == "current_tcp_unavailable":
                binding = "current_tcp_unavailable"
            elif shortfall_reason == "grasp_position_unavailable":
                binding = "grasp_position_unavailable"
            else:
                binding = "joint4_state_unavailable"
        else:
            status, binding = "realizable", "none"

        records.append({
            "candidate_index": label,
            "approach_status": status,
            "binding_limitation": binding,
            "approach_transverse_m": transverse,
            "approach_orientation_change_rad": orientation,
            "arm_motion_required": arm_motion,
            "required_joint4_rise_m": rise,
            "joint4_shortfall_m": shortfall,
            "joint_limit_clamp": None,
            "closing_width_m": closing["width"],
            "closing_width_sigma_m": closing["sigma"],
            "closing_span_shortfall_m": closing["shortfall"],
            "closing_status": closing["status"],
            "closing_points_used": closing["points"],
            "needs_plan_beyond_step_budget": None,
            "unavailable_reason": {
                "approach_transverse_m": transverse_reason,
                "approach_orientation_change_rad": orientation_reason,
                "arm_motion_required": arm_reason,
                "required_joint4_rise_m": rise_reason,
                "joint4_shortfall_m": shortfall_reason,
                "joint_limit_clamp": "no_public_joint_target",
                "closing_width_m": closing["width_reason"],
                "closing_width_sigma_m": closing["sigma_reason"],
                "closing_span_shortfall_m": closing["shortfall_reason"],
                "closing_status": closing["status_reason"],
                "needs_plan_beyond_step_budget": "no_public_step_travel_model",
            },
        })

    return {
        "n_candidates": len(records),
        "joint4_position_m": joint_position,
        "joint4_travel_remaining_m": travel,
        "joint4_at_upper_bound": at_upper,
        "step_budget_steps": budget,
        "unavailable_reason": {
            "joint4_position_m": joint_reason,
            "joint4_travel_remaining_m": joint_reason,
            "joint4_at_upper_bound": joint_reason,
            "step_budget_steps": None if budget is not None else "caller_step_budget_unavailable",
        },
        "candidates": records,
    }

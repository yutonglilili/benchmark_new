import math


def _f(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _int_like(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and float(value).is_integer():
        return int(value)
    return None


def _v3(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return None
    vals = []
    for item in raw:
        val = _f(item)
        if val is None:
            return None
        vals.append(val)
    return vals


def _q4(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    vals = []
    for item in raw:
        val = _f(item)
        if val is None:
            return None
        vals.append(val)
    return vals


def _unit(raw):
    q = _q4(raw)
    if q is None:
        return None
    x, y, z, w = q
    n2 = x * x + y * y + z * z + w * w
    if not math.isfinite(n2) or n2 <= 0.0:
        return None
    n = math.sqrt(n2)
    return [x / n, y / n, z / n, w / n]


def _columns(q):
    x, y, z, w = q
    approach = (1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y + w * z),
                2.0 * (x * z - w * y))
    opening = (2.0 * (x * y - w * z),
               1.0 - 2.0 * (x * x + z * z),
               2.0 * (y * z + w * x))
    return approach, opening


def _quat_angle(q1, q2):
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    rw = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    rx = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    ry = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    rz = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    ang = 2.0 * math.atan2(math.sqrt(rx * rx + ry * ry + rz * rz), abs(rw))
    if ang < 0.0:
        ang = 0.0
    if ang > math.pi:
        ang = math.pi
    return ang


def _closing(points, g, raw_q, span, slab):
    out = {"points": 0, "width": None, "sigma": None, "shortfall": None,
           "status": "unknown",
           "reason_width": None, "reason_sigma": None,
           "reason_shortfall": None, "reason_status": None}
    keys = ("reason_width", "reason_sigma", "reason_shortfall", "reason_status")
    if not isinstance(points, (list, tuple)) or len(points) == 0:
        for key in keys:
            out[key] = "object_cloud_missing"
        return out
    if g is None:
        for key in keys:
            out[key] = "grasp_position_unavailable"
        return out
    q = _unit(raw_q)
    if q is None:
        for key in keys:
            out[key] = "closing_axis_unavailable"
        return out
    approach, opening = _columns(q)
    values = []
    for raw in points:
        point = _v3(raw)
        if point is None:
            continue
        dx = point[0] - g[0]
        dy = point[1] - g[1]
        dz = point[2] - g[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            values.append(dx * opening[0] + dy * opening[1] + dz * opening[2])
    n = len(values)
    out["points"] = n
    if n == 0:
        for key in keys:
            out[key] = "object_cloud_too_sparse_at_grasp_plane"
        return out
    if n == 1:
        out["width"] = 0.0
        for key in ("reason_sigma", "reason_shortfall", "reason_status"):
            out[key] = "too_few_points_for_sigma"
        return out
    low = min(values)
    high = max(values)
    out["width"] = high - low
    mean = math.fsum(values) / n
    variance = math.fsum((value - mean) * (value - mean) for value in values) / (n - 1)
    out["sigma"] = 2.0 * math.sqrt(variance) / math.sqrt(n)
    if span is None:
        out["reason_shortfall"] = "finger_span_setting_unavailable"
        out["reason_status"] = "finger_span_setting_unavailable"
        return out
    shortfall = out["width"] - span
    out["shortfall"] = shortfall
    out["status"] = "exceeded" if shortfall > 0.0 else "ok"
    return out


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    candidates = data.get("candidates")
    if not isinstance(candidates, (list, tuple)):
        candidates = []

    joints = data.get("joints_20d")
    j4_index = _int_like(data.get("joint4_index"))

    bounds = data.get("joint4_bounds_m")
    upper = None
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        upper = _f(bounds[1])
    if upper is None:
        upper = 0.46

    margin_tol = _f(data.get("joint4_margin_tolerance_m"))
    if margin_tol is None:
        margin_tol = 1e-6
    lift_m = _f(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = 0.10
    span = _f(data.get("finger_span_max_m"))
    orientation_tol = _f(data.get("orientation_tolerance_rad"))
    if orientation_tol is None:
        orientation_tol = 0.0
    transverse_tol = _f(data.get("transverse_tolerance_m"))
    if transverse_tol is None:
        transverse_tol = 0.0
    slab = _f(data.get("grasp_plane_slab_m"))
    if slab is None:
        slab = 0.010
    budget = _int_like(data.get("step_budget_steps"))
    if budget is not None and budget < 0:
        budget = None

    j4_position = None
    joint_reason = None
    if (not isinstance(joints, (list, tuple)) or j4_index is None
            or j4_index < 0 or j4_index >= len(joints)):
        joint_reason = "joint_state_unavailable"
    else:
        value = _f(joints[j4_index])
        if value is None:
            joint_reason = "joint4_not_finite"
        else:
            j4_position = value

    travel = None
    travel_reason = joint_reason
    if j4_position is not None:
        travel = upper - j4_position
    at_upper = None
    if travel is not None:
        at_upper = bool(travel <= margin_tol)

    tcp = _v3(data.get("current_tcp_position_m"))
    cloud = data.get("object_points")

    records = []
    for position, raw in enumerate(candidates):
        cand = raw if isinstance(raw, dict) else {}
        index = _int_like(cand.get("candidate_index"))
        if index is None:
            index = position
        pregrasp = _v3(cand.get("pregrasp_position_m"))
        grasp = _v3(cand.get("grasp_position_m"))
        pregrasp_q = _unit(cand.get("pregrasp_quaternion_xyzw"))
        grasp_q = _unit(cand.get("grasp_quaternion_xyzw"))

        if pregrasp is None:
            transverse = None
            transverse_reason = "pregrasp_position_unavailable"
        elif grasp is None:
            transverse = None
            transverse_reason = "grasp_position_unavailable"
        else:
            transverse = math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
            transverse_reason = None

        if pregrasp_q is None:
            orientation = None
            orientation_reason = "pregrasp_quaternion_unavailable"
        elif grasp_q is None:
            orientation = None
            orientation_reason = "grasp_quaternion_unavailable"
        else:
            orientation = _quat_angle(pregrasp_q, grasp_q)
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

        if grasp is None:
            shortfall = None
            shortfall_reason = "grasp_position_unavailable"
        elif tcp is None:
            shortfall = None
            shortfall_reason = "current_tcp_unavailable"
        elif joint_reason == "joint_state_unavailable":
            shortfall = None
            shortfall_reason = "joint_state_unavailable"
        elif joint_reason == "joint4_not_finite":
            shortfall = None
            shortfall_reason = "joint4_not_finite"
        else:
            shortfall = rise - travel
            if shortfall < 0.0:
                shortfall = 0.0
            shortfall_reason = None

        closing = _closing(cloud, grasp, cand.get("grasp_quaternion_xyzw"), span, slab)

        if shortfall is not None and shortfall > margin_tol:
            status = "unrealizable"
            binding = "joint4_travel_exceeded"
        elif closing["status"] == "exceeded":
            status = "unrealizable"
            binding = "closing_span_exceeded"
        elif shortfall is None:
            status = "unknown"
            if shortfall_reason in ("joint_state_unavailable", "joint4_not_finite"):
                binding = "joint4_state_unavailable"
            elif shortfall_reason == "current_tcp_unavailable":
                binding = "current_tcp_unavailable"
            else:
                binding = "grasp_position_unavailable"
        else:
            status = "realizable"
            binding = "none"

        records.append({
            "candidate_index": index,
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
                "closing_width_m": closing["reason_width"],
                "closing_width_sigma_m": closing["reason_sigma"],
                "closing_span_shortfall_m": closing["reason_shortfall"],
                "closing_status": closing["reason_status"],
                "needs_plan_beyond_step_budget": "no_public_step_travel_model",
            },
        })

    return {
        "n_candidates": len(records),
        "joint4_position_m": j4_position,
        "joint4_travel_remaining_m": travel,
        "joint4_at_upper_bound": at_upper,
        "step_budget_steps": budget,
        "unavailable_reason": {
            "joint4_position_m": joint_reason,
            "joint4_travel_remaining_m": travel_reason,
            "joint4_at_upper_bound": travel_reason,
            "step_budget_steps": None if budget is not None else "caller_step_budget_unavailable",
        },
        "candidates": records,
    }

import math

try:
    import numpy as _np
except Exception:
    _np = None


DEFAULTS = {
    "joint4_upper_m": 0.46,
    "lift_m": 0.10,
    "margin_tol_m": 1e-6,
    "slab_m": 0.010,
}


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _whole(value):
    number = None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or not float(number).is_integer():
        return None
    return int(number)


def _triple(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return None
    out = []
    for item in raw:
        v = _num(item)
        if v is None:
            return None
        out.append(v)
    return out


def _quad(raw):
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    out = []
    for item in raw:
        v = _num(item)
        if v is None:
            return None
        out.append(v)
    return out


def _unit(raw):
    q = _quad(raw)
    if q is None:
        return None
    norm = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return (q[0] / norm, q[1] / norm, q[2] / norm, q[3] / norm)


def _basis(q):
    x, y, z, w = q
    approach = (1.0 - 2.0 * (y * y + z * z),
                2.0 * (x * y + w * z),
                2.0 * (x * z - w * y))
    opening = (2.0 * (x * y - w * z),
               1.0 - 2.0 * (x * x + z * z),
               2.0 * (y * z + w * x))
    return approach, opening


def _relative_angle(q1, q2):
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    dw = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    dx = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2
    dy = w1 * y2 + x1 * z2 - y1 * w2 - z1 * x2
    dz = w1 * z2 - x1 * y2 + y1 * x2 - z1 * w2
    angle = 2.0 * math.atan2(math.sqrt(dx * dx + dy * dy + dz * dz), abs(dw))
    if angle < 0.0:
        return 0.0
    if angle > math.pi:
        return math.pi
    return angle


def _projections(raw_points, origin, approach, opening, slab):
    """Opening-axis coordinates of the points inside the slab, vectorized when possible."""
    if _np is not None:
        try:
            cloud = _np.asarray(raw_points, dtype=float)
        except (TypeError, ValueError):
            cloud = None
        if cloud is not None and cloud.ndim == 2 and cloud.shape[1] == 3:
            rel = cloud - _np.asarray(origin, dtype=float)
            rel = rel[_np.all(_np.isfinite(rel), axis=1)]
            if rel.shape[0] == 0:
                return []
            along = rel @ _np.asarray(approach, dtype=float)
            inside = rel[_np.abs(along) <= slab]
            if inside.shape[0] == 0:
                return []
            cross = inside @ _np.asarray(opening, dtype=float)
            return [float(v) for v in cross]
        return []
    values = []
    for raw in raw_points:
        point = _triple(raw)
        if point is None:
            continue
        dx = point[0] - origin[0]
        dy = point[1] - origin[1]
        dz = point[2] - origin[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            values.append(dx * opening[0] + dy * opening[1] + dz * opening[2])
    return values


def _closing(raw_points, grasp, raw_quat, span, slab):
    fields = {
        "points": 0, "width": None, "sigma": None, "shortfall": None,
        "status": "unknown",
        "width_reason": None, "sigma_reason": None,
        "shortfall_reason": None, "status_reason": None,
    }

    def blank(reason):
        fields["width_reason"] = reason
        fields["sigma_reason"] = reason
        fields["shortfall_reason"] = reason
        fields["status_reason"] = reason
        return fields

    if not isinstance(raw_points, (list, tuple)) or len(raw_points) == 0:
        return blank("object_cloud_missing")
    if grasp is None:
        return blank("grasp_position_unavailable")
    unit = _unit(raw_quat)
    if unit is None:
        return blank("closing_axis_unavailable")
    approach, opening = _basis(unit)
    values = _projections(raw_points, grasp, approach, opening, slab)
    n = len(values)
    fields["points"] = n
    if n == 0:
        return blank("object_cloud_too_sparse_at_grasp_plane")
    if n == 1:
        fields["width"] = 0.0
        fields["sigma_reason"] = "too_few_points_for_sigma"
        fields["shortfall_reason"] = "too_few_points_for_sigma"
        fields["status_reason"] = "too_few_points_for_sigma"
        return fields

    high = max(values)
    low = min(values)
    fields["width"] = high - low
    mean = math.fsum(values) / n
    spread = math.fsum((v - mean) * (v - mean) for v in values)
    fields["sigma"] = 2.0 * math.sqrt(spread / (n - 1)) / math.sqrt(n)
    if span is None:
        fields["shortfall_reason"] = "finger_span_setting_unavailable"
        fields["status_reason"] = "finger_span_setting_unavailable"
        return fields
    shortfall = fields["width"] - span
    fields["shortfall"] = shortfall
    fields["status"] = "exceeded" if shortfall > 0.0 else "ok"
    return fields


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    raw_candidates = data.get("candidates")
    candidates = list(raw_candidates) if isinstance(raw_candidates, (list, tuple)) else []

    joints = data.get("joints_20d")
    index = _whole(data.get("joint4_index"))

    bounds = data.get("joint4_bounds_m")
    upper = DEFAULTS["joint4_upper_m"]
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        candidate_upper = _num(bounds[1])
        if candidate_upper is not None:
            upper = candidate_upper

    margin_tol = _num(data.get("joint4_margin_tolerance_m"))
    if margin_tol is None:
        margin_tol = DEFAULTS["margin_tol_m"]
    lift_m = _num(data.get("postgrasp_lift_m"))
    if lift_m is None:
        lift_m = DEFAULTS["lift_m"]
    slab = _num(data.get("grasp_plane_slab_m"))
    if slab is None:
        slab = DEFAULTS["slab_m"]
    orientation_tol = _num(data.get("orientation_tolerance_rad"))
    if orientation_tol is None:
        orientation_tol = 0.0
    transverse_tol = _num(data.get("transverse_tolerance_m"))
    if transverse_tol is None:
        transverse_tol = 0.0
    span = _num(data.get("finger_span_max_m"))
    budget = _whole(data.get("step_budget_steps"))
    if budget is not None and budget < 0:
        budget = None

    joint_position = None
    joint_reason = None
    if not isinstance(joints, (list, tuple)) or index is None:
        joint_reason = "joint_state_unavailable"
    elif index < 0 or index >= len(joints):
        joint_reason = "joint_state_unavailable"
    else:
        value = _num(joints[index])
        if value is None:
            joint_reason = "joint4_not_finite"
        else:
            joint_position = value

    travel = None if joint_position is None else upper - joint_position
    travel_reason = joint_reason
    at_upper = None if travel is None else bool(travel <= margin_tol)

    tcp = _triple(data.get("current_tcp_position_m"))
    cloud = data.get("object_points")

    records = []
    for offset, raw in enumerate(candidates):
        cand = raw if isinstance(raw, dict) else {}
        cand_index = _whole(cand.get("candidate_index"))
        if cand_index is None:
            cand_index = offset
        pregrasp = _triple(cand.get("pregrasp_position_m"))
        grasp = _triple(cand.get("grasp_position_m"))
        pregrasp_q = _unit(cand.get("pregrasp_quaternion_xyzw"))
        grasp_q = _unit(cand.get("grasp_quaternion_xyzw"))

        transverse = None
        if pregrasp is None:
            transverse_reason = "pregrasp_position_unavailable"
        elif grasp is None:
            transverse_reason = "grasp_position_unavailable"
        else:
            transverse = math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
            transverse_reason = None

        orientation = None
        if pregrasp_q is None:
            orientation_reason = "pregrasp_quaternion_unavailable"
        elif grasp_q is None:
            orientation_reason = "grasp_quaternion_unavailable"
        else:
            orientation = _relative_angle(pregrasp_q, grasp_q)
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

        shortfall = None
        if grasp is None:
            shortfall_reason = "grasp_position_unavailable"
        elif tcp is None:
            shortfall_reason = "current_tcp_unavailable"
        elif joint_reason is not None:
            shortfall_reason = joint_reason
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
            "candidate_index": cand_index,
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
            "joint4_travel_remaining_m": travel_reason,
            "joint4_at_upper_bound": travel_reason,
            "step_budget_steps": None if budget is not None else "caller_step_budget_unavailable",
        },
        "candidates": records,
    }

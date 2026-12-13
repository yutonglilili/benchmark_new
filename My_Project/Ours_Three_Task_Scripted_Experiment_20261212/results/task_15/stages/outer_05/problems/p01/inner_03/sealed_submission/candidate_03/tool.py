import math

_K = ("closing_width_m", "closing_width_sigma_m", "closing_span_shortfall_m", "closing_status")
_SIGMA_RESTRICTED = ("closing_width_sigma_m", "closing_span_shortfall_m", "closing_status")
_SPAN_RESTRICTED = ("closing_span_shortfall_m", "closing_status")
_BINDING_BY_REASON = {
    "grasp_position_unavailable": "grasp_position_unavailable",
    "current_tcp_unavailable": "current_tcp_unavailable",
    "joint_state_unavailable": "joint4_state_unavailable",
    "joint4_not_finite": "joint4_state_unavailable",
}
_DEFAULTS = {
    "postgrasp_lift_m": 0.0,
    "grasp_plane_slab_m": 0.01,
    "transverse_tolerance_m": 0.001,
    "orientation_tolerance_rad": 0.017453292519943295,
    "joint4_margin_tolerance_m": 1e-6,
}


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _vec(v, n):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        return None
    vals = []
    for c in v:
        f = _num(c)
        if f is None:
            return None
        vals.append(f)
    return tuple(vals)


def _quat(q):
    vals = _vec(q, 4)
    if vals is None:
        return None
    norm = math.sqrt(vals[0] * vals[0] + vals[1] * vals[1] + vals[2] * vals[2] + vals[3] * vals[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return (vals[0] / norm, vals[1] / norm, vals[2] / norm, vals[3] / norm)


def _basis(q):
    x, y, z, w = q
    approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return approach, closing


def _theta(q1, q2):
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    vx = w1 * x2 - w2 * x1 - y1 * z2 + z1 * y2
    vy = w1 * y2 - w2 * y1 - z1 * x2 + x1 * z2
    vz = w1 * z2 - w2 * z1 - x1 * y2 + y1 * x2
    return 2.0 * math.atan2(math.sqrt(vx * vx + vy * vy + vz * vz), abs(w))


def _table(reason):
    return dict((k, reason) for k in _K)


def _closing_blocked(gp, gq, cloud_ok):
    if not cloud_ok:
        return None, 0, _table("object_cloud_missing")
    if gp is None:
        return None, 0, _table("grasp_position_unavailable")
    if gq is None:
        return None, 0, _table("closing_axis_unavailable")
    return False


def _closing(gp, gq, pts, cloud_ok, span, slab):
    blocked = _closing_blocked(gp, gq, cloud_ok)
    if blocked is not False:
        width, n, table = blocked
        return width, None, None, None, n, table
    approach, closing = _basis(gq)
    gx, gy, gz = gp
    proj = []
    for q in pts:
        dx, dy, dz = q[0] - gx, q[1] - gy, q[2] - gz
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            proj.append(dx * closing[0] + dy * closing[1] + dz * closing[2])
    n = len(proj)
    if n == 0:
        return None, None, None, None, 0, _table("object_cloud_too_sparse_at_grasp_plane")
    table = _table(None)
    width = max(proj) - min(proj)
    if n < 2:
        for k in _SIGMA_RESTRICTED:
            table[k] = "too_few_points_for_sigma"
        return width, None, None, None, n, table
    mean = math.fsum(proj) / n
    variance = math.fsum([(s - mean) * (s - mean) for s in proj]) / (n - 1)
    sigma = math.sqrt(variance) * 2.0 / math.sqrt(n)
    if span is None:
        for k in _SPAN_RESTRICTED:
            table[k] = "finger_span_setting_unavailable"
        return width, sigma, None, None, n, table
    short = width - span
    return width, sigma, short, ("exceeded" if short > 0.0 else "ok"), n, table


def _verdict(shortfall, shortfall_reason, closing_status, margin):
    if shortfall is not None and shortfall > margin:
        return "unrealizable", "joint4_travel_exceeded"
    if closing_status == "exceeded":
        return "unrealizable", "closing_span_exceeded"
    if shortfall is None:
        return "unknown", _BINDING_BY_REASON.get(shortfall_reason, "joint4_state_unavailable")
    return "realizable", "none"


def run(inputs):
    cands = inputs.get("candidates")
    if not isinstance(cands, (list, tuple)):
        cands = []

    raw = inputs.get("object_points")
    pts = []
    if isinstance(raw, (list, tuple)):
        for p in raw:
            v = _vec(p, 3)
            if v is not None:
                pts.append(v)
    cloud_ok = bool(pts)

    consts = {}
    for key, default in _DEFAULTS.items():
        val = _num(inputs.get(key))
        consts[key] = default if val is None else val
    span = _num(inputs.get("finger_span_max_m"))

    joints = inputs.get("joints_20d")
    index = inputs.get("joint4_index")
    joint4 = None
    joint_reason = None
    usable = isinstance(joints, (list, tuple)) and isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(joints)
    if not usable:
        joint_reason = "joint_state_unavailable"
    else:
        joint4 = _num(joints[index])
        if joint4 is None:
            joint_reason = "joint4_not_finite"
    upper = None
    bounds = inputs.get("joint4_bounds_m")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        upper = _num(bounds[1])
    if upper is None:
        joint4 = None
        joint_reason = "joint_state_unavailable"
    travel = None if joint4 is None else upper - joint4
    at_upper = None if travel is None else (travel <= consts["joint4_margin_tolerance_m"])

    raw_budget = inputs.get("step_budget_steps")
    budget = int(raw_budget) if isinstance(raw_budget, int) and not isinstance(raw_budget, bool) and raw_budget >= 0 else None
    tcp = _vec(inputs.get("current_tcp_position_m"), 3)

    records = []
    for cand in cands:
        if not isinstance(cand, dict):
            cand = {}
        raw_index = cand.get("candidate_index")
        ci = int(raw_index) if isinstance(raw_index, int) and not isinstance(raw_index, bool) else 0
        grasp = _vec(cand.get("grasp_position_m"), 3)
        pregrasp = _vec(cand.get("pregrasp_position_m"), 3)
        q_grasp = _quat(cand.get("grasp_quaternion_xyzw"))
        q_pre = _quat(cand.get("pregrasp_quaternion_xyzw"))
        reasons = {}

        pair_rules = (
            ("approach_transverse_m", pregrasp is None, "pregrasp_position_unavailable", grasp is None, "grasp_position_unavailable"),
            ("approach_orientation_change_rad", q_pre is None, "pregrasp_quaternion_unavailable", q_grasp is None, "grasp_quaternion_unavailable"),
            ("required_joint4_rise_m", grasp is None, "grasp_position_unavailable", tcp is None, "current_tcp_unavailable"),
            ("joint4_shortfall_m", grasp is None, "grasp_position_unavailable", tcp is None, "current_tcp_unavailable"),
        )
        resolved = {}
        for field, first_missing, first_reason, second_missing, second_reason in pair_rules:
            if first_missing:
                resolved[field] = None
                reasons[field] = first_reason
            elif second_missing:
                resolved[field] = None
                reasons[field] = second_reason
            else:
                resolved[field] = 0
                reasons[field] = None

        transverse = None if resolved["approach_transverse_m"] is None else math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
        orient = None if resolved["approach_orientation_change_rad"] is None else _theta(q_pre, q_grasp)
        if transverse is None or orient is None:
            arm_motion = None
            reasons["arm_motion_required"] = "approach_geometry_unavailable"
        else:
            arm_motion = bool(transverse > consts["transverse_tolerance_m"] or orient > consts["orientation_tolerance_rad"])
            reasons["arm_motion_required"] = None

        rise = None
        if resolved["required_joint4_rise_m"] is not None:
            rise = grasp[2] + consts["postgrasp_lift_m"] - tcp[2]

        shortfall = None
        if resolved["joint4_shortfall_m"] is not None:
            if joint4 is None:
                reasons["joint4_shortfall_m"] = joint_reason
            else:
                shortfall = max(0.0, rise - travel)

        width, sigma, short, closing_status, npts, closing_reasons = _closing(grasp, q_grasp, pts, cloud_ok, span, consts["grasp_plane_slab_m"])
        reasons.update(closing_reasons)
        reasons["joint_limit_clamp"] = "no_public_joint_target"
        reasons["needs_plan_beyond_step_budget"] = "no_public_step_travel_model"

        status, binding = _verdict(shortfall, reasons["joint4_shortfall_m"], closing_status, consts["joint4_margin_tolerance_m"])

        records.append({
            "candidate_index": ci,
            "approach_status": status,
            "binding_limitation": binding,
            "approach_transverse_m": transverse,
            "approach_orientation_change_rad": orient,
            "arm_motion_required": arm_motion,
            "required_joint4_rise_m": rise,
            "joint4_shortfall_m": shortfall,
            "joint_limit_clamp": None,
            "closing_width_m": width,
            "closing_width_sigma_m": sigma,
            "closing_span_shortfall_m": short,
            "closing_status": closing_status,
            "closing_points_used": int(npts),
            "needs_plan_beyond_step_budget": None,
            "unavailable_reason": reasons,
        })

    header_reasons = {
        "joint4_position_m": joint_reason,
        "joint4_travel_remaining_m": joint_reason,
        "joint4_at_upper_bound": joint_reason,
        "step_budget_steps": None if budget is not None else "caller_step_budget_unavailable",
    }
    return {
        "n_candidates": len(records),
        "joint4_position_m": joint4,
        "joint4_travel_remaining_m": travel,
        "joint4_at_upper_bound": at_upper,
        "step_budget_steps": budget,
        "unavailable_reason": header_reasons,
        "candidates": records,
    }

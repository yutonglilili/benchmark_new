import math

_DEF_LIFT = 0.0
_DEF_SLAB = 0.01
_DEF_TOL_T = 0.001
_DEF_TOL_O = 0.017453292519943295
_DEF_TOL_MARGIN = 1e-6
_CLOSING_KEYS = ("closing_width_m", "closing_width_sigma_m", "closing_span_shortfall_m", "closing_status")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return f


def _arr(v, n):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        return None
    out = []
    for c in v:
        f = _num(c)
        if f is None:
            return None
        out.append(f)
    return tuple(out)


def _unit4(q):
    vals = _arr(q, 4)
    if vals is None:
        return None
    s = vals[0] * vals[0] + vals[1] * vals[1] + vals[2] * vals[2] + vals[3] * vals[3]
    if not math.isfinite(s) or s <= 0.0:
        return None
    n = math.sqrt(s)
    return (vals[0] / n, vals[1] / n, vals[2] / n, vals[3] / n)


def _axes(q):
    x, y, z, w = q
    a = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    b = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return a, b


def _angle(q1, q2):
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    vx = w1 * x2 - w2 * x1 - y1 * z2 + z1 * y2
    vy = w1 * y2 - w2 * y1 - z1 * x2 + x1 * z2
    vz = w1 * z2 - w2 * z1 - x1 * y2 + y1 * x2
    vn = math.sqrt(vx * vx + vy * vy + vz * vz)
    return 2.0 * math.atan2(vn, abs(w))


def _all(reason):
    return dict((k, reason) for k in _CLOSING_KEYS)


def _closing(gp, gq, pts, cloud_ok, span, slab):
    if not cloud_ok:
        return None, None, None, None, 0, _all("object_cloud_missing")
    if gp is None:
        return None, None, None, None, 0, _all("grasp_position_unavailable")
    if gq is None:
        return None, None, None, None, 0, _all("closing_axis_unavailable")
    a, b = _axes(gq)
    ax, ay, az = a
    bx, by, bz = b
    gx, gy, gz = gp
    proj = []
    for q in pts:
        dx = q[0] - gx
        dy = q[1] - gy
        dz = q[2] - gz
        if abs(dx * ax + dy * ay + dz * az) <= slab:
            proj.append(dx * bx + dy * by + dz * bz)
    n = len(proj)
    if n == 0:
        return None, None, None, None, 0, _all("object_cloud_too_sparse_at_grasp_plane")
    width = max(proj) - min(proj)
    if n < 2:
        r = _all(None)
        r["closing_width_sigma_m"] = "too_few_points_for_sigma"
        r["closing_span_shortfall_m"] = "too_few_points_for_sigma"
        r["closing_status"] = "too_few_points_for_sigma"
        return width, None, None, None, n, r
    mean = math.fsum(proj) / n
    ss = 0.0
    for s in proj:
        d = s - mean
        ss += d * d
    sigma = math.sqrt(ss / (n - 1)) * 2.0 / math.sqrt(n)
    if span is None:
        r = _all(None)
        r["closing_span_shortfall_m"] = "finger_span_setting_unavailable"
        r["closing_status"] = "finger_span_setting_unavailable"
        return width, sigma, None, None, n, r
    short = width - span
    return width, sigma, short, ("exceeded" if short > 0.0 else "ok"), n, _all(None)


def run(inputs):
    cands = inputs.get("candidates")
    if not isinstance(cands, (list, tuple)):
        cands = []

    raw = inputs.get("object_points")
    pts = []
    if isinstance(raw, (list, tuple)):
        for p in raw:
            v = _arr(p, 3)
            if v is not None:
                pts.append(v)
    cloud_ok = len(pts) > 0

    js = inputs.get("joints_20d")
    idx = inputs.get("joint4_index")
    jpos = None
    jreason = None
    if not isinstance(js, (list, tuple)):
        jreason = "joint_state_unavailable"
    elif not isinstance(idx, int) or isinstance(idx, bool) or idx < 0 or idx >= len(js):
        jreason = "joint_state_unavailable"
    else:
        jpos = _num(js[idx])
        if jpos is None:
            jreason = "joint4_not_finite"

    upper = None
    bounds = inputs.get("joint4_bounds_m")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        upper = _num(bounds[1])
    if upper is None:
        jpos = None
        jreason = "joint_state_unavailable"

    tol_margin = _num(inputs.get("joint4_margin_tolerance_m"))
    if tol_margin is None:
        tol_margin = _DEF_TOL_MARGIN
    travel = None if jpos is None else upper - jpos
    at_upper = None if travel is None else (travel <= tol_margin)

    sb = inputs.get("step_budget_steps")
    step_budget = None
    if isinstance(sb, int) and not isinstance(sb, bool) and sb >= 0:
        step_budget = int(sb)

    lift = _num(inputs.get("postgrasp_lift_m"))
    if lift is None:
        lift = _DEF_LIFT
    span = _num(inputs.get("finger_span_max_m"))
    slab = _num(inputs.get("grasp_plane_slab_m"))
    if slab is None:
        slab = _DEF_SLAB
    tol_t = _num(inputs.get("transverse_tolerance_m"))
    if tol_t is None:
        tol_t = _DEF_TOL_T
    tol_o = _num(inputs.get("orientation_tolerance_rad"))
    if tol_o is None:
        tol_o = _DEF_TOL_O
    tcp = _arr(inputs.get("current_tcp_position_m"), 3)

    out = []
    for c in cands:
        if not isinstance(c, dict):
            c = {}
        ci = c.get("candidate_index")
        if not isinstance(ci, int) or isinstance(ci, bool):
            ci = 0
        gp = _arr(c.get("grasp_position_m"), 3)
        pp = _arr(c.get("pregrasp_position_m"), 3)
        gq = _unit4(c.get("grasp_quaternion_xyzw"))
        pq = _unit4(c.get("pregrasp_quaternion_xyzw"))
        reasons = {}

        if pp is None:
            transverse = None
            reasons["approach_transverse_m"] = "pregrasp_position_unavailable"
        elif gp is None:
            transverse = None
            reasons["approach_transverse_m"] = "grasp_position_unavailable"
        else:
            transverse = math.hypot(gp[0] - pp[0], gp[1] - pp[1])
            reasons["approach_transverse_m"] = None

        if pq is None:
            orient = None
            reasons["approach_orientation_change_rad"] = "pregrasp_quaternion_unavailable"
        elif gq is None:
            orient = None
            reasons["approach_orientation_change_rad"] = "grasp_quaternion_unavailable"
        else:
            orient = _angle(pq, gq)
            reasons["approach_orientation_change_rad"] = None

        if transverse is None or orient is None:
            arm_motion = None
            reasons["arm_motion_required"] = "approach_geometry_unavailable"
        else:
            arm_motion = bool(transverse > tol_t or orient > tol_o)
            reasons["arm_motion_required"] = None

        if gp is None:
            rise = None
            reasons["required_joint4_rise_m"] = "grasp_position_unavailable"
        elif tcp is None:
            rise = None
            reasons["required_joint4_rise_m"] = "current_tcp_unavailable"
        else:
            rise = gp[2] + lift - tcp[2]
            reasons["required_joint4_rise_m"] = None

        if gp is None:
            shortfall = None
            reasons["joint4_shortfall_m"] = "grasp_position_unavailable"
        elif tcp is None:
            shortfall = None
            reasons["joint4_shortfall_m"] = "current_tcp_unavailable"
        elif jpos is None:
            shortfall = None
            reasons["joint4_shortfall_m"] = jreason
        else:
            shortfall = max(0.0, rise - travel)
            reasons["joint4_shortfall_m"] = None

        width, sigma, short, cstatus, npts, creasons = _closing(gp, gq, pts, cloud_ok, span, slab)
        reasons.update(creasons)
        reasons["joint_limit_clamp"] = "no_public_joint_target"
        reasons["needs_plan_beyond_step_budget"] = "no_public_step_travel_model"

        if shortfall is not None and shortfall > tol_margin:
            status = "unrealizable"
            binding = "joint4_travel_exceeded"
        elif cstatus == "exceeded":
            status = "unrealizable"
            binding = "closing_span_exceeded"
        elif shortfall is None:
            status = "unknown"
            why = reasons.get("joint4_shortfall_m")
            if why == "grasp_position_unavailable":
                binding = "grasp_position_unavailable"
            elif why == "current_tcp_unavailable":
                binding = "current_tcp_unavailable"
            else:
                binding = "joint4_state_unavailable"
        else:
            status = "realizable"
            binding = "none"

        out.append({
            "candidate_index": int(ci),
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
            "closing_status": cstatus,
            "closing_points_used": int(npts),
            "needs_plan_beyond_step_budget": None,
            "unavailable_reason": reasons,
        })

    head = {
        "joint4_position_m": jreason,
        "joint4_travel_remaining_m": jreason,
        "joint4_at_upper_bound": jreason,
        "step_budget_steps": None if step_budget is not None else "caller_step_budget_unavailable",
    }
    return {
        "n_candidates": len(out),
        "joint4_position_m": jpos,
        "joint4_travel_remaining_m": travel,
        "joint4_at_upper_bound": at_upper,
        "step_budget_steps": step_budget,
        "unavailable_reason": head,
        "candidates": out,
    }

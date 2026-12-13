import math

try:
    import numpy as _np
except Exception:
    _np = None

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
    vals = []
    for c in v:
        f = _num(c)
        if f is None:
            return None
        vals.append(f)
    return tuple(vals)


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


def _blocked(reason):
    return None, None, None, None, 0, dict((k, reason) for k in _CLOSING_KEYS)


def _project(pts, gp, a, b, slab):
    if _np is not None:
        P = _np.asarray(pts, dtype=float)
        D = P - _np.asarray(gp, dtype=float)
        mask = _np.abs(D.dot(_np.asarray(a, dtype=float))) <= slab
        return [float(v) for v in D[mask].dot(_np.asarray(b, dtype=float))]
    out = []
    for q in pts:
        dx = q[0] - gp[0]
        dy = q[1] - gp[1]
        dz = q[2] - gp[2]
        if abs(dx * a[0] + dy * a[1] + dz * a[2]) <= slab:
            out.append(dx * b[0] + dy * b[1] + dz * b[2])
    return out


def _sigma(proj, n):
    if _np is not None:
        return float(_np.std(_np.asarray(proj, dtype=float), ddof=1)) * 2.0 / math.sqrt(n)
    mean = math.fsum(proj) / n
    ss = 0.0
    for s in proj:
        d = s - mean
        ss += d * d
    return math.sqrt(ss / (n - 1)) * 2.0 / math.sqrt(n)


def _closing(gp, gq, pts, cloud_ok, span, slab):
    if not cloud_ok:
        return _blocked("object_cloud_missing")
    if gp is None:
        return _blocked("grasp_position_unavailable")
    if gq is None:
        return _blocked("closing_axis_unavailable")
    a, b = _axes(gq)
    proj = _project(pts, gp, a, b, slab)
    n = len(proj)
    if n == 0:
        return _blocked("object_cloud_too_sparse_at_grasp_plane")
    width = max(proj) - min(proj)
    reasons = dict((k, None) for k in _CLOSING_KEYS)
    if n < 2:
        reasons["closing_width_sigma_m"] = "too_few_points_for_sigma"
        reasons["closing_span_shortfall_m"] = "too_few_points_for_sigma"
        reasons["closing_status"] = "too_few_points_for_sigma"
        return width, None, None, None, n, reasons
    sigma = _sigma(proj, n)
    if span is None:
        reasons["closing_span_shortfall_m"] = "finger_span_setting_unavailable"
        reasons["closing_status"] = "finger_span_setting_unavailable"
        return width, sigma, None, None, n, reasons
    short = width - span
    return width, sigma, short, ("exceeded" if short > 0.0 else "ok"), n, reasons


def _shared_state(inputs):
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
    tol = _num(inputs.get("joint4_margin_tolerance_m"))
    if tol is None:
        tol = _DEF_TOL_MARGIN
    travel = None if jpos is None else upper - jpos
    at_upper = None if travel is None else bool(travel <= tol)
    sb = inputs.get("step_budget_steps")
    budget = None
    if isinstance(sb, int) and not isinstance(sb, bool) and sb >= 0:
        budget = int(sb)
    return {"pos": jpos, "reason": jreason, "travel": travel, "at_upper": at_upper, "margin": tol, "budget": budget}


def _candidate(ci, c, st, pts, cloud_ok, cfg):
    gp = _arr(c.get("grasp_position_m"), 3)
    pp = _arr(c.get("pregrasp_position_m"), 3)
    gq = _unit4(c.get("grasp_quaternion_xyzw"))
    pq = _unit4(c.get("pregrasp_quaternion_xyzw"))
    reasons = {}

    if pp is not None and gp is not None:
        trans = math.hypot(gp[0] - pp[0], gp[1] - pp[1])
        reasons["approach_transverse_m"] = None
    else:
        trans = None
        reasons["approach_transverse_m"] = "pregrasp_position_unavailable" if pp is None else "grasp_position_unavailable"

    if pq is not None and gq is not None:
        orient = _angle(pq, gq)
        reasons["approach_orientation_change_rad"] = None
    else:
        orient = None
        reasons["approach_orientation_change_rad"] = "pregrasp_quaternion_unavailable" if pq is None else "grasp_quaternion_unavailable"

    if trans is None or orient is None:
        arm_motion = None
        reasons["arm_motion_required"] = "approach_geometry_unavailable"
    else:
        arm_motion = bool(trans > cfg["tol_t"] or orient > cfg["tol_o"])
        reasons["arm_motion_required"] = None

    if gp is None:
        rise = None
        reasons["required_joint4_rise_m"] = "grasp_position_unavailable"
        shortfall = None
        reasons["joint4_shortfall_m"] = "grasp_position_unavailable"
    elif cfg["tcp"] is None:
        rise = None
        reasons["required_joint4_rise_m"] = "current_tcp_unavailable"
        shortfall = None
        reasons["joint4_shortfall_m"] = "current_tcp_unavailable"
    else:
        rise = gp[2] + cfg["lift"] - cfg["tcp"][2]
        reasons["required_joint4_rise_m"] = None
        if st["pos"] is None:
            shortfall = None
            reasons["joint4_shortfall_m"] = st["reason"]
        else:
            shortfall = max(0.0, rise - st["travel"])
            reasons["joint4_shortfall_m"] = None

    width, sigma, short, cstatus, npts, creasons = _closing(gp, gq, pts, cloud_ok, cfg["span"], cfg["slab"])
    reasons.update(creasons)
    reasons["joint_limit_clamp"] = "no_public_joint_target"
    reasons["needs_plan_beyond_step_budget"] = "no_public_step_travel_model"

    if shortfall is not None and shortfall > st["margin"]:
        status, binding = "unrealizable", "joint4_travel_exceeded"
    elif cstatus == "exceeded":
        status, binding = "unrealizable", "closing_span_exceeded"
    elif shortfall is None:
        why = reasons["joint4_shortfall_m"]
        status = "unknown"
        if why == "grasp_position_unavailable":
            binding = "grasp_position_unavailable"
        elif why == "current_tcp_unavailable":
            binding = "current_tcp_unavailable"
        else:
            binding = "joint4_state_unavailable"
    else:
        status, binding = "realizable", "none"

    return {
        "candidate_index": int(ci),
        "approach_status": status,
        "binding_limitation": binding,
        "approach_transverse_m": trans,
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
    }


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

    st = _shared_state(inputs)
    lift = _num(inputs.get("postgrasp_lift_m"))
    slab = _num(inputs.get("grasp_plane_slab_m"))
    tol_t = _num(inputs.get("transverse_tolerance_m"))
    tol_o = _num(inputs.get("orientation_tolerance_rad"))
    cfg = {
        "lift": _DEF_LIFT if lift is None else lift,
        "span": _num(inputs.get("finger_span_max_m")),
        "slab": _DEF_SLAB if slab is None else slab,
        "tol_t": _DEF_TOL_T if tol_t is None else tol_t,
        "tol_o": _DEF_TOL_O if tol_o is None else tol_o,
        "tcp": _arr(inputs.get("current_tcp_position_m"), 3),
    }

    records = []
    for c in cands:
        if not isinstance(c, dict):
            c = {}
        ci = c.get("candidate_index")
        if not isinstance(ci, int) or isinstance(ci, bool):
            ci = 0
        records.append(_candidate(ci, c, st, pts, cloud_ok, cfg))

    head = {
        "joint4_position_m": st["reason"],
        "joint4_travel_remaining_m": st["reason"],
        "joint4_at_upper_bound": st["reason"],
        "step_budget_steps": None if st["budget"] is not None else "caller_step_budget_unavailable",
    }
    return {
        "n_candidates": len(records),
        "joint4_position_m": st["pos"],
        "joint4_travel_remaining_m": st["travel"],
        "joint4_at_upper_bound": st["at_upper"],
        "step_budget_steps": st["budget"],
        "unavailable_reason": head,
        "candidates": records,
    }

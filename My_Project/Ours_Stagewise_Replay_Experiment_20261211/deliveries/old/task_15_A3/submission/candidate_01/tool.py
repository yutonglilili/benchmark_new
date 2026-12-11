"""Held-cup step-feasibility and retention advisor - ordered limit-rule engine.

Decision method (candidate_01): an ordered rule cascade.

Every supplied step of the held-cup transfer is passed through a fixed sequence
of independent necessary conditions and the first rule that fires names both the
verdict and the reason:

    R0  step payload present?           -> unknown / stale_input when nothing usable
    R1  observation freshness           -> unknown / stale_input beyond the stale gap
    R2  hard kinematic limits           -> infeasible when the declared lift limit
                                           or the base reach envelope is exceeded
    R3  bounded-rung corridor           -> a planar displacement wider than one
                                           bounded rung can never be plain executable
    R4  measured retention corridor     -> executable / executable-with-risk from a
                                           demand normalised by the measured cup
                                           half-extent, forward travel and yaw
    R5  observed opening                -> executable-with-risk / opening_interference
                                           for an insertion goal whose signed
                                           clearance is negative

Retention risk is a piecewise normalised slip demand mapped through
demand / (1 + demand) into [0.16, 0.98]; a wide displacement is decomposed by
uniform equal-length splitting into ordered sub-rungs that each stay inside one
bounded rung and whose vector sum reproduces the caller's displacement.

Nothing here commands motion, reads a live API or plans a trajectory.
"""

import math

# Declared frozen parameters of the evaluation contract.
BOUNDED_RUNG_M = 0.13
FORWARD_RUNG_M = 0.22
LIFT_UPPER_M = 0.46
REACH_LIMIT_M = 0.80
STALE_GAP_CALLS = 25
RISK_LATERAL_REF_M = 0.03
DECOMP_SUM_TOL_M = 0.03

EPS = 1e-9
RUNGS = ("executable", "executable-with-risk", "infeasible", "unknown")
USABLE = ("executable", "executable-with-risk")


# --------------------------------------------------------------------------- #
# small numeric helpers (dependency free: the tool must stay cheap and portable)
# --------------------------------------------------------------------------- #
def _num(value):
    """Finite float for numeric input, else None (bools are not numbers)."""
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _seq(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    if hasattr(value, "tolist"):
        try:
            out = value.tolist()
        except Exception:
            return None
        return list(out) if isinstance(out, (list, tuple)) else None
    return None


def _vec(value, size):
    items = _seq(value)
    if items is None or len(items) < size:
        return None
    out = []
    for index in range(size):
        element = _num(items[index])
        if element is None:
            return None
        out.append(element)
    return out


def _cloud(value):
    items = _seq(value)
    if items is None:
        return []
    points = []
    for row in items:
        point = _vec(row, 3)
        if point is not None:
            points.append((point[0], point[1], point[2]))
    return points


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _pct(ordered, quantile):
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    position = quantile * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


# --------------------------------------------------------------------------- #
# observation decoding
# --------------------------------------------------------------------------- #
def _base_pose(inputs):
    """Measured mobile-base pose only.

    The 20D wheel entries are *not* used as the base pose: in the recorded
    captures they disagree with the measured base pose by up to a metre, so a
    reach test built on them would be meaningless.
    """
    block = inputs.get("base_pose")
    if not isinstance(block, dict):
        return None
    x = _num(block.get("x_m"))
    y = _num(block.get("y_m"))
    if x is None or y is None:
        return None
    yaw = _num(block.get("yaw_rad"))
    return (x, y, 0.0 if yaw is None else yaw)


def _cup(inputs):
    block = inputs.get("held_cup")
    if not isinstance(block, dict):
        return None
    center = _vec(block.get("center_m"), 3)
    if center is None:
        return None
    extent = _vec(block.get("extent_m"), 3)
    if extent is None or min(abs(v) for v in extent) <= 0.0:
        extent = [0.11, 0.08, 0.08]
    extent = [abs(v) for v in extent]
    count = _num(block.get("point_count"))
    return {
        "center": center,
        "extent": extent,
        "half_lateral": max(max(extent[0], extent[1]) / 2.0, 0.025),
        "half_vertical": max(extent[2] / 2.0, 0.02),
        "point_count": count,
        "cloud": _cloud(block.get("cloud")),
    }


def _opening(inputs, cup, base):
    """Percentile interval model of the observed receptacle opening.

    The lateral axis is perpendicular to the approach axis (cup -> receptacle
    centroid, else base -> receptacle centroid).  Two percentiles trim stray
    depth outliers; the result is a lateral interval and a vertical interval in
    world metres.  None when the supplied cloud cannot resolve an opening.
    """
    block = inputs.get("receptacle")
    if not isinstance(block, dict):
        return None
    points = _cloud(block.get("cloud"))
    if len(points) < 5:
        return None
    count = _num(block.get("point_count"))
    if count is not None and count <= 0:
        return None
    n = float(len(points))
    cx = sum(p[0] for p in points) / n
    cy = sum(p[1] for p in points) / n
    axis = None
    if cup is not None:
        dx = cx - cup["center"][0]
        dy = cy - cup["center"][1]
        if math.hypot(dx, dy) > 1e-6:
            axis = (dx, dy)
    if axis is None and base is not None:
        dx = cx - base[0]
        dy = cy - base[1]
        if math.hypot(dx, dy) > 1e-6:
            axis = (dx, dy)
    if axis is None:
        axis = (1.0, 0.0)
    norm = math.hypot(axis[0], axis[1])
    ax, ay = axis[0] / norm, axis[1] / norm
    latx, laty = -ay, ax
    lateral = sorted(p[0] * latx + p[1] * laty for p in points)
    vertical = sorted(p[2] for p in points)
    l_lo, l_hi = _pct(lateral, 0.02), _pct(lateral, 0.98)
    z_lo, z_hi = _pct(vertical, 0.02), _pct(vertical, 0.98)
    if (l_hi - l_lo) <= 0.0 and (z_hi - z_lo) <= 0.0:
        return None
    return {
        "axis": (ax, ay),
        "lateral": (latx, laty),
        "l_lo": l_lo,
        "l_hi": l_hi,
        "z_lo": z_lo,
        "z_hi": z_hi,
        "n": len(points),
        "point_count": count,
    }


def _clearance(opening, cup, shift):
    """Signed per-axis free space between the aimed cup and the opening."""
    if opening is None or cup is None:
        return None
    ext = cup["extent"]
    cx = cup["center"][0] + shift[0]
    cy = cup["center"][1] + shift[1]
    cz = cup["center"][2]
    latx, laty = opening["lateral"]
    centre = cx * latx + cy * laty
    r_lat = 0.5 * max(ext[0], ext[1]) + 0.005          # cup plus finger allowance
    h_vert = 0.5 * ext[2]
    vertical = min(opening["z_hi"] - (cz + h_vert), (cz - h_vert) - opening["z_lo"])
    lateral = min(opening["l_hi"] - (centre + r_lat), (centre - r_lat) - opening["l_lo"])
    return {
        "vertical": round(vertical, 4),
        "lateral": round(lateral, 4),
        "total": round(min(vertical, lateral), 4),
    }


def _world_shift(base, opening, forward, lateral):
    """World (dx, dy) of a robot-local base delta."""
    if base is not None:
        yaw = base[2]
        c, s = math.cos(yaw), math.sin(yaw)
        return (c * forward - s * lateral, s * forward + c * lateral)
    if opening is not None:
        ax, ay = opening["axis"]
        latx, laty = opening["lateral"]
        return (ax * forward + latx * lateral, ay * forward + laty * lateral)
    return (forward, lateral)


# --------------------------------------------------------------------------- #
# retention model (rule R4)
# --------------------------------------------------------------------------- #
def _slip_demand(cup, forward, lateral, yaw):
    half = cup["half_lateral"] if cup is not None else RISK_LATERAL_REF_M * 1.8
    lat_n = abs(lateral) / max(half, 0.025)
    fwd_n = max(0.0, abs(forward) - BOUNDED_RUNG_M) / FORWARD_RUNG_M
    yaw_n = abs(yaw) / (math.pi / 4.0)
    over = max(0.0, math.hypot(forward, lateral) - BOUNDED_RUNG_M) / BOUNDED_RUNG_M
    return 0.55 * lat_n + 1.00 * fwd_n + 0.45 * yaw_n + 0.25 * over


def _retention_risk(demand):
    core = demand / (1.0 + demand) if demand > 0.0 else 0.0
    return round(_clamp(0.16 + 0.82 * core, 0.02, 0.98), 4)


# --------------------------------------------------------------------------- #
# decomposition (uniform equal-length split inside the bounded-rung corridor)
# --------------------------------------------------------------------------- #
def _decompose(displacement):
    forward, lateral, yaw = displacement
    span = math.hypot(forward, lateral)
    parts = int(math.ceil(max(span, abs(yaw) * 2.0) / 0.10)) if max(span, abs(yaw) * 2.0) > 0 else 1
    parts = max(2, parts)
    steps = []
    for i in range(parts):
        steps.append({
            "label": "bounded_rung:%d_of_%d" % (i + 1, parts),
            "base_delta": {
                "forward_m": round(forward / parts, 6),
                "lateral_m": round(lateral / parts, 6),
                "delta_yaw": round(yaw / parts, 6),
            },
        })
    return steps


# --------------------------------------------------------------------------- #
# one step through the rule cascade
# --------------------------------------------------------------------------- #
def _blank(index, reason, detail, risk=0.5):
    return {
        "index": index,
        "verdict": "unknown",
        "reason": reason,
        "predicted_residual_m": None,
        "retention_risk": risk,
        "clearance_m": None,
        "clearance_vertical_m": None,
        "clearance_lateral_m": None,
        "detail": detail,
    }


def _judge(step, index, ctx):
    base = ctx["base"]
    cup = ctx["cup"]
    opening = ctx["opening"]

    delta = step.get("base_delta")
    tcp_goal = step.get("tcp_goal")
    joint_goal = _vec(step.get("joint_goal_20"), 20)
    delta = delta if isinstance(delta, dict) else None
    tcp_goal = tcp_goal if isinstance(tcp_goal, dict) else None

    # ---- R0: does the step carry anything decisive? -----------------------
    if delta is None and tcp_goal is None and joint_goal is None:
        return _blank(index, "stale_input", "step carries no base delta, TCP goal or joint goal")

    # ---- R1: freshness ----------------------------------------------------
    if ctx["stale"]:
        shift = (0.0, 0.0)
        if delta is not None:
            shift = _world_shift(base, opening, _num(delta.get("forward_m")) or 0.0,
                                 _num(delta.get("lateral_m")) or 0.0)
        clear = _clearance(opening, cup, shift)
        risk = 0.5
        if delta is not None:
            risk = _retention_risk(_slip_demand(
                cup, _num(delta.get("forward_m")) or 0.0,
                _num(delta.get("lateral_m")) or 0.0,
                _num(delta.get("delta_yaw")) or 0.0))
        out = _blank(index, "stale_input",
                     "observation gap %s exceeds %d public calls; no new information"
                     % (ctx["gap"], STALE_GAP_CALLS), risk)
        if clear is not None:
            out.update(clearance_m=clear["total"], clearance_vertical_m=clear["vertical"],
                       clearance_lateral_m=clear["lateral"])
        return out

    # ---- R2/R3/R4/R5 ------------------------------------------------------
    if delta is not None:
        forward = _num(delta.get("forward_m"))
        lateral = _num(delta.get("lateral_m"))
        yaw = _num(delta.get("delta_yaw"))
        if forward is None and lateral is None and yaw is None:
            return _blank(index, "stale_input", "base delta has no usable component")
        forward = 0.0 if forward is None else forward
        lateral = 0.0 if lateral is None else lateral
        yaw = 0.0 if yaw is None else yaw
        span = math.hypot(forward, lateral)
        demand = _slip_demand(cup, forward, lateral, yaw)
        risk = _retention_risk(demand)
        shift = _world_shift(base, opening, forward, lateral)
        clear = _clearance(opening, cup, shift)
        wide = span > BOUNDED_RUNG_M + EPS
        risky = risk >= 0.5 or wide
        entry = {
            "index": index,
            "verdict": "executable-with-risk" if risky else "executable",
            "reason": "payload_slip" if risky else "none",
            "predicted_residual_m": round(max(0.0, span - BOUNDED_RUNG_M), 4),
            "retention_risk": risk,
            "detail": ("base displacement forward %.3f m lateral %.3f m yaw %.3f rad: "
                       "slip demand %.2f from cup half extent %.3f m, forward beyond rung %.3f m, "
                       "yaw %.3f; %s"
                       % (forward, lateral, yaw, demand,
                          cup["half_lateral"] if cup is not None else RISK_LATERAL_REF_M * 1.8,
                          max(0.0, abs(forward) - BOUNDED_RUNG_M), yaw,
                          "wider than one bounded rung - execute only as bounded sub-rungs"
                          if wide else "inside one bounded rung")),
        }
        if clear is not None:
            entry.update(clearance_m=clear["total"], clearance_vertical_m=clear["vertical"],
                         clearance_lateral_m=clear["lateral"])
        return entry

    if tcp_goal is not None:
        position = _vec(tcp_goal.get("position_m"), 3)
        if position is None:
            return _blank(index, "stale_input", "TCP goal carries no usable world position")
        reach = None
        if base is not None:
            reach = math.hypot(position[0] - base[0], position[1] - base[1])
        cup_center = cup["center"] if cup is not None else None
        if cup_center is not None:
            shift = (position[0] - cup_center[0], position[1] - cup_center[1])
        else:
            shift = (0.0, 0.0)
        clear = _clearance(opening, cup, shift)
        if reach is not None and reach > REACH_LIMIT_M + EPS:
            return {
                "index": index,
                "verdict": "infeasible",
                "reason": "reach_workspace",
                "predicted_residual_m": round(reach - REACH_LIMIT_M, 4),
                "retention_risk": round(_clamp(0.05 + 0.05 * (reach - REACH_LIMIT_M), 0.0, 0.6), 4),
                "clearance_m": None if clear is None else clear["total"],
                "clearance_vertical_m": None if clear is None else clear["vertical"],
                "clearance_lateral_m": None if clear is None else clear["lateral"],
                "detail": ("TCP goal horizontal distance %.3f m from the measured base exceeds the "
                           "%.2f m reach envelope" % (reach, REACH_LIMIT_M)),
            }
        interference = clear is not None and clear["total"] < 0.0
        entry = {
            "index": index,
            "verdict": "executable-with-risk" if interference else "executable",
            "reason": "opening_interference" if interference else "none",
            "predicted_residual_m": 0.0,
            "retention_risk": round(_clamp(0.05 + (0.05 if interference else 0.0), 0.0, 0.25), 4),
            "detail": ("insertion TCP goal judged against the measured state%s; signed opening "
                       "clearance %s" % (
                           "" if reach is None else " (reach %.3f m)" % reach,
                           "unresolved" if clear is None else "%.4f m" % clear["total"])),
        }
        if clear is not None:
            entry.update(clearance_m=clear["total"], clearance_vertical_m=clear["vertical"],
                         clearance_lateral_m=clear["lateral"])
        return entry

    # joint goal
    lift = joint_goal[3]
    at_limit = lift >= LIFT_UPPER_M - 1e-3
    over_limit = lift > LIFT_UPPER_M + 1e-6
    shift = (0.0, 0.0)
    clear = _clearance(opening, cup, shift)
    if over_limit:
        return {
            "index": index,
            "verdict": "infeasible",
            "reason": "joint4_headroom",
            "predicted_residual_m": round(lift - LIFT_UPPER_M, 4),
            "retention_risk": 0.08,
            "clearance_m": None if clear is None else clear["total"],
            "clearance_vertical_m": None if clear is None else clear["vertical"],
            "clearance_lateral_m": None if clear is None else clear["lateral"],
            "detail": ("joint goal lift coordinate %.3f m exceeds the declared %.2f m platform "
                       "limit" % (lift, LIFT_UPPER_M)),
        }
    entry = {
        "index": index,
        "verdict": "executable-with-risk" if at_limit else "executable",
        "reason": "joint4_headroom" if at_limit else "none",
        "predicted_residual_m": 0.0,
        "retention_risk": 0.08 if at_limit else 0.05,
        "detail": ("joint goal lift coordinate %.3f m of %.2f m platform limit%s; arm entries "
                   "max |q| %.2f rad" % (
                       lift, LIFT_UPPER_M,
                       " - no headroom, keep the pre-set lift" if at_limit else "",
                       max(abs(v) for v in joint_goal[4:10]))),
    }
    if clear is not None:
        entry.update(clearance_m=clear["total"], clearance_vertical_m=clear["vertical"],
                     clearance_lateral_m=clear["lateral"])
    return entry


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    steps = _seq(inputs.get("candidates"))
    steps = [] if steps is None else steps

    base = _base_pose(inputs)
    cup = _cup(inputs)
    opening = _opening(inputs, cup, base)
    gap = _num(inputs.get("observation_gap_calls"))
    stale = gap is not None and gap > STALE_GAP_CALLS
    ctx = {"base": base, "cup": cup, "opening": opening, "gap": gap, "stale": stale}

    results = []
    wide = []
    for position, step in enumerate(steps):
        step = step if isinstance(step, dict) else {}
        raw_index = step.get("index")
        index = raw_index if isinstance(raw_index, int) and not isinstance(raw_index, bool) else position
        results.append(_judge(step, index, ctx))
        delta = step.get("base_delta")
        if isinstance(delta, dict):
            forward = _num(delta.get("forward_m")) or 0.0
            lateral = _num(delta.get("lateral_m")) or 0.0
            yaw = _num(delta.get("delta_yaw")) or 0.0
            if math.hypot(forward, lateral) > BOUNDED_RUNG_M + EPS:
                wide.append((forward, lateral, yaw))

    usable = any(entry["verdict"] in USABLE for entry in results)
    no_feasible = bool(results) and not usable

    correction = None
    if wide:
        target = (sum(w[0] for w in wide), sum(w[1] for w in wide), sum(w[2] for w in wide))
        correction = {
            "kind": "decomposition",
            "steps": _decompose(target),
            "base_delta": {"forward_m": round(target[0], 6), "lateral_m": round(target[1], 6),
                           "delta_yaw": round(target[2], 6)},
            "rationale": ("supplied displacement (%.3f, %.3f) m is wider than one %.2f m bounded "
                          "rung; issue the ordered sub-rungs instead of re-aiming from an "
                          "unworkable base" % (target[0], target[1], BOUNDED_RUNG_M)),
        }
    elif no_feasible:
        lift_now = None
        joint = _vec(inputs.get("joint_state_20"), 20)
        if joint is not None:
            lift_now = joint[3]
        pre_set = LIFT_UPPER_M if lift_now is None else min(LIFT_UPPER_M, lift_now + 0.02)
        correction = {
            "kind": "lift_pre_set",
            "base_delta": None,
            "insertion_z_m": None if cup is None else round(cup["center"][2] - 0.02, 4),
            "lift_pre_set_m": round(max(0.0, pre_set), 4),
            "regrasp_offset_m": [0.0, 0.0, 0.0] if cup is None else
                                [round(0.5 * cup["extent"][0], 4), 0.0, 0.0],
            "rationale": ("no supplied step is usable with the current evidence; re-seat the lift "
                          "and re-grasp at the reported grip offset before retrying"),
        }

    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": no_feasible,
        "correction": correction,
    }

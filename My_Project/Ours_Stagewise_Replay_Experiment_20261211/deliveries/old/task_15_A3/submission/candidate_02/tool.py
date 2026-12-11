"""Held-cup step-feasibility and retention advisor - normalised slack aggregation.

Decision method (candidate_02): continuous demand margins.

Instead of a rule cascade, every supplied step is projected onto a small demand
vector whose components are normalised by the declared limits:

    lateral  = |lateral_m| / measured cup half-extent
    forward  = |forward_m| / declared forward rung
    yaw      = |delta_yaw| / (pi/4)
    rung     = planar travel / declared bounded rung
    lift     = joint4 target / declared lift limit
    reach    = TCP target horizontal distance / declared reach envelope

A single severity is aggregated from those ratios - the largest excess over 1
plus half the retention deficit - and two cut points map it onto the four
verdicts.  Only a ratio strictly beyond 1 on a hard limit (lift, reach) is
infeasible; a base displacement merely beyond the bounded rung is
executable-with-risk, because the corridor is a rung size, not a hard stop.
Retention risk is a saturating exponential of the retention demand, so it is
strictly monotone in lateral travel, forward travel beyond one rung and yaw.

The opening is extracted by a bridged occupancy histogram of the supplied world
cloud rather than by percentiles, the clearance is the minimum signed margin of
a lattice of cup-plus-finger sample points against those histogram intervals,
and a wide displacement is decomposed by a greedy two-axis split (forward parts
and lateral parts interleaved) so no sub-rung leaves the bounded corridor.

No robot API is called and no trajectory is planned.
"""

import math

BOUNDED_RUNG_M = 0.13
FORWARD_RUNG_M = 0.22
LIFT_UPPER_M = 0.46
REACH_LIMIT_M = 0.80
STALE_GAP_CALLS = 25
RISK_LATERAL_REF_M = 0.03
DECOMP_SUM_TOL_M = 0.03

EPS = 1e-9
SPLIT_CAP_M = 0.09          # per-axis cap that keeps hypot(cap, cap) inside one rung
USABLE = ("executable", "executable-with-risk")


def _num(value):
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


def _hist_interval(values, bins=48, bridge=2):
    """Occupied interval of one projected coordinate (bridged histogram)."""
    if not values:
        return None
    low, high = min(values), max(values)
    span = high - low
    if span <= 0.0:
        return (low, high)
    width = span / bins
    counts = [0] * bins
    for value in values:
        slot = int((value - low) / width)
        slot = 0 if slot < 0 else (bins - 1 if slot >= bins else slot)
        counts[slot] += 1
    best = (0, bins)
    start = None
    gap = 0
    for slot in range(bins + 1):
        filled = slot < bins and counts[slot] > 0
        if filled:
            if start is None:
                start = slot
            gap = 0
            if slot + 1 - start > best[1] - best[0]:
                best = (start, slot + 1)
        elif start is not None:
            gap += 1
            if gap > bridge or slot >= bins:
                start = None
                gap = 0
    a, b = best
    if b <= a:
        return (low, high)
    return (low + a * width, min(high, low + b * width))


def _base_pose(inputs):
    block = inputs.get("base_pose")
    if not isinstance(block, dict):
        return None
    x, y = _num(block.get("x_m")), _num(block.get("y_m"))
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
    return {
        "center": center,
        "extent": extent,
        "half_lateral": max(max(extent[0], extent[1]) / 2.0, 0.025),
        "half_vertical": max(extent[2] / 2.0, 0.02),
        "point_count": _num(block.get("point_count")),
        "cloud": _cloud(block.get("cloud")),
    }


def _opening(inputs, cup, base):
    """Histogram interval model of the observed receptacle opening."""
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
        dx, dy = cx - cup["center"][0], cy - cup["center"][1]
        if math.hypot(dx, dy) > 1e-6:
            axis = (dx, dy)
    if axis is None and base is not None:
        dx, dy = cx - base[0], cy - base[1]
        if math.hypot(dx, dy) > 1e-6:
            axis = (dx, dy)
    if axis is None:
        axis = (1.0, 0.0)
    norm = math.hypot(axis[0], axis[1])
    ax, ay = axis[0] / norm, axis[1] / norm
    latx, laty = -ay, ax
    lateral = _hist_interval([p[0] * latx + p[1] * laty for p in points])
    vertical = _hist_interval([p[2] for p in points])
    if lateral is None or vertical is None:
        return None
    if (lateral[1] - lateral[0]) <= 0.0 and (vertical[1] - vertical[0]) <= 0.0:
        return None
    return {
        "axis": (ax, ay),
        "lateral": (latx, laty),
        "l_lo": lateral[0],
        "l_hi": lateral[1],
        "z_lo": vertical[0],
        "z_hi": vertical[1],
        "n": len(points),
        "point_count": count,
    }


def _lattice_clearance(opening, cup, shift):
    """Minimum signed margin of a lattice of cup-plus-finger sample points."""
    if opening is None or cup is None:
        return None
    ext = cup["extent"]
    centre_z = cup["center"][2]
    latx, laty = opening["lateral"]
    centre_l = (cup["center"][0] + shift[0]) * latx + (cup["center"][1] + shift[1]) * laty
    r_lat = 0.5 * max(ext[0], ext[1]) + 0.005
    h_vert = 0.5 * ext[2]
    vertical = None
    lateral = None
    # 5 lateral samples x 3 vertical samples over the aimed footprint envelope
    for i in range(5):
        lateral_point = centre_l - r_lat + (2.0 * r_lat) * i / 4.0
        margin = min(opening["l_hi"] - lateral_point, lateral_point - opening["l_lo"])
        lateral = margin if lateral is None else min(lateral, margin)
    for j in range(3):
        vertical_point = centre_z - h_vert + (2.0 * h_vert) * j / 2.0
        margin = min(opening["z_hi"] - vertical_point, vertical_point - opening["z_lo"])
        vertical = margin if vertical is None else min(vertical, margin)
    if lateral is None or vertical is None:
        return None
    return {
        "vertical": round(vertical, 4),
        "lateral": round(lateral, 4),
        "total": round(min(vertical, lateral), 4),
    }


def _world_shift(base, opening, forward, lateral):
    if base is not None:
        yaw = base[2]
        c, s = math.cos(yaw), math.sin(yaw)
        return (c * forward - s * lateral, s * forward + c * lateral)
    if opening is not None:
        ax, ay = opening["axis"]
        latx, laty = opening["lateral"]
        return (ax * forward + latx * lateral, ay * forward + laty * lateral)
    return (forward, lateral)


def _retention_demand(cup, forward, lateral, yaw):
    half = cup["half_lateral"] if cup is not None else 1.8 * RISK_LATERAL_REF_M
    return (0.50 * abs(lateral) / max(half, 0.025)
            + 0.35 * abs(yaw) / (math.pi / 4.0)
            + 0.20 * abs(forward) / FORWARD_RUNG_M)


def _risk_from_demand(demand):
    core = 1.0 - math.exp(-0.9 * max(0.0, demand))
    return round(_clamp(0.16 + 0.82 * core, 0.02, 0.98), 4)


def _greedy_split(forward, lateral, yaw):
    """Two-axis greedy split: forward parts and lateral parts interleaved."""
    k_f = max(1, int(math.ceil(abs(forward) / SPLIT_CAP_M))) if abs(forward) > EPS else 0
    k_l = max(1, int(math.ceil(abs(lateral) / SPLIT_CAP_M))) if abs(lateral) > EPS else 0
    k_y = max(1, int(math.ceil(abs(yaw) / (math.pi / 8.0)))) if abs(yaw) > EPS else 0
    parts = max(2, k_f, k_l, k_y)
    steps = []
    for i in range(parts):
        piece_f = forward / k_f if (k_f and i < k_f) else 0.0
        piece_l = lateral / k_l if (k_l and i < k_l) else 0.0
        piece_y = yaw / parts
        steps.append({
            "label": "bounded_rung:%d_of_%d" % (i + 1, parts),
            "base_delta": {
                "forward_m": round(piece_f, 6),
                "lateral_m": round(piece_l, 6),
                "delta_yaw": round(piece_y, 6),
            },
        })
    return steps


def _entry(index, verdict, reason, residual, risk, clear, detail):
    out = {
        "index": index,
        "verdict": verdict,
        "reason": reason,
        "predicted_residual_m": None if residual is None else round(residual, 4),
        "retention_risk": risk,
        "clearance_m": None,
        "clearance_vertical_m": None,
        "clearance_lateral_m": None,
        "detail": detail,
    }
    if clear is not None:
        out["clearance_m"] = clear["total"]
        out["clearance_vertical_m"] = clear["vertical"]
        out["clearance_lateral_m"] = clear["lateral"]
    return out


def _judge(step, index, ctx):
    base, cup, opening = ctx["base"], ctx["cup"], ctx["opening"]
    delta = step.get("base_delta")
    tcp_goal = step.get("tcp_goal")
    joint_goal = _vec(step.get("joint_goal_20"), 20)
    delta = delta if isinstance(delta, dict) else None
    tcp_goal = tcp_goal if isinstance(tcp_goal, dict) else None

    if delta is None and tcp_goal is None and joint_goal is None:
        return _entry(index, "unknown", "stale_input", None, 0.5, None,
                      "step carries no base delta, TCP goal or joint goal")

    shift = (0.0, 0.0)
    if delta is not None:
        shift = _world_shift(base, opening, _num(delta.get("forward_m")) or 0.0,
                             _num(delta.get("lateral_m")) or 0.0)
    elif tcp_goal is not None and cup is not None:
        position = _vec(tcp_goal.get("position_m"), 3)
        if position is not None:
            shift = (position[0] - cup["center"][0], position[1] - cup["center"][1])
    clear = _lattice_clearance(opening, cup, shift)

    if ctx["stale"]:
        risk = 0.5
        if delta is not None:
            risk = _risk_from_demand(_retention_demand(
                cup, _num(delta.get("forward_m")) or 0.0,
                _num(delta.get("lateral_m")) or 0.0,
                _num(delta.get("delta_yaw")) or 0.0))
        return _entry(index, "unknown", "stale_input", None, risk, clear,
                      "observation gap %s exceeds %d public calls; no new information"
                      % (ctx["gap"], STALE_GAP_CALLS))

    # ---- base displacement: continuous demand margins ---------------------
    if delta is not None:
        forward = _num(delta.get("forward_m"))
        lateral = _num(delta.get("lateral_m"))
        yaw = _num(delta.get("delta_yaw"))
        if forward is None and lateral is None and yaw is None:
            return _entry(index, "unknown", "stale_input", None, 0.5, clear,
                          "base delta has no usable component")
        forward = 0.0 if forward is None else forward
        lateral = 0.0 if lateral is None else lateral
        yaw = 0.0 if yaw is None else yaw
        span = math.hypot(forward, lateral)
        demand = _retention_demand(cup, forward, lateral, yaw)
        risk = _risk_from_demand(demand)
        rung_ratio = span / BOUNDED_RUNG_M
        severity = max(0.0, rung_ratio - 1.0) + 0.5 * max(0.0, demand - 0.9)
        risky = severity > EPS or risk >= 0.5
        return _entry(
            index,
            "executable-with-risk" if risky else "executable",
            "payload_slip" if risky else "none",
            max(0.0, span - BOUNDED_RUNG_M),
            risk,
            clear,
            ("base displacement forward %.3f m lateral %.3f m yaw %.3f rad: rung ratio %.2f "
             "of the %.2f m corridor, retention demand %.2f (cup half extent %.3f m), "
             "aggregated severity %.3f" % (
                 forward, lateral, yaw, rung_ratio, BOUNDED_RUNG_M, demand,
                 cup["half_lateral"] if cup is not None else 1.8 * RISK_LATERAL_REF_M,
                 severity)))

    # ---- insertion / release TCP goal -------------------------------------
    if tcp_goal is not None:
        position = _vec(tcp_goal.get("position_m"), 3)
        if position is None:
            return _entry(index, "unknown", "stale_input", None, 0.5, clear,
                          "TCP goal carries no usable world position")
        reach = None
        if base is not None:
            reach = math.hypot(position[0] - base[0], position[1] - base[1])
        if reach is not None and reach / REACH_LIMIT_M > 1.0 + EPS:
            return _entry(index, "infeasible", "reach_workspace",
                          reach - REACH_LIMIT_M,
                          round(_clamp(0.05 + 0.05 * (reach - REACH_LIMIT_M), 0.0, 0.6), 4),
                          clear,
                          ("TCP goal horizontal distance %.3f m from the measured base exceeds "
                           "the %.2f m reach envelope" % (reach, REACH_LIMIT_M)))
        interference = clear is not None and clear["total"] < 0.0
        return _entry(index, "executable-with-risk" if interference else "executable",
                      "opening_interference" if interference else "none",
                      0.0,
                      0.10 if interference else 0.05,
                      clear,
                      ("insertion TCP goal judged against the measured state%s; lattice opening "
                       "clearance %s" % ("" if reach is None else " (reach %.3f m)" % reach,
                                         "unresolved" if clear is None else "%.4f m" % clear["total"])))

    # ---- insertion / release joint goal -----------------------------------
    lift = joint_goal[3]
    ratio = lift / LIFT_UPPER_M
    if ratio > 1.0 + 1e-6:
        return _entry(index, "infeasible", "joint4_headroom", lift - LIFT_UPPER_M, 0.08, clear,
                      ("joint goal lift coordinate %.3f m exceeds the declared %.2f m platform "
                       "limit (ratio %.3f)" % (lift, LIFT_UPPER_M, ratio)))
    slack = 1.0 - ratio
    at_limit = slack <= 1e-3
    return _entry(index, "executable-with-risk" if at_limit else "executable",
                  "joint4_headroom" if at_limit else "none",
                  0.0,
                  0.08 if at_limit else 0.05,
                  clear,
                  ("joint goal lift coordinate %.3f m of %.2f m limit, normalised slack %.3f; "
                   "arm entries max |q| %.2f rad" % (
                       lift, LIFT_UPPER_M, slack,
                       max(abs(v) for v in joint_goal[4:10]))))


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    steps = _seq(inputs.get("candidates"))
    steps = [] if steps is None else steps

    base = _base_pose(inputs)
    cup = _cup(inputs)
    opening = _opening(inputs, cup, base)
    gap = _num(inputs.get("observation_gap_calls"))
    ctx = {"base": base, "cup": cup, "opening": opening, "gap": gap,
           "stale": gap is not None and gap > STALE_GAP_CALLS}

    results = []
    wide = []
    for position, step in enumerate(steps):
        step = step if isinstance(step, dict) else {}
        raw = step.get("index")
        index = raw if isinstance(raw, int) and not isinstance(raw, bool) else position
        results.append(_judge(step, index, ctx))
        delta = step.get("base_delta")
        if isinstance(delta, dict):
            forward = _num(delta.get("forward_m")) or 0.0
            lateral = _num(delta.get("lateral_m")) or 0.0
            yaw = _num(delta.get("delta_yaw")) or 0.0
            if math.hypot(forward, lateral) > BOUNDED_RUNG_M + EPS:
                wide.append((forward, lateral, yaw))

    no_feasible = bool(results) and not any(entry["verdict"] in USABLE for entry in results)

    correction = None
    if wide:
        target = (sum(w[0] for w in wide), sum(w[1] for w in wide), sum(w[2] for w in wide))
        correction = {
            "kind": "decomposition",
            "steps": _greedy_split(target[0], target[1], target[2]),
            "base_delta": {"forward_m": round(target[0], 6), "lateral_m": round(target[1], 6),
                           "delta_yaw": round(target[2], 6)},
            "rationale": ("supplied displacement (%.3f, %.3f) m exceeds one %.2f m bounded rung; "
                          "the greedy two-axis split keeps every sub-rung inside the corridor and "
                          "sums back to the requested displacement"
                          % (target[0], target[1], BOUNDED_RUNG_M)),
        }
    elif no_feasible:
        joint = _vec(inputs.get("joint_state_20"), 20)
        lift_now = None if joint is None else joint[3]
        pre_set = LIFT_UPPER_M if lift_now is None else min(LIFT_UPPER_M, lift_now + 0.02)
        correction = {
            "kind": "lift_pre_set",
            "base_delta": None,
            "insertion_z_m": None if cup is None else round(cup["center"][2] - 0.02, 4),
            "lift_pre_set_m": round(max(0.0, pre_set), 4),
            "regrasp_offset_m": [0.0, 0.0, 0.0] if cup is None else
                                [round(0.5 * cup["extent"][0], 4), 0.0, 0.0],
            "rationale": ("no supplied step carries a usable verdict with the current evidence; "
                          "re-seat the lift and re-grasp at the reported grip offset before retrying"),
        }

    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": no_feasible,
        "correction": correction,
    }

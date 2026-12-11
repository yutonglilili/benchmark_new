"""Held-cup step-feasibility and retention advisor - retention response model.

Decision method (candidate_03): a predicted-advance response model with inverse
repair.

For every supplied step the tool predicts how much of the commanded advance it
believes the transfer actually delivers, and then inverts that prediction when
nothing supplied is predicted to survive:

    predicted retained fraction   fa = exp(-0.60 * slip demand)
    predicted lost travel         residual = span * (1 - fa)

The slip demand is a geometry-normalised quantity built from the measured cup
half-extent, the forward travel beyond one bounded rung and the commanded yaw,
so the same function orders a 0.03 m lateral nudge above a 0.25 m lateral
displacement.  The retention risk is read off the same response curve, so it is
strictly monotone in the demand.

The band that separates the verdicts is placed on the demand itself:

    hard kinematic exceedance      -> infeasible (reach_workspace / joint4_headroom)
    observation older than bound   -> unknown    (stale_input)
    demand above the executable
      band, or travel beyond one
      bounded rung, or a negative
      swept opening clearance       -> executable-with-risk
    otherwise                       -> executable

The opening is located with a plane frame fitted to the supplied receptacle
cloud (principal in-plane direction, normal pointed from the observer into the
surface) and robust integer-trimmed ranges, and the clearance is the minimum
signed margin of a swept cup-plus-finger footprint sampled along the commanded
motion (including its vertical component for a TCP goal), not at a single pose.

When the caller's displacement is wider than one bounded rung the repair is a
recursive bisection of that displacement until every piece lies inside the
corridor; the ordered pieces keep the exact vector sum by construction.  When
nothing supplied is usable the repair is a re-grasp offset (derived from the
measured hang of the observed cup below the TCP) plus a lift pre-set.

No robot API is called, nothing is commanded and no trajectory is planned.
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
SWEEP_SAMPLES = 5          # samples of the commanded motion for the clearance
FREE_MARGIN_M = 0.005      # aimed footprint margin treated as contact
BISECT_TARGET_M = 0.11     # recursive-bisection target, inside the 0.13 m rung
BISECT_TARGET_YAW = 0.30   # radians per sub-rung
EXECUTABLE_BAND = 0.90     # demand band below which the response is "clean"
USABLE = ("executable", "executable-with-risk")
VERDICTS = ("executable", "executable-with-risk", "infeasible", "unknown")


# --------------------------------------------------------------------------- #
# numeric helpers (dependency free: the tool stays cheap and portable)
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


def _trimmed_range(values, trim=1):
    """Integer-trimmed range of one projected coordinate (no interpolation)."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) <= 2 * trim + 1:
        return (ordered[0], ordered[-1])
    return (ordered[trim], ordered[-1 - trim])


# --------------------------------------------------------------------------- #
# observation decoding
# --------------------------------------------------------------------------- #
def _base_pose(inputs):
    """Measured mobile-base pose only (never the 20D wheel entries)."""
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
    return {
        "center": center,
        "extent": extent,
        "half_lateral": max(max(extent[0], extent[1]) / 2.0, 0.025),
        "half_vertical": max(extent[2] / 2.0, 0.02),
        "point_count": _num(block.get("point_count")),
        "cloud": _cloud(block.get("cloud")),
    }


def _tcp_current(inputs):
    block = inputs.get("tcp_pose")
    if not isinstance(block, dict):
        return None
    position = _vec(block.get("position_m"), 3)
    return position


def _plane_frame(points, cup, base):
    """Principal in-plane direction and approach normal of the supplied cloud.

    The in-plane covariance of the world cloud gives the dominant surface
    direction (the lateral axis of the opening); the normal is oriented from
    the observer (cup, else base, else world origin) into the surface.
    """
    n = float(len(points))
    cx = sum(p[0] for p in points) / n
    cy = sum(p[1] for p in points) / n
    sxx = syy = sxy = 0.0
    for p in points:
        dx = p[0] - cx
        dy = p[1] - cy
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
    # dominant eigenvector of the 2x2 in-plane covariance
    theta = 0.5 * math.atan2(2.0 * sxy, sxx - syy)
    px, py = math.cos(theta), math.sin(theta)
    nx, ny = -py, px
    reference = None
    if cup is not None:
        reference = (cup["center"][0], cup["center"][1])
    elif base is not None:
        reference = (base[0], base[1])
    if reference is not None:
        if (reference[0] - cx) * nx + (reference[1] - cy) * ny > 0.0:
            nx, ny = -nx, -ny
    return {"centroid": (cx, cy), "axis": (nx, ny), "lateral": (px, py),
            "normal": (nx, ny), "n": len(points)}


def _opening(inputs, cup, base):
    """Plane-frame opening model of the observed receptacle surface."""
    block = inputs.get("receptacle")
    if not isinstance(block, dict):
        return None
    points = _cloud(block.get("cloud"))
    if len(points) < 5:
        return None
    count = _num(block.get("point_count"))
    if count is not None and count <= 0:
        return None
    frame = _plane_frame(points, cup, base)
    latx, laty = frame["lateral"]
    lateral = _trimmed_range([p[0] * latx + p[1] * laty for p in points])
    vertical = _trimmed_range([p[2] for p in points])
    if lateral is None or vertical is None:
        return None
    if (lateral[1] - lateral[0]) <= 0.0 and (vertical[1] - vertical[0]) <= 0.0:
        return None
    frame.update({"l_lo": lateral[0], "l_hi": lateral[1],
                  "z_lo": vertical[0], "z_hi": vertical[1],
                  "point_count": count})
    return frame


def _swept_clearance(opening, cup, shift):
    """Minimum signed margin of the swept cup-plus-finger footprint.

    shift is the world (dx, dy, dz) the held cup travels with the commanded
    step; the footprint is sampled along that motion so an insertion that only
    collides part-way through the advance is still reported.
    """
    if opening is None or cup is None:
        return None
    extent = cup["extent"]
    latx, laty = opening["lateral"]
    r_lat = 0.5 * max(extent[0], extent[1]) + 0.005      # cup plus finger allowance
    h_vert = 0.5 * extent[2]
    dx, dy, dz = shift[0], shift[1], shift[2]
    vertical = None
    lateral = None
    steps = max(2, SWEEP_SAMPLES)
    for i in range(steps):
        t = float(i) / (steps - 1)
        cx = cup["center"][0] + dx * t
        cy = cup["center"][1] + dy * t
        cz = cup["center"][2] + dz * t
        centre = cx * latx + cy * laty
        lat_margin = min(opening["l_hi"] - (centre + r_lat),
                         (centre - r_lat) - opening["l_lo"])
        vert_margin = min(opening["z_hi"] - (cz + h_vert),
                          (cz - h_vert) - opening["z_lo"])
        lateral = lat_margin if lateral is None else min(lateral, lat_margin)
        vertical = vert_margin if vertical is None else min(vertical, vert_margin)
    if lateral is None or vertical is None:
        return None
    return {"vertical": round(vertical, 4), "lateral": round(lateral, 4),
            "total": round(min(vertical, lateral), 4)}


def _world_shift(base, opening, forward, lateral, dz=0.0):
    """World (dx, dy, dz) of a robot-local base delta."""
    if base is not None:
        yaw = base[2]
        c, s = math.cos(yaw), math.sin(yaw)
        return (c * forward - s * lateral, s * forward + c * lateral, dz)
    if opening is not None:
        ax, ay = opening["axis"]
        latx, laty = opening["lateral"]
        return (ax * forward + latx * lateral, ay * forward + laty * lateral, dz)
    return (forward, lateral, dz)


# --------------------------------------------------------------------------- #
# retention response model
# --------------------------------------------------------------------------- #
def _slip_demand(cup, forward, lateral, yaw):
    half = cup["half_lateral"] if cup is not None else 1.8 * RISK_LATERAL_REF_M
    lat_n = abs(lateral) / max(half, 0.025)
    fwd_n = max(0.0, abs(forward) - BOUNDED_RUNG_M) / FORWARD_RUNG_M
    yaw_n = abs(yaw) / (math.pi / 4.0)
    return 0.70 * lat_n + 0.90 * fwd_n + 0.50 * yaw_n


def _retained_fraction(demand):
    """Predicted fraction of the commanded advance the transfer keeps."""
    return math.exp(-0.60 * max(0.0, demand))


def _risk_from_response(retained):
    return round(_clamp(0.10 + 0.88 * (1.0 - retained), 0.02, 0.98), 4)


# --------------------------------------------------------------------------- #
# inverse repair: recursive bisection inside the bounded-rung corridor
# --------------------------------------------------------------------------- #
def _bisect_piece(piece, depth=0):
    forward, lateral, yaw = piece
    span = math.hypot(forward, lateral)
    if depth >= 8:
        return [piece]
    if span <= BISECT_TARGET_M + EPS and abs(yaw) <= BISECT_TARGET_YAW + EPS:
        return [piece]
    halves = []
    for half in ((forward / 2.0, lateral / 2.0, yaw / 2.0),):
        halves.extend(_bisect_piece(half, depth + 1))
        halves.extend(_bisect_piece(half, depth + 1))
    return halves


def _repair_plan(displacement):
    pieces = _bisect_piece(displacement)
    if len(pieces) < 2:
        half = (displacement[0] / 2.0, displacement[1] / 2.0, displacement[2] / 2.0)
        pieces = [half, half]
    steps = []
    for i, piece in enumerate(pieces):
        steps.append({
            "label": "bounded_rung:%d_of_%d" % (i + 1, len(pieces)),
            "base_delta": {
                "forward_m": round(piece[0], 6),
                "lateral_m": round(piece[1], 6),
                "delta_yaw": round(piece[2], 6),
            },
        })
    return steps


# --------------------------------------------------------------------------- #
# one step through the response model
# --------------------------------------------------------------------------- #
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
    base, cup, opening, tcp_now = ctx["base"], ctx["cup"], ctx["opening"], ctx["tcp_now"]
    delta = step.get("base_delta")
    tcp_goal = step.get("tcp_goal")
    joint_goal = _vec(step.get("joint_goal_20"), 20)
    delta = delta if isinstance(delta, dict) else None
    tcp_goal = tcp_goal if isinstance(tcp_goal, dict) else None

    # ---- R0: does the step carry anything decisive? -----------------------
    if delta is None and tcp_goal is None and joint_goal is None:
        return _entry(index, "unknown", "stale_input", None, 0.5, None,
                      "step carries no base delta, TCP goal or joint goal")

    delta_xyz = (0.0, 0.0, 0.0)
    if delta is not None:
        delta_xyz = _world_shift(base, opening, _num(delta.get("forward_m")) or 0.0,
                                 _num(delta.get("lateral_m")) or 0.0)
    elif tcp_goal is not None:
        position = _vec(tcp_goal.get("position_m"), 3)
        if position is not None and cup is not None:
            dz = 0.0
            if tcp_now is not None:
                dz = position[2] - tcp_now[2]
            delta_xyz = (position[0] - cup["center"][0],
                         position[1] - cup["center"][1], dz)
    clear = _swept_clearance(opening, cup, delta_xyz)

    # ---- hard kinematic limits (independent of the observations) ----------
    if tcp_goal is not None:
        position = _vec(tcp_goal.get("position_m"), 3)
        if position is None:
            return _entry(index, "unknown", "stale_input", None, 0.5, clear,
                          "TCP goal carries no usable world position")
        if base is not None:
            reach = math.hypot(position[0] - base[0], position[1] - base[1])
            if reach > REACH_LIMIT_M + EPS:
                return _entry(index, "infeasible", "reach_workspace",
                              reach - REACH_LIMIT_M,
                              round(_clamp(0.05 + 0.05 * (reach - REACH_LIMIT_M), 0.0, 0.6), 4),
                              clear,
                              "TCP goal horizontal distance %.3f m from the measured base "
                              "exceeds the %.2f m reach envelope" % (reach, REACH_LIMIT_M))
    if joint_goal is not None:
        lift = joint_goal[3]
        if lift > LIFT_UPPER_M + 1e-6:
            return _entry(index, "infeasible", "joint4_headroom", lift - LIFT_UPPER_M, 0.08,
                          clear,
                          "joint goal lift coordinate %.3f m exceeds the declared %.2f m "
                          "platform limit" % (lift, LIFT_UPPER_M))

    # ---- freshness --------------------------------------------------------
    if ctx["stale"]:
        risk = 0.5
        if delta is not None:
            demand = _slip_demand(cup, _num(delta.get("forward_m")) or 0.0,
                                  _num(delta.get("lateral_m")) or 0.0,
                                  _num(delta.get("delta_yaw")) or 0.0)
            risk = _risk_from_response(_retained_fraction(demand))
        return _entry(index, "unknown", "stale_input", None, risk, clear,
                      "observation gap %s exceeds %d public calls; no new information"
                      % (ctx["gap"], STALE_GAP_CALLS))

    # ---- base displacement: response model and bands ----------------------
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
        demand = _slip_demand(cup, forward, lateral, yaw)
        retained = _retained_fraction(demand)
        risk = _risk_from_response(retained)
        wide = span > BOUNDED_RUNG_M + EPS
        risky = wide or demand > EXECUTABLE_BAND
        reason = "payload_slip" if risky else "none"
        note = ""
        if clear is not None and clear["total"] < 0.0:
            note = ("; swept cup footprint margin %.4f m is negative, so the cup is carried "
                    "into the observed surface while the base moves" % clear["total"])
        half = cup["half_lateral"] if cup is not None else 1.8 * RISK_LATERAL_REF_M
        return _entry(
            index,
            "executable-with-risk" if risky else "executable",
            reason,
            span * (1.0 - retained),
            risk,
            clear,
            "base displacement forward %.3f m lateral %.3f m yaw %.3f rad: predicted retained "
            "advance %.2f of the commanded travel (slip demand %.2f from cup half extent "
            "%.3f m, forward beyond one rung %.3f m, yaw %.3f)%s"
            % (forward, lateral, yaw, retained, demand, half,
               max(0.0, abs(forward) - BOUNDED_RUNG_M), yaw,
               "; wider than one bounded rung - execute only as bounded sub-rungs" if wide else "")
            + note)

    # ---- insertion / release TCP goal -------------------------------------
    if tcp_goal is not None:
        interference = clear is not None and clear["total"] < FREE_MARGIN_M
        blocked = 0.0 if clear is None else max(0.0, FREE_MARGIN_M - clear["total"])
        return _entry(
            index,
            "executable-with-risk" if interference else "executable",
            "opening_interference" if interference else "none",
            blocked,
            0.10 if interference else 0.05,
            clear,
            "insertion TCP goal judged by the swept response against the observed opening: "
            "swept clearance %s over %d samples of the commanded motion"
            % ("unresolved" if clear is None else "%.4f m" % clear["total"], SWEEP_SAMPLES))

    # ---- insertion / release joint goal -----------------------------------
    lift = joint_goal[3]
    slack = LIFT_UPPER_M - lift
    at_limit = slack <= 1e-3
    return _entry(
        index,
        "executable-with-risk" if at_limit else "executable",
        "joint4_headroom" if at_limit else "none",
        0.0,
        0.08 if at_limit else 0.05,
        clear,
        "joint goal lift coordinate %.3f m of %.2f m limit, headroom %.3f m; arm entries "
        "max |q| %.2f rad" % (lift, LIFT_UPPER_M, slack,
                              max(abs(v) for v in joint_goal[4:10])))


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
    tcp_now = _tcp_current(inputs)
    gap = _num(inputs.get("observation_gap_calls"))
    ctx = {"base": base, "cup": cup, "opening": opening, "tcp_now": tcp_now,
           "gap": gap, "stale": gap is not None and gap > STALE_GAP_CALLS}

    results = []
    widest = None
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
                if widest is None or math.hypot(forward, lateral) > math.hypot(widest[0], widest[1]):
                    widest = (forward, lateral, yaw)

    usable = any(entry["verdict"] in USABLE for entry in results)
    no_feasible = bool(results) and not usable

    correction = None
    if widest is not None:
        correction = {
            "kind": "decomposition",
            "steps": _repair_plan(widest),
            "base_delta": {"forward_m": round(widest[0], 6), "lateral_m": round(widest[1], 6),
                           "delta_yaw": round(widest[2], 6)},
            "rationale": ("the supplied displacement (%.3f, %.3f) m is wider than one %.2f m "
                          "bounded rung; recursive bisection splits it into ordered sub-rungs "
                          "inside the corridor that sum back to the requested displacement"
                          % (widest[0], widest[1], BOUNDED_RUNG_M)),
        }
    elif no_feasible:
        joint = _vec(inputs.get("joint_state_20"), 20)
        lift_now = None if joint is None else joint[3]
        pre_set = LIFT_UPPER_M if lift_now is None else min(LIFT_UPPER_M, lift_now + 0.02)
        offset = [0.0, 0.0, 0.0]
        if cup is not None and tcp_now is not None:
            hang = tcp_now[2] - cup["center"][2]
            wanted = 0.5 * cup["extent"][2]
            offset = [0.0, 0.0, round(_clamp(wanted - hang, -0.05, 0.05), 4)]
        correction = {
            "kind": "regrasp",
            "base_delta": None,
            "insertion_z_m": None if cup is None else round(cup["center"][2] - 0.02, 4),
            "lift_pre_set_m": round(max(0.0, pre_set), 4),
            "regrasp_offset_m": offset,
            "rationale": ("no supplied step is predicted to survive with the current evidence; "
                          "re-seat the lift to the reported pre-set and re-grasp with the "
                          "gripper offset by the reported amount before retrying"),
        }

    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": no_feasible,
        "correction": correction,
    }

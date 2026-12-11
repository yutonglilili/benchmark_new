"""candidate_03 - slab-limited opening gate with a composite slip score.

Observation-only, motion-free advice for one planned held-cup transfer
sequence.  Method: the opening is re-measured *at the height the cup will
travel through*, and each step is scored by a composite (quadrature) slip
demand rather than by a single dominant term.

  * Opening: the receptacle cloud is sliced at the aimed cup height, so the
    lateral span comes from the points that can actually obstruct the cup plus
    gripper at that height (falling back to the whole cloud when the slice is
    too sparse to resolve an aperture).  The vertical interval comes from the
    points inside the cup's own lateral band.  Signed per-axis clearance is the
    free distance between the aimed cup-plus-gripper box and that opening and is
    reported for every judged step, never blanked while an opening resolves.
  * Retention: composite demand
        u_lat = |lateral| / (measured cup lateral half-extent + 0.02)
        u_fwd = |forward| / 0.22 m,  u_yaw = |delta_yaw| / 0.785 rad
        u_grip3 = excess of the measured 3-D cup-centre/TCP offset
        risk = 1 - exp(-(sqrt(u_lat^2 + 0.55 u_fwd^2 + 0.45 u_yaw^2) + 0.30 u_grip3))
    monotone in the measured slip demand, so different steps get different
    scores and the wider step always scores higher.
  * Verdicts: a base displacement wider than one bounded rung (0.13 m lateral,
    0.22 m forward, 0.785 rad yaw) is executable-with-risk, never plain
    executable; a lift goal past 0.46 m, a TCP goal beyond the 0.8 m base reach
    envelope, or a base displacement past the 1 m command bound is infeasible
    with the matching kinematic reason; stale or missing measurements are
    unknown with stale_input.
  * Correction: a wide base displacement returns an ordered lateral-then-forward
    decomposition whose sub-rungs each stay inside one bounded rung and whose
    vector sum equals the requested displacement.

No branch commands motion, calls a robot tool or plans a trajectory.
"""

from __future__ import annotations

import math

LIFT_UPPER_M = 0.46
REACH_LIMIT_M = 0.80
BOUNDED_RUNG_M = 0.13
FORWARD_RUNG_M = 0.22
YAW_RUNG_RAD = 0.7853981633974483
STALE_GAP_CALLS = 25
BASE_COMMAND_LIMIT_M = 1.0
GRIP_MARGIN_M = 0.03
VERTICAL_CAP_M = 0.30
RISK_EDGE = 0.62
MAX_CLOUD_POINTS = 6000
ARM_LIMIT_RAD = 3.0


def _scalar(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    out = float(value)
    return out if math.isfinite(out) else default


def _col(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = [_scalar(item, None) for item in value]
    return None if any(item is None for item in out) else out


def _quant(values, q):
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (q / 100.0)
    low = int(math.floor(pos))
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def _quat_rot(quat):
    q = _col(quat, 4)
    if q is None:
        return None
    norm = math.sqrt(sum(v * v for v in q))
    if norm <= 1e-9:
        return None
    w, x, y, z = (v / norm for v in q)
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
            (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
            (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))


def _cloud(block):
    if not isinstance(block, dict):
        return []
    raw = block.get("cloud")
    if not isinstance(raw, (list, tuple)) or not raw:
        return []
    stride = max(1, len(raw) // MAX_CLOUD_POINTS)
    out = []
    for item in raw[::stride]:
        point = _col(item, 3)
        if point is not None:
            out.append(point)
    return out


def _held(cup_block):
    if not isinstance(cup_block, dict):
        return None
    centre = _col(cup_block.get("center_m"), 3)
    if centre is None:
        return None
    extent = _col(cup_block.get("extent_m"), 3)
    rot = _quat_rot(cup_block.get("quaternion_wxyz"))
    if extent is None or rot is None:
        half = (0.05 + GRIP_MARGIN_M,) * 3
    else:
        half = tuple(
            abs(rot[i][0]) * extent[0] / 2.0 + abs(rot[i][1]) * extent[1] / 2.0
            + abs(rot[i][2]) * extent[2] / 2.0 + GRIP_MARGIN_M
            for i in range(3))
    return {"centre": centre, "half": half}


def _opening_at_height(points, cup):
    """Slice the cloud at the cup's travel height and measure the aperture."""
    if len(points) < 12:
        return None
    if cup is None:
        return None
    centre, half = cup["centre"], cup["half"]
    slab = [p for p in points if abs(p[2] - centre[2]) <= half[2] + 0.03]
    if len(slab) >= 12 and (_quant([p[0] for p in slab], 98.0)
                            - _quant([p[0] for p in slab], 2.0)) >= 0.05:
        lateral_source = slab
    else:
        lateral_source = points
    x_lo = _quant([p[0] for p in lateral_source], 2.0 if lateral_source is slab else 3.0)
    x_hi = _quant([p[0] for p in lateral_source], 98.0 if lateral_source is slab else 97.0)
    column = [p for p in points if abs(p[0] - centre[0]) <= 0.25]
    vertical_source = column if len(column) >= 12 else points
    z_lo = _quant([p[2] for p in vertical_source], 5.0)
    z_hi = _quant([p[2] for p in vertical_source], 95.0)
    if x_hi - x_lo < 0.05 or z_hi - z_lo < 0.05:
        x_lo = _quant([p[0] for p in points], 3.0)
        x_hi = _quant([p[0] for p in points], 97.0)
        z_lo = _quant([p[2] for p in points], 8.0)
        z_hi = _quant([p[2] for p in points], 92.0)
        if x_hi - x_lo < 0.05 or z_hi - z_lo < 0.05:
            return None
    return {"x_lo": x_lo, "x_hi": x_hi, "z_lo": z_lo, "z_hi": z_hi,
            "y_back": _quant([p[1] for p in points], 2.0), "n": len(points)}


def _signed(opening, centre, half):
    if opening is None:
        return None, None
    lateral = min(centre[0] - half[0] - opening["x_lo"],
                  opening["x_hi"] - (centre[0] + half[0]), 0.80)
    below = (centre[2] - half[2]) - opening["z_lo"]
    above = opening["z_hi"] - (centre[2] + half[2])
    if above < 0.0 <= below:
        vertical = below
    elif below < 0.0 <= above:
        vertical = above
    else:
        vertical = min(below, above)
    return min(vertical, VERTICAL_CAP_M), lateral


def _frame(yaw):
    yaw = -math.pi / 2.0 if yaw is None else yaw
    return (math.cos(yaw), math.sin(yaw)), (-math.sin(yaw), math.cos(yaw))


def _grip_term(cup, tcp, axes):
    if cup is None or tcp is None or cup["centre"] is None:
        return 0.35
    dx = cup["centre"][0] - tcp[0]
    dy = cup["centre"][1] - tcp[1]
    dz = cup["centre"][2] - tcp[2]
    forward, lateral = axes
    planar = math.hypot(dx * forward[0] + dy * forward[1], dx * lateral[0] + dy * lateral[1])
    offset = math.hypot(planar, dz)
    return max(0.0, min(1.0, (offset - 0.10) / 0.30))


def _composite_risk(lat, fwd, yaw, cup, axes, tcp):
    half_lat = 0.05 if cup is None else max(cup["half"][0], cup["half"][1], 0.02)
    u_lat = lat / (half_lat + 0.02)
    u_fwd = fwd / FORWARD_RUNG_M
    u_yaw = yaw / YAW_RUNG_RAD
    u_grip = _grip_term(cup, tcp, axes)
    drive = math.sqrt(u_lat * u_lat + 0.55 * u_fwd * u_fwd + 0.45 * u_yaw * u_yaw)
    risk = 1.0 - math.exp(-(drive + 0.30 * u_grip))
    return max(0.0, min(0.995, risk))


def _wide(lat, fwd, yaw):
    return (lat > BOUNDED_RUNG_M or fwd > FORWARD_RUNG_M or yaw > YAW_RUNG_RAD
            or math.hypot(lat, fwd) > 0.25)


def _pieces(value, limit):
    if abs(value) <= 1e-9:
        return 0
    return int(math.ceil(abs(value) / limit - 1e-9))


def _lateral_then_forward(delta):
    fwd = _scalar(delta.get("forward_m"), 0.0)
    lat = _scalar(delta.get("lateral_m"), 0.0)
    yaw = _scalar(delta.get("delta_yaw"), 0.0)
    n_lat = _pieces(lat, 0.12)
    n_fwd = _pieces(fwd, 0.20)
    n_yaw = _pieces(yaw, 0.70)
    count = max(n_lat, n_fwd, n_yaw, 2)
    lateral_piece = lat / n_lat if n_lat else 0.0
    forward_piece = fwd / n_fwd if n_fwd else 0.0
    yaw_piece = yaw / count
    steps = []
    for k in range(count):
        steps.append({
            "label": "align_rung_%02d" % (k + 1),
            "base_delta": {
                "forward_m": round(forward_piece if k >= count - n_fwd else 0.0, 6),
                "lateral_m": round(lateral_piece if k < n_lat else 0.0, 6),
                "delta_yaw": round(yaw_piece, 6),
            },
        })
    return steps


def _repair(wide_target, flag, lift_over, reach_over, interference):
    if wide_target is not None:
        return {
            "kind": "decomposition",
            "steps": _lateral_then_forward(wide_target),
            "base_delta": None,
            "insertion_z_m": None,
            "lift_pre_set_m": None,
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": ("the requested dock displacement is wider than one bounded "
                          "rung, so it is decomposed into ordered lateral-then-forward "
                          "sub-rungs that each stay inside the corridor"),
        }
    if not flag:
        return None
    if lift_over is not None:
        return {
            "kind": "lift_pre_set",
            "steps": [],
            "base_delta": None,
            "insertion_z_m": None,
            "lift_pre_set_m": round(max(0.0, LIFT_UPPER_M - 0.06), 4),
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": "joint goal lift %.3f m exceeds the declared %.2f m limit" % (
                lift_over, LIFT_UPPER_M),
        }
    if interference:
        return {
            "kind": "lateral_aim",
            "steps": [],
            "base_delta": {"forward_m": 0.0, "lateral_m": 0.03, "delta_yaw": 0.0},
            "insertion_z_m": None,
            "lift_pre_set_m": None,
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": ("the aimed cup-plus-gripper box does not clear the observed "
                          "opening; shift the lateral aim by one risk reference "
                          "corridor (0.03 m) before retrying"),
        }
    if reach_over is not None:
        return {
            "kind": "base_dock",
            "steps": [],
            "base_delta": {"forward_m": 0.10, "lateral_m": 0.0, "delta_yaw": 0.0},
            "insertion_z_m": None,
            "lift_pre_set_m": None,
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": "TCP goal is %.3f m outside the reach envelope; dock closer" % reach_over,
        }
    return {
        "kind": "regrasp",
        "steps": [],
        "base_delta": None,
        "insertion_z_m": None,
        "lift_pre_set_m": None,
        "approach_orientation_wxyz": None,
        "regrasp_offset_m": [0.0, 0.0, 0.0],
        "rationale": "no supplied step is settled by the measurements; re-seat the hold first",
    }


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    base = inputs.get("base_pose") if isinstance(inputs.get("base_pose"), dict) else None
    tcp_block = inputs.get("tcp_pose") if isinstance(inputs.get("tcp_pose"), dict) else None
    tcp = _col(tcp_block.get("position_m"), 3) if tcp_block else None
    cup = _held(inputs.get("held_cup"))
    points = _cloud(inputs.get("receptacle"))
    opening = _opening_at_height(points, cup)
    gap = _scalar(inputs.get("observation_gap_calls"), None)
    stale = gap is None or gap > STALE_GAP_CALLS
    yaw = _scalar(base.get("yaw_rad"), None) if base else None
    axes = _frame(yaw)
    base_xy = None
    if base is not None:
        bx, by = _scalar(base.get("x_m"), None), _scalar(base.get("y_m"), None)
        if bx is not None and by is not None:
            base_xy = (bx, by)

    raw = inputs.get("candidates")
    raw = raw if isinstance(raw, (list, tuple)) else []
    rows = [c for c in raw if isinstance(c, dict)]

    wide_target = None
    wide_area = 0.0
    lift_over = None
    reach_over = None
    for candidate in rows:
        delta = candidate.get("base_delta") if isinstance(candidate.get("base_delta"), dict) else None
        if delta is not None:
            fwd = _scalar(delta.get("forward_m"), 0.0)
            lat = _scalar(delta.get("lateral_m"), 0.0)
            dyaw = _scalar(delta.get("delta_yaw"), 0.0)
            if _wide(abs(lat), abs(fwd), abs(dyaw)) and math.hypot(fwd, lat) > wide_area:
                wide_area = math.hypot(fwd, lat)
                wide_target = delta
        goal20 = _col(candidate.get("joint_goal_20"), 20)
        if goal20 is not None and goal20[3] - LIFT_UPPER_M > 1e-9:
            lift_over = goal20[3]
        tcp_goal = candidate.get("tcp_goal") if isinstance(candidate.get("tcp_goal"), dict) else None
        if tcp_goal is not None and base_xy is not None:
            position = _col(tcp_goal.get("position_m"), 3)
            if position is not None:
                distance = math.hypot(position[0] - base_xy[0], position[1] - base_xy[1])
                if distance > REACH_LIMIT_M:
                    reach_over = distance - REACH_LIMIT_M

    results = []
    interference_seen = False
    for position, candidate in enumerate(rows):
        index = candidate.get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            index = position
        label = candidate.get("label") if isinstance(candidate.get("label"), str) else "step_%d" % index
        delta = candidate.get("base_delta") if isinstance(candidate.get("base_delta"), dict) else None
        tcp_goal = candidate.get("tcp_goal") if isinstance(candidate.get("tcp_goal"), dict) else None
        joint_goal = _col(candidate.get("joint_goal_20"), 20)

        verdict, reason, risk, residual = "unknown", "stale_input", None, None
        detail = ""

        if stale:
            detail = ("gap=%s calls: order unknown or older than %d, step not settled"
                      % ("null" if gap is None else int(gap), STALE_GAP_CALLS))
        elif delta is not None:
            fwd = _scalar(delta.get("forward_m"), 0.0)
            lat = _scalar(delta.get("lateral_m"), 0.0)
            dyaw = _scalar(delta.get("delta_yaw"), 0.0)
            if cup is None:
                detail = "held-cup observation missing: base-step retention geometry unknown"
            elif max(abs(fwd), abs(lat)) > BASE_COMMAND_LIMIT_M:
                verdict, reason = "infeasible", "reach_workspace"
                residual = round(max(abs(fwd), abs(lat)) - BASE_COMMAND_LIMIT_M, 6)
                detail = "base displacement beyond the 1 m navigate_relative bound"
            else:
                wide = _wide(abs(lat), abs(fwd), abs(dyaw))
                risk = _composite_risk(abs(lat), abs(fwd), abs(dyaw), cup, axes, tcp)
                verdict = "executable-with-risk" if (wide or risk >= RISK_EDGE) else "executable"
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                residual = round(max(abs(lat) - BOUNDED_RUNG_M, abs(fwd) - FORWARD_RUNG_M, 0.0)
                                 if wide else 0.0, 6)
                detail = ("base_delta forward=%+.3f lateral=%+.3f yaw=%+.3f; cup half-extent "
                          "%.3f m; composite risk %.3f%s"
                          % (fwd, lat, dyaw, cup["half"][0], risk,
                             "; wider than one bounded rung" if wide else ""))
        elif tcp_goal is not None:
            goal = _col(tcp_goal.get("position_m"), 3)
            distance = None
            if goal is not None and base_xy is not None:
                distance = math.hypot(goal[0] - base_xy[0], goal[1] - base_xy[1])
            if goal is None:
                detail = "TCP goal without a finite world position"
            elif distance is not None and distance > REACH_LIMIT_M:
                verdict, reason = "infeasible", "reach_workspace"
                residual = round(distance - REACH_LIMIT_M, 6)
                detail = "TCP goal %.3f m from base exceeds the %.2f m envelope" % (distance, REACH_LIMIT_M)
            else:
                move = (0.0, 0.0, 0.0)
                if tcp is not None:
                    move = (goal[0] - tcp[0], goal[1] - tcp[1], goal[2] - tcp[2])
                forward, lateral = axes
                along = abs(move[0] * forward[0] + move[1] * forward[1])
                side = abs(move[0] * lateral[0] + move[1] * lateral[1])
                risk = _composite_risk(side, along, 0.0, cup, axes, tcp)
                verdict = "executable-with-risk" if risk >= RISK_EDGE else "executable"
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                residual = 0.0
                detail = ("TCP goal translation forward=%.3f lateral=%.3f vertical=%.3f; "
                          "composite risk %.3f%s"
                          % (along, side, abs(move[2]), risk,
                             "" if distance is not None else "; base pose missing"))
        elif joint_goal is not None:
            lift = joint_goal[3]
            arm_over = max(abs(joint_goal[k]) - ARM_LIMIT_RAD for k in range(4, 10))
            if lift - LIFT_UPPER_M > 1e-9:
                verdict, reason = "infeasible", "joint4_headroom"
                residual = round(lift - LIFT_UPPER_M, 6)
                detail = "joint goal lift %.3f m past the %.2f m limit" % (lift, LIFT_UPPER_M)
            elif arm_over > 1e-9:
                verdict, reason = "infeasible", "arm_joint_limit"
                residual = round(arm_over, 6)
                detail = "joint goal past the declared arm joint limit"
            else:
                risk = max(0.0, min(0.95, 0.30 + 0.40 * min(1.0, max(0.0, (lift - 0.30) / 0.16))))
                verdict, reason, residual = "executable", "none", 0.0
                detail = ("joint goal lift %.3f m inside the %.2f m limit (headroom %.3f m)"
                          % (lift, LIFT_UPPER_M, LIFT_UPPER_M - lift))
        else:
            detail = "candidate carries no base_delta, tcp_goal or joint_goal"

        if verdict == "unknown":
            reason, risk, residual = "stale_input", None, None

        vertical = lateral_clear = None
        if opening is not None and verdict != "unknown" and cup is not None:
            centre = cup["centre"]
            if delta is not None:
                forward, lateral_axis = axes
                f = _scalar(delta.get("forward_m"), 0.0)
                l = _scalar(delta.get("lateral_m"), 0.0)
                centre = (cup["centre"][0] + f * forward[0] + l * lateral_axis[0],
                          cup["centre"][1] + f * forward[1] + l * lateral_axis[1],
                          cup["centre"][2])
            elif tcp_goal is not None and tcp is not None:
                goal = _col(tcp_goal.get("position_m"), 3)
                if goal is not None:
                    centre = (cup["centre"][0] + goal[0] - tcp[0],
                              cup["centre"][1] + goal[1] - tcp[1],
                              cup["centre"][2] + goal[2] - tcp[2])
            vertical, lateral_clear = _signed(opening, centre, cup["half"])
            if vertical is not None:
                detail += "; opening clearance vertical=%+.3f lateral=%+.3f m" % (vertical, lateral_clear)
                if min(vertical, lateral_clear) < 0.0:
                    interference_seen = True
                    if verdict == "executable-with-risk":
                        reason = "opening_interference"

        reference = None
        if vertical is not None and lateral_clear is not None:
            reference = min(vertical, lateral_clear)

        results.append({
            "index": int(index),
            "verdict": verdict,
            "reason": reason,
            "predicted_residual_m": None if residual is None else round(residual, 6),
            "retention_risk": None if risk is None else round(risk, 4),
            "clearance_m": None if reference is None else round(reference, 6),
            "clearance_vertical_m": None if vertical is None else round(vertical, 6),
            "clearance_lateral_m": None if lateral_clear is None else round(lateral_clear, 6),
            "detail": "%s: %s" % (label, detail),
        })

    usable = any(item["verdict"] in ("executable", "executable-with-risk") for item in results)
    flag = not usable
    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": bool(flag),
        "correction": _repair(wide_target, flag, lift_over, reach_over, interference_seen),
    }

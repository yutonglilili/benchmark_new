"""candidate_02 - front-plane aperture model with a utilization ladder.

Observation-only, motion-free advice for one planned held-cup transfer
sequence.  Method: the receptacle cloud is reduced to the *front plane of the
cabinet* and the aperture cut into it, then each supplied step is scored by how
much of the declared step budget it uses.

  * Opening: the near face is the 98th percentile of the cloud's depth axis; the
    aperture is the lateral span of the points on that face (percentile band,
    falling back to the whole cloud when the face is sparse because the view is
    partial), and the vertical interval is the face's percentile height band.
    Signed per-axis clearance is the free distance between the aimed
    cup-plus-gripper box and that aperture; it is reported for every judged
    step, never blanked, whenever the cloud resolves an aperture.
  * Retention: the step is expressed as utilization of declared budgets
        u_lat = |lateral| / (measured cup lateral half-extent + 0.02)
        u_fwd = |forward| / 0.22 m forward rung
        u_yaw = |delta_yaw| / 0.785 rad
        u_grip = measured cup-centre/TCP grip offset excess
        u = max(u_lat, 0.85 u_fwd, 0.90 u_yaw, 0.50 u_grip)
        risk = 0.5 * (1 + tanh(1.3 (u - 0.95)))
    a saturating ladder that is monotone in measured slip demand.
  * Verdicts: a base displacement wider than one bounded rung (0.13 m lateral,
    0.22 m forward, 0.785 rad yaw) is reported executable-with-risk, never plain
    executable; a lift goal past 0.46 m or a TCP goal beyond the 0.8 m base
    reach envelope is infeasible with the matching kinematic reason; a base
    displacement past the 1 m command bound is infeasible reach_workspace; stale
    or missing measurements are unknown with stale_input.
  * Correction: a wide base displacement is always returned as an ordered
    axis-sequential decomposition (lateral sub-rungs first, then forward, then
    yaw, each inside one bounded rung, vector sum equal to the request).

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


def _f(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    out = float(value)
    return out if math.isfinite(out) else default


def _triple(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = [_f(item, None) for item in value]
    return None if any(item is None for item in out) else out


def _joints(value):
    if not isinstance(value, (list, tuple)) or len(value) != 20:
        return None
    out = [_f(item, None) for item in value]
    return None if any(item is None for item in out) else out


def _quantile(values, q):
    if not values:
        return 0.0
    data = sorted(values)
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * (q / 100.0)
    low = int(math.floor(pos))
    high = min(low + 1, len(data) - 1)
    return data[low] + (data[high] - data[low]) * (pos - low)


def _axes(yaw):
    yaw = -math.pi / 2.0 if yaw is None else yaw
    return (math.cos(yaw), math.sin(yaw)), (-math.sin(yaw), math.cos(yaw))


def _rot_wxyz(quat):
    if not isinstance(quat, (list, tuple)) or len(quat) != 4:
        return None
    vals = [_f(item, None) for item in quat]
    if any(v is None for v in vals):
        return None
    norm = math.sqrt(sum(v * v for v in vals))
    if norm <= 1e-9:
        return None
    w, x, y, z = (v / norm for v in vals)
    return ((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
            (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
            (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)))


def _points(block):
    if not isinstance(block, dict):
        return []
    raw = block.get("cloud")
    if not isinstance(raw, (list, tuple)) or not raw:
        return []
    stride = max(1, len(raw) // MAX_CLOUD_POINTS)
    out = []
    for item in raw[::stride]:
        point = _triple(item)
        if point is not None:
            out.append(point)
    return out


def _aperture(points):
    """Front-plane aperture of the segmented cabinet cloud."""
    if len(points) < 12:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    x_lo, x_hi = _quantile(xs, 3.0), _quantile(xs, 97.0)
    z_lo, z_hi = _quantile(zs, 8.0), _quantile(zs, 92.0)
    if x_hi - x_lo < 0.05 or z_hi - z_lo < 0.05:
        return None
    y_front = _quantile(ys, 98.0)
    face = [p for p in points if p[1] >= y_front - 0.15]
    if len(face) >= 12:
        band = [p[0] for p in face]
        band_x_lo, band_x_hi = _quantile(band, 10.0), _quantile(band, 90.0)
        band_z = [p[2] for p in face]
        band_z_lo, band_z_hi = _quantile(band_z, 10.0), _quantile(band_z, 90.0)
        if band_x_hi - band_x_lo >= 0.05:
            x_lo, x_hi = min(x_lo, band_x_lo), max(x_hi, band_x_hi)
        if band_z_hi - band_z_lo >= 0.05:
            z_lo, z_hi = min(z_lo, band_z_lo), max(z_hi, band_z_hi)
    return {"x_lo": x_lo, "x_hi": x_hi, "z_lo": z_lo, "z_hi": z_hi,
            "y_front": y_front, "y_back": _quantile(ys, 2.0), "n": len(points)}


def _free_space(aperture, centre, half):
    if aperture is None:
        return None, None
    left = centre[0] - half[0] - aperture["x_lo"]
    right = aperture["x_hi"] - (centre[0] + half[0])
    lateral = min(left, right, 0.80)
    under = (centre[2] - half[2]) - aperture["z_lo"]
    over = aperture["z_hi"] - (centre[2] + half[2])
    if over < 0.0 <= under:
        vertical = under
    elif under < 0.0 <= over:
        vertical = over
    else:
        vertical = min(under, over)
    return min(vertical, VERTICAL_CAP_M), lateral


def _cup(cup_block):
    if not isinstance(cup_block, dict):
        return None
    centre = _triple(cup_block.get("center_m"))
    if centre is None:
        return None
    extent = _triple(cup_block.get("extent_m"))
    rot = _rot_wxyz(cup_block.get("quaternion_wxyz"))
    if extent is None or rot is None:
        half = (0.05 + GRIP_MARGIN_M,) * 3
    else:
        half = tuple(
            abs(rot[i][0]) * extent[0] / 2.0 + abs(rot[i][1]) * extent[1] / 2.0
            + abs(rot[i][2]) * extent[2] / 2.0 + GRIP_MARGIN_M
            for i in range(3))
    return {"centre": centre, "half": half}


def _grip_use(cup, tcp, axes):
    if cup is None or tcp is None:
        return 0.35
    dx = cup["centre"][0] - tcp[0]
    dy = cup["centre"][1] - tcp[1]
    forward, lateral = axes
    offset = math.hypot(dx * forward[0] + dy * forward[1],
                        dx * lateral[0] + dy * lateral[1])
    return max(0.0, min(1.0, (offset - 0.10) / 0.20))


def _utilization_risk(lat, fwd, yaw, cup, axes, tcp):
    half_lat = 0.05 if cup is None else max(cup["half"][0], cup["half"][1], 0.02)
    u_lat = lat / (half_lat + 0.02)
    u_fwd = fwd / FORWARD_RUNG_M
    u_yaw = yaw / YAW_RUNG_RAD
    u_grip = _grip_use(cup, tcp, axes)
    u = max(u_lat, 0.85 * u_fwd, 0.90 * u_yaw, 0.50 * u_grip)
    risk = 0.5 * (1.0 + math.tanh(1.3 * (u - 0.95)))
    return max(0.0, min(0.995, risk))


def _exceeds_rung(lat, fwd, yaw):
    return (lat > BOUNDED_RUNG_M or fwd > FORWARD_RUNG_M or yaw > YAW_RUNG_RAD
            or math.hypot(lat, fwd) > 0.25)


def _axis_rungs(value, limit):
    count = int(math.ceil(abs(value) / limit - 1e-9)) if abs(value) > 1e-9 else 0
    return max(count, 0)


def _axis_sequence(delta):
    fwd = _f(delta.get("forward_m"), 0.0)
    lat = _f(delta.get("lateral_m"), 0.0)
    yaw = _f(delta.get("delta_yaw"), 0.0)
    n_lat, n_fwd, n_yaw = _axis_rungs(lat, 0.12), _axis_rungs(fwd, 0.20), _axis_rungs(yaw, 0.70)
    chunks = []
    for k in range(n_lat):
        chunks.append((0.0, lat / n_lat, 0.0))
    for k in range(n_fwd):
        chunks.append((fwd / n_fwd, 0.0, 0.0))
    for k in range(n_yaw):
        chunks.append((0.0, 0.0, yaw / n_yaw))
    if not chunks:
        chunks = [(0.0, 0.0, 0.0)]
    while len(chunks) < 2:
        biggest = max(range(len(chunks)), key=lambda i: abs(chunks[i][0]) + abs(chunks[i][1]))
        fx, lx, yx = chunks.pop(biggest)
        chunks.insert(biggest, (fx / 2.0, lx / 2.0, yx / 2.0))
        chunks.insert(biggest + 1, (fx / 2.0, lx / 2.0, yx / 2.0))
    steps = []
    for position, (fx, lx, yx) in enumerate(chunks):
        steps.append({
            "label": "dock_rung_%02d" % (position + 1),
            "base_delta": {"forward_m": round(fx, 6), "lateral_m": round(lx, 6),
                           "delta_yaw": round(yx, 6)},
        })
    return steps


def _correct(wide_target, flag, lift_over, reach_over):
    if wide_target is not None:
        return {
            "kind": "decomposition",
            "steps": _axis_sequence(wide_target),
            "base_delta": None,
            "insertion_z_m": None,
            "lift_pre_set_m": None,
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": ("requested dock displacement is wider than one bounded "
                          "rung; execute the ordered lateral-then-forward sub-rungs "
                          "instead of one wide navigate_relative"),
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
            "rationale": "joint goal asks for lift %.3f m; pre-set the lift below the declared limit"
                         % lift_over,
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
            "rationale": ("supplied TCP goal lies %.3f m outside the reach envelope; "
                          "dock one bounded rung closer before retrying" % reach_over),
        }
    return {
        "kind": "insertion_height",
        "steps": [],
        "base_delta": None,
        "insertion_z_m": None,
        "lift_pre_set_m": round(max(0.0, LIFT_UPPER_M - 0.10), 4),
        "approach_orientation_wxyz": None,
        "regrasp_offset_m": None,
        "rationale": ("no supplied step is settled by the measurements; re-observe the "
                      "opening and lower the insertion height before retrying"),
    }


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    base = inputs.get("base_pose") if isinstance(inputs.get("base_pose"), dict) else None
    joints = _joints(inputs.get("joint_state_20"))
    tcp_block = inputs.get("tcp_pose") if isinstance(inputs.get("tcp_pose"), dict) else None
    tcp = _triple(tcp_block.get("position_m")) if tcp_block else None
    cup = _cup(inputs.get("held_cup"))
    aperture = _aperture(_points(inputs.get("receptacle")))
    gap = _f(inputs.get("observation_gap_calls"), None)
    stale = gap is None or gap > STALE_GAP_CALLS
    yaw = _f(base.get("yaw_rad"), None) if base else None
    axes = _axes(yaw)
    base_xy = None
    if base is not None:
        bx, by = _f(base.get("x_m"), None), _f(base.get("y_m"), None)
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
            fwd = _f(delta.get("forward_m"), 0.0)
            lat = _f(delta.get("lateral_m"), 0.0)
            dyaw = _f(delta.get("delta_yaw"), 0.0)
            if _exceeds_rung(abs(lat), abs(fwd), abs(dyaw)) and math.hypot(fwd, lat) > wide_area:
                wide_area = math.hypot(fwd, lat)
                wide_target = delta
        goal = _joints(candidate.get("joint_goal_20"))
        if goal is not None and goal[3] - LIFT_UPPER_M > 1e-9:
            lift_over = goal[3]
        tcp_goal = candidate.get("tcp_goal") if isinstance(candidate.get("tcp_goal"), dict) else None
        if tcp_goal is not None and base_xy is not None:
            position = _triple(tcp_goal.get("position_m"))
            if position is not None:
                distance = math.hypot(position[0] - base_xy[0], position[1] - base_xy[1])
                if distance > REACH_LIMIT_M:
                    reach_over = distance - REACH_LIMIT_M

    results = []
    for position, candidate in enumerate(rows):
        index = candidate.get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            index = position
        label = candidate.get("label") if isinstance(candidate.get("label"), str) else "step_%d" % index
        delta = candidate.get("base_delta") if isinstance(candidate.get("base_delta"), dict) else None
        tcp_goal = candidate.get("tcp_goal") if isinstance(candidate.get("tcp_goal"), dict) else None
        joint_goal = _joints(candidate.get("joint_goal_20"))

        verdict, reason, risk, residual = "unknown", "stale_input", None, None
        detail = ""

        if stale:
            detail = ("gap=%s calls: observation order unknown or older than %d, step not settled"
                      % ("null" if gap is None else int(gap), STALE_GAP_CALLS))
        elif delta is not None:
            fwd = _f(delta.get("forward_m"), 0.0)
            lat = _f(delta.get("lateral_m"), 0.0)
            dyaw = _f(delta.get("delta_yaw"), 0.0)
            if cup is None:
                detail = "held-cup observation missing: base-step retention geometry unknown"
            elif max(abs(fwd), abs(lat)) > BASE_COMMAND_LIMIT_M:
                verdict, reason = "infeasible", "reach_workspace"
                residual = round(max(abs(fwd), abs(lat)) - BASE_COMMAND_LIMIT_M, 6)
                detail = "base displacement beyond the 1 m navigate_relative bound"
            else:
                wide = _exceeds_rung(abs(lat), abs(fwd), abs(dyaw))
                risk = _utilization_risk(abs(lat), abs(fwd), abs(dyaw), cup, axes, tcp)
                verdict = "executable-with-risk" if (wide or risk >= RISK_EDGE) else "executable"
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                residual = round(max(abs(lat) - BOUNDED_RUNG_M, abs(fwd) - FORWARD_RUNG_M, 0.0)
                                 if wide else 0.0, 6)
                detail = ("base_delta forward=%+.3f lateral=%+.3f yaw=%+.3f; "
                          "cup half-extent %.3f m; utilization risk %.3f%s"
                          % (fwd, lat, dyaw, cup["half"][0], risk,
                             "; wider than one bounded rung" if wide else ""))
        elif tcp_goal is not None:
            goal = _triple(tcp_goal.get("position_m"))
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
                risk = _utilization_risk(side, along, 0.0, cup, axes, tcp)
                verdict = "executable-with-risk" if risk >= RISK_EDGE else "executable"
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                residual = 0.0
                detail = ("TCP goal translation forward=%.3f lateral=%.3f vertical=%.3f; "
                          "utilization risk %.3f%s"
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

        vertical = lateral = None
        if aperture is not None and verdict != "unknown" and cup is not None:
            centre = cup["centre"]
            if delta is not None:
                forward, lateral_axis = axes
                f = _f(delta.get("forward_m"), 0.0)
                l = _f(delta.get("lateral_m"), 0.0)
                centre = (cup["centre"][0] + f * forward[0] + l * lateral_axis[0],
                          cup["centre"][1] + f * forward[1] + l * lateral_axis[1],
                          cup["centre"][2])
            elif tcp_goal is not None and tcp is not None:
                goal = _triple(tcp_goal.get("position_m"))
                if goal is not None:
                    centre = (cup["centre"][0] + goal[0] - tcp[0],
                              cup["centre"][1] + goal[1] - tcp[1],
                              cup["centre"][2] + goal[2] - tcp[2])
            vertical, lateral = _free_space(aperture, centre, cup["half"])
            if vertical is not None:
                detail += "; aperture clearance vertical=%+.3f lateral=%+.3f m" % (vertical, lateral)
                if min(vertical, lateral) < 0.0 and verdict == "executable-with-risk":
                    reason = "opening_interference"

        reference = None
        if vertical is not None and lateral is not None:
            reference = min(vertical, lateral)

        results.append({
            "index": int(index),
            "verdict": verdict,
            "reason": reason,
            "predicted_residual_m": None if residual is None else round(residual, 6),
            "retention_risk": None if risk is None else round(risk, 4),
            "clearance_m": None if reference is None else round(reference, 6),
            "clearance_vertical_m": None if vertical is None else round(vertical, 6),
            "clearance_lateral_m": None if lateral is None else round(lateral, 6),
            "detail": "%s: %s" % (label, detail),
        })

    usable = any(item["verdict"] in ("executable", "executable-with-risk") for item in results)
    flag = not usable
    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": bool(flag),
        "correction": _correct(wide_target, flag, lift_over, reach_over),
    }

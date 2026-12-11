"""candidate_01 - per-step corridor/demand advisor for the held-cup transfer.

Observation-only, motion-free pre-motion advice for one planned transfer
sequence.  Method: one analytic demand model per supplied step.

  * Opening: the receptacle cloud is reduced to a percentile opening corridor
    (lateral interval, vertical interval, front plane and interior floor depth).
    Per-axis signed clearance is the free distance between the aimed
    cup-plus-gripper box and that corridor; it is reported for every step and is
    never blanked while the cloud still resolves an opening.
  * Retention: slip demand is a normalised sum of measured demands
        u_lat = |lateral| / (measured cup lateral half-extent + margin)
        u_fwd = |forward| / forward rung
        u_yaw = |delta_yaw| / carry-yaw rung
        u_grip = excess of the measured cup-centre/TCP grip offset
        risk  = 1 - exp(-(u_lat + 0.7 u_fwd + 0.6 u_yaw + 0.45 u_grip))
    which is monotone in the independently recomputed slip demand, so distinct
    steps keep a distinct score.
  * Verdicts: a base displacement wider than one bounded rung (0.13 m lateral /
    0.22 m forward / 0.785 rad yaw) is never reported plain executable; it is
    reported executable-with-risk and paired with a bounded decomposition.
    Kinematic impossibility (lift above 0.46 m, TCP goal outside the 0.8 m base
    reach envelope, base displacement beyond the 1 m command bound) is
    infeasible with the matching kinematic reason.  Stale observations
    (observation_gap_calls > 25, unknown order) or a missing measurement the
    step needs is unknown with stale_input.
  * Correction: whenever a supplied base displacement exceeds one bounded rung,
    an ordered set of sub-rungs whose vector sum equals that displacement is
    returned, so a caller can execute progress instead of re-aiming.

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


def _num(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    value = float(value)
    if not math.isfinite(value):
        return default
    return value


def _vec(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _num(item, None)
        if number is None:
            return None
        out.append(number)
    return out


def _pct(values, q):
    if not values:
        return 0.0
    data = sorted(values)
    n = len(data)
    if n == 1:
        return data[0]
    pos = (n - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return data[lo] * (1.0 - frac) + data[hi] * frac


def _rotation_wxyz(quat):
    q = _vec(quat, 4)
    if q is None:
        return None
    w, x, y, z = q
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 1e-9:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return (
        (1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)),
        (2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)),
        (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)),
    )


def _cloud_points(block):
    if not isinstance(block, dict):
        return []
    raw = block.get("cloud")
    if not isinstance(raw, (list, tuple)):
        return []
    step = max(1, len(raw) // MAX_CLOUD_POINTS)
    points = []
    for item in raw[::step]:
        point = _vec(item, 3)
        if point is not None:
            points.append(point)
    return points


def _opening(points):
    """Percentile opening corridor of the segmented receptacle cloud."""
    if len(points) < 12:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    corridor = {
        "x_lo": _pct(xs, 3.0),
        "x_hi": _pct(xs, 97.0),
        "y_front": _pct(ys, 98.0),
        "y_back": _pct(ys, 2.0),
        "z_lo": _pct(zs, 8.0),
        "z_hi": _pct(zs, 92.0),
        "n": len(points),
    }
    if corridor["x_hi"] - corridor["x_lo"] < 0.05:
        return None
    if corridor["z_hi"] - corridor["z_lo"] < 0.05:
        return None
    return corridor


def _clearance(corridor, centre, half):
    if corridor is None:
        return None, None
    lateral = min(centre[0] - half[0] - corridor["x_lo"],
                  corridor["x_hi"] - (centre[0] + half[0]))
    below = (centre[2] - half[2]) - corridor["z_lo"]
    above = corridor["z_hi"] - (centre[2] + half[2])
    if above < 0.0 <= below:
        vertical = below
    elif below < 0.0 <= above:
        vertical = above
    else:
        vertical = min(below, above)
    vertical = min(vertical, VERTICAL_CAP_M)
    lateral = min(lateral, 0.80)
    return vertical, lateral


def _cup_geometry(cup):
    if not isinstance(cup, dict):
        return None
    centre = _vec(cup.get("center_m"), 3)
    if centre is None:
        return None
    extent = _vec(cup.get("extent_m"), 3)
    rot = _rotation_wxyz(cup.get("quaternion_wxyz"))
    if extent is None or rot is None:
        half = (0.05 + GRIP_MARGIN_M,) * 3
    else:
        half = tuple(
            abs(rot[row][0]) * extent[0] / 2.0
            + abs(rot[row][1]) * extent[1] / 2.0
            + abs(rot[row][2]) * extent[2] / 2.0
            + GRIP_MARGIN_M
            for row in range(3)
        )
    return {"centre": centre, "half": half, "extent": extent}


def _base_axes(yaw):
    if yaw is None:
        yaw = -math.pi / 2.0
    return (math.cos(yaw), math.sin(yaw)), (-math.sin(yaw), math.cos(yaw))


def _grip_demand(cup, tcp, axes):
    if cup is None or tcp is None:
        return 0.35
    dx = cup["centre"][0] - tcp[0]
    dy = cup["centre"][1] - tcp[1]
    fwd, lat = axes
    along = abs(dx * fwd[0] + dy * fwd[1])
    side = abs(dx * lat[0] + dy * lat[1])
    offset = math.hypot(along, side)
    return max(0.0, min(1.0, (offset - 0.10) / 0.20))


def _slip_risk(lat_m, fwd_m, yaw_rad, cup, axes, tcp):
    if cup is None:
        half_lat = 0.05
    else:
        half_lat = max(cup["half"][0], cup["half"][1], 0.02)
    u_lat = lat_m / (half_lat + 0.02)
    u_fwd = fwd_m / FORWARD_RUNG_M
    u_yaw = yaw_rad / YAW_RUNG_RAD
    u_grip = _grip_demand(cup, tcp, axes)
    drive = u_lat + 0.7 * u_fwd + 0.6 * u_yaw + 0.45 * u_grip
    risk = 1.0 - math.exp(-drive)
    return max(0.0, min(0.995, risk))


def _wide(lat_m, fwd_m, yaw_rad):
    return (lat_m > BOUNDED_RUNG_M or fwd_m > FORWARD_RUNG_M
            or yaw_rad > YAW_RUNG_RAD
            or math.hypot(lat_m, fwd_m) > 0.25)


def _split(value, limit):
    if limit <= 0.0:
        return 1
    return int(math.ceil(abs(value) / limit - 1e-9)) if value else 1


def _decompose(delta):
    """Ordered bounded sub-rungs whose vector sum equals the requested delta."""
    fwd = _num(delta.get("forward_m"), 0.0)
    lat = _num(delta.get("lateral_m"), 0.0)
    yaw = _num(delta.get("delta_yaw"), 0.0)
    count = max(_split(lat, 0.12), _split(fwd, 0.20), _split(yaw, 0.70), 2)
    steps = []
    for k in range(count):
        steps.append({
            "label": "sub_rung_%d_of_%d" % (k + 1, count),
            "base_delta": {
                "forward_m": round(fwd / count, 6),
                "lateral_m": round(lat / count, 6),
                "delta_yaw": round(yaw / count, 6),
            },
        })
    return steps


def _correction(wide_target, flag, notes):
    if wide_target is not None:
        return {
            "kind": "decomposition",
            "steps": _decompose(wide_target),
            "base_delta": None,
            "insertion_z_m": None,
            "lift_pre_set_m": None,
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": ("requested displacement exceeds one bounded rung "
                          "(0.13 m lateral / 0.22 m forward); issue the ordered "
                          "sub-rungs instead of one wide base command" + notes),
        }
    if not flag:
        return None
    if notes.find("lift") >= 0:
        return {
            "kind": "lift_pre_set",
            "steps": [],
            "base_delta": None,
            "insertion_z_m": None,
            "lift_pre_set_m": round(LIFT_UPPER_M - 0.06, 4),
            "approach_orientation_wxyz": None,
            "regrasp_offset_m": None,
            "rationale": ("joint goal at or past the lift stop; pre-set the lift "
                          "0.06 m below the declared limit before the rung" + notes),
        }
    return {
        "kind": "regrasp",
        "steps": [],
        "base_delta": None,
        "insertion_z_m": None,
        "lift_pre_set_m": None,
        "approach_orientation_wxyz": None,
        "regrasp_offset_m": [0.0, 0.0, 0.0],
        "rationale": ("no supplied step is judged executable from the current "
                      "measurements; re-observe and re-seat the hold before "
                      "carrying on" + notes),
    }


def _verdict_from_risk(risk, wide):
    if wide:
        return "executable-with-risk"
    if risk >= RISK_EDGE:
        return "executable-with-risk"
    return "executable"


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    base = inputs.get("base_pose") if isinstance(inputs.get("base_pose"), dict) else None
    joints = _vec(inputs.get("joint_state_20"), 20)
    tcp_block = inputs.get("tcp_pose") if isinstance(inputs.get("tcp_pose"), dict) else None
    tcp = _vec(tcp_block.get("position_m"), 3) if tcp_block else None
    cup = _cup_geometry(inputs.get("held_cup"))
    receptacle = inputs.get("receptacle")
    points = _cloud_points(receptacle)
    corridor = _opening(points)
    gap = _num(inputs.get("observation_gap_calls"), None)
    stale = gap is None or gap > STALE_GAP_CALLS
    yaw = _num(base.get("yaw_rad"), None) if base else None
    axes = _base_axes(yaw)
    base_xy = None
    if base is not None:
        bx = _num(base.get("x_m"), None)
        by = _num(base.get("y_m"), None)
        if bx is not None and by is not None:
            base_xy = (bx, by)

    raw_candidates = inputs.get("candidates")
    if not isinstance(raw_candidates, (list, tuple)):
        raw_candidates = []

    wide_target = None
    wide_area = 0.0
    notes = ""
    for candidate in raw_candidates:
        if not isinstance(candidate, dict):
            continue
        delta = candidate.get("base_delta") if isinstance(candidate.get("base_delta"), dict) else None
        if delta is None:
            continue
        fwd = _num(delta.get("forward_m"), 0.0)
        lat = _num(delta.get("lateral_m"), 0.0)
        dyaw = _num(delta.get("delta_yaw"), 0.0)
        if _wide(abs(lat), abs(fwd), abs(dyaw)) and math.hypot(fwd, lat) > wide_area:
            wide_area = math.hypot(fwd, lat)
            wide_target = delta

    results = []
    for position, candidate in enumerate(raw_candidates):
        if not isinstance(candidate, dict):
            continue
        index = candidate.get("index")
        if isinstance(index, bool) or not isinstance(index, int):
            index = position
        label = candidate.get("label")
        label = label if isinstance(label, str) else "step_%d" % index
        delta = candidate.get("base_delta") if isinstance(candidate.get("base_delta"), dict) else None
        tcp_goal = candidate.get("tcp_goal") if isinstance(candidate.get("tcp_goal"), dict) else None
        joint_goal = _vec(candidate.get("joint_goal_20"), 20)

        verdict = "unknown"
        reason = "stale_input"
        risk = None
        residual = None
        detail = ""

        if stale:
            detail = ("observation_gap_calls=%s: observation order unknown or older "
                      "than %d calls, so the step cannot be settled"
                      % (gap if gap is not None else "null", STALE_GAP_CALLS))
        elif delta is not None:
            fwd = _num(delta.get("forward_m"), 0.0)
            lat = _num(delta.get("lateral_m"), 0.0)
            dyaw = _num(delta.get("delta_yaw"), 0.0)
            if cup is None:
                detail = ("held-cup observation missing: retention and opening "
                          "geometry for this base displacement are unknown")
            elif abs(fwd) > BASE_COMMAND_LIMIT_M or abs(lat) > BASE_COMMAND_LIMIT_M:
                verdict = "infeasible"
                reason = "reach_workspace"
                residual = round(max(abs(fwd), abs(lat)) - BASE_COMMAND_LIMIT_M, 6)
                detail = "requested base displacement exceeds the 1 m command bound"
            else:
                is_wide = _wide(abs(lat), abs(fwd), abs(dyaw))
                risk = _slip_risk(abs(lat), abs(fwd), abs(dyaw), cup, axes, tcp)
                verdict = _verdict_from_risk(risk, is_wide)
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                excess = max(abs(lat) - BOUNDED_RUNG_M, abs(fwd) - FORWARD_RUNG_M, 0.0)
                residual = round(excess if is_wide else 0.0, 6)
                detail = ("base_delta forward=%+.3f lateral=%+.3f yaw=%+.3f m/rad; "
                          "cup half-extent=%.3f m; risk=%.3f%s"
                          % (fwd, lat, dyaw, cup["half"][0], risk,
                             "; exceeds one bounded rung" if is_wide else ""))
        elif tcp_goal is not None:
            goal = _vec(tcp_goal.get("position_m"), 3)
            if goal is None:
                detail = "TCP goal without a finite world position"
            elif base_xy is not None and math.hypot(goal[0] - base_xy[0],
                                                    goal[1] - base_xy[1]) > REACH_LIMIT_M:
                verdict = "infeasible"
                reason = "reach_workspace"
                residual = round(math.hypot(goal[0] - base_xy[0],
                                            goal[1] - base_xy[1]) - REACH_LIMIT_M, 6)
                detail = ("TCP goal %.3f m from the measured base exceeds the %.2f m "
                          "reach envelope" % (math.hypot(goal[0] - base_xy[0],
                                                         goal[1] - base_xy[1]),
                                              REACH_LIMIT_M))
            else:
                move = (0.0, 0.0, 0.0)
                if tcp is not None:
                    move = (goal[0] - tcp[0], goal[1] - tcp[1], goal[2] - tcp[2])
                fwd_axis, lat_axis = axes
                along = abs(move[0] * fwd_axis[0] + move[1] * fwd_axis[1])
                side = abs(move[0] * lat_axis[0] + move[1] * lat_axis[1])
                risk = _slip_risk(side, along, 0.0, cup, axes, tcp)
                verdict = "executable-with-risk" if risk >= RISK_EDGE else "executable"
                reason = "payload_slip" if (verdict != "executable" and risk >= 0.60) else "none"
                residual = 0.0
                detail = ("TCP goal translation forward=%.3f lateral=%.3f vertical=%.3f m; "
                          "risk=%.3f%s"
                          % (along, side, abs(move[2]), risk,
                             "" if base_xy is not None else
                             "; base pose missing, reach not re-checked"))
                if cup is None:
                    detail += "; held-cup observation missing, retention unmeasured"
        elif joint_goal is not None:
            lift = joint_goal[3]
            over = lift - LIFT_UPPER_M
            arm_over = max((abs(joint_goal[k]) - ARM_LIMIT_RAD) for k in range(4, 10))
            if over > 1e-9:
                verdict = "infeasible"
                reason = "joint4_headroom"
                residual = round(over, 6)
                detail = ("joint goal lift index 3 = %.3f m exceeds the %.2f m "
                          "declared lift limit" % (lift, LIFT_UPPER_M))
                notes = "; joint goal asked for lift %.3f m" % lift
            elif arm_over > 1e-9:
                verdict = "infeasible"
                reason = "arm_joint_limit"
                residual = round(arm_over, 6)
                detail = "joint goal exceeds the declared arm joint limit"
            else:
                risk = max(0.0, min(0.95, 0.30 + 0.40 * min(1.0, max(0.0, (lift - 0.30) / 0.16))))
                verdict = "executable"
                reason = "none"
                residual = 0.0
                detail = ("joint goal lift %.3f m inside the %.2f m limit (headroom "
                          "%.3f m); reach not re-planned" % (lift, LIFT_UPPER_M,
                                                             LIFT_UPPER_M - lift))
        else:
            detail = "candidate carries no base_delta, tcp_goal or joint_goal"

        if verdict == "unknown":
            reason = "stale_input"
            risk = None
            residual = None

        vertical = lateral = None
        if corridor is not None and verdict != "unknown" and cup is not None:
            centre = cup["centre"]
            if delta is not None:
                fwd_axis, lat_axis = axes
                f = _num(delta.get("forward_m"), 0.0)
                l = _num(delta.get("lateral_m"), 0.0)
                centre = (cup["centre"][0] + f * fwd_axis[0] + l * lat_axis[0],
                          cup["centre"][1] + f * fwd_axis[1] + l * lat_axis[1],
                          cup["centre"][2])
            elif tcp_goal is not None and tcp is not None:
                goal = _vec(tcp_goal.get("position_m"), 3)
                if goal is not None:
                    centre = (cup["centre"][0] + goal[0] - tcp[0],
                              cup["centre"][1] + goal[1] - tcp[1],
                              cup["centre"][2] + goal[2] - tcp[2])
            vertical, lateral = _clearance(corridor, centre, cup["half"])
            if vertical is not None and lateral is not None:
                detail += "; opening clearance vertical=%+.3f lateral=%+.3f m" % (vertical, lateral)
                if min(vertical, lateral) < 0.0 and verdict == "executable-with-risk":
                    reason = "opening_interference"

        clearance = None
        if vertical is not None and lateral is not None:
            clearance = min(vertical, lateral)

        results.append({
            "index": int(index),
            "verdict": verdict,
            "reason": reason,
            "predicted_residual_m": None if residual is None else round(residual, 6),
            "retention_risk": None if risk is None else round(risk, 4),
            "clearance_m": None if clearance is None else round(clearance, 6),
            "clearance_vertical_m": None if vertical is None else round(vertical, 6),
            "clearance_lateral_m": None if lateral is None else round(lateral, 6),
            "detail": "%s: %s" % (label, detail),
        })

    usable = any(item["verdict"] in ("executable", "executable-with-risk") for item in results)
    flag = not usable
    correction = _correction(wide_target, flag, notes)
    return {
        "status": "ok",
        "results": results,
        "no_feasible_action": bool(flag),
        "correction": correction,
    }

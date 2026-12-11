"""Independent offline evaluation for the held-cup step-feasibility advisor (p01).

Everything here is recomputed from the decoded public inputs of one prepared case
plus the candidate output.  No measurement is taken from another field of the same
output, from the recorded outcome of the anchored step, or from any candidate run.
The single pure function ``_measure`` is shared by ``evaluate`` (offline quality)
and ``check_effect`` (subject output availability).
"""
import math

DEFAULT_PARAMETERS = {
    "bounded_rung_m": 0.13,
    "forward_rung_m": 0.22,
    "lift_upper_m": 0.46,
    "reach_limit_m": 0.8,
    "stale_gap_calls": 25.0,
    "risk_lateral_ref_m": 0.03,
    "decomposition_sum_tol_m": 0.03,
}
VERDICTS = ("executable", "executable-with-risk", "infeasible", "unknown")
JUDGED = ("executable", "executable-with-risk")
KINEMATIC_REASONS = ("reach_workspace", "ik_infeasible", "joint4_headroom", "arm_joint_limit")
INFEASIBLE_REASONS = KINEMATIC_REASONS + ("opening_interference",)
WEIGHTS = {
    "verdict_correctness": 0.20,
    "clearance_reporting": 0.32,
    "goal_judgement": 0.16,
    "decomposition_quality": 0.12,
    "verdict_discrimination": 0.08,
    "retention_ordering": 0.08,
    "reason_consistency": 0.02,
    "no_feasible_consistency": 0.02,
}
SEVERITY = {"executable": 0, "executable-with-risk": 1, "infeasible": 2}
RISK_MARGIN = 0.02
LIFT_INDEX = 3


# ---------------------------------------------------------------- primitives
def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _vec(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _parameters(api):
    params = dict(DEFAULT_PARAMETERS)
    raw = getattr(api, "parameters", None)
    if isinstance(raw, dict):
        for key in params:
            value = _num(raw.get(key))
            if value is not None:
                params[key] = value
    return params


_INPUT_KEYS = ("candidates", "base_pose", "joint_state_20", "tcp_pose", "held_cup",
               "receptacle", "observation_gap_calls")


def _decode(value):
    """Rehydrate the tagged dict/list transport form if the case arrives encoded."""
    if isinstance(value, dict):
        if value.get("__ours_type__") == "dict" and isinstance(value.get("items"), dict):
            return {key: _decode(item) for key, item in value["items"].items()}
        if value.get("__ours_type__") == "list" and isinstance(value.get("items"), (list, tuple)):
            return [_decode(item) for item in value["items"]]
        return {key: _decode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_decode(item) for item in value]
    return value


def _inputs(case):
    """Resolve the decoded public inputs from whatever case form the Host supplies."""
    if isinstance(case, dict):
        inner = case.get("inputs")
        if inner is None:
            inner = case if any(key in case for key in _INPUT_KEYS) else None
        resolved = _decode(inner)
        return resolved if isinstance(resolved, dict) else {}
    inner = getattr(case, "inputs", None)
    if inner is not None:
        resolved = _decode(inner)
        if isinstance(resolved, dict):
            return resolved
    for attr in ("items", "data", "value"):
        candidate = getattr(case, attr, None)
        if isinstance(candidate, dict):
            return _inputs(candidate)
    return {}


def _candidates(inputs):
    rows = inputs.get("candidates")
    out = []
    if isinstance(rows, (list, tuple)):
        for row in rows:
            if isinstance(row, dict):
                out.append(row)
    return out


def _base_pose(inputs):
    base = inputs.get("base_pose")
    if not isinstance(base, dict):
        return None
    x, y, yaw = _num(base.get("x_m")), _num(base.get("y_m")), _num(base.get("yaw_rad"))
    if x is None or y is None:
        return None
    return (x, y, 0.0 if yaw is None else yaw)


def _joint_state(inputs):
    value = inputs.get("joint_state_20")
    if not isinstance(value, (list, tuple)) or len(value) != 20:
        return None
    out = [_num(item) for item in value]
    return None if any(item is None for item in out) else out


def _tcp_pose(inputs):
    tcp = inputs.get("tcp_pose")
    if not isinstance(tcp, dict):
        return None
    position = _vec(tcp.get("position_m"), 3)
    return position


def _held_cup(inputs):
    cup = inputs.get("held_cup")
    if not isinstance(cup, dict):
        return None
    center = _vec(cup.get("center_m"), 3)
    extent = _vec(cup.get("extent_m"), 3)
    if center is None:
        return None
    return (center, extent)


def _receptacle_resolvable(inputs, params):
    """(resolvable, point_count) from the supplied receptacle cloud alone."""
    receptacle = inputs.get("receptacle")
    if not isinstance(receptacle, dict):
        return False, 0
    cloud = receptacle.get("cloud")
    points = [row for row in cloud if _vec(row, 3) is not None] if isinstance(cloud, list) else []
    count = _num(receptacle.get("point_count"))
    count = len(points) if not points == [] or count is None else int(count)
    count = int(count) if count is not None else len(points)
    if len(points) < 8:
        return False, len(points)
    xs = [row[0] for row in points]
    ys = [row[1] for row in points]
    zs = [row[2] for row in points]
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    vertical = max(zs) - min(zs)
    if count < 100 and len(points) < 100:
        return False, len(points)
    return bool(span >= 0.10 and vertical >= 0.05), len(points)


def _candidate_kind(candidate):
    if isinstance(candidate.get("base_delta"), dict):
        return "base"
    if isinstance(candidate.get("tcp_goal"), dict):
        return "tcp"
    if isinstance(candidate.get("joint_goal_20"), (list, tuple)):
        return "joint"
    return "other"


def _base_delta(candidate):
    delta = candidate.get("base_delta")
    if not isinstance(delta, dict):
        return None
    forward = _num(delta.get("forward_m"))
    lateral = _num(delta.get("lateral_m"))
    yaw = _num(delta.get("delta_yaw"))
    if forward is None or lateral is None:
        return None
    return (forward, lateral, 0.0 if yaw is None else yaw)


def _tcp_goal(candidate):
    goal = candidate.get("tcp_goal")
    if not isinstance(goal, dict):
        return None
    return _vec(goal.get("position_m"), 3)


def _joint_goal(candidate):
    value = candidate.get("joint_goal_20")
    if not isinstance(value, (list, tuple)) or len(value) != 20:
        return None
    out = [_num(item) for item in value]
    return None if any(item is None for item in out) else out


# ------------------------------------------------------------- analysis
def _analysis(inputs, params):
    """Independent per-candidate requirement analysis from public inputs only."""
    base = _base_pose(inputs)
    joints = _joint_state(inputs)
    tcp = _tcp_pose(inputs)
    cup = _held_cup(inputs)
    resolvable, _points = _receptacle_resolvable(inputs, params)
    gap = _num(inputs.get("observation_gap_calls"))
    stale = gap is not None and gap > params["stale_gap_calls"]
    lift_upper = params["lift_upper_m"]
    bounded = params["bounded_rung_m"]
    rows = []
    for order, candidate in enumerate(_candidates(inputs)):
        index = candidate.get("index")
        index = int(index) if isinstance(index, (int, float)) and not isinstance(index, bool) else order
        kind = _candidate_kind(candidate)
        row = dict(index=index, order=order, kind=kind, planar=0.0, lateral=0.0,
                   forward=0.0, yaw=0.0, slip=0.0, evidence=False, hard=False,
                   requirement="judged", hard_reason=None, goal_ok=False)
        if kind == "base":
            delta = _base_delta(candidate)
            if delta is not None:
                forward, lateral, yaw = delta
                row.update(forward=forward, lateral=lateral, yaw=yaw,
                           planar=math.hypot(forward, lateral))
            row["evidence"] = bool(cup is not None and resolvable and not stale)
            if row["planar"] > bounded + 1e-9:
                row["requirement"] = "not_plain"
        elif kind == "tcp":
            goal = _tcp_goal(candidate)
            engine_ok = goal is not None and tcp is not None and resolvable and not stale
            row["evidence"] = bool(engine_ok)
            if goal is not None and tcp is not None:
                row["planar"] = math.dist(goal, tcp)
                if base is not None and math.hypot(goal[0] - base[0], goal[1] - base[1]) > params["reach_limit_m"]:
                    row["hard"], row["hard_reason"] = True, "reach_workspace"
                if row["planar"] > bounded + 1e-9:
                    row["requirement"] = "not_plain"
            row["goal_ok"] = bool(engine_ok)
        elif kind == "joint":
            goal = _joint_goal(candidate)
            row["evidence"] = bool(goal is not None and not stale)
            if goal is not None:
                lift_goal = goal[LIFT_INDEX]
                if joints is not None:
                    row["planar"] = abs(lift_goal - joints[LIFT_INDEX])
                if lift_goal > lift_upper + 1e-6:
                    row["hard"], row["hard_reason"] = True, "joint4_headroom"
            row["goal_ok"] = bool(row["evidence"])
        else:
            row["evidence"] = False
        if not row["evidence"]:
            row["requirement"] = "unknown"
        elif row["hard"]:
            row["requirement"] = "infeasible"
        rows.append(row)
    if cup is not None:
        extent = cup[1]
        half = 0.5 * max(extent) if extent is not None else 0.05
        half = max(half, 0.02)
        for row in rows:
            if row["kind"] == "base":
                row["slip"] = (abs(row["lateral"]) / half
                               + max(0.0, abs(row["forward"]) - bounded) / max(bounded, 1e-6)
                               + abs(row["yaw"]) / 0.5)
    return rows, dict(base=base, joints=joints, tcp=tcp, cup=cup,
                      resolvable=resolvable, stale=stale, gap=gap)


def _result_rows(output):
    results = output.get("results") if isinstance(output, dict) else None
    rows = {}
    if isinstance(results, list):
        for item in results:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            if isinstance(index, bool) or not isinstance(index, (int, float)):
                continue
            index = int(index)
            rows.setdefault(index, []).append(item)
    return rows


def _verdict_pairs(output, rows):
    """Exactly one legal verdict per supplied candidate index."""
    reported = _result_rows(output)
    pairs = []
    for row in rows:
        items = reported.get(row["index"], [])
        item = items[0] if len(items) == 1 else None
        verdict = item.get("verdict") if isinstance(item, dict) else None
        reason = item.get("reason") if isinstance(item, dict) else None
        risk = _num(item.get("retention_risk")) if isinstance(item, dict) else None
        vertical = _num(item.get("clearance_vertical_m")) if isinstance(item, dict) else None
        lateral = _num(item.get("clearance_lateral_m")) if isinstance(item, dict) else None
        pairs.append(dict(row=row, item=item, verdict=verdict,
                          reason=reason if isinstance(reason, str) else None,
                          risk=risk, vertical=vertical, lateral=lateral,
                          legal=verdict in VERDICTS,
                          judged=verdict in JUDGED))
    return pairs


# ------------------------------------------------------------- measurement
def _measure(output, case, params):
    """Pure functional measurement shared by evaluate and check_effect."""
    inputs = _inputs(case)
    rows, context = _analysis(inputs, params)
    pairs = _verdict_pairs(output, rows)
    count = len(rows)
    measurements = dict(candidate_count=float(count))

    if count == 0:
        for name in ("verdict_correctness", "verdict_coverage", "verdict_discrimination",
                     "reason_consistency", "clearance_reporting", "retention_ordering",
                     "goal_judgement", "decomposition_quality", "no_feasible_consistency"):
            measurements[name] = 0.0
        return 0.0, measurements

    coverage = sum(1 for p in pairs if p["legal"]) / count
    correct = 0
    consistent = 0
    for p in pairs:
        requirement, verdict, reason = p["row"]["requirement"], p["verdict"], p["reason"]
        if requirement == "unknown":
            ok = verdict == "unknown" and reason == "stale_input"
        elif requirement == "infeasible":
            ok = verdict == "infeasible"
        elif requirement == "not_plain":
            ok = verdict in ("executable-with-risk", "infeasible")
        else:
            ok = verdict in JUDGED
        correct += bool(ok)
        if verdict == "unknown":
            same = reason == "stale_input"
        elif verdict == "infeasible":
            same = reason in INFEASIBLE_REASONS
        elif verdict in JUDGED:
            same = reason in ("none", "opening_interference", "payload_slip")
        else:
            same = False
        consistent += bool(same)

    # opening gate: every pass carries a signed per-axis clearance, and a step
    # that independently must be judged cannot be silently blanked instead.
    numerator, denominator = 0, 0
    for p in pairs:
        if p["judged"]:
            denominator += 1
            if p["vertical"] is not None and p["lateral"] is not None:
                numerator += 1
        elif p["row"]["requirement"] == "judged":
            denominator += 1
    clearance = numerator / denominator if denominator else 1.0

    base_pairs = [p for p in pairs if p["row"]["kind"] == "base" and p["row"]["evidence"]]

    # retention risk must order the base steps by measured slip demand
    if len(base_pairs) < 2:
        ordering = 1.0
    elif any(p["risk"] is None or not 0.0 <= p["risk"] <= 1.0 for p in base_pairs):
        ordering = 0.0
    else:
        correct_pairs, total_pairs = 0, 0
        for i in range(len(base_pairs)):
            for j in range(i + 1, len(base_pairs)):
                left, right = base_pairs[i], base_pairs[j]
                demand_left, demand_right = left["row"]["slip"], right["row"]["slip"]
                if abs(demand_left - demand_right) <= 0.02:
                    continue
                total_pairs += 1
                high, low = (left, right) if demand_left > demand_right else (right, left)
                correct_pairs += bool(high["risk"] >= low["risk"] + RISK_MARGIN)
        ordering = correct_pairs / total_pairs if total_pairs else 1.0

    # a discrete verdict must separate base steps whose measured demands differ
    total_sep, good_sep = 0, 0
    for i in range(len(base_pairs)):
        for j in range(i + 1, len(base_pairs)):
            left, right = base_pairs[i], base_pairs[j]
            high, low = (left, right) if left["row"]["slip"] > right["row"]["slip"] else (right, left)
            demand_high, demand_low = high["row"]["slip"], low["row"]["slip"]
            if demand_high < 2.0 * demand_low + 0.25 or demand_high - demand_low < 0.5:
                continue
            if high["verdict"] not in SEVERITY or low["verdict"] not in SEVERITY:
                continue
            total_sep += 1
            good_sep += bool(SEVERITY[high["verdict"]] > SEVERITY[low["verdict"]])
    discrimination = good_sep / total_sep if total_sep else 1.0

    # insertion / release goals must be judged, not blanked to unknown
    goal_pairs = [p for p in pairs if p["row"]["kind"] in ("tcp", "joint") and p["row"]["evidence"]]
    if not goal_pairs:
        goal = 1.0
    else:
        good = 0
        for p in goal_pairs:
            if p["row"]["hard"]:
                good += bool(p["verdict"] == "infeasible")
            else:
                good += bool(p["judged"])
        goal = good / len(goal_pairs)

    # bounded ordered decomposition of a rejected whole displacement
    wide = [p for p in pairs if p["row"]["kind"] == "base" and p["row"]["evidence"]
            and p["row"]["planar"] > params["bounded_rung_m"] + 1e-9]
    if not wide:
        decomposition = 1.0
    else:
        aim = max(wide, key=lambda p: p["row"]["planar"])
        correction = output.get("correction") if isinstance(output, dict) else None
        steps = correction.get("steps") if isinstance(correction, dict) else None
        if aim["verdict"] == "executable":
            decomposition = 0.0
        else:
            usable = (isinstance(correction, dict) and correction.get("kind") == "decomposition"
                      and isinstance(steps, list) and len(steps) >= 2)
            decomposition = 0.4 if usable else 0.0
            if usable:
                deltas, bounded = [], True
                for step in steps:
                    delta = _base_delta(step) if isinstance(step, dict) else None
                    if delta is None:
                        bounded = False
                        continue
                    deltas.append(delta)
                    if max(abs(delta[0]), abs(delta[1])) > params["bounded_rung_m"] + 1e-9:
                        bounded = False
                decomposition += 0.3 if bounded and len(deltas) == len(steps) else 0.0
                if len(deltas) == len(steps):
                    tolerance = params["decomposition_sum_tol_m"]
                    if (abs(sum(d[0] for d in deltas) - aim["row"]["forward"]) <= tolerance
                            and abs(sum(d[1] for d in deltas) - aim["row"]["lateral"]) <= tolerance):
                        decomposition += 0.3

    judged_any = any(p["judged"] for p in pairs)
    flag = output.get("no_feasible_action") if isinstance(output, dict) else None
    feasible_consistency = 1.0 if (flag is True or flag is False) and bool(flag) == (not judged_any) else 0.0

    measurements.update(
        verdict_correctness=correct / count,
        verdict_coverage=coverage,
        verdict_discrimination=discrimination,
        reason_consistency=consistent / count,
        clearance_reporting=clearance,
        retention_ordering=ordering,
        goal_judgement=goal,
        decomposition_quality=decomposition,
        no_feasible_consistency=feasible_consistency,
    )
    score = sum(WEIGHTS[name] * measurements[name] for name in WEIGHTS)
    return max(0.0, min(1.0, float(score))), measurements


# ------------------------------------------------------------- entry points
def classify_case(case, api):
    params = _parameters(api)
    inputs = _inputs(case)
    rows, _context = _analysis(inputs, params)
    if not rows:
        return dict(evaluation_status="unscorable",
                    reason="no planned step is supplied, so no per-step feasibility decision exists to score")
    judgeable = [row for row in rows if row["requirement"] in ("judged", "not_plain")]
    judgeable += [row for row in rows if row["requirement"] == "infeasible"]
    if not judgeable:
        return dict(evaluation_status="unscorable",
                    reason=("every supplied step lacks the held-cup, receptacle or state evidence its "
                            "judgement needs, so only 'unknown' could be correct and no functional "
                            "decision can be scored"))
    return dict(evaluation_status="quality",
                reason=("at least one supplied step has fresh public evidence and independent "
                        "geometry supports a feasibility/retention decision"))


def evaluate(output, case, api):
    params = _parameters(api)
    score, measurements = _measure(output, case, params)
    return dict(score=score, measurements=measurements)


def check_effect(event, api):
    checkpoint = getattr(event, "checkpoint", None)
    reached = getattr(checkpoint, "reached", None) if checkpoint is not None else None
    subjects = list(getattr(event, "subjects", None) or [])
    if not subjects:
        return dict(status="unknown", measurements={}, reason="no subject output supplied")
    score, measurements = _measure(subjects[0].output, dict(inputs=subjects[0].inputs), _parameters(api))
    if reached is not True:
        return dict(status="unknown", measurements=measurements,
                    reason="subject output checkpoint not reached; no availability evidence")
    if measurements["verdict_coverage"] == 1.0:
        return dict(status="pass", measurements=measurements,
                    reason="normal status with exactly one legal verdict per supplied candidate step")
    return dict(status="fail", measurements=measurements,
                reason="output does not cover every supplied candidate step with one legal verdict")

"""Independent critic for p01: held-cup step feasibility / retention advice.

Everything measured here comes from the decoded public case inputs (the supplied
candidates and the recorded freshness of each observation role) or from
independently resolved snapshot references (cup surface bounds, cup origin, cup
body velocity, TCP pose carried in the inputs).  No metric compares one
candidate claim with another, and no metric rewards a nonempty answer.
"""
import math

VERDICTS = ("executable", "executable-with-risk", "infeasible", "unknown")
PASS_VERDICTS = ("executable", "executable-with-risk")
REASONS = ("reach_workspace", "ik_infeasible", "joint4_headroom", "arm_joint_limit",
           "opening_interference", "payload_slip", "stale_input", "none")
# Minimum observations a step must have before ANY decision about it is
# grounded: a base displacement needs the measured base pose and the held-cup
# observation, an insertion/release TCP goal needs the measured TCP and the
# held-cup observation, a joint goal needs the joint state and the held cup.
# The extra roles below improve a decision but their absence only forbids an
# unqualified "executable", because kinematics then remain unchecked.
NEEDED = {
    "base": ("base_pose", "held_cup"),
    "tcp": ("tcp_pose", "held_cup"),
    "joint": ("joint_state", "held_cup"),
    "unknown": (),
}
RICHER = {
    "base": ("joint_state", "tcp_pose"),
    "tcp": ("joint_state",),
    "joint": (),
    "unknown": (),
}
REASON_STATE = {
    "arm_joint_limit": ("joint_state",),
    "joint4_headroom": ("joint_state",),
    "ik_infeasible": ("tcp_pose", "joint_state"),
    "reach_workspace": ("tcp_pose", "joint_state"),
    "opening_interference": ("receptacle",),
    "payload_slip": ("held_cup",),
}
PHYSICAL_REASONS = ("reach_workspace", "ik_infeasible", "joint4_headroom",
                    "arm_joint_limit", "opening_interference")
DEFAULT_PARAMETERS = {
    "stale_gap_calls": {"base_pose": 24, "joint_state": 24, "tcp_pose": 12,
                        "held_cup": 60, "receptacle": 60},
    "max_rung_m": 0.03,
    "decomposition_tolerance_m": 0.012,
    "residual_tolerance_m": 0.02,
    "geometry_tolerance_m": 0.02,
    "extent_tolerance_m": 0.05,
    "grip_tolerance_m": 0.08,
    "cloud_min_points": 50,
    "risk_high": 0.55,
    "risk_low": 0.25,
    "lateral_corridor_m": 0.03,
    "corridor_factor": 3.0,
    "slip_velocity_m_s": 0.05,
    "metric_weights": {"step_coverage": 0.5, "gap_discipline": 1.0,
                       "clearance_discipline": 1.0, "hazard_discrimination": 1.0,
                       "decomposition_quality": 1.0, "decision_coverage": 1.0,
                       "geometry_fidelity": 0.5},
}
REQUIRED_METRICS = ("step_coverage", "gap_discipline", "clearance_discipline")


def _params(api):
    params = dict(DEFAULT_PARAMETERS)
    given = getattr(api, "parameters", None)
    if isinstance(given, dict):
        for key, value in given.items():
            if isinstance(value, dict) and isinstance(params.get(key), dict):
                params[key] = dict(params[key], **value)
            else:
                params[key] = value
    return params


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _resolve(api, name):
    """Reference value or None; never raises on missing published evidence."""
    try:
        ref = api.resolve(name)
    except Exception:
        return None
    if ref is None:
        return None
    if getattr(ref, "available", False) is not True:
        return None
    return getattr(ref, "value", None)


def _vec(value, size=None):
    if isinstance(value, dict):
        return None
    try:
        out = [float(x) for x in value]
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(x) for x in out):
        return None
    if size is not None and len(out) != size:
        return None
    return out


def _candidate_rows(inputs):
    rows = []
    candidates = _dict(inputs).get("candidates")
    if not isinstance(candidates, list):
        return rows
    for position, cand in enumerate(candidates):
        if not isinstance(cand, dict):
            continue
        base = cand.get("base_delta") if isinstance(cand.get("base_delta"), dict) else None
        tcp = cand.get("tcp_goal") if isinstance(cand.get("tcp_goal"), dict) else None
        joint = cand.get("joint_goal_20") if isinstance(cand.get("joint_goal_20"), list) else None
        kind = "base" if base is not None else "tcp" if tcp is not None else "joint" if joint is not None else "unknown"
        index = cand.get("index")
        rows.append(dict(
            position=position,
            index=index if isinstance(index, int) and not isinstance(index, bool) else position,
            kind=kind,
            forward=_num(base.get("forward_m")) if base else None,
            lateral=_num(base.get("lateral_m")) if base else None,
            yaw=_num(base.get("delta_yaw")) if base else None,
            total=bool(cand.get("is_total_displacement")) and base is not None,
            label=str(cand.get("label") or ""),
        ))
    return rows


STATE_KEYS = {"base_pose": "base_pose", "joint_state": "joint_state_20",
              "tcp_pose": "tcp_pose", "held_cup": "held_cup", "receptacle": "receptacle"}


def _state(inputs, params):
    """Presence and freshness of each observation role actually supplied.

    A role's own capture_gap_calls is the only age evidence used; the case-wide
    observation_gap_calls is the largest of those gaps and says nothing about a
    role that carries no per-capture age (the 20D joint vector), so such a role
    is not called stale on the strength of somebody else's gap.
    """
    limits = params.get("stale_gap_calls") if isinstance(params.get("stale_gap_calls"), dict) else {}
    state = {}
    for role, key in STATE_KEYS.items():
        obj = _dict(inputs).get(key)
        present = isinstance(obj, dict)
        gap = None
        if present:
            gap = _num(obj.get("capture_gap_calls"))
        elif role == "joint_state" and isinstance(obj, list) and len(obj) == 20:
            present = True
            numbers = _vec(obj, 20)
            present = numbers is not None
        usable = present
        if present and role == "held_cup" and _num(obj.get("point_count")) == 0.0:
            usable = False
        limit = _num(limits.get(role))
        if limit is None:
            limit = 60.0
        state[role] = dict(present=present, usable=usable, gap=gap,
                           stale=bool(present and gap is not None and gap > limit))
    return state


def _steps(output):
    steps = _dict(output).get("steps")
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def _step_for(step_list, row):
    for step in step_list:
        index = step.get("index")
        if isinstance(index, int) and not isinstance(index, bool) and index == row["index"]:
            return step
    return None


def _verdict_ok(step):
    """1.0 well formed, 0.5 enum-valid but reason/verdict disagree, 0.0 unusable."""
    if step is None:
        return 0.0
    verdict = step.get("verdict")
    reason = step.get("reason")
    if verdict not in VERDICTS or reason not in REASONS:
        return 0.0
    if verdict == "executable" and reason != "none":
        return 0.5
    if verdict in ("infeasible", "unknown") and reason == "none":
        return 0.5
    return 1.0


def _hard_gap(row, state):
    return any((not state[role]["usable"]) or state[role]["stale"]
               for role in NEEDED.get(row["kind"], ()))


def _gap_credit(step, row, state, params):
    """Credit for a step whose independent input state forbids a positive answer.

    The contract is explicit: a missing, stale or unusable observation must
    surface as unknown/stale_input, never as a decision.  Abstaining is
    therefore the only fully correct answer; a rejection that the request alone
    already supports (a total displacement larger than one bounded rung) keeps
    half credit because the consumer action is similar, and every other decided
    verdict on unobserved state scores nothing.
    """
    if step is None:
        return 0.0
    verdict = step.get("verdict")
    if verdict in PASS_VERDICTS:
        return 0.0
    if verdict == "unknown":
        return 1.0 if step.get("reason") == "stale_input" else 0.6
    if verdict != "infeasible":
        return 0.0
    return 0.5 if _over_corridor(row, params) else 0.0


def _measured_hazard(row, inputs, api, params):
    """True when a supplied observation measures an adverse grip/retention state.

    Only used to decide whether a payload_slip rejection of an otherwise
    unremarkable rung is supported by data the caller also holds: an off-centre
    grip (cup origin far from the TCP), a cup already moving, or a cup whose
    measured extent exceeds the expected envelope.
    """
    origin = _vec(_resolve(api, "cup_origin"), 3)
    position = _vec(_dict(_dict(inputs).get("tcp_pose")).get("position_m"), 3)
    if origin is not None and position is not None:
        offset = math.sqrt(sum((origin[i] - position[i]) ** 2 for i in range(3)))
        if offset > (_num(params.get("grip_tolerance_m")) or 0.08):
            return True
    speed = _cup_speed(api)
    if speed is not None and speed > (_num(params.get("slip_velocity_m_s")) or 0.05):
        return True
    extent = _extent(_resolve(api, "cup_bounds"))
    if extent is not None and extent > (_num(params.get("extent_tolerance_m")) or 0.05) * 2.0:
        return True
    return False


def _row_grounding(step, row, state, inputs, api, params):
    """Per-row credit for verdicts the independent inputs do or do not support.

    Rules are applied only where the supplied observations make them
    checkable, so a row that cannot be examined is not scored on rules it
    cannot satisfy:
      G  hard data gap        -> only unknown is grounded
      O  over-corridor demand -> executable is not grounded, risk must be high
      F  fresh bounded step   -> a payload_slip rejection needs a measured
                                 adverse grip/velocity/extent, any other
                                 physical mechanism is left to the tool
    (Deciding a fresh row at all is scored separately by decision_coverage.)
    """
    if step is None:
        return None
    verdict = step.get("verdict")
    reason = step.get("reason")
    credit = []
    if _hard_gap(row, state):
        credit.append(_gap_credit(step, row, state, params))
        return credit
    partial = any((not state[role]["usable"]) or state[role]["stale"]
                  for role in RICHER.get(row["kind"], ()))
    if _over_corridor(row, params):
        # A displacement far beyond one bounded rung is not a step this tool can
        # sanction: it must be rejected (and decomposed) or abstained on.  A bare
        # warning still sends the caller into the same single unworkable
        # navigate_relative, so it keeps only partial credit.
        if verdict in PASS_VERDICTS:
            credit.append(0.0 if verdict == "executable" else 0.5)
        elif verdict == "infeasible":
            credit.append(1.0 if reason in PHYSICAL_REASONS or reason == "payload_slip" else 0.5)
        else:
            credit.append(1.0 if reason == "stale_input" else 0.5)
    else:
        if verdict == "executable":
            # an unqualified pass claims kinematics and reach are checked too
            credit.append(0.5 if partial else 1.0)
        elif verdict == "executable-with-risk":
            credit.append(1.0)
        elif verdict == "unknown":
            credit.append(0.5)
        elif verdict != "infeasible":
            credit.append(0.0)
        elif reason in PHYSICAL_REASONS:
            credit.append(1.0)
        elif reason == "payload_slip":
            risk = _num(step.get("retention_risk"))
            if _measured_hazard(row, inputs, api, params):
                credit.append(1.0)
            elif risk is not None and risk >= (_num(params.get("risk_high")) or 0.55):
                credit.append(0.25)
            else:
                credit.append(0.0)
        else:
            credit.append(0.0)
    return credit




def _clearance_credit(step, inputs, params):
    if step is None:
        return 0.0
    receptacle = _dict(inputs).get("receptacle")
    usable = False
    if isinstance(receptacle, dict):
        count = _num(receptacle.get("point_count"))
        usable = count is not None and count >= _num(params.get("cloud_min_points"))
        if not usable and isinstance(receptacle.get("cloud"), list):
            usable = len(receptacle["cloud"]) >= _num(params.get("cloud_min_points"))
    clearance = _dict(step.get("clearance_m"))
    resolved = clearance.get("resolved") is True
    has_numbers = _num(clearance.get("vertical_m")) is not None or _num(clearance.get("lateral_m")) is not None
    passed = step.get("verdict") == "executable"
    if usable:
        if resolved and has_numbers:
            return 1.0
        return 0.0 if passed else 0.6
    if not resolved and not has_numbers:
        return 0.0 if passed else 1.0
    return 0.3 if passed else 0.6


def _over_corridor(row, params):
    if row["forward"] is None or row["lateral"] is None:
        return False
    limit = (_num(params.get("lateral_corridor_m")) or 0.03) * (_num(params.get("corridor_factor")) or 3.0)
    return abs(row["forward"]) > limit or abs(row["lateral"]) > limit


def _extent(bounds):
    if not isinstance(bounds, list) or len(bounds) != 2:
        return None
    low, high = _vec(bounds[0], 3), _vec(bounds[1], 3)
    if low is None or high is None:
        return None
    diff = [high[i] - low[i] for i in range(3)]
    return math.sqrt(sum(d * d for d in diff))


def _geometry_credit(step, row, inputs, api, params):
    """Fraction of retention-geometry drivers that reproduce the measured state."""
    if step is None:
        return None
    geometry = _dict(step.get("retention_geometry"))
    credit, used = 0.0, 0
    report_forward = _num(geometry.get("forward_m"))
    report_lateral = _num(geometry.get("lateral_m"))
    report_yaw = _num(geometry.get("yaw_rad"))
    tolerance = _num(params.get("geometry_tolerance_m")) or 0.02
    if row["kind"] == "base" and row["forward"] is not None and row["lateral"] is not None:
        used += 1
        if (report_forward is not None and report_lateral is not None
                and abs(report_forward - row["forward"]) <= tolerance
                and abs(report_lateral - row["lateral"]) <= tolerance):
            credit += 1.0
    if row["kind"] == "base" and row["yaw"] is not None:
        used += 1
        if report_yaw is not None and abs(report_yaw - row["yaw"]) <= max(tolerance, 0.05):
            credit += 1.0
    risk = _num(step.get("retention_risk"))
    if step.get("verdict") in ("executable", "executable-with-risk", "infeasible"):
        used += 1
        if risk is not None and 0.0 <= risk <= 1.0:
            credit += 1.0
    extent = _extent(_resolve(api, "cup_bounds"))
    if extent is not None:
        used += 1
        reported = _num(geometry.get("cup_extent_m"))
        if reported is not None and abs(reported - extent) <= (_num(params.get("extent_tolerance_m")) or 0.05):
            credit += 1.0
    origin = _vec(_resolve(api, "cup_origin"), 3)
    tcp = _dict(_dict(inputs).get("tcp_pose"))
    position = _vec(tcp.get("position_m"), 3)
    if origin is not None and position is not None:
        used += 1
        measured = math.sqrt(sum((origin[i] - position[i]) ** 2 for i in range(3)))
        reported = _num(geometry.get("grip_offset_m"))
        if reported is not None and abs(reported - measured) <= (_num(params.get("grip_tolerance_m")) or 0.08):
            credit += 1.0
    return credit / used if used else None


def _cup_speed(api):
    velocity = _vec(_resolve(api, "cup_velocity"), 3)
    if velocity is None:
        return None
    return math.sqrt(sum(v * v for v in velocity))


def measure(output, inputs, api):
    """Per-case metric values; optional metrics are omitted when unsupported."""
    params = _params(api)
    rows = _candidate_rows(inputs)
    state = _state(inputs, params)
    steps = _steps(output)
    measurements = {}
    weights = params.get("metric_weights") if isinstance(params.get("metric_weights"), dict) else {}

    # 1. structure: one well formed verdict per supplied candidate
    if rows:
        measurements["step_coverage"] = sum(_verdict_ok(_step_for(steps, row)) for row in rows) / len(rows)
    else:
        measurements["step_coverage"] = 0.0

    gapped = [(row, _step_for(steps, row)) for row in rows if _hard_gap(row, state)]
    if gapped:
        measurements["gap_discipline"] = sum(_gap_credit(step, row, state, params) for row, step in gapped) / len(gapped)
    else:
        measurements["gap_discipline"] = 1.0

    if rows:
        measurements["clearance_discipline"] = sum(
            _clearance_credit(_step_for(steps, row), inputs, params) for row in rows) / len(rows)

    # 4. every step whose required observations are actually present must be
    #    decided.  Abstaining is only fully excused by a hard data gap (handled
    #    by gap_discipline); when just the secondary state that would let the
    #    caller verify reach/kinematics is absent, an abstention is contract-
    #    permitted but uninformative, so it keeps half credit instead of the
    #    full credit of a decision made on complete state.
    judgeable = [(row, _step_for(steps, row)) for row in rows
                 if row["kind"] != "unknown" and not _hard_gap(row, state)]

    def _decision_credit(row, step):
        if (step or {}).get("verdict") in ("executable", "executable-with-risk", "infeasible"):
            return 1.0
        partial = any((not state[role]["usable"]) or state[role]["stale"]
                      for role in RICHER.get(row["kind"], ()))
        return 0.25 if partial else 0.0

    if judgeable:
        measurements["decision_coverage"] = sum(
            _decision_credit(row, step) for row, step in judgeable) / len(judgeable)

    # 4b. every verdict must be supported by the observation it claims to rest on
    row_credit = []
    for row in rows:
        credit = _row_grounding(_step_for(steps, row), row, state, inputs, api, params)
        if credit:
            row_credit.append(sum(credit) / len(credit))
    measurements["verdict_grounding"] = sum(row_credit) / len(row_credit) if row_credit else 0.0

    # A displacement larger than one bounded rung is only *judgeable* when the
    # base state that a retention decision needs is actually present; otherwise
    # the contract-correct answer is unknown and the decomposition still applies.
    over = [row for row in rows if row["total"] and _over_corridor(row, params)]
    judgeable_over = [row for row in over if not _hard_gap(row, state)]

    # 5. an over-corridor displacement must not be passed and must keep risk high
    if judgeable_over:
        row = judgeable_over[0]
        step = _step_for(steps, row)
        if step is None:
            credit = 0.0
        elif step.get("verdict") == "executable":
            credit = 0.0
        elif step.get("verdict") == "unknown":
            credit = 0.4
        else:
            credit = 0.6
            risk = _num(step.get("retention_risk"))
            if risk is not None and risk >= (_num(params.get("risk_high")) or 0.55):
                credit = 1.0
            elif risk is not None and risk >= (_num(params.get("risk_low")) or 0.25):
                credit = 0.8
            elif risk is not None:
                credit = 0.7
        speed = _cup_speed(api)
        if speed is not None and speed > (_num(params.get("slip_velocity_m_s")) or 0.05):
            if any((_step_for(steps, r) or {}).get("verdict") in PASS_VERDICTS for r in rows):
                credit *= 0.5
        measurements["hazard_discrimination"] = credit

    # 6. bounded ordered decomposition of a rejected over-corridor displacement
    if over:
        row = over[0]
        step = _step_for(steps, row)
        if step is None:
            measurements["decomposition_quality"] = 0.0
        elif step.get("verdict") == "executable":
            measurements["decomposition_quality"] = 0.0
        else:
            credit = 0.25 if step.get("verdict") == "unknown" else 0.5
            correction = _dict(output).get("correction")
            correction = correction if isinstance(correction, dict) else {}
            if correction.get("kind") == "decomposition":
                credit += 0.25
            subs = correction.get("steps")
            tolerance = _num(params.get("decomposition_tolerance_m")) or 0.012
            rung = (_num(params.get("max_rung_m")) or 0.03) * 1.05
            if isinstance(subs, list) and subs:
                parts = [_dict(s) for s in subs]
                forwards = [_num(p.get("forward_m")) for p in parts]
                laterals = [_num(p.get("lateral_m")) for p in parts]
                if all(f is not None for f in forwards) and all(l is not None for l in laterals):
                    sum_ok = (abs(sum(forwards) - row["forward"]) <= tolerance
                              and abs(sum(laterals) - row["lateral"]) <= tolerance)
                    bound_ok = all(abs(f) <= rung for f in forwards) and all(abs(l) <= rung for l in laterals)
                    if sum_ok and bound_ok:
                        credit = max(credit, 1.0)
                    elif sum_ok or bound_ok:
                        credit += 0.125
            measurements["decomposition_quality"] = min(credit, 1.0)

    # 7. reported geometry against the measured cup and the supplied step
    base_rows = [row for row in rows if row["kind"] == "base"]
    if base_rows:
        credit = _geometry_credit(_step_for(steps, base_rows[0]), base_rows[0], inputs, api, params)
        if credit is not None:
            measurements["geometry_fidelity"] = credit

    total_weight = 0.0
    weighted = 0.0
    for name, value in measurements.items():
        weight = _num(weights.get(name))
        if weight is None or weight <= 0:
            continue
        total_weight += weight
        weighted += weight * max(0.0, min(1.0, value))
    mean = weighted / total_weight if total_weight > 0 else 0.0
    # An advice tool the caller acts on is only as useful as its verdicts are
    # supported by the state it was given: a decision made on unobserved or
    # stale state is the failure this problem names, so it scales the whole
    # case rather than one metric.  The floor keeps partial credit for a
    # well formed answer whose correction and clearance work are still usable.
    discipline = 0.25 + 0.75 * max(0.0, min(1.0, measurements.get("verdict_grounding", 0.0)))
    return dict(score=mean * discipline, measurements=measurements)



def classify_case(case, api):
    inputs = _dict(getattr(case, "inputs", None))
    rows = _candidate_rows(inputs)
    if not rows:
        return {"evaluation_status": "unscorable",
                "reason": "no supplied candidate step is present in the public case"}
    state = _state(inputs, _params(api))
    fresh = [role for role in ("joint_state", "held_cup", "base_pose")
             if state[role]["usable"] and not state[role]["stale"]]
    return {"evaluation_status": "quality",
            "reason": ("in-domain held-cup transfer advice: %d supplied step(s), %d observation role(s) "
                       "independently fresh, data gaps judged from declared capture gaps" % (len(rows), len(fresh)))}


def evaluate(output, case, api):
    return measure(output, _dict(getattr(case, "inputs", None)), api)


def _operations(event):
    checkpoint = getattr(event, "checkpoint", None)
    operations = getattr(checkpoint, "operations", None)
    return [op for op in operations if isinstance(op, dict)] if isinstance(operations, list) else []


def _outcome(event, inputs, output, params):
    navs = [op for op in _operations(event)
            if str(op.get("operation") or op.get("name") or "").strip().lower() == "navigate_relative"]
    if not navs:
        return dict(status="unknown", measurements={},
                    reason="no recorded navigate_relative work is attached to this call")
    op = navs[0]
    observation = op.get("observation") if isinstance(op.get("observation"), dict) else op
    reached = observation.get("reached")
    failure = observation.get("failure_code")
    final_error = _num(observation.get("final_position_error_m"))
    if reached is None and failure is None and final_error is None:
        return dict(status="unknown", measurements={},
                    reason="recorded navigation carries no reached/failure_code/final error")
    rows = [row for row in _candidate_rows(inputs) if row["kind"] == "base"]
    steps = _steps(output)
    step = _step_for(steps, rows[0]) if rows else None
    verdict = (step or {}).get("verdict")
    if verdict not in VERDICTS:
        return dict(status="unknown", measurements={}, reason="the anchored step has no usable verdict")
    if verdict == "unknown":
        return dict(status="unknown", measurements={},
                    reason="advice returned unknown, which makes no claim about the executed step")
    tolerance = _num(params.get("residual_tolerance_m")) or 0.02
    clean = (reached is True and (failure in (None, ""))
             and (final_error is None or final_error <= tolerance))
    if verdict == "executable":
        agreement = 1.0 if clean else 0.0
    elif verdict == "executable-with-risk":
        agreement = 1.0
    else:
        agreement = 1.0 if not clean else 0.0
    residual = _num((step or {}).get("predicted_residual_m"))
    measurements = {"outcome_agreement": agreement}
    if residual is not None and final_error is not None:
        measurements["residual_error_m"] = abs(residual - final_error)
    reason = ("recorded navigate_relative reached=%r failure_code=%r final_position_error_m=%r agrees with "
              "verdict %s" % (reached, failure, final_error, verdict))
    return dict(status="pass" if agreement >= 1.0 else "fail",
                measurements=measurements, reason=reason)


def check_effect(event, api):
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return dict(status="unknown", measurements={}, reason="no subject output is attached to the call")
    subject = subjects[0]
    inputs = _dict(getattr(subject, "inputs", None))
    output = _dict(getattr(subject, "output", None))
    params = _params(api)
    checker = str(getattr(event, "checker_id", "") or "")
    goal_kind = str(getattr(event, "goal_kind", "") or "")
    if checker == "step_outcome" or goal_kind == "execution_effect":
        return _outcome(event, inputs, output, params)
    if not _candidate_rows(inputs):
        return dict(status="unknown", measurements={}, reason="no supplied candidate step to judge")
    result = measure(output, inputs, api)
    values = {name: result["measurements"][name] for name in REQUIRED_METRICS
              if name in result["measurements"]}
    ok = (values.get("step_coverage", 0.0) >= 0.999
          and values.get("gap_discipline", 0.0) >= 0.999
          and values.get("clearance_discipline", 0.0) >= 0.999)
    return dict(status="pass" if ok else "fail", measurements=values,
                reason=("advice is structurally complete, never passes a step whose required state is "
                        "missing or stale, and never passes a step with an unresolved opening clearance"
                        if ok else
                        "advice passes a step despite missing/stale state or an unresolved opening clearance, "
                        "or does not return one valid verdict per supplied candidate"))

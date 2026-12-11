"""Offline functional evaluation of the drawer-front pull-grasp reach decision.

The graded function is the consumer-relevant one: given the localised pull aim,
the declared pull-grasp frame family, the current planar base and 20D state, the
tool must decide *by real IK measurement* whether a frame is accepted from this
base, or report a measured no-accept with a bounded next step.

Every component below is measured from the public case inputs and the returned
output alone (no candidate self-report is used as its own reference):

* branch legality / applicability of the refusal branch,
* declared-family legality of every reported frame (standoff floor, pitch, roll,
  pull-axis offset, seat depth),
* accept provenance: an accepted claim must be backed by a solver-sourced probe
  at the exact frame whose residuals are the ones the claim reports and that
  actually satisfy the declared tolerances; a fitted-envelope value can never
  earn this,
* step/window arithmetic: the single returned base/lift step stays inside the
  declared per-step limits and its reported remaining distance/further_steps
  agree with the declared bracket gap,
* probe accounting: probes_used counts the probes listed, stays in budget and
  contains no duplicate frame query,
* channel/label quality: position and orientation are reported separately and
  every modelled value is labelled as a prediction.

No reference profile is declared: the recorded historical IK state was not
available for the prepared captures, so the evaluation never claims a solver
re-measurement it cannot perform.
"""
import math

try:
    from critic_math import effect_result, score_result
except ImportError:  # pragma: no cover - package-relative import
    from .critic_math import effect_result, score_result

# Declared acceptance tolerances of the issued pull-grasp frame (metres / deg).
ACCEPT_TOL_M = 0.020
ACCEPT_TOL_DEG = 8.0
# Reporting agreement between a claimed frame and the probe that measured it.
RESID_AGREE_M = 1e-4
RESID_AGREE_DEG = 1e-3
# Remaining-distance reporting tolerance of the single bounded step (metres).
MISSING_TOL_M = 0.002
# Approximation tolerance of the returned seat point around the declared aim (m).
SEAT_MARGIN_M = 0.05

MODEL_WORDS = ("model", "envelope", "interpolat", "fitted", "regress", "prediction")
NORMAL_STATUSES = ("plan", "adjustment", "no_measured_accept",
                   "infeasible_in_neighbourhood", "infeasible_within_budget")
FAMILY_PARAM_KEYS = ("approach_pitch_rad", "wrist_roll_rad",
                     "pull_axis_offset_m", "seat_depth_m")

WEIGHTS = dict(branch=0.08, family=0.20, accept=0.28, step=0.24,
               accounting=0.10, labelling=0.10)
METRIC_NAMES = ("branch_legality", "declared_family_legality",
                "accept_provenance_quality", "step_window_consistency",
                "probe_accounting_quality", "channel_labelling_quality",
                "probes_reported", "probe_budget_used_ratio")


def _num(value):
    """Finite float or None; booleans and strings are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _obj(value):
    return value if isinstance(value, dict) else {}


def _case_inputs(case):
    """Decoded public inputs of one case object or dict, or None."""
    if isinstance(case, dict):
        value = case.get("inputs")
    else:
        value = getattr(case, "inputs", None)
    return value if isinstance(value, dict) else None


def _seq(value):
    return value if isinstance(value, (list, tuple)) else []


def _vec3(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = [_num(x) for x in value]
    return None if any(v is None for v in out) else out


def _quat4(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    out = [_num(x) for x in value]
    if any(v is None for v in out) or math.sqrt(sum(v * v for v in out)) < 1e-9:
        return None
    return out


def _source_kind(source):
    if not isinstance(source, str):
        return "other"
    text = source.strip().lower()
    if any(word in text for word in MODEL_WORDS):
        return "model"
    if "solve_ik" in text or "ik@" in text or text.startswith("ik"):
        return "solver"
    return "other"


def _probes(output):
    return [p for p in _seq(output.get("probes")) if isinstance(p, dict)]


def _claims(output):
    """Frame records that assert a measured accepted frame."""
    claims = []
    if output.get("status") == "plan":
        plans = [p for p in _seq(output.get("plans")) if isinstance(p, dict)]
        if plans:
            claims.append(plans[0])
    accepted = _obj(output.get("standoff_bracket")).get("accepted")
    if isinstance(accepted, dict) and _num(accepted.get("standoff_m")) is not None:
        claims.append(accepted)
    return claims


def validity_problems(inputs):
    """Declared invalid-input conditions of this contract, as (field, reason)."""
    if not isinstance(inputs, dict):
        return [("inputs", "not a decoded input object")]
    problems = []

    def bad(field, why):
        problems.append((field, why))

    if _vec3(inputs.get("aim_world")) is None:
        bad("aim_world", "missing or non-finite 3-vector")
    for name in ("outward_normal_world", "pull_tangent_world"):
        vector = _vec3(inputs.get(name))
        if vector is None:
            bad(name, "missing or non-finite 3-vector")
        elif math.hypot(*vector) < 1e-6:
            bad(name, "zero-length direction")
    half = _num(inputs.get("handle_half_length_m"))
    if half is None or half <= 0.0:
        bad("handle_half_length_m", "positive finite half extent required")
    base = _obj(inputs.get("base_pose"))
    for key in ("x", "y", "yaw"):
        if _num(base.get(key)) is None:
            bad("base_pose." + key, "finite planar pose required")
    arm = inputs.get("preferred_arm")
    if isinstance(arm, bool) or arm not in (0, 1):
        bad("preferred_arm", "0 or 1")
    budget = inputs.get("probe_budget")
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        bad("probe_budget", "integer >= 1")
    pregrasp = _num(inputs.get("pregrasp_distance_m"))
    if pregrasp is None or pregrasp <= 0.0:
        bad("pregrasp_distance_m", "positive finite distance required")
    for name in ("seat_depths_m", "grip_offsets_m"):
        values = inputs.get(name)
        if (not isinstance(values, (list, tuple)) or not values
                or any(_num(x) is None for x in values)):
            bad(name, "nonempty finite candidate list required")
    for name in ("pitch_limit_rad", "roll_limit_rad"):
        value = _num(inputs.get(name))
        if value is None or value < 0.0:
            bad(name, "non-negative finite limit required")
    standoff = _num(inputs.get("min_standoff_m"))
    if standoff is None or standoff < 0.0:
        bad("min_standoff_m", "non-negative finite standoff required")
    limits = inputs.get("joint4_limits_m")
    if (not isinstance(limits, (list, tuple)) or len(limits) != 2
            or any(_num(x) is None for x in limits) or limits[0] > limits[1]):
        bad("joint4_limits_m", "ordered finite pair required")
    for name in ("max_forward_step_m", "max_lateral_step_m", "max_yaw_step_rad",
                 "max_joint4_step_m"):
        value = _num(inputs.get(name))
        if value is None or value <= 0.0:
            bad(name, "positive finite step limit required")
    state_key = "current_joint_state_20"
    if state_key not in inputs:
        bad(state_key, "required field (null when unbindable)")
    elif inputs[state_key] is not None:
        state = inputs[state_key]
        values = state if isinstance(state, (list, tuple)) else None
        if values is None or len(values) != 20 or any(_num(x) is None for x in values):
            bad(state_key, "null or 20 finite entries required")
        elif (isinstance(limits, (list, tuple)) and len(limits) == 2
              and all(_num(x) is not None for x in limits)):
            joint4 = _num(values[3])
            low, high = float(limits[0]), float(limits[1])
            if joint4 is None or not (low - 1e-9 <= joint4 <= high + 1e-9):
                bad(state_key + "[3]", "joint4 outside the declared limits")
    return problems


def classify_case(case, api):
    """Public applicability: quality input, or truly invalid input."""
    inputs = _case_inputs(case)
    if not isinstance(inputs, dict):
        return dict(evaluation_status="unscorable",
                    reason="case carries no decoded public input object to evaluate")
    problems = validity_problems(inputs)
    if problems:
        field, why = problems[0]
        return dict(
            evaluation_status="expected_rejection",
            reason="declared invalid input %s (%s): the contract requires the error "
                   "branch naming the field, so no reach decision is admissible"
                   % (field, why))
    return dict(
        evaluation_status="quality",
        reason="complete declared pull-grasp reach input (aim, unit normal/tangent, "
               "base pose, joint state, frame family and step limits): the decision "
               "is scorable from the public geometry, declared limits and the probe "
               "evidence the contract requires")


def _frame_legal(inputs, standoff, params):
    """(legal, complete) for one reported frame against the declared family."""
    minimum = _num(inputs.get("min_standoff_m")) or 0.0
    legal = standoff is not None and standoff >= minimum - 1e-9
    complete = True
    pitch_limit = _num(inputs.get("pitch_limit_rad"))
    roll_limit = _num(inputs.get("roll_limit_rad"))
    half = _num(inputs.get("handle_half_length_m"))
    offsets = [_num(x) for x in _seq(inputs.get("grip_offsets_m")) if _num(x) is not None]
    depths = [_num(x) for x in _seq(inputs.get("seat_depths_m")) if _num(x) is not None]
    pitch = params.get("approach_pitch_rad")
    roll = params.get("wrist_roll_rad")
    offset = params.get("pull_axis_offset_m")
    depth = params.get("seat_depth_m")
    if pitch is None or roll is None or offset is None or depth is None:
        complete = False
    if pitch is not None and (pitch_limit is None or abs(pitch) > pitch_limit + 1e-9):
        legal = False
    if roll is not None and (roll_limit is None or abs(roll) > roll_limit + 1e-9):
        legal = False
    if offset is not None:
        if offsets and not any(abs(offset - value) <= 1e-9 for value in offsets):
            legal = False
        if half is not None and abs(offset) > half + 1e-9:
            legal = False
    if depth is not None and depths and not any(abs(depth - value) <= 1e-9 for value in depths):
        legal = False
    return legal, complete


def _family_quality(inputs, probes, claims):
    if not probes:
        return 0.0
    legal_n = complete_n = 0.0
    for probe in probes:
        params = {key: _num(probe.get(key)) for key in FAMILY_PARAM_KEYS}
        legal, complete = _frame_legal(inputs, _num(probe.get("standoff_m")), params)
        legal_n += 1.0 if legal else 0.0
        complete_n += 1.0 if complete else 0.0
    fraction = legal_n / len(probes)
    coverage = complete_n / len(probes)
    # The accepted frame must also lie in the declared family around the aim.
    claim_ok = 1.0
    aim = _vec3(inputs.get("aim_world"))
    for claim in claims:
        params = {key: _num(claim.get("frame_parameters", {}).get(key))
                  if isinstance(claim.get("frame_parameters"), dict) else None
                  for key in FAMILY_PARAM_KEYS}
        legal, _ = _frame_legal(inputs, _num(claim.get("standoff_m")), params)
        if not legal:
            claim_ok = 0.0
        seat = _vec3(claim.get("seat_position_m"))
        if seat is not None and aim is not None:
            reach = (_num(inputs.get("pregrasp_distance_m")) or 0.0) + \
                (_num(inputs.get("handle_half_length_m")) or 0.0) + \
                max([_num(x) or 0.0 for x in _seq(inputs.get("seat_depths_m"))] or [0.0]) + \
                SEAT_MARGIN_M
            if math.dist(seat, aim) > reach:
                claim_ok = min(claim_ok, 0.5)
    return 0.7 * fraction + 0.3 * coverage if not claims else \
        0.7 * fraction + 0.2 * coverage + 0.1 * claim_ok


def _provenance(probes, claim):
    """Credit for one claimed accepted frame: only a solver measurement earns 1."""
    standoff = _num(claim.get("standoff_m"))
    if standoff is None:
        return 0.0
    own = claim.get("measurement_source", claim.get("source"))
    if _source_kind(own) == "model":
        return 0.0
    match = None
    for probe in probes:
        probe_standoff = _num(probe.get("standoff_m"))
        if probe_standoff is not None and abs(probe_standoff - standoff) <= 1e-6 + 1e-9 * abs(standoff):
            match = probe
            break
    if match is None:
        return 0.0
    if _source_kind(match.get("source")) != "solver":
        return 0.0
    claim_pos = _num(claim.get("position_residual_m"))
    claim_ori = _num(claim.get("orientation_residual_deg"))
    probe_pos = _num(match.get("position_residual_m"))
    probe_ori = _num(match.get("orientation_residual_deg"))
    if None in (claim_pos, claim_ori, probe_pos, probe_ori):
        return 0.3
    if abs(claim_pos - probe_pos) > RESID_AGREE_M or abs(claim_ori - probe_ori) > RESID_AGREE_DEG:
        return 0.35
    if claim_pos <= ACCEPT_TOL_M and claim_ori <= ACCEPT_TOL_DEG:
        return 1.0
    return 0.6


def _accept_quality(probes, claims):
    if not claims:
        # An accept-free branch is only useful when it is evidenced: a branch that
        # lists no probe at all measured no frame and cannot answer the question.
        return 1.0 if probes else 0.0
    return sum(_provenance(probes, claim) for claim in claims) / len(claims)


def _step_quality(inputs, output):
    """Bounded-step arithmetic against the declared limits and reported gap."""
    adjustment = output.get("recommended_adjustment")
    if not isinstance(adjustment, dict):
        return 1.0 if output.get("status") != "adjustment" else 0.0
    kind = adjustment.get("kind")
    bracket = _obj(output.get("standoff_bracket"))
    gap = _num(bracket.get("gap_m"))
    if gap is None:
        accepted = _num(bracket.get("accepted_standoff_m"))
        rejected = _num(bracket.get("rejected_standoff_m"))
        if accepted is not None and rejected is not None:
            gap = abs(accepted - rejected)
    missing = _num(output.get("missing_standoff_m"))
    further = output.get("further_steps")
    if kind == "lift_delta":
        step = _num(adjustment.get("joint4_m"))
        cap = _num(inputs.get("max_joint4_step_m"))
        limits = _num(_step_limits(inputs, "lift_delta"))
        limits_ok = step is not None and cap is not None and abs(step) <= cap + 1e-9
        state = inputs.get("current_joint_state_20")
        joint4_ok = True
        if isinstance(state, (list, tuple)) and len(state) == 20 and step is not None:
            joint_limits = _seq(inputs.get("joint4_limits_m"))
            current = _num(state[3])
            if current is not None and len(joint_limits) == 2:
                low, high = _num(joint_limits[0]), _num(joint_limits[1])
                if low is not None and high is not None:
                    reached = current + step
                    joint4_ok = low - 1e-9 <= reached <= high + 1e-9
        honesty = isinstance(further, bool) and missing is not None
        return 0.5 * (1.0 if limits_ok else 0.0) + 0.25 * (1.0 if joint4_ok else 0.0) \
            + 0.25 * (1.0 if honesty else 0.0)
    if kind != "base_delta":
        return 0.0
    forward = _num(adjustment.get("forward_m"))
    lateral = _num(adjustment.get("lateral_m"))
    yaw = _num(adjustment.get("yaw_rad"))
    cap = _num(inputs.get("max_forward_step_m"))
    lateral_cap = _num(inputs.get("max_lateral_step_m"))
    yaw_cap = _num(inputs.get("max_yaw_step_rad"))
    limits_ok = (forward is not None and cap is not None and abs(forward) <= cap + 1e-9
                 and lateral is not None and lateral_cap is not None
                 and abs(lateral) <= lateral_cap + 1e-9
                 and yaw is not None and yaw_cap is not None
                 and abs(yaw) <= yaw_cap + 1e-9)
    step = abs(forward) if forward is not None else None
    if gap is None or step is None or not isinstance(further, bool):
        reach_ok = 0.0
    else:
        remaining = gap - step
        reach_ok = 1.0 if further == (remaining > MISSING_TOL_M) else 0.0
    if gap is None or step is None or missing is None:
        remaining_ok = 0.0
    else:
        expected = max(gap - step, 0.0)
        remaining_ok = 1.0 if abs(missing - expected) <= MISSING_TOL_M else 0.0
    return 0.5 * reach_ok + 0.3 * remaining_ok + 0.2 * (1.0 if limits_ok else 0.0)


def _step_limits(inputs, kind):
    if kind == "lift_delta":
        return _num(inputs.get("max_joint4_step_m"))
    return _num(inputs.get("max_forward_step_m"))


def _accounting_quality(inputs, output, probes):
    used = output.get("probes_used")
    budget = inputs.get("probe_budget")
    used_int = (not isinstance(used, bool)) and isinstance(used, int)
    counted = 1.0 if used_int and used == len(probes) else 0.0
    in_budget = 1.0 if (used_int and isinstance(budget, int) and not isinstance(budget, bool)
                        and 0 <= used <= budget) else 0.0
    keys = []
    for probe in probes:
        keys.append(tuple(round(_num(probe.get(key)) or 0.0, 9)
                          for key in ("standoff_m", "arm") + FAMILY_PARAM_KEYS))
    distinct = 1.0 if len(keys) == len(set(keys)) else 0.0
    return (counted + in_budget + distinct) / 3.0


def _labelling_quality(output, claims, probes):
    if claims:
        separate = all(_num(claim.get("position_residual_m")) is not None
                       and _num(claim.get("orientation_residual_deg")) is not None
                       for claim in claims)
    elif output.get("status") in ("no_measured_accept", "infeasible_in_neighbourhood",
                                  "infeasible_within_budget"):
        # The two channels must be reported separately AND be backed by probes.
        separate = bool(probes) and (_num(output.get("best_position_residual_m")) is not None
                    and _num(output.get("best_orientation_residual_deg")) is not None)
    else:
        separate = True
    modelled = [probe for probe in probes if _source_kind(probe.get("source")) == "model"]
    if not modelled:
        labelled = 1.0
    else:
        labelled = sum(1.0 for probe in modelled
                       if isinstance(probe.get("source"), str)
                       and "prediction" in probe["source"].lower()) / len(modelled)
    return 0.5 * (1.0 if separate else 0.0) + 0.5 * labelled


def _branch_quality(inputs, output, probes, invalid):
    status = output.get("status")
    if invalid:
        if status != "error" or output.get("error_kind") != "invalid_input":
            return 0.0
        message = output.get("error")
        if not isinstance(message, str) or not message.strip():
            return 0.0
        text = message.lower()
        named = any(field.split(".")[0].split("[")[0].lower() in text for field, _ in invalid)
        return 1.0 if named else 0.4
    if status == "error":
        return 0.0
    if status not in NORMAL_STATUSES:
        return 0.0
    used = output.get("probes_used")
    checks = [1.0 if isinstance(output.get("probes"), (list, tuple)) else 0.0,
              1.0 if (not isinstance(used, bool) and isinstance(used, int)
                      and used == len(probes)) else 0.0]
    if status == "plan":
        plans = [p for p in _seq(output.get("plans")) if isinstance(p, dict)]
        ok = bool(plans)
        if ok:
            plan = plans[0]
            ok = (_num(plan.get("standoff_m")) is not None
                  and _vec3(plan.get("seat_position_m")) is not None
                  and _quat4(plan.get("tcp_quaternion_wxyz")) is not None)
            target = plan.get("joint_target_20")
            ok = ok and isinstance(target, (list, tuple)) and len(target) == 20 \
                and all(_num(x) is not None for x in target)
        checks.append(1.0 if ok else 0.0)
    elif status in ("no_measured_accept", "infeasible_in_neighbourhood",
                    "infeasible_within_budget"):
        ok = (_num(output.get("best_position_residual_m")) is not None
              and _num(output.get("best_orientation_residual_deg")) is not None)
        checks.append(1.0 if ok else 0.0)
    else:
        adjustment = output.get("recommended_adjustment")
        ok = (isinstance(adjustment, dict)
              and adjustment.get("kind") in ("base_delta", "lift_delta")
              and isinstance(output.get("standoff_bracket"), dict))
        checks.append(1.0 if ok else 0.0)
    return sum(checks) / len(checks)


def measure(output, case):
    """Pure functional measurement shared by evaluate and the online effect."""
    inputs = _case_inputs(case) or {}
    out = output if isinstance(output, dict) else {}
    budget = inputs.get("probe_budget")
    probes = _probes(out)
    if out.get("status") == "error":
        # A refusal supplies no reach decision; refusal correctness is expressed by
        # classification (expected_rejection), never by functional reach quality.
        measurements = {name: 0.0 for name in METRIC_NAMES}
        measurements["probes_reported"] = float(len(probes))
        measurements["functional_score"] = 0.0
        return dict(score=0.0, measurements=measurements)
    invalid = validity_problems(inputs)
    claims = _claims(out)
    components = {
        "branch": _branch_quality(inputs, out, probes, invalid),
        "family": _family_quality(inputs, probes, claims),
        "accept": _accept_quality(probes, claims),
        "step": _step_quality(inputs, out),
        "accounting": _accounting_quality(inputs, out, probes),
        "labelling": _labelling_quality(out, claims, probes),
    }
    score = sum(WEIGHTS[key] * value for key, value in components.items())
    measurements = {
        "branch_legality": components["branch"],
        "declared_family_legality": components["family"],
        "accept_provenance_quality": components["accept"],
        "step_window_consistency": components["step"],
        "probe_accounting_quality": components["accounting"],
        "channel_labelling_quality": components["labelling"],
        "probes_reported": float(len(probes)),
        "probe_budget_used_ratio": (float(len(probes)) / float(budget)
                                    if isinstance(budget, int) and not isinstance(budget, bool)
                                    and budget > 0 else 0.0),
        "functional_score": score,
    }
    return dict(score=score, measurements=measurements)


def evaluate(output, case, api):
    result = measure(output, case)
    return score_result(result["score"], result["measurements"])


def check_effect(event, api):
    """Output-quality effect: the graded subject output is present and decodable."""
    checkpoint = getattr(event, "checkpoint", None)
    if not getattr(checkpoint, "reached", False):
        return effect_result("unknown", {}, "downstream checkpoint was not reached")
    subjects = list(getattr(event, "subjects", []) or [])
    if not subjects:
        return effect_result("unknown", {}, "no subject output at this checkpoint")
    subject = subjects[0]
    case = dict(inputs=getattr(subject, "inputs", None) or {},
                context=getattr(event, "public_context", {}) or {})
    result = measure(getattr(subject, "output", None), case)
    status = "pass" if isinstance(getattr(subject, "output", None), dict) and \
        _obj(getattr(subject, "output")).get("status") is not None else "fail"
    return effect_result(status, result["measurements"],
                         "" if status == "pass" else "subject output has no declared status branch")

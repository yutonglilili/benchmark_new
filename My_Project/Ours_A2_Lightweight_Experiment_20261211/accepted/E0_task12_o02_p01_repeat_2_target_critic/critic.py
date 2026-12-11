"""Independent reference and score for the revised pinch / articulated-motion estimator.

Everything in this module is recomputed from the public window inputs alone:

* the per-pad response is decoded from the two per-finger apertures with the
  published mechanical limits (0.0 rad closed, about 0.044 rad open);
* the engagement decision follows the recorded command (a latched close/pull is
  still attributable when it lands on, inside or just before the short window)
  and the decoded end state of each pad;
* the commanded hand displacement is |commanded target - measured TCP at window
  start|, and the achieved displacement / ratio are measurable only when two
  *distinct ordered* TCP samples exist - one sample can never measure travel;
* the articulated quantities are checked for the discipline the consumer needs
  (a measured value with an uncertainty, or a named unavailability) rather than
  for one particular hinge convention, because that convention is open.

No candidate claim is ever used as evidence for another claim, and no seed,
outcome or execution identity enters the reference.
"""

import math

# Published mechanical limits of the Lift2 finger joints (metres/radians of the
# issued 20-D state) and the tolerances of this critic.  critic.json repeats them
# under "parameters"; the copies here make this module runnable on its own.
DEFAULTS = {
    "closed_limit_rad": 0.0015,
    "open_limit_rad": 0.0435,
    "sane_min_rad": -1e-6,
    "sane_max_rad": 0.05,
    "limit_band_rad": 0.0002,
    "aperture_change_tol_rad": 0.0002,
    "aperture_change_zero_rad": 0.01,
    "commanded_tol_m": 0.001,
    "commanded_zero_m": 0.05,
    "achieved_tol_m": 0.001,
    "achieved_zero_m": 0.05,
    "max_hinge_radius_m": 2.0,
    "max_rotation_deg": 180.0,
    "decay_fraction": 0.5,
}

WEIGHTS = {
    "decision": 0.30,
    "reason": 0.10,
    "pad_state": 0.14,
    "aperture_change": 0.10,
    "commanded": 0.12,
    "achieved_ratio": 0.12,
    "articulated": 0.06,
    "unavailability": 0.06,
}

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping", "insufficient_evidence")
REFUSAL_REASONS = ("no_motion_commanded", "no_closure_observed", "aperture_unavailable",
                   "contradictory_evidence")
PAD_STATES = ("deflected", "at_closed_limit", "parked_open", "released_open", "unavailable")
UNAVAILABLE_KEYS = ("commanded_displacement_m", "achieved_displacement_m", "displacement_ratio",
                    "joint_rotation_deg", "hinge_radius_m")


# --------------------------------------------------------------------------- #
# small decoding helpers
# --------------------------------------------------------------------------- #
def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _floats(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = []
    for item in value:
        if not _finite(item):
            return None
        out.append(float(item))
    return out


def _gap(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _pose(block):
    if not isinstance(block, dict):
        return None
    position = _floats(block.get("position_world"), 3)
    if position is None:
        return None
    return {"position": position, "gap": _gap(block.get("gap_public_calls"))}


def _command(block):
    if not isinstance(block, dict):
        return None
    target = _floats(block.get("target_position_world"), 3)
    if target is None:
        return None
    return {"target": target, "gap": _gap(block.get("gap_public_calls"))}


def _distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _parameters(api):
    values = dict(DEFAULTS)
    params = getattr(api, "parameters", None) if api is not None else None
    if isinstance(params, dict):
        for key, default in DEFAULTS.items():
            candidate = params.get(key)
            if _finite(candidate):
                values[key] = float(candidate)
    return values


def _inputs_of(case):
    if isinstance(case, dict):
        return case.get("inputs") if isinstance(case.get("inputs"), dict) else case
    return getattr(case, "inputs", None)


# --------------------------------------------------------------------------- #
# reference decode and decision (independent of any candidate)
# --------------------------------------------------------------------------- #
def _pad_state(end, start, p):
    closed, opened = p["closed_limit_rad"], p["open_limit_rad"]
    if end <= closed:
        return "at_closed_limit"
    if end >= opened:
        earlier_deflection = _finite(start) and closed < start < opened
        return "released_open" if earlier_deflection else "parked_open"
    return "deflected"


def _pad_options(end, start, p):
    """Genuine threshold ambiguity only: a value on a limit may read either way."""
    closed, opened, band = p["closed_limit_rad"], p["open_limit_rad"], p["limit_band_rad"]
    primary = _pad_state(end, start, p)
    options = {primary}
    if abs(end - closed) <= band:
        options |= {"at_closed_limit", "deflected"}
    if abs(end - opened) <= band:
        if _finite(start) and closed < start < opened:
            options |= {"released_open", "deflected"}
        else:
            options |= {"parked_open", "deflected"}
    return options


def _grade_for(states, starts, ends, p):
    """First-match rule table over the two decoded pad states."""
    released = any(state == "released_open" for state in states)
    if released:
        return "slipping"
    parked = [state == "parked_open" for state in states]
    if all(parked):
        return None
    if all(state in ("at_closed_limit", "parked_open") for state in states):
        return "empty_closed"
    deflected = sum(1 for state in states if state == "deflected")
    if deflected == 2:
        return "engaged_on_part"
    if deflected == 1:
        return "one_pad_only"
    return None


def _lost_contact(starts, ends, p):
    """A carried start deflection that reaches either limit is no longer carried."""
    closed, opened = p["closed_limit_rad"], p["open_limit_rad"]
    for index in (0, 1):
        start, end = starts[index], ends[index]
        if closed < start < opened and (end <= closed or end >= opened):
            return True
    return False


def _decayed(starts, ends, p):
    closed, opened = p["closed_limit_rad"], p["open_limit_rad"]
    for index in (0, 1):
        start, end = starts[index], ends[index]
        if not (closed < start < opened):
            continue
        if closed < end < opened and end <= p["decay_fraction"] * start:
            return True
    return False


def reference(inputs, p):
    """Recompute every graded quantity of one window from its public inputs."""
    result = {"decided": [], "pad_primary": None, "pad_options": None, "aperture_change": None,
              "commanded": ("unavailable", "no_motion_command"), "achieved": ("unavailable", "no_second_tcp_sample"),
              "ratio": ("unavailable", "achieved_displacement_unavailable"),
              "rotation_pairs": 0, "usable": False, "reason": ""}
    if not isinstance(inputs, dict):
        result["reason"] = "window inputs are not an object"
        return result
    start = _floats(inputs.get("aperture_start_rad"), 2)
    end = _floats(inputs.get("aperture_end_rad"), 2)
    span = _gap(inputs.get("aperture_start_gap"))
    pose_ref = _pose(inputs.get("tcp_reference"))
    pose_end = _pose(inputs.get("tcp_end"))
    command = _command(inputs.get("motion_command"))
    part_start = _pose(inputs.get("part_start"))
    part_end = _pose(inputs.get("part_end"))

    if start is None or end is None:
        result["decided"] = [("insufficient_evidence", "aperture_unavailable")]
        result["reason"] = "aperture reading missing or non-finite"
        return result
    if any(value < p["sane_min_rad"] or value > p["sane_max_rad"] for value in start + end):
        result["decided"] = [("insufficient_evidence", "contradictory_evidence")]
        result["reason"] = "aperture outside the mechanical range"
        return result
    if span is None:
        result["decided"] = [("insufficient_evidence", "contradictory_evidence")]
        result["reason"] = "window start gap unusable"
        return result

    result["usable"] = True
    result["aperture_change"] = (end[0] - start[0], end[1] - start[1])
    result["pad_primary"] = tuple(_pad_state(end[i], start[i], p) for i in (0, 1))
    result["pad_options"] = tuple(_pad_options(end[i], start[i], p) for i in (0, 1))

    decided = set()
    for left in result["pad_options"][0]:
        for right in result["pad_options"][1]:
            grade = _grade_for((left, right), start, end, p)
            if grade is not None:
                decided.add((grade, None))
    if not any(grade == "slipping" for grade, _ in decided) and (
            _lost_contact(start, end, p) or _decayed(start, end, p)):
        decided.add(("slipping", None))

    refusals = set()
    if command is None:
        refusals.add(("insufficient_evidence", "no_motion_commanded"))
    if not decided:
        refusals.add(("insufficient_evidence", "no_closure_observed"))
    result["decided"] = sorted(decided | refusals)

    # commanded hand displacement: |target - measured TCP at window start|
    if command is not None and pose_ref is not None:
        result["commanded"] = ("measured", _distance(command["target"], pose_ref["position"]))
    elif command is None:
        result["commanded"] = ("unavailable", "no_motion_command")
    else:
        result["commanded"] = ("unavailable", "no_tcp_sample_at_window_start")

    # achieved hand displacement: needs two distinct, ordered TCP samples
    if pose_ref is not None and pose_end is not None:
        ordered = (pose_ref["gap"] is not None and pose_end["gap"] is not None
                   and pose_end["gap"] < pose_ref["gap"])
        if ordered:
            result["achieved"] = ("measured", _distance(pose_end["position"], pose_ref["position"]))
        else:
            result["achieved"] = ("unavailable", "unordered_tcp_samples")
    elif pose_end is None and pose_ref is None:
        result["achieved"] = ("unavailable", "no_tcp_sample")
    else:
        result["achieved"] = ("unavailable", "no_second_tcp_sample")

    # ratio follows the two displacements
    if result["achieved"][0] == "measured" and result["commanded"][0] == "measured":
        if result["commanded"][1] > 0.0:
            result["ratio"] = ("measured", result["achieved"][1] / result["commanded"][1])
        else:
            result["ratio"] = ("unavailable", "commanded_displacement_zero")
    elif result["achieved"][0] != "measured":
        result["ratio"] = ("unavailable", "achieved_displacement_unavailable")
    else:
        result["ratio"] = ("unavailable", "commanded_displacement_unavailable")

    # articulated half: how many ordered part estimates the window really has
    pairs = 0
    if part_start is not None and part_end is not None:
        ordered = (part_start["gap"] is not None and part_end["gap"] is not None
                   and part_end["gap"] < part_start["gap"])
        pairs = 2 if ordered else 0
    result["rotation_pairs"] = pairs
    result["reason"] = "independent decode from %d ordered part estimate(s); %d acceptable decision(s)" % (
        pairs, len(result["decided"]))
    return result


# --------------------------------------------------------------------------- #
# scoring
# --------------------------------------------------------------------------- #
def _falloff(error, tolerance, zero):
    if error is None:
        return 0.0
    if error <= tolerance:
        return 1.0
    if error >= zero:
        return 0.0
    return 1.0 - (error - tolerance) / (zero - tolerance)


def _number(block, key):
    if not isinstance(block, dict):
        return None
    value = block.get(key)
    return float(value) if _finite(value) else None


def _name(block, key):
    if not isinstance(block, dict):
        return None
    value = block.get(key)
    return value if isinstance(value, str) and value.strip() else None


def _compare(output, inputs, p):
    """Component scores and diagnostics for one candidate output."""
    ref = reference(inputs, p)
    out = output if isinstance(output, dict) else {}
    parts = {}

    grade = out.get("engagement")
    pads = out.get("pad_state") if isinstance(out.get("pad_state"), dict) else {}
    pad_left, pad_right = pads.get("left"), pads.get("right")
    unavail = out.get("unavailability") if isinstance(out.get("unavailability"), dict) else {}

    # 1. engagement decision
    grades = sorted({row[0] for row in ref["decided"]})
    parts["decision"] = 1.0 if grade in grades else 0.0
    # 2. named reason / null discipline
    reason = out.get("not_decided_reason")
    if grade == "insufficient_evidence":
        names = {row[1] for row in ref["decided"] if row[1]}
        parts["reason"] = 1.0 if reason in names else 0.0
    else:
        parts["reason"] = 1.0 if reason is None else 0.0
    # 3. per-pad decode
    if ref["pad_options"] is None:
        parts["pad_state"] = 0.0
        pads_ok = 0.0
    else:
        hits = 0
        for index, candidate in ((0, pad_left), (1, pad_right)):
            if candidate in ref["pad_options"][index]:
                hits += 1
        parts["pad_state"] = hits / 2.0
        pads_ok = hits
    # 4. measured per-pad aperture change
    if ref["aperture_change"] is None:
        parts["aperture_change"] = 0.0
    else:
        changes = out.get("aperture_change_rad") if isinstance(out.get("aperture_change_rad"), dict) else {}
        errors = []
        for side, index in (("left", 0), ("right", 1)):
            value = _number(changes, side)
            expected = ref["aperture_change"][index]
            errors.append(0.0 if value is None else abs(value - expected))
        parts["aperture_change"] = (0.5 * _falloff(errors[0], p["aperture_change_tol_rad"], p["aperture_change_zero_rad"])
                                    + 0.5 * _falloff(errors[1], p["aperture_change_tol_rad"], p["aperture_change_zero_rad"]))
    # 5-7. measured-or-named quantities
    def quantity(value_key, uncertainty_key, state, tolerance, zero, check_range=None):
        value = _number(out, value_key)
        if state[0] == "measured":
            if value is None:
                return 0.0
            if check_range is not None and not check_range(value):
                return 0.0
            score = _falloff(abs(value - state[1]), tolerance, zero)
            if score > 0.0 and _number(out, uncertainty_key) is None:
                score *= 0.5
            return score
        if value is not None:
            return 0.0
        return 1.0 if _name(unavail, value_key) else 0.0

    parts["commanded"] = quantity("commanded_displacement_m", "commanded_displacement_uncertainty_m",
                                  ref["commanded"], p["commanded_tol_m"], p["commanded_zero_m"])
    achieved = quantity("achieved_displacement_m", "achieved_displacement_uncertainty_m",
                        ref["achieved"], p["achieved_tol_m"], p["achieved_zero_m"],
                        check_range=lambda v: v >= 0.0)
    ratio_state = ref["ratio"]
    if ratio_state[0] == "measured":
        ratio = _number(out, "displacement_ratio")
        ratio_score = 0.0 if ratio is None else _falloff(
            abs(ratio - ratio_state[1]), 0.05, 1.0)
    else:
        ratio = _number(out, "displacement_ratio")
        ratio_score = 1.0 if ratio is None and _name(unavail, "displacement_ratio") else 0.0
    parts["achieved_ratio"] = 0.5 * achieved + 0.5 * ratio_score
    # 8. articulated discipline: measured with an uncertainty, or named unavailable
    rotation = _number(out, "joint_rotation_deg")
    if rotation is None:
        rotation_score = 1.0 if _name(unavail, "joint_rotation_deg") else 0.0
    else:
        rotation_score = 1.0 if (abs(rotation) <= p["max_rotation_deg"]
                                 and _number(out, "joint_rotation_uncertainty_deg") is not None) else 0.0
    radius = _number(out, "hinge_radius_m")
    if radius is None:
        radius_score = 1.0 if _name(unavail, "hinge_radius_m") else 0.0
    else:
        radius_score = 1.0 if (0.0 < radius <= p["max_hinge_radius_m"]
                               and _number(out, "hinge_radius_uncertainty_m") is not None) else 0.0
    parts["articulated"] = 0.5 * rotation_score + 0.5 * radius_score

    # 9. named-unavailability map is coherent with the returned values
    keys = 0
    for key in UNAVAILABLE_KEYS:
        value = _number(out, key)
        named = _name(unavail, key)
        if (value is None and named) or (value is not None and named is None):
            keys += 1
    parts["unavailability"] = keys / float(len(UNAVAILABLE_KEYS))

    score = sum(WEIGHTS[name] * parts[name] for name in WEIGHTS)
    measurements = {
        "decision_score": parts["decision"],
        "grade_correct": parts["decision"],
        "reason_correct": parts["reason"],
        "pad_state_score": parts["pad_state"],
        "aperture_change_score": parts["aperture_change"],
        "commanded_displacement_score": parts["commanded"],
        "achieved_displacement_discipline": achieved,
        "displacement_ratio_discipline": ratio_score,
        "articulated_discipline": parts["articulated"],
        "unavailability_map_score": parts["unavailability"],
        "pad_sides_correct": float(pads_ok),
        "acceptable_decisions": float(len(ref["decided"])),
        "ordered_part_estimates": float(ref["rotation_pairs"]),
    }
    if ref["aperture_change"] is not None and isinstance(out.get("aperture_change_rad"), dict):
        errors = []
        for side, index in (("left", 0), ("right", 1)):
            value = _number(out.get("aperture_change_rad"), side)
            if value is not None:
                errors.append(abs(value - ref["aperture_change"][index]))
        if errors:
            measurements["aperture_change_error_rad"] = max(errors)
    if ref["commanded"][0] == "measured":
        value = _number(out, "commanded_displacement_m")
        if value is not None:
            measurements["commanded_displacement_error_m"] = abs(value - ref["commanded"][1])
    return float(min(1.0, max(0.0, score))), measurements, ref


# --------------------------------------------------------------------------- #
# fixed entry points
# --------------------------------------------------------------------------- #
def classify_case(case, api):
    """Every prepared window carries both per-pad apertures, so it is quality data."""
    inputs = _inputs_of(case)
    p = _parameters(api)
    ref = reference(inputs, p)
    if not ref["usable"]:
        return {"evaluation_status": "unscorable",
                "reason": "window cannot be graded from public apertures: " + str(ref["reason"])}
    return {"evaluation_status": "quality",
            "reason": "independent per-pad decode: pads %s, %d acceptable decision(s)" % (
                list(ref["pad_primary"]), len(ref["decided"]))}


def evaluate(output, case, api):
    p = _parameters(api)
    inputs = _inputs_of(case)
    score, measurements, _ref = _compare(output, inputs, p)
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    """One recorded call: does the returned decision match the public window?"""
    p = _parameters(api)
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {}, "reason": "no recorded subject"}
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    if not isinstance(inputs, dict) or output is None:
        return {"status": "unknown", "measurements": {}, "reason": "subject has no comparable window"}
    ref = reference(inputs, p)
    if not ref["usable"]:
        return {"status": "unknown", "measurements": {},
                "reason": "public window cannot support an independent expectation"}
    score, measurements, _ref = _compare(output, inputs, p)
    graded = (measurements["grade_correct"] == 1.0 and measurements["reason_correct"] == 1.0
              and measurements["pad_sides_correct"] == 2.0
              and measurements["achieved_displacement_discipline"] == 1.0)
    measurements = dict(measurements, score=score)
    if graded:
        return {"status": "pass", "measurements": measurements,
                "reason": "decision, named refusal, per-pad decode and measured-versus-unavailable "
                          "discipline agree with the public window"}
    return {"status": "fail", "measurements": measurements,
            "reason": "returned decision, named reason, per-pad decode or displacement discipline "
                      "disagrees with the public window"}

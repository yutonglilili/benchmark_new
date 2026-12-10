"""Independent local assessment of the declared pinch-state decision.

The assessment is pure: it reads only the public left-gripper finger
displacements of the case and the frozen rule constants/thresholds published in
critic.json parameters. It never consults a candidate's own confidence, the
source program, a seed, an outcome or a hidden reference, and it recomputes the
four-class partition itself instead of trusting the reported state.
"""
import math

from critic_math import score_result, effect_result

STATES = ("open", "closed_empty", "bilateral_contact", "single_pad_contact")
PARAMETER_KEYS = ("open_limit_rad", "closed_limit_rad", "bilateral_band_rad",
                  "state_match_required", "pad_field_match_required")


def _parameters(api):
    """Declared rule constants and readiness thresholds; no Python defaults."""
    values = getattr(api, "parameters", None)
    if not isinstance(values, dict):
        raise ValueError("critic parameters are unavailable")
    missing = [key for key in PARAMETER_KEYS if key not in values]
    if missing:
        raise ValueError("critic.json must declare parameter(s): " + ", ".join(missing))
    return {key: float(values[key]) for key in PARAMETER_KEYS}


def _unwrap(value, depth=0):
    """Accept plain public values and the public transport encoding of them."""
    if depth > 8 or not isinstance(value, dict):
        return value
    if value.get("__ours_array__") is True:
        return _unwrap(value.get("items"), depth + 1)
    kind = value.get("__ours_type__")
    if kind in ("dict", "list", "tuple"):
        return _unwrap(value.get("items"), depth + 1)
    if kind in ("float", "int") and "value" in value:
        return _unwrap(value.get("value"), depth + 1)
    return value


def _finger_pair(case):
    """(lo, hi) of the two public finger displacements, or None if unusable."""
    if isinstance(case, dict):
        inputs = case.get("inputs")
    else:
        inputs = getattr(case, "inputs", None)
    inputs = _unwrap(inputs)
    if not isinstance(inputs, dict):
        return None
    values = _unwrap(inputs.get("finger_positions"))
    if values is None or isinstance(values, dict):
        return None
    try:
        items = list(values)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    try:
        pair = [float(_unwrap(item)) for item in items]
    except (TypeError, ValueError):
        return None
    if all(math.isfinite(value) for value in pair):
        return min(pair), max(pair)
    return None


def _reported(output):
    """(state, hi, asym) from the declared normal branch, or None when unusable."""
    output = _unwrap(output)
    if not isinstance(output, dict):
        return None
    state = _unwrap(output.get("state"))
    if state not in STATES:
        return None
    numbers = []
    for key in ("max_pad_displacement_rad", "pad_asymmetry_rad"):
        value = _unwrap(output.get(key))
        if type(value) not in (int, float):
            return None
        value = float(value)
        if not math.isfinite(value):
            return None
        numbers.append(value)
    return state, numbers[0], numbers[1]


def _partition(lo, hi, parameters):
    """The frozen ordered four-class rule; returns (state, hi, asym) in radians."""
    asym = hi - lo
    closed, open_limit, band = (parameters["closed_limit_rad"],
                                parameters["open_limit_rad"],
                                parameters["bilateral_band_rad"])
    if lo >= open_limit:
        state = "open"
    elif hi <= closed:
        state = "closed_empty"
    elif lo > closed and hi < open_limit and asym <= band:
        state = "bilateral_contact"
    else:
        state = "single_pad_contact"
    return state, hi, asym


def assess_pair(pair, reported, parameters):
    """Shared pure assessment of one reported verdict against the public pair."""
    lo, hi = pair
    expected_state, expected_hi, expected_asym = _partition(lo, hi, parameters)
    state, out_hi, out_asym = reported
    state_correct = 1.0 if state == expected_state else 0.0
    pad_exact = 1.0 if out_hi == expected_hi and out_asym == expected_asym else 0.0
    consistent = 1.0 if _partition(out_hi - out_asym, out_hi, parameters)[0] == state else 0.0
    measurements = {
        "pinch_state_correct": state_correct,
        "pad_fields_exact": pad_exact,
        "max_pad_field_abs_error_rad": max(abs(out_hi - expected_hi),
                                           abs(out_asym - expected_asym)),
        "state_consistent_with_numbers": consistent,
    }
    ready = bool(state_correct >= parameters["state_match_required"]
                 and pad_exact >= parameters["pad_field_match_required"])
    return measurements, ready


def classify_case(case, api):
    """A case is a quality case exactly when its public finger pair is usable."""
    pair = _finger_pair(case)
    if pair is None:
        return {"evaluation_status": "unscorable",
                "reason": "case inputs carry no two finite left-gripper finger displacements"}
    _parameters(api)
    return {"evaluation_status": "quality",
            "reason": "public finger pair %.6g..%.6g rad judged with the frozen rule constants"
                      % (pair[0], pair[1])}


def evaluate(output, case, api):
    """Independent verdict; READY needs the exact class and the exact pad fields."""
    parameters = _parameters(api)
    pair = _finger_pair(case)
    reported = _reported(output)
    if pair is None or reported is None:
        return score_result(0.0, False, {})
    measurements, ready = assess_pair(pair, reported, parameters)
    score = 0.5 * (measurements["pinch_state_correct"] + measurements["pad_fields_exact"])
    return score_result(score, ready, measurements)


def check_effect(event, api):
    """Same assessment at the declared subject_output_available checkpoint."""
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="no downstream action checkpoint evidence is declared")
    subjects = getattr(event, "subjects", None)
    if not isinstance(subjects, list) or not subjects:
        return effect_result("unknown", reason="no recorded subject at this checkpoint")
    subject = subjects[0]
    parameters = _parameters(api)
    pair = _finger_pair({"inputs": getattr(subject, "inputs", None)})
    if pair is None:
        return effect_result("unknown", reason="subject inputs carry no two finite finger displacements")
    reported = _reported(getattr(subject, "output", None))
    if reported is None:
        return effect_result("fail", {}, "subject output does not match the declared normal branch")
    measurements, ready = assess_pair(pair, reported, parameters)
    return effect_result("pass" if ready else "fail", measurements,
                         "same public assessment as evaluate: exact class and exact pad fields")

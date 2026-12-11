"""Independent functional critic for one graded pinch / articulated hand window.

Evidence is public and per-window: the two finger apertures at the window start
and end, the measured TCP reference pose, the commanded TCP target and the
optional part estimates.  The critic recomputes the physical expectation (per-pad
contact state, released contact, commanded displacement, which quantities the
window can actually measure) from the prepared input and compares the candidate's
decided output with it.  No candidate output is used as its own evidence, no
simulator or hidden contact state is consulted, and no candidate tool is run.
"""

import math

DEFAULTS = {
    "open_limit_rad": 0.0435,
    "closed_limit_rad": 0.0015,
    "limit_tol_rad": 0.0006,
    "aperture_min_rad": -1.0e-6,
    "aperture_max_rad": 0.0500,
    "aperture_tol_rad": 0.0015,
    "displacement_tol_m": 0.01,
    "rotation_tol_deg": 1.5,
    "min_aperture_uncertainty_rad": 1.0e-5,
    "max_aperture_uncertainty_rad": 0.02,
    "min_displacement_uncertainty_m": 1.0e-5,
    "max_displacement_uncertainty_m": 0.05,
    "max_ratio_uncertainty": 1.0,
    "max_rotation_uncertainty_deg": 30.0,
}

OPTIONAL = ("commanded_displacement_m", "achieved_displacement_m", "displacement_ratio",
            "joint_rotation_deg", "hinge_radius_m")

METRIC_NAMES = ("grade_agreement", "interpretation_agreement", "aperture_change_quality",
                "commanded_displacement_quality", "availability_discipline",
                "uncertainty_discipline")

WEIGHTS = {"grade_agreement": 0.34, "interpretation_agreement": 0.08,
           "aperture_change_quality": 0.13, "commanded_displacement_quality": 0.11,
           "availability_discipline": 0.22, "uncertainty_discipline": 0.12}

WEIGHT_TOTAL = sum(WEIGHTS.values())


def _parameters(api):
    values = dict(DEFAULTS)
    try:
        supplied = dict(getattr(api, "parameters", None) or {})
    except Exception:
        supplied = {}
    for key in DEFAULTS:
        value = supplied.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
            values[key] = float(value)
    return values


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        item = float(value)
    except (TypeError, ValueError):
        return None
    return item if math.isfinite(item) else None


def _vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    items = []
    for entry in value:
        item = _number(entry)
        if item is None:
            return None
        items.append(item)
    return items


def _pair(value):
    items = _vector(value, 2)
    return None if items is None else tuple(items)


def _quaternion(value):
    items = _vector(value, 4)
    if items is None:
        return None
    norm = math.sqrt(sum(entry * entry for entry in items))
    if norm <= 0.0:
        return None
    return tuple(entry / norm for entry in items)


def _pose_position(block):
    if not isinstance(block, dict):
        return None
    return _vector(block.get("position_world"), 3)


def _command_position(block):
    if not isinstance(block, dict):
        return None
    return _vector(block.get("target_position_world"), 3)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _number(block.get("gap_public_calls"))


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _pad_state(value, params):
    if value >= params["open_limit_rad"] - params["limit_tol_rad"]:
        return "parked"
    if value <= params["closed_limit_rad"]:
        return "closed"
    return "partial"


def expectation(inputs, params):
    """Independent physical expectation for one short public window."""
    result = {"invalid": True, "rejection": None, "rejection_reason": None}
    if not isinstance(inputs, dict):
        return result
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return result
    result["invalid"] = False
    low, high = params["aperture_min_rad"], params["aperture_max_rad"]
    out_of_range = any(value < low or value > high for value in start + end)
    command = inputs.get("motion_command")
    target = _command_position(command)
    reference = inputs.get("tcp_reference")
    reference_position = _pose_position(reference)
    window_start_gap = _number(inputs.get("aperture_start_gap"))

    start_state = [_pad_state(value, params) for value in start]
    end_state = [_pad_state(value, params) for value in end]
    released = [start_state[index] == "partial" and end_state[index] == "parked"
                for index in (0, 1)]
    left_open = [start_state[index] != "parked" and end_state[index] == "parked"
                 for index in (0, 1)]

    if any(released):
        grade = "slipping"
    elif sum(state == "partial" for state in end_state) == 1:
        grade = "one_pad_only"
    elif all(state == "partial" for state in end_state):
        grade = "engaged_on_part"
    else:
        grade = "empty_closed"

    if any(left_open):
        interpretation = "released_to_open"
    elif all(state == "parked" for state in end_state):
        interpretation = "no_pad_closure"
    elif all(state == "partial" for state in end_state):
        interpretation = "bilateral_deflection"
    elif sum(state == "partial" for state in end_state) == 1:
        interpretation = "unilateral_contact"
    elif all(state == "closed" for state in end_state):
        interpretation = "bilateral_closed_limit"
    else:
        interpretation = "no_pad_closure"

    end_pose = inputs.get("tcp_end")
    end_position = _pose_position(end_pose)
    commanded = None
    if reference_position is not None and target is not None:
        commanded = _distance(reference_position, target)
    achieved = None
    if reference_position is not None and end_position is not None:
        achieved = _distance(reference_position, end_position)
    ratio = None
    if achieved is not None and commanded is not None and commanded > params["min_displacement_uncertainty_m"]:
        ratio = achieved / commanded

    rotation = None
    part_start = inputs.get("part_start")
    part_end = inputs.get("part_end")
    if isinstance(part_start, dict) and isinstance(part_end, dict):
        first = _quaternion(part_start.get("quaternion_wxyz"))
        second = _quaternion(part_end.get("quaternion_wxyz"))
        first_gap = _gap(part_start)
        second_gap = _gap(part_end)
        ordered = (first is not None and second is not None and first_gap is not None
                   and second_gap is not None and second_gap < first_gap
                   and (window_start_gap is None or second_gap < window_start_gap))
        if ordered:
            dot = abs(sum(a * b for a, b in zip(first, second)))
            dot = max(-1.0, min(1.0, dot))
            rotation = math.degrees(2.0 * math.acos(dot))

    result.update({
        "grade": grade,
        "interpretation": interpretation,
        "change": (end[0] - start[0], end[1] - start[1]),
        "commanded": commanded,
        "achieved": achieved,
        "ratio": ratio,
        "rotation": rotation,
        "hinge": None,
        "start_gap": window_start_gap,
        "start_state": start_state,
        "end_state": end_state,
    })
    if out_of_range:
        result["rejection"] = "contradictory_aperture"
        result["rejection_reason"] = "aperture reading outside the mechanical joint range"
    elif target is None:
        result["rejection"] = "no_commanded_motion"
        result["rejection_reason"] = "window carries no usable commanded TCP target"
    return result


def _zeros():
    return {name: 0.0 for name in METRIC_NAMES}


def _rejection_reason(output):
    """The candidate's declared rejection reason, or None for a normal output."""
    if not isinstance(output, dict):
        return None
    value = output.get("rejection_reason")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _named_reason(output, key):
    if not isinstance(output, dict):
        return None
    block = output.get("unavailable")
    if not isinstance(block, dict):
        return None
    value = block.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _ratio(value, tolerance):
    return 1.0 / (1.0 + max(0.0, value) / tolerance)


def _score_rejection(output, exp, params):
    reported = _rejection_reason(output)
    measurements = _zeros()
    correct = reported is not None and reported == exp["rejection"]
    measurements["grade_agreement"] = 1.0 if correct else 0.0
    measurements["availability_discipline"] = 1.0 if correct else 0.0
    return {"score": 1.0 if correct else 0.0, "measurements": measurements}


def _measure(output, exp, params):
    measurements = _zeros()
    measurements["grade_agreement"] = 1.0 if output.get("engagement") == exp["grade"] else 0.0
    measurements["interpretation_agreement"] = (
        1.0 if output.get("aperture_interpretation") == exp["interpretation"] else 0.0)

    change = output.get("aperture_change_rad")
    errors = []
    for index, side in ((0, "left"), (1, "right")):
        value = _number(change.get(side)) if isinstance(change, dict) else None
        errors.append(params["aperture_max_rad"] if value is None
                      else abs(value - exp["change"][index]))
    measurements["aperture_change_quality"] = sum(
        _ratio(error, params["aperture_tol_rad"]) for error in errors) / 2.0

    reported_command = _number(output.get("commanded_displacement_m"))
    if exp["commanded"] is None:
        measurements["commanded_displacement_quality"] = 1.0 if reported_command is None else 0.0
    elif reported_command is None:
        measurements["commanded_displacement_quality"] = 0.0
    else:
        measurements["commanded_displacement_quality"] = _ratio(
            abs(reported_command - exp["commanded"]), params["displacement_tol_m"])

    expected_values = {
        "commanded_displacement_m": exp["commanded"],
        "achieved_displacement_m": exp["achieved"],
        "displacement_ratio": exp["ratio"],
        "joint_rotation_deg": exp["rotation"],
        "hinge_radius_m": exp["hinge"],
    }
    agreement = []
    for key in OPTIONAL:
        reported = _number(output.get(key))
        named = _named_reason(output, key)
        want = expected_values[key]
        if want is None:
            if reported is None:
                agreement.append(1.0 if named is not None else 0.0)
            elif (key == "hinge_radius_m" and exp["rotation"] is not None
                  and 0.02 < reported < 3.0):
                # Two ordered part observations also fix a hinge radius by chord
                # geometry, so a bounded reported radius is a real measurement of
                # an identifiable quantity, not a fabricated measured zero.
                agreement.append(1.0 if named is None else 0.0)
            else:
                agreement.append(0.0)
        else:
            agreement.append(1.0 if reported is not None and named is None else 0.0)
    discipline = sum(agreement) / float(len(agreement))
    named_block = output.get("unavailable")
    if isinstance(named_block, dict):
        spurious = [key for key in named_block if key not in OPTIONAL]
        if spurious:
            discipline *= 0.5
    else:
        discipline = 0.0
    measurements["availability_discipline"] = discipline

    checks = []
    aperture_uncertainty = output.get("aperture_change_uncertainty_rad")
    for side in ("left", "right"):
        value = _number(aperture_uncertainty.get(side)) if isinstance(aperture_uncertainty, dict) else None
        checks.append(value is not None
                      and params["min_aperture_uncertainty_rad"] < value <= params["max_aperture_uncertainty_rad"])
    if exp["commanded"] is not None:
        value = _number(output.get("commanded_displacement_uncertainty_m"))
        checks.append(value is not None
                      and params["min_displacement_uncertainty_m"] < value <= params["max_displacement_uncertainty_m"])
    if exp["achieved"] is not None:
        value = _number(output.get("achieved_displacement_uncertainty_m"))
        checks.append(value is not None
                      and params["min_displacement_uncertainty_m"] < value <= params["max_displacement_uncertainty_m"])
    if exp["ratio"] is not None:
        value = _number(output.get("displacement_ratio_uncertainty"))
        checks.append(value is not None and 0.0 < value <= params["max_ratio_uncertainty"])
    if exp["rotation"] is not None:
        value = _number(output.get("joint_rotation_uncertainty_deg"))
        checks.append(value is not None and 0.0 < value <= params["max_rotation_uncertainty_deg"])
    measurements["uncertainty_discipline"] = (sum(1.0 for ok in checks if ok) / float(len(checks))
                                              if checks else 1.0)

    rotation_quality = 1.0
    if exp["rotation"] is not None:
        reported = _number(output.get("joint_rotation_deg"))
        rotation_quality = 0.0 if reported is None else _ratio(
            abs(abs(reported) - exp["rotation"]), params["rotation_tol_deg"])
    return measurements, rotation_quality


def classify_case(case, api):
    params = _parameters(api)
    exp = expectation(getattr(case, "inputs", None), params)
    if exp.get("invalid"):
        return {"evaluation_status": "unscorable",
                "reason": "window lacks two finite per-pad aperture readings"}
    if exp["rejection"] == "no_commanded_motion":
        return {"evaluation_status": "expected_rejection",
                "reason": "no commanded motion is recorded inside this window"}
    if exp["rejection"] == "contradictory_aperture":
        return {"evaluation_status": "expected_rejection",
                "reason": "aperture reading outside the mechanical joint range"}
    return {"evaluation_status": "quality",
            "reason": "window carries per-pad apertures and a recorded commanded motion"}


def evaluate(output, case, api):
    params = _parameters(api)
    exp = expectation(getattr(case, "inputs", None), params)
    if exp.get("invalid"):
        return {"score": 0.0, "measurements": _zeros()}
    if exp["rejection"]:
        return _score_rejection(output, exp, params)
    if _rejection_reason(output) is not None:
        # A decidable window was refused: this is exactly the consumer defect the
        # capability must remove, so it adds nothing.
        return {"score": 0.0, "measurements": _zeros()}
    if not isinstance(output, dict):
        return {"score": 0.0, "measurements": _zeros()}
    measurements, rotation_quality = _measure(output, exp, params)
    score = sum(WEIGHTS[name] * measurements[name] for name in METRIC_NAMES) / WEIGHT_TOTAL
    if exp["rotation"] is not None:
        score -= 0.05 * (1.0 - rotation_quality)
    return {"score": max(0.0, min(1.0, score)), "measurements": measurements}


def check_effect(event, api):
    params = _parameters(api)
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": _zeros(), "reason": "no tool subject in event"}
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    exp = expectation(inputs, params)
    if exp.get("invalid"):
        return {"status": "unknown", "measurements": _zeros(),
                "reason": "subject inputs carry no finite per-pad aperture window"}
    if exp["rejection"]:
        result = _score_rejection(output, exp, params)
        passed = result["score"] >= 1.0
        return {"status": "pass" if passed else "fail", "measurements": result["measurements"],
                "reason": "expected rejection reason %r" % exp["rejection"]}
    if _rejection_reason(output) is not None or not isinstance(output, dict):
        return {"status": "fail", "measurements": _zeros(),
                "reason": "decidable window refused instead of graded"}
    measurements, rotation_quality = _measure(output, exp, params)
    grade_ok = measurements["grade_agreement"] >= 1.0
    aperture_ok = measurements["aperture_change_quality"] >= 0.6
    availability_ok = measurements["availability_discipline"] >= 1.0
    commanded_ok = measurements["commanded_displacement_quality"] >= 0.6
    rotation_ok = exp["rotation"] is None or rotation_quality >= 0.6
    passed = bool(grade_ok and aperture_ok and availability_ok and commanded_ok and rotation_ok)
    return {"status": "pass" if passed else "fail", "measurements": measurements,
            "reason": "grade=%s aperture=%s availability=%s commanded=%s rotation=%s" % (
                grade_ok, aperture_ok, availability_ok, commanded_ok, rotation_ok)}

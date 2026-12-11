"""Independent A2 score for one decided pinch-engagement window (problem p01).

The consumer (grade_grip / the close and pull windows of reach_and_grasp) needs a
*decided* engagement grade for a window whose motion command was recorded exactly at
the window start, per-pad aperture changes it can trust, the commanded (and, when the
window carries one, achieved) hand displacement, and an explicit per-quantity
unavailability instead of a bare null.  This critic recomputes each of those from the
public window facts only; it never reads candidate confidence, source labels,
formatting or call history.

score = min(engagement_quality, aperture_change_quality, displacement_quality,
            unavailability_discipline)

so one wrong necessary result cannot be paid for by unrelated correct fields.
"""
import math

DEFAULTS = {
    "arm_open_limit": 0.0435,
    "arm_closed_limit": 0.0015,
    "aperture_sane_min": -1e-6,
    "aperture_sane_max": 0.05,
    "aperture_error_bad": 0.006,
    "displacement_error_bad": 0.02,
    "ratio_error_bad": 0.20,
    "zero_displacement_eps": 1e-6,
    "effect_min_quality": 0.85,
}

METRICS = (
    "engagement_quality",
    "aperture_change_quality",
    "displacement_quality",
    "unavailability_discipline",
)


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _param(parameters, key):
    value = parameters.get(key) if isinstance(parameters, dict) else None
    number = _num(value)
    return DEFAULTS[key] if number is None else number


def _vec(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = [_num(item) for item in value]
    return None if any(item is None for item in out) else out


def _block_vec(block, key, length):
    if not isinstance(block, dict):
        return None
    return _vec(block.get(key), length)


def _dist(a, b):
    if a is None or b is None:
        return None
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _part_ok(block):
    if not isinstance(block, dict):
        return False
    return (_block_vec(block, "center_world", 3) is not None
            and _block_vec(block, "quaternion_wxyz", 4) is not None)


def _grade(start, end, open_limit, closed_limit, sane_min, sane_max):
    """Independent expected grade of one window, from the two pad readings only."""
    if start is None or end is None:
        return "insufficient_evidence"
    if any(v < sane_min or v > sane_max for v in list(start) + list(end)):
        return "insufficient_evidence"
    parked = [v >= open_limit for v in end]
    if all(parked):
        # a pad that never left the open limit cannot have been in contact unless it
        # was deflected at the window start; releasing that deflection is lost contact.
        if any(v < open_limit for v in start):
            return "slipping"
        return "no_closure_detected"
    if all(v <= closed_limit for v in end):
        return "empty_closed"
    if any(parked):
        return "one_pad_only"
    return "engaged_on_part"


def _named(unavailable, key):
    if not isinstance(unavailable, dict):
        return False
    value = unavailable.get(key)
    return isinstance(value, str) and value.strip() != ""


def _discipline(out, expectations):
    """1.0 when every quantity is either measured or explicitly named.

    Additive per-quantity penalties, so that quantities this window genuinely cannot
    measure (no end-of-window TCP sample, no second part observation) cost nothing as
    long as they are named, while a bare null or a fabricated number is penalised.
    """
    unavailable = out.get("unavailable")
    penalty = 0.0
    for key, available in expectations:
        number = _num(out.get(key))
        named = _named(unavailable, key)
        if available:
            if number is None:
                penalty += 0.5 if named else 1.0
            elif named:
                penalty += 0.25
        elif number is not None:
            penalty += 0.5
        elif not named:
            penalty += 0.5
    return max(0.0, min(1.0, 1.0 - penalty / 2.0))


def _decay(value, expected, bad):
    """1 at zero error, 0 at |error| >= bad; None when the output carries no number."""
    number = _num(value)
    if number is None or expected is None:
        return None
    return max(0.0, 1.0 - abs(number - expected) / bad)


def measure(output, inputs, parameters):
    """(score, measurements) for one normal output; never raises."""
    out = output if isinstance(output, dict) else {}
    inp = inputs if isinstance(inputs, dict) else {}
    open_limit = _param(parameters, "arm_open_limit")
    closed_limit = _param(parameters, "arm_closed_limit")
    sane_min = _param(parameters, "aperture_sane_min")
    sane_max = _param(parameters, "aperture_sane_max")
    aperture_bad = max(1e-9, _param(parameters, "aperture_error_bad"))
    displacement_bad = max(1e-9, _param(parameters, "displacement_error_bad"))
    ratio_bad = max(1e-9, _param(parameters, "ratio_error_bad"))
    eps = max(0.0, _param(parameters, "zero_displacement_eps"))

    start = _vec(inp.get("aperture_start_rad"), 2)
    end = _vec(inp.get("aperture_end_rad"), 2)

    # 1. decided engagement grade, with the named-reason contract on the same answer
    expected_grade = _grade(start, end, open_limit, closed_limit, sane_min, sane_max)
    grade = out.get("engagement")
    reason = out.get("not_decided_reason")
    reason_text = reason.strip() if isinstance(reason, str) else ""
    if isinstance(grade, str) and grade == expected_grade:
        if expected_grade == "insufficient_evidence":
            engagement_quality = 1.0 if reason_text else 0.5
        else:
            engagement_quality = 0.5 if reason_text else 1.0
    else:
        engagement_quality = 0.0

    # 2. per-pad aperture change, end minus start
    aperture_quality = 0.0
    if start is not None and end is not None:
        expected_change = [end[i] - start[i] for i in range(2)]
        observed = out.get("aperture_change_rad")
        errors = []
        for index, pad in enumerate(("left", "right")):
            number = _num(observed.get(pad)) if isinstance(observed, dict) else None
            if number is None:
                errors = []
                break
            errors.append(abs(number - expected_change[index]))
        if errors:
            aperture_quality = max(0.0, 1.0 - max(errors) / aperture_bad)
    else:
        observed = out.get("aperture_change_rad")
        unavailable = out.get("unavailable")
        silent = (isinstance(observed, dict)
                  and _num(observed.get("left")) is None
                  and _num(observed.get("right")) is None
                  and _named(unavailable, "aperture_change_rad"))
        aperture_quality = 1.0 if silent else 0.0

    # 3. commanded and achieved hand displacement plus their ratio
    reference = _block_vec(inp.get("tcp_reference"), "position_world", 3)
    command = _block_vec(inp.get("motion_command"), "target_position_world", 3)
    terminal = _block_vec(inp.get("tcp_end"), "position_world", 3)
    commanded = _dist(command, reference)
    achieved = _dist(terminal, reference)
    ratio = (achieved / commanded
             if achieved is not None and commanded is not None and commanded > eps
             else None)
    parts = []
    for value, expected, bad in (
            (out.get("commanded_displacement_m"), commanded, displacement_bad),
            (out.get("achieved_displacement_m"), achieved, displacement_bad),
            (out.get("displacement_ratio"), ratio, ratio_bad)):
        quality = _decay(value, expected, bad)
        if quality is not None:
            parts.append(quality)
    displacement_quality = min(parts) if parts else 1.0

    # 4. named unavailability instead of bare nulls
    joint_available = _part_ok(inp.get("part_start")) and _part_ok(inp.get("part_end"))
    discipline = _discipline(out, (
        ("commanded_displacement_m", commanded is not None),
        ("achieved_displacement_m", achieved is not None),
        ("displacement_ratio", ratio is not None),
        ("joint_rotation_deg", joint_available),
    ))

    measurements = {
        "engagement_quality": float(engagement_quality),
        "aperture_change_quality": float(aperture_quality),
        "displacement_quality": float(displacement_quality),
        "unavailability_discipline": float(discipline),
    }
    for key, value in list(measurements.items()):
        if not math.isfinite(float(value)):
            measurements[key] = 0.0
    score = min(measurements[key] for key in METRICS)
    return max(0.0, float(score)), measurements


def _fallback():
    return {key: 0.0 for key in METRICS}


def classify_case(case, api):
    """Every published window with two per-pad aperture readings is scorable."""
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "no public window inputs"}
    if _vec(inputs.get("aperture_start_rad"), 2) is None and \
            _vec(inputs.get("aperture_end_rad"), 2) is None:
        return {"evaluation_status": "unscorable",
                "reason": "window carries no per-pad aperture reading"}
    return {"evaluation_status": "quality",
            "reason": "direct public window: two per-pad apertures, reference pose "
                      "and commanded target (command-at-start allowed), optional "
                      "end pose and part estimates"}


def evaluate(output, case, api):
    parameters = getattr(api, "parameters", None)
    inputs = getattr(case, "inputs", None)
    try:
        score, measurements = measure(output, inputs, parameters)
    except Exception:
        return {"score": 0.0, "measurements": _fallback()}
    return {"score": float(score), "measurements": measurements}


def check_effect(event, api):
    """Synonymous output_quality check: the same decided-window measurement."""
    parameters = getattr(api, "parameters", None)
    minimum = _param(parameters, "effect_min_quality")
    checkpoint = getattr(event, "checkpoint", None)
    if checkpoint is not None and getattr(checkpoint, "reached", True) is False:
        return {"status": "unknown", "measurements": _fallback(),
                "reason": "window checkpoint not reached"}
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": _fallback(),
                "reason": "no subject window supplied"}
    subject = subjects[0]
    try:
        score, measurements = measure(getattr(subject, "output", None),
                                      getattr(subject, "inputs", None), parameters)
    except Exception:
        return {"status": "fail", "measurements": _fallback(),
                "reason": "output could not be measured on the public window"}
    status = "pass" if score >= minimum else "fail"
    return {"status": status, "measurements": measurements,
            "reason": ("decided grade, aperture change and displacement agree with "
                       "the public window with named unavailability"
                       if status == "pass" else
                       "necessary result disagrees with or is unavailable in the public window")}

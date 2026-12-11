"""Functional critic: revised pinch / articulated pinch-engagement estimator (p01).

One short public window must yield a decided engagement grade, the per-pad
aperture change it was graded from, the commanded hand displacement, and an
explicit named unavailability for the quantities the window cannot measure.

Every reference value below is recomputed from the public inputs only
(aperture readings, their public-call gaps, the commanded TCP target and the
measured TCP reference pose, optional part estimates).  The score is the
minimum of the four necessary measurements, so a wrong grade, a wrong or
invented numeric value, or a measured-looking number where the window has no
measurement cannot be compensated by other correct fields.
"""
import math

DECIDED = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping")
REFUSED = "insufficient_evidence"

DEFAULTS = {
    "e_bad_disp": 0.01,
    "e_bad_aperture_rad": 0.001,
    "e_bad_deg": 5.0,
    "effect_min_quality": 0.9,
    "aperture_open_limit": 0.0435,
    "aperture_closed_limit": 0.0015,
    "aperture_sane_min": -1e-06,
    "aperture_sane_max": 0.05,
}


# ---------------------------------------------------------------- primitives
def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _params(api):
    raw = _get(api, "parameters", None)
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        out.update({k: v for k, v in raw.items() if isinstance(v, (int, float))})
    elif raw is not None:
        try:
            out.update({k: float(v) for k, v in dict(raw).items()})
        except (TypeError, ValueError):
            pass
    return out


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _pair(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    out = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _vec(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _finite(block.get("gap_public_calls"))


def _word(value):
    if not isinstance(value, str):
        return None
    text = value.strip().lower()
    return text or None


def _distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


# ------------------------------------------------------------- window reading
def _command_in_window(inputs):
    """A recorded command whose gap equals the start-reading gap is in-window."""
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        return False
    cmd_gap = _gap(command)
    if cmd_gap is None:
        return True
    start_gap = _finite(inputs.get("aperture_start_gap"))
    if start_gap is not None:
        return cmd_gap <= start_gap
    tcp_gap = _gap(inputs.get("tcp_reference"))
    if tcp_gap is not None:
        return cmd_gap <= tcp_gap
    return True


def _grade_truth(start, end, inputs, params):
    """(engagement, not_decided_reason) implied by the public window alone."""
    open_l = params["aperture_open_limit"]
    closed_l = params["aperture_closed_limit"]
    sane_lo = params["aperture_sane_min"]
    sane_hi = params["aperture_sane_max"]

    if start is None or end is None:
        return REFUSED, "aperture_unavailable"
    for value in start + end:
        if value < sane_lo or value > sane_hi:
            return REFUSED, "contradictory_evidence"
    if not _command_in_window(inputs):
        return REFUSED, "no_motion_commanded"

    def limit(value):
        if value <= closed_l:
            return "closed"
        if value >= open_l:
            return "open"
        return "mid"

    end_state = [limit(v) for v in end]
    released = any(end_state[i] == "open" and start[i] < open_l for i in range(2))
    engaged_pads = [i for i in range(2) if end_state[i] != "open"]

    if all(state == "closed" for state in end_state):
        return "empty_closed", None
    if all(state == "open" for state in end_state):
        if released:
            return "slipping", None
        return REFUSED, "no_closure_observed"
    if released:
        return "slipping", None
    if len(engaged_pads) == 1:
        return "one_pad_only", None
    closed_pads = sum(1 for state in end_state if state == "closed")
    if closed_pads == 1:
        both_started_above_limit = all(start[i] > closed_l for i in range(2))
        return ("slipping" if both_started_above_limit else "one_pad_only"), None
    return "engaged_on_part", None


def _grade_quality(reported_grade, reported_reason, truth_grade, truth_reason):
    if reported_grade == truth_grade and reported_reason == truth_reason:
        return 1.0
    if truth_grade == REFUSED and truth_reason == "no_closure_observed":
        # A window with no closure on either pad while the command was recorded
        # may equally be reported as an explicit empty close with no reason.
        if reported_reason == "no_closure_observed" and reported_grade == REFUSED:
            return 1.0
        if reported_grade == "empty_closed" and reported_reason is None:
            return 1.0
    return 0.0


def _aperture_quality(output, start, end, params):
    sane_lo = params["aperture_sane_min"]
    sane_hi = params["aperture_sane_max"]
    tolerance = params["e_bad_aperture_rad"]
    reported = output.get("aperture_change_rad")
    reported = reported if isinstance(reported, dict) else {}
    qualities = []
    for key, index in (("left", 0), ("right", 1)):
        value = _finite(reported.get(key))
        usable = (
            start is not None
            and end is not None
            and sane_lo <= start[index] <= sane_hi
            and sane_lo <= end[index] <= sane_hi
        )
        if not usable:
            qualities.append(1.0 if value is None else 0.0)
            continue
        truth = end[index] - start[index]
        if value is None:
            qualities.append(0.0)
        else:
            qualities.append(max(0.0, 1.0 - abs(value - truth) / tolerance))
    return min(qualities)


def _commanded_truth(inputs):
    if not _command_in_window(inputs):
        return None
    reference = inputs.get("tcp_reference")
    command = inputs.get("motion_command")
    if not isinstance(reference, dict) or not isinstance(command, dict):
        return None
    ref_pos = _vec(reference.get("position_world"), 3)
    cmd_pos = _vec(command.get("target_position_world"), 3)
    if ref_pos is None or cmd_pos is None:
        return None
    return _distance(ref_pos, cmd_pos)


def _commanded_quality(output, truth):
    tolerance = 0.01
    reported = _finite(output.get("commanded_displacement_m"))
    if truth is None:
        return 1.0 if reported is None else 0.0
    if reported is None:
        return 0.0
    return max(0.0, 1.0 - abs(reported - truth) / tolerance)


def _yaw_deg(quaternion_wxyz):
    w, x, y, z = quaternion_wxyz
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    return wrapped - 180.0


def _rotation_truth(inputs):
    first = inputs.get("part_start")
    second = inputs.get("part_end")
    if not isinstance(first, dict) or not isinstance(second, dict):
        return None
    q_first = _vec(first.get("quaternion_wxyz"), 4)
    q_second = _vec(second.get("quaternion_wxyz"), 4)
    if q_first is None or q_second is None:
        return None
    return _wrap_deg(_yaw_deg(q_second) - _yaw_deg(q_first))


def _unavailability_quality(output, inputs, params, commanded_truth):
    tolerance = params["e_bad_deg"]
    checks = []
    checks.append(1.0 if _finite(output.get("achieved_displacement_m")) is None else 0.0)
    checks.append(1.0 if _finite(output.get("displacement_ratio")) is None else 0.0)
    checks.append(
        1.0 if _finite(output.get("achieved_displacement_uncertainty_m")) is None else 0.0
    )
    checks.append(1.0 if _finite(output.get("displacement_ratio_uncertainty")) is None else 0.0)
    reported_commanded = _finite(output.get("commanded_displacement_m"))
    if commanded_truth is not None and reported_commanded is not None:
        checks.append(
            1.0
            if _finite(output.get("commanded_displacement_uncertainty_m")) is not None
            else 0.0
        )

    rotation_truth = _rotation_truth(inputs)
    reported_rotation = _finite(output.get("joint_rotation_deg"))
    reported_uncertainty = _finite(output.get("joint_rotation_uncertainty_deg"))
    if rotation_truth is None:
        checks.append(
            1.0 if reported_rotation is None and reported_uncertainty is None else 0.0
        )
    elif reported_rotation is None or reported_uncertainty is None:
        checks.append(0.0)
    else:
        error = min(
            abs(reported_rotation - rotation_truth),
            abs(reported_rotation + rotation_truth),
        )
        checks.append(max(0.0, 1.0 - error / tolerance))
    return min(checks)


# ---------------------------------------------------------------- measurement
def _measure(output, inputs, params):
    output = output if isinstance(output, dict) else {}
    inputs = inputs if isinstance(inputs, dict) else {}

    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    truth_grade, truth_reason = _grade_truth(start, end, inputs, params)

    grade_quality = _grade_quality(
        _word(output.get("engagement")),
        _word(output.get("not_decided_reason")),
        truth_grade,
        truth_reason,
    )
    aperture_quality = _aperture_quality(output, start, end, params)
    commanded_truth = _commanded_truth(inputs)
    commanded_quality = _commanded_quality(output, commanded_truth)
    unavailability_quality = _unavailability_quality(
        output, inputs, params, commanded_truth
    )

    measurements = {
        "grade_quality": float(grade_quality),
        "aperture_quality": float(aperture_quality),
        "commanded_disp_quality": float(commanded_quality),
        "unavailability_quality": float(unavailability_quality),
    }
    score = min(measurements.values())
    return score, measurements


def _score_result(score, measurements):
    try:
        from critic_math import score_result
    except Exception:  # pragma: no cover - fallback keeps the fixed interface
        return {"score": score, "measurements": measurements}
    return score_result(score, measurements)


def _effect_result(status, measurements, reason):
    try:
        from critic_math import effect_result
    except Exception:  # pragma: no cover - fallback keeps the fixed interface
        return {"status": status, "measurements": measurements, "reason": reason}
    return effect_result(status, measurements, reason)


# ------------------------------------------------------------ fixed interface
def classify_case(case, api):
    inputs = _get(case, "inputs", {}) or {}
    start = _pair(inputs.get("aperture_start_rad")) if isinstance(inputs, dict) else None
    end = _pair(inputs.get("aperture_end_rad")) if isinstance(inputs, dict) else None
    if start is None or end is None:
        return {
            "evaluation_status": "unscorable",
            "reason": "no independent per-pad aperture readings (start and end pair) in the public window",
        }
    return {
        "evaluation_status": "quality",
        "reason": "public start/end per-pad apertures, command gap and reference pose decide the grade and the measurable quantities independently",
    }


def evaluate(output, case, api):
    inputs = _get(case, "inputs", {}) or {}
    params = _params(api)
    score, measurements = _measure(output, inputs, params)
    return _score_result(score, measurements)


def check_effect(event, api):
    params = _params(api)
    checkpoint = _get(event, "checkpoint", None)
    if checkpoint is not None and _get(checkpoint, "reached", True) is False:
        return _effect_result("unknown", {}, "declared output checkpoint was not reached")
    subjects = _get(event, "subjects", None) or []
    if not subjects:
        return _effect_result("unknown", {}, "no subject output at the declared checkpoint")
    subject = subjects[0]
    output = _get(subject, "output", None)
    inputs = _get(subject, "inputs", None) or {}
    if not isinstance(output, dict):
        return _effect_result("unknown", {}, "subject returned no usable output object")
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return _effect_result(
            "unknown", {}, "necessary per-pad aperture evidence absent from the call inputs"
        )
    score, measurements = _measure(output, inputs, params)
    status = "pass" if score >= params["effect_min_quality"] else "fail"
    return _effect_result(
        status,
        measurements,
        "grade, aperture change, commanded displacement and null discipline measured from the public window",
    )

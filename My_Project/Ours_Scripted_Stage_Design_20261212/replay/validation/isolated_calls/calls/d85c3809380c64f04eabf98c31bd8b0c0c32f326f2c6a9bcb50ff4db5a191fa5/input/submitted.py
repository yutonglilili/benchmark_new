"""Critic for p01: graded pinch-engagement and articulated-motion estimator.

Every reference below is recomputed from the public window inputs alone: the two
per-pad apertures at the window start and at the window end, the public-call gap of
the window start (which also fixes whether a recorded command is attributable), the
ordered measured TCP poses, and the ordered segmented part estimates.  No private
label, no candidate-to-candidate comparison and no hidden contact or simulator
state is used, and no robot is moved.

Necessary consumer function: turn one short window into (a) an engagement grade that
is decided whenever a command is attributable to the window -- including the very
common window whose command is recorded at the window start (equal public-call gaps)
-- and that treats a pad parked at the open limit as no contact on that pad, and
(b) every measurable quantity with an uncertainty plus a named per-quantity
unavailability for every quantity the window cannot measure.  A refused window, a
mis-named unavailability, a measured zero that should be "not measured", a fabricated
measurement and a wrong grade are each scored as functional defects.
"""

import math

DEFAULT_PARAMETERS = {
    # mechanical pad limits (radians) of the Lift2 gripper as reported by the public
    # per-pad joint readings; 0.0 is the closed limit, ~0.044 fully open.
    "open_limit_rad": 0.0405,
    "closed_limit_tol_rad": 0.0015,
    # band around each limit inside which either neighbouring pad state is defensible
    "limit_band_rad": 0.0015,
    # sane joint range of one pad reading
    "aperture_min_rad": -0.005,
    "aperture_max_rad": 0.05,
    # quality scales: error at which a necessary quantity scores zero
    "aperture_tol_rad": 0.004,
    "displacement_tol_m": 0.02,
    "ratio_tol": 0.10,
    "rotation_tol_deg": 2.0,
    # articulated block
    "hinge_min_rotation_deg": 1.0,
    "hinge_rotation_band_deg": 0.5,
    "hinge_rel_tol": 0.5,
    # a reported uncertainty larger than the physical scale of the quantity is a
    # disguised "unknown" and must be a named unavailability instead
    "commanded_uncertainty_max_m": 0.25,
    "achieved_uncertainty_max_m": 0.25,
    "ratio_uncertainty_max": 1.0,
    "rotation_uncertainty_max_deg": 30.0,
    "hinge_uncertainty_max_m": 2.0,
    # synonymous output_quality checker threshold on the same quality
    "effect_min_quality": 0.9,
}

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping",
          "insufficient_evidence")
LEGAL_REASONS = ("no_motion_commanded", "aperture_out_of_range",
                 "contradictory_evidence", "no_closure_commanded")
QUANTITY_KEYS = ("commanded_displacement", "achieved_displacement",
                 "displacement_ratio", "joint_rotation", "hinge_radius")

try:  # issued helper; local fallbacks keep the module importable on its own
    from critic_math import effect_result, score_result
except Exception:  # pragma: no cover - helper is normally available
    def score_result(score, measurements=None):
        if type(score) not in (int, float) or not math.isfinite(score) or score < 0:
            raise ValueError("invalid finite nonnegative score")
        if measurements is not None and not isinstance(measurements, dict):
            raise ValueError("measurements must be an object")
        return dict(score=score, measurements=measurements or {})

    def effect_result(status, measurements=None, reason=""):
        if status not in ("pass", "fail", "unknown") or not isinstance(reason, str):
            raise ValueError("invalid effect status/reason")
        if measurements is not None and not isinstance(measurements, dict):
            raise ValueError("measurements must be an object")
        return dict(status=status, measurements=measurements or {}, reason=reason)


# --------------------------------------------------------------------------- #
# tolerant decoding of the public window
# --------------------------------------------------------------------------- #
def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = [_finite(item) for item in value]
    if any(item is None for item in out):
        return None
    return [float(item) for item in out]


def _gap(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return int(value)


def _pose(node, position_key, quaternion_key):
    """(position, quaternion, public-call gap) or None when unusable."""
    if not isinstance(node, dict):
        return None
    position = _vector(node.get(position_key), 3)
    quaternion = _vector(node.get(quaternion_key), 4)
    if position is None or quaternion is None:
        return None
    if all(abs(item) < 1e-12 for item in quaternion):
        return None
    return (position, quaternion, _gap(node.get("gap_public_calls")))


def _kernel_gap(inputs):
    value = inputs.get("aperture_start_gap")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return int(value) if value >= 0 else None


def _distance(first, second):
    return math.sqrt(sum((float(a) - float(b)) ** 2 for a, b in zip(first, second)))


def _yaw_wxyz(quaternion):
    """Yaw about world +Z in radians from a WXYZ quaternion."""
    w, x, y, z = (float(item) for item in quaternion)
    norm = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _wrap(angle):
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _parameters(api):
    params = dict(DEFAULT_PARAMETERS)
    supplied = getattr(api, "parameters", None)
    if isinstance(supplied, dict):
        for key, value in supplied.items():
            number = _finite(value)
            if number is not None:
                params[key] = number
    return params


def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    return inputs if isinstance(inputs, dict) else None


# --------------------------------------------------------------------------- #
# independent reference window
# --------------------------------------------------------------------------- #
def _pad_states(value, params):
    """Every pad state that is defensible for one end aperture reading."""
    open_limit = params["open_limit_rad"]
    closed_tol = params["closed_limit_tol_rad"]
    band = params["limit_band_rad"]
    states = set()
    if value <= closed_tol + band:
        states.add("closed")
    if value >= open_limit - band:
        states.add("open")
    if closed_tol < value < open_limit:
        states.add("mid")
    return states or {"mid"}


def _grades_for_combo(start, end_combo, params):
    """(grade, reason) pairs implied by one defensible pair of end pad states."""
    open_limit = params["open_limit_rad"]
    band = params["limit_band_rad"]
    lost = any(start[index] <= open_limit - band and end_combo[index] == "open"
               for index in range(2))
    if lost:
        return {("slipping", None)}
    if end_combo == ("closed", "closed"):
        return {("empty_closed", None)}
    if end_combo == ("open", "open"):
        return {("insufficient_evidence", "no_closure_commanded")}
    mid = sum(1 for state in end_combo if state == "mid")
    if mid == 2:
        return {("engaged_on_part", None)}
    if mid == 1:
        return {("one_pad_only", None)}
    # one pad shut at the closed limit, the other parked at the open limit: no pad is
    # held off both limits, so the pad pair alone does not separate a lost grasp from
    # a gripper closed on nothing.  Both readings are accepted.
    return {("one_pad_only", None), ("empty_closed", None)}


def _availability(value, reasons):
    return {"value": value, "reasons": tuple(reasons)}


def reference(inputs, params):
    """Independent expected window facts, or None when the inputs are unusable."""
    start = _vector(inputs.get("aperture_start_rad"), 2)
    end = _vector(inputs.get("aperture_end_rad"), 2)
    if start is None or end is None:
        return None

    band = params["limit_band_rad"]
    start_gap = _kernel_gap(inputs)

    # --- decision -------------------------------------------------------- #
    refused = []
    if start_gap == 0:
        refused.append("contradictory_evidence")
    if start_gap is None:
        refused.append("no_motion_commanded")
    low = params["aperture_min_rad"]
    high = params["aperture_max_rad"]
    if any(item < low - band or item > high + band for item in list(start) + list(end)):
        refused.append("aperture_out_of_range")

    command = _pose(inputs.get("motion_command"), "target_position_world",
                    "target_quaternion_wxyz")
    command_inside = (command is not None and command[2] is not None
                      and start_gap is not None and command[2] <= start_gap)
    if not command_inside:
        refused.append("no_motion_commanded")

    pairs = set()
    for left_state in _pad_states(end[0], params):
        for right_state in _pad_states(end[1], params):
            pairs |= _grades_for_combo(start, (left_state, right_state), params)
    grades = {grade for grade, _ in pairs}

    if refused:
        acceptable_grades = {"insufficient_evidence"}
        acceptable_reasons = set(refused)
        decided = False
    else:
        acceptable_grades = grades
        acceptable_reasons = {reason for _, reason in pairs if reason}
        decided = "insufficient_evidence" not in grades

    # --- measured quantities -------------------------------------------- #
    tcp_reference = _pose(inputs.get("tcp_reference"), "position_world",
                          "quaternion_xyzw")
    tcp_end = _pose(inputs.get("tcp_end"), "position_world", "quaternion_xyzw")
    part_start = _pose(inputs.get("part_start"), "center_world", "quaternion_wxyz")
    part_end = _pose(inputs.get("part_end"), "center_world", "quaternion_wxyz")

    if command is None:
        commanded = _availability(None, ("no_motion_command",))
    elif tcp_reference is None:
        commanded = _availability(None, ("no_tcp_reference",))
    elif command[2] is None or tcp_reference[2] is None:
        commanded = _availability(None, ("no_tcp_reference", "reference_after_command"))
    elif tcp_reference[2] < command[2]:
        commanded = _availability(None, ("reference_after_command",))
    else:
        commanded = _availability(_distance(tcp_reference[0], command[0]), ())

    if tcp_reference is None and tcp_end is None:
        achieved = _availability(None, ("no_tcp_reference", "no_second_tcp_sample"))
    elif tcp_reference is None:
        achieved = _availability(None, ("no_tcp_reference",))
    elif tcp_end is None:
        achieved = _availability(None, ("no_second_tcp_sample",))
    elif tcp_reference[2] is None or tcp_end[2] is None:
        achieved = _availability(None, ("unordered_tcp_samples", "no_second_tcp_sample"))
    elif tcp_end[2] < tcp_reference[2]:
        achieved = _availability(_distance(tcp_reference[0], tcp_end[0]), ())
    else:
        achieved = _availability(None, ("unordered_tcp_samples",))

    if commanded["value"] is None and achieved["value"] is None:
        ratio = _availability(None, ("commanded_unavailable", "achieved_unavailable"))
    elif commanded["value"] is None:
        ratio = _availability(None, ("commanded_unavailable",))
    elif achieved["value"] is None:
        ratio = _availability(None, ("achieved_unavailable",))
    elif commanded["value"] <= 1e-9:
        ratio = _availability(None, ("commanded_zero",))
    else:
        ratio = _availability(achieved["value"] / commanded["value"], ())

    if part_start is None or part_end is None:
        rotation = _availability(None, ("part_not_observable",))
    elif part_start[2] is None or part_end[2] is None:
        rotation = _availability(None, ("part_not_ordered", "part_not_observable"))
    elif part_end[2] < part_start[2]:
        delta = _wrap(_yaw_wxyz(part_end[1]) - _yaw_wxyz(part_start[1]))
        rotation = _availability(math.degrees(delta), ())
    else:
        rotation = _availability(None, ("part_not_ordered",))

    hinge = {"value": None, "reasons": ("rotation_not_measured",), "ambiguous": False}
    if rotation["value"] is not None:
        magnitude = abs(rotation["value"])
        if magnitude >= params["hinge_min_rotation_deg"]:
            chord = _distance(part_start[0], part_end[0])
            half = math.radians(magnitude) / 2.0
            sine = math.sin(half)
            if sine > 1e-9:
                hinge = {"value": chord / (2.0 * sine), "reasons": (),
                         "ambiguous": False}
            else:
                hinge = {"value": None, "reasons": ("rotation_too_small",),
                         "ambiguous": False}
        else:
            band_deg = params["hinge_rotation_band_deg"]
            hinge = {"value": None, "reasons": ("rotation_too_small",),
                     "ambiguous": magnitude >= params["hinge_min_rotation_deg"] - band_deg}
            if hinge["ambiguous"]:
                chord = _distance(part_start[0], part_end[0])
                half = math.radians(magnitude) / 2.0
                sine = math.sin(half)
                if sine > 1e-9:
                    hinge["alternate"] = chord / (2.0 * sine)

    return {
        "start": start,
        "end": end,
        "start_gap": start_gap,
        "command_inside": command_inside,
        "grades": acceptable_grades,
        "reasons": acceptable_reasons,
        "decided": decided,
        "aperture_change": [end[0] - start[0], end[1] - start[1]],
        "commanded": commanded,
        "achieved": achieved,
        "ratio": ratio,
        "rotation": rotation,
        "hinge": hinge,
    }


# --------------------------------------------------------------------------- #
# scoring
# --------------------------------------------------------------------------- #
def _quality_absolute(value, target, scale):
    if target is None:
        return None
    return max(0.0, 1.0 - abs(value - target) / scale)


def _measure_quantity(output, reasons, value_key, uncertainty_key, reason_key,
                      expectation, scale, relative=False):
    """Quality of one necessary quantity: accuracy when measurable, discipline when not."""
    value = _finite(output.get(value_key))
    uncertainty = _finite(output.get(uncertainty_key))
    declared_reason = reasons.get(reason_key)

    if expectation["value"] is None:
        if value is not None or uncertainty is not None:
            return 0.0
        if not isinstance(declared_reason, str):
            return 0.0
        return 1.0 if declared_reason in expectation["reasons"] else 0.0

    if value is None or declared_reason is not None or uncertainty is None:
        # an omitted necessary result cannot be repaired by a named reason
        return 0.0
    target = expectation["value"]
    width = scale * max(abs(target), 1e-9) if relative else scale
    if width <= 0.0:
        return 1.0 if abs(value - target) <= 1e-12 else 0.0
    return max(0.0, 1.0 - abs(value - target) / width)


def _uncertainty_discipline(output, params):
    caps = {
        "commanded_displacement": params["commanded_uncertainty_max_m"],
        "achieved_displacement": params["achieved_uncertainty_max_m"],
        "displacement_ratio": params["ratio_uncertainty_max"],
        "joint_rotation": params["rotation_uncertainty_max_deg"],
        "hinge_radius": params["hinge_uncertainty_max_m"],
    }
    value_keys = {
        "commanded_displacement": "commanded_displacement_m",
        "achieved_displacement": "achieved_displacement_m",
        "displacement_ratio": "displacement_ratio",
        "joint_rotation": "joint_rotation_deg",
        "hinge_radius": "hinge_radius_m",
    }
    uncertainty_keys = {
        "commanded_displacement": "commanded_displacement_uncertainty_m",
        "achieved_displacement": "achieved_displacement_uncertainty_m",
        "displacement_ratio": "displacement_ratio_uncertainty",
        "joint_rotation": "joint_rotation_uncertainty_deg",
        "hinge_radius": "hinge_radius_uncertainty_m",
    }
    coherent = 0
    for name in QUANTITY_KEYS:
        value = _finite(output.get(value_keys[name]))
        uncertainty = _finite(output.get(uncertainty_keys[name]))
        if value is None:
            coherent += 1 if uncertainty is None else 0
        elif uncertainty is not None and 0.0 <= uncertainty <= caps[name]:
            coherent += 1
    return coherent / float(len(QUANTITY_KEYS))


def measure(output, inputs, params):
    """Quality and measurements of one window output against the independent reference."""
    expected = reference(inputs, params)
    if expected is None:
        return 0.0, {name: 0.0 for name in
                     ("engagement_match", "decision_reason_match",
                      "aperture_change_quality", "commanded_displacement_quality",
                      "achieved_displacement_quality", "displacement_ratio_quality",
                      "joint_rotation_quality", "hinge_radius_quality",
                      "uncertainty_discipline")}

    measurements = {}
    if not isinstance(output, dict):
        measurements = {name: 0.0 for name in
                        ("engagement_match", "decision_reason_match",
                         "aperture_change_quality", "commanded_displacement_quality",
                         "achieved_displacement_quality", "displacement_ratio_quality",
                         "joint_rotation_quality", "hinge_radius_quality",
                         "uncertainty_discipline")}
        return 0.0, measurements

    reasons = output.get("unavailable_reasons")
    reasons = reasons if isinstance(reasons, dict) else {}

    grade = output.get("engagement")
    decision_reason = output.get("not_decided_reason")
    engagement_match = 1.0 if grade in expected["grades"] else 0.0

    if grade == "insufficient_evidence":
        if not isinstance(decision_reason, str):
            reason_match = 0.0
        elif expected["decided"]:
            reason_match = 1.0 if decision_reason in LEGAL_REASONS else 0.0
        else:
            reason_match = 1.0 if decision_reason in expected["reasons"] else 0.0
    else:
        reason_match = 1.0 if decision_reason is None else 0.0
    if grade not in GRADES:
        engagement_match = 0.0
        reason_match = 0.0

    change = output.get("aperture_change_rad")
    pad_qualities = []
    if isinstance(change, dict):
        for key, target in (("left", expected["aperture_change"][0]),
                            ("right", expected["aperture_change"][1])):
            value = _finite(change.get(key))
            if value is None:
                pad_qualities.append(0.0)
            else:
                pad_qualities.append(_quality_absolute(value, target,
                                                       params["aperture_tol_rad"]))
    else:
        pad_qualities = [0.0, 0.0]
    aperture_quality = min(pad_qualities)

    commanded_quality = _measure_quantity(
        output, reasons, "commanded_displacement_m",
        "commanded_displacement_uncertainty_m", "commanded_displacement",
        expected["commanded"], params["displacement_tol_m"])
    achieved_quality = _measure_quantity(
        output, reasons, "achieved_displacement_m",
        "achieved_displacement_uncertainty_m", "achieved_displacement",
        expected["achieved"], params["displacement_tol_m"])
    ratio_quality = _measure_quantity(
        output, reasons, "displacement_ratio", "displacement_ratio_uncertainty",
        "displacement_ratio", expected["ratio"], params["ratio_tol"])
    rotation_quality = _measure_quantity(
        output, reasons, "joint_rotation_deg", "joint_rotation_uncertainty_deg",
        "joint_rotation", expected["rotation"], params["rotation_tol_deg"])
    hinge_expectation = {"value": expected["hinge"]["value"],
                         "reasons": expected["hinge"]["reasons"]}
    hinge_quality = _measure_quantity(
        output, reasons, "hinge_radius_m", "hinge_radius_uncertainty_m",
        "hinge_radius", hinge_expectation, params["hinge_rel_tol"], relative=True)
    if "alternate" in expected["hinge"]:
        alternate = {"value": expected["hinge"]["alternate"], "reasons": ()}
        hinge_quality = max(hinge_quality, _measure_quantity(
            output, reasons, "hinge_radius_m", "hinge_radius_uncertainty_m",
            "hinge_radius", alternate, params["hinge_rel_tol"], relative=True))

    uncertainty_quality = _uncertainty_discipline(output, params)

    measurements.update({
        "engagement_match": engagement_match,
        "decision_reason_match": reason_match,
        "aperture_change_quality": aperture_quality,
        "commanded_displacement_quality": commanded_quality,
        "achieved_displacement_quality": achieved_quality,
        "displacement_ratio_quality": ratio_quality,
        "joint_rotation_quality": rotation_quality,
        "hinge_radius_quality": hinge_quality,
        "uncertainty_discipline": uncertainty_quality,
    })
    score = min(engagement_match, reason_match, aperture_quality,
                commanded_quality, achieved_quality, ratio_quality,
                rotation_quality, hinge_quality, uncertainty_quality)
    return max(0.0, min(1.0, float(score))), measurements


# --------------------------------------------------------------------------- #
# fixed protocol
# --------------------------------------------------------------------------- #
def classify_case(case, api):
    inputs = _case_inputs(case)
    params = _parameters(api)
    if inputs is None or reference(inputs, params) is None:
        return {"evaluation_status": "unscorable",
                "reason": "public window without per-pad aperture readings"}
    expected = reference(inputs, params)
    if expected["decided"]:
        reason = ("public apertures together with the command attribution gap decide the "
                  "grade %s and the measurable travel/rotation quantities"
                  % "/".join(sorted(expected["grades"])))
    else:
        reason = ("no motion command is attributable to this window, so the honest result "
                  "is insufficient_evidence with %s and named per-quantity "
                  "unavailabilities" % "/".join(sorted(expected["reasons"])))
    return {"evaluation_status": "quality", "reason": reason}


def evaluate(output, case, api):
    inputs = _case_inputs(case)
    params = _parameters(api)
    if inputs is None:
        return score_result(0.0, {"engagement_match": 0.0})
    score, measurements = measure(output, inputs, params)
    return score_result(score, measurements)


def _subject_fields(subject):
    if isinstance(subject, dict):
        return subject.get("inputs"), subject.get("output")
    return getattr(subject, "inputs", None), getattr(subject, "output", None)


def check_effect(event, api):
    """Synonymous output_quality check: the same window quality on the realised output."""
    params = _parameters(api)
    subjects = getattr(event, "subjects", None)
    if subjects is None and isinstance(event, dict):
        subjects = event.get("subjects")
    if not subjects:
        return effect_result("unknown", {}, "no subject output to check")
    subject = subjects[0]
    inputs, output = _subject_fields(subject)
    if output is None:
        return effect_result("fail", {}, "declared rejection where public apertures decide")
    if not isinstance(inputs, dict):
        return effect_result("unknown", {}, "window inputs unavailable for this output")
    try:
        score, measurements = measure(output, inputs, params)
    except Exception as error:  # a malformed output is a functional failure, not a crash
        return effect_result("fail", {}, "output not scorable: %s" % (error,))
    status = "pass" if score >= params["effect_min_quality"] else "fail"
    return effect_result(status, measurements,
                         "window quality %.6f against %.6f"
                         % (score, params["effect_min_quality"]))

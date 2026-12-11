"""Independent scoring of the graded pinch / articulated engagement estimate.

Every expectation below is a mechanical relation on the public window alone:

  * per-pad aperture of the two Lift2 finger joints with the published
    mechanical closed (0.0 rad, 0.0015 rad noise floor) and open (about
    0.044 rad, 0.0435 rad parked) limits,
  * the commanded TCP target against the one measured TCP pose of the window,
  * the two segmented door-panel estimates of the window.

Nothing from the incumbent tool, from the recorded execution outcome, or from
hidden simulator/contact state enters the expectations, so the critic can be
used to judge any revision of the estimator.  Distances are metres, apertures
and quaternions follow the published interface, angles are degrees only where
the output schema asks for degrees.
"""

import math

REQUIRED_KEYS = ("engagement",
                 "not_decided_reason",
                 "aperture_change_rad",
                 "commanded_displacement_m",
                 "achieved_displacement_m",
                 "displacement_ratio",
                 "joint_rotation_deg",
                 "joint_rotation_uncertainty_deg")

# Quantities that no single public window can measure; each must carry its own name.
NULLABLE_KEYS = ("commanded_displacement_m",
                 "achieved_displacement_m",
                 "displacement_ratio",
                 "joint_rotation_deg",
                 "joint_rotation_uncertainty_deg",
                 "hinge_radius_m")

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping",
          "insufficient_evidence")


# --------------------------------------------------------------------------
# parsing helpers (transport tolerant, never raise)
# --------------------------------------------------------------------------
def _finite(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _sequence(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _pair(value):
    items = _sequence(value)
    if items is None or len(items) != 2:
        return None
    left, right = _finite(items[0]), _finite(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _block(value):
    return value if isinstance(value, dict) else None


def _vector(block, key, size):
    data = _block(block)
    if data is None:
        return None
    items = _sequence(data.get(key))
    if items is None or len(items) != size:
        return None
    out = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _gap(block):
    data = _block(block)
    if data is None:
        return None
    return _finite(data.get("gap_public_calls"))


def _wrap_deg(angle):
    if angle is None or not math.isfinite(angle):
        return None
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _yaw_deg_wxyz(quaternion):
    if quaternion is None:
        return None
    norm = math.sqrt(sum(value * value for value in quaternion))
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    w, x, y, z = (value / norm for value in quaternion)
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _distance(a, b):
    if a is None or b is None:
        return None
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


REASON_FIELD = {"commanded_displacement_m": "commanded_displacement_reason",
                "achieved_displacement_m": "achieved_displacement_reason",
                "displacement_ratio": "displacement_ratio_reason",
                "joint_rotation_deg": "joint_rotation_reason",
                "joint_rotation_uncertainty_deg": "joint_rotation_reason",
                "hinge_radius_m": "hinge_radius_reason"}


def _reason(output, key):
    field = REASON_FIELD.get(key, key + "_reason")
    value = output.get(field)
    if isinstance(value, str) and value.strip():
        return value.strip()
    value = output.get(key + "_reason")
    if isinstance(value, str) and value.strip():
        return value.strip()
    table = output.get("unavailable_reasons")
    if isinstance(table, dict):
        value = table.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _param(parameters, key, default):
    table = parameters if isinstance(parameters, dict) else {}
    return float(table.get(key, default))


# --------------------------------------------------------------------------
# expected decision from the public aperture response
# --------------------------------------------------------------------------
def expected_decision(inputs, parameters):
    """Expected (grade, named reason) plus any equally defensible alternative."""
    closed_limit = _param(parameters, "closed_limit_rad", 0.0015)
    open_limit = _param(parameters, "open_limit_rad", 0.0435)
    sane_lo = _param(parameters, "aperture_sane_lo", -1e-6)
    sane_hi = _param(parameters, "aperture_sane_hi", 0.05)

    data = inputs if isinstance(inputs, dict) else {}
    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    info = {"readable": False, "out_of_range": False, "expected": None,
            "reason": None, "alternatives": [], "states": None}

    if start is None or end is None:
        info.update(expected="insufficient_evidence", reason="aperture_unavailable")
        return info
    info["readable"] = True
    if any(value < sane_lo or value > sane_hi for value in start + end):
        info.update(out_of_range=True, expected="insufficient_evidence",
                    reason="contradictory_evidence")
        return info

    def pad_state(aperture):
        if aperture <= closed_limit:
            return "closed"
        if aperture >= open_limit:
            return "open"
        return "loaded"

    state_start = [pad_state(value) for value in start]
    state_end = [pad_state(value) for value in end]
    info["states"] = {"start": state_start, "end": state_end}

    command = _block(data.get("motion_command"))
    has_command = (_vector(command, "target_position_world", 3) is not None)
    held_at_start = any(state == "loaded" for state in state_start)

    expected, reason = None, None
    if state_end.count("closed") == 2:
        expected = "empty_closed"
    elif state_end.count("closed") == 1 and "loaded" in state_end:
        expected = "one_pad_only"
    elif state_end.count("closed") == 1 and "open" in state_end:
        expected = "slipping" if held_at_start else "empty_closed"
    elif "open" in state_end and "loaded" in state_end:
        expected = "one_pad_only"
    elif state_end.count("loaded") == 2:
        expected = "engaged_on_part"
    else:  # both pads parked at the open limit: nothing is held on either pad
        if not has_command:
            expected, reason = "insufficient_evidence", "no_motion_commanded"
        elif held_at_start:
            expected = "slipping"
        else:
            expected, reason = "insufficient_evidence", "no_closure_under_command"

    info["expected"] = expected
    info["reason"] = reason

    # The start reading may itself be the window end (zero-length window): the
    # response then cannot be attributed, which is a second defensible reading
    # next to the decisive end apertures.
    start_gap = _finite(data.get("aperture_start_gap"))
    if start_gap is not None and start_gap <= 0.0:
        info["alternatives"].append(("insufficient_evidence", "contradictory_evidence"))
    return info


def expected_quantities(inputs, parameters):
    """Measurable/imm easurable displacement and rotation quantities of the window."""
    data = inputs if isinstance(inputs, dict) else {}
    tcp = _block(data.get("tcp_reference"))
    command = _block(data.get("motion_command"))
    pose = _vector(tcp, "position_world", 3)
    target = _vector(command, "target_position_world", 3)
    out = {"commanded_m": _distance(pose, target),
           "tcp_gap": _gap(tcp),
           "command_gap": _gap(command)}

    part_start = _block(data.get("part_start"))
    part_end = _block(data.get("part_end"))
    q_start = _vector(part_start, "quaternion_wxyz", 4)
    q_end = _vector(part_end, "quaternion_wxyz", 4)
    gap_start, gap_end = _gap(part_start), _gap(part_end)
    distinct = (q_start is not None and q_end is not None and
                gap_start is not None and gap_end is not None and
                gap_start != gap_end)
    out["rotation_distinct"] = bool(distinct)
    out["rotation_deg"] = None
    if distinct:
        yaw_start, yaw_end = _yaw_deg_wxyz(q_start), _yaw_deg_wxyz(q_end)
        if yaw_start is not None and yaw_end is not None:
            out["rotation_deg"] = _wrap_deg(yaw_end - yaw_start)
    return out


# --------------------------------------------------------------------------
# the one functional measurement used by evaluate and output_quality
# --------------------------------------------------------------------------
def measure(output, inputs, parameters):
    """(score in [0, 1], measurements) for one public window and one output."""
    parameters = parameters if isinstance(parameters, dict) else {}
    e_bad_aperture = _param(parameters, "aperture_change_e_bad_rad", 1e-3)
    e_bad_command = _param(parameters, "commanded_e_bad_m", 2e-3)
    e_bad_rotation = _param(parameters, "rotation_e_bad_deg", 3.0)

    measurements = {}
    if not isinstance(output, dict):
        output = {}

    decision = expected_decision(inputs, parameters)
    quantities = expected_quantities(inputs, parameters)

    # --- 1. engagement label -------------------------------------------------
    reported_grade = output.get("engagement")
    reported_reason = output.get("not_decided_reason")
    accepted = [(decision["expected"], decision["reason"])] + list(decision["alternatives"])
    matched = None
    for grade, reason in accepted:
        if reported_grade == grade:
            matched = (grade, reason)
            break
    label_quality = 1.0 if matched is not None else 0.0

    # --- 2. named decision reason -------------------------------------------
    if matched is None:
        reason_quality = 0.0
    elif matched[1] is None:
        reason_quality = 1.0 if reported_reason in (None,) else 0.5
    else:
        if isinstance(reported_reason, str) and reported_reason.strip():
            reason_quality = 1.0 if reported_reason.strip() == matched[1] else 0.5
        else:
            reason_quality = 0.0

    # --- 3. per-pad aperture change -----------------------------------------
    change = output.get("aperture_change_rad")
    change_left = _finite(change.get("left")) if isinstance(change, dict) else None
    change_right = _finite(change.get("right")) if isinstance(change, dict) else None
    start = _pair((inputs or {}).get("aperture_start_rad")) if isinstance(inputs, dict) else None
    end = _pair((inputs or {}).get("aperture_end_rad")) if isinstance(inputs, dict) else None
    aperture_error = None
    aperture_quality = None
    if start is not None and end is not None:
        if change_left is None or change_right is None:
            aperture_quality = 0.0
        else:
            aperture_error = max(abs(change_left - (end[0] - start[0])),
                                 abs(change_right - (end[1] - start[1])))
            aperture_quality = max(0.0, 1.0 - aperture_error / e_bad_aperture)

    # --- 4. commanded displacement ------------------------------------------
    reported_command = _finite(output.get("commanded_displacement_m"))
    expected_command = quantities["commanded_m"]
    if expected_command is None:
        commanded_quality = 1.0 if (reported_command is None and
                                    _reason(output, "commanded_displacement_m")) else 0.0
    elif reported_command is None:
        commanded_quality = 1.0 if _reason(output, "commanded_displacement_m") else 0.0
    elif abs(reported_command - expected_command) <= e_bad_command:
        commanded_quality = 1.0
    else:
        commanded_quality = 0.0

    # --- 5./6. achieved travel and ratio (never measurable in one window) ----
    reported_achieved = _finite(output.get("achieved_displacement_m"))
    if reported_achieved is None:
        achieved_quality = 1.0 if _reason(output, "achieved_displacement_m") else 0.0
    else:
        achieved_quality = 0.0
    reported_ratio = _finite(output.get("displacement_ratio"))
    if reported_ratio is None:
        ratio_quality = 1.0 if _reason(output, "displacement_ratio") else 0.0
    else:
        ratio_quality = 0.0

    # --- 7. articulated rotation --------------------------------------------
    reported_rotation = _finite(output.get("joint_rotation_deg"))
    reported_uncertainty = _finite(output.get("joint_rotation_uncertainty_deg"))
    expected_rotation = quantities["rotation_deg"]
    if expected_rotation is None:
        if reported_rotation is None:
            rotation_quality = 1.0 if _reason(output, "joint_rotation_deg") else 0.0
        else:
            rotation_quality = 0.0   # a number from one part estimate is fabricated
    elif reported_rotation is None:
        rotation_quality = 0.5 if _reason(output, "joint_rotation_deg") else 0.0
    else:
        error = abs(_wrap_deg(reported_rotation - expected_rotation))
        if (error <= e_bad_rotation and reported_uncertainty is not None and
                reported_uncertainty >= 0.0):
            rotation_quality = 1.0
        elif error <= e_bad_rotation and reported_uncertainty is None:
            rotation_quality = 0.5
        else:
            rotation_quality = 0.0

    # --- 8. every unmeasurable quantity carries its own name -----------------
    defects = 0
    for key in NULLABLE_KEYS:
        if key not in output and key == "hinge_radius_m":
            continue
        value = output.get(key)
        named = _reason(output, key)
        if value is None:
            if not named:
                defects += 1
        elif named:
            defects += 1   # a measured number must not also claim unavailability
    if (reported_rotation is None) != (reported_uncertainty is None):
        defects += 1
    discipline = 1.0 if defects == 0 else 0.0

    components = {"engagement_label_quality": label_quality,
                  "decision_reason_quality": reason_quality,
                  "commanded_displacement_quality": commanded_quality,
                  "achieved_displacement_discipline": achieved_quality,
                  "displacement_ratio_discipline": ratio_quality,
                  "joint_rotation_quality": rotation_quality,
                  "unmeasurable_name_discipline": discipline}
    if aperture_quality is not None:
        components["aperture_change_quality"] = aperture_quality

    score = min(components.values()) if components else 0.0
    measurements.update({name: float(value) for name, value in components.items()})
    measurements.update({
        "aperture_change_error_rad": aperture_error,
        "commanded_displacement_expected_m": expected_command,
        "joint_rotation_expected_deg": expected_rotation,
        "window_readable": 1.0 if decision["readable"] else 0.0,
        "window_out_of_range": 1.0 if decision["out_of_range"] else 0.0,
        "rotation_measurable": 1.0 if quantities["rotation_distinct"] else 0.0,
        "expected_engagement": decision["expected"],
        "expected_reason": decision["reason"],
        "score": float(score),
    })
    return float(score), measurements


# --------------------------------------------------------------------------
# fixed critic interfaces
# --------------------------------------------------------------------------
def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    data = inputs if isinstance(inputs, dict) else {}
    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "the public window carries no readable per-pad aperture pair"}
    return {"evaluation_status": "quality",
            "reason": ("public per-pad aperture window with the commanded TCP target, "
                       "one measured TCP pose and the door-panel estimates; every "
                       "expectation is a mechanical relation on these public inputs")}


def evaluate(output, case, api):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    score, measurements = measure(output, inputs, api.parameters)
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no returned subject output to grade"}
    subject = subjects[0]
    parameters = api.parameters
    score, measurements = measure(subject.output, subject.inputs, parameters)
    threshold = _param(parameters, "effect_min_quality", 0.9)
    status = "pass" if score >= threshold else "fail"
    decision = measurements.get("expected_engagement")
    reason = ("window decided as " + str(decision) if status == "pass"
              else "the estimate does not decide/report this window as the public aperture "
                   "response, the commanded pair and the part estimates require")
    return {"status": status, "measurements": measurements, "reason": reason}

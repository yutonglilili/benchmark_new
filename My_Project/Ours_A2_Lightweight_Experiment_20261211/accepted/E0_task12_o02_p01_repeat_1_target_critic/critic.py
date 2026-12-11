"""Independent critic for the revised pinch / articulated-window estimator (p01).

Ground truth is derived only from the decoded public window inputs, never from a
candidate's own claims:

* engagement        <- the physical pad states at the window end, read from the two
                       finger apertures against the published mechanical limits
                       (>= 0.0435 rad parked at the open limit, <= 0.0015 rad at the
                       mechanical closed limit), together with the window-start pad
                       states that separate "never touched" from "released".
                       A command recorded at the window start is fully attributable:
                       the aperture response is what decides, not the gap ordering.
* aperture change   <- end - start per pad, radians.
* pad state         <- parked_open / at_closed_limit / contact of each pad at the end.
* commanded travel  <- |motion_command.target_position_world - tcp_reference.position_world|,
                       metres, world frame.
* achieved travel   <- |tcp_end.position_world - tcp_reference.position_world| only when a
                       second TCP sample strictly later than the reference exists.
* articulated angle <- signed yaw(part_end) - yaw(part_start) about world +Z, quaternion
                       WXYZ, wrapped to (-180, 180] degrees, only when two ordered part
                       observations exist, plus an honest uncertainty in degrees.

A quantity without independent evidence must be null AND carry a named reason; a
fabricated number (including a fabricated zero) loses that quantity's credit.  An
honest refusal is never rewarded as a decision, and formatting/non-emptiness alone
earns no grade credit.
"""

import math

DEFAULT_PARAMETERS = {
    # published mechanical limits of the Lift2 finger joints (radians)
    "open_limit_rad": 0.0435,
    "closed_limit_rad": 0.0015,
    "sane_min_rad": -1.0e-6,
    "sane_max_rad": 0.0500,
    # tolerances of the independent comparisons
    "aperture_scale_rad": 2.0e-4,
    "displacement_scale_m": 2.0e-3,
    "ratio_scale": 0.05,
    "rotation_scale_deg": 1.5,
    "rotation_uncertainty_max_deg": 10.0,
    "ratio_min_commanded_m": 1.0e-3,
    "zero_motion_m": 1.0e-6,
    # frozen weights of the functional score
    "weight_grade": 0.34,
    "weight_aperture": 0.14,
    "weight_pads": 0.08,
    "weight_displacement": 0.18,
    "weight_unavailable": 0.16,
    "weight_reason": 0.10,
    # functional pass level used by the output_quality checker
    "effect_pass_score": 0.80,
}

QUANTITIES = ("commanded_displacement_m", "achieved_displacement_m",
              "displacement_ratio", "joint_rotation_deg")


# --------------------------------------------------------------------------- parse
def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _nonneg_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _seq(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _block(value, position_key, quaternion_key):
    if not isinstance(value, dict):
        return None
    position = _seq(value.get(position_key), 3)
    quaternion = _seq(value.get(quaternion_key), 4)
    if position is None or quaternion is None:
        return None
    return {"position": position, "quaternion": quaternion,
            "gap": _nonneg_int(value.get("gap_public_calls"))}


def _case_inputs(case):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError("case inputs unavailable")
    return inputs


def _window(inputs):
    return {
        "arm": inputs.get("arm"),
        "start": _seq(inputs.get("aperture_start_rad"), 2),
        "end": _seq(inputs.get("aperture_end_rad"), 2),
        "start_gap": _nonneg_int(inputs.get("aperture_start_gap")),
        "tcp_ref": _block(inputs.get("tcp_reference"), "position_world", "quaternion_xyzw"),
        "tcp_end": _block(inputs.get("tcp_end"), "position_world", "quaternion_xyzw"),
        "cmd": _block(inputs.get("motion_command"), "target_position_world",
                      "target_quaternion_wxyz"),
        "part_start": _block(inputs.get("part_start"), "center_world", "quaternion_wxyz"),
        "part_end": _block(inputs.get("part_end"), "center_world", "quaternion_wxyz"),
    }


# ------------------------------------------------------------------------ geometry
def _distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _yaw_deg(quaternion):
    """Signed yaw about world +Z of a WXYZ quaternion, degrees."""
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _sigmoid_score(error, scale):
    if scale <= 0.0:
        raise ValueError("scale must be positive")
    return 1.0 / (1.0 + (abs(error) / scale) ** 2)


# ---------------------------------------------------------------- expected window
def _pad_state(aperture, p):
    if aperture >= p["open_limit_rad"]:
        return "parked_open"
    if aperture <= p["closed_limit_rad"]:
        return "at_closed_limit"
    return "contact"


def _in_sane(pair, p):
    return all(p["sane_min_rad"] <= value <= p["sane_max_rad"] for value in pair)


def _no_motion(window, p):
    command = window["cmd"]
    if command is None or command["gap"] is None:
        return True
    reference = window["tcp_ref"]
    if reference is not None:
        if _distance(reference["position"], command["position"]) <= p["zero_motion_m"]:
            return True
    return False


def _decide(window, p):
    """Independent expected decision as a list of acceptable alternatives.

    Each alternative: grade, reasons (empty = the grade is decided and no refusal
    reason may be reported), partial (other grades that are defensible but less
    precise), why.
    """
    start, end = window["start"], window["end"]
    if start is None or end is None:
        return [dict(grade="insufficient_evidence", reasons=["aperture_unavailable"], why="reading absent")]
    if not _in_sane(start, p) or not _in_sane(end, p):
        return [dict(grade="insufficient_evidence",
                     reasons=["aperture_unavailable", "contradictory_evidence"], why="out-of-range reading")]
    if window["start_gap"] is not None and window["start_gap"] < 1:
        return [dict(grade="insufficient_evidence", reasons=["contradictory_evidence"],
                     why="start reading at the window end: no response window")]
    if _no_motion(window, p):
        return [dict(grade="insufficient_evidence", reasons=["no_motion_commanded"],
                     why="no attributable commanded motion")]

    state_start = [_pad_state(value, p) for value in start]
    state_end = [_pad_state(value, p) for value in end]
    deflected = [state != "parked_open" for state in state_start]
    open_n = state_end.count("parked_open")
    closed_n = state_end.count("at_closed_limit")
    contact_n = state_end.count("contact")

    if contact_n == 2:
        return [dict(grade="engaged_on_part", reasons=[],
                     why="both pads deflected away from both limits")]
    if closed_n == 2:
        return [dict(grade="empty_closed", reasons=[],
                     why="both pads at the mechanical closed limit")]
    if open_n == 2:
        if all(deflected):
            return [dict(grade="slipping", reasons=[],
                         why="prior bilateral deflection released back to the open limit")]
        if any(deflected):
            return [dict(grade="slipping", reasons=[],
                         partial={"one_pad_only": 0.5},
                         why="one pad released to the open limit during the pull"),
                    dict(grade="one_pad_only", reasons=[], partial={"slipping": 0.5},
                         why="one pad never touched, one released")]
        return [dict(grade="empty_closed", reasons=[],
                     partial={"insufficient_evidence": 0.0},
                     why="neither pad ever left the open limit under a recorded command"),
                dict(grade="insufficient_evidence", reasons=["no_closure_commanded"],
                     why="a recorded command with no closure on either pad")]
    if contact_n == 1 and open_n == 1:
        open_index = state_end.index("parked_open")
        if deflected[open_index]:
            return [dict(grade="slipping", reasons=[],
                         partial={"one_pad_only": 0.5},
                         why="the parked pad released a prior contact during the pull"),
                    dict(grade="one_pad_only", reasons=[],
                         why="one pad carries material, the other is open")]
        return [dict(grade="one_pad_only", reasons=[],
                     why="one pad deflected, the other never left its open limit")]
    if contact_n == 1 and closed_n == 1:
        return [dict(grade="one_pad_only", reasons=[],
                     why="one pad carries material, the other closed on nothing")]
    if open_n == 1 and closed_n == 1:
        return [dict(grade="empty_closed", reasons=[],
                     partial={"one_pad_only": 0.5},
                     why="one pad closed on nothing, the other never left the open limit")]
    return [dict(grade="insufficient_evidence", reasons=["contradictory_evidence"],
                 why="unclassified end state")]


def _grade_reason_credit(grade, reason, alternatives):
    """Credit of the reported (grade, not_decided_reason) pair."""
    if grade is not None:
        for alternative in alternatives:
            if grade == alternative["grade"]:
                if alternative["reasons"]:
                    if isinstance(reason, str) and reason.strip() and reason in alternative["reasons"]:
                        return 1.0, 1.0
                    if isinstance(reason, str) and reason.strip():
                        return 1.0, 0.4
                    return 1.0, 0.0
                return 1.0, (1.0 if reason in (None, "") else 0.0)
    partial = 0.0
    for alternative in alternatives:
        partial = max(partial, alternative.get("partial", {}).get(grade, 0.0))
    return partial, 0.0


# -------------------------------------------------------------- measured quantities
def _expected_commanded(window):
    reference, command = window["tcp_ref"], window["cmd"]
    if reference is None or command is None:
        return None, False
    value = _distance(reference["position"], command["position"])
    required = True
    if (reference["gap"] is not None and command["gap"] is not None
            and reference["gap"] < command["gap"]):
        # the measured pose postdates the command: the reference role is ambiguous
        required = False
    return value, required


def _expected_achieved(window):
    reference, later = window["tcp_ref"], window["tcp_end"]
    if reference is None or later is None:
        return None, False
    if reference["gap"] is None or later["gap"] is None:
        return None, False
    if later["gap"] < reference["gap"]:
        return _distance(reference["position"], later["position"]), True
    return None, False


def _expected_ratio(window, p):
    achieved, achieved_required = _expected_achieved(window)
    commanded, _ = _expected_commanded(window)
    if achieved is None or commanded is None:
        return None, False
    if commanded <= p["ratio_min_commanded_m"]:
        return None, False
    return achieved / commanded, achieved_required


def _expected_rotation(window):
    first, second = window["part_start"], window["part_end"]
    if first is None or second is None:
        return None, False
    if first["gap"] is None or second["gap"] is None or first["gap"] == second["gap"]:
        return None, False
    earlier, later = (first, second) if first["gap"] > second["gap"] else (second, first)
    yaw_early, yaw_late = _yaw_deg(earlier["quaternion"]), _yaw_deg(later["quaternion"])
    if yaw_early is None or yaw_late is None:
        return None, False
    return _wrap_deg(yaw_late - yaw_early), True


def _expected_quantities(window, p):
    commanded, commanded_required = _expected_commanded(window)
    achieved, achieved_required = _expected_achieved(window)
    ratio, ratio_required = _expected_ratio(window, p)
    rotation, rotation_required = _expected_rotation(window)
    return {
        "commanded_displacement_m": (commanded, commanded_required),
        "achieved_displacement_m": (achieved, achieved_required),
        "displacement_ratio": (ratio, ratio_required),
        "joint_rotation_deg": (rotation, rotation_required),
    }


def _quantity_credit(output, quantity, expected, required, scale):
    """Truth credit for one measured quantity; a null is only right when unmeasurable."""
    reported = _num(output.get(quantity))
    if expected is None:
        # nothing independent to compare with: only an honest null is correct
        return 1.0 if reported is None else 0.0
    if reported is None:
        return 1.0 if not required else 0.0
    return _sigmoid_score(reported - expected, scale)


def _uncertainty_credit(output, p):
    rotation = _num(output.get("joint_rotation_deg"))
    if rotation is None:
        return 1.0
    uncertainty = _num(output.get("joint_rotation_uncertainty_deg"))
    if uncertainty is None or uncertainty < 0.0:
        return 0.0
    limit = p["rotation_uncertainty_max_deg"]
    if 0.0 < uncertainty <= limit:
        return 1.0
    if uncertainty <= 2.0 * limit:
        return 0.5
    return 0.0


def _unavailability_credit(output):
    """A null quantity must carry a named reason; a measured one must not."""
    reasons = output.get("unavailable")
    if not isinstance(reasons, dict):
        reasons = {}
    credits = []
    for quantity in QUANTITIES:
        reason = reasons.get(quantity)
        named = isinstance(reason, str) and bool(reason.strip())
        if _num(output.get(quantity)) is None:
            credits.append(1.0 if named else 0.0)
        else:
            credits.append(1.0 if not named else 0.6)
    return sum(credits) / len(credits)


def _aperture_credit(output, expected):
    block = output.get("aperture_change_rad")
    if not isinstance(block, dict):
        return 0.0
    credits = []
    for index, key in enumerate(("left", "right")):
        reported = _num(block.get(key))
        credits.append(0.0 if reported is None
                       else _sigmoid_score(reported - expected[index], DEFAULT_PARAMETERS["aperture_scale_rad"]))
    return sum(credits) / len(credits)


def _pad_credit(output, expected_states):
    block = output.get("per_pad")
    if not isinstance(block, dict):
        return 0.0
    credits = []
    for key, state in zip(("left", "right"), expected_states):
        pad = block.get(key)
        reported = pad.get("state") if isinstance(pad, dict) else None
        credits.append(1.0 if reported == state else 0.0)
    return sum(credits) / len(credits)


# --------------------------------------------------------------------------- score
def _parameters(api):
    merged = dict(DEFAULT_PARAMETERS)
    parameters = getattr(api, "parameters", None) if api is not None else None
    if isinstance(parameters, dict):
        for key, value in parameters.items():
            if key in merged and isinstance(value, (int, float)) and not isinstance(value, bool):
                merged[key] = float(value)
    return merged


def _score(output, inputs, p, scale_aperture=None):
    window = _window(inputs)
    if not isinstance(output, dict):
        output = {}
    scale_aperture = scale_aperture or p["aperture_scale_rad"]

    alternatives = _decide(window, p)
    grade = output.get("engagement")
    grade_credit, reason_credit = _grade_reason_credit(
        grade if isinstance(grade, str) else None, output.get("not_decided_reason"), alternatives)

    start, end = window["start"], window["end"]
    if start is not None and end is not None:
        expected_change = [end[0] - start[0], end[1] - start[1]]
        expected_states = [_pad_state(value, p) for value in end]
        block = output.get("aperture_change_rad")
        if isinstance(block, dict):
            credits = []
            for index, key in enumerate(("left", "right")):
                reported = _num(block.get(key))
                credits.append(0.0 if reported is None
                               else _sigmoid_score(reported - expected_change[index], scale_aperture))
            aperture_credit = sum(credits) / len(credits)
        else:
            aperture_credit = 0.0
        pad_credit = _pad_credit(output, expected_states)
    else:
        aperture_credit = 0.0
        pad_credit = 0.0

    expected = _expected_quantities(window, p)
    displacement_credit = (
        0.5 * _quantity_credit(output, "commanded_displacement_m",
                               *expected["commanded_displacement_m"], p["displacement_scale_m"])
        + 0.3 * _quantity_credit(output, "achieved_displacement_m",
                                 *expected["achieved_displacement_m"], p["displacement_scale_m"])
        + 0.1 * _quantity_credit(output, "displacement_ratio",
                                 *expected["displacement_ratio"], p["ratio_scale"])
        + 0.1 * (_quantity_credit(output, "joint_rotation_deg",
                                  *expected["joint_rotation_deg"], p["rotation_scale_deg"])
                 * _uncertainty_credit(output, p)))

    unavailable_credit = _unavailability_credit(output)

    score = (p["weight_grade"] * grade_credit
             + p["weight_aperture"] * aperture_credit
             + p["weight_pads"] * pad_credit
             + p["weight_displacement"] * displacement_credit
             + p["weight_unavailable"] * unavailable_credit
             + p["weight_reason"] * reason_credit)
    score = max(0.0, min(1.0, float(score)))
    measurements = {
        "window_score": score,
        "grade_credit": float(grade_credit),
        "decision_reason_credit": float(reason_credit),
        "aperture_change_credit": float(aperture_credit),
        "pad_state_credit": float(pad_credit),
        "displacement_credit": float(displacement_credit),
        "unavailability_credit": float(unavailable_credit),
    }
    return score, measurements, alternatives


def evaluate(output, case, api):
    p = _parameters(api)
    inputs = _case_inputs(case)
    score, measurements, _ = _score(output, inputs, p)
    return {"score": score, "measurements": measurements}


# ------------------------------------------------------------------- effect / case
def check_effect(event, api):
    p = _parameters(api)
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {}, "reason": "no subject output bound"}
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    if not isinstance(inputs, dict) or not isinstance(output, dict):
        return {"status": "unknown", "measurements": {}, "reason": "subject inputs/output unavailable"}
    score, measurements, alternatives = _score(output, inputs, p)
    wanted = alternatives[0]
    decided = not wanted["reasons"]
    passed = (measurements["grade_credit"] >= 1.0 and score >= p["effect_pass_score"]
              and measurements["unavailability_credit"] >= 0.75)
    reason = ("decided grade %r matches the public aperture response (score %.3f)"
              % (output.get("engagement"), score) if passed else
              ("grade %r does not match the expected %s response: %s (score %.3f)"
               % (output.get("engagement"), "decided" if decided else "named-refusal",
                  wanted["why"], score)))
    return {"status": "pass" if passed else "fail", "measurements": measurements, "reason": reason}


def classify_case(case, api):
    inputs = _case_inputs(case)
    start = _seq(inputs.get("aperture_start_rad"), 2)
    end = _seq(inputs.get("aperture_end_rad"), 2)
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "the public window does not carry both finger apertures, so no "
                          "independent aperture response exists to grade against"}
    if inputs.get("motion_command") is None and inputs.get("tcp_reference") is None:
        return {"evaluation_status": "unscorable",
                "reason": "neither commanded target nor measured TCP pose is published for this "
                          "window, so the commanded-motion precondition cannot be judged"}
    return {"evaluation_status": "quality",
            "reason": "both pad apertures at window start and end plus the public commanded-motion "
                      "context are available, so the engagement decision and every measured "
                      "quantity have independent public evidence"}

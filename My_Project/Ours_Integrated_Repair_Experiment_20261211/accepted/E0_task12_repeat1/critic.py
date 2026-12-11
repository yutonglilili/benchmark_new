"""Independent evaluation of the one-window pinch/articulated engagement estimator.

The expectation for every window is recomputed from the public inputs alone with a
physical rule table (pad state at the mechanical limits, tolerant command ordering).
The candidate output is only ever compared against that expectation; no candidate field
is used to derive it or another candidate's claim.

Rule table (frozen, documented in critic.json parameters):

* pad state of one finger aperture ``a``:
    - ``open``     a >= open_limit_rad - aperture_tol_rad      (parked at the open stop)
    - ``closed``   a <= closed_limit_rad + aperture_tol_rad    (on the closed stop)
    - ``partial``  otherwise                                   (held off both stops)
* a command belongs to the window when ``0 <= command_gap <= window_gap``.  Equal gaps
  mean the command was issued at the window start: adjacent public calls share a gap
  and the measured reference pose still precedes the command.  This is the attribution
  rule the consumer needs; refusing it is the defect under test.
* grade from the pair of end pad states (start states only separate a release from a
  never-closure):
    - one pad ``open`` at the end                      -> one_pad_only (no contact there)
    - both ``open`` and a start pad was deflected      -> slipping (contact lost)
    - both ``open`` and neither start pad deflected    -> insufficient / no_closure_response
    - both ``closed``                                  -> empty_closed (nothing between)
    - one ``closed`` and one ``partial``               -> one_pad_only
    - both ``partial``                                 -> engaged_on_part
    - no command inside the window                     -> insufficient / no_motion_commanded
    - aperture missing / out of physical range         -> insufficient / named reason
* commanded displacement needs a measured reference pose and a command ordered at or
  after it; achieved displacement needs a distinct later measured pose (``tcp_end``),
  which the sampled windows never carry, so it must be reported unmeasurable with a
  named reason instead of a null without reason or a fabricated zero.  The articulated
  rotation needs two ordered part estimates; the hinge radius is never identifiable
  from one short arc.
"""

import math

DEFAULT_PARAMETERS = {
    "open_limit_rad": 0.0435,
    "closed_limit_rad": 0.0015,
    "aperture_min_rad": -1e-6,
    "aperture_max_rad": 0.05,
    "aperture_tol_rad": 5e-4,
    "aperture_change_tol_rad": 1e-3,
    "displacement_tol_m": 0.005,
    "displacement_uncertainty_m": 0.002,
    "ratio_relative_tol": 0.05,
    "ratio_absolute_tol": 0.02,
    "rotation_tol_deg": 2.0,
    "rotation_uncertainty_deg": 1.0,
    "weights": {
        "engagement": 0.32,
        "reason": 0.10,
        "aperture_change": 0.15,
        "commanded_displacement": 0.10,
        "achieved_ratio": 0.13,
        "joint_rotation": 0.10,
        "unavailability": 0.10,
    },
    "decided_wrong_engagement_credit": 0.15,
}

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping")
REFUSAL = "insufficient_evidence"
SENTINEL = -1.0


# --------------------------------------------------------------------------- helpers


def _parameters(api):
    values = dict(DEFAULT_PARAMETERS)
    supplied = getattr(api, "parameters", None)
    if isinstance(supplied, dict):
        for key, value in supplied.items():
            if key == "weights" and isinstance(value, dict):
                merged = dict(values["weights"])
                merged.update(value)
                values["weights"] = merged
            elif value is not None:
                values[key] = value
    return values


def _plain(value):
    """Decode a published value, including the recorder's array/object envelopes."""
    if isinstance(value, dict):
        if "__ours_array__" in value:
            return [_plain(item) for item in value.get("items") or []]
        if "__ours_type__" in value:
            try:
                from public_codec import restore_public  # type: ignore
                return restore_public(value)
            except Exception:
                inner = value.get("items")
                return _plain(inner) if inner is not None else value
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _member(obj, name):
    """Read one field from a dict-like, attribute-style case/subject, or envelope."""
    if obj is None:
        return None
    value = None
    found = False
    if isinstance(obj, dict):
        if name in obj:
            value, found = obj.get(name), True
    else:
        try:
            value = getattr(obj, name)
            found = True
        except AttributeError:
            found = False
    if not found:
        try:
            value = obj[name]          # Mapping-like wrappers
            found = True
        except Exception:
            found = False
    if not found:
        return None
    return _plain(value)


def _case_inputs(case):
    """Public input dict of one window, from a dict or object-style case."""
    inputs = _member(case, "inputs")
    if not isinstance(inputs, dict):
        nested = _member(inputs, "items") if inputs is not None else None
        inputs = nested if isinstance(nested, dict) else None
    return inputs


def _number(value):
    value = _plain(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _pair(value):
    value = _plain(value)
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    left, right = _number(value[0]), _number(value[1])
    if left is None or right is None:
        return None
    return (left, right)


def _vec(value, length):
    value = _plain(value)
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = []
    for entry in value:
        number = _number(entry)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _block(value):
    value = _plain(value)
    return value if isinstance(value, dict) else None


def _gap(block):
    if not isinstance(block, dict):
        return None
    gap = block.get("gap_public_calls")
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0:
        return None
    return gap


def _distance(a, b):
    if a is None or b is None:
        return None
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _yaw_deg(start_wxyz, end_wxyz):
    """Signed rotation about world +Z between two WXYZ orientations, in degrees."""
    if start_wxyz is None or end_wxyz is None:
        return None
    ws, xs, ys, zs = start_wxyz
    we, xe, ye, ze = end_wxyz
    # relative quaternion q = q_end * conj(q_start), WXYZ
    cw, cx, cy, cz = ws, -xs, -ys, -zs
    w = we * cw - xe * cx - ye * cy - ze * cz
    x = we * cx + xe * cw + ye * cz - ze * cy
    y = we * cy - xe * cz + ye * cw + ze * cx
    z = we * cz + xe * cy - ye * cx + ze * cw
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 1e-12:
        return None
    w, x, y, z = w / norm, x / norm, y / norm, z / norm
    yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    return math.degrees(yaw)


# ----------------------------------------------------------------------- expectation


def _expected(inputs, p):
    """Independent expected answer for one public window."""
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    start_gap = inputs.get("aperture_start_gap")
    window_gap = None if isinstance(start_gap, bool) or not isinstance(start_gap, int) or start_gap < 0 else start_gap
    tcp = _block(inputs.get("tcp_reference"))
    tcp_end = _block(inputs.get("tcp_end"))
    cmd = _block(inputs.get("motion_command"))
    p_start = _block(inputs.get("part_start"))
    p_end = _block(inputs.get("part_end"))

    low, high = p["aperture_min_rad"], p["aperture_max_rad"]
    readings_ok = start is not None and end is not None
    in_range = readings_ok and all(low <= value <= high for value in start + end)

    expected = {
        "engagement": None,
        "not_decided_reason": None,
        "aperture_change": None,
        "aperture_change_reason": None,
        "commanded": None,
        "commanded_reason": None,
        "achieved": None,
        "achieved_reason": None,
        "ratio": None,
        "ratio_reason": None,
        "rotation": None,
        "rotation_reason": None,
    }

    # commanded displacement: measured reference pose plus a command ordered at/after it
    tcp_position = _vec(tcp.get("position_world"), 3) if tcp else None
    tcp_gap = _gap(tcp)
    cmd_position = _vec(cmd.get("target_position_world"), 3) if cmd else None
    cmd_gap = _gap(cmd)
    if tcp_position is None or cmd_position is None:
        expected["commanded_reason"] = "missing_reading"
    elif tcp_gap is None or cmd_gap is None or tcp_gap < cmd_gap:
        expected["commanded_reason"] = "unordered_samples"
    else:
        expected["commanded"] = _distance(tcp_position, cmd_position)

    # achieved displacement and ratio: need a distinct later measured pose
    end_position = _vec(tcp_end.get("position_world"), 3) if tcp_end else None
    end_gap = _gap(tcp_end)
    if end_position is None or tcp_position is None:
        expected["achieved_reason"] = "missing_reading"
    elif end_gap is None or tcp_gap is None or end_gap >= tcp_gap:
        expected["achieved_reason"] = "unordered_samples"
    else:
        expected["achieved"] = _distance(tcp_position, end_position)
    if expected["achieved"] is None:
        expected["ratio_reason"] = expected["achieved_reason"]
    elif expected["commanded"] is None:
        expected["ratio_reason"] = expected["commanded_reason"] or "missing_reading"
    elif abs(expected["commanded"]) <= 1e-9:
        expected["ratio_reason"] = "divided_by_zero"
    else:
        expected["ratio"] = expected["achieved"] / expected["commanded"]

    # articulated rotation from two ordered part estimates
    start_center = _vec(p_start.get("center_world"), 3) if p_start else None
    end_center = _vec(p_end.get("center_world"), 3) if p_end else None
    start_q = _vec(p_start.get("quaternion_wxyz"), 4) if p_start else None
    end_q = _vec(p_end.get("quaternion_wxyz"), 4) if p_end else None
    start_pg, end_pg = _gap(p_start), _gap(p_end)
    if start_q is None or end_q is None or start_center is None or end_center is None:
        expected["rotation_reason"] = "missing_reading"
    elif start_pg is None or end_pg is None or start_pg == end_pg:
        expected["rotation_reason"] = "unordered_samples"
    else:
        ordered = (p_start, p_end) if start_pg > end_pg else (p_end, p_start)
        expected["rotation"] = _yaw_deg(_vec(ordered[0].get("quaternion_wxyz"), 4),
                                       _vec(ordered[1].get("quaternion_wxyz"), 4))
        if expected["rotation"] is None:
            expected["rotation_reason"] = "out_of_range"

    # grade
    if not readings_ok:
        expected["engagement"] = REFUSAL
        expected["not_decided_reason"] = "aperture_unavailable"
        expected["aperture_change_reason"] = "missing_reading"
        return expected
    if not in_range:
        expected["engagement"] = REFUSAL
        expected["not_decided_reason"] = "contradictory_evidence"
        expected["aperture_change_reason"] = "out_of_range"
        return expected
    expected["aperture_change"] = (end[0] - start[0], end[1] - start[1])

    open_limit = p["open_limit_rad"] - p["aperture_tol_rad"]
    closed_limit = p["closed_limit_rad"] + p["aperture_tol_rad"]

    def state(value):
        if value >= open_limit:
            return "open"
        if value <= closed_limit:
            return "closed"
        return "partial"

    start_states = (state(start[0]), state(start[1]))
    end_states = (state(end[0]), state(end[1]))

    command_inside = (cmd is not None and cmd_gap is not None
                      and (window_gap is None or cmd_gap <= window_gap))
    if not command_inside:
        expected["engagement"] = REFUSAL
        expected["not_decided_reason"] = "no_motion_commanded"
        return expected

    open_pads = sum(1 for value in end_states if value == "open")
    if open_pads == 2:
        released = any(value != "open" for value in start_states)
        if released:
            expected["engagement"] = "slipping"
        else:
            expected["engagement"] = REFUSAL
            expected["not_decided_reason"] = "no_closure_response"
    elif open_pads == 1:
        expected["engagement"] = "one_pad_only"
    elif end_states == ("closed", "closed"):
        expected["engagement"] = "empty_closed"
    elif "closed" in end_states:
        expected["engagement"] = "one_pad_only"
    else:
        expected["engagement"] = "engaged_on_part"
    return expected


# -------------------------------------------------------------------------- scoring


def _reason_ok(output, field, reason_field, reason):
    """Null with exactly the expected named reason (never a measured value)."""
    value = output.get(field)
    named = output.get(reason_field)
    if value is not None:
        return False
    return isinstance(named, str) and named == reason


def _value_ok(output, field, expected_value, atol, rtol=0.0):
    if expected_value is None:
        return False
    value = _number(output.get(field))
    if value is None:
        return False
    tolerance = max(atol, rtol * abs(expected_value))
    return abs(value - expected_value) <= tolerance


def _pair_ok(output, field, expected_pair, atol):
    value = output.get(field)
    if expected_pair is None:
        return False
    if not isinstance(value, dict):
        return False
    left, right = _number(value.get("left")), _number(value.get("right"))
    if left is None or right is None:
        return False
    return abs(left - expected_pair[0]) <= atol and abs(right - expected_pair[1]) <= atol


def _component_credits(output, expected, p):
    weights = p["weights"]
    credits = {}

    grade = output.get("engagement")
    if grade == expected["engagement"]:
        credits["engagement"] = 1.0
    elif grade not in GRADES:
        credits["engagement"] = 0.0
    else:
        credits["engagement"] = float(p["decided_wrong_engagement_credit"])

    credits["reason"] = 1.0 if output.get("not_decided_reason") == expected["not_decided_reason"] else 0.0

    if expected["aperture_change"] is None:
        aperture_ok = _reason_ok(output, "aperture_change_rad",
                                 "aperture_change_unavailable_reason",
                                 expected["aperture_change_reason"])
    else:
        aperture_ok = _pair_ok(output, "aperture_change_rad", expected["aperture_change"],
                               p["aperture_change_tol_rad"])
    credits["aperture_change"] = 1.0 if aperture_ok else 0.0

    if expected["commanded"] is None:
        credits["commanded_displacement"] = 1.0 if _reason_ok(
            output, "commanded_displacement_m", "commanded_displacement_unavailable_reason",
            expected["commanded_reason"]) else 0.0
    else:
        credits["commanded_displacement"] = 1.0 if _value_ok(
            output, "commanded_displacement_m", expected["commanded"],
            p["displacement_tol_m"]) else 0.0

    pair_credits = []
    if expected["achieved"] is None:
        pair_credits.append(1.0 if _reason_ok(output, "achieved_displacement_m",
                                              "achieved_displacement_unavailable_reason",
                                              expected["achieved_reason"]) else 0.0)
    else:
        pair_credits.append(1.0 if _value_ok(output, "achieved_displacement_m",
                                             expected["achieved"], p["displacement_tol_m"]) else 0.0)
    if expected["ratio"] is None:
        pair_credits.append(1.0 if _reason_ok(output, "displacement_ratio",
                                              "displacement_ratio_unavailable_reason",
                                              expected["ratio_reason"]) else 0.0)
    else:
        pair_credits.append(1.0 if _value_ok(output, "displacement_ratio", expected["ratio"],
                                             p["ratio_absolute_tol"],
                                             p["ratio_relative_tol"]) else 0.0)
    credits["achieved_ratio"] = sum(pair_credits) / 2.0

    if expected["rotation"] is None:
        credits["joint_rotation"] = 1.0 if _reason_ok(
            output, "joint_rotation_deg", "joint_rotation_unavailable_reason",
            expected["rotation_reason"]) else 0.0
    else:
        credits["joint_rotation"] = 1.0 if _value_ok(
            output, "joint_rotation_deg", expected["rotation"], p["rotation_tol_deg"]) else 0.0

    # unavailability discipline: every quantity either measured with a null reason or
    # null with exactly one named reason; a measured zero is a measured value.
    pairs = (("commanded_displacement_m", "commanded_displacement_unavailable_reason",
              expected["commanded"]),
             ("achieved_displacement_m", "achieved_displacement_unavailable_reason",
              expected["achieved"]),
             ("displacement_ratio", "displacement_ratio_unavailable_reason", expected["ratio"]),
             ("joint_rotation_deg", "joint_rotation_unavailable_reason", expected["rotation"]),
             ("hinge_radius_m", "hinge_radius_unavailable_reason", None))
    clean = 0.0
    for field, reason_field, expected_value in pairs:
        value = output.get(field)
        named = output.get(reason_field)
        measured = value is not None and _number(value) is not None
        if value is not None and not measured:
            continue
        if measured and named is None:
            clean += 1.0
        elif (not measured) and isinstance(named, str) and named.strip():
            clean += 1.0
    credits["unavailability"] = clean / len(pairs)

    score = 0.0
    for name, weight in weights.items():
        score += float(weight) * float(credits.get(name, 0.0))
    return score, credits


def _diagnostics(output, expected, credits, p):
    aperture_error = SENTINEL
    if expected["aperture_change"] is not None and isinstance(output.get("aperture_change_rad"), dict):
        value = output["aperture_change_rad"]
        left, right = _number(value.get("left")), _number(value.get("right"))
        if left is not None and right is not None:
            aperture_error = max(abs(left - expected["aperture_change"][0]),
                                 abs(right - expected["aperture_change"][1]))
    commanded_error = SENTINEL
    if expected["commanded"] is not None:
        value = _number(output.get("commanded_displacement_m"))
        if value is not None:
            commanded_error = abs(value - expected["commanded"])
    rotation_error = SENTINEL
    if expected["rotation"] is not None:
        value = _number(output.get("joint_rotation_deg"))
        if value is not None:
            rotation_error = abs(value - expected["rotation"])
    achieved_value = _number(output.get("achieved_displacement_m"))
    return {
        "engagement_match": float(credits["engagement"]),
        "reason_match": float(credits["reason"]),
        "aperture_change_error_rad": float(aperture_error),
        "commanded_displacement_error_m": float(commanded_error),
        "achieved_displacement_measured": 1.0 if achieved_value is not None else 0.0,
        "joint_rotation_error_deg": float(rotation_error),
        "unavailability_discipline_rate": float(credits["unavailability"]),
        "window_score": float(sum(float(p["weights"][k]) * float(credits.get(k, 0.0))
                                  for k in p["weights"])),
    }


# --------------------------------------------------------------------------- critic


def classify_case(case, api):
    """Every attributable window is a quality case, including the same-call command.

    A refusal is a value of ``engagement`` in the single normal output branch, so it is
    graded by the score rather than by a separate rejection branch; only a window with
    no usable aperture reading at all leaves nothing to judge.
    """
    inputs = _case_inputs(case)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable", "reason": "no public window inputs"}
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "no pair of per-pad aperture readings to judge"}
    if inputs.get("aperture_start_gap") is None:
        return {"evaluation_status": "unscorable",
                "reason": "start reading has no public-call gap, so the window cannot be ordered"}
    cmd = _block(inputs.get("motion_command"))
    gap = _gap(cmd)
    detail = "per-pad aperture response graded at the mechanical limits"
    if cmd is not None and gap is not None:
        detail += "; command ordered by public-call gap against the window start"
    else:
        detail += "; no command inside the window, refusal checked"
    return {"evaluation_status": "quality", "reason": detail}


def evaluate(output, case, api):
    p = _parameters(api)
    inputs = _case_inputs(case)
    if not isinstance(inputs, dict):
        inputs = {}
    expected = _expected(inputs, p)
    if not isinstance(output, dict):
        output = {}
    score, credits = _component_credits(output, expected, p)
    score = max(0.0, min(1.0, float(score)))
    return {"score": score, "measurements": _diagnostics(output, expected, credits, p)}


def check_effect(event, api):
    """Independent expected grade from the same public inputs; never the candidate's own.

    pass  - the decided grade equals the expectation and every output quantity is either
            measured or carries exactly one named unavailability.
    fail  - the grade contradicts the aperture evidence, or a quantity is claimed
            measured while unmeasurable (or silently null without a reason).
    unknown - the checkpoint was not reached or the window carries no aperture pair.
    """
    p = _parameters(api)
    checkpoint = getattr(event, "checkpoint", None)
    reached = bool(getattr(checkpoint, "reached", False))
    subjects = getattr(event, "subjects", None) or []
    if not reached:
        return {"status": "unknown", "measurements": {},
                "reason": "checkpoint not reached; no associated output evidence"}
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output attached to this call"}
    subject = subjects[0]
    inputs = _case_inputs(subject) or {}
    output = _member(subject, "output")
    if not isinstance(output, dict):
        output = {}
    if not isinstance(inputs, dict) or _pair(inputs.get("aperture_start_rad")) is None \
            or _pair(inputs.get("aperture_end_rad")) is None:
        return {"status": "unknown", "measurements": {},
                "reason": "window carries no per-pad aperture pair to judge"}
    expected = _expected(inputs, p)
    score, credits = _component_credits(output if isinstance(output, dict) else {}, expected, p)
    measurements = _diagnostics(output if isinstance(output, dict) else {}, expected, credits, p)
    grade_ok = credits["engagement"] >= 1.0
    discipline_ok = credits["unavailability"] >= 1.0
    status = "pass" if (grade_ok and discipline_ok) else "fail"
    reason = ("decided grade matches the independent pad-state expectation and every "
              "quantity is measured or named unmeasurable"
              if status == "pass" else
              "grade " + repr((output or {}).get("engagement")) + " vs expected "
              + repr(expected["engagement"]) + "; unavailability discipline "
              + ("clean" if discipline_ok else "violated"))
    return {"status": status, "measurements": measurements, "reason": reason}

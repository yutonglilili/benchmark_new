"""Independent evaluation of the graded pinch / articulated-motion estimator.

Everything here is computed from the public window inputs only.  The expected
per-pad decode, the expected engagement grade and the expected availability of
each measured quantity follow from the issued physical conventions (mechanical
open/closed limits of the two finger joints, "smaller public-call gap = later
call", one measured TCP pose per window) and are therefore independent of any
candidate output.  No gold output, no hidden contact state and no simulator
state is used.
"""

import math

DEFAULTS = {
    "open_limit_rad": 0.0435,
    "closed_limit_rad": 0.0015,
    "sane_aperture_rad": [-1.0e-6, 0.05],
    "aperture_change_tolerance_rad": 5.0e-4,
    "commanded_displacement_tolerance_m": 2.0e-3,
    "joint_rotation_tolerance_deg": 2.0,
    "command_lookback_calls": 60,
    "fabrication_factor": 0.45,
    "weight_engagement": 0.40,
    "weight_reason": 0.12,
    "weight_pad_decode": 0.14,
    "weight_aperture_change": 0.08,
    "weight_availability": 0.18,
    "weight_commanded": 0.08,
}

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping",
          "no_contact_closure", "insufficient_evidence")
REASONS = (None, "no_motion_commanded", "contradictory_evidence",
           "aperture_unavailable")
QUANTITIES = ("aperture_change", "commanded_displacement",
              "achieved_displacement", "displacement_ratio",
              "joint_rotation", "hinge_radius")


# --- small parsers ---------------------------------------------------------
def _f(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def _vec(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _f(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    raw = block.get("gap_public_calls")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return None
    return raw


def _get(mapping, key):
    return mapping.get(key) if isinstance(mapping, dict) else None


def _named(unavailable, key):
    if not isinstance(unavailable, dict):
        return False
    value = unavailable.get(key)
    return isinstance(value, str) and bool(value.strip())


def _decode(value, params):
    if value is None:
        return "unknown"
    if value >= params["open_limit_rad"]:
        return "open_limit"
    if value <= params["closed_limit_rad"]:
        return "closed_limit"
    return "loaded"


def _params(api):
    merged = dict(DEFAULTS)
    supplied = getattr(api, "parameters", None)
    if isinstance(supplied, dict):
        for key, value in supplied.items():
            if key in merged and value is not None:
                merged[key] = value
    return merged


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    norm = math.sqrt(sum(v * v for v in (w, x, y, z)))
    if norm <= 0.0:
        return None
    w, x, y, z = (v / norm for v in (w, x, y, z))
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


# --- independent expectation ----------------------------------------------
def expectation(inputs, params):
    """Public-input expectation: decided grade, pad decode and availability."""
    data = inputs if isinstance(inputs, dict) else {}
    start = _vec(data.get("aperture_start_rad"), 2)
    end = _vec(data.get("aperture_end_rad"), 2)
    start_gap = _gap({"gap_public_calls": data.get("aperture_start_gap")})

    exp = {"evaluable": False, "grade": "insufficient_evidence",
           "reason": None, "pad": {}, "change": {"left": None, "right": None},
           "commanded_measurable": False, "commanded": None,
           "rotation_measurable": False, "rotation": None,
           "aperture_missing": False}
    if start is None or end is None:
        exp["reason"] = "aperture_unavailable"
        exp["aperture_missing"] = True
        return exp
    lo, hi = params["sane_aperture_rad"]
    if any(v < lo or v > hi for v in start + end):
        exp["reason"] = "contradictory_evidence"
        exp["evaluable"] = True
        return exp
    if start_gap is None or start_gap <= 0:
        # same public call on both ends of the window: no interval at all.
        exp["reason"] = "contradictory_evidence"
        exp["evaluable"] = True
        exp["pad"] = {side: {"start_state": _decode(value, params),
                             "end_state": _decode(value, params),
                             "contact": _decode(value, params) == "loaded"}
                      for side, value in zip(("left", "right"), end)}
        exp["change"] = {"left": 0.0, "right": 0.0}
        return exp

    exp["evaluable"] = True
    exp["change"] = {"left": end[0] - start[0], "right": end[1] - start[1]}
    end_states = [_decode(end[0], params), _decode(end[1], params)]
    start_states = [_decode(start[0], params), _decode(start[1], params)]
    exp["pad"] = {side: {"start_state": start_states[i],
                         "end_state": end_states[i],
                         "contact": end_states[i] == "loaded"}
                  for i, side in enumerate(("left", "right"))}

    command = data.get("motion_command")
    target = _vec(command.get("target_position_world"), 3) if isinstance(command, dict) else None
    cmd_gap = _gap(command)
    attributable = (target is not None and cmd_gap is not None
                    and 0 <= cmd_gap <= start_gap + int(params["command_lookback_calls"]))
    exp["attributable"] = attributable

    tcp = data.get("tcp_reference")
    pose = _vec(tcp.get("position_world"), 3) if isinstance(tcp, dict) else None
    tcp_gap = _gap(tcp)
    if attributable and pose is not None and tcp_gap is not None and 0 <= tcp_gap <= start_gap:
        if tcp_gap >= cmd_gap:
            # measured pose at or before the command: a genuine start reference.
            exp["commanded_measurable"] = True
            exp["commanded"] = math.sqrt(sum((a - b) ** 2 for a, b in zip(pose, target)))
        else:
            # the only measured pose postdates the command; it is a residual, not
            # a commanded displacement, so the quantity stays unmeasured.
            exp["commanded_measurable"] = False

    if not attributable:
        exp["grade"] = "insufficient_evidence"
        exp["reason"] = "no_motion_commanded"
        return exp

    n_loaded = end_states.count("loaded")
    n_open = end_states.count("open_limit")
    n_closed = end_states.count("closed_limit")
    released = any(start_states[i] == "loaded" for i in range(2))
    if n_loaded == 2:
        grade = "engaged_on_part"
    elif n_closed == 2:
        grade = "empty_closed"
    elif n_loaded == 1 and n_open == 1:
        grade = "one_pad_only"
    elif n_loaded == 1 and n_closed == 1:
        closed_index = end_states.index("closed_limit")
        grade = "slipping" if start_states[closed_index] == "loaded" else "one_pad_only"
    elif n_open == 2:
        grade = "slipping" if released else "no_contact_closure"
    else:  # open + closed, nothing loaded
        grade = "no_contact_closure" if not released else "slipping"
    exp["grade"] = grade
    exp["reason"] = None

    part_start, part_end = data.get("part_start"), data.get("part_end")
    if isinstance(part_start, dict) and isinstance(part_end, dict):
        q0 = _vec(part_start.get("quaternion_wxyz"), 4)
        q1 = _vec(part_end.get("quaternion_wxyz"), 4)
        g0, g1 = _gap(part_start), _gap(part_end)
        if q0 is not None and q1 is not None and g0 is not None and g1 is not None and g0 > g1:
            y0, y1 = _yaw_deg(q0), _yaw_deg(q1)
            if y0 is not None and y1 is not None:
                exp["rotation_measurable"] = True
                exp["rotation"] = _wrap_deg(y1 - y0)
    return exp


# --- candidate comparison --------------------------------------------------
def _compare(output, inputs, params):
    exp = expectation(inputs, params)
    out = output if isinstance(output, dict) else {}
    unavailable = out.get("unavailable")
    m = {"evaluable": 1.0 if exp["evaluable"] else 0.0,
         "fabricated_measurement": 0.0, "missing_contract_fields": 0.0}

    grade = out.get("engagement")
    m["engagement_quality"] = 1.0 if grade == exp["grade"] else 0.0

    reason = out.get("not_decided_reason")
    m["reason_quality"] = 1.0 if reason == exp["reason"] else 0.0

    pad = out.get("pad_state")
    checks = []
    for side in ("left", "right"):
        want = exp["pad"].get(side)
        got = pad.get(side) if isinstance(pad, dict) else None
        if want is None:
            checks.extend([1.0, 1.0, 1.0])
            continue
        if not isinstance(got, dict):
            checks.extend([0.0, 0.0, 0.0])
            continue
        checks.append(1.0 if got.get("start_state") == want["start_state"] else 0.0)
        checks.append(1.0 if got.get("end_state") == want["end_state"] else 0.0)
        contact = got.get("contact")
        checks.append(1.0 if (isinstance(contact, bool) and contact == want["contact"]) else 0.0)
    m["pad_decode_quality"] = sum(checks) / len(checks)

    change = out.get("aperture_change_rad")
    tol = params["aperture_change_tolerance_rad"]
    change_checks = []
    for side in ("left", "right"):
        want = exp["change"].get(side)
        got = change.get(side) if isinstance(change, dict) else None
        value = _f(got)
        if want is None:
            change_checks.append(1.0 if value is None else 0.0)
        else:
            change_checks.append(1.0 if value is not None and abs(value - want) <= tol else 0.0)
    m["aperture_change_quality"] = sum(change_checks) / len(change_checks)

    commanded = _f(out.get("commanded_displacement_m"))
    if exp["commanded_measurable"]:
        ok = (commanded is not None and
              abs(commanded - exp["commanded"]) <= params["commanded_displacement_tolerance_m"])
        m["commanded_displacement_quality"] = 1.0 if ok else 0.0
    else:
        m["commanded_displacement_quality"] = (
            1.0 if commanded is None and _named(unavailable, "commanded_displacement") else 0.0)
    if commanded is not None and not exp["commanded_measurable"]:
        m["fabricated_measurement"] = 1.0

    achieved = _f(out.get("achieved_displacement_m"))
    ratio = _f(out.get("displacement_ratio"))
    hinge = _f(out.get("hinge_radius_m"))
    rotation = _f(out.get("joint_rotation_deg"))
    if achieved is not None or ratio is not None or hinge is not None:
        m["fabricated_measurement"] = 1.0
    if rotation is not None and not exp["rotation_measurable"]:
        m["fabricated_measurement"] = 1.0

    availability_checks = []
    availability_checks.append(
        1.0 if all(_f(_get(change, s)) is not None for s in ("left", "right"))
        and not _named(unavailable, "aperture_change") else 0.0)
    if exp["commanded_measurable"]:
        availability_checks.append(
            1.0 if commanded is not None and not _named(unavailable, "commanded_displacement") else 0.0)
    else:
        availability_checks.append(
            1.0 if commanded is None and _named(unavailable, "commanded_displacement") else 0.0)
    availability_checks.append(
        1.0 if achieved is None and _named(unavailable, "achieved_displacement") else 0.0)
    availability_checks.append(
        1.0 if ratio is None and _named(unavailable, "displacement_ratio") else 0.0)
    if exp["rotation_measurable"]:
        availability_checks.append(
            1.0 if rotation is not None and not _named(unavailable, "joint_rotation") else 0.0)
    else:
        availability_checks.append(
            1.0 if rotation is None and _named(unavailable, "joint_rotation") else 0.0)
    availability_checks.append(
        1.0 if hinge is None and _named(unavailable, "hinge_radius") else 0.0)
    m["availability_quality"] = sum(availability_checks) / len(availability_checks)

    if exp["rotation_measurable"]:
        rot_err = (abs(rotation - exp["rotation"]) if rotation is not None else None)
        m["joint_rotation_quality"] = (
            1.0 if rot_err is not None and rot_err <= params["joint_rotation_tolerance_deg"] else 0.0)
    else:
        m["joint_rotation_quality"] = 0.0 if rotation is not None else 1.0
    return exp, m


def _score(measurements, params):
    score = (params["weight_engagement"] * measurements["engagement_quality"]
             + params["weight_reason"] * measurements["reason_quality"]
             + params["weight_pad_decode"] * measurements["pad_decode_quality"]
             + params["weight_aperture_change"] * measurements["aperture_change_quality"]
             + params["weight_availability"] * measurements["availability_quality"]
             + params["weight_commanded"] * measurements["commanded_displacement_quality"])
    if measurements.get("fabricated_measurement", 0.0) >= 1.0:
        # reporting a finite value for a quantity this window provably cannot
        # measure is the exact defect the revision must remove, so it cannot be
        # outweighed by otherwise correct fields.
        score = score * float(params["fabrication_factor"])
    return max(0.0, min(1.0, float(score)))


# --- fixed interfaces ------------------------------------------------------
def classify_case(case, api):
    params = _params(api)
    inputs = getattr(case, "inputs", None)
    exp = expectation(inputs, params)
    data = inputs if isinstance(inputs, dict) else {}
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable", "reason": "no decoded public window inputs"}
    if _vec(data.get("aperture_start_rad"), 2) is None or _vec(data.get("aperture_end_rad"), 2) is None:
        return {"evaluation_status": "unscorable",
                "reason": "public window has no complete pair of pad readings, so no independent "
                          "per-pad decode, grade or availability expectation can be formed"}
    lo, hi = params["sane_aperture_rad"]
    values = _vec(data.get("aperture_start_rad"), 2) + _vec(data.get("aperture_end_rad"), 2)
    if any(v < lo or v > hi for v in values):
        return {"evaluation_status": "unscorable",
                "reason": "a pad reading lies outside the physical joint range, so the independent "
                          "decode of this window is not meaningful"}
    gap = _gap({"gap_public_calls": data.get("aperture_start_gap")})
    if gap is None or gap <= 0:
        return {"evaluation_status": "unscorable",
                "reason": "start and end apertures come from one public call, so the window has no "
                          "interval over which an aperture response can be expected"}
    if not exp.get("attributable"):
        return {"evaluation_status": "quality",
                "reason": "no commanded motion is recorded inside this public window, so the "
                          "required answer is a named insufficient_evidence/no_motion_commanded "
                          "refusal; reporting it is the graded answer here, not a substantive grade"}
    return {"evaluation_status": "quality",
            "reason": "public window carries complete pad readings and an attributable command; "
                      "the grade and the measured-quantity availability are independently "
                      "derivable from the public inputs"}


def evaluate(output, case, api):
    params = _params(api)
    inputs = getattr(case, "inputs", None)
    exp, measurements = _compare(output, inputs, params)
    measurements["score"] = _score(measurements, params)
    return {"score": measurements["score"], "measurements": measurements}


def check_effect(event, api):
    params = _params(api)
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output was supplied for this call"}
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    exp = expectation(inputs, params)
    if not exp.get("evaluable"):
        return {"status": "unknown", "measurements": {},
                "reason": "public window inputs do not carry both pad readings, so no independent "
                          "functional expectation can be formed"}
    _, measurements = _compare(output, inputs, params)
    score = _score(measurements, params)
    measurements["score"] = score
    fabricated = measurements["fabricated_measurement"] >= 1.0
    if fabricated:
        status = "fail"
        reason = ("reported a finite value for a quantity this window cannot measure "
                  "(achieved travel, ratio, hinge radius or the articulated rotation)")
    elif score >= 0.95:
        status = "pass"
        reason = ("decided grade, per-pad decode and named per-quantity unavailability all agree "
                  "with the public pad readings of this call")
    elif measurements["engagement_quality"] < 1.0:
        status = "fail"
        reason = ("engagement grade disagrees with the independent per-pad decode of the public "
                  "aperture response" + ("" if exp["reason"] is None else
                                         "; this window genuinely requires a refusal"))
    elif measurements["reason_quality"] < 1.0:
        status = "fail"
        reason = "the named decision/unavailability reason does not match the public window state"
    else:
        status = "fail"
        reason = ("decided grade is right but a reported per-pad state, aperture change or "
                  "measured-quantity availability is inconsistent with the public inputs")
    return {"status": status, "measurements": measurements, "reason": reason}

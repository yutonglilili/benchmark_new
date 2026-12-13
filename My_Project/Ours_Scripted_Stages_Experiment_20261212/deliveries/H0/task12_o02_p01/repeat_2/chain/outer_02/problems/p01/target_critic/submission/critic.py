"""Critic for the revised graded-pinch window estimator (problem p01).

Every expectation is recomputed from the public window inputs with the rule
table frozen in target.json: no other candidate output, no hidden contact
state and no reference catalogue value is consulted. The aperture response,
the window gaps, the commanded target, the measured TCP pose and the two part
estimates are the only evidence.
"""
import math

NULLABLE = (
    "commanded_displacement_m",
    "achieved_displacement_m",
    "displacement_ratio",
    "joint_rotation_deg",
    "hinge_radius_m",
)


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _sequence(value, length):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    numbers = [_number(item) for item in items]
    if any(item is None for item in numbers):
        return None
    return numbers


def _gap(value):
    number = _number(value)
    if number is None or number < 0.0:
        return None
    if abs(number - round(number)) > 1e-9:
        return None
    return number


def _quaternion(value):
    items = _sequence(value, 4)
    if items is None:
        return None
    norm = math.hypot(items[0], items[1], items[2], items[3])
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return [item / norm for item in items]


def _yaw(quaternion):
    w, x, y, z = quaternion
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _wrap(angle):
    wrapped = math.fmod(angle + math.pi, 2.0 * math.pi)
    if wrapped <= 0.0:
        wrapped += 2.0 * math.pi
    return wrapped - math.pi


def _pad_state(value, parameters):
    if value <= parameters["closed_tolerance_rad"]:
        return "at_closed"
    if value >= parameters["open_limit_rad"] - parameters["open_margin_rad"]:
        return "at_open"
    return "deflected"


def _was_deflected(value, parameters):
    return (parameters["closed_tolerance_rad"] < value
            < parameters["open_limit_rad"] - parameters["open_margin_rad"])


def _grade(start, end, parameters):
    left = _pad_state(end[0], parameters)
    right = _pad_state(end[1], parameters)
    left_loaded = _was_deflected(start[0], parameters)
    right_loaded = _was_deflected(start[1], parameters)
    if (left_loaded and left == "at_open") or (right_loaded and right == "at_open"):
        return "slipping", None
    if left == "at_open" and right == "at_open":
        return "insufficient_evidence", "no_closure_observed"
    if left == "at_closed" and right == "at_closed":
        return "empty_closed", None
    if {left, right} == {"at_closed", "deflected"}:
        if left_loaded and right_loaded:
            return "slipping", None
        return "one_pad_only", None
    if {left, right} == {"at_closed", "at_open"}:
        return "empty_closed", None
    if {left, right} == {"at_open", "deflected"}:
        return "one_pad_only", None
    return "engaged_on_part", None


def expected_window(inputs, parameters):
    inputs = inputs if isinstance(inputs, dict) else {}
    expected = {
        "engagement": "insufficient_evidence",
        "not_decided_reason": "aperture_unavailable",
        "aperture_change_rad": None,
        "commanded_displacement_m": None,
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None,
        "hinge_radius_m": None,
    }
    reasons = {
        "achieved_displacement_m": "no_second_tcp_sample",
        "displacement_ratio": "achieved_displacement_unavailable",
        "hinge_radius_m": "not_identifiable_from_one_arc",
    }
    start = _sequence(inputs.get("aperture_start_rad"), 2)
    end = _sequence(inputs.get("aperture_end_rad"), 2)
    start_gap = _gap(inputs.get("aperture_start_gap"))
    if start is not None and end is not None:
        expected["aperture_change_rad"] = {
            "left": end[0] - start[0],
            "right": end[1] - start[1],
        }
        low, high = parameters["sane_min_rad"], parameters["sane_max_rad"]
        out_of_range = any(v < low or v > high for v in start + end)
        if out_of_range or start_gap == 0:
            expected["not_decided_reason"] = "contradictory_evidence"
        else:
            command = inputs.get("motion_command")
            command = command if isinstance(command, dict) else None
            command_gap = _gap(command.get("gap_public_calls")) if command else None
            if command_gap is None or start_gap is None or command_gap > start_gap:
                expected["not_decided_reason"] = "no_motion_commanded"
            else:
                grade, reason = _grade(start, end, parameters)
                expected["engagement"] = grade
                expected["not_decided_reason"] = reason

    command = inputs.get("motion_command")
    command = command if isinstance(command, dict) else None
    tcp = inputs.get("tcp_reference")
    tcp = tcp if isinstance(tcp, dict) else None
    command_gap = _gap(command.get("gap_public_calls")) if command else None
    command_position = _sequence(command.get("target_position_world"), 3) if command else None
    tcp_gap = _gap(tcp.get("gap_public_calls")) if tcp else None
    tcp_position = _sequence(tcp.get("position_world"), 3) if tcp else None
    if command_gap is None or command_position is None:
        reasons["commanded_displacement_m"] = "motion_command_unavailable"
    elif tcp_gap is None or tcp_position is None:
        reasons["commanded_displacement_m"] = "tcp_pose_unavailable"
    elif tcp_gap < command_gap:
        reasons["commanded_displacement_m"] = "tcp_pose_postdates_command"
    elif start_gap is None or command_gap > start_gap or tcp_gap > start_gap:
        reasons["commanded_displacement_m"] = "tcp_pose_outside_window"
    else:
        expected["commanded_displacement_m"] = math.hypot(
            tcp_position[0] - command_position[0],
            tcp_position[1] - command_position[1],
            tcp_position[2] - command_position[2],
        )

    part_start = inputs.get("part_start")
    part_start = part_start if isinstance(part_start, dict) else None
    part_end = inputs.get("part_end")
    part_end = part_end if isinstance(part_end, dict) else None
    start_quaternion = _quaternion(part_start.get("quaternion_wxyz")) if part_start else None
    end_quaternion = _quaternion(part_end.get("quaternion_wxyz")) if part_end else None
    start_part_gap = _gap(part_start.get("gap_public_calls")) if part_start else None
    end_part_gap = _gap(part_end.get("gap_public_calls")) if part_end else None
    if start_quaternion is None or start_part_gap is None:
        reasons["joint_rotation_deg"] = "part_not_observable"
    elif end_quaternion is None or end_part_gap is None:
        reasons["joint_rotation_deg"] = "second_part_observation_unavailable"
    elif not start_part_gap > end_part_gap:
        reasons["joint_rotation_deg"] = "part_gaps_not_ordered"
    else:
        expected["joint_rotation_deg"] = math.degrees(
            _wrap(_yaw(end_quaternion) - _yaw(start_quaternion)))
    return expected, reasons


def _graded(error, parameters, tolerance_key, exact_key):
    if not math.isfinite(error):
        return 0.0
    exact = parameters[exact_key]
    tolerance = parameters[tolerance_key]
    if error <= exact:
        return 1.0
    if tolerance <= exact:
        return 0.0
    return max(0.0, 1.0 - (error - exact) / (tolerance - exact))


def _aperture_quality(observed, expected, parameters):
    wanted = expected["aperture_change_rad"]
    if wanted is None:
        return 1.0
    change = observed.get("aperture_change_rad")
    uncertainty = observed.get("aperture_change_uncertainty_rad")
    if not isinstance(change, dict) or not isinstance(uncertainty, dict):
        return 0.0
    qualities = []
    for side in ("left", "right"):
        got = _number(change.get(side))
        sigma = _number(uncertainty.get(side))
        if got is None or sigma is None or sigma < 0.0:
            return 0.0
        qualities.append(_graded(abs(got - wanted[side]), parameters,
                                 "aperture_tol_rad", "aperture_exact_rad"))
    return min(qualities)


def _scalar_quality(observed, expected, name, uncertainty_name, parameters,
                    tolerance_key, exact_key):
    wanted = expected[name]
    value = observed.get(name)
    if wanted is None:
        if value is not None:
            return 0.0
        return 1.0 if observed.get(uncertainty_name) is None else 0.0
    got = _number(value)
    sigma = _number(observed.get(uncertainty_name))
    if got is None or sigma is None or sigma < 0.0:
        return 0.0
    return _graded(abs(got - wanted), parameters, tolerance_key, exact_key)


def _availability_quality(observed, expected):
    unavailable = observed.get("unavailable")
    if not isinstance(unavailable, dict):
        return 0.0
    if set(unavailable) - set(NULLABLE):
        return 0.0
    for name in NULLABLE:
        value = observed.get(name)
        if expected[name] is None:
            reason = unavailable.get(name)
            if value is not None:
                return 0.0
            if not isinstance(reason, str) or not reason.strip():
                return 0.0
        else:
            if _number(value) is None or name in unavailable:
                return 0.0
    return 1.0


def measure(output, inputs, parameters):
    expected, _reasons = expected_window(inputs, parameters)
    observed = output if isinstance(output, dict) else {}
    components = {
        "engagement_quality": 1.0 if observed.get("engagement") == expected["engagement"] else 0.0,
        "reason_quality": 1.0 if observed.get("not_decided_reason") == expected["not_decided_reason"] else 0.0,
        "aperture_change_quality": _aperture_quality(observed, expected, parameters),
        "commanded_displacement_quality": _scalar_quality(
            observed, expected, "commanded_displacement_m",
            "commanded_displacement_uncertainty_m", parameters,
            "distance_tol_m", "distance_exact_m"),
        "joint_rotation_quality": _scalar_quality(
            observed, expected, "joint_rotation_deg",
            "joint_rotation_uncertainty_deg", parameters,
            "rotation_tol_deg", "rotation_exact_deg"),
        "unavailability_discipline": _availability_quality(observed, expected),
    }
    score = min(components.values())
    return score, components


def _inputs(case):
    if isinstance(case, dict):
        return case.get("inputs")
    return getattr(case, "inputs", None)


def classify_case(case, api):
    inputs = _inputs(case)
    inputs = inputs if isinstance(inputs, dict) else {}
    if (_sequence(inputs.get("aperture_start_rad"), 2) is None
            or _sequence(inputs.get("aperture_end_rad"), 2) is None):
        return {"evaluation_status": "unscorable",
                "reason": "the public window carries no readable per-pad aperture pair"}
    return {"evaluation_status": "quality",
            "reason": "public per-pad aperture response with its window, commanded-motion and TCP gaps"}


def evaluate(output, case, api):
    inputs = _inputs(case)
    inputs = inputs if isinstance(inputs, dict) else {}
    score, components = measure(output, inputs, api.parameters)
    return {"score": score, "measurements": components}


def check_effect(event, api):
    subjects = list(getattr(event, "subjects", None) or [])
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no subject output was supplied for this window"}
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    output = getattr(subject, "output", None)
    if not isinstance(inputs, dict) or output is None:
        return {"status": "unknown", "measurements": {},
                "reason": "the subject carries no public window inputs or no output"}
    score, components = measure(output, inputs, api.parameters)
    status = "pass" if score >= api.parameters["effect_min_quality"] else "fail"
    return {"status": status, "measurements": components,
            "reason": "window grade and measured quantities agree with the public aperture response"}

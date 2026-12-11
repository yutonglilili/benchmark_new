"""Independent functional critic for the graded pinch / articulated estimator.

Every expectation below is recomputed from the public window inputs alone; no
reference file, no candidate output and no hidden simulator state is used.

Measured functions and their independent evidence
-------------------------------------------------
engagement / pad_response : the per-pad end aperture (left/right finger joints of
    the window-end joint state) against the published mechanical limits
    (open 0.0435 rad, closed 0.0015 rad) and the window-start apertures.
aperture_change_rad       : end minus start per pad, arithmetic on the inputs.
commanded_displacement_m  : Euclidean separation between the supplied reference
    TCP position and the commanded target position.
articulation              : the part-orientation yaw change, only when two
    ordered part observations exist; a single observation cannot carry it.
achieved / ratio / radius : unmeasurable in one such window, so the only correct
    return is null plus a named per-quantity unavailability.
"""

import math

BANNED_REASONS = ("no_motion_commanded", "aperture_unavailable")
MEASURED_QUANTITIES = (
    "commanded_displacement_m",
    "commanded_displacement_uncertainty_m",
    "achieved_displacement_m",
    "displacement_ratio",
    "joint_rotation_deg",
    "joint_rotation_uncertainty_deg",
    "hinge_radius_m",
)


# --------------------------------------------------------------------------
# small parsing helpers
# --------------------------------------------------------------------------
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
    return out


def _pair(value):
    return _vec(value, 2)


def _block(value):
    return value if isinstance(value, dict) else None


def _block_vec(value, key, size):
    item = _block(value)
    if item is None:
        return None
    return _vec(item.get(key), size)


def _uniform_quat(value):
    item = _vec(value, 4)
    if item is None:
        return None
    norm = math.sqrt(sum(component * component for component in item))
    if norm <= 0.0:
        return None
    return [component / norm for component in item]


def _inputs(case):
    for name in ("inputs", "case_inputs"):
        if isinstance(case, dict) and isinstance(case.get(name), dict):
            return case[name]
        value = getattr(case, name, None)
        if isinstance(value, dict):
            return value
    return {}


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _close(value, target, tolerance):
    number = _f(value)
    return number is not None and abs(number - target) <= tolerance


# --------------------------------------------------------------------------
# independent expectations from the public inputs
# --------------------------------------------------------------------------
def _limits(parameters):
    return {
        "open": float(parameters["open_limit_rad"]),
        "closed": float(parameters["closed_limit_rad"]),
        "low": float(parameters["aperture_range_rad"][0]),
        "high": float(parameters["aperture_range_rad"][1]),
        "band": float(parameters["boundary_band_rad"]),
    }


def _pad_options(value, limits):
    """Set of pad states consistent with one end aperture (band => two states)."""
    number = _f(value)
    if number is None or number < limits["low"] or number > limits["high"]:
        return {"unavailable"}
    opened, closed, band = limits["open"], limits["closed"], limits["band"]
    if number >= opened:
        states = {"parked_open"}
        if number <= opened + band:
            states.add("loaded")
        return states
    if number <= closed:
        states = {"closed"}
        if number >= closed - band:
            states.add("loaded")
        return states
    states = {"loaded"}
    if number >= opened - band:
        states.add("parked_open")
    if number <= closed + band:
        states.add("closed")
    return states


def _grade(left, right, released):
    if "unavailable" in (left, right):
        return "insufficient_evidence"
    loaded = (1 if left == "loaded" else 0) + (1 if right == "loaded" else 0)
    if loaded == 2:
        return "engaged_on_part"
    if loaded == 1:
        return "one_pad_only"
    if left == "parked_open" and right == "parked_open":
        return "slipping" if released else "insufficient_evidence"
    return "empty_closed"


def _start_released_options(start, limits):
    """Whether some pad was below the open limit at the window start."""
    numbers = [_f(value) for value in start]
    if any(number is None for number in numbers):
        return {False}
    opened, band = limits["open"], limits["band"]
    options = set()
    clear = any(number < opened - band for number in numbers)
    near = any(abs(number - opened) <= band for number in numbers)
    if clear or near:
        options.add(True)
    if not clear:
        options.add(False)
    return options or {False}


def expectations(inputs, parameters):
    """Every independently measurable quantity and the acceptable grades."""
    limits = _limits(parameters)
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    out = {"readable": start is not None and end is not None}

    change = {"left": None, "right": None}
    if start is not None and end is not None:
        change = {"left": end[0] - start[0], "right": end[1] - start[1]}
    out["change"] = change

    left_options = _pad_options(None if end is None else end[0], limits)
    right_options = _pad_options(None if end is None else end[1], limits)
    out["pad_options"] = {"left": left_options, "right": right_options}

    grades = set()
    for left in left_options:
        for right in right_options:
            for released in _start_released_options(start, limits):
                grades.add(_grade(left, right, released))
    out["grades"] = grades
    out["decided"] = any(grade != "insufficient_evidence" for grade in grades)

    reference = _block_vec(inputs.get("tcp_reference"), "position_world", 3)
    target = _block_vec(inputs.get("motion_command"), "target_position_world", 3)
    out["commanded"] = None if reference is None or target is None else _distance(reference, target)
    end_pose = _block_vec(inputs.get("tcp_end"), "position_world", 3)
    out["achieved"] = None if reference is None or end_pose is None else _distance(reference, end_pose)
    if out["achieved"] is None or out["commanded"] is None or out["commanded"] <= 1e-6:
        out["ratio"] = None
    else:
        out["ratio"] = out["achieved"] / out["commanded"]

    first = _block(inputs.get("part_start"))
    second = _block(inputs.get("part_end"))
    rotation = None
    if first is not None and second is not None:
        first_gap = _f(first.get("gap_public_calls"))
        second_gap = _f(second.get("gap_public_calls"))
        first_q = _uniform_quat(first.get("quaternion_wxyz"))
        second_q = _uniform_quat(second.get("quaternion_wxyz"))
        ordered = (first_gap is not None and second_gap is not None
                   and first_gap != second_gap and first_q is not None
                   and second_q is not None)
        if ordered:
            earlier, later = ((first_q, second_q) if first_gap > second_gap
                              else (second_q, first_q))
            rotation = _wrap_deg(_yaw_deg(later) - _yaw_deg(earlier))
    out["rotation"] = rotation
    return out


# --------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------
def _reason(unavailable, name):
    value = unavailable.get(name) if isinstance(unavailable, dict) else None
    return isinstance(value, str) and 0 < len(value.strip()) <= 64


def _credit(value):
    return 0.0 if _f(value) is None else float(value)


def score_output(output, inputs, parameters):
    """Weighted functional score in [0, 1] plus the per-component credits."""
    expect = expectations(inputs, parameters)
    if not isinstance(output, dict):
        output = {}
    unavailable = output.get("unavailable")
    if not isinstance(unavailable, dict):
        unavailable = {}
    grade = output.get("engagement")
    pads = output.get("pad_response")
    pads = pads if isinstance(pads, dict) else {}
    change = output.get("aperture_change_rad")
    change = change if isinstance(change, dict) else {}
    measured = {"engagement_credit": 0.0, "pad_decode_credit": 0.0,
                "aperture_change_credit": 0.0, "commanded_displacement_credit": 0.0,
                "unavailability_credit": 0.0, "articulation_credit": 0.0,
                "discipline_credit": 0.0}

    # 1) the graded pinch itself: the decisive function of the capability.
    if isinstance(grade, str) and grade in expect["grades"]:
        measured["engagement_credit"] = 1.0

    # 2) per-pad decode: a parked pad is no contact, not an unusable reading.
    pad_credit = []
    for side in ("left", "right"):
        reported = pads.get(side)
        pad_credit.append(1.0 if isinstance(reported, str)
                          and reported in expect["pad_options"][side] else 0.0)
    measured["pad_decode_credit"] = sum(pad_credit) / 2.0

    # 3) measured per-pad aperture change, never a fabricated zero.
    tolerance = float(parameters["aperture_tolerance_rad"])
    change_credit = []
    for side in ("left", "right"):
        expected_value = expect["change"][side]
        reported = change.get(side)
        if expected_value is None:
            change_credit.append(1.0 if reported is None else 0.0)
        else:
            change_credit.append(1.0 if _close(reported, expected_value, tolerance) else 0.0)
    measured["aperture_change_credit"] = sum(change_credit) / 2.0

    # 4) commanded displacement: a measured separation, not a refusal.
    if expect["commanded"] is None:
        measured["commanded_displacement_credit"] = (1.0 if output.get("commanded_displacement_m") is None else 0.0)
    else:
        measured["commanded_displacement_credit"] = 1.0 if _close(
            output.get("commanded_displacement_m"), expect["commanded"],
            float(parameters["commanded_tolerance_m"])) else 0.0

    # 5) quantities this window cannot measure must be null with a named reason.
    unmeasurable = [key for key in ("achieved_displacement_m", "displacement_ratio",
                                    "hinge_radius_m") if expect[
                                        {"achieved_displacement_m": "achieved",
                                         "displacement_ratio": "ratio",
                                         "hinge_radius_m": "ratio"}[key]] is None]
    named = [1.0 if (output.get(key) is None and _reason(unavailable, key)) else 0.0
             for key in unmeasurable]
    if expect["achieved"] is not None:
        named.append(1.0 if _close(output.get("achieved_displacement_m"),
                                   expect["achieved"],
                                   float(parameters["commanded_tolerance_m"])) else 0.0)
    if expect["ratio"] is not None:
        named.append(1.0 if _close(output.get("displacement_ratio"), expect["ratio"], 1e-3)
                     else 0.0)
    measured["unavailability_credit"] = sum(named) / len(named) if named else 1.0

    # 6) articulated rotation: measurable only from two ordered part observations.
    rotation = _f(output.get("joint_rotation_deg"))
    if expect["rotation"] is None:
        measured["articulation_credit"] = 1.0 if (rotation is None
                                           and _reason(unavailable, "joint_rotation_deg")) else 0.0
    else:
        uncertainty = _f(output.get("joint_rotation_uncertainty_deg"))
        measured["articulation_credit"] = 1.0 if (
            rotation is not None and uncertainty is not None and uncertainty >= 0.0
            and abs(rotation - expect["rotation"]) <= float(parameters["rotation_tolerance_deg"])
        ) else 0.0

    # 7) named-reason and uncertainty discipline.
    reasons = []
    reason = output.get("not_decided_reason")
    if expect["decided"]:
        reasons.append(1.0 if reason is None else 0.0)
    else:
        reasons.append(1.0 if isinstance(reason, str) and reason.strip()
                       and reason not in BANNED_REASONS else 0.0)
    commanded_uncertainty = _f(output.get("commanded_displacement_uncertainty_m"))
    if _f(output.get("commanded_displacement_m")) is None:
        reasons.append(1.0 if commanded_uncertainty is None else 0.0)
    else:
        reasons.append(1.0 if commanded_uncertainty is not None
                       and commanded_uncertainty >= 0.0 else 0.0)
    consistent = all(isinstance(key, str) and key in MEASURED_QUANTITIES
                     and isinstance(value, str) and value.strip()
                     for key, value in unavailable.items())
    for key in unavailable:
        if _f(output.get(key)) is not None:
            consistent = False
    reasons.append(1.0 if consistent else 0.0)
    measured["discipline_credit"] = sum(reasons) / 3.0

    total = (0.38 * measured["engagement_credit"]
             + 0.10 * measured["pad_decode_credit"]
             + 0.10 * measured["aperture_change_credit"]
             + 0.10 * measured["commanded_displacement_credit"]
             + 0.12 * measured["unavailability_credit"]
             + 0.10 * measured["articulation_credit"]
             + 0.10 * measured["discipline_credit"])
    return min(1.0, max(0.0, total)), measured, expect


# --------------------------------------------------------------------------
# fixed entry points
# --------------------------------------------------------------------------
def classify_case(case, api):
    inputs = _inputs(case)
    parameters = api.parameters
    expect = expectations(inputs, parameters)
    if not expect["readable"]:
        return {"evaluation_status": "unscorable",
                "reason": "public window without two pad aperture readings"}
    return {"evaluation_status": "quality",
            "reason": "public window with both pad apertures and an independently "
                      "computable pinch response"}


def evaluate(output, case, api):
    inputs = _inputs(case)
    score, measured, expect = score_output(output, inputs, api.parameters)
    measurements = dict(measured)
    measurements["engagement_expected_decided"] = 1.0 if expect["decided"] else 0.0
    if expect["commanded"] is not None:
        measured_value = _f((output or {}).get("commanded_displacement_m")) \
            if isinstance(output, dict) else None
        measurements["commanded_displacement_error_m"] = (
            None if measured_value is None else abs(measured_value - expect["commanded"]))
    measurements["score"] = score
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subject = event.subjects[0]
    inputs = subject.inputs if isinstance(getattr(subject, "inputs", None), dict) else {}
    output = getattr(subject, "output", None)
    params = api.parameters
    expect = expectations(inputs, params)
    if not expect["readable"]:
        return {"status": "unknown", "measurements": {},
                "reason": "window without two pad aperture readings; nothing to judge"}
    score, measured, _expect = score_output(output, inputs, params)
    threshold = float(params["ready_threshold"])
    measurements = dict(measured)
    measurements["score"] = score
    status = "pass" if score >= threshold else "fail"
    return {"status": status, "measurements": measurements,
            "reason": "graded window judged against the public pad apertures, the "
                      "commanded/measured separation and the named unavailability "
                      "of the quantities this window cannot measure"}

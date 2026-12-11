"""Critic for the revised graded pinch / articulated estimator (problem p01).

Independent evidence only.  The reference values are rebuilt from the public
window inputs: the two per-pad aperture readings with the fixed mechanical
open/closed limits, the measured TCP pose of the window, the public commanded
target and the availability (not the claims) of a second measured TCP pose and
of two time-ordered part estimates.  Nothing here reads a candidate's decision
basis, confidence or self-reported quality.

One measurement function (``_measure``) is shared by ``evaluate`` and
``check_effect``.  The score is the minimum of four necessary component
qualities, so a correct field never compensates a wrong or missing necessary
result.  Cases, outputs, blocks and the critic api may arrive as dicts or as
attribute objects, so every read goes through ``_mapping``/``_field``.
"""

import math

DEFAULTS = {
    "open_limit_rad": 0.0435,
    "closed_limit_rad": 0.0015,
    "aperture_tol_rad": 0.002,
    "displacement_tol_m": 0.002,
    "ratio_tol": 0.05,
    "rotation_tol_deg": 5.0,
    "aperture_min_rad": -1.0e-6,
    "aperture_max_rad": 0.0500,
    "effect_min_quality": 0.85,
}

ZERO = {"functional_quality": 0.0, "decision_quality": 0.0, "aperture_quality": 0.0,
        "commanded_quality": 0.0, "discipline_quality": 0.0}

REJECTION_REASONS = ("no_commanded_motion_in_window", "aperture_reading_out_of_range",
                     "no_aperture_interval")


# --- shape-tolerant access --------------------------------------------------
def _field(obj, name):
    """Read one field from a dict or an attribute object; None when absent."""
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _mapping(value):
    """Dict view of a dict/Mapping/attribute object, else None."""
    if isinstance(value, dict):
        return value
    if value is None or isinstance(value, (str, bytes, bool, int, float)):
        return None
    try:
        return {key: value[key] for key in value}  # Mapping-like
    except (TypeError, KeyError, IndexError):
        pass
    attributes = getattr(value, "__dict__", None)
    if isinstance(attributes, dict):
        return attributes
    return None


# --- small numeric helpers -------------------------------------------------
def _parameter(parameters, name):
    parameters = _mapping(parameters)
    value = parameters.get(name) if parameters is not None else None
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = float(DEFAULTS[name])
    return number if math.isfinite(number) else float(DEFAULTS[name])


def _num(value):
    """Finite float or None; booleans and non-numbers are not measurements."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, size):
    if isinstance(value, bool) or value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = [_num(item) for item in items]
    return None if any(item is None for item in out) else out


def _pair(value):
    return _vector(value, 2)


def _position(block, key):
    block = _mapping(block)
    if block is None:
        return None
    return _vector(block.get(key), 3)


def _quat(block, key):
    block = _mapping(block)
    if block is None:
        return None
    return _vector(block.get(key), 4)


def _gap(block):
    block = _mapping(block)
    if block is None:
        return None
    return _num(block.get("gap_public_calls"))


def _distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _named_reason(unavailable, token):
    """Named reason for a quantity, matched on the quantity name only."""
    unavailable = _mapping(unavailable)
    if unavailable is None:
        return None
    for key, text in unavailable.items():
        if not isinstance(key, str):
            continue
        if token in key.strip().lower().replace(" ", "_").replace("-", "_"):
            if isinstance(text, str) and text.strip():
                return text.strip()
    return None


# --- independent label of one window ---------------------------------------
def _pad_state(value, parameters):
    open_limit = _parameter(parameters, "open_limit_rad")
    closed_limit = _parameter(parameters, "closed_limit_rad")
    if value >= open_limit:
        return "parked"
    if value <= closed_limit:
        return "closed"
    return "deflected"


def _label(inputs, parameters):
    """Engagement grade the public aperture response of this window implies."""
    inputs = _mapping(inputs)
    if inputs is None:
        return None
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return None
    before = [_pad_state(value, parameters) for value in start]
    after = [_pad_state(value, parameters) for value in end]
    # A deflection released back to the open limit is lost contact.
    if any(before[i] == "deflected" and after[i] == "parked" for i in (0, 1)):
        return "slipping"
    if all(state == "parked" for state in after) or all(state == "closed" for state in after):
        return "empty_closed"
    deflected = sum(1 for state in after if state == "deflected")
    if deflected == 2:
        return "engaged_on_part"
    if deflected == 1:
        return "one_pad_only"
    return "empty_closed"


def _command_inside(inputs, parameters):
    """The commanded motion of this window: gap between 0 and the start gap."""
    inputs = _mapping(inputs)
    if inputs is None:
        return None
    command = inputs.get("motion_command")
    target = _position(command, "target_position_world")
    command_gap = _gap(command)
    start_gap = _num(inputs.get("aperture_start_gap"))
    if target is None or command_gap is None or start_gap is None:
        return None
    if command_gap < -abs(_parameter(parameters, "gap_tol")) or command_gap > start_gap:
        return None
    return target


def _sane_apertures(inputs, parameters):
    inputs = _mapping(inputs)
    if inputs is None:
        return None
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return None
    low = _parameter(parameters, "aperture_min_rad")
    high = _parameter(parameters, "aperture_max_rad")
    if any(value < low or value > high for value in start + end):
        return None
    return start, end


def _attributable(inputs, parameters):
    """A window that must yield a decided grade rather than a rejection."""
    inputs = _mapping(inputs)
    if _sane_apertures(inputs, parameters) is None:
        return False
    start_gap = _num(inputs.get("aperture_start_gap"))
    if start_gap is None or start_gap < 1:
        return False
    return _command_inside(inputs, parameters) is not None


# --- the single measurement function ---------------------------------------
def _aperture_component(output, start, end, parameters):
    output = _mapping(output)
    if output is None:
        return 0.0
    change = _mapping(output.get("aperture_change_rad"))
    if change is not None:
        left = _num(change.get("left"))
        right = _num(change.get("right"))
    else:
        ordered = _pair(output.get("aperture_change_rad"))
        if ordered is None:
            return 0.0
        left, right = ordered
    if left is None or right is None:
        return 0.0
    error = max(abs(left - (end[0] - start[0])), abs(right - (end[1] - start[1])))
    return max(0.0, 1.0 - error / _parameter(parameters, "aperture_tol_rad"))


def _commanded_component(output, inputs, parameters):
    output = _mapping(output)
    inputs = _mapping(inputs)
    if output is None or inputs is None:
        return 0.0
    reference = _position(inputs.get("tcp_reference"), "position_world")
    target = _command_inside(inputs, parameters)
    value = _num(output.get("commanded_displacement_m"))
    uncertainty = _num(output.get("commanded_displacement_uncertainty_m"))
    reason = _named_reason(output.get("unavailable"), "commanded")
    if reference is None or target is None:
        return 1.0 if (value is None and uncertainty is None and reason) else 0.0
    reference_gap = _gap(inputs.get("tcp_reference"))
    command_gap = _gap(inputs.get("motion_command"))
    ambiguous = (reference_gap is not None and command_gap is not None
                 and reference_gap < command_gap)
    if value is None:
        # Accept a named refusal only where the measured pose postdates the
        # command, so the offset is a lower bound on the commanded travel.
        return 1.0 if (uncertainty is None and reason and ambiguous) else 0.0
    if uncertainty is None or uncertainty < 0.0:
        return 0.0
    error = abs(value - _distance(reference, target))
    return max(0.0, 1.0 - error / _parameter(parameters, "displacement_tol_m"))


def _yaw_deg(quaternion):
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0:
        return None
    w, x, y, z = (value / norm for value in (w, x, y, z))
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    return (angle + 180.0) % 360.0 - 180.0


def _geodesic_deg(first, second):
    norms = [math.sqrt(sum(value * value for value in item)) for item in (first, second)]
    if min(norms) <= 0.0:
        return None
    dot = abs(sum(a * b for a, b in zip(first, second)) / (norms[0] * norms[1]))
    # A quaternion dot product spans half the rotation: the geodesic angle is 2*acos(|dot|).
    return 2.0 * math.degrees(math.acos(min(1.0, dot)))


def _rotation_references(first, second):
    """Signed yaw change and unsigned geodesic angle, degrees."""
    out = []
    yaw_first, yaw_second = _yaw_deg(first), _yaw_deg(second)
    if yaw_first is not None and yaw_second is not None:
        out.append(_wrap_deg(yaw_second - yaw_first))
    geodesic = _geodesic_deg(first, second)
    if geodesic is not None:
        out.append(geodesic)
        out.append(-geodesic)
    return out


def _measured_check(output, value_key, uncertainty_key, reference_value, parameters,
                    tolerance_key, tolerance_default):
    value = _num(output.get(value_key))
    uncertainty = _num(output.get(uncertainty_key))
    if reference_value is None:
        return None  # caller decides the unmeasurable branch
    if value is None:
        return 0.0
    if uncertainty_key is not None and (uncertainty is None or uncertainty < 0.0):
        return 0.0
    tolerance = _parameter(parameters, tolerance_key) if tolerance_key else tolerance_default
    error = abs(value - reference_value)
    return max(0.0, 1.0 - error / tolerance)


def _discipline_component(output, inputs, parameters):
    output = _mapping(output)
    inputs = _mapping(inputs)
    if output is None or inputs is None:
        return 0.0
    checks = []

    # achieved hand displacement: needs two measured TCP poses in order.
    start_pose = _position(inputs.get("tcp_reference"), "position_world")
    end_pose = _position(inputs.get("tcp_end"), "position_world")
    achieved_reference = (_distance(start_pose, end_pose)
                          if start_pose is not None and end_pose is not None else None)
    achieved = _measured_check(output, "achieved_displacement_m",
                               "achieved_displacement_uncertainty_m", achieved_reference,
                               parameters, "displacement_tol_m", 0.002)
    checks.append(achieved if achieved is not None else
                  (1.0 if (_num(output.get("achieved_displacement_m")) is None
                           and _num(output.get("achieved_displacement_uncertainty_m")) is None
                           and _named_reason(output.get("unavailable"), "achieved"))
                   else 0.0))

    # displacement ratio: needs both a measured achieved and a nonzero command.
    commanded_reference = None
    reference = _position(inputs.get("tcp_reference"), "position_world")
    target = _command_inside(inputs, parameters)
    if reference is not None and target is not None:
        commanded_reference = _distance(reference, target)
    ratio_reference = None
    if (achieved_reference is not None and commanded_reference
            and commanded_reference > _parameter(parameters, "displacement_tol_m")):
        ratio_reference = achieved_reference / commanded_reference
    ratio = _measured_check(output, "displacement_ratio", None, ratio_reference,
                            parameters, "ratio_tol", 0.05)
    checks.append(ratio if ratio is not None else
                  (1.0 if (_num(output.get("displacement_ratio")) is None
                           and _named_reason(output.get("unavailable"), "ratio"))
                   else 0.0))

    # articulated rotation: needs two time-ordered part estimates.
    first = inputs.get("part_start")
    second = inputs.get("part_end")
    rotation_reference = None
    if _mapping(first) is not None and _mapping(second) is not None:
        start_quat = _quat(first, "quaternion_wxyz")
        end_quat = _quat(second, "quaternion_wxyz")
        start_gap, end_gap = _gap(first), _gap(second)
        ordered = (start_gap is None or end_gap is None or start_gap > end_gap)
        if start_quat is not None and end_quat is not None and ordered:
            rotation_reference = _rotation_references(start_quat, end_quat)
    value = _num(output.get("joint_rotation_deg"))
    uncertainty = _num(output.get("joint_rotation_uncertainty_deg"))
    if not rotation_reference:
        checks.append(1.0 if (value is None and uncertainty is None
                              and _named_reason(output.get("unavailable"), "rotation"))
                      else 0.0)
    elif value is None or uncertainty is None or uncertainty < 0.0:
        checks.append(0.0)
    else:
        error = min(abs(value - candidate) for candidate in rotation_reference)
        checks.append(max(0.0, 1.0 - error / _parameter(parameters, "rotation_tol_deg")))

    return sum(checks) / float(len(checks))


def _measure(output, inputs, parameters):
    """(score, measurements) from public inputs only."""
    output = _mapping(output)
    inputs = _mapping(inputs)
    if output is None or inputs is None:
        return 0.0, dict(ZERO)
    if "status" in output and "engagement" not in output:
        return 0.0, dict(ZERO)  # a rejection contributes no decided grade
    try:
        apertures = _sane_apertures(inputs, parameters)
        start, end = apertures if apertures is not None else (None, None)

        label = _label(inputs, parameters)
        decision = 1.0 if (label is not None and output.get("engagement") == label) else 0.0

        aperture = (_aperture_component(output, start, end, parameters)
                    if apertures is not None else 0.0)
        commanded = _commanded_component(output, inputs, parameters)
        discipline = _discipline_component(output, inputs, parameters)

        score = min(decision, aperture, commanded, discipline)
    except (TypeError, ValueError, KeyError, ZeroDivisionError, OverflowError,
            AttributeError, IndexError):
        return 0.0, dict(ZERO)
    if not isinstance(score, float) or not math.isfinite(score):
        return 0.0, dict(ZERO)
    score = max(0.0, score)
    measurements = {"functional_quality": float(score),
                    "decision_quality": float(decision),
                    "aperture_quality": float(aperture),
                    "commanded_quality": float(commanded),
                    "discipline_quality": float(discipline)}
    return float(score), measurements


# --- fixed interfaces ------------------------------------------------------
def classify_case(case, api):
    parameters = _field(api, "parameters")
    inputs = _mapping(_field(case, "inputs"))
    if inputs is None:
        return {"evaluation_status": "unscorable", "reason": "no public window inputs"}
    if _sane_apertures(inputs, parameters) is None:
        if _pair(inputs.get("aperture_start_rad")) is None or _pair(inputs.get("aperture_end_rad")) is None:
            return {"evaluation_status": "unscorable",
                    "reason": "window has no decodable per-pad aperture pair"}
        return {"evaluation_status": "expected_rejection",
                "reason": "aperture reading outside the joint range is not attributable"}
    start_gap = _num(inputs.get("aperture_start_gap"))
    if start_gap is None or start_gap < 1:
        return {"evaluation_status": "expected_rejection",
                "reason": "no public-call interval between the two aperture readings"}
    if _command_inside(inputs, parameters) is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "no commanded motion inside the window"}
    return {"evaluation_status": "quality",
            "reason": "usable aperture pair, a public-call interval and a command inside the window"}


def evaluate(output, case, api):
    inputs = _mapping(_field(case, "inputs"))
    score, measurements = _measure(output, inputs, _field(api, "parameters"))
    return {"score": float(score), "measurements": measurements}


def check_effect(event, api):
    parameters = _field(api, "parameters")
    subjects = _field(event, "subjects") or []
    checkpoint = _field(event, "checkpoint")
    if checkpoint is not None and _field(checkpoint, "reached") is False:
        return {"status": "unknown", "measurements": dict(ZERO),
                "reason": "subject output checkpoint was not reached"}
    if not subjects:
        return {"status": "unknown", "measurements": dict(ZERO),
                "reason": "no subject output evidence for this call"}
    subject = subjects[0]
    inputs = _mapping(_field(subject, "inputs"))
    output = _field(subject, "output")
    if inputs is None or output is None:
        return {"status": "unknown", "measurements": dict(ZERO),
                "reason": "subject output or window inputs unavailable"}
    score, measurements = _measure(output, inputs, parameters)
    if not _attributable(inputs, parameters):
        rejected = (isinstance(_mapping(output), dict)
                    and _mapping(output).get("status") == "rejected"
                    and _mapping(output).get("reason") in REJECTION_REASONS)
        return {"status": "pass" if rejected else "fail", "measurements": measurements,
                "reason": "window carries no commanded motion, so only a named rejection is correct"}
    status = "pass" if score >= _parameter(parameters, "effect_min_quality") else "fail"
    return {"status": status, "measurements": measurements,
            "reason": "grade, aperture change, commanded displacement and named unavailability of this window"}

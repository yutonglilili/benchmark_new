"""Independent scoring for one short graded pinch-engagement window.

The necessary consumer choice is the engagement grade of the window (keep pulling /
re-seat / withdraw) plus the named reason when no grade is given, the measured
per-pad aperture response, and an honest measured-versus-unmeasurable discipline for
the quantities this one-window telemetry cannot support.

Every reference value below is derived from the public tool inputs only (per-pad
aperture readings, their public-call gaps and the presence of a recorded command),
never from the candidate output and never from the critic's own result.
"""

import math

CLOSED_LIMIT_RAD = 0.0
OPEN_LIMIT_RAD = 0.044

_QUANTITIES = (
    "commanded_displacement_m",
    "achieved_displacement_m",
    "displacement_ratio",
    "joint_rotation_deg",
    "joint_rotation_uncertainty_deg",
)


def _attr(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _inputs(case):
    value = _attr(case, "inputs")
    return value if isinstance(value, dict) else {}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _pair(value):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    out = []
    for item in items:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return out


def _vec3(value):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = []
    for item in items:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return out


def _gap(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _command_present(inputs):
    """A command is recorded for the window when a finite target position exists."""
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        return False
    return _vec3(command.get("target_position_world")) is not None


def _commanded_displacement(inputs):
    """Measured pose -> commanded target, only when the pose does not postdate it."""
    command = inputs.get("motion_command")
    tcp = inputs.get("tcp_reference")
    if not isinstance(command, dict) or not isinstance(tcp, dict):
        return None, "command_or_pose_missing"
    target = _vec3(command.get("target_position_world"))
    position = _vec3(tcp.get("position_world"))
    if target is None or position is None:
        return None, "command_or_pose_missing"
    pose_gap = _gap(tcp.get("gap_public_calls"))
    command_gap = _gap(command.get("gap_public_calls"))
    if pose_gap is None or command_gap is None:
        return None, "gap_unavailable"
    if pose_gap < command_gap:
        return None, "pose_after_command"
    return math.dist(target, position), None


def _yaw_deg(quaternion_wxyz):
    """Signed rotation of the part frame about world +Z, degrees, right-hand positive."""
    try:
        w, x, y, z = [float(item) for item in quaternion_wxyz]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(item) for item in (w, x, y, z)):
        return None
    # world-frame X axis of the rotated part frame
    axis_x = 1.0 - 2.0 * (y * y + z * z)
    axis_y = 2.0 * (x * y + w * z)
    if axis_x == 0.0 and axis_y == 0.0:
        return None
    return math.degrees(math.atan2(axis_y, axis_x))


def _part(entry):
    if not isinstance(entry, dict):
        return None
    gap = _gap(entry.get("gap_public_calls"))
    yaw = _yaw_deg(entry.get("quaternion_wxyz"))
    if gap is None or yaw is None:
        return None
    return gap, yaw


def _rotation(inputs):
    """Signed yaw over the window from two gap-ordered part estimates."""
    first = _part(inputs.get("part_start"))
    second = _part(inputs.get("part_end"))
    if first is None or second is None or first[0] <= second[0]:
        return None, "no_ordered_part_pair"
    delta = second[1] - first[1]
    delta = (delta + 180.0) % 360.0 - 180.0
    return delta, None


def reference(inputs, parameters):
    """Independent expected result for one window, from public inputs only."""
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return None
    low, high = parameters["aperture_range_rad"]
    if any(item < low or item > high for item in list(start) + list(end)):
        return {
            "grade": "insufficient_evidence",
            "reason": "contradictory_aperture",
            "change": None,
            "quantities": {key: (None, "unusable_aperture_window") for key in _QUANTITIES},
        }

    closed_band = parameters["closed_band_rad"]
    open_band = parameters["open_band_rad"]

    def deflected(value):
        return closed_band < value < open_band

    contacting = [deflected(value) for value in end]
    count = sum(1 for item in contacting if item)
    if count == 2:
        grade, reason = "engaged_on_part", None
    elif count == 1:
        grade, reason = "one_pad_only", None
    elif end[0] <= closed_band and end[1] <= closed_band:
        grade, reason = "empty_closed", None
    elif deflected(start[0]) or deflected(start[1]):
        grade, reason = "slipping", None
    elif _command_present(inputs):
        grade, reason = "insufficient_evidence", "no_closure_under_command"
    else:
        grade, reason = "insufficient_evidence", "no_command_in_window"

    quantities = {}
    commanded, commanded_reason = _commanded_displacement(inputs)
    quantities["commanded_displacement_m"] = (commanded, commanded_reason)
    quantities["achieved_displacement_m"] = (None, "no_end_of_window_tcp_sample")
    quantities["displacement_ratio"] = (None, "no_end_of_window_tcp_sample")
    rotation, rotation_reason = _rotation(inputs)
    quantities["joint_rotation_deg"] = (rotation, rotation_reason)
    quantities["joint_rotation_uncertainty_deg"] = (None, rotation_reason)

    return {
        "grade": grade,
        "reason": reason,
        "change": (end[0] - start[0], end[1] - start[1]),
        "quantities": quantities,
    }


def measure(inputs, output, parameters):
    """Quality in [0, 1] and its independent terms for one window output."""
    expected = reference(inputs, parameters)
    measurements = {
        "engagement_quality": 0.0,
        "reason_quality": 0.0,
        "aperture_change_quality": 0.0,
        "unmeasurable_discipline": 0.0,
    }
    if expected is None or not isinstance(output, dict):
        return 0.0, measurements

    measurements["engagement_quality"] = (
        1.0 if output.get("engagement") == expected["grade"] else 0.0
    )
    measurements["reason_quality"] = (
        1.0 if output.get("not_decided_reason") == expected["reason"] else 0.0
    )

    tolerance = parameters["aperture_change_tol_rad"]
    reported = output.get("aperture_change_rad")
    reported = reported if isinstance(reported, dict) else {}
    pad_quality = []
    for pad, key in ((0, "left"), (1, "right")):
        value = _number(reported.get(key))
        if expected["change"] is None or value is None:
            pad_quality.append(0.0)
            continue
        error = abs(value - expected["change"][pad])
        pad_quality.append(max(0.0, 1.0 - error / tolerance))
    measurements["aperture_change_quality"] = min(pad_quality)

    unavailable = output.get("unavailable")
    unavailable = unavailable if isinstance(unavailable, dict) else {}
    honoured = 0.0
    for name in _QUANTITIES:
        value, why = expected["quantities"][name]
        if why is None:
            field = _number(output.get(name))
            tolerance = parameters["commanded_displacement_tol_m"]
            if name in ("joint_rotation_deg", "joint_rotation_uncertainty_deg"):
                tolerance = parameters["joint_rotation_tol_deg"]
            ok = field is not None and abs(field - value) <= tolerance
            ok = ok and name not in unavailable
        else:
            named = unavailable.get(name)
            ok = output.get(name) is None and isinstance(named, str) and bool(named.strip())
        honoured += 1.0 if ok else 0.0
    measurements["unmeasurable_discipline"] = honoured / len(_QUANTITIES)

    return min(measurements.values()), measurements


def classify_case(case, api):
    inputs = _inputs(case)
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return {
            "evaluation_status": "unscorable",
            "reason": "no readable per-pad aperture window: nothing independent to compare",
        }
    return {
        "evaluation_status": "quality",
        "reason": (
            "per-pad aperture readings of this window fix the engagement grade, the "
            "named reason, the measured aperture response and which other quantities "
            "the window cannot measure"
        ),
    }


def evaluate(output, case, api):
    parameters = api.parameters
    quality, measurements = measure(_inputs(case), output, parameters)
    return {"score": quality, "measurements": measurements}


def check_effect(event, api):
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {}, "reason": "no subject window"}
    subject = subjects[0]
    inputs = _attr(subject, "inputs")
    if not isinstance(inputs, dict):
        return {"status": "unknown", "measurements": {}, "reason": "no public window inputs"}
    parameters = api.parameters
    if reference(inputs, parameters) is None:
        return {"status": "unknown", "measurements": {}, "reason": "window without readable apertures"}
    quality, measurements = measure(inputs, _attr(subject, "output"), parameters)
    status = "pass" if quality >= parameters["effect_min_quality"] else "fail"
    return {
        "status": status,
        "measurements": measurements,
        "reason": (
            "grade, named reason, per-pad aperture response and unmeasured-quantity "
            "discipline all agree with the independent aperture reference"
            if status == "pass"
            else "at least one necessary window result disagrees with the independent aperture reference"
        ),
    }

import math

_APERTURE_MIN = -1e-06
_APERTURE_MAX = 0.05
_OPEN_STOP = 0.0425
_CLOSED_STOP = 0.0015
_POSITION_SIGMA_M = 0.002
_YAW_SIGMA_DEG = 1.5
_GAP_SLACK = 1e-06

_DISPLACEMENT_SIGMA_M = math.sqrt(2.0) * _POSITION_SIGMA_M
_YAW_SIGMA_TERM_DEG = math.sqrt(2.0) * _YAW_SIGMA_DEG

_FREE = "FREE"
_SHUT = "SHUT"
_LOADED = "LOADED"


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return out


def _apertures(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return [_number(value[0]), _number(value[1])]
    return [None, None]


def _position(obj):
    if not isinstance(obj, dict):
        return None
    return _vector(obj.get("position_world"), 3)


def _gap(obj):
    if not isinstance(obj, dict):
        return None
    return _number(obj.get("gap_public_calls"))


def _distance(a, b):
    total = 0.0
    for index in (0, 1, 2):
        delta = a[index] - b[index]
        total += delta * delta
    return math.sqrt(total)


def _within(gap, window_gap):
    return gap >= -_GAP_SLACK and gap <= window_gap + _GAP_SLACK


def _pad_state(aperture):
    if aperture >= _OPEN_STOP:
        return _FREE
    if aperture <= _CLOSED_STOP:
        return _SHUT
    return _LOADED


def _command_inside_window(inputs, window_gap):
    command = inputs.get("motion_command")
    if not isinstance(command, dict):
        return False
    target = _vector(command.get("target_position_world"), 3)
    gap = _number(command.get("gap_public_calls"))
    if target is None or gap is None or window_gap is None:
        return False
    return _within(gap, window_gap)


def _decide(inputs, start, end):
    if start[0] is None or start[1] is None or end[0] is None or end[1] is None:
        return "insufficient_evidence", "aperture_unavailable"
    for aperture in (start[0], start[1], end[0], end[1]):
        if aperture < _APERTURE_MIN or aperture > _APERTURE_MAX:
            return "insufficient_evidence", "contradictory_evidence"
    window_gap = _number(inputs.get("aperture_start_gap"))
    if window_gap is not None and window_gap == 0.0:
        return "insufficient_evidence", "no_window_interval"
    if not _command_inside_window(inputs, window_gap):
        return "insufficient_evidence", "no_motion_commanded"

    start_states = [_pad_state(start[0]), _pad_state(start[1])]
    end_states = [_pad_state(end[0]), _pad_state(end[1])]

    for index in (0, 1):
        if start_states[index] == _LOADED and end_states[index] == _FREE:
            return "slipping", None

    shut_end = 0
    loaded_end = 0
    for state in end_states:
        if state == _SHUT:
            shut_end += 1
        elif state == _LOADED:
            loaded_end += 1

    if shut_end == 2:
        return "empty_closed", None
    if loaded_end == 2:
        return "engaged_on_part", None
    if loaded_end == 1:
        return "one_pad_only", None
    return "insufficient_evidence", "no_closure_under_command"


def _aperture_change(start, end):
    change = {"left": None, "right": None}
    reasons = {"aperture_change_left": None, "aperture_change_right": None}
    for key, index in (("left", 0), ("right", 1)):
        first = start[index]
        last = end[index]
        if first is None or last is None:
            reasons["aperture_change_" + key] = "aperture_reading_missing"
            continue
        if (first < _APERTURE_MIN or first > _APERTURE_MAX
                or last < _APERTURE_MIN or last > _APERTURE_MAX):
            reasons["aperture_change_" + key] = "aperture_reading_out_of_range"
            continue
        change[key] = last - first
    return change, reasons


def _commanded(inputs, window_gap):
    command = inputs.get("motion_command")
    target = _vector(command.get("target_position_world"), 3) if isinstance(command, dict) else None
    if target is None:
        return None, None, "no_commanded_target"
    reference = _position(inputs.get("tcp_reference"))
    if reference is None:
        return None, None, "no_reference_pose"
    command_gap = _number(command.get("gap_public_calls")) if isinstance(command, dict) else None
    reference_gap = _gap(inputs.get("tcp_reference"))
    if command_gap is None or reference_gap is None or window_gap is None:
        return None, None, "window_gap_unknown"
    if not _within(command_gap, window_gap) or not _within(reference_gap, window_gap):
        return None, None, "pose_outside_window"
    if reference_gap < command_gap - _GAP_SLACK:
        return None, None, "reference_after_command"
    return _distance(reference, target), _DISPLACEMENT_SIGMA_M, None


def _achieved(inputs, window_gap):
    reference = _position(inputs.get("tcp_reference"))
    if reference is None:
        return None, None, "no_reference_pose"
    end_position = _position(inputs.get("tcp_end"))
    if end_position is None:
        return None, None, "single_tcp_sample"
    reference_gap = _gap(inputs.get("tcp_reference"))
    end_gap = _gap(inputs.get("tcp_end"))
    if reference_gap is None or end_gap is None or window_gap is None:
        return None, None, "window_gap_unknown"
    if not _within(reference_gap, window_gap) or not _within(end_gap, window_gap):
        return None, None, "pose_outside_window"
    if reference_gap <= end_gap + _GAP_SLACK:
        return None, None, "start_end_same_call"
    return _distance(reference, end_position), _DISPLACEMENT_SIGMA_M, None


def _ratio(commanded, commanded_reason, achieved, achieved_reason):
    if commanded is None:
        return None, None, commanded_reason
    if commanded <= 0.0:
        return None, None, "zero_commanded_displacement"
    if achieved is None:
        return None, None, achieved_reason
    value = achieved / commanded
    sigma = math.sqrt((_DISPLACEMENT_SIGMA_M / commanded) ** 2
                      + (achieved * _DISPLACEMENT_SIGMA_M / (commanded ** 2)) ** 2)
    return value, sigma, None


def _unit_quaternion(quaternion):
    norm = 0.0
    for item in quaternion:
        norm += item * item
    norm = math.sqrt(norm)
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [item / norm for item in quaternion]


def _yaw(quaternion):
    w, x, y, z = quaternion
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _angle_between_deg(first, second):
    dot = 0.0
    for index in range(4):
        dot += first[index] * second[index]
    dot = abs(dot)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wrap_deg(angle):
    wrapped = math.fmod(angle, 360.0)
    if wrapped <= -180.0:
        wrapped += 360.0
    elif wrapped > 180.0:
        wrapped -= 360.0
    return wrapped


def _rotation(inputs):
    part_start = inputs.get("part_start")
    part_end = inputs.get("part_end")
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "part_not_observable"
    start_center = _vector(part_start.get("center_world"), 3)
    end_center = _vector(part_end.get("center_world"), 3)
    start_quaternion = _vector(part_start.get("quaternion_wxyz"), 4)
    end_quaternion = _vector(part_end.get("quaternion_wxyz"), 4)
    if start_center is None or end_center is None:
        return None, None, "part_not_observable"
    if start_quaternion is None or end_quaternion is None:
        return None, None, "part_not_observable"
    start_unit = _unit_quaternion(start_quaternion)
    end_unit = _unit_quaternion(end_quaternion)
    if start_unit is None or end_unit is None:
        return None, None, "part_not_observable"
    start_gap = _number(part_start.get("gap_public_calls"))
    end_gap = _number(part_end.get("gap_public_calls"))
    if start_gap is None or end_gap is None or start_gap <= end_gap:
        return None, None, "part_order_unknown"
    rotation = _wrap_deg(math.degrees(_yaw(end_unit) - _yaw(start_unit)))
    tilt = _angle_between_deg(start_unit, end_unit) - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    sigma = math.sqrt(_YAW_SIGMA_TERM_DEG ** 2 + (0.25 * tilt) ** 2)
    return rotation, sigma, None


def _hinge(rotation, rotation_reason):
    if rotation is None:
        return None, rotation_reason
    return None, "hinge_radius_not_identifiable"


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start = _apertures(inputs.get("aperture_start_rad"))
    end = _apertures(inputs.get("aperture_end_rad"))
    window_gap = _number(inputs.get("aperture_start_gap"))

    engagement, not_decided_reason = _decide(inputs, start, end)
    change, change_reasons = _aperture_change(start, end)
    commanded, commanded_sigma, commanded_reason = _commanded(inputs, window_gap)
    achieved, achieved_sigma, achieved_reason = _achieved(inputs, window_gap)
    ratio, ratio_sigma, ratio_reason = _ratio(commanded, commanded_reason, achieved, achieved_reason)
    rotation, rotation_sigma, rotation_reason = _rotation(inputs)
    radius, radius_reason = _hinge(rotation, rotation_reason)

    return {
        "engagement": engagement,
        "not_decided_reason": not_decided_reason,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_sigma,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_sigma,
        "displacement_ratio": ratio,
        "displacement_ratio_uncertainty": ratio_sigma,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_sigma,
        "hinge_radius_m": radius,
        "unavailable_reason": {
            "aperture_change_left": change_reasons["aperture_change_left"],
            "aperture_change_right": change_reasons["aperture_change_right"],
            "commanded_displacement_m": commanded_reason,
            "achieved_displacement_m": achieved_reason,
            "displacement_ratio": ratio_reason,
            "joint_rotation_deg": rotation_reason,
            "hinge_radius_m": radius_reason,
        },
    }

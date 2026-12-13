import math

_CFG = {
    "aperture_min": -1e-06,
    "aperture_max": 0.05,
    "open_stop": 0.0425,
    "closed_stop": 0.0015,
    "position_sigma_m": 0.002,
    "yaw_sigma_deg": 1.5,
    "gap_slack": 1e-06,
}

_FREE = "free"
_SHUT = "shut"
_LOADED = "loaded"

_DISPLACEMENT_SIGMA_M = math.sqrt(2.0) * _CFG["position_sigma_m"]
_YAW_QUADRATURE_DEG = math.sqrt(2.0) * _CFG["yaw_sigma_deg"]


def _f(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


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


def _pads(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return [_f(value[0]), _f(value[1])]
    return [None, None]


def _pos(obj):
    if not isinstance(obj, dict):
        return None
    return _vec(obj.get("position_world"), 3)


def _gap_of(obj):
    if not isinstance(obj, dict):
        return None
    return _f(obj.get("gap_public_calls"))


def _norm(a, b):
    total = 0.0
    for index in (0, 1, 2):
        delta = a[index] - b[index]
        total += delta * delta
    return math.sqrt(total)


def _in_window(gap, window_gap):
    return gap >= -_CFG["gap_slack"] and gap <= window_gap + _CFG["gap_slack"]


def _classify(aperture):
    if aperture >= _CFG["open_stop"]:
        return _FREE
    if aperture <= _CFG["closed_stop"]:
        return _SHUT
    return _LOADED


def _facts(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start = _pads(inputs.get("aperture_start_rad"))
    end = _pads(inputs.get("aperture_end_rad"))
    window_gap = _f(inputs.get("aperture_start_gap"))
    command = inputs.get("motion_command")
    command_pos = _vec(command.get("target_position_world"), 3) if isinstance(command, dict) else None
    command_gap = _f(command.get("gap_public_calls")) if isinstance(command, dict) else None
    command_ok = False
    if command_pos is not None and command_gap is not None and window_gap is not None:
        command_ok = _in_window(command_gap, window_gap)
    return {
        "inputs": inputs,
        "start": start,
        "end": end,
        "readings": [start[0], start[1], end[0], end[1]],
        "window_gap": window_gap,
        "command_ok": command_ok,
        "start_states": None if (start[0] is None or start[1] is None) else [_classify(start[0]), _classify(start[1])],
        "end_states": None if (end[0] is None or end[1] is None) else [_classify(end[0]), _classify(end[1])],
    }


def _rule_readings_present(facts):
    if any(reading is None for reading in facts["readings"]):
        return ("insufficient_evidence", "aperture_unavailable")
    return None


def _rule_readings_sane(facts):
    for reading in facts["readings"]:
        if reading < _CFG["aperture_min"] or reading > _CFG["aperture_max"]:
            return ("insufficient_evidence", "contradictory_evidence")
    return None


def _rule_window_interval(facts):
    if facts["window_gap"] is not None and facts["window_gap"] == 0.0:
        return ("insufficient_evidence", "no_window_interval")
    return None


def _rule_command_present(facts):
    if facts["command_ok"]:
        return None
    return ("insufficient_evidence", "no_motion_commanded")


def _rule_release(facts):
    for index in (0, 1):
        if facts["start_states"][index] == _LOADED and facts["end_states"][index] == _FREE:
            return ("slipping", None)
    return None


def _rule_both_shut(facts):
    if facts["end_states"][0] == _SHUT and facts["end_states"][1] == _SHUT:
        return ("empty_closed", None)
    return None


def _rule_both_loaded(facts):
    if facts["end_states"][0] == _LOADED and facts["end_states"][1] == _LOADED:
        return ("engaged_on_part", None)
    return None


def _rule_single_loaded(facts):
    loaded = 0
    for state in facts["end_states"]:
        if state == _LOADED:
            loaded += 1
    if loaded == 1:
        return ("one_pad_only", None)
    return None


_RULES = (
    _rule_readings_present,
    _rule_readings_sane,
    _rule_window_interval,
    _rule_command_present,
    _rule_release,
    _rule_both_shut,
    _rule_both_loaded,
    _rule_single_loaded,
)

_DEFAULT_VERDICT = ("insufficient_evidence", "no_closure_under_command")


def _verdict(facts):
    for rule in _RULES:
        result = rule(facts)
        if result is not None:
            return result
    return _DEFAULT_VERDICT


def _changes(facts):
    values = {"left": None, "right": None}
    reasons = {"aperture_change_left": None, "aperture_change_right": None}
    for key, index in (("left", 0), ("right", 1)):
        first = facts["start"][index]
        last = facts["end"][index]
        if first is None or last is None:
            reasons["aperture_change_" + key] = "aperture_reading_missing"
            continue
        if (first < _CFG["aperture_min"] or first > _CFG["aperture_max"]
                or last < _CFG["aperture_min"] or last > _CFG["aperture_max"]):
            reasons["aperture_change_" + key] = "aperture_reading_out_of_range"
            continue
        values[key] = last - first
    return values, reasons


def _commanded(facts):
    inputs = facts["inputs"]
    window_gap = facts["window_gap"]
    command = inputs.get("motion_command")
    target = _vec(command.get("target_position_world"), 3) if isinstance(command, dict) else None
    if target is None:
        return None, None, "no_commanded_target"
    reference = _pos(inputs.get("tcp_reference"))
    if reference is None:
        return None, None, "no_reference_pose"
    command_gap = _f(command.get("gap_public_calls")) if isinstance(command, dict) else None
    reference_gap = _gap_of(inputs.get("tcp_reference"))
    if command_gap is None or reference_gap is None or window_gap is None:
        return None, None, "window_gap_unknown"
    if not _in_window(command_gap, window_gap) or not _in_window(reference_gap, window_gap):
        return None, None, "pose_outside_window"
    if reference_gap < command_gap - _CFG["gap_slack"]:
        return None, None, "reference_after_command"
    return _norm(reference, target), _DISPLACEMENT_SIGMA_M, None


def _achieved(facts):
    inputs = facts["inputs"]
    window_gap = facts["window_gap"]
    reference = _pos(inputs.get("tcp_reference"))
    if reference is None:
        return None, None, "no_reference_pose"
    end_position = _pos(inputs.get("tcp_end"))
    if end_position is None:
        return None, None, "single_tcp_sample"
    reference_gap = _gap_of(inputs.get("tcp_reference"))
    end_gap = _gap_of(inputs.get("tcp_end"))
    if reference_gap is None or end_gap is None or window_gap is None:
        return None, None, "window_gap_unknown"
    if not _in_window(reference_gap, window_gap) or not _in_window(end_gap, window_gap):
        return None, None, "pose_outside_window"
    if reference_gap <= end_gap + _CFG["gap_slack"]:
        return None, None, "start_end_same_call"
    return _norm(reference, end_position), _DISPLACEMENT_SIGMA_M, None


def _quotient(commanded, commanded_reason, achieved, achieved_reason):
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


def _normalise(quaternion):
    total = 0.0
    for item in quaternion:
        total += item * item
    total = math.sqrt(total)
    if not math.isfinite(total) or total <= 0.0:
        return None
    return [item / total for item in quaternion]


def _yaw_of(quaternion):
    w, x, y, z = quaternion
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _separation_deg(first, second):
    dot = 0.0
    for index in range(4):
        dot += first[index] * second[index]
    dot = abs(dot)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wrap(angle):
    value = math.fmod(angle, 360.0)
    if value <= -180.0:
        value += 360.0
    elif value > 180.0:
        value -= 360.0
    return value


def _rotation(facts):
    inputs = facts["inputs"]
    part_start = inputs.get("part_start")
    part_end = inputs.get("part_end")
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "part_not_observable"
    start_center = _vec(part_start.get("center_world"), 3)
    end_center = _vec(part_end.get("center_world"), 3)
    start_quaternion = _vec(part_start.get("quaternion_wxyz"), 4)
    end_quaternion = _vec(part_end.get("quaternion_wxyz"), 4)
    if start_center is None or end_center is None:
        return None, None, "part_not_observable"
    if start_quaternion is None or end_quaternion is None:
        return None, None, "part_not_observable"
    start_unit = _normalise(start_quaternion)
    end_unit = _normalise(end_quaternion)
    if start_unit is None or end_unit is None:
        return None, None, "part_not_observable"
    start_gap = _f(part_start.get("gap_public_calls"))
    end_gap = _f(part_end.get("gap_public_calls"))
    if start_gap is None or end_gap is None or start_gap <= end_gap:
        return None, None, "part_order_unknown"
    rotation = _wrap(math.degrees(_yaw_of(end_unit) - _yaw_of(start_unit)))
    tilt = _separation_deg(start_unit, end_unit) - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    sigma = math.sqrt(_YAW_QUADRATURE_DEG ** 2 + (0.25 * tilt) ** 2)
    return rotation, sigma, None


def run(inputs):
    facts = _facts(inputs)
    engagement, not_decided_reason = _verdict(facts)
    change, change_reasons = _changes(facts)
    commanded, commanded_sigma, commanded_reason = _commanded(facts)
    achieved, achieved_sigma, achieved_reason = _achieved(facts)
    ratio, ratio_sigma, ratio_reason = _quotient(commanded, commanded_reason, achieved, achieved_reason)
    rotation, rotation_sigma, rotation_reason = _rotation(facts)
    if rotation is None:
        radius = None
        radius_reason = rotation_reason
    else:
        radius = None
        radius_reason = "hinge_radius_not_identifiable"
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

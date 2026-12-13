import math

_APERTURE_MIN = -1e-06
_APERTURE_MAX = 0.05
_OPEN_STOP = 0.0425
_CLOSED_STOP = 0.0015
_POSITION_SIGMA_M = 0.002
_YAW_SIGMA_DEG = 1.5
_GAP_SLACK = 1e-06

_DISPLACEMENT_SIGMA_M = math.sqrt(2.0) * _POSITION_SIGMA_M
_YAW_QUADRATURE_DEG = math.sqrt(2.0) * _YAW_SIGMA_DEG

_FREE = "free"
_SHUT = "shut"
_LOADED = "loaded"

_END_VERDICT = {
    (_SHUT, _SHUT): ("empty_closed", None),
    (_LOADED, _LOADED): ("engaged_on_part", None),
    (_LOADED, _SHUT): ("one_pad_only", None),
    (_SHUT, _LOADED): ("one_pad_only", None),
    (_LOADED, _FREE): ("one_pad_only", None),
    (_FREE, _LOADED): ("one_pad_only", None),
}

_NO_CLOSURE = ("insufficient_evidence", "no_closure_under_command")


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


def _pads(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return [_number(value[0]), _number(value[1])]
    return [None, None]


def _distance(a, b):
    total = 0.0
    for index in (0, 1, 2):
        delta = a[index] - b[index]
        total += delta * delta
    return math.sqrt(total)


def _inside(gap, window_gap):
    return gap >= -_GAP_SLACK and gap <= window_gap + _GAP_SLACK


def _state_of(aperture):
    if aperture >= _OPEN_STOP:
        return _FREE
    if aperture <= _CLOSED_STOP:
        return _SHUT
    return _LOADED


def _wrap_degrees(angle):
    value = math.fmod(angle, 360.0)
    if value <= -180.0:
        value += 360.0
    elif value > 180.0:
        value -= 360.0
    return value


def _normalise(quaternion):
    total = 0.0
    for item in quaternion:
        total += item * item
    total = math.sqrt(total)
    if not math.isfinite(total) or total <= 0.0:
        return None
    return [item / total for item in quaternion]


def _yaw(quaternion):
    w, x, y, z = quaternion
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _orientation_gap_deg(first, second):
    dot = 0.0
    for index in range(4):
        dot += first[index] * second[index]
    dot = abs(dot)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


class _Window(object):
    def __init__(self, inputs):
        self.inputs = inputs if isinstance(inputs, dict) else {}
        self.window_gap = _number(self.inputs.get("aperture_start_gap"))
        self.start = _pads(self.inputs.get("aperture_start_rad"))
        self.end = _pads(self.inputs.get("aperture_end_rad"))
        self._cache = {}

    # --- decoded references -------------------------------------------------
    def reference_position(self):
        pose = self.inputs.get("tcp_reference")
        if not isinstance(pose, dict):
            return None
        return _vector(pose.get("position_world"), 3)

    def reference_gap(self):
        pose = self.inputs.get("tcp_reference")
        if not isinstance(pose, dict):
            return None
        return _number(pose.get("gap_public_calls"))

    def end_position(self):
        pose = self.inputs.get("tcp_end")
        if not isinstance(pose, dict):
            return None
        return _vector(pose.get("position_world"), 3)

    def end_gap(self):
        pose = self.inputs.get("tcp_end")
        if not isinstance(pose, dict):
            return None
        return _number(pose.get("gap_public_calls"))

    def command(self):
        return self.inputs.get("motion_command")

    def command_target(self):
        command = self.command()
        if not isinstance(command, dict):
            return None
        return _vector(command.get("target_position_world"), 3)

    def command_gap(self):
        command = self.command()
        if not isinstance(command, dict):
            return None
        return _number(command.get("gap_public_calls"))

    # --- grade --------------------------------------------------------------
    def command_inside(self):
        target = self.command_target()
        gap = self.command_gap()
        if target is None or gap is None or self.window_gap is None:
            return False
        return _inside(gap, self.window_gap)

    def engagement(self):
        readings = [self.start[0], self.start[1], self.end[0], self.end[1]]
        for reading in readings:
            if reading is None:
                return ("insufficient_evidence", "aperture_unavailable")
        for reading in readings:
            if reading < _APERTURE_MIN or reading > _APERTURE_MAX:
                return ("insufficient_evidence", "contradictory_evidence")
        if self.window_gap is not None and self.window_gap == 0.0:
            return ("insufficient_evidence", "no_window_interval")
        if not self.command_inside():
            return ("insufficient_evidence", "no_motion_commanded")

        start_states = [_state_of(self.start[0]), _state_of(self.start[1])]
        end_states = [_state_of(self.end[0]), _state_of(self.end[1])]

        for index in (0, 1):
            if start_states[index] == _LOADED and end_states[index] == _FREE:
                return ("slipping", None)

        return _END_VERDICT.get((end_states[0], end_states[1]), _NO_CLOSURE)

    # --- measurements -------------------------------------------------------
    def aperture_change(self):
        values = {"left": None, "right": None}
        reasons = {"aperture_change_left": None, "aperture_change_right": None}
        for key, index in (("left", 0), ("right", 1)):
            first = self.start[index]
            last = self.end[index]
            if first is None or last is None:
                reasons["aperture_change_" + key] = "aperture_reading_missing"
                continue
            if (first < _APERTURE_MIN or first > _APERTURE_MAX
                    or last < _APERTURE_MIN or last > _APERTURE_MAX):
                reasons["aperture_change_" + key] = "aperture_reading_out_of_range"
                continue
            values[key] = last - first
        return values, reasons

    def commanded(self):
        target = self.command_target()
        if target is None:
            return None, None, "no_commanded_target"
        reference = self.reference_position()
        if reference is None:
            return None, None, "no_reference_pose"
        command_gap = self.command_gap()
        reference_gap = self.reference_gap()
        if command_gap is None or reference_gap is None or self.window_gap is None:
            return None, None, "window_gap_unknown"
        if not _inside(command_gap, self.window_gap) or not _inside(reference_gap, self.window_gap):
            return None, None, "pose_outside_window"
        if reference_gap < command_gap - _GAP_SLACK:
            return None, None, "reference_after_command"
        return _distance(reference, target), _DISPLACEMENT_SIGMA_M, None

    def achieved(self):
        reference = self.reference_position()
        if reference is None:
            return None, None, "no_reference_pose"
        end_position = self.end_position()
        if end_position is None:
            return None, None, "single_tcp_sample"
        reference_gap = self.reference_gap()
        end_gap = self.end_gap()
        if reference_gap is None or end_gap is None or self.window_gap is None:
            return None, None, "window_gap_unknown"
        if not _inside(reference_gap, self.window_gap) or not _inside(end_gap, self.window_gap):
            return None, None, "pose_outside_window"
        if reference_gap <= end_gap + _GAP_SLACK:
            return None, None, "start_end_same_call"
        return _distance(reference, end_position), _DISPLACEMENT_SIGMA_M, None

    def ratio(self, commanded, commanded_reason, achieved, achieved_reason):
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

    def rotation(self):
        part_start = self.inputs.get("part_start")
        part_end = self.inputs.get("part_end")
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
        start_unit = _normalise(start_quaternion)
        end_unit = _normalise(end_quaternion)
        if start_unit is None or end_unit is None:
            return None, None, "part_not_observable"
        start_gap = _number(part_start.get("gap_public_calls"))
        end_gap = _number(part_end.get("gap_public_calls"))
        if start_gap is None or end_gap is None or start_gap <= end_gap:
            return None, None, "part_order_unknown"
        value = _wrap_degrees(math.degrees(_yaw(end_unit) - _yaw(start_unit)))
        tilt = _orientation_gap_deg(start_unit, end_unit) - abs(value)
        if tilt < 0.0:
            tilt = 0.0
        sigma = math.sqrt(_YAW_QUADRATURE_DEG ** 2 + (0.25 * tilt) ** 2)
        return value, sigma, None


def run(inputs):
    window = _Window(inputs)
    engagement, not_decided_reason = window.engagement()
    change, change_reasons = window.aperture_change()
    commanded, commanded_sigma, commanded_reason = window.commanded()
    achieved, achieved_sigma, achieved_reason = window.achieved()
    ratio, ratio_sigma, ratio_reason = window.ratio(
        commanded, commanded_reason, achieved, achieved_reason)
    rotation, rotation_sigma, rotation_reason = window.rotation()
    if rotation is None:
        radius_reason = rotation_reason
    else:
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
        "hinge_radius_m": None,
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

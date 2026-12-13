'''candidate_03: integer pad codes with a precomputed end-state truth table.

Each aperture is reduced to one of three physical pad codes, and the complete
(start-left, start-right, end-left, end-right) table of 81 combinations is
built once from the published branch order, so the decision after the window
and command preconditions is a single dictionary lookup. Measured quantities
are assembled from independent probes. Standard library only (math); metres,
radians, world frame.
'''

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_SANE_MIN_RAD = -1e-06
APERTURE_SANE_MAX_RAD = 0.05
TCP_POSITION_SIGMA_M = 0.002
PART_ORIENT_SIGMA_DEG = 1.5
TILT_LEAK_FRACTION = 0.25

PAD_OPEN = 0
PAD_CLOSED = 1
PAD_LOADED = 2
PAD_INVALID = 3


def _pad_code(reading):
    if reading is None:
        return PAD_INVALID
    if reading >= OPEN_LIMIT_RAD:
        return PAD_OPEN
    if reading <= CLOSED_LIMIT_RAD:
        return PAD_CLOSED
    return PAD_LOADED


def _grade_from_codes(start_codes, end_codes):
    for index in (0, 1):
        if start_codes[index] == PAD_LOADED and end_codes[index] != PAD_LOADED:
            return 'slipping', None
    if end_codes[0] == PAD_OPEN and end_codes[1] == PAD_OPEN:
        return 'insufficient_evidence', 'gripper_open_no_closure'
    if end_codes[0] == PAD_LOADED and end_codes[1] == PAD_LOADED:
        return 'engaged_on_part', None
    if end_codes[0] == PAD_CLOSED and end_codes[1] == PAD_CLOSED:
        return 'empty_closed', None
    if (end_codes[0] == PAD_LOADED) != (end_codes[1] == PAD_LOADED):
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


STATE_TABLE = {
    (first, second, third, fourth): _grade_from_codes((first, second), (third, fourth))
    for first in (PAD_OPEN, PAD_CLOSED, PAD_LOADED)
    for second in (PAD_OPEN, PAD_CLOSED, PAD_LOADED)
    for third in (PAD_OPEN, PAD_CLOSED, PAD_LOADED)
    for fourth in (PAD_OPEN, PAD_CLOSED, PAD_LOADED)
}


def _as_number(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(result):
        return result
    return None


def _two_readings(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return (None, None)
    try:
        if len(value) < 2:
            return (None, None)
        return (_as_number(value[0]), _as_number(value[1]))
    except (TypeError, IndexError, KeyError):
        return (None, None)


def _finite_sequence(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        if len(value) != size:
            return None
    except TypeError:
        return None
    result = []
    for item in value:
        number = _as_number(item)
        if number is None:
            return None
        result.append(number)
    return result


def _call_gap(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(result):
        return result
    return None


def _pose_gap(record):
    if not isinstance(record, dict):
        return None
    return _call_gap(record.get('gap_public_calls'))


def _pose_vector(record, field, size):
    if not isinstance(record, dict):
        return None
    return _finite_sequence(record.get(field), size)


def _euclid(first, second):
    total = 0.0
    for index in (0, 1, 2):
        delta = first[index] - second[index]
        total += delta * delta
    return math.sqrt(total)


def _unit_quaternion(values):
    norm = math.sqrt(sum(item * item for item in values))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [item / norm for item in values]


def _yaw_degrees(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_180(angle):
    return (angle + 180.0) % 360.0 - 180.0


def _decide(start_rad, end_rad, start_gap, motion_command):
    for reading in (start_rad[0], start_rad[1], end_rad[0], end_rad[1]):
        if reading is None or reading < APERTURE_SANE_MIN_RAD or reading > APERTURE_SANE_MAX_RAD:
            return 'insufficient_evidence', 'aperture_unavailable'
    if start_gap is None or start_gap < 1:
        return 'insufficient_evidence', 'contradictory_evidence'
    if not isinstance(motion_command, dict):
        return 'insufficient_evidence', 'no_motion_commanded'
    command_gap = _pose_gap(motion_command)
    if command_gap is None or command_gap < 0.0 or command_gap > start_gap:
        return 'insufficient_evidence', 'no_motion_commanded'
    key = (_pad_code(start_rad[0]), _pad_code(start_rad[1]),
           _pad_code(end_rad[0]), _pad_code(end_rad[1]))
    return STATE_TABLE[key]


def _commanded(tcp_reference, motion_command, window_hi):
    if not isinstance(tcp_reference, dict) or not isinstance(motion_command, dict):
        return None, None, 'no_tcp_reference'
    reference_gap = _pose_gap(tcp_reference)
    command_gap = _pose_gap(motion_command)
    if reference_gap is None or command_gap is None or window_hi is None:
        return None, None, 'no_tcp_reference'
    if reference_gap < 0.0 or command_gap < 0.0:
        return None, None, 'no_tcp_reference'
    if reference_gap > window_hi or command_gap > window_hi:
        return None, None, 'no_tcp_reference'
    if not reference_gap > command_gap:
        return None, None, 'reference_not_before_command'
    reference_position = _pose_vector(tcp_reference, 'position_world', 3)
    target_position = _pose_vector(motion_command, 'target_position_world', 3)
    if reference_position is None or target_position is None:
        return None, None, 'no_tcp_reference'
    return _euclid(reference_position, target_position), TCP_POSITION_SIGMA_M, None


def _achieved(tcp_reference, tcp_end, window_hi):
    if not isinstance(tcp_reference, dict) or not isinstance(tcp_end, dict):
        return None, None, 'single_tcp_sample'
    reference_gap = _pose_gap(tcp_reference)
    end_gap = _pose_gap(tcp_end)
    if reference_gap is None or end_gap is None or window_hi is None:
        return None, None, 'single_tcp_sample'
    if reference_gap < 0.0 or end_gap < 0.0:
        return None, None, 'single_tcp_sample'
    if reference_gap > window_hi or end_gap > window_hi:
        return None, None, 'single_tcp_sample'
    if not end_gap < reference_gap:
        return None, None, 'single_tcp_sample'
    first = _pose_vector(tcp_reference, 'position_world', 3)
    second = _pose_vector(tcp_end, 'position_world', 3)
    if first is None or second is None:
        return None, None, 'single_tcp_sample'
    return _euclid(first, second), TCP_POSITION_SIGMA_M * math.sqrt(2.0), None


def _ratio(achieved, achieved_sigma, commanded, commanded_sigma):
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if commanded == 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    sigma = math.sqrt((achieved_sigma / commanded) ** 2 + (value * commanded_sigma / commanded) ** 2)
    return value, sigma, None


def _rotation(part_start, part_end):
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, 'single_part_observation'
    start_gap = _pose_gap(part_start)
    end_gap = _pose_gap(part_end)
    if start_gap is None or end_gap is None:
        return None, None, 'single_part_observation'
    if not end_gap < start_gap:
        return None, None, 'single_part_observation'
    q_start = _pose_vector(part_start, 'quaternion_wxyz', 4)
    q_end = _pose_vector(part_end, 'quaternion_wxyz', 4)
    if q_start is None or q_end is None:
        return None, None, 'single_part_observation'
    unit_start = _unit_quaternion(q_start)
    unit_end = _unit_quaternion(q_end)
    if unit_start is None or unit_end is None:
        return None, None, 'single_part_observation'
    angle = _wrap_180(_yaw_degrees(unit_end) - _yaw_degrees(unit_start))
    dot = min(1.0, abs(sum(unit_start[index] * unit_end[index] for index in range(4))))
    tilt = max(0.0, math.degrees(2.0 * math.acos(dot)) - abs(angle))
    sigma = math.sqrt((math.sqrt(2.0) * PART_ORIENT_SIGMA_DEG) ** 2 + (TILT_LEAK_FRACTION * tilt) ** 2)
    return angle, sigma, None


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start_rad = _two_readings(inputs.get('aperture_start_rad'))
    end_rad = _two_readings(inputs.get('aperture_end_rad'))
    start_gap = _call_gap(inputs.get('aperture_start_gap'))
    motion_command = inputs.get('motion_command')
    engagement, not_decided_reason = _decide(start_rad, end_rad, start_gap, motion_command)
    sane = True
    for reading in (start_rad[0], start_rad[1], end_rad[0], end_rad[1]):
        if reading is None or reading < APERTURE_SANE_MIN_RAD or reading > APERTURE_SANE_MAX_RAD:
            sane = False
    if sane:
        aperture = {'left': end_rad[0] - start_rad[0], 'right': end_rad[1] - start_rad[1]}
        aperture_reason = None
    else:
        aperture = {'left': None, 'right': None}
        aperture_reason = 'aperture_unavailable'
    window_hi = start_gap if (start_gap is not None and start_gap >= 0.0) else None
    commanded, commanded_sigma, commanded_reason = _commanded(inputs.get('tcp_reference'), motion_command, window_hi)
    achieved, achieved_sigma, achieved_reason = _achieved(inputs.get('tcp_reference'), inputs.get('tcp_end'), window_hi)
    ratio, ratio_sigma, ratio_reason = _ratio(achieved, achieved_sigma, commanded, commanded_sigma)
    rotation, rotation_sigma, rotation_reason = _rotation(inputs.get('part_start'), inputs.get('part_end'))
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided_reason,
        'aperture_change_rad': aperture,
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_sigma,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_sigma,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_sigma,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_sigma,
        'hinge_radius_m': None,
        'hinge_radius_uncertainty_m': None,
        'unavailable_reason': {
            'aperture_change_rad': aperture_reason,
            'commanded_displacement_m': commanded_reason,
            'achieved_displacement_m': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation_deg': rotation_reason,
            'hinge_radius_m': 'part_center_not_tracked_point',
        },
    }

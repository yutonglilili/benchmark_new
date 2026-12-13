'''candidate_02: declarative ordered predicate table over prepared features.

Same published rule table as candidate_01, but the decision is data: RULE_ROWS
is an ordered tuple of (flag, grade, reason) rows interpreted by one loop, and
each measured quantity is a separate probe returning value, uncertainty and a
named reason. Standard library only (math); metres, radians, world frame.
'''

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_SANE_MIN_RAD = -1e-06
APERTURE_SANE_MAX_RAD = 0.05
TCP_POSITION_SIGMA_M = 0.002
PART_ORIENT_SIGMA_DEG = 1.5
TILT_LEAK_FRACTION = 0.25

RULE_ROWS = (
    ('aperture_bad', 'insufficient_evidence', 'aperture_unavailable'),
    ('window_bad', 'insufficient_evidence', 'contradictory_evidence'),
    ('command_bad', 'insufficient_evidence', 'no_motion_commanded'),
    ('released', 'slipping', None),
    ('both_open', 'insufficient_evidence', 'gripper_open_no_closure'),
    ('both_loaded', 'engaged_on_part', None),
    ('both_closed', 'empty_closed', None),
    ('one_loaded', 'one_pad_only', None),
)


def _number(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(result):
        return result
    return None


def _pair(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return (None, None)
    try:
        if len(value) < 2:
            return (None, None)
        return (_number(value[0]), _number(value[1]))
    except (TypeError, IndexError, KeyError):
        return (None, None)


def _sequence(value, size):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        if len(value) != size:
            return None
    except TypeError:
        return None
    result = []
    for index in range(size):
        item = _number(value[index])
        if item is None:
            return None
        result.append(item)
    return result


def _gap(value):
    if value is None or isinstance(value, (bool, str, bytes)):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(result):
        return result
    return None


def _record_gap(record):
    if not isinstance(record, dict):
        return None
    return _gap(record.get('gap_public_calls'))


def _record_vector(record, field, size):
    if not isinstance(record, dict):
        return None
    return _sequence(record.get(field), size)


def _distance(first, second):
    return math.sqrt(sum((first[index] - second[index]) ** 2 for index in range(3)))


def _pad_state(reading):
    if reading is None:
        return 'invalid'
    if reading >= OPEN_LIMIT_RAD:
        return 'open'
    if reading <= CLOSED_LIMIT_RAD:
        return 'closed'
    return 'loaded'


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


def _features(inputs):
    start = _pair(inputs.get('aperture_start_rad'))
    end = _pair(inputs.get('aperture_end_rad'))
    start_gap = _gap(inputs.get('aperture_start_gap'))
    command = inputs.get('motion_command')
    command_gap = _record_gap(command)
    sane = True
    for reading in (start[0], start[1], end[0], end[1]):
        if reading is None or reading < APERTURE_SANE_MIN_RAD or reading > APERTURE_SANE_MAX_RAD:
            sane = False
    start_states = (_pad_state(start[0]), _pad_state(start[1]))
    end_states = (_pad_state(end[0]), _pad_state(end[1]))
    released = False
    for index in (0, 1):
        if start_states[index] == 'loaded' and end_states[index] != 'loaded':
            released = True
    window_hi = start_gap if (start_gap is not None and start_gap >= 0.0) else None
    return {
        'start': start,
        'end': end,
        'start_gap': start_gap,
        'command': command,
        'window_hi': window_hi,
        'sane': sane,
        'start_states': start_states,
        'end_states': end_states,
        'aperture_bad': not sane,
        'window_bad': (start_gap is None or start_gap < 1),
        'command_bad': ((not isinstance(command, dict))
                        or command_gap is None
                        or command_gap < 0.0
                        or (start_gap is not None and command_gap > start_gap)),
        'released': released,
        'both_open': end_states[0] == 'open' and end_states[1] == 'open',
        'both_loaded': end_states[0] == 'loaded' and end_states[1] == 'loaded',
        'both_closed': end_states[0] == 'closed' and end_states[1] == 'closed',
        'one_loaded': (end_states[0] == 'loaded') != (end_states[1] == 'loaded'),
        'tcp_reference': inputs.get('tcp_reference'),
        'tcp_end': inputs.get('tcp_end'),
        'part_start': inputs.get('part_start'),
        'part_end': inputs.get('part_end'),
    }


def _classify(features):
    for flag, grade, reason in RULE_ROWS:
        if features[flag]:
            return grade, reason
    return 'insufficient_evidence', 'contradictory_evidence'


def _aperture_probe(features):
    if not features['sane']:
        return {'left': None, 'right': None}, 'aperture_unavailable'
    start = features['start']
    end = features['end']
    return {'left': end[0] - start[0], 'right': end[1] - start[1]}, None


def _commanded_probe(features):
    reference = features['tcp_reference']
    command = features['command']
    window_hi = features['window_hi']
    if not isinstance(reference, dict) or not isinstance(command, dict):
        return None, None, 'no_tcp_reference'
    reference_gap = _record_gap(reference)
    command_gap = _record_gap(command)
    if reference_gap is None or command_gap is None or window_hi is None:
        return None, None, 'no_tcp_reference'
    if reference_gap < 0.0 or command_gap < 0.0:
        return None, None, 'no_tcp_reference'
    if reference_gap > window_hi or command_gap > window_hi:
        return None, None, 'no_tcp_reference'
    if not reference_gap > command_gap:
        return None, None, 'reference_not_before_command'
    reference_position = _record_vector(reference, 'position_world', 3)
    target_position = _record_vector(command, 'target_position_world', 3)
    if reference_position is None or target_position is None:
        return None, None, 'no_tcp_reference'
    return _distance(reference_position, target_position), TCP_POSITION_SIGMA_M, None


def _achieved_probe(features):
    reference = features['tcp_reference']
    later = features['tcp_end']
    window_hi = features['window_hi']
    if not isinstance(reference, dict) or not isinstance(later, dict):
        return None, None, 'single_tcp_sample'
    reference_gap = _record_gap(reference)
    later_gap = _record_gap(later)
    if reference_gap is None or later_gap is None or window_hi is None:
        return None, None, 'single_tcp_sample'
    if reference_gap < 0.0 or later_gap < 0.0:
        return None, None, 'single_tcp_sample'
    if reference_gap > window_hi or later_gap > window_hi:
        return None, None, 'single_tcp_sample'
    if not later_gap < reference_gap:
        return None, None, 'single_tcp_sample'
    first = _record_vector(reference, 'position_world', 3)
    second = _record_vector(later, 'position_world', 3)
    if first is None or second is None:
        return None, None, 'single_tcp_sample'
    return _distance(first, second), TCP_POSITION_SIGMA_M * math.sqrt(2.0), None


def _ratio_probe(achieved, achieved_sigma, commanded, commanded_sigma):
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if commanded == 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    sigma = math.sqrt((achieved_sigma / commanded) ** 2 + (value * commanded_sigma / commanded) ** 2)
    return value, sigma, None


def _rotation_probe(features):
    part_start = features['part_start']
    part_end = features['part_end']
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, 'single_part_observation'
    start_gap = _record_gap(part_start)
    end_gap = _record_gap(part_end)
    if start_gap is None or end_gap is None:
        return None, None, 'single_part_observation'
    if not end_gap < start_gap:
        return None, None, 'single_part_observation'
    q_start = _record_vector(part_start, 'quaternion_wxyz', 4)
    q_end = _record_vector(part_end, 'quaternion_wxyz', 4)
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
    features = _features(inputs)
    engagement, not_decided_reason = _classify(features)
    aperture, aperture_reason = _aperture_probe(features)
    commanded, commanded_sigma, commanded_reason = _commanded_probe(features)
    achieved, achieved_sigma, achieved_reason = _achieved_probe(features)
    ratio, ratio_sigma, ratio_reason = _ratio_probe(achieved, achieved_sigma, commanded, commanded_sigma)
    rotation, rotation_sigma, rotation_reason = _rotation_probe(features)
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

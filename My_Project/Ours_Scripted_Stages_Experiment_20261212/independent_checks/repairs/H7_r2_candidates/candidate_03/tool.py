import math

OPEN_RAD = 0.0435
CLOSED_RAD = 0.0015
RANGE_MIN = -1e-06
RANGE_MAX = 0.05
SIG_APERTURE = 0.001
SIG_TCP = 0.005
SIG_ORIENTATION_DEG = 1.5
SIG_TRACKED_POINT = 0.002
ROTATION_RESOLUTION_DEG = 0.5
CHORD_RESOLUTION_M = 0.005
SQRT2 = math.sqrt(2.0)
DELTA_APERTURE = SQRT2 * SIG_APERTURE
DELTA_TCP = SQRT2 * SIG_TCP


def _as_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _as_tuple(value, size):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _as_float(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def _as_gap(value):
    number = _as_float(value)
    if number is None or number < 0.0:
        return None
    return int(number)


def _slot(value):
    number = _as_float(value)
    if number is None:
        return {'value': None, 'missing': True, 'range': False}
    if number < RANGE_MIN or number > RANGE_MAX:
        return {'value': None, 'missing': False, 'range': True}
    return {'value': number, 'missing': False, 'range': False}


def _entry(raw, index):
    if isinstance(raw, (list, tuple)) and len(raw) > index:
        return raw[index]
    return None


def _span(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _wrap180(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped <= 0.0:
        wrapped += 360.0
    return wrapped - 180.0


def _yaw(quat):
    w = quat[0]
    x = quat[1]
    y = quat[2]
    z = quat[3]
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _separation(qa, qb):
    na = math.sqrt(qa[0] * qa[0] + qa[1] * qa[1] + qa[2] * qa[2] + qa[3] * qa[3])
    nb = math.sqrt(qb[0] * qb[0] + qb[1] * qb[1] + qb[2] * qb[2] + qb[3] * qb[3])
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    dot = abs(qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2] + qa[3] * qb[3]) / (na * nb)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _wxyz(value):
    quat = _as_tuple(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(quat[0] * quat[0] + quat[1] * quat[1] + quat[2] * quat[2] + quat[3] * quat[3])
    if norm <= 0.0:
        return None
    return [component / norm for component in quat]


def _grade(slots, start_gap, command_present):
    four = [slots[0], slots[1], slots[2], slots[3]]
    guards = (
        (any(slot['missing'] for slot in four), 'aperture_unavailable'),
        (any(slot['range'] for slot in four), 'contradictory_evidence'),
        (start_gap is None or start_gap < 1, 'contradictory_evidence'),
        (not command_present, 'no_motion_commanded'),
    )
    for fired, reason in guards:
        if fired:
            return ('insufficient_evidence', reason)
    start_values = [four[0]['value'], four[1]['value']]
    end_values = [four[2]['value'], four[3]['value']]
    for index in (0, 1):
        if end_values[index] >= OPEN_RAD and CLOSED_RAD < start_values[index] < OPEN_RAD:
            return ('slipping', None)
    labels = []
    for value in end_values:
        if value >= OPEN_RAD:
            labels.append('OPEN')
        elif value <= CLOSED_RAD:
            labels.append('CLOSED')
        else:
            labels.append('DEFLECTED')
    partition = (labels[0], labels[1])
    table = {
        ('OPEN', 'OPEN'): ('insufficient_evidence', 'no_closure_under_command'),
        ('OPEN', 'CLOSED'): ('insufficient_evidence', 'contradictory_evidence'),
        ('CLOSED', 'OPEN'): ('insufficient_evidence', 'contradictory_evidence'),
        ('CLOSED', 'CLOSED'): ('empty_closed', None),
        ('DEFLECTED', 'DEFLECTED'): ('engaged_on_part', None),
        ('OPEN', 'DEFLECTED'): ('one_pad_only', None),
        ('DEFLECTED', 'OPEN'): ('one_pad_only', None),
        ('CLOSED', 'DEFLECTED'): ('one_pad_only', None),
        ('DEFLECTED', 'CLOSED'): ('one_pad_only', None),
    }
    return table[partition]


def _change(start_slot, end_slot):
    if start_slot['missing'] or end_slot['missing']:
        return (None, None, 'aperture_reading_missing')
    if start_slot['range'] or end_slot['range']:
        return (None, None, 'aperture_reading_out_of_range')
    return (end_slot['value'] - start_slot['value'], DELTA_APERTURE, None)


def _tcp_entries(samples, high):
    entries = []
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        gap = _as_gap(sample.get('gap_public_calls'))
        if gap is None:
            continue
        if high is not None and gap > high:
            continue
        position = _as_tuple(sample.get('position_world'), 3)
        if position is None:
            continue
        entries.append((gap, position))
    return entries


def _commanded(command, samples, start_gap):
    if command is None:
        return (None, None, 'no_motion_command')
    command_gap = _as_gap(command.get('gap_public_calls'))
    if command_gap is None:
        return (None, None, 'command_gap_unknown')
    target = _as_tuple(command.get('target_position_world'), 3)
    if target is None:
        return (None, None, 'no_motion_command')
    if not samples:
        return (None, None, 'no_tcp_sample')
    entries = _tcp_entries(samples, start_gap)
    if not entries:
        return (None, None, 'tcp_sample_outside_window')
    before = [entry for entry in entries if entry[0] > command_gap]
    if not before:
        return (None, None, 'tcp_sample_not_before_command')
    chosen = min(before, key=lambda entry: entry[0])
    return (_span(chosen[1], target), DELTA_TCP, None)


def _achieved(samples, start_gap):
    if not samples:
        return (None, None, 'no_tcp_sample')
    if len(samples) == 1:
        return (None, None, 'single_tcp_sample')
    entries = _tcp_entries(samples, start_gap)
    distinct = sorted(set(entry[0] for entry in entries))
    if len(distinct) < 2:
        return (None, None, 'tcp_samples_not_ordered')
    earliest_position = None
    latest_position = None
    for entry in entries:
        if entry[0] == distinct[-1] and earliest_position is None:
            earliest_position = entry[1]
        if entry[0] == distinct[0] and latest_position is None:
            latest_position = entry[1]
    if earliest_position is None or latest_position is None:
        return (None, None, 'tcp_samples_not_ordered')
    return (_span(earliest_position, latest_position), DELTA_TCP, None)


def _ratio(commanded, achieved):
    if commanded is None:
        return (None, None, 'commanded_displacement_unavailable')
    if achieved is None:
        return (None, None, 'achieved_displacement_unavailable')
    if commanded <= 0.0:
        return (None, None, 'zero_commanded_displacement')
    value = achieved / commanded
    sigma = math.sqrt((DELTA_TCP / commanded) ** 2 + (achieved * DELTA_TCP / commanded ** 2) ** 2)
    return (value, sigma, None)


def _articulation(parts):
    if not parts:
        return (None, None, 'no_part_sample', None, None, 'no_part_sample')
    if len(parts) == 1:
        return (None, None, 'single_part_sample', None, None, 'rotation_unavailable')
    ordered = []
    for sample in parts:
        if not isinstance(sample, dict):
            continue
        gap = _as_gap(sample.get('gap_public_calls'))
        if gap is None:
            continue
        ordered.append((gap, sample))
    distinct = sorted(set(entry[0] for entry in ordered))
    if len(distinct) < 2:
        return (None, None, 'part_samples_not_ordered', None, None, 'rotation_unavailable')
    earliest = None
    latest = None
    for gap, sample in ordered:
        if gap == distinct[-1] and earliest is None:
            earliest = sample
        if gap == distinct[0] and latest is None:
            latest = sample
    if earliest is None or latest is None:
        return (None, None, 'part_samples_not_ordered', None, None, 'rotation_unavailable')
    q_first = _wxyz(earliest.get('quaternion_wxyz'))
    q_last = _wxyz(latest.get('quaternion_wxyz'))
    if q_first is None or q_last is None:
        return (None, None, 'part_orientation_unavailable', None, None, 'rotation_unavailable')
    rotation = _wrap180(_yaw(q_last) - _yaw(q_first))
    tilt = _separation(q_first, q_last) - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    rotation_sigma = math.sqrt((SQRT2 * SIG_ORIENTATION_DEG) ** 2 + (0.25 * tilt) ** 2)
    point_first = _as_tuple(earliest.get('tracked_point_world'), 3)
    point_last = _as_tuple(latest.get('tracked_point_world'), 3)
    feature_first = earliest.get('tracked_feature_id')
    feature_last = latest.get('tracked_feature_id')
    radius_reason = None
    radius = None
    radius_sigma = None
    if point_first is None or point_last is None or not isinstance(feature_first, str) or not isinstance(feature_last, str):
        radius_reason = 'no_tracked_material_point'
    elif feature_first != feature_last:
        radius_reason = 'tracked_feature_mismatch'
    elif abs(rotation) < ROTATION_RESOLUTION_DEG:
        radius_reason = 'rotation_below_resolution'
    else:
        chord = _span(point_first, point_last)
        if chord < CHORD_RESOLUTION_M:
            radius_reason = 'chord_below_resolution'
        else:
            half = 0.5 * math.radians(abs(rotation))
            sine = math.sin(half)
            sigma_chord = SQRT2 * SIG_TRACKED_POINT
            sigma_theta = math.radians(rotation_sigma)
            radius = chord / (2.0 * sine)
            radius_sigma = math.sqrt((sigma_chord / (2.0 * sine)) ** 2 + (chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)) ** 2)
    return (rotation, rotation_sigma, None, radius, radius_sigma, radius_reason)


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start_raw = inputs.get('aperture_start_rad')
    end_raw = inputs.get('aperture_end_rad')
    slots = [
        _slot(_entry(start_raw, 0)),
        _slot(_entry(start_raw, 1)),
        _slot(_entry(end_raw, 0)),
        _slot(_entry(end_raw, 1)),
    ]
    start_gap = _as_gap(inputs.get('aperture_start_gap'))
    command = inputs.get('motion_command')
    if not isinstance(command, dict):
        command = None
    tcp = inputs.get('tcp_samples')
    tcp = list(tcp) if isinstance(tcp, (list, tuple)) else []
    parts = inputs.get('part_samples')
    parts = list(parts) if isinstance(parts, (list, tuple)) else []
    engagement, not_decided = _grade(slots, start_gap, command is not None)
    left_change, left_sigma, left_reason = _change(slots[0], slots[2])
    right_change, right_sigma, right_reason = _change(slots[1], slots[3])
    commanded, commanded_sigma, commanded_reason = _commanded(command, tcp, start_gap)
    achieved, achieved_sigma, achieved_reason = _achieved(tcp, start_gap)
    ratio, ratio_sigma, ratio_reason = _ratio(commanded, achieved)
    rotation, rotation_sigma, rotation_reason, radius, radius_sigma, radius_reason = _articulation(parts)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': {'left': left_change, 'right': right_change},
        'aperture_change_uncertainty_rad': {'left': left_sigma, 'right': right_sigma},
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_sigma,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_sigma,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_sigma,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_sigma,
        'hinge_radius_m': radius,
        'hinge_radius_uncertainty_m': radius_sigma,
        'unavailable_reason': {
            'aperture_change_left': left_reason,
            'aperture_change_right': right_reason,
            'commanded_displacement': commanded_reason,
            'achieved_displacement': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation': rotation_reason,
            'hinge_radius': radius_reason,
        },
    }

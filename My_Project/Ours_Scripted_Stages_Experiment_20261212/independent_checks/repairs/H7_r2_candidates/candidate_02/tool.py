import math

OPEN_LIMIT = 0.0435
CLOSED_LIMIT = 0.0015
RANGE_LO = -1e-06
RANGE_HI = 0.05
SIG_APERTURE = 0.001
SIG_TCP = 0.005
SIG_ORI_DEG = 1.5
SIG_TRACK = 0.002
MIN_ROT_DEG = 0.5
MIN_CHORD_M = 0.005
ROOT2 = math.sqrt(2.0)
APERTURE_DELTA_SIGMA = ROOT2 * SIG_APERTURE
TCP_DELTA_SIGMA = ROOT2 * SIG_TCP

GRADE_TABLE = {
    'OO': ('insufficient_evidence', 'no_closure_under_command'),
    'OC': ('insufficient_evidence', 'contradictory_evidence'),
    'CO': ('insufficient_evidence', 'contradictory_evidence'),
    'CC': ('empty_closed', None),
    'DD': ('engaged_on_part', None),
    'DO': ('one_pad_only', None),
    'OD': ('one_pad_only', None),
    'DC': ('one_pad_only', None),
    'CD': ('one_pad_only', None),
}


def _flt(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _vec(value, size):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _flt(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _gap_of(value):
    number = _flt(value)
    if number is None or number < 0.0:
        return None
    return int(number)


def _reading(value):
    number = _flt(value)
    if number is None:
        return (None, 'missing')
    if number < RANGE_LO or number > RANGE_HI:
        return (None, 'range')
    return (number, 'ok')


def _pad_state(aperture):
    if aperture >= OPEN_LIMIT:
        return 'O'
    if aperture <= CLOSED_LIMIT:
        return 'C'
    return 'D'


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
    quat = _vec(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(quat[0] * quat[0] + quat[1] * quat[1] + quat[2] * quat[2] + quat[3] * quat[3])
    if norm <= 0.0:
        return None
    return [component / norm for component in quat]


def _parse(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start_raw = inputs.get('aperture_start_rad')
    end_raw = inputs.get('aperture_end_rad')
    start_slots = []
    end_slots = []
    for index in (0, 1):
        if isinstance(start_raw, (list, tuple)) and len(start_raw) > index:
            start_slots.append(start_raw[index])
        else:
            start_slots.append(None)
        if isinstance(end_raw, (list, tuple)) and len(end_raw) > index:
            end_slots.append(end_raw[index])
        else:
            end_slots.append(None)
    command = inputs.get('motion_command')
    if not isinstance(command, dict):
        command = None
    tcp = inputs.get('tcp_samples')
    parts = inputs.get('part_samples')
    return {
        'start': start_slots,
        'end': end_slots,
        'start_gap': _gap_of(inputs.get('aperture_start_gap')),
        'command': command,
        'tcp': list(tcp) if isinstance(tcp, (list, tuple)) else [],
        'parts': list(parts) if isinstance(parts, (list, tuple)) else [],
    }


def _points(samples, high):
    collected = []
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        gap = _gap_of(sample.get('gap_public_calls'))
        if gap is None:
            continue
        if high is not None and gap > high:
            continue
        position = _vec(sample.get('position_world'), 3)
        if position is None:
            continue
        collected.append((gap, position))
    return collected


def _grade(win):
    start_reads = [_reading(win['start'][0]), _reading(win['start'][1])]
    end_reads = [_reading(win['end'][0]), _reading(win['end'][1])]
    readings = start_reads + end_reads
    for _value, tag in readings:
        if tag == 'missing':
            return ('insufficient_evidence', 'aperture_unavailable')
    for _value, tag in readings:
        if tag == 'range':
            return ('insufficient_evidence', 'contradictory_evidence')
    if win['start_gap'] is None or win['start_gap'] < 1:
        return ('insufficient_evidence', 'contradictory_evidence')
    if win['command'] is None:
        return ('insufficient_evidence', 'no_motion_commanded')
    start_values = [start_reads[0][0], start_reads[1][0]]
    end_values = [end_reads[0][0], end_reads[1][0]]
    for index in (0, 1):
        if end_values[index] >= OPEN_LIMIT and CLOSED_LIMIT < start_values[index] < OPEN_LIMIT:
            return ('slipping', None)
    code = _pad_state(end_values[0]) + _pad_state(end_values[1])
    return GRADE_TABLE[code]


def _changes(win):
    start_reads = [_reading(win['start'][0]), _reading(win['start'][1])]
    end_reads = [_reading(win['end'][0]), _reading(win['end'][1])]
    values = {'left': None, 'right': None}
    sigmas = {'left': None, 'right': None}
    reasons = {'left': None, 'right': None}
    for index, side in ((0, 'left'), (1, 'right')):
        start_value, start_tag = start_reads[index]
        end_value, end_tag = end_reads[index]
        if start_tag == 'missing' or end_tag == 'missing':
            reasons[side] = 'aperture_reading_missing'
        elif start_tag == 'range' or end_tag == 'range':
            reasons[side] = 'aperture_reading_out_of_range'
        else:
            values[side] = end_value - start_value
            sigmas[side] = APERTURE_DELTA_SIGMA
    return values, sigmas, reasons


def _commanded(win):
    command = win['command']
    if command is None:
        return (None, None, 'no_motion_command')
    command_gap = _gap_of(command.get('gap_public_calls'))
    if command_gap is None:
        return (None, None, 'command_gap_unknown')
    target = _vec(command.get('target_position_world'), 3)
    if target is None:
        return (None, None, 'no_motion_command')
    if not win['tcp']:
        return (None, None, 'no_tcp_sample')
    points = _points(win['tcp'], win['start_gap'])
    if not points:
        return (None, None, 'tcp_sample_outside_window')
    earlier = []
    for item in points:
        if item[0] > command_gap:
            earlier.append(item)
    if not earlier:
        return (None, None, 'tcp_sample_not_before_command')
    best = earlier[0]
    for item in earlier:
        if item[0] < best[0]:
            best = item
    return (_span(best[1], target), TCP_DELTA_SIGMA, None)


def _achieved(win):
    if not win['tcp']:
        return (None, None, 'no_tcp_sample')
    if len(win['tcp']) == 1:
        return (None, None, 'single_tcp_sample')
    points = _points(win['tcp'], win['start_gap'])
    gap_values = set()
    for gap, _position in points:
        gap_values.add(gap)
    if len(gap_values) < 2:
        return (None, None, 'tcp_samples_not_ordered')
    earliest = points[0]
    latest = points[0]
    for item in points:
        if item[0] > earliest[0]:
            earliest = item
        if item[0] < latest[0]:
            latest = item
    return (_span(earliest[1], latest[1]), TCP_DELTA_SIGMA, None)


def _ratio(commanded, achieved):
    if commanded is None:
        return (None, None, 'commanded_displacement_unavailable')
    if achieved is None:
        return (None, None, 'achieved_displacement_unavailable')
    if commanded <= 0.0:
        return (None, None, 'zero_commanded_displacement')
    value = achieved / commanded
    sigma = math.sqrt((TCP_DELTA_SIGMA / commanded) ** 2 + (achieved * TCP_DELTA_SIGMA / commanded ** 2) ** 2)
    return (value, sigma, None)


def _part_pair(parts):
    ordered = []
    for sample in parts:
        if not isinstance(sample, dict):
            continue
        gap = _gap_of(sample.get('gap_public_calls'))
        if gap is None:
            continue
        ordered.append((gap, sample))
    gap_values = set()
    for gap, _sample in ordered:
        gap_values.add(gap)
    if len(gap_values) < 2:
        return None
    highest = max(gap_values)
    lowest = min(gap_values)
    earliest = None
    latest = None
    for gap, sample in ordered:
        if gap == highest and earliest is None:
            earliest = sample
        if gap == lowest and latest is None:
            latest = sample
    if earliest is None or latest is None:
        return None
    return (earliest, latest)


def _articulated(parts):
    if not parts:
        return (None, None, 'no_part_sample', None, None, 'no_part_sample')
    if len(parts) == 1:
        return (None, None, 'single_part_sample', None, None, 'rotation_unavailable')
    pair = _part_pair(parts)
    if pair is None:
        return (None, None, 'part_samples_not_ordered', None, None, 'rotation_unavailable')
    earliest = pair[0]
    latest = pair[1]
    q_first = _wxyz(earliest.get('quaternion_wxyz'))
    q_last = _wxyz(latest.get('quaternion_wxyz'))
    if q_first is None or q_last is None:
        return (None, None, 'part_orientation_unavailable', None, None, 'rotation_unavailable')
    rotation = _wrap180(_yaw(q_last) - _yaw(q_first))
    leak = _separation(q_first, q_last) - abs(rotation)
    if leak < 0.0:
        leak = 0.0
    rotation_sigma = math.sqrt((ROOT2 * SIG_ORI_DEG) ** 2 + (0.25 * leak) ** 2)
    point_first = _vec(earliest.get('tracked_point_world'), 3)
    point_last = _vec(latest.get('tracked_point_world'), 3)
    id_first = earliest.get('tracked_feature_id')
    id_last = latest.get('tracked_feature_id')
    if point_first is None or point_last is None or not isinstance(id_first, str) or not isinstance(id_last, str):
        return (rotation, rotation_sigma, None, None, None, 'no_tracked_material_point')
    if id_first != id_last:
        return (rotation, rotation_sigma, None, None, None, 'tracked_feature_mismatch')
    if abs(rotation) < MIN_ROT_DEG:
        return (rotation, rotation_sigma, None, None, None, 'rotation_below_resolution')
    chord = _span(point_first, point_last)
    if chord < MIN_CHORD_M:
        return (rotation, rotation_sigma, None, None, None, 'chord_below_resolution')
    half = 0.5 * math.radians(abs(rotation))
    sine = math.sin(half)
    sigma_chord = ROOT2 * SIG_TRACK
    sigma_theta = math.radians(rotation_sigma)
    radius = chord / (2.0 * sine)
    radius_sigma = math.sqrt((sigma_chord / (2.0 * sine)) ** 2 + (chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)) ** 2)
    return (rotation, rotation_sigma, None, radius, radius_sigma, None)


def run(inputs):
    win = _parse(inputs)
    engagement, not_decided = _grade(win)
    values, sigmas, change_reasons = _changes(win)
    commanded, commanded_sigma, commanded_reason = _commanded(win)
    achieved, achieved_sigma, achieved_reason = _achieved(win)
    ratio, ratio_sigma, ratio_reason = _ratio(commanded, achieved)
    rotation, rotation_sigma, rotation_reason, radius, radius_sigma, radius_reason = _articulated(win['parts'])
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': {'left': values['left'], 'right': values['right']},
        'aperture_change_uncertainty_rad': {'left': sigmas['left'], 'right': sigmas['right']},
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
            'aperture_change_left': change_reasons['left'],
            'aperture_change_right': change_reasons['right'],
            'commanded_displacement': commanded_reason,
            'achieved_displacement': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation': rotation_reason,
            'hinge_radius': radius_reason,
        },
    }

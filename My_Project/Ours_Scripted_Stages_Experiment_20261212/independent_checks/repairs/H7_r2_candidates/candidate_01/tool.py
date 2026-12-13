import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SANITY_MIN_RAD = -1e-06
SANITY_MAX_RAD = 0.05
APERTURE_SIGMA_RAD = 0.0010
TCP_SIGMA_M = 0.0050
PART_ORIENTATION_SIGMA_DEG = 1.5
TRACKED_POINT_SIGMA_M = 0.0020
MIN_HINGE_ROTATION_DEG = 0.5
MIN_HINGE_CHORD_M = 0.0050
SQRT2 = math.sqrt(2.0)
CHANGE_SIGMA_RAD = SQRT2 * APERTURE_SIGMA_RAD
MOVE_SIGMA_M = SQRT2 * TCP_SIGMA_M


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        return None
    out = float(value)
    if not math.isfinite(out):
        return None
    return out


def _vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _gap(value):
    number = _number(value)
    if number is None or number < 0.0:
        return None
    return int(number)


def _pair(value):
    if not isinstance(value, (list, tuple)):
        return [None, None]
    items = list(value)
    while len(items) < 2:
        items.append(None)
    return [items[0], items[1]]


def _quat_wxyz(value):
    quat = _vector(value, 4)
    if quat is None:
        return None
    norm = math.sqrt(quat[0] * quat[0] + quat[1] * quat[1] + quat[2] * quat[2] + quat[3] * quat[3])
    if norm <= 0.0:
        return None
    return [component / norm for component in quat]


def _distance(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _wrap180(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped <= 0.0:
        wrapped += 360.0
    return wrapped - 180.0


def _yaw_deg(quat):
    w = quat[0]
    x = quat[1]
    y = quat[2]
    z = quat[3]
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _separation_deg(qa, qb):
    na = math.sqrt(qa[0] * qa[0] + qa[1] * qa[1] + qa[2] * qa[2] + qa[3] * qa[3])
    nb = math.sqrt(qb[0] * qb[0] + qb[1] * qb[1] + qb[2] * qb[2] + qb[3] * qb[3])
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    dot = abs(qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2] + qa[3] * qb[3]) / (na * nb)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _reading(value):
    number = _number(value)
    if number is None:
        return ('missing', None)
    if number < SANITY_MIN_RAD or number > SANITY_MAX_RAD:
        return ('range', number)
    return ('ok', number)


def _pad_state(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return 'OPEN'
    if aperture <= CLOSED_LIMIT_RAD:
        return 'CLOSED'
    return 'DEFLECTED'


def _decide(start_reads, end_reads, start_gap, command_present):
    for tag, _value in start_reads + end_reads:
        if tag == 'missing':
            return ('insufficient_evidence', 'aperture_unavailable')
    for tag, _value in start_reads + end_reads:
        if tag == 'range':
            return ('insufficient_evidence', 'contradictory_evidence')
    if start_gap is None or start_gap < 1:
        return ('insufficient_evidence', 'contradictory_evidence')
    if not command_present:
        return ('insufficient_evidence', 'no_motion_commanded')
    starts = [start_reads[0][1], start_reads[1][1]]
    ends = [end_reads[0][1], end_reads[1][1]]
    states = [_pad_state(ends[0]), _pad_state(ends[1])]
    for index in (0, 1):
        if states[index] == 'OPEN' and CLOSED_LIMIT_RAD < starts[index] < OPEN_LIMIT_RAD:
            return ('slipping', None)
    if states[0] == 'OPEN' and states[1] == 'OPEN':
        return ('insufficient_evidence', 'no_closure_under_command')
    if states[0] == 'CLOSED' and states[1] == 'CLOSED':
        return ('empty_closed', None)
    if states[0] == 'DEFLECTED' and states[1] == 'DEFLECTED':
        return ('engaged_on_part', None)
    if states[0] == 'DEFLECTED' or states[1] == 'DEFLECTED':
        return ('one_pad_only', None)
    return ('insufficient_evidence', 'contradictory_evidence')


def _aperture_changes(start_reads, end_reads):
    change = {'left': None, 'right': None}
    uncertainty = {'left': None, 'right': None}
    reason = {'left': None, 'right': None}
    for index, side in ((0, 'left'), (1, 'right')):
        start_tag, start_value = start_reads[index]
        end_tag, end_value = end_reads[index]
        if start_tag == 'missing' or end_tag == 'missing':
            reason[side] = 'aperture_reading_missing'
        elif start_tag == 'range' or end_tag == 'range':
            reason[side] = 'aperture_reading_out_of_range'
        else:
            change[side] = end_value - start_value
            uncertainty[side] = CHANGE_SIGMA_RAD
    return change, uncertainty, reason


def _commanded(command, samples, start_gap):
    if command is None:
        return (None, None, 'no_motion_command')
    command_gap = _gap(command.get('gap_public_calls'))
    if command_gap is None:
        return (None, None, 'command_gap_unknown')
    target = _vector(command.get('target_position_world'), 3)
    if target is None:
        return (None, None, 'no_motion_command')
    if not samples:
        return (None, None, 'no_tcp_sample')
    inside = False
    best = None
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        gap = _gap(sample.get('gap_public_calls'))
        if gap is None:
            continue
        if start_gap is not None and gap > start_gap:
            continue
        position = _vector(sample.get('position_world'), 3)
        if position is None:
            continue
        inside = True
        if gap <= command_gap:
            continue
        if best is None or gap < best[0]:
            best = (gap, position)
    if not inside:
        return (None, None, 'tcp_sample_outside_window')
    if best is None:
        return (None, None, 'tcp_sample_not_before_command')
    return (_distance(best[1], target), MOVE_SIGMA_M, None)


def _achieved(samples, start_gap):
    if not samples:
        return (None, None, 'no_tcp_sample')
    if len(samples) == 1:
        return (None, None, 'single_tcp_sample')
    usable = []
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        gap = _gap(sample.get('gap_public_calls'))
        if gap is None:
            continue
        if start_gap is not None and gap > start_gap:
            continue
        position = _vector(sample.get('position_world'), 3)
        if position is None:
            continue
        usable.append((gap, position))
    seen = set()
    for gap, _position in usable:
        seen.add(gap)
    if len(seen) < 2:
        return (None, None, 'tcp_samples_not_ordered')
    earliest = usable[0]
    latest = usable[0]
    for item in usable:
        if item[0] > earliest[0]:
            earliest = item
        if item[0] < latest[0]:
            latest = item
    return (_distance(earliest[1], latest[1]), MOVE_SIGMA_M, None)


def _ratio(commanded, achieved):
    if commanded is None:
        return (None, None, 'commanded_displacement_unavailable')
    if achieved is None:
        return (None, None, 'achieved_displacement_unavailable')
    if commanded <= 0.0:
        return (None, None, 'zero_commanded_displacement')
    value = achieved / commanded
    sigma = math.sqrt((MOVE_SIGMA_M / commanded) ** 2 + (achieved * MOVE_SIGMA_M / commanded ** 2) ** 2)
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
        gap = _gap(sample.get('gap_public_calls'))
        if gap is None:
            continue
        ordered.append((gap, sample))
    seen = set()
    for gap, _sample in ordered:
        seen.add(gap)
    if len(seen) < 2:
        return (None, None, 'part_samples_not_ordered', None, None, 'rotation_unavailable')
    first = ordered[0]
    last = ordered[0]
    for item in ordered:
        if item[0] > first[0]:
            first = item
        if item[0] < last[0]:
            last = item
    first_sample = first[1]
    last_sample = last[1]
    quat_first = _quat_wxyz(first_sample.get('quaternion_wxyz'))
    quat_last = _quat_wxyz(last_sample.get('quaternion_wxyz'))
    if quat_first is None or quat_last is None:
        return (None, None, 'part_orientation_unavailable', None, None, 'rotation_unavailable')
    rotation = _wrap180(_yaw_deg(quat_last) - _yaw_deg(quat_first))
    leak = _separation_deg(quat_first, quat_last) - abs(rotation)
    if leak < 0.0:
        leak = 0.0
    rotation_uncertainty = math.sqrt((SQRT2 * PART_ORIENTATION_SIGMA_DEG) ** 2 + (0.25 * leak) ** 2)
    point_first = _vector(first_sample.get('tracked_point_world'), 3)
    point_last = _vector(last_sample.get('tracked_point_world'), 3)
    id_first = first_sample.get('tracked_feature_id')
    id_last = last_sample.get('tracked_feature_id')
    if point_first is None or point_last is None or not isinstance(id_first, str) or not isinstance(id_last, str):
        return (rotation, rotation_uncertainty, None, None, None, 'no_tracked_material_point')
    if id_first != id_last:
        return (rotation, rotation_uncertainty, None, None, None, 'tracked_feature_mismatch')
    if abs(rotation) < MIN_HINGE_ROTATION_DEG:
        return (rotation, rotation_uncertainty, None, None, None, 'rotation_below_resolution')
    chord = _distance(point_first, point_last)
    if chord < MIN_HINGE_CHORD_M:
        return (rotation, rotation_uncertainty, None, None, None, 'chord_below_resolution')
    half = 0.5 * math.radians(abs(rotation))
    sine = math.sin(half)
    sigma_chord = SQRT2 * TRACKED_POINT_SIGMA_M
    sigma_theta = math.radians(rotation_uncertainty)
    radius = chord / (2.0 * sine)
    radius_uncertainty = math.sqrt((sigma_chord / (2.0 * sine)) ** 2 + (chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)) ** 2)
    return (rotation, rotation_uncertainty, None, radius, radius_uncertainty, None)


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    start_raw = _pair(inputs.get('aperture_start_rad'))
    end_raw = _pair(inputs.get('aperture_end_rad'))
    start_reads = [_reading(start_raw[0]), _reading(start_raw[1])]
    end_reads = [_reading(end_raw[0]), _reading(end_raw[1])]
    start_gap = _gap(inputs.get('aperture_start_gap'))
    command = inputs.get('motion_command')
    if not isinstance(command, dict):
        command = None
    samples = inputs.get('tcp_samples')
    samples = list(samples) if isinstance(samples, (list, tuple)) else []
    parts = inputs.get('part_samples')
    parts = list(parts) if isinstance(parts, (list, tuple)) else []
    engagement, not_decided = _decide(start_reads, end_reads, start_gap, command is not None)
    change, change_uncertainty, change_reason = _aperture_changes(start_reads, end_reads)
    commanded, commanded_uncertainty, commanded_reason = _commanded(command, samples, start_gap)
    achieved, achieved_uncertainty, achieved_reason = _achieved(samples, start_gap)
    ratio, ratio_uncertainty, ratio_reason = _ratio(commanded, achieved)
    rotation, rotation_uncertainty, rotation_reason, radius, radius_uncertainty, radius_reason = _articulation(parts)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': {'left': change['left'], 'right': change['right']},
        'aperture_change_uncertainty_rad': {'left': change_uncertainty['left'], 'right': change_uncertainty['right']},
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_uncertainty,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_uncertainty,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_uncertainty,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_uncertainty,
        'hinge_radius_m': radius,
        'hinge_radius_uncertainty_m': radius_uncertainty,
        'unavailable_reason': {
            'aperture_change_left': change_reason['left'],
            'aperture_change_right': change_reason['right'],
            'commanded_displacement': commanded_reason,
            'achieved_displacement': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation': rotation_reason,
            'hinge_radius': radius_reason,
        },
    }

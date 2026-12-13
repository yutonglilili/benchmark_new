# Graded pinch / articulated-motion estimator: explicit ordered rule table.
#
# One short public telemetry window -> one decided engagement grade, the measured
# per-pad aperture change, commanded and achieved hand displacement with their
# ratio, and the articulated rotation about world +Z, each with an uncertainty and
# each unmeasurable quantity with its own named reason.  Pure deterministic
# function, standard library only, no robot motion, no hidden contact state.

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SANITY_MIN_RAD = -1e-6
SANITY_MAX_RAD = 0.05
APERTURE_SIGMA_RAD = 0.0010
TCP_SIGMA_M = 0.0050
PART_ORIENTATION_SIGMA_DEG = 1.5
TRACKED_POINT_SIGMA_M = 0.0020
MIN_HINGE_ROTATION_DEG = 0.5
MIN_HINGE_CHORD_M = 0.0050

APERTURE_CHANGE_UNC_RAD = math.sqrt(2.0) * APERTURE_SIGMA_RAD
TCP_DISPLACEMENT_UNC_M = math.sqrt(2.0) * TCP_SIGMA_M
PART_PAIR_UNC_DEG = math.sqrt(2.0) * PART_ORIENTATION_SIGMA_DEG
TRACKED_CHORD_UNC_M = math.sqrt(2.0) * TRACKED_POINT_SIGMA_M

PAD_OPEN = 'open'
PAD_CLOSED = 'closed'
PAD_DEFLECTED = 'deflected'


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    numbers = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _pair(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return [None, None]
    return [_finite(value[0]), _finite(value[1])]


def _gap(value):
    number = _finite(value)
    if number is None or number < 0.0:
        return None
    return number


def _quat_wxyz(value):
    parts = _vector(value, 4)
    if parts is None:
        return None
    norm = math.sqrt(parts[0] * parts[0] + parts[1] * parts[1]
                     + parts[2] * parts[2] + parts[3] * parts[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [parts[0] / norm, parts[1] / norm, parts[2] / norm, parts[3] / norm]


def _yaw_deg(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _quat_angle_deg(first, second):
    dot = 0.0
    for index in range(4):
        dot += first[index] * second[index]
    dot = abs(dot)
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _distance(first, second):
    dx = first[0] - second[0]
    dy = first[1] - second[1]
    dz = first[2] - second[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _pad_state(reading):
    if reading >= OPEN_LIMIT_RAD:
        return PAD_OPEN
    if reading <= CLOSED_LIMIT_RAD:
        return PAD_CLOSED
    return PAD_DEFLECTED


def _retracted(start_state, end_state):
    return end_state == PAD_OPEN and start_state == PAD_DEFLECTED


def _aperture_change(start_value, end_value):
    if start_value is None or end_value is None:
        return None, None, 'aperture_reading_missing'
    if (start_value < SANITY_MIN_RAD or start_value > SANITY_MAX_RAD
            or end_value < SANITY_MIN_RAD or end_value > SANITY_MAX_RAD):
        return None, None, 'aperture_reading_out_of_range'
    return end_value - start_value, APERTURE_CHANGE_UNC_RAD, None


def _decide(readings, start_gap, command_present):
    for reading in readings:
        if reading is None:
            return 'insufficient_evidence', 'aperture_unavailable'
    for reading in readings:
        if reading < SANITY_MIN_RAD or reading > SANITY_MAX_RAD:
            return 'insufficient_evidence', 'contradictory_evidence'
    if start_gap is None or start_gap < 1.0:
        return 'insufficient_evidence', 'contradictory_evidence'
    if not command_present:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_states = [_pad_state(readings[0]), _pad_state(readings[1])]
    end_states = [_pad_state(readings[2]), _pad_state(readings[3])]
    for pad in (0, 1):
        if _retracted(start_states[pad], end_states[pad]):
            return 'slipping', None
    if end_states[0] == PAD_OPEN and end_states[1] == PAD_OPEN:
        return 'insufficient_evidence', 'no_closure_under_command'
    if (end_states[0] == PAD_OPEN and end_states[1] == PAD_CLOSED) or (
            end_states[0] == PAD_CLOSED and end_states[1] == PAD_OPEN):
        return 'insufficient_evidence', 'contradictory_evidence'
    if end_states[0] == PAD_CLOSED and end_states[1] == PAD_CLOSED:
        return 'empty_closed', None
    if end_states[0] == PAD_DEFLECTED and end_states[1] == PAD_DEFLECTED:
        return 'engaged_on_part', None
    if PAD_DEFLECTED in (end_states[0], end_states[1]):
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


def _sample_count(raw):
    return len(raw) if isinstance(raw, (list, tuple)) else 0


def _tcp_records(raw):
    records = []
    if isinstance(raw, (list, tuple)):
        for sample in raw:
            if not isinstance(sample, dict):
                continue
            position = _vector(sample.get('position_world'), 3)
            gap = _gap(sample.get('gap_public_calls'))
            if position is None or gap is None:
                continue
            records.append((gap, position))
    return records


def _commanded(command, start_gap, raw_tcp, records):
    if command is None:
        return None, None, 'no_motion_command'
    command_gap = _gap(command.get('gap_public_calls'))
    if command_gap is None:
        return None, None, 'command_gap_unknown'
    target = _vector(command.get('target_position_world'), 3)
    if target is None:
        return None, None, 'no_motion_command'
    if _sample_count(raw_tcp) == 0 or not records:
        return None, None, 'no_tcp_sample'
    if start_gap is None:
        return None, None, 'tcp_sample_outside_window'
    in_window = [record for record in records if record[0] <= start_gap]
    if not in_window:
        return None, None, 'tcp_sample_outside_window'
    before = [record for record in in_window if record[0] > command_gap]
    if not before:
        return None, None, 'tcp_sample_not_before_command'
    latest_before = before[0]
    for record in before[1:]:
        if record[0] < latest_before[0]:
            latest_before = record
    return _distance(target, latest_before[1]), TCP_DISPLACEMENT_UNC_M, None


def _achieved(raw_tcp, start_gap, records):
    count = _sample_count(raw_tcp)
    if count == 0:
        return None, None, 'no_tcp_sample'
    if count == 1:
        return None, None, 'single_tcp_sample'
    if start_gap is None:
        candidates = list(records)
    else:
        candidates = [record for record in records if record[0] <= start_gap]
    if len(candidates) < 2:
        return None, None, 'tcp_samples_not_ordered'
    latest = candidates[0]
    earliest = candidates[0]
    for record in candidates[1:]:
        if record[0] < latest[0]:
            latest = record
        if record[0] > earliest[0]:
            earliest = record
    if latest[0] == earliest[0]:
        return None, None, 'tcp_samples_not_ordered'
    return _distance(latest[1], earliest[1]), TCP_DISPLACEMENT_UNC_M, None


def _ratio(commanded, commanded_unc, achieved, achieved_unc):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    term_a = achieved_unc / commanded
    term_b = achieved * commanded_unc / (commanded * commanded)
    unc = math.sqrt(term_a * term_a + term_b * term_b)
    if not math.isfinite(value) or not math.isfinite(unc):
        return None, None, 'zero_commanded_displacement'
    return value, unc, None


def _part_records(raw):
    records = []
    if isinstance(raw, (list, tuple)):
        for sample in raw:
            if not isinstance(sample, dict):
                continue
            feature = sample.get('tracked_feature_id')
            records.append({
                'gap': _gap(sample.get('gap_public_calls')),
                'quat': _quat_wxyz(sample.get('quaternion_wxyz')),
                'point': _vector(sample.get('tracked_point_world'), 3),
                'feature': feature if isinstance(feature, str) else None,
            })
    return records


def _part_epochs(records):
    orderable = [record for record in records if record['gap'] is not None]
    if len(orderable) < 2:
        return None, None
    latest = orderable[0]
    earliest = orderable[0]
    for record in orderable[1:]:
        if record['gap'] < latest['gap']:
            latest = record
        if record['gap'] > earliest['gap']:
            earliest = record
    if latest['gap'] == earliest['gap']:
        return None, None
    return earliest, latest


def _rotation(raw_part, records):
    count = _sample_count(raw_part)
    if count == 0:
        return None, None, 'no_part_sample', None, None
    if count == 1:
        return None, None, 'single_part_sample', None, None
    earliest, latest = _part_epochs(records)
    if earliest is None or latest is None:
        return None, None, 'part_samples_not_ordered', None, None
    if earliest['quat'] is None or latest['quat'] is None:
        return None, None, 'part_orientation_unavailable', None, None
    delta = _wrap_deg(_yaw_deg(latest['quat']) - _yaw_deg(earliest['quat']))
    tilt = _quat_angle_deg(earliest['quat'], latest['quat']) - abs(delta)
    if tilt < 0.0:
        tilt = 0.0
    unc = math.sqrt(PART_PAIR_UNC_DEG * PART_PAIR_UNC_DEG + (0.25 * tilt) * (0.25 * tilt))
    return delta, unc, None, earliest, latest


def _hinge(raw_part, rotation, rotation_unc, earliest, latest):
    if _sample_count(raw_part) == 0:
        return None, None, 'no_part_sample'
    if rotation is None or earliest is None or latest is None:
        return None, None, 'rotation_unavailable'
    if (earliest['point'] is None or latest['point'] is None
            or earliest['feature'] is None or latest['feature'] is None):
        return None, None, 'no_tracked_material_point'
    if earliest['feature'] != latest['feature']:
        return None, None, 'tracked_feature_mismatch'
    if abs(rotation) < MIN_HINGE_ROTATION_DEG:
        return None, None, 'rotation_below_resolution'
    chord = _distance(earliest['point'], latest['point'])
    if chord < MIN_HINGE_CHORD_M:
        return None, None, 'chord_below_resolution'
    theta = math.radians(abs(rotation))
    half = 0.5 * theta
    sine = math.sin(half)
    if sine <= 0.0:
        return None, None, 'rotation_below_resolution'
    sigma_theta = math.radians(rotation_unc) if rotation_unc is not None else 0.0
    radius = chord / (2.0 * sine)
    term_a = TRACKED_CHORD_UNC_M / (2.0 * sine)
    term_b = chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)
    unc = math.sqrt(term_a * term_a + term_b * term_b)
    if not math.isfinite(radius) or not math.isfinite(unc):
        return None, None, 'chord_below_resolution'
    return radius, unc, None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    start = _pair(data.get('aperture_start_rad'))
    end = _pair(data.get('aperture_end_rad'))
    start_gap = _gap(data.get('aperture_start_gap'))
    command_value = data.get('motion_command')
    command = command_value if isinstance(command_value, dict) else None
    raw_tcp = data.get('tcp_samples')
    raw_part = data.get('part_samples')

    readings = [start[0], start[1], end[0], end[1]]
    engagement, reason = _decide(readings, start_gap, command_value is not None)

    left_change, left_unc, left_reason = _aperture_change(start[0], end[0])
    right_change, right_unc, right_reason = _aperture_change(start[1], end[1])

    tcp_records = _tcp_records(raw_tcp)
    commanded, commanded_unc, commanded_reason = _commanded(command, start_gap, raw_tcp, tcp_records)
    achieved, achieved_unc, achieved_reason = _achieved(raw_tcp, start_gap, tcp_records)
    ratio, ratio_unc, ratio_reason = _ratio(commanded, commanded_unc, achieved, achieved_unc)

    part_records = _part_records(raw_part)
    rotation, rotation_unc, rotation_reason, earliest, latest = _rotation(raw_part, part_records)
    radius, radius_unc, radius_reason = _hinge(raw_part, rotation, rotation_unc, earliest, latest)

    return {
        'engagement': engagement,
        'not_decided_reason': reason if engagement == 'insufficient_evidence' else None,
        'aperture_change_rad': {'left': left_change, 'right': right_change},
        'aperture_change_uncertainty_rad': {'left': left_unc, 'right': right_unc},
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': commanded_unc,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': achieved_unc,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_unc,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_unc,
        'hinge_radius_m': radius,
        'hinge_radius_uncertainty_m': radius_unc,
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

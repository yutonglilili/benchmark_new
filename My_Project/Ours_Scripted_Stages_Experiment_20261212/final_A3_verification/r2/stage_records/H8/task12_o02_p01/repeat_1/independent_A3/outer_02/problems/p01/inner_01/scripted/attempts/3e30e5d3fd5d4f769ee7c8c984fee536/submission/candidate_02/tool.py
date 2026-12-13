# Graded pinch / articulated-motion estimator: pad-state partition lookup.
#
# The engagement grade is a pure state partition of the two pads at the window
# end under a recorded command, plus a retraction veto, so the recorded command
# gap never enters the grade.  Every other quantity is measured from the window
# samples with the published per-reading sigmas and carries its own named reason
# when it cannot be measured.  Standard library only, deterministic.

import math

_OPEN_LIMIT_RAD = 0.0435
_CLOSED_LIMIT_RAD = 0.0015
_SANE_LOW_RAD = -1e-6
_SANE_HIGH_RAD = 0.05
_APERTURE_SIGMA_RAD = 0.0010
_TCP_SIGMA_M = 0.0050
_PART_SIGMA_DEG = 1.5
_TRACKED_SIGMA_M = 0.0020
_MIN_ROTATION_DEG = 0.5
_MIN_CHORD_M = 0.0050

_APERTURE_UNC_RAD = math.sqrt(2.0) * _APERTURE_SIGMA_RAD
_TCP_UNC_M = math.sqrt(2.0) * _TCP_SIGMA_M
_PART_PAIR_UNC_DEG = math.sqrt(2.0) * _PART_SIGMA_DEG
_CHORD_UNC_M = math.sqrt(2.0) * _TRACKED_SIGMA_M

_OPEN = 'OPEN'
_CLOSED = 'CLOSED'
_LOADED = 'DEFLECTED'

# end-state partition -> (engagement, not_decided_reason)
_PARTITION = {
    (_OPEN, _OPEN): ('insufficient_evidence', 'no_closure_under_command'),
    (_OPEN, _CLOSED): ('insufficient_evidence', 'contradictory_evidence'),
    (_CLOSED, _OPEN): ('insufficient_evidence', 'contradictory_evidence'),
    (_CLOSED, _CLOSED): ('empty_closed', None),
    (_OPEN, _LOADED): ('one_pad_only', None),
    (_LOADED, _OPEN): ('one_pad_only', None),
    (_CLOSED, _LOADED): ('one_pad_only', None),
    (_LOADED, _CLOSED): ('one_pad_only', None),
    (_LOADED, _LOADED): ('engaged_on_part', None),
}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _gap(value):
    number = _number(value)
    if number is None or number < 0.0:
        return None
    return number


def _tuple_of(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    numbers = []
    for item in value:
        number = _number(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _triple(value):
    return _tuple_of(value, 3)


def _unit_quat_wxyz(value):
    numbers = _tuple_of(value, 4)
    if numbers is None:
        return None
    norm = math.sqrt(numbers[0] * numbers[0] + numbers[1] * numbers[1]
                     + numbers[2] * numbers[2] + numbers[3] * numbers[3])
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [numbers[0] / norm, numbers[1] / norm, numbers[2] / norm, numbers[3] / norm]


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


def _angle_between_deg(quat_a, quat_b):
    dot = abs(quat_a[0] * quat_b[0] + quat_a[1] * quat_b[1]
              + quat_a[2] * quat_b[2] + quat_a[3] * quat_b[3])
    if dot > 1.0:
        dot = 1.0
    return math.degrees(2.0 * math.acos(dot))


def _distance_m(point_a, point_b):
    dx = point_a[0] - point_b[0]
    dy = point_a[1] - point_b[1]
    dz = point_a[2] - point_b[2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _pad_state(reading):
    if reading >= _OPEN_LIMIT_RAD:
        return _OPEN
    if reading <= _CLOSED_LIMIT_RAD:
        return _CLOSED
    return _LOADED


def _sample_count(raw):
    return len(raw) if isinstance(raw, (list, tuple)) else 0


def _aperture_readings(data, key):
    raw = data.get(key)
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return [None, None]
    return [_number(raw[0]), _number(raw[1])]


def _grade(start, end, start_gap, command_present):
    readings = [start[0], start[1], end[0], end[1]]
    if any(reading is None for reading in readings):
        return 'insufficient_evidence', 'aperture_unavailable'
    if any(reading < _SANE_LOW_RAD or reading > _SANE_HIGH_RAD for reading in readings):
        return 'insufficient_evidence', 'contradictory_evidence'
    if start_gap is None or start_gap < 1:
        return 'insufficient_evidence', 'contradictory_evidence'
    if not command_present:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_states = [_pad_state(start[0]), _pad_state(start[1])]
    end_states = [_pad_state(end[0]), _pad_state(end[1])]
    if any(end_states[pad] == _OPEN and start_states[pad] == _LOADED for pad in (0, 1)):
        return 'slipping', None
    return _PARTITION[(end_states[0], end_states[1])]


def _aperture_changes(start, end):
    measured = []
    for pad in (0, 1):
        before = start[pad]
        after = end[pad]
        if before is None or after is None:
            measured.append((None, None, 'aperture_reading_missing'))
        elif (before < _SANE_LOW_RAD or before > _SANE_HIGH_RAD
                or after < _SANE_LOW_RAD or after > _SANE_HIGH_RAD):
            measured.append((None, None, 'aperture_reading_out_of_range'))
        else:
            measured.append((after - before, _APERTURE_UNC_RAD, None))
    return measured[0], measured[1]


def _tcp_points(raw):
    points = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if not isinstance(item, dict):
                continue
            position = _triple(item.get('position_world'))
            gap = _gap(item.get('gap_public_calls'))
            if position is not None and gap is not None:
                points.append({'gap': gap, 'position': position})
    return points


def _commanded(command, start_gap, raw_tcp):
    if command is None:
        return None, None, 'no_motion_command'
    gap = _gap(command.get('gap_public_calls'))
    if gap is None:
        return None, None, 'command_gap_unknown'
    target = _triple(command.get('target_position_world'))
    if target is None:
        return None, None, 'no_motion_command'
    points = _tcp_points(raw_tcp)
    if _sample_count(raw_tcp) == 0 or not points:
        return None, None, 'no_tcp_sample'
    if start_gap is None:
        return None, None, 'tcp_sample_outside_window'
    window = sorted((point for point in points if point['gap'] <= start_gap),
                    key=lambda point: point['gap'])
    if not window:
        return None, None, 'tcp_sample_outside_window'
    for point in window:
        if point['gap'] > gap:
            return _distance_m(target, point['position']), _TCP_UNC_M, None
    return None, None, 'tcp_sample_not_before_command'


def _achieved(raw_tcp, start_gap):
    count = _sample_count(raw_tcp)
    if count == 0:
        return None, None, 'no_tcp_sample'
    if count == 1:
        return None, None, 'single_tcp_sample'
    points = _tcp_points(raw_tcp)
    window = sorted((point for point in points
                     if start_gap is None or point['gap'] <= start_gap),
                    key=lambda point: point['gap'])
    if len(window) < 2:
        return None, None, 'tcp_samples_not_ordered'
    if window[0]['gap'] == window[-1]['gap']:
        return None, None, 'tcp_samples_not_ordered'
    return _distance_m(window[0]['position'], window[-1]['position']), _TCP_UNC_M, None


def _quotient(commanded, commanded_unc, achieved, achieved_unc):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    scale_a = achieved_unc / commanded
    scale_b = achieved * commanded_unc / (commanded * commanded)
    value = achieved / commanded
    unc = math.sqrt(scale_a * scale_a + scale_b * scale_b)
    if not math.isfinite(value) or not math.isfinite(unc):
        return None, None, 'zero_commanded_displacement'
    return value, unc, None


def _part_points(raw):
    points = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if not isinstance(item, dict):
                continue
            feature = item.get('tracked_feature_id')
            points.append({
                'gap': _gap(item.get('gap_public_calls')),
                'quat': _unit_quat_wxyz(item.get('quaternion_wxyz')),
                'point': _triple(item.get('tracked_point_world')),
                'feature': feature if isinstance(feature, str) else None,
            })
    return points


def _rotation(raw_part):
    count = _sample_count(raw_part)
    if count == 0:
        return None, None, 'no_part_sample', None, None
    if count == 1:
        return None, None, 'single_part_sample', None, None
    orderable = sorted((point for point in _part_points(raw_part)
                        if point['gap'] is not None),
                       key=lambda point: point['gap'])
    if len(orderable) < 2:
        return None, None, 'part_samples_not_ordered', None, None
    latest = orderable[0]
    earliest = orderable[-1]
    if latest['gap'] == earliest['gap']:
        return None, None, 'part_samples_not_ordered', None, None
    if earliest['quat'] is None or latest['quat'] is None:
        return None, None, 'part_orientation_unavailable', None, None
    delta = _wrap_deg(_yaw_deg(latest['quat']) - _yaw_deg(earliest['quat']))
    tilt = _angle_between_deg(earliest['quat'], latest['quat']) - abs(delta)
    if tilt < 0.0:
        tilt = 0.0
    unc = math.sqrt(_PART_PAIR_UNC_DEG * _PART_PAIR_UNC_DEG + (0.25 * tilt) * (0.25 * tilt))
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
    if abs(rotation) < _MIN_ROTATION_DEG:
        return None, None, 'rotation_below_resolution'
    chord = _distance_m(earliest['point'], latest['point'])
    if chord < _MIN_CHORD_M:
        return None, None, 'chord_below_resolution'
    theta = math.radians(abs(rotation))
    half = 0.5 * theta
    sine = math.sin(half)
    if sine <= 0.0:
        return None, None, 'rotation_below_resolution'
    sigma_theta = math.radians(rotation_unc) if rotation_unc is not None else 0.0
    radius = chord / (2.0 * sine)
    term_a = _CHORD_UNC_M / (2.0 * sine)
    term_b = chord * math.cos(half) * sigma_theta / (4.0 * sine * sine)
    unc = math.sqrt(term_a * term_a + term_b * term_b)
    if not math.isfinite(radius) or not math.isfinite(unc):
        return None, None, 'chord_below_resolution'
    return radius, unc, None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    start = _aperture_readings(data, 'aperture_start_rad')
    end = _aperture_readings(data, 'aperture_end_rad')
    start_gap = _gap(data.get('aperture_start_gap'))
    command_value = data.get('motion_command')
    command = command_value if isinstance(command_value, dict) else None

    engagement, reason = _grade(start, end, start_gap, command_value is not None)

    left, right = _aperture_changes(start, end)
    raw_tcp = data.get('tcp_samples')
    raw_part = data.get('part_samples')

    commanded, commanded_unc, commanded_reason = _commanded(command, start_gap, raw_tcp)
    achieved, achieved_unc, achieved_reason = _achieved(raw_tcp, start_gap)
    ratio, ratio_unc, ratio_reason = _quotient(commanded, commanded_unc, achieved, achieved_unc)

    rotation, rotation_unc, rotation_reason, earliest, latest = _rotation(raw_part)
    radius, radius_unc, radius_reason = _hinge(raw_part, rotation, rotation_unc, earliest, latest)

    return {
        'engagement': engagement,
        'not_decided_reason': reason if engagement == 'insufficient_evidence' else None,
        'aperture_change_rad': {'left': left[0], 'right': right[0]},
        'aperture_change_uncertainty_rad': {'left': left[1], 'right': right[1]},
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
            'aperture_change_left': left[2],
            'aperture_change_right': right[2],
            'commanded_displacement': commanded_reason,
            'achieved_displacement': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation': rotation_reason,
            'hinge_radius': radius_reason,
        },
    }

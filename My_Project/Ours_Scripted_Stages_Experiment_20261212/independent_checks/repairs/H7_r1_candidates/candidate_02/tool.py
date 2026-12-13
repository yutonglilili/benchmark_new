'''Graded pinch-engagement / articulated-motion estimator for one public window.

Method: the window is decoded once into a flat record, an ordered predicate
list decides the grade, and each measurement is a separate function returning a
value/sigma/reason record. No fitted weights and no per-seed table.
'''

import math

OPEN_STOP = 0.0435
CLOSED_TOL = 0.0015
PAD_OPEN = 0.0420
SANE_LO = -1e-6
SANE_HI = 0.05
APERTURE_SIGMA_RAD = 1.4142135623730951e-04
DISPLACEMENT_SIGMA_M = 2.8284271247461903e-03
PART_YAW_SIGMA_DEG = 1.5
TILT_WEIGHT = 0.25
HINGE_MIN_ROTATION_DEG = 5.0
HINGE_MIN_CHORD_M = 0.001
CHORD_SIGMA_M = 0.007071067811865475


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _numbers(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    collected = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        collected.append(number)
    return collected


def _public_gap(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return None


def _object(value):
    return value if isinstance(value, dict) else None


def _distance(first, second):
    total = 0.0
    for a, b in zip(first, second):
        total += (a - b) ** 2
    return math.sqrt(total)


def _pad_state(aperture):
    if aperture <= CLOSED_TOL:
        return 'closed'
    if aperture >= PAD_OPEN:
        return 'open'
    return 'loaded'


def _record(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    command = _object(data.get('motion_command'))
    pose = _object(data.get('tcp_reference'))
    later = _object(data.get('tcp_end'))
    part_start = _object(data.get('part_start'))
    part_end = _object(data.get('part_end'))
    start = _numbers(data.get('aperture_start_rad'), 2)
    end = _numbers(data.get('aperture_end_rad'), 2)
    readings = (start or []) + (end or [])
    return {
        'start': start,
        'end': end,
        'start_gap': _public_gap(data.get('aperture_start_gap')),
        'out_of_range': len(readings) == 4 and (min(readings) < SANE_LO or max(readings) > SANE_HI),
        'target': _numbers(command.get('target_position_world'), 3) if command else None,
        'command_gap': _public_gap(command.get('gap_public_calls')) if command else None,
        'tcp': _numbers(pose.get('position_world'), 3) if pose else None,
        'tcp_gap': _public_gap(pose.get('gap_public_calls')) if pose else None,
        'later': _numbers(later.get('position_world'), 3) if later else None,
        'later_gap': _public_gap(later.get('gap_public_calls')) if later else None,
        'part_start': part_start is not None,
        'part_end': part_end is not None,
        'part_start_gap': _public_gap(part_start.get('gap_public_calls')) if part_start else None,
        'part_end_gap': _public_gap(part_end.get('gap_public_calls')) if part_end else None,
        'part_start_q': _numbers(part_start.get('quaternion_wxyz'), 4) if part_start else None,
        'part_end_q': _numbers(part_end.get('quaternion_wxyz'), 4) if part_end else None,
        'handle_start': _numbers(part_start.get('handle_point_world'), 3) if part_start else None,
        'handle_end': _numbers(part_end.get('handle_point_world'), 3) if part_end else None,
    }


def _decide(window):
    start = window['start']
    end = window['end']
    start_gap = window['start_gap']
    command_gap = window['command_gap']
    checks = [
        (start is None or end is None, ('insufficient_evidence', 'aperture_unavailable')),
        (window['out_of_range'], ('insufficient_evidence', 'contradictory_evidence')),
        (start_gap is None, ('insufficient_evidence', 'window_order_unavailable')),
        (start_gap == 0, ('insufficient_evidence', 'contradictory_evidence')),
        (window['target'] is None, ('insufficient_evidence', 'no_motion_commanded')),
        (command_gap is None, ('insufficient_evidence', 'window_order_unavailable')),
        (command_gap is not None and start_gap is not None and command_gap > start_gap,
         ('insufficient_evidence', 'no_motion_commanded')),
    ]
    for hit, outcome in checks:
        if hit:
            return outcome
    before = [_pad_state(value) for value in start]
    after = [_pad_state(value) for value in end]
    if after[0] == 'open' and after[1] == 'open':
        if before[0] == 'loaded' or before[1] == 'loaded':
            return ('slipping', None)
        return ('insufficient_evidence', 'no_closure_commanded')
    for index in (0, 1):
        if before[index] == 'loaded' and after[index] != 'loaded':
            return ('slipping', None)
    if after[0] == 'closed' and after[1] == 'closed':
        return ('empty_closed', None)
    if after[0] == 'loaded' and after[1] == 'loaded':
        return ('engaged_on_part', None)
    if after[0] == 'loaded' or after[1] == 'loaded':
        return ('one_pad_only', None)
    return ('insufficient_evidence', 'contradictory_evidence')


def _measure_aperture(window):
    start = window['start']
    end = window['end']
    if start is None or end is None:
        return {'value': {'left': None, 'right': None},
                'sigma': {'left': None, 'right': None},
                'reason': 'aperture_unavailable'}
    if window['out_of_range']:
        return {'value': {'left': None, 'right': None},
                'sigma': {'left': None, 'right': None},
                'reason': 'aperture_out_of_range'}
    return {'value': {'left': float(end[0] - start[0]), 'right': float(end[1] - start[1])},
            'sigma': {'left': APERTURE_SIGMA_RAD, 'right': APERTURE_SIGMA_RAD},
            'reason': None}


def _measure_commanded(window):
    if window['target'] is None:
        return {'value': None, 'sigma': None, 'reason': 'no_motion_command'}
    if window['tcp'] is None:
        return {'value': None, 'sigma': None, 'reason': 'no_measured_tcp_pose'}
    start_gap = window['start_gap']
    command_gap = window['command_gap']
    tcp_gap = window['tcp_gap']
    if start_gap is None or command_gap is None or tcp_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'pose_order_unavailable'}
    if command_gap > start_gap or tcp_gap > start_gap:
        return {'value': None, 'sigma': None, 'reason': 'sample_outside_window'}
    if tcp_gap < command_gap:
        return {'value': None, 'sigma': None, 'reason': 'tcp_pose_after_command'}
    return {'value': _distance(window['target'], window['tcp']),
            'sigma': DISPLACEMENT_SIGMA_M, 'reason': None}


def _measure_achieved(window):
    if window['tcp'] is None:
        return {'value': None, 'sigma': None, 'reason': 'no_measured_tcp_pose'}
    if window['later'] is None:
        return {'value': None, 'sigma': None, 'reason': 'no_end_tcp_pose'}
    tcp_gap = window['tcp_gap']
    later_gap = window['later_gap']
    if tcp_gap is None or later_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'pose_order_unavailable'}
    if not later_gap < tcp_gap:
        return {'value': None, 'sigma': None, 'reason': 'tcp_samples_not_ordered'}
    command_gap = window['command_gap']
    if window['target'] is None or command_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'command_outside_tcp_interval'}
    if not later_gap <= command_gap <= tcp_gap:
        return {'value': None, 'sigma': None, 'reason': 'command_outside_tcp_interval'}
    return {'value': _distance(window['later'], window['tcp']),
            'sigma': DISPLACEMENT_SIGMA_M, 'reason': None}


def _measure_ratio(commanded, achieved):
    if commanded['value'] is None:
        return {'value': None, 'sigma': None, 'reason': 'commanded_displacement_unavailable'}
    if achieved['value'] is None:
        return {'value': None, 'sigma': None, 'reason': 'achieved_displacement_unavailable'}
    commanded_m = commanded['value']
    achieved_m = achieved['value']
    if commanded_m <= 0.0:
        return {'value': None, 'sigma': None, 'reason': 'zero_commanded_displacement'}
    ratio = achieved_m / commanded_m
    sigma = math.sqrt((DISPLACEMENT_SIGMA_M / commanded_m) ** 2
                      + (achieved_m * DISPLACEMENT_SIGMA_M / commanded_m ** 2) ** 2)
    return {'value': ratio, 'sigma': sigma, 'reason': None}


def _yaw_degrees(quaternion):
    norm = math.sqrt(sum(component * component for component in quaternion))
    w, x, y, z = [component / norm for component in quaternion]
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _separation_degrees(first, second):
    norm_first = math.sqrt(first[0] ** 2 + first[1] ** 2 + first[2] ** 2 + first[3] ** 2)
    norm_second = math.sqrt(second[0] ** 2 + second[1] ** 2 + second[2] ** 2 + second[3] ** 2)
    if norm_first <= 0.0 or norm_second <= 0.0:
        return None
    dot = sum(a * b for a, b in zip(first, second)) / (norm_first * norm_second)
    dot = max(0.0, min(1.0, abs(dot)))
    return math.degrees(2.0 * math.acos(dot))


def _wrapped_degrees(angle):
    if angle > 180.0:
        angle -= 360.0
    if angle <= -180.0:
        angle += 360.0
    return angle


def _measure_rotation(window):
    if not window['part_start'] and not window['part_end']:
        return {'value': None, 'sigma': None, 'reason': 'part_not_observable'}
    if not window['part_start'] or not window['part_end']:
        return {'value': None, 'sigma': None, 'reason': 'single_part_observation'}
    start_gap = window['part_start_gap']
    end_gap = window['part_end_gap']
    if start_gap is None or end_gap is None or start_gap <= end_gap:
        return {'value': None, 'sigma': None, 'reason': 'part_observations_not_ordered'}
    first = window['part_start_q']
    second = window['part_end_q']
    if first is None or second is None or not any(first) or not any(second):
        return {'value': None, 'sigma': None, 'reason': 'part_orientation_unavailable'}
    rotation = _wrapped_degrees(_yaw_degrees(second) - _yaw_degrees(first))
    separation = _separation_degrees(second, first)
    if separation is None:
        return {'value': None, 'sigma': None, 'reason': 'part_orientation_unavailable'}
    tilt = max(0.0, separation - abs(rotation))
    sigma = math.sqrt((math.sqrt(2.0) * PART_YAW_SIGMA_DEG) ** 2
                      + (TILT_WEIGHT * tilt) ** 2)
    return {'value': rotation, 'sigma': sigma, 'reason': None}


def _measure_hinge(window, rotation):
    if rotation['value'] is None:
        return {'value': None, 'sigma': None, 'reason': rotation['reason']}
    handle_start = window['handle_start']
    handle_end = window['handle_end']
    if handle_start is None or handle_end is None:
        return {'value': None, 'sigma': None, 'reason': 'no_tracked_material_point'}
    angle = abs(rotation['value'])
    if angle < HINGE_MIN_ROTATION_DEG:
        return {'value': None, 'sigma': None, 'reason': 'rotation_below_resolution'}
    chord = _distance(handle_end, handle_start)
    if chord < HINGE_MIN_CHORD_M:
        return {'value': None, 'sigma': None, 'reason': 'tracked_point_inconsistent'}
    theta = math.radians(angle)
    half = math.sin(theta / 2.0)
    radius = chord / (2.0 * half)
    chord_gain = 1.0 / (2.0 * half)
    theta_gain = -chord * math.cos(theta / 2.0) / (4.0 * half * half)
    theta_sigma = math.radians(rotation['sigma'])
    sigma = math.sqrt((chord_gain * CHORD_SIGMA_M) ** 2 + (theta_gain * theta_sigma) ** 2)
    return {'value': radius, 'sigma': abs(sigma), 'reason': None}


def run(inputs):
    window = _record(inputs)
    aperture = _measure_aperture(window)
    commanded = _measure_commanded(window)
    achieved = _measure_achieved(window)
    ratio = _measure_ratio(commanded, achieved)
    rotation = _measure_rotation(window)
    hinge = _measure_hinge(window, rotation)
    engagement, reason = _decide(window)
    return {
        'engagement': engagement,
        'not_decided_reason': reason,
        'aperture_change_rad': aperture['value'],
        'aperture_change_uncertainty_rad': aperture['sigma'],
        'commanded_displacement_m': commanded['value'],
        'commanded_displacement_uncertainty_m': commanded['sigma'],
        'achieved_displacement_m': achieved['value'],
        'achieved_displacement_uncertainty_m': achieved['sigma'],
        'displacement_ratio': ratio['value'],
        'displacement_ratio_uncertainty': ratio['sigma'],
        'joint_rotation_deg': rotation['value'],
        'joint_rotation_uncertainty_deg': rotation['sigma'],
        'hinge_radius_m': hinge['value'],
        'hinge_radius_uncertainty_m': hinge['sigma'],
        'unavailable_reason': {
            'aperture_change_rad': aperture['reason'],
            'commanded_displacement_m': commanded['reason'],
            'achieved_displacement_m': achieved['reason'],
            'displacement_ratio': ratio['reason'],
            'joint_rotation_deg': rotation['reason'],
            'hinge_radius_m': hinge['reason'],
        },
    }

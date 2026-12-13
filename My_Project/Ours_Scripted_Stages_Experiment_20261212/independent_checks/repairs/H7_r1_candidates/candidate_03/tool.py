'''Graded pinch-engagement / articulated-motion estimator for one public window.

Method: table-driven. Precondition branches, then a lookup on the pair of
end-of-window pad codes (0 closed, 1 loaded, 2 parked at the open stop), with
the two prior rules evaluated first. Each quantity is measured separately and
is either numeric with an uncertainty or null with its own named reason.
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

CLOSED_CODE = 0
LOADED_CODE = 1
OPEN_CODE = 2

END_TABLE = {
    (CLOSED_CODE, CLOSED_CODE): ('empty_closed', None),
    (LOADED_CODE, LOADED_CODE): ('engaged_on_part', None),
    (LOADED_CODE, CLOSED_CODE): ('one_pad_only', None),
    (CLOSED_CODE, LOADED_CODE): ('one_pad_only', None),
    (LOADED_CODE, OPEN_CODE): ('one_pad_only', None),
    (OPEN_CODE, LOADED_CODE): ('one_pad_only', None),
    (OPEN_CODE, CLOSED_CODE): ('insufficient_evidence', 'contradictory_evidence'),
    (CLOSED_CODE, OPEN_CODE): ('insufficient_evidence', 'contradictory_evidence'),
}


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _numbers(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    result = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        result.append(number)
    return result


def _public_gap(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return None


def _distance(first, second):
    total = 0.0
    for a, b in zip(first, second):
        total += (a - b) ** 2
    return math.sqrt(total)


def _pad_code(aperture):
    if aperture <= CLOSED_TOL:
        return CLOSED_CODE
    if aperture >= PAD_OPEN:
        return OPEN_CODE
    return LOADED_CODE


class _Window(object):
    __slots__ = ('start', 'end', 'start_gap', 'target', 'command_gap', 'tcp',
                 'tcp_gap', 'later', 'later_gap', 'has_start', 'has_end',
                 'start_gap_part', 'end_gap_part', 'start_q', 'end_q',
                 'handle_start', 'handle_end')

    def __init__(self, inputs):
        data = inputs if isinstance(inputs, dict) else {}
        command = data.get('motion_command')
        command = command if isinstance(command, dict) else None
        pose = data.get('tcp_reference')
        pose = pose if isinstance(pose, dict) else None
        later = data.get('tcp_end')
        later = later if isinstance(later, dict) else None
        part_start = data.get('part_start')
        part_start = part_start if isinstance(part_start, dict) else None
        part_end = data.get('part_end')
        part_end = part_end if isinstance(part_end, dict) else None
        self.start = _numbers(data.get('aperture_start_rad'), 2)
        self.end = _numbers(data.get('aperture_end_rad'), 2)
        self.start_gap = _public_gap(data.get('aperture_start_gap'))
        self.target = _numbers(command.get('target_position_world'), 3) if command else None
        self.command_gap = _public_gap(command.get('gap_public_calls')) if command else None
        self.tcp = _numbers(pose.get('position_world'), 3) if pose else None
        self.tcp_gap = _public_gap(pose.get('gap_public_calls')) if pose else None
        self.later = _numbers(later.get('position_world'), 3) if later else None
        self.later_gap = _public_gap(later.get('gap_public_calls')) if later else None
        self.has_start = part_start is not None
        self.has_end = part_end is not None
        self.start_gap_part = _public_gap(part_start.get('gap_public_calls')) if part_start else None
        self.end_gap_part = _public_gap(part_end.get('gap_public_calls')) if part_end else None
        self.start_q = _numbers(part_start.get('quaternion_wxyz'), 4) if part_start else None
        self.end_q = _numbers(part_end.get('quaternion_wxyz'), 4) if part_end else None
        self.handle_start = _numbers(part_start.get('handle_point_world'), 3) if part_start else None
        self.handle_end = _numbers(part_end.get('handle_point_world'), 3) if part_end else None

    def out_of_range(self):
        if self.start is None or self.end is None:
            return False
        readings = self.start + self.end
        return min(readings) < SANE_LO or max(readings) > SANE_HI


def _grade(window):
    if window.start is None or window.end is None:
        return 'insufficient_evidence', 'aperture_unavailable'
    if window.out_of_range():
        return 'insufficient_evidence', 'contradictory_evidence'
    if window.start_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if window.start_gap == 0:
        return 'insufficient_evidence', 'contradictory_evidence'
    if window.target is None:
        return 'insufficient_evidence', 'no_motion_commanded'
    if window.command_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if window.command_gap > window.start_gap:
        return 'insufficient_evidence', 'no_motion_commanded'
    before = [_pad_code(value) for value in window.start]
    after = [_pad_code(value) for value in window.end]
    if after[0] == OPEN_CODE and after[1] == OPEN_CODE:
        if LOADED_CODE in before:
            return 'slipping', None
        return 'insufficient_evidence', 'no_closure_commanded'
    if any(before[index] == LOADED_CODE and after[index] != LOADED_CODE
           for index in (0, 1)):
        return 'slipping', None
    return END_TABLE[(after[0], after[1])]


def _aperture_measure(window):
    blank = {'left': None, 'right': None}
    if window.start is None or window.end is None:
        return {'value': {'left': None, 'right': None},
                'sigma': {'left': None, 'right': None},
                'reason': 'aperture_unavailable'}
    if window.out_of_range():
        return {'value': {'left': None, 'right': None},
                'sigma': {'left': None, 'right': None},
                'reason': 'aperture_out_of_range'}
    return {'value': {'left': float(window.end[0] - window.start[0]),
                      'right': float(window.end[1] - window.start[1])},
            'sigma': {'left': APERTURE_SIGMA_RAD, 'right': APERTURE_SIGMA_RAD},
            'reason': None}


def _commanded_measure(window):
    if window.target is None:
        return {'value': None, 'sigma': None, 'reason': 'no_motion_command'}
    if window.tcp is None:
        return {'value': None, 'sigma': None, 'reason': 'no_measured_tcp_pose'}
    if window.start_gap is None or window.command_gap is None or window.tcp_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'pose_order_unavailable'}
    if window.command_gap > window.start_gap or window.tcp_gap > window.start_gap:
        return {'value': None, 'sigma': None, 'reason': 'sample_outside_window'}
    if window.tcp_gap < window.command_gap:
        return {'value': None, 'sigma': None, 'reason': 'tcp_pose_after_command'}
    return {'value': _distance(window.target, window.tcp),
            'sigma': DISPLACEMENT_SIGMA_M, 'reason': None}


def _achieved_measure(window):
    if window.tcp is None:
        return {'value': None, 'sigma': None, 'reason': 'no_measured_tcp_pose'}
    if window.later is None:
        return {'value': None, 'sigma': None, 'reason': 'no_end_tcp_pose'}
    if window.tcp_gap is None or window.later_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'pose_order_unavailable'}
    if not window.later_gap < window.tcp_gap:
        return {'value': None, 'sigma': None, 'reason': 'tcp_samples_not_ordered'}
    if window.target is None or window.command_gap is None:
        return {'value': None, 'sigma': None, 'reason': 'command_outside_tcp_interval'}
    if not window.later_gap <= window.command_gap <= window.tcp_gap:
        return {'value': None, 'sigma': None, 'reason': 'command_outside_tcp_interval'}
    return {'value': _distance(window.later, window.tcp),
            'sigma': DISPLACEMENT_SIGMA_M, 'reason': None}


def _ratio_measure(commanded, achieved):
    if commanded['value'] is None:
        return {'value': None, 'sigma': None, 'reason': 'commanded_displacement_unavailable'}
    if achieved['value'] is None:
        return {'value': None, 'sigma': None, 'reason': 'achieved_displacement_unavailable'}
    denominator = commanded['value']
    numerator = achieved['value']
    if denominator <= 0.0:
        return {'value': None, 'sigma': None, 'reason': 'zero_commanded_displacement'}
    ratio = numerator / denominator
    sigma = math.sqrt((DISPLACEMENT_SIGMA_M / denominator) ** 2
                      + (numerator * DISPLACEMENT_SIGMA_M / denominator ** 2) ** 2)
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


def _rotation_measure(window):
    if not window.has_start and not window.has_end:
        return {'value': None, 'sigma': None, 'reason': 'part_not_observable'}
    if not window.has_start or not window.has_end:
        return {'value': None, 'sigma': None, 'reason': 'single_part_observation'}
    if (window.start_gap_part is None or window.end_gap_part is None
            or window.start_gap_part <= window.end_gap_part):
        return {'value': None, 'sigma': None, 'reason': 'part_observations_not_ordered'}
    if window.start_q is None or window.end_q is None or not any(window.start_q) or not any(window.end_q):
        return {'value': None, 'sigma': None, 'reason': 'part_orientation_unavailable'}
    rotation = _yaw_degrees(window.end_q) - _yaw_degrees(window.start_q)
    if rotation > 180.0:
        rotation -= 360.0
    if rotation <= -180.0:
        rotation += 360.0
    separation = _separation_degrees(window.end_q, window.start_q)
    if separation is None:
        return {'value': None, 'sigma': None, 'reason': 'part_orientation_unavailable'}
    tilt = separation - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    sigma = math.sqrt((math.sqrt(2.0) * PART_YAW_SIGMA_DEG) ** 2
                      + (TILT_WEIGHT * tilt) ** 2)
    return {'value': rotation, 'sigma': sigma, 'reason': None}


def _hinge_measure(window, rotation):
    if rotation['value'] is None:
        return {'value': None, 'sigma': None, 'reason': rotation['reason']}
    if window.handle_start is None or window.handle_end is None:
        return {'value': None, 'sigma': None, 'reason': 'no_tracked_material_point'}
    angle = abs(rotation['value'])
    if angle < HINGE_MIN_ROTATION_DEG:
        return {'value': None, 'sigma': None, 'reason': 'rotation_below_resolution'}
    chord = _distance(window.handle_end, window.handle_start)
    if chord < HINGE_MIN_CHORD_M:
        return {'value': None, 'sigma': None, 'reason': 'tracked_point_inconsistent'}
    theta = math.radians(angle)
    half = math.sin(theta / 2.0)
    radius = chord / (2.0 * half)
    chord_gain = 1.0 / (2.0 * half)
    theta_gain = -(chord * math.cos(theta / 2.0)) / (4.0 * half * half)
    theta_sigma = math.radians(rotation['sigma'])
    sigma = math.sqrt((chord_gain * CHORD_SIGMA_M) ** 2 + (theta_gain * theta_sigma) ** 2)
    return {'value': radius, 'sigma': abs(sigma), 'reason': None}


def run(inputs):
    window = _Window(inputs)
    aperture = _aperture_measure(window)
    commanded = _commanded_measure(window)
    achieved = _achieved_measure(window)
    ratio = _ratio_measure(commanded, achieved)
    rotation = _rotation_measure(window)
    hinge = _hinge_measure(window, rotation)
    engagement, reason = _grade(window)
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

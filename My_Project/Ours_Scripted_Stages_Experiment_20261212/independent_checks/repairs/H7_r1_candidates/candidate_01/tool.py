'''Graded pinch-engagement / articulated-motion estimator for one public window.

Method: fixed ordered rule table over the per-pad aperture response. Each
reported quantity comes from a dedicated measurement helper that returns
(value, uncertainty, named_reason), so a missing reading is never confused
with a measured zero and one keyword never hides two different outcomes.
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
    if not math.isfinite(number):
        return None
    return number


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


def _aperture_change(data):
    start = _numbers(data.get('aperture_start_rad'), 2)
    end = _numbers(data.get('aperture_end_rad'), 2)
    if start is None or end is None:
        return ({'left': None, 'right': None},
                {'left': None, 'right': None}, 'aperture_unavailable')
    readings = start + end
    if min(readings) < SANE_LO or max(readings) > SANE_HI:
        return ({'left': None, 'right': None},
                {'left': None, 'right': None}, 'aperture_out_of_range')
    return ({'left': float(end[0] - start[0]), 'right': float(end[1] - start[1])},
            {'left': APERTURE_SIGMA_RAD, 'right': APERTURE_SIGMA_RAD}, None)


def _engagement(data):
    start = _numbers(data.get('aperture_start_rad'), 2)
    end = _numbers(data.get('aperture_end_rad'), 2)
    if start is None or end is None:
        return 'insufficient_evidence', 'aperture_unavailable'
    readings = start + end
    if min(readings) < SANE_LO or max(readings) > SANE_HI:
        return 'insufficient_evidence', 'contradictory_evidence'
    start_gap = _public_gap(data.get('aperture_start_gap'))
    if start_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if start_gap == 0:
        return 'insufficient_evidence', 'contradictory_evidence'
    command = _object(data.get('motion_command'))
    target = _numbers(command.get('target_position_world'), 3) if command is not None else None
    if target is None:
        return 'insufficient_evidence', 'no_motion_commanded'
    command_gap = _public_gap(command.get('gap_public_calls'))
    if command_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if command_gap > start_gap:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_state = [_pad_state(value) for value in start]
    end_state = [_pad_state(value) for value in end]
    if end_state[0] == 'open' and end_state[1] == 'open':
        if start_state[0] == 'loaded' or start_state[1] == 'loaded':
            return 'slipping', None
        return 'insufficient_evidence', 'no_closure_commanded'
    if any(before == 'loaded' and after != 'loaded'
           for before, after in zip(start_state, end_state)):
        return 'slipping', None
    if end_state[0] == 'closed' and end_state[1] == 'closed':
        return 'empty_closed', None
    if end_state[0] == 'loaded' and end_state[1] == 'loaded':
        return 'engaged_on_part', None
    if (end_state[0] == 'loaded') != (end_state[1] == 'loaded'):
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


def _commanded(data):
    command = _object(data.get('motion_command'))
    target = _numbers(command.get('target_position_world'), 3) if command is not None else None
    if target is None:
        return None, None, 'no_motion_command'
    pose = _object(data.get('tcp_reference'))
    position = _numbers(pose.get('position_world'), 3) if pose is not None else None
    if position is None:
        return None, None, 'no_measured_tcp_pose'
    start_gap = _public_gap(data.get('aperture_start_gap'))
    command_gap = _public_gap(command.get('gap_public_calls'))
    pose_gap = _public_gap(pose.get('gap_public_calls'))
    if start_gap is None or command_gap is None or pose_gap is None:
        return None, None, 'pose_order_unavailable'
    if command_gap > start_gap or pose_gap > start_gap:
        return None, None, 'sample_outside_window'
    if pose_gap < command_gap:
        return None, None, 'tcp_pose_after_command'
    return _distance(target, position), DISPLACEMENT_SIGMA_M, None


def _achieved(data):
    pose = _object(data.get('tcp_reference'))
    reference = _numbers(pose.get('position_world'), 3) if pose is not None else None
    if reference is None:
        return None, None, 'no_measured_tcp_pose'
    later = _object(data.get('tcp_end'))
    end = _numbers(later.get('position_world'), 3) if later is not None else None
    if end is None:
        return None, None, 'no_end_tcp_pose'
    reference_gap = _public_gap(pose.get('gap_public_calls'))
    end_gap = _public_gap(later.get('gap_public_calls'))
    if reference_gap is None or end_gap is None:
        return None, None, 'pose_order_unavailable'
    if not end_gap < reference_gap:
        return None, None, 'tcp_samples_not_ordered'
    command = _object(data.get('motion_command'))
    target = _numbers(command.get('target_position_world'), 3) if command is not None else None
    command_gap = _public_gap(command.get('gap_public_calls')) if command is not None else None
    if target is None or command_gap is None:
        return None, None, 'command_outside_tcp_interval'
    if not end_gap <= command_gap <= reference_gap:
        return None, None, 'command_outside_tcp_interval'
    return _distance(end, reference), DISPLACEMENT_SIGMA_M, None


def _ratio(commanded, achieved):
    if commanded[0] is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved[0] is None:
        return None, None, 'achieved_displacement_unavailable'
    commanded_m = commanded[0]
    achieved_m = achieved[0]
    if commanded_m <= 0.0:
        return None, None, 'zero_commanded_displacement'
    ratio = achieved_m / commanded_m
    sigma = math.sqrt((DISPLACEMENT_SIGMA_M / commanded_m) ** 2
                      + (achieved_m * DISPLACEMENT_SIGMA_M / commanded_m ** 2) ** 2)
    return ratio, sigma, None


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


def _joint_rotation(data):
    start = _object(data.get('part_start'))
    end = _object(data.get('part_end'))
    if start is None and end is None:
        return None, None, 'part_not_observable'
    if start is None or end is None:
        return None, None, 'single_part_observation'
    start_gap = _public_gap(start.get('gap_public_calls'))
    end_gap = _public_gap(end.get('gap_public_calls'))
    if start_gap is None or end_gap is None or start_gap <= end_gap:
        return None, None, 'part_observations_not_ordered'
    start_quaternion = _numbers(start.get('quaternion_wxyz'), 4)
    end_quaternion = _numbers(end.get('quaternion_wxyz'), 4)
    if start_quaternion is None or end_quaternion is None or not any(start_quaternion) or not any(end_quaternion):
        return None, None, 'part_orientation_unavailable'
    rotation = _wrapped_degrees(_yaw_degrees(end_quaternion) - _yaw_degrees(start_quaternion))
    separation = _separation_degrees(end_quaternion, start_quaternion)
    if separation is None:
        return None, None, 'part_orientation_unavailable'
    tilt = max(0.0, separation - abs(rotation))
    sigma = math.sqrt((math.sqrt(2.0) * PART_YAW_SIGMA_DEG) ** 2
                      + (TILT_WEIGHT * tilt) ** 2)
    return rotation, sigma, None


def _hinge_radius(data, rotation):
    if rotation[0] is None:
        return None, None, rotation[2]
    start = _object(data.get('part_start'))
    end = _object(data.get('part_end'))
    start_point = _numbers(start.get('handle_point_world'), 3) if start is not None else None
    end_point = _numbers(end.get('handle_point_world'), 3) if end is not None else None
    if start_point is None or end_point is None:
        return None, None, 'no_tracked_material_point'
    angle = abs(rotation[0])
    if angle < HINGE_MIN_ROTATION_DEG:
        return None, None, 'rotation_below_resolution'
    chord = _distance(end_point, start_point)
    if chord < HINGE_MIN_CHORD_M:
        return None, None, 'tracked_point_inconsistent'
    theta = math.radians(angle)
    half = math.sin(theta / 2.0)
    radius = chord / (2.0 * half)
    chord_gain = 1.0 / (2.0 * half)
    theta_gain = -chord * math.cos(theta / 2.0) / (4.0 * half * half)
    theta_sigma = math.radians(rotation[1])
    sigma = math.sqrt((chord_gain * CHORD_SIGMA_M) ** 2 + (theta_gain * theta_sigma) ** 2)
    return radius, abs(sigma), None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    aperture = _aperture_change(data)
    commanded = _commanded(data)
    achieved = _achieved(data)
    ratio = _ratio(commanded, achieved)
    rotation = _joint_rotation(data)
    hinge = _hinge_radius(data, rotation)
    engagement, reason = _engagement(data)
    return {
        'engagement': engagement,
        'not_decided_reason': reason,
        'aperture_change_rad': aperture[0],
        'aperture_change_uncertainty_rad': aperture[1],
        'commanded_displacement_m': commanded[0],
        'commanded_displacement_uncertainty_m': commanded[1],
        'achieved_displacement_m': achieved[0],
        'achieved_displacement_uncertainty_m': achieved[1],
        'displacement_ratio': ratio[0],
        'displacement_ratio_uncertainty': ratio[1],
        'joint_rotation_deg': rotation[0],
        'joint_rotation_uncertainty_deg': rotation[1],
        'hinge_radius_m': hinge[0],
        'hinge_radius_uncertainty_m': hinge[1],
        'unavailable_reason': {
            'aperture_change_rad': aperture[2],
            'commanded_displacement_m': commanded[2],
            'achieved_displacement_m': achieved[2],
            'displacement_ratio': ratio[2],
            'joint_rotation_deg': rotation[2],
            'hinge_radius_m': hinge[2],
        },
    }

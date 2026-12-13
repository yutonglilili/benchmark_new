# Graded pinch / articulated-window estimator, candidate 3: validation pass + ordered gates.
# Pure standard-library function of one public telemetry window; no I/O, no state.

import math

OPEN_LIMIT = 0.0435
CLOSED_TOL = 0.0015
OPEN_THRESHOLD = 0.0420
SANE_LO = -1.0e-6
SANE_HI = 0.0500
APERTURE_SIGMA_RAD = 0.0001414213562373095
DISPLACEMENT_SIGMA_M = 0.0028284271247461905
CHORD_SIGMA_M = 0.007071067811865475
PART_YAW_SIGMA_DEG = 1.5
TILT_WEIGHT = 0.25
HINGE_MIN_ROTATION_DEG = 5.0
HINGE_MIN_CHORD_M = 0.001
WINDOW_END_GAP = 0.0

CLOSED = 0
LOADED = 1
OPEN = 2

STATUS = {
    'aperture_missing': ('insufficient_evidence', 'aperture_unavailable'),
    'aperture_out_of_range': ('insufficient_evidence', 'contradictory_evidence'),
    'window_order_unknown': ('insufficient_evidence', 'window_order_unavailable'),
    'window_empty': ('insufficient_evidence', 'contradictory_evidence'),
    'no_command': ('insufficient_evidence', 'no_motion_commanded'),
    'command_order_unknown': ('insufficient_evidence', 'window_order_unavailable'),
    'command_outside_window': ('insufficient_evidence', 'no_motion_commanded'),
}


def _finite(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _pair(raw):
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left = _finite(items[0])
    right = _finite(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _vector(raw, size):
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        value = _finite(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _finite(block.get('gap_public_calls'))


def _position(block, key):
    if not isinstance(block, dict):
        return None
    return _vector(block.get(key), 3)


def _quaternion_wxyz(block):
    if not isinstance(block, dict):
        return None
    raw = _vector(block.get('quaternion_wxyz'), 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(value * value for value in raw))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return tuple(value / norm for value in raw)


def _yaw_deg(quat):
    w, x, y, z = quat
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    if not math.isfinite(siny) or not math.isfinite(cosy):
        return None
    if abs(siny) < 1.0e-15 and abs(cosy) < 1.0e-15:
        return None
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    if angle is None or not math.isfinite(angle):
        return None
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    out = wrapped - 180.0
    if out <= -180.0:
        out += 360.0
    return out


def _quat_angle_deg(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _state(aperture):
    if aperture <= CLOSED_TOL:
        return CLOSED
    if aperture >= OPEN_THRESHOLD:
        return OPEN
    return LOADED


def _range_bad(pair):
    return any(value < SANE_LO or value > SANE_HI for value in pair)


def _window_status(start, end, start_gap, command):
    if start is None or end is None:
        return 'aperture_missing'
    if _range_bad(start) or _range_bad(end):
        return 'aperture_out_of_range'
    if start_gap is None:
        return 'window_order_unknown'
    if start_gap == 0:
        return 'window_empty'
    if _position(command, 'target_position_world') is None:
        return 'no_command'
    command_gap = _gap(command)
    if command_gap is None:
        return 'command_order_unknown'
    if command_gap > start_gap:
        return 'command_outside_window'
    return 'ok'


def _destination_grade(start, end):
    left_start = _state(start[0])
    right_start = _state(start[1])
    left_end = _state(end[0])
    right_end = _state(end[1])
    if left_start == LOADED and left_end != LOADED:
        return 'slipping', None
    if right_start == LOADED and right_end != LOADED:
        return 'slipping', None
    if left_end == OPEN and right_end == OPEN:
        return 'insufficient_evidence', 'no_closure_commanded'
    if left_end == CLOSED and right_end == CLOSED:
        return 'empty_closed', None
    if left_end == LOADED and right_end == LOADED:
        return 'engaged_on_part', None
    if (left_end == LOADED) != (right_end == LOADED):
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


def _classify(start, end, start_gap, command):
    status = _window_status(start, end, start_gap, command)
    if status != 'ok':
        return STATUS[status]
    return _destination_grade(start, end)


def _aperture_measurement(start, end):
    if start is None or end is None:
        return {'left': None, 'right': None}, {'left': None, 'right': None}, 'aperture_unavailable'
    if _range_bad(start) or _range_bad(end):
        return {'left': None, 'right': None}, {'left': None, 'right': None}, 'aperture_out_of_range'
    change = {'left': float(end[0] - start[0]), 'right': float(end[1] - start[1])}
    sigma = {'left': APERTURE_SIGMA_RAD, 'right': APERTURE_SIGMA_RAD}
    return change, sigma, None


def _commanded_measurement(data, start_gap):
    command = data.get('motion_command')
    target = _position(command, 'target_position_world')
    if target is None:
        return None, 'no_motion_command'
    reference = data.get('tcp_reference')
    pose = _position(reference, 'position_world')
    if pose is None:
        return None, 'no_measured_tcp_pose'
    command_gap = _gap(command)
    reference_gap = _gap(reference)
    if command_gap is None or reference_gap is None or start_gap is None:
        return None, 'pose_order_unavailable'
    if reference_gap < command_gap:
        return None, 'tcp_pose_after_command'
    if not (WINDOW_END_GAP <= reference_gap <= start_gap and WINDOW_END_GAP <= command_gap <= start_gap):
        return None, 'sample_outside_window'
    return _distance(pose, target), None


def _achieved_measurement(data):
    reference = data.get('tcp_reference')
    reference_pose = _position(reference, 'position_world')
    if reference_pose is None:
        return None, 'no_measured_tcp_pose'
    end = data.get('tcp_end')
    end_pose = _position(end, 'position_world')
    if end_pose is None:
        return None, 'no_end_tcp_pose'
    reference_gap = _gap(reference)
    end_gap = _gap(end)
    if reference_gap is None or end_gap is None:
        return None, 'pose_order_unavailable'
    if not end_gap < reference_gap:
        return None, 'tcp_samples_not_ordered'
    command_gap = _gap(data.get('motion_command'))
    if command_gap is None or not (end_gap <= command_gap <= reference_gap):
        return None, 'command_outside_tcp_interval'
    return _distance(end_pose, reference_pose), None


def _ratio_measurement(commanded, achieved):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    sigma = math.sqrt((DISPLACEMENT_SIGMA_M / commanded) ** 2 + (achieved * DISPLACEMENT_SIGMA_M / (commanded ** 2)) ** 2)
    return value, sigma, None


def _rotation_measurement(data):
    start = data.get('part_start')
    end = data.get('part_end')
    start = start if isinstance(start, dict) else None
    end = end if isinstance(end, dict) else None
    if start is None and end is None:
        return None, None, 'part_not_observable'
    if start is None or end is None:
        return None, None, 'single_part_observation'
    start_gap = _gap(start)
    end_gap = _gap(end)
    if start_gap is None or end_gap is None or not (start_gap > end_gap):
        return None, None, 'part_observations_not_ordered'
    start_quat = _quaternion_wxyz(start)
    end_quat = _quaternion_wxyz(end)
    if start_quat is None or end_quat is None:
        return None, None, 'part_orientation_unavailable'
    start_yaw = _yaw_deg(start_quat)
    end_yaw = _yaw_deg(end_quat)
    if start_yaw is None or end_yaw is None:
        return None, None, 'part_orientation_unavailable'
    rotation = _wrap_deg(end_yaw - start_yaw)
    if rotation is None:
        return None, None, 'part_orientation_unavailable'
    tilt = max(0.0, _quat_angle_deg(end_quat, start_quat) - abs(rotation))
    base = math.sqrt(2.0) * PART_YAW_SIGMA_DEG
    uncertainty = math.sqrt(base * base + (TILT_WEIGHT * tilt) ** 2)
    return rotation, uncertainty, None


def _hinge_measurement(data, rotation, rotation_uncertainty, rotation_reason):
    if rotation is None:
        return None, None, rotation_reason
    start = data.get('part_start')
    end = data.get('part_end')
    start_handle = None
    end_handle = None
    if isinstance(start, dict):
        start_handle = _vector(start.get('handle_point_world'), 3)
    if isinstance(end, dict):
        end_handle = _vector(end.get('handle_point_world'), 3)
    if start_handle is None or end_handle is None:
        return None, None, 'no_tracked_material_point'
    if abs(rotation) < HINGE_MIN_ROTATION_DEG:
        return None, None, 'rotation_below_resolution'
    chord = _distance(start_handle, end_handle)
    if chord < HINGE_MIN_CHORD_M:
        return None, None, 'tracked_point_inconsistent'
    theta = math.radians(abs(rotation))
    half_sin = math.sin(theta / 2.0)
    if not math.isfinite(half_sin) or half_sin <= 0.0:
        return None, None, 'rotation_below_resolution'
    radius = chord / (2.0 * half_sin)
    sigma_theta = math.radians(rotation_uncertainty if rotation_uncertainty is not None else 0.0)
    dr_dc = 1.0 / (2.0 * half_sin)
    dr_dtheta = -chord * math.cos(theta / 2.0) / (4.0 * half_sin * half_sin)
    sigma = math.sqrt((dr_dc * CHORD_SIGMA_M) ** 2 + (dr_dtheta * sigma_theta) ** 2)
    return radius, sigma, None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    start = _pair(data.get('aperture_start_rad'))
    end = _pair(data.get('aperture_end_rad'))
    start_gap = _finite(data.get('aperture_start_gap'))
    engagement, not_decided_reason = _classify(start, end, start_gap, data.get('motion_command'))
    change, change_sigma, change_reason = _aperture_measurement(start, end)
    commanded, commanded_reason = _commanded_measurement(data, start_gap)
    achieved, achieved_reason = _achieved_measurement(data)
    ratio, ratio_uncertainty, ratio_reason = _ratio_measurement(commanded, achieved)
    rotation, rotation_uncertainty, rotation_reason = _rotation_measurement(data)
    radius, radius_uncertainty, radius_reason = _hinge_measurement(data, rotation, rotation_uncertainty, rotation_reason)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided_reason,
        'aperture_change_rad': change,
        'aperture_change_uncertainty_rad': change_sigma,
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': DISPLACEMENT_SIGMA_M if commanded is not None else None,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': DISPLACEMENT_SIGMA_M if achieved is not None else None,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_uncertainty,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_uncertainty,
        'hinge_radius_m': radius,
        'hinge_radius_uncertainty_m': radius_uncertainty,
        'unavailable_reason': {
            'aperture_change_rad': change_reason,
            'commanded_displacement_m': commanded_reason,
            'achieved_displacement_m': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation_deg': rotation_reason,
            'hinge_radius_m': radius_reason,
        },
    }

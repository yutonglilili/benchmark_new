import math

OPEN_LIMIT = 0.0435
CLOSED_TOL = 0.0015
OPEN_THRESHOLD = 0.0420
SANE_LO = -1e-6
SANE_HI = 0.05
APERTURE_CHANGE_SIGMA = 1.414213562373095e-4
TCP_POSITION_SIGMA = 0.002
DISPLACEMENT_SIGMA = 2.8284271247461905e-3
CHORD_SIGMA = 0.007071067811865475
PART_YAW_SIGMA_DEG = 1.5
TILT_WEIGHT = 0.25
HINGE_MIN_ROTATION_DEG = 5.0
HINGE_MIN_CHORD_M = 0.001


def _field(record, key):
    if record is None:
        return None
    try:
        return record.get(key)
    except AttributeError:
        pass
    try:
        return record[key]
    except (KeyError, TypeError, IndexError):
        return None


def _num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _vector(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _gap(value):
    number = _num(value)
    if number is None or number < 0.0:
        return None
    return number


def _quat_wxyz(value):
    quaternion = _vector(value, 4)
    if quaternion is None:
        return None
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return (w / norm, x / norm, y / norm, z / norm)


def _quat_xyzw(value):
    quaternion = _vector(value, 4)
    if quaternion is None:
        return None
    x, y, z, w = quaternion
    return _quat_wxyz([w, x, y, z])


def _read_tcp(record):
    if record is None:
        return None
    return {'position': _vector(_field(record, 'position_world'), 3),
            'gap': _gap(_field(record, 'gap_public_calls'))}


def _read_command(record):
    if record is None:
        return None
    return {'position': _vector(_field(record, 'target_position_world'), 3),
            'gap': _gap(_field(record, 'gap_public_calls'))}


def _read_part(record):
    if record is None:
        return None
    return {'quaternion': _quat_wxyz(_field(record, 'quaternion_wxyz')),
            'handle': _vector(_field(record, 'handle_point_world'), 3),
            'gap': _gap(_field(record, 'gap_public_calls'))}


def _read_pads(record):
    pair = _vector(record, 2)
    if pair is None:
        return (None, None)
    return (pair[0], pair[1])


def _pad_state(aperture):
    if aperture <= CLOSED_TOL:
        return 'CLOSED'
    if aperture >= OPEN_THRESHOLD:
        return 'OPEN'
    return 'LOADED'


def _distance(first, second):
    total = 0.0
    for axis in (0, 1, 2):
        delta = first[axis] - second[axis]
        total += delta * delta
    return math.sqrt(total)


def _wrap_degrees(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _yaw_degrees(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _quat_angle_degrees(first, second):
    dot = abs(first[0] * second[0] + first[1] * second[1]
              + first[2] * second[2] + first[3] * second[3])
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _engagement(start, end, start_gap, command):
    pads = list(start) + list(end)
    if any(aperture is None for aperture in pads):
        return 'insufficient_evidence', 'aperture_unavailable'
    if any(aperture < SANE_LO or aperture > SANE_HI for aperture in pads):
        return 'insufficient_evidence', 'contradictory_evidence'
    if start_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if start_gap == 0.0:
        return 'insufficient_evidence', 'contradictory_evidence'
    if command is None or command['position'] is None:
        return 'insufficient_evidence', 'no_motion_commanded'
    if command['gap'] is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if command['gap'] > start_gap:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_state = [_pad_state(aperture) for aperture in start]
    end_state = [_pad_state(aperture) for aperture in end]
    if end_state[0] == 'OPEN' and end_state[1] == 'OPEN':
        if 'LOADED' in start_state:
            return 'slipping', None
        return 'insufficient_evidence', 'no_closure_commanded'
    for index in (0, 1):
        if start_state[index] == 'LOADED' and end_state[index] != 'LOADED':
            return 'slipping', None
    if end_state[0] == 'CLOSED' and end_state[1] == 'CLOSED':
        return 'empty_closed', None
    if end_state[0] == 'LOADED' and end_state[1] == 'LOADED':
        return 'engaged_on_part', None
    if end_state.count('LOADED') == 1:
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


def _aperture_change(start, end):
    readings = list(start) + list(end)
    if any(value is None for value in readings):
        return (None, None), 'aperture_unavailable'
    if any(value < SANE_LO or value > SANE_HI for value in readings):
        return (None, None), 'aperture_out_of_range'
    return (end[0] - start[0], end[1] - start[1]), None


def _commanded(command, reference, start_gap):
    if command is None or command['position'] is None:
        return None, 'no_motion_command'
    if reference is None or reference['position'] is None:
        return None, 'no_measured_tcp_pose'
    if command['gap'] is None or reference['gap'] is None or start_gap is None:
        return None, 'pose_order_unavailable'
    if command['gap'] > start_gap or reference['gap'] > start_gap:
        return None, 'sample_outside_window'
    if reference['gap'] < command['gap']:
        return None, 'tcp_pose_after_command'
    return _distance(command['position'], reference['position']), None


def _achieved(reference, end_pose, command):
    if reference is None or reference['position'] is None:
        return None, 'no_measured_tcp_pose'
    if end_pose is None or end_pose['position'] is None:
        return None, 'no_end_tcp_pose'
    if reference['gap'] is None or end_pose['gap'] is None:
        return None, 'pose_order_unavailable'
    if end_pose['gap'] >= reference['gap']:
        return None, 'tcp_samples_not_ordered'
    command_gap = command['gap'] if command is not None else None
    if command_gap is None or command_gap < end_pose['gap'] or command_gap > reference['gap']:
        return None, 'command_outside_tcp_interval'
    return _distance(end_pose['position'], reference['position']), None


def _ratio(commanded, achieved):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    sigma = math.sqrt((DISPLACEMENT_SIGMA / commanded) ** 2
                      + (achieved * DISPLACEMENT_SIGMA / (commanded ** 2)) ** 2)
    return value, sigma, None


def _rotation(part_start, part_end):
    if part_start is None and part_end is None:
        return None, None, 'part_not_observable'
    if part_start is None or part_end is None:
        return None, None, 'single_part_observation'
    if part_start['gap'] is None or part_end['gap'] is None:
        return None, None, 'part_observations_not_ordered'
    if part_start['gap'] <= part_end['gap']:
        return None, None, 'part_observations_not_ordered'
    first = part_start['quaternion']
    second = part_end['quaternion']
    if first is None or second is None:
        return None, None, 'part_orientation_unavailable'
    rotation = _wrap_degrees(_yaw_degrees(second) - _yaw_degrees(first))
    misalignment = max(0.0, _quat_angle_degrees(first, second) - abs(rotation))
    sigma = math.sqrt((math.sqrt(2.0) * PART_YAW_SIGMA_DEG) ** 2
                      + (TILT_WEIGHT * misalignment) ** 2)
    return rotation, sigma, None


def _hinge_radius(part_start, part_end, rotation, rotation_sigma, rotation_reason):
    if rotation is None:
        return None, None, rotation_reason
    if part_start is None or part_end is None:
        return None, None, 'no_tracked_material_point'
    first = part_start['handle']
    second = part_end['handle']
    if first is None or second is None:
        return None, None, 'no_tracked_material_point'
    if abs(rotation) < HINGE_MIN_ROTATION_DEG:
        return None, None, 'rotation_below_resolution'
    chord = _distance(first, second)
    if chord < HINGE_MIN_CHORD_M:
        return None, None, 'tracked_point_inconsistent'
    theta = math.radians(abs(rotation))
    sine_half = math.sin(theta / 2.0)
    radius = chord / (2.0 * sine_half)
    d_chord = 1.0 / (2.0 * sine_half)
    d_theta = -chord * math.cos(theta / 2.0) / (4.0 * sine_half ** 2)
    theta_sigma = math.radians(rotation_sigma if rotation_sigma is not None else 0.0)
    sigma = math.sqrt((d_chord * CHORD_SIGMA) ** 2 + (d_theta * theta_sigma) ** 2)
    return radius, sigma, None


def run(inputs):
    data = inputs if inputs is not None else {}
    start = _read_pads(_field(data, 'aperture_start_rad'))
    end = _read_pads(_field(data, 'aperture_end_rad'))
    start_gap = _gap(_field(data, 'aperture_start_gap'))
    reference = _read_tcp(_field(data, 'tcp_reference'))
    end_pose = _read_tcp(_field(data, 'tcp_end'))
    command = _read_command(_field(data, 'motion_command'))
    part_start = _read_part(_field(data, 'part_start'))
    part_end = _read_part(_field(data, 'part_end'))
    engagement, not_decided = _engagement(start, end, start_gap, command)
    changes, change_reason = _aperture_change(start, end)
    change_sigma = APERTURE_CHANGE_SIGMA if change_reason is None else None
    commanded, commanded_reason = _commanded(command, reference, start_gap)
    achieved, achieved_reason = _achieved(reference, end_pose, command)
    ratio, ratio_sigma, ratio_reason = _ratio(commanded, achieved)
    rotation, rotation_sigma, rotation_reason = _rotation(part_start, part_end)
    radius, radius_sigma, radius_reason = _hinge_radius(part_start, part_end, rotation,
                                                       rotation_sigma, rotation_reason)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': {'left': changes[0], 'right': changes[1]},
        'aperture_change_uncertainty_rad': {'left': change_sigma, 'right': change_sigma},
        'commanded_displacement_m': commanded,
        'commanded_displacement_uncertainty_m': DISPLACEMENT_SIGMA if commanded is not None else None,
        'achieved_displacement_m': achieved,
        'achieved_displacement_uncertainty_m': DISPLACEMENT_SIGMA if achieved is not None else None,
        'displacement_ratio': ratio,
        'displacement_ratio_uncertainty': ratio_sigma,
        'joint_rotation_deg': rotation,
        'joint_rotation_uncertainty_deg': rotation_sigma,
        'hinge_radius_m': radius,
        'hinge_radius_uncertainty_m': radius_sigma,
        'unavailable_reason': {
            'aperture_change_rad': change_reason,
            'commanded_displacement_m': commanded_reason,
            'achieved_displacement_m': achieved_reason,
            'displacement_ratio': ratio_reason,
            'joint_rotation_deg': rotation_reason,
            'hinge_radius_m': radius_reason,
        },
    }

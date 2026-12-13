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


def _lookup(record, key):
    if record is None:
        return None
    getter = getattr(record, 'get', None)
    if callable(getter):
        return getter(key)
    try:
        return record[key]
    except (KeyError, TypeError, IndexError):
        return None


def _real(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _tuple_of(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _real(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def _clock(value):
    number = _real(value)
    if number is None or number < 0.0:
        return None
    return number


def _unit_quaternion(value, order):
    components = _tuple_of(value, 4)
    if components is None:
        return None
    if order == 'xyzw':
        x, y, z, w = components
    else:
        w, x, y, z = components
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return (w / norm, x / norm, y / norm, z / norm)


def _tcp_pose(record):
    if record is None:
        return None
    return {'xyz': _tuple_of(_lookup(record, 'position_world'), 3),
            'gap': _clock(_lookup(record, 'gap_public_calls'))}


def _motion(record):
    if record is None:
        return None
    return {'xyz': _tuple_of(_lookup(record, 'target_position_world'), 3),
            'gap': _clock(_lookup(record, 'gap_public_calls'))}


def _estimate(record):
    if record is None:
        return None
    return {'quaternion': _unit_quaternion(_lookup(record, 'quaternion_wxyz'), 'wxyz'),
            'handle': _tuple_of(_lookup(record, 'handle_point_world'), 3),
            'gap': _clock(_lookup(record, 'gap_public_calls'))}


def _apertures(record):
    pair = _tuple_of(record, 2)
    if pair is None:
        return (None, None)
    return pair


def _state(aperture):
    if aperture <= CLOSED_TOL:
        return 'CLOSED'
    if aperture >= OPEN_THRESHOLD:
        return 'OPEN'
    return 'LOADED'


def _span(first, second):
    squared = 0.0
    for axis in (0, 1, 2):
        difference = first[axis] - second[axis]
        squared += difference * difference
    return math.sqrt(squared)


def _wrapped(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _heading(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _tilt(first, second):
    dot = abs(first[0] * second[0] + first[1] * second[1]
              + first[2] * second[2] + first[3] * second[3])
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _decide(start, end, start_gap, command):
    for aperture in list(start) + list(end):
        if aperture is None:
            return 'insufficient_evidence', 'aperture_unavailable'
    for aperture in list(start) + list(end):
        if aperture < SANE_LO or aperture > SANE_HI:
            return 'insufficient_evidence', 'contradictory_evidence'
    if start_gap is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if start_gap == 0.0:
        return 'insufficient_evidence', 'contradictory_evidence'
    if command is None or command['xyz'] is None:
        return 'insufficient_evidence', 'no_motion_commanded'
    if command['gap'] is None:
        return 'insufficient_evidence', 'window_order_unavailable'
    if start_gap is not None and command['gap'] > start_gap:
        return 'insufficient_evidence', 'no_motion_commanded'
    start_states = [_state(aperture) for aperture in start]
    end_states = [_state(aperture) for aperture in end]
    if end_states[0] == 'OPEN' and end_states[1] == 'OPEN':
        if start_states[0] == 'LOADED' or start_states[1] == 'LOADED':
            return 'slipping', None
        return 'insufficient_evidence', 'no_closure_commanded'
    contact_lost = False
    for index in (0, 1):
        if start_states[index] == 'LOADED' and end_states[index] != 'LOADED':
            contact_lost = True
    if contact_lost:
        return 'slipping', None
    loaded = [state == 'LOADED' for state in end_states]
    shut = [state == 'CLOSED' for state in end_states]
    if shut[0] and shut[1]:
        return 'empty_closed', None
    if loaded[0] and loaded[1]:
        return 'engaged_on_part', None
    if loaded[0] != loaded[1]:
        return 'one_pad_only', None
    return 'insufficient_evidence', 'contradictory_evidence'


def _per_pad_change(start, end):
    readings = list(start) + list(end)
    for reading in readings:
        if reading is None:
            return (None, None), 'aperture_unavailable'
    for reading in readings:
        if reading < SANE_LO or reading > SANE_HI:
            return (None, None), 'aperture_out_of_range'
    return (end[0] - start[0], end[1] - start[1]), None


def _commanded_distance(command, reference, start_gap):
    if command is None or command['xyz'] is None:
        return None, 'no_motion_command'
    if reference is None or reference['xyz'] is None:
        return None, 'no_measured_tcp_pose'
    command_gap = command['gap']
    reference_gap = reference['gap']
    if command_gap is None or reference_gap is None or start_gap is None:
        return None, 'pose_order_unavailable'
    if reference_gap < command_gap:
        return None, 'tcp_pose_after_command'
    for gap in (command_gap, reference_gap):
        if gap < 0.0 or gap > start_gap:
            return None, 'sample_outside_window'
    offsets = [command['xyz'][axis] - reference['xyz'][axis] for axis in (0, 1, 2)]
    distance = math.sqrt(offsets[0] * offsets[0] + offsets[1] * offsets[1]
                         + offsets[2] * offsets[2])
    return distance, None


def _achieved_travel(reference, end_pose, command):
    if reference is None or reference['xyz'] is None:
        return None, 'no_measured_tcp_pose'
    if end_pose is None or end_pose['xyz'] is None:
        return None, 'no_end_tcp_pose'
    reference_gap = reference['gap']
    end_gap = end_pose['gap']
    if reference_gap is None or end_gap is None:
        return None, 'pose_order_unavailable'
    if end_gap >= reference_gap:
        return None, 'tcp_samples_not_ordered'
    command_gap = None if command is None else command['gap']
    if command_gap is None or command_gap < end_gap or command_gap > reference_gap:
        return None, 'command_outside_tcp_interval'
    return _span(end_pose['xyz'], reference['xyz']), None


def _proportion(commanded, achieved):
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


def _rotation_degrees(part_start, part_end):
    estimates = [estimate for estimate in (part_start, part_end) if estimate is not None]
    if not estimates:
        return None, None, 'part_not_observable'
    if len(estimates) == 1:
        return None, None, 'single_part_observation'
    first_gap = part_start['gap']
    second_gap = part_end['gap']
    if first_gap is None or second_gap is None:
        return None, None, 'part_observations_not_ordered'
    if first_gap <= second_gap:
        return None, None, 'part_observations_not_ordered'
    first = part_start['quaternion']
    second = part_end['quaternion']
    if first is None or second is None:
        return None, None, 'part_orientation_unavailable'
    rotation = _wrapped(_heading(second) - _heading(first))
    extra = _tilt(first, second) - abs(rotation)
    if extra < 0.0:
        extra = 0.0
    sigma = math.sqrt((math.sqrt(2.0) * PART_YAW_SIGMA_DEG) ** 2 + (TILT_WEIGHT * extra) ** 2)
    return rotation, sigma, None


def _hinge(part_start, part_end, rotation, rotation_sigma, rotation_reason):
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
    chord = _span(first, second)
    if chord < HINGE_MIN_CHORD_M:
        return None, None, 'tracked_point_inconsistent'
    theta = math.radians(abs(rotation))
    sine_half = math.sin(theta / 2.0)
    radius = chord / (2.0 * sine_half)
    chord_sensitivity = 1.0 / (2.0 * sine_half)
    angle_sensitivity = -chord * math.cos(theta / 2.0) / (4.0 * sine_half ** 2)
    angle_sigma = math.radians(rotation_sigma if rotation_sigma is not None else 0.0)
    variance = (chord_sensitivity * CHORD_SIGMA) ** 2 + (angle_sensitivity * angle_sigma) ** 2
    return radius, math.sqrt(variance), None


def run(inputs):
    window = inputs if inputs is not None else {}
    start = _apertures(_lookup(window, 'aperture_start_rad'))
    end = _apertures(_lookup(window, 'aperture_end_rad'))
    start_gap = _clock(_lookup(window, 'aperture_start_gap'))
    reference = _tcp_pose(_lookup(window, 'tcp_reference'))
    end_pose = _tcp_pose(_lookup(window, 'tcp_end'))
    command = _motion(_lookup(window, 'motion_command'))
    part_start = _estimate(_lookup(window, 'part_start'))
    part_end = _estimate(_lookup(window, 'part_end'))
    engagement, not_decided = _decide(start, end, start_gap, command)
    changes, change_reason = _per_pad_change(start, end)
    change_sigma = APERTURE_CHANGE_SIGMA if change_reason is None else None
    commanded, commanded_reason = _commanded_distance(command, reference, start_gap)
    achieved, achieved_reason = _achieved_travel(reference, end_pose, command)
    ratio, ratio_sigma, ratio_reason = _proportion(commanded, achieved)
    rotation, rotation_sigma, rotation_reason = _rotation_degrees(part_start, part_end)
    radius, radius_sigma, radius_reason = _hinge(part_start, part_end, rotation,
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

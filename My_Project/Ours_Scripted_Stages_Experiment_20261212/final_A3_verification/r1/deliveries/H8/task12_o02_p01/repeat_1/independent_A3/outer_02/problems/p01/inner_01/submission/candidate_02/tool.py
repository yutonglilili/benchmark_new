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

STATE_CLOSED = 0
STATE_LOADED = 1
STATE_OPEN = 2

END_STATE_TABLE = {
    (STATE_CLOSED, STATE_CLOSED): ('empty_closed', None),
    (STATE_LOADED, STATE_LOADED): ('engaged_on_part', None),
    (STATE_LOADED, STATE_CLOSED): ('one_pad_only', None),
    (STATE_CLOSED, STATE_LOADED): ('one_pad_only', None),
    (STATE_LOADED, STATE_OPEN): ('one_pad_only', None),
    (STATE_OPEN, STATE_LOADED): ('one_pad_only', None),
    (STATE_CLOSED, STATE_OPEN): ('insufficient_evidence', 'contradictory_evidence'),
    (STATE_OPEN, STATE_CLOSED): ('insufficient_evidence', 'contradictory_evidence'),
    (STATE_OPEN, STATE_OPEN): ('insufficient_evidence', 'no_closure_commanded'),
}


def _get(record, key):
    if record is None:
        return None
    getter = getattr(record, 'get', None)
    if callable(getter):
        return getter(key)
    try:
        return record[key]
    except (KeyError, TypeError, IndexError):
        return None


def _float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isfinite(number):
        return number
    return None


def _triple(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    coords = tuple(_float(item) for item in items)
    if any(coord is None for coord in coords):
        return None
    return coords


def _count(value):
    number = _float(value)
    if number is None or number < 0.0:
        return None
    return number


def _quat(value, order):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 4:
        return None
    components = tuple(_float(item) for item in items)
    if any(component is None for component in components):
        return None
    if order == 'xyzw':
        x, y, z, w = components
    else:
        w, x, y, z = components
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return (w / norm, x / norm, y / norm, z / norm)


def _tcp(record):
    if record is None:
        return None
    return {'position': _triple(_get(record, 'position_world')),
            'gap': _count(_get(record, 'gap_public_calls'))}


def _command(record):
    if record is None:
        return None
    return {'position': _triple(_get(record, 'target_position_world')),
            'gap': _count(_get(record, 'gap_public_calls'))}


def _part(record):
    if record is None:
        return None
    return {'quaternion': _quat(_get(record, 'quaternion_wxyz'), 'wxyz'),
            'handle': _triple(_get(record, 'handle_point_world')),
            'gap': _count(_get(record, 'gap_public_calls'))}


def _pads(record):
    if record is None:
        return (None, None)
    try:
        items = list(record)
    except TypeError:
        return (None, None)
    if len(items) != 2:
        return (None, None)
    left = _float(items[0])
    right = _float(items[1])
    return (left, right)


def _code(aperture):
    if aperture <= CLOSED_TOL:
        return STATE_CLOSED
    if aperture >= OPEN_THRESHOLD:
        return STATE_OPEN
    return STATE_LOADED


def _dist(first, second):
    return math.dist(first, second)


def _wrap(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    wrapped -= 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _yaw(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _separation(first, second):
    dot = abs(sum(first[index] * second[index] for index in range(4)))
    clamped = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(clamped))


def _engagement(start, end, start_gap, command):
    pads = list(start) + list(end)
    guards = (
        (any(aperture is None for aperture in pads), 'aperture_unavailable'),
        (any(aperture is not None and (aperture < SANE_LO or aperture > SANE_HI) for aperture in pads),
         'contradictory_evidence'),
        (start_gap is None, 'window_order_unavailable'),
        (start_gap is not None and start_gap == 0.0, 'contradictory_evidence'),
        (command is None or command['position'] is None, 'no_motion_commanded'),
        (command is not None and command['gap'] is None, 'window_order_unavailable'),
        (command is not None and command['gap'] is not None and start_gap is not None
         and command['gap'] > start_gap, 'no_motion_commanded'),
    )
    for failed, reason in guards:
        if failed:
            return 'insufficient_evidence', reason
    start_codes = tuple(_code(aperture) for aperture in start)
    end_codes = tuple(_code(aperture) for aperture in end)
    if end_codes == (STATE_OPEN, STATE_OPEN):
        if STATE_LOADED in start_codes:
            return 'slipping', None
        return END_STATE_TABLE[(STATE_OPEN, STATE_OPEN)]
    for index in (0, 1):
        if start_codes[index] == STATE_LOADED and end_codes[index] != STATE_LOADED:
            return 'slipping', None
    return END_STATE_TABLE.get(end_codes, ('insufficient_evidence', 'contradictory_evidence'))


def _changes(start, end):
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
    command_gap = command['gap']
    reference_gap = reference['gap']
    if command_gap is None or reference_gap is None or start_gap is None:
        return None, 'pose_order_unavailable'
    if command_gap > start_gap or reference_gap > start_gap:
        return None, 'sample_outside_window'
    if reference_gap < command_gap:
        return None, 'tcp_pose_after_command'
    return _dist(command['position'], reference['position']), None


def _achieved(reference, end_pose, command):
    if reference is None or reference['position'] is None:
        return None, 'no_measured_tcp_pose'
    if end_pose is None or end_pose['position'] is None:
        return None, 'no_end_tcp_pose'
    reference_gap = reference['gap']
    end_gap = end_pose['gap']
    if reference_gap is None or end_gap is None:
        return None, 'pose_order_unavailable'
    if end_gap >= reference_gap:
        return None, 'tcp_samples_not_ordered'
    command_gap = command['gap'] if command is not None else None
    if command_gap is None or command_gap < end_gap or command_gap > reference_gap:
        return None, 'command_outside_tcp_interval'
    return _dist(end_pose['position'], reference['position']), None


def _quotient(commanded, achieved):
    if commanded is None:
        return None, None, 'commanded_displacement_unavailable'
    if achieved is None:
        return None, None, 'achieved_displacement_unavailable'
    if commanded <= 0.0:
        return None, None, 'zero_commanded_displacement'
    value = achieved / commanded
    first = DISPLACEMENT_SIGMA / commanded
    second = achieved * DISPLACEMENT_SIGMA / (commanded * commanded)
    return value, math.sqrt(first * first + second * second), None


def _rotation(part_start, part_end):
    if part_start is None and part_end is None:
        return None, None, 'part_not_observable'
    if part_start is None or part_end is None:
        return None, None, 'single_part_observation'
    start_gap = part_start['gap']
    end_gap = part_end['gap']
    if start_gap is None or end_gap is None:
        return None, None, 'part_observations_not_ordered'
    if not start_gap > end_gap:
        return None, None, 'part_observations_not_ordered'
    first = part_start['quaternion']
    second = part_end['quaternion']
    if first is None or second is None:
        return None, None, 'part_orientation_unavailable'
    rotation = _wrap(_yaw(second) - _yaw(first))
    tilt = _separation(first, second) - abs(rotation)
    if tilt < 0.0:
        tilt = 0.0
    yaw_sigma = math.sqrt(2.0) * PART_YAW_SIGMA_DEG
    sigma = math.sqrt(yaw_sigma * yaw_sigma + (TILT_WEIGHT * tilt) ** 2)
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
    chord = _dist(first, second)
    if chord < HINGE_MIN_CHORD_M:
        return None, None, 'tracked_point_inconsistent'
    theta = math.radians(abs(rotation))
    sine_half = math.sin(theta / 2.0)
    radius = chord / (2.0 * sine_half)
    d_chord = 1.0 / (2.0 * sine_half)
    d_theta = -(chord * math.cos(theta / 2.0)) / (4.0 * sine_half * sine_half)
    theta_sigma = math.radians(rotation_sigma if rotation_sigma is not None else 0.0)
    var_chord = (d_chord * CHORD_SIGMA) ** 2
    var_theta = (d_theta * theta_sigma) ** 2
    return radius, math.sqrt(var_chord + var_theta), None


def run(inputs):
    data = inputs if inputs is not None else {}
    start = _pads(_get(data, 'aperture_start_rad'))
    end = _pads(_get(data, 'aperture_end_rad'))
    start_gap = _count(_get(data, 'aperture_start_gap'))
    reference = _tcp(_get(data, 'tcp_reference'))
    end_pose = _tcp(_get(data, 'tcp_end'))
    command = _command(_get(data, 'motion_command'))
    part_start = _part(_get(data, 'part_start'))
    part_end = _part(_get(data, 'part_end'))
    engagement, not_decided = _engagement(start, end, start_gap, command)
    pair, change_reason = _changes(start, end)
    change_sigma = APERTURE_CHANGE_SIGMA if change_reason is None else None
    commanded, commanded_reason = _commanded(command, reference, start_gap)
    achieved, achieved_reason = _achieved(reference, end_pose, command)
    ratio, ratio_sigma, ratio_reason = _quotient(commanded, achieved)
    rotation, rotation_sigma, rotation_reason = _rotation(part_start, part_end)
    radius, radius_sigma, radius_reason = _hinge(part_start, part_end, rotation,
                                                 rotation_sigma, rotation_reason)
    return {
        'engagement': engagement,
        'not_decided_reason': not_decided,
        'aperture_change_rad': {'left': pair[0], 'right': pair[1]},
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

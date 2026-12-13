import math

_FALLBACK = {'position_m': 0.020, 'orientation_rad': 0.20944, 'roll_rad': 0.34907, 'pitch_rad': 0.55851, 'yaw_rad': 0.08727, 'seat_depth_m': 0.020}
_TERMS = (('position', 'position_m'), ('seat_depth', 'seat_depth_m'), ('orientation', 'orientation_rad'), ('roll', 'roll_rad'), ('pitch', 'pitch_rad'), ('yaw', 'yaw_rad'))
_SLACK_M = 0.020
_KEYS = ('status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m')
_JOINT = ('nominal_solved', 'joint_target', 'joint_target_source')


def _scalar_value(value):
    try:
        number = float(value)
    except Exception:
        return None
    if not math.isfinite(number):
        return None
    return number


def _vector_of(value, size):
    if value is None or isinstance(value, dict):
        return None
    try:
        items = list(value)
    except Exception:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _scalar_value(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _joint_of(value):
    if isinstance(value, dict):
        try:
            declared = int(value.get('length'))
        except Exception:
            return None
        if declared != 20:
            return None
        for key in ('sample', 'values', 'target', 'joint_target'):
            if key in value:
                return _vector_of(value[key], 20)
        return None
    return _vector_of(value, 20)


def _capacities(limits):
    capacities = {}
    for name in _FALLBACK:
        value = None
        if isinstance(limits, dict):
            value = _scalar_value(limits.get(name))
        if value is None or value <= 0.0:
            value = _FALLBACK[name]
        capacities[name] = value
    return capacities


def _pose_of(value):
    if not isinstance(value, dict):
        return None
    position = _vector_of(value.get('position_m'), 3)
    quaternion = _vector_of(value.get('quaternion_wxyz'), 4)
    if position is None or quaternion is None:
        return None
    length = math.sqrt(quaternion[0] * quaternion[0] + quaternion[1] * quaternion[1] + quaternion[2] * quaternion[2] + quaternion[3] * quaternion[3])
    if not length > 1e-12:
        return None
    unit = [component / length for component in quaternion]
    if unit[0] < 0.0:
        unit = [-component for component in unit]
    arm = value.get('arm')
    if isinstance(arm, bool):
        arm = None
    elif arm is not None:
        try:
            arm = int(arm)
        except Exception:
            arm = None
    return {'position': position, 'raw': quaternion, 'unit': unit, 'arm': arm}


def _d3(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _n3(vector):
    return math.sqrt(_d3(vector, vector))


def _hamilton(left, right):
    aw, ax, ay, az = left
    bw, bx, by, bz = right
    return [aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw]


def _negate(quaternion):
    return [quaternion[0], -quaternion[1], -quaternion[2], -quaternion[3]]


def _angle_vector(quaternion):
    w, x, y, z = quaternion
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    magnitude = math.sqrt(x * x + y * y + z * z)
    if magnitude <= 1e-15:
        return [0.0, 0.0, 0.0]
    angle = 2.0 * math.atan2(magnitude, w)
    if angle > math.pi:
        angle = math.pi
    factor = angle / magnitude
    return [x * factor, y * factor, z * factor]


def _rotation_exp(vector):
    magnitude = _n3(vector)
    if magnitude <= 1e-15:
        return [1.0, 0.0, 0.0, 0.0]
    half = 0.5 * magnitude
    factor = math.sin(half) / magnitude
    return [math.cos(half), vector[0] * factor, vector[1] * factor, vector[2] * factor]


def _basis(quaternion):
    w, x, y, z = quaternion
    return ([1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y)],
            [2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x)],
            [2.0 * (x * z + w * y), 2.0 * (y * z - w * x), 1.0 - 2.0 * (x * x + y * y)])


def _solve(seat, attained, capacities, joint_target):
    delta = [attained['position'][0] - seat['position'][0],
             attained['position'][1] - seat['position'][1],
             attained['position'][2] - seat['position'][2]]
    distance = _n3(delta)
    relative = _angle_vector(_hamilton(_negate(seat['unit']), attained['unit']))
    basis = _basis(seat['unit'])
    offsets = [_d3(relative, basis[0]), _d3(relative, basis[1]), _d3(relative, basis[2])]
    orientation = _n3(relative)
    depth = _d3(delta, basis[0])
    plain = {'position': distance, 'seat_depth': abs(depth), 'orientation': orientation,
             'roll': abs(offsets[0]), 'pitch': abs(offsets[1]), 'yaw': abs(offsets[2])}
    inside_plain = True
    for name, key in _TERMS:
        if plain[name] > capacities[key]:
            inside_plain = False
    if inside_plain:
        shift_m = [0.0, 0.0, 0.0]
        shift_r = [0.0, 0.0, 0.0]
        target_position = [seat['position'][0], seat['position'][1], seat['position'][2]]
        target_quaternion = list(seat['raw'])
        achieved = plain
        status = 'nominal_feasible'
    else:
        if distance > 0.0:
            ratio = min(_SLACK_M, distance) / distance
            shift_m = [ratio * delta[0], ratio * delta[1], ratio * delta[2]]
        else:
            shift_m = [0.0, 0.0, 0.0]
        residual_delta = [delta[0] - shift_m[0], delta[1] - shift_m[1], delta[2] - shift_m[2]]
        share = 1.0
        for component, key in ((offsets[0], 'roll_rad'), (offsets[1], 'pitch_rad'), (offsets[2], 'yaw_rad')):
            magnitude = abs(component)
            if magnitude > 0.0:
                share = min(share, capacities[key] / magnitude)
        shift_r = [share * relative[0], share * relative[1], share * relative[2]]
        target_position = [seat['position'][0] + shift_m[0],
                           seat['position'][1] + shift_m[1],
                           seat['position'][2] + shift_m[2]]
        target_quaternion = _hamilton(seat['unit'], _rotation_exp(shift_r))
        target_basis = _basis(target_quaternion)
        leftover = _angle_vector(_hamilton(_negate(target_quaternion), attained['unit']))
        achieved = {'position': _n3(residual_delta),
                    'seat_depth': abs(_d3(residual_delta, target_basis[0])),
                    'orientation': _n3(leftover),
                    'roll': abs(_d3(leftover, target_basis[0])),
                    'pitch': abs(_d3(leftover, target_basis[1])),
                    'yaw': abs(_d3(leftover, target_basis[2]))}
        here = True
        for name, key in _TERMS:
            if achieved[name] > capacities[key]:
                here = False
        status = 'refined_feasible' if here else 'infeasible_within_cone'
    terms = {}
    for name, key in _TERMS:
        terms[name] = {'margin': capacities[key] - achieved[name], 'pass': achieved[name] <= capacities[key]}
    limiting_term = _TERMS[0][0]
    worst_ratio = -1.0
    limit_key = {}
    for name, key in _TERMS:
        limit_key[name] = key
        cap = capacities[key]
        ratio = achieved[name] / cap if cap > 0.0 else 0.0
        if ratio > worst_ratio:
            worst_ratio = ratio
            limiting_term = name
    if status == 'nominal_feasible':
        action = 'close_now'
    elif status == 'refined_feasible':
        action = 'close_and_verify'
    elif limiting_term in ('position', 'seat_depth'):
        action = 'reposition'
    else:
        action = 'reaim'
    outcome = {'position_residual_m': distance,
               'orientation_residual_rad': orientation,
               'wrist_offset_rad': {'roll_rad': offsets[0], 'pitch_rad': offsets[1], 'yaw_rad': offsets[2]},
               'seat_depth_m': depth,
               'achievable_position_residual_m': achieved['position'],
               'achievable_orientation_residual_rad': achieved['orientation'],
               'target_shift_m': _n3(shift_m),
               'target_shift_rad': {'roll_rad': shift_r[0], 'pitch_rad': shift_r[1], 'yaw_rad': shift_r[2]},
               'terms': terms,
               'limiting_term': limiting_term,
               'limiting_margin': capacities[limit_key[limiting_term]] - achieved[limiting_term],
               'reposition_delta_world_m': [seat['position'][0] - attained['position'][0],
                                            seat['position'][1] - attained['position'][1],
                                            seat['position'][2] - attained['position'][2]]}
    nulls = {}
    if status == 'infeasible_within_cone':
        outcome['status'] = status
        outcome['action'] = action
        nulls['refined_pose'] = 'no_admissible_pose'
        nulls['refined_target'] = 'no_admissible_pose'
    elif joint_target is None:
        nulls['status'] = 'target_unavailable'
        nulls['refined_pose'] = 'target_unavailable'
        nulls['refined_target'] = 'target_unavailable'
        nulls['action'] = 'target_unavailable'
    else:
        outcome['status'] = status
        outcome['action'] = action
        outcome['refined_pose'] = {'position_m': list(attained['position']),
                                   'quaternion_wxyz': list(attained['raw']),
                                   'arm': attained['arm']}
        outcome['refined_target'] = {'position_m': [float(value) for value in target_position],
                                     'quaternion_wxyz': [float(value) for value in target_quaternion],
                                     'arm': seat['arm']}
    return outcome, nulls


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    values = {}
    reasons = {}
    for key in _KEYS:
        values[key] = None
        reasons[key] = None
    try:
        requested = _joint_of(data.get('requested_joint_target'))
        held = _joint_of(data.get('measured_joint_positions'))
    except Exception:
        requested = None
        held = None
    if requested is not None:
        joint_target = list(requested)
        values['nominal_solved'] = True
        values['joint_target'] = joint_target
        values['joint_target_source'] = 'requested_ik'
    else:
        reasons['nominal_solved'] = 'target_unavailable'
        if held is not None:
            joint_target = list(held)
            values['joint_target'] = joint_target
            values['joint_target_source'] = 'measured_state'
        else:
            joint_target = None
            reasons['joint_target'] = 'target_unavailable'
            reasons['joint_target_source'] = 'target_unavailable'
    seat = _pose_of(data.get('seat_request'))
    attained = _pose_of(data.get('measured_pose'))
    if seat is None or attained is None:
        blocked = 'pose_unavailable'
    elif seat['arm'] is not None and attained['arm'] is not None and seat['arm'] != attained['arm']:
        blocked = 'arm_mismatch'
    else:
        blocked = None
    if blocked is not None:
        for key in _KEYS:
            if key not in _JOINT:
                values[key] = None
                reasons[key] = blocked
        return dict(values, unavailable_reason=reasons)
    try:
        outcome, nulls = _solve(seat, attained, _capacities(data.get('limits')), joint_target)
    except Exception:
        for key in _KEYS:
            if key not in _JOINT:
                reasons[key] = 'pose_unavailable'
        return dict(values, unavailable_reason=reasons)
    for key in outcome:
        values[key] = outcome[key]
    for key in nulls:
        reasons[key] = nulls[key]
    return dict(values, unavailable_reason=reasons)

import math

_CAPS = {'position_m': 0.020, 'orientation_rad': 0.20944, 'roll_rad': 0.34907, 'pitch_rad': 0.55851, 'yaw_rad': 0.08727, 'seat_depth_m': 0.020}
_TERM_KEYS = (('position', 'position_m'), ('seat_depth', 'seat_depth_m'), ('orientation', 'orientation_rad'), ('roll', 'roll_rad'), ('pitch', 'pitch_rad'), ('yaw', 'yaw_rad'))
_SLACK = 0.020
_OUT = ('status', 'nominal_solved', 'joint_target', 'joint_target_source', 'refined_pose', 'refined_target', 'position_residual_m', 'orientation_residual_rad', 'wrist_offset_rad', 'seat_depth_m', 'achievable_position_residual_m', 'achievable_orientation_residual_rad', 'target_shift_m', 'target_shift_rad', 'terms', 'limiting_term', 'limiting_margin', 'action', 'reposition_delta_world_m')
_J = ('nominal_solved', 'joint_target', 'joint_target_source')


def _num(value):
    try:
        number = float(value)
    except Exception:
        return None
    return number if math.isfinite(number) else None


def _fixed(value, size):
    if value is None or isinstance(value, dict):
        return None
    try:
        items = [item for item in value]
    except Exception:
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


def _joints(value):
    if isinstance(value, dict):
        try:
            if int(value.get('length')) != 20:
                return None
        except Exception:
            return None
        for key in ('sample', 'values', 'target', 'joint_target'):
            if key in value:
                return _fixed(value[key], 20)
        return None
    return _fixed(value, 20)


def _cap(source, name):
    if isinstance(source, dict):
        value = _num(source.get(name))
        if value is not None and value > 0.0:
            return value
    return _CAPS[name]


def _read(value):
    if not isinstance(value, dict):
        return None
    position = _fixed(value.get('position_m'), 3)
    quaternion = _fixed(value.get('quaternion_wxyz'), 4)
    if position is None or quaternion is None:
        return None
    length = math.sqrt(quaternion[0] * quaternion[0] + quaternion[1] * quaternion[1] + quaternion[2] * quaternion[2] + quaternion[3] * quaternion[3])
    if not length > 1e-12:
        return None
    unit = [quaternion[0] / length, quaternion[1] / length, quaternion[2] / length, quaternion[3] / length]
    if unit[0] < 0.0:
        unit = [-unit[0], -unit[1], -unit[2], -unit[3]]
    arm = value.get('arm')
    if isinstance(arm, bool):
        arm = None
    elif arm is not None:
        try:
            arm = int(arm)
        except Exception:
            arm = None
    return {'position': position, 'raw': quaternion, 'unit': unit, 'arm': arm}


def _matrix(quaternion):
    w, x, y, z = quaternion
    return [[1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)]]


def _axis(matrix, index):
    return [matrix[0][index], matrix[1][index], matrix[2][index]]


def _scalar(left, right):
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _size(vector):
    return math.sqrt(_scalar(vector, vector))


def _times(left, right):
    aw, ax, ay, az = left
    bw, bx, by, bz = right
    return [aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw]


def _inverse(quaternion):
    return [quaternion[0], -quaternion[1], -quaternion[2], -quaternion[3]]


def _vector_log(quaternion):
    w, x, y, z = quaternion
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    magnitude = math.sqrt(x * x + y * y + z * z)
    if magnitude <= 1e-15:
        return [0.0, 0.0, 0.0]
    angle = 2.0 * math.atan2(magnitude, w)
    if angle > math.pi:
        angle = math.pi
    scale = angle / magnitude
    return [x * scale, y * scale, z * scale]


def _vector_exp(vector):
    magnitude = _size(vector)
    if magnitude <= 1e-15:
        return [1.0, 0.0, 0.0, 0.0]
    sine = math.sin(0.5 * magnitude) / magnitude
    return [math.cos(0.5 * magnitude), vector[0] * sine, vector[1] * sine, vector[2] * sine]


def _decision(seat, attained, caps, joint_target):
    delta = [attained['position'][0] - seat['position'][0], attained['position'][1] - seat['position'][1], attained['position'][2] - seat['position'][2]]
    distance = _size(delta)
    relative = _vector_log(_times(_inverse(seat['unit']), attained['unit']))
    matrix = _matrix(seat['unit'])
    axes = [_axis(matrix, 0), _axis(matrix, 1), _axis(matrix, 2)]
    offsets = [_scalar(relative, axes[0]), _scalar(relative, axes[1]), _scalar(relative, axes[2])]
    orientation = _size(relative)
    depth = _scalar(delta, axes[0])
    plain = {'position': distance, 'seat_depth': abs(depth), 'orientation': orientation, 'roll': abs(offsets[0]), 'pitch': abs(offsets[1]), 'yaw': abs(offsets[2])}
    nominal = True
    for name, key in _TERM_KEYS:
        if plain[name] > caps[key]:
            nominal = False
    if nominal:
        shift_m = [0.0, 0.0, 0.0]
        shift_r = [0.0, 0.0, 0.0]
        target_position = list(seat['position'])
        target_quaternion = list(seat['raw'])
        residual = plain
        status = 'nominal_feasible'
    else:
        if distance > 0.0:
            step = min(_SLACK, distance) / distance
            shift_m = [step * delta[0], step * delta[1], step * delta[2]]
        else:
            shift_m = [0.0, 0.0, 0.0]
        left = [delta[0] - shift_m[0], delta[1] - shift_m[1], delta[2] - shift_m[2]]
        fraction = 1.0
        for value, key in ((offsets[0], 'roll_rad'), (offsets[1], 'pitch_rad'), (offsets[2], 'yaw_rad')):
            magnitude = abs(value)
            if magnitude > 0.0:
                fraction = min(fraction, caps[key] / magnitude)
        shift_r = [fraction * relative[0], fraction * relative[1], fraction * relative[2]]
        target_position = [seat['position'][0] + shift_m[0], seat['position'][1] + shift_m[1], seat['position'][2] + shift_m[2]]
        target_quaternion = _times(seat['unit'], _vector_exp(shift_r))
        target_matrix = _matrix(target_quaternion)
        target_axes = [_axis(target_matrix, 0), _axis(target_matrix, 1), _axis(target_matrix, 2)]
        leftover = _vector_log(_times(_inverse(target_quaternion), attained['unit']))
        residual = {'position': _size(left),
                    'seat_depth': abs(_scalar(left, target_axes[0])),
                    'orientation': _size(leftover),
                    'roll': abs(_scalar(leftover, target_axes[0])),
                    'pitch': abs(_scalar(leftover, target_axes[1])),
                    'yaw': abs(_scalar(leftover, target_axes[2]))}
        inside = True
        for name, key in _TERM_KEYS:
            if residual[name] > caps[key]:
                inside = False
        status = 'refined_feasible' if inside else 'infeasible_within_cone'
    terms = {}
    for name, key in _TERM_KEYS:
        cap = caps[key]
        terms[name] = {'margin': cap - residual[name], 'pass': residual[name] <= cap}
    limiting = _TERM_KEYS[0][0]
    best = -1.0
    limit_of = {}
    for name, key in _TERM_KEYS:
        limit_of[name] = key
        cap = caps[key]
        ratio = residual[name] / cap if cap > 0.0 else 0.0
        if ratio > best:
            best = ratio
            limiting = name
    if status == 'nominal_feasible':
        action = 'close_now'
    elif status == 'refined_feasible':
        action = 'close_and_verify'
    elif limiting in ('position', 'seat_depth'):
        action = 'reposition'
    else:
        action = 'reaim'
    payload = {'position_residual_m': distance,
               'orientation_residual_rad': orientation,
               'wrist_offset_rad': {'roll_rad': offsets[0], 'pitch_rad': offsets[1], 'yaw_rad': offsets[2]},
               'seat_depth_m': depth,
               'achievable_position_residual_m': residual['position'],
               'achievable_orientation_residual_rad': residual['orientation'],
               'target_shift_m': _size(shift_m),
               'target_shift_rad': {'roll_rad': shift_r[0], 'pitch_rad': shift_r[1], 'yaw_rad': shift_r[2]},
               'terms': terms,
               'limiting_term': limiting,
               'limiting_margin': caps[limit_of[limiting]] - residual[limiting],
               'reposition_delta_world_m': [seat['position'][0] - attained['position'][0], seat['position'][1] - attained['position'][1], seat['position'][2] - attained['position'][2]]}
    nulls = {}
    if status == 'infeasible_within_cone':
        payload['status'] = status
        payload['action'] = action
        nulls['refined_pose'] = 'no_admissible_pose'
        nulls['refined_target'] = 'no_admissible_pose'
    elif joint_target is None:
        nulls['status'] = 'target_unavailable'
        nulls['refined_pose'] = 'target_unavailable'
        nulls['refined_target'] = 'target_unavailable'
        nulls['action'] = 'target_unavailable'
    else:
        payload['status'] = status
        payload['action'] = action
        payload['refined_pose'] = {'position_m': list(attained['position']), 'quaternion_wxyz': list(attained['raw']), 'arm': attained['arm']}
        payload['refined_target'] = {'position_m': [float(value) for value in target_position], 'quaternion_wxyz': [float(value) for value in target_quaternion], 'arm': seat['arm']}
    return payload, nulls


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    values = {}
    reasons = {}
    for key in _OUT:
        values[key] = None
        reasons[key] = None
    try:
        requested = _joints(data.get('requested_joint_target'))
        held = _joints(data.get('measured_joint_positions'))
    except Exception:
        requested = None
        held = None
    joint_target = None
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
            reasons['joint_target'] = 'target_unavailable'
            reasons['joint_target_source'] = 'target_unavailable'
    seat = _read(data.get('seat_request'))
    attained = _read(data.get('measured_pose'))
    blocked = None
    if seat is None or attained is None:
        blocked = 'pose_unavailable'
    elif seat['arm'] is not None and attained['arm'] is not None and seat['arm'] != attained['arm']:
        blocked = 'arm_mismatch'
    if blocked is not None:
        for key in _OUT:
            if key not in _J:
                reasons[key] = blocked
        return dict(values, unavailable_reason=reasons)
    try:
        caps = {}
        for name in _CAPS:
            caps[name] = _cap(data.get('limits'), name)
        payload, nulls = _decision(seat, attained, caps, joint_target)
    except Exception:
        for key in _OUT:
            if key not in _J:
                reasons[key] = 'pose_unavailable'
        return dict(values, unavailable_reason=reasons)
    for key in payload:
        values[key] = payload[key]
    for key in nulls:
        reasons[key] = nulls[key]
    return dict(values, unavailable_reason=reasons)

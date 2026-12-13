import math

class InputUnavailable(Exception):
    pass

def _number(value, label):
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise InputUnavailable(label)
    if not math.isfinite(out):
        raise InputUnavailable(label)
    return out

def _vector(value, length, label):
    try:
        items = list(value)
    except TypeError:
        raise InputUnavailable(label)
    if len(items) != length:
        raise InputUnavailable(label)
    return [_number(item, label) for item in items]

def _wrap(angle):
    out = math.atan2(math.sin(angle), math.cos(angle))
    if out == -math.pi:
        out = math.pi
    return float(out)

def _unit(values):
    w, x, y, z = values
    n = math.hypot(w, x, y, z)
    if n == 0.0 or not math.isfinite(n):
        raise InputUnavailable('seat_target quaternion is unavailable')
    return [w / n, x / n, y / n, z / n]

def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return [
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ]

def _rotate_vector(q, vector):
    w, x, y, z = q
    vx, vy, vz = vector
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return [
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    ]

def _yaw_q(yaw):
    half = 0.5 * yaw
    return [math.cos(half), 0.0, 0.0, math.sin(half)]

def _read_base(inputs):
    base = inputs.get('base_pose')
    if not isinstance(base, dict):
        raise InputUnavailable('base_pose is unavailable')
    try:
        return (
            _number(base['x_m'], 'base_pose.x_m is unavailable'),
            _number(base['y_m'], 'base_pose.y_m is unavailable'),
            _number(base['z_m'], 'base_pose.z_m is unavailable'),
            _number(base['yaw_rad'], 'base_pose.yaw_rad is unavailable'),
        )
    except KeyError:
        raise InputUnavailable('base_pose is unavailable')

def _read_target(inputs):
    target = inputs.get('seat_target')
    if not isinstance(target, dict):
        raise InputUnavailable('seat_target is unavailable')
    position = _vector(target.get('position_m'), 3, 'seat_target.position_m is unavailable')
    quaternion = _unit(_vector(target.get('quaternion_wxyz'), 4, 'seat_target.quaternion_wxyz is unavailable'))
    return position, quaternion

def _read_attempt(inputs):
    attempt = inputs.get('recorded_seat_attempt')
    if not isinstance(attempt, dict):
        return False, None, None
    outcome = attempt.get('outcome')
    if outcome not in ('solution_found', 'request_raised'):
        return False, None, None
    joint4 = None
    value = attempt.get('joint4_m')
    if value is not None:
        try:
            candidate = float(value)
            if math.isfinite(candidate):
                joint4 = candidate
        except (TypeError, ValueError):
            pass
    return True, outcome, joint4

def _bounds(permitted, key):
    if not isinstance(permitted, dict):
        raise InputUnavailable('permitted_offsets is unavailable')
    return _vector(permitted.get(key), 2, 'permitted_offsets.' + key + ' is unavailable')

def _required_offsets(permitted):
    f0, f1 = _bounds(permitted, 'forward_m')
    l0, l1 = _bounds(permitted, 'lateral_m')
    y0, y1 = _bounds(permitted, 'delta_yaw_rad')
    raw = [
        (0.0, 0.0, 0.0),
        (f1, 0.0, 0.0),
        (f0, 0.0, 0.0),
        (0.0, l1, 0.0),
        (0.0, l0, 0.0),
        (0.0, 0.0, y1),
        (0.0, 0.0, y0),
    ]
    out = []
    for offset in raw:
        if not any(all(abs(offset[i] - seen[i]) <= 1e-12 for i in range(3)) for seen in out):
            out.append(offset)
    return out

def _evidence(offset, has_attempt, outcome, joint4):
    at_recorded = offset[0] == 0.0 and offset[1] == 0.0 and offset[2] == 0.0
    if at_recorded and has_attempt and outcome == 'solution_found':
        reach = 'verified'
    elif at_recorded and has_attempt and outcome == 'request_raised':
        reach = 'refuted'
    else:
        reach = 'unverified'
    if not at_recorded:
        rp = ro = rj = 'no_base_to_tcp_coupling'
        pj = None
    elif not has_attempt:
        rp = ro = rj = 'no_recorded_seat_attempt'
        pj = None
    else:
        rp = ro = 'no_recorded_residual'
        if outcome == 'solution_found' and joint4 is not None:
            pj = joint4
            rj = None
        else:
            pj = None
            rj = 'no_recorded_solution'
    return reach, pj, rp, ro, rj

def _placement(offset, base, target_position, target_quaternion, has_attempt, outcome, joint4):
    f, l, dyaw = offset
    bx, by, bz, byaw = base
    yaw = _wrap(byaw + dyaw)
    q_base = _yaw_q(yaw)
    q_inverse = [q_base[0], -q_base[1], -q_base[2], -q_base[3]]
    shift = _rotate_vector(q_base, [f, l, 0.0])
    x = bx + shift[0]
    y = by + shift[1]
    z = bz
    delta = [target_position[0] - x, target_position[1] - y, target_position[2] - z]
    target_base = _rotate_vector(q_inverse, delta)
    tx, ty, tz = target_base
    distance = math.hypot(tx, ty, tz)
    q_relative = _unit(_qmul(q_inverse, target_quaternion))
    qw, qx, qy, qz = q_relative
    ax = 1.0 - 2.0 * (qy * qy + qz * qz)
    ay = 2.0 * (qx * qy + qw * qz)
    heading = 0.0 if math.hypot(ax, ay) <= 1e-9 else _wrap(math.atan2(ay, ax))
    reach, pj, rp, ro, rj = _evidence(offset, has_attempt, outcome, joint4)
    return {
        'offset': {'forward_m': float(f), 'lateral_m': float(l), 'delta_yaw_rad': float(dyaw)},
        'base_pose': {'x_m': float(x), 'y_m': float(y), 'z_m': float(z), 'yaw_rad': float(yaw)},
        'target_in_base_frame': {
            'position_m': [float(tx), float(ty), float(tz)],
            'quaternion_xyzw': [float(qx), float(qy), float(qz), float(qw)],
            'distance_m': float(distance),
            'heading_error_rad': float(heading),
        },
        'reach_state': reach,
        'seat_residual': {'position_m': None, 'orientation_rad': None},
        'predicted_joint4_m': pj,
        'clearance': {'predicted_m': None, 'state': 'unmeasured'},
        'unavailable_reason': {
            'seat_residual_position_m': rp,
            'seat_residual_orientation_rad': ro,
            'predicted_joint4_m': rj,
            'predicted_clearance_m': 'no_chassis_footprint_model',
        },
    }

def run(inputs):
    if not isinstance(inputs, dict):
        raise InputUnavailable('inputs are unavailable')
    base = _read_base(inputs)
    target_position, target_quaternion = _read_target(inputs)
    offsets = _required_offsets(inputs.get('permitted_offsets'))
    has_attempt, outcome, joint4 = _read_attempt(inputs)
    placements = [
        _placement(offset, base, target_position, target_quaternion, has_attempt, outcome, joint4)
        for offset in offsets
    ]
    rank = {'verified': 0, 'unverified': 1, 'refuted': 2}
    placements.sort(key=lambda item: (
        rank[item['reach_state']],
        item['target_in_base_frame']['distance_m'],
        abs(item['offset']['forward_m']) + abs(item['offset']['lateral_m']),
        abs(item['offset']['delta_yaw_rad']),
        item['offset']['forward_m'],
        item['offset']['lateral_m'],
        item['offset']['delta_yaw_rad'],
    ))
    if has_attempt and outcome == 'solution_found':
        verdict = 'verified_at_current_placement'
    elif has_attempt and outcome == 'request_raised':
        verdict = 'no_verified_placement_within_bounds_current_refuted'
    else:
        verdict = 'no_verified_placement_within_bounds_unmeasured'
    return {
        'verdict': verdict,
        'verified_placement_count': sum(1 for item in placements if item['reach_state'] == 'verified'),
        'placements': placements,
    }

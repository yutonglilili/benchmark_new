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
    table = [
        ('zero', 0.0, 0.0, 0.0),
        ('forward_hi', f1, 0.0, 0.0),
        ('forward_lo', f0, 0.0, 0.0),
        ('lateral_hi', 0.0, l1, 0.0),
        ('lateral_lo', 0.0, l0, 0.0),
        ('yaw_hi', 0.0, 0.0, y1),
        ('yaw_lo', 0.0, 0.0, y0),
    ]
    out = []
    for _name, f, l, y in table:
        candidate = (f, l, y)
        duplicate = False
        for seen in out:
            if all(abs(candidate[i] - seen[i]) <= 1e-12 for i in range(3)):
                duplicate = True
                break
        if not duplicate:
            out.append(candidate)
    return out

def _seat_reason(at_recorded, has_attempt):
    if not at_recorded:
        return 'no_base_to_tcp_coupling'
    if not has_attempt:
        return 'no_recorded_seat_attempt'
    return 'no_recorded_residual'

def _joint_reason(at_recorded, has_attempt, outcome, joint4):
    if not at_recorded:
        return 'no_base_to_tcp_coupling', None
    if not has_attempt:
        return 'no_recorded_seat_attempt', None
    if outcome == 'solution_found' and joint4 is not None:
        return None, joint4
    return 'no_recorded_solution', None

def _relative_wxyz(target_quaternion, yaw):
    qw, qx, qy, qz = target_quaternion
    half = 0.5 * yaw
    c = math.cos(half)
    s = math.sin(half)
    rw = c * qw + s * qz
    rx = c * qx + s * qy
    ry = c * qy - s * qx
    rz = c * qz - s * qw
    n = math.hypot(rw, rx, ry, rz)
    if n == 0.0 or not math.isfinite(n):
        raise InputUnavailable('seat_target orientation is unavailable')
    return [rw / n, rx / n, ry / n, rz / n]

def _evidence(offset, has_attempt, outcome, joint4):
    at_recorded = offset[0] == 0.0 and offset[1] == 0.0 and offset[2] == 0.0
    if at_recorded and has_attempt and outcome == 'solution_found':
        reach = 'verified'
    elif at_recorded and has_attempt and outcome == 'request_raised':
        reach = 'refuted'
    else:
        reach = 'unverified'
    seat_reason = _seat_reason(at_recorded, has_attempt)
    joint_reason, joint_value = _joint_reason(at_recorded, has_attempt, outcome, joint4)
    return reach, joint_value, seat_reason, joint_reason

def _placement(offset, base, target_position, target_quaternion, has_attempt, outcome, joint4):
    f, l, dyaw = offset
    bx, by, bz, byaw = base
    yaw = _wrap(byaw + dyaw)
    c0 = math.cos(byaw)
    s0 = math.sin(byaw)
    x = bx + c0 * f - s0 * l
    y = by + s0 * f + c0 * l
    z = bz
    dx = target_position[0] - x
    dy = target_position[1] - y
    dz = target_position[2] - z
    c = math.cos(yaw)
    s = math.sin(yaw)
    tx = c * dx + s * dy
    ty = -s * dx + c * dy
    tz = dz
    distance = math.hypot(tx, ty, tz)
    qw, qx, qy, qz = _relative_wxyz(target_quaternion, yaw)
    ax = 1.0 - 2.0 * (qy * qy + qz * qz)
    ay = 2.0 * (qx * qy + qw * qz)
    heading = 0.0 if math.hypot(ax, ay) <= 1e-9 else _wrap(math.atan2(ay, ax))
    reach, pj, seat_reason, joint_reason = _evidence(offset, has_attempt, outcome, joint4)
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
            'seat_residual_position_m': seat_reason,
            'seat_residual_orientation_rad': seat_reason,
            'predicted_joint4_m': joint_reason,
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

'''Candidate B: rotation-matrix placement plan with Shepperd quaternion recovery (plan only).'''

import math

try:
    import builtins as _builtins
    _INJECTED = getattr(_builtins, 'InputUnavailable', None)
except Exception:
    _INJECTED = None

if isinstance(_INJECTED, type) and issubclass(_INJECTED, BaseException):
    InputUnavailable = _INJECTED
else:
    class InputUnavailable(Exception):
        'A required public capture value (base pose or TCP pinch pose) is missing.'

_PI = math.pi
_TWO_PI = 2.0 * math.pi
_DOC_TRANSLATION = 0.7071067811865476
_DOC_YAW = 0.7853981633974483
_REACH_ORDER = {'verified': 0, 'unverified': 1, 'refuted': 2}


def _finite(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector(value, size):
    if not isinstance(value, (list, tuple)) or len(value) != size:
        return None
    out = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return out


def _range(pair, low, high):
    values = _vector(pair, 2)
    if values is None:
        return (float(low), float(high))
    return (min(values), max(values))


def _wrap(angle):
    out = (float(angle) + _PI) % _TWO_PI - _PI
    if out <= -_PI:
        out = _PI
    return float(out)


def _rz(angle):
    cos_angle = math.cos(angle)
    sin_angle = math.sin(angle)
    return [[cos_angle, -sin_angle, 0.0],
            [sin_angle, cos_angle, 0.0],
            [0.0, 0.0, 1.0]]


def _mat_mul(left, right):
    out = []
    for row in range(3):
        line = []
        for column in range(3):
            line.append(left[row][0] * right[0][column]
                        + left[row][1] * right[1][column]
                        + left[row][2] * right[2][column])
        out.append(line)
    return out


def _mat_vec(matrix, vector):
    return [matrix[0][0] * vector[0] + matrix[0][1] * vector[1] + matrix[0][2] * vector[2],
            matrix[1][0] * vector[0] + matrix[1][1] * vector[1] + matrix[1][2] * vector[2],
            matrix[2][0] * vector[0] + matrix[2][1] * vector[1] + matrix[2][2] * vector[2]]


def _transpose(matrix):
    return [[matrix[0][0], matrix[1][0], matrix[2][0]],
            [matrix[0][1], matrix[1][1], matrix[2][1]],
            [matrix[0][2], matrix[1][2], matrix[2][2]]]


def _matrix_from_quat(quat):
    w, x, y, z = quat
    return [[1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
            [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
            [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)]]


def _quat_from_matrix(matrix):
    trace = matrix[0][0] + matrix[1][1] + matrix[2][2]
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * scale
        x = (matrix[2][1] - matrix[1][2]) / scale
        y = (matrix[0][2] - matrix[2][0]) / scale
        z = (matrix[1][0] - matrix[0][1]) / scale
    elif matrix[0][0] > matrix[1][1] and matrix[0][0] > matrix[2][2]:
        scale = math.sqrt(1.0 + matrix[0][0] - matrix[1][1] - matrix[2][2]) * 2.0
        w = (matrix[2][1] - matrix[1][2]) / scale
        x = 0.25 * scale
        y = (matrix[0][1] + matrix[1][0]) / scale
        z = (matrix[0][2] + matrix[2][0]) / scale
    elif matrix[1][1] > matrix[2][2]:
        scale = math.sqrt(1.0 + matrix[1][1] - matrix[0][0] - matrix[2][2]) * 2.0
        w = (matrix[0][2] - matrix[2][0]) / scale
        x = (matrix[0][1] + matrix[1][0]) / scale
        y = 0.25 * scale
        z = (matrix[1][2] + matrix[2][1]) / scale
    else:
        scale = math.sqrt(1.0 + matrix[2][2] - matrix[0][0] - matrix[1][1]) * 2.0
        w = (matrix[1][0] - matrix[0][1]) / scale
        x = (matrix[0][2] + matrix[2][0]) / scale
        y = (matrix[1][2] + matrix[2][1]) / scale
        z = 0.25 * scale
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 1e-12:
        return [1.0, 0.0, 0.0, 0.0]
    return [w / norm, x / norm, y / norm, z / norm]


def _base_pose(inputs):
    base = inputs.get('base_pose') if isinstance(inputs, dict) else None
    if not isinstance(base, dict):
        raise InputUnavailable('base_pose')
    values = _vector([base.get('x_m'), base.get('y_m'), base.get('z_m'),
                      base.get('yaw_rad')], 4)
    if values is None:
        raise InputUnavailable('base_pose')
    return values


def _seat_pose(inputs):
    seat = inputs.get('seat_target') if isinstance(inputs, dict) else None
    if not isinstance(seat, dict):
        raise InputUnavailable('seat_target')
    position = _vector(seat.get('position_m'), 3)
    quaternion = _vector(seat.get('quaternion_wxyz'), 4)
    if position is None or quaternion is None:
        raise InputUnavailable('seat_target')
    w, x, y, z = quaternion
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(norm) or norm <= 1e-12:
        raise InputUnavailable('seat_target quaternion')
    return position, [w / norm, x / norm, y / norm, z / norm]


def _offset_plan(inputs):
    permitted = inputs.get('permitted_offsets') if isinstance(inputs, dict) else None
    permitted = permitted if isinstance(permitted, dict) else {}
    forward = _range(permitted.get('forward_m'), -_DOC_TRANSLATION, _DOC_TRANSLATION)
    lateral = _range(permitted.get('lateral_m'), -_DOC_TRANSLATION, _DOC_TRANSLATION)
    yaw = _range(permitted.get('delta_yaw_rad'), -_DOC_YAW, _DOC_YAW)
    grid = [[0.0, 0.0, 0.0]]
    for index, ends in enumerate((forward, lateral, yaw)):
        for value in ends:
            row = [0.0, 0.0, 0.0]
            row[index] = 0.0 if value == 0.0 else float(value)
            grid.append(row)
    plan = []
    seen = set()
    for row in grid:
        key = (row[0], row[1], row[2])
        if key in seen:
            continue
        seen.add(key)
        plan.append((row[0], row[1], row[2]))
    return plan


def _recorded(inputs):
    record = inputs.get('recorded_seat_attempt') if isinstance(inputs, dict) else None
    if not isinstance(record, dict):
        return None
    outcome = record.get('outcome')
    if outcome not in ('solution_found', 'request_raised'):
        return None
    return {'outcome': outcome, 'joint4_m': _finite(record.get('joint4_m'))}


def _plan_one(base, position, quaternion, offset):
    x, y, z, yaw = base
    forward_m, lateral_m, delta_yaw = offset
    shift = _mat_vec(_rz(yaw), [forward_m, lateral_m, 0.0])
    new_x = x + shift[0]
    new_y = y + shift[1]
    new_z = z
    new_yaw = _wrap(yaw + delta_yaw)
    delta = [position[0] - new_x, position[1] - new_y, position[2] - new_z]
    local = _mat_vec(_transpose(_rz(new_yaw)), delta)
    distance = math.hypot(math.hypot(delta[0], delta[1]), delta[2])
    base_rotation = _mat_mul(_rz(-new_yaw), _matrix_from_quat(quaternion))
    qw, qx, qy, qz = _quat_from_matrix(base_rotation)
    axis_x = base_rotation[0][0]
    axis_y = base_rotation[1][0]
    if math.hypot(axis_x, axis_y) <= 1e-12:
        heading = 0.0
    else:
        heading = _wrap(math.atan2(axis_y, axis_x))
    return {'offset': {'forward_m': forward_m,
                       'lateral_m': lateral_m,
                       'delta_yaw_rad': delta_yaw},
            'base_pose': {'x_m': new_x, 'y_m': new_y, 'z_m': new_z,
                          'yaw_rad': new_yaw},
            'target_in_base_frame': {'position_m': local,
                                     'quaternion_xyzw': [qx, qy, qz, qw],
                                     'distance_m': distance,
                                     'heading_error_rad': heading}}


def run(inputs):
    base = _base_pose(inputs)
    position, quaternion = _seat_pose(inputs)
    record = _recorded(inputs)
    ranked = []
    for offset in _offset_plan(inputs):
        placement = _plan_one(base, position, quaternion, offset)
        is_zero = (offset[0] == 0.0 and offset[1] == 0.0 and offset[2] == 0.0)
        state = 'unverified'
        if is_zero and record is not None:
            state = 'verified' if record['outcome'] == 'solution_found' else 'refuted'
        if not is_zero:
            residual_reason = 'no_base_to_tcp_coupling'
            joint4_reason = 'no_base_to_tcp_coupling'
        elif record is None:
            residual_reason = 'no_recorded_seat_attempt'
            joint4_reason = 'no_recorded_seat_attempt'
        else:
            residual_reason = 'no_recorded_residual'
            joint4_reason = 'no_recorded_solution'
        joint4 = None
        if state == 'verified' and record['joint4_m'] is not None:
            joint4 = float(record['joint4_m'])
            joint4_reason = None
        placement['reach_state'] = state
        placement['seat_residual'] = {'position_m': None, 'orientation_rad': None}
        placement['predicted_joint4_m'] = joint4
        placement['clearance'] = {'predicted_m': None, 'state': 'unmeasured'}
        placement['unavailable_reason'] = {
            'seat_residual_position_m': residual_reason,
            'seat_residual_orientation_rad': residual_reason,
            'predicted_joint4_m': joint4_reason,
            'predicted_clearance_m': 'no_chassis_footprint_model'}
        key = (_REACH_ORDER[state],
               round(placement['target_in_base_frame']['distance_m'], 12),
               abs(offset[0]) + abs(offset[1]),
               abs(offset[2]),
               offset[0], offset[1], offset[2])
        ranked.append((key, placement))
    ranked.sort(key=lambda item: item[0])
    placements = [item[1] for item in ranked]
    verified = len([p for p in placements if p['reach_state'] == 'verified'])
    if record is None:
        verdict = 'no_verified_placement_within_bounds_unmeasured'
    elif verified:
        verdict = 'verified_at_current_placement'
    else:
        verdict = 'no_verified_placement_within_bounds_current_refuted'
    return {'verdict': verdict,
            'verified_placement_count': int(verified),
            'placements': placements}

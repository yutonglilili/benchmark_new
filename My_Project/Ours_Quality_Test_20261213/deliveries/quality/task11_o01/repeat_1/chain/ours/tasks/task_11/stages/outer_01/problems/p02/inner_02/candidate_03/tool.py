'''Candidate C: axis-vector placement plan with dot-product geometry and explicit interval wrap (plan only).'''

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
_DOC_TRANSLATION = 0.7071067811865475
_DOC_YAW = 0.7853981633974483
_STATE_ORDER = {'verified': 0, 'unverified': 1, 'refuted': 2}
_TIE = 1e-12
_COUPLING = 'no_base_to_tcp_coupling'
_NO_ATTEMPT = 'no_recorded_seat_attempt'
_NO_RESIDUAL = 'no_recorded_residual'
_NO_SOLUTION = 'no_recorded_solution'
_NO_FOOTPRINT = 'no_chassis_footprint_model'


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


def _ends(pair, low, high):
    values = _vector(pair, 2)
    if values is None:
        return (float(low), float(high))
    return (min(values), max(values))


def _wrap(angle):
    value = float(angle)
    out = math.atan2(math.sin(value), math.cos(value))
    if out <= -_PI:
        out = _PI
    return float(out)


def _cross(left, right):
    return [left[1] * right[2] - left[2] * right[1],
            left[2] * right[0] - left[0] * right[2],
            left[0] * right[1] - left[1] * right[0]]


def _rotate(quat, vector):
    w = quat[0]
    axis = [quat[1], quat[2], quat[3]]
    first = _cross(axis, vector)
    second = _cross(axis, first)
    return [vector[0] + 2.0 * (w * first[0] + second[0]),
            vector[1] + 2.0 * (w * first[1] + second[1]),
            vector[2] + 2.0 * (w * first[2] + second[2])]


def _left_matrix(quat):
    w, x, y, z = quat
    return [[w, -x, -y, -z],
            [x, w, -z, y],
            [y, z, w, -x],
            [z, -y, x, w]]


def _mat4_vec(matrix, vector):
    out = []
    for row in range(4):
        total = 0.0
        for column in range(4):
            total += matrix[row][column] * vector[column]
        out.append(total)
    return out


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
    specs = ((permitted.get('forward_m'), -_DOC_TRANSLATION, _DOC_TRANSLATION),
             (permitted.get('lateral_m'), -_DOC_TRANSLATION, _DOC_TRANSLATION),
             (permitted.get('delta_yaw_rad'), -_DOC_YAW, _DOC_YAW))
    grid = [(0.0, 0.0, 0.0)]
    for index, spec in enumerate(specs):
        pair, low, high = spec
        for value in _ends(pair, low, high):
            row = [0.0, 0.0, 0.0]
            row[index] = 0.0 if value == 0.0 else float(value)
            grid.append((row[0], row[1], row[2]))
    plan = []
    for candidate in grid:
        duplicate = False
        for kept in plan:
            if (abs(candidate[0] - kept[0]) <= _TIE
                    and abs(candidate[1] - kept[1]) <= _TIE
                    and abs(candidate[2] - kept[2]) <= _TIE):
                duplicate = True
                break
        if not duplicate:
            plan.append(candidate)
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
    base_x_world = [math.cos(yaw), math.sin(yaw), 0.0]
    base_y_world = [-math.sin(yaw), math.cos(yaw), 0.0]
    new_x = x + forward_m * base_x_world[0] + lateral_m * base_y_world[0]
    new_y = y + forward_m * base_x_world[1] + lateral_m * base_y_world[1]
    new_z = z
    new_yaw = _wrap(yaw + delta_yaw)
    cos_new = math.cos(new_yaw)
    sin_new = math.sin(new_yaw)
    base_x_new = [cos_new, sin_new, 0.0]
    base_y_new = [-sin_new, cos_new, 0.0]
    delta = [position[0] - new_x, position[1] - new_y, position[2] - new_z]
    local = [delta[0] * base_x_new[0] + delta[1] * base_x_new[1],
             delta[0] * base_y_new[0] + delta[1] * base_y_new[1],
             delta[2]]
    distance = math.sqrt(local[0] * local[0] + local[1] * local[1]
                         + local[2] * local[2])
    axis_world = _rotate(quaternion, [1.0, 0.0, 0.0])
    axis_forward = axis_world[0] * base_x_new[0] + axis_world[1] * base_x_new[1]
    axis_left = axis_world[0] * base_y_new[0] + axis_world[1] * base_y_new[1]
    if math.hypot(axis_forward, axis_left) <= 1e-12:
        heading = 0.0
    else:
        heading = _wrap(math.atan2(axis_left, axis_forward))
    half = 0.5 * new_yaw
    turn = [math.cos(half), 0.0, 0.0, -math.sin(half)]
    raw_w, raw_x, raw_y, raw_z = _mat4_vec(_left_matrix(turn), quaternion)
    norm = math.sqrt(raw_w * raw_w + raw_x * raw_x + raw_y * raw_y + raw_z * raw_z)
    if math.isfinite(norm) and norm > 1e-12:
        qw = raw_w / norm
        qx = raw_x / norm
        qy = raw_y / norm
        qz = raw_z / norm
    else:
        qw, qx, qy, qz = (1.0, 0.0, 0.0, 0.0)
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
        joint4 = None
        if state == 'verified' and record['joint4_m'] is not None:
            joint4 = float(record['joint4_m'])
            joint4_reason = None
        elif not is_zero:
            joint4_reason = _COUPLING
        elif record is None:
            joint4_reason = _NO_ATTEMPT
        else:
            joint4_reason = _NO_SOLUTION
        if not is_zero:
            residual_reason = _COUPLING
        elif record is None:
            residual_reason = _NO_ATTEMPT
        else:
            residual_reason = _NO_RESIDUAL
        placement['reach_state'] = state
        placement['seat_residual'] = {'position_m': None, 'orientation_rad': None}
        placement['predicted_joint4_m'] = joint4
        placement['clearance'] = {'predicted_m': None, 'state': 'unmeasured'}
        placement['unavailable_reason'] = {
            'seat_residual_position_m': residual_reason,
            'seat_residual_orientation_rad': residual_reason,
            'predicted_joint4_m': joint4_reason,
            'predicted_clearance_m': _NO_FOOTPRINT}
        key = (_STATE_ORDER[state],
               round(placement['target_in_base_frame']['distance_m'], 12),
               abs(offset[0]) + abs(offset[1]),
               abs(offset[2]),
               offset[0], offset[1], offset[2])
        ranked.append((key, placement))
    ranked.sort(key=lambda item: item[0])
    placements = [item[1] for item in ranked]
    verified = 0
    for placement in placements:
        if placement['reach_state'] == 'verified':
            verified += 1
    if record is None:
        verdict = 'no_verified_placement_within_bounds_unmeasured'
    elif verified > 0:
        verdict = 'verified_at_current_placement'
    else:
        verdict = 'no_verified_placement_within_bounds_current_refuted'
    return {'verdict': verdict,
            'verified_placement_count': int(verified),
            'placements': placements}

'''Candidate A: quaternion-algebra base-placement plan (plan only, never a motion claim).'''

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
_DOC_FORWARD = 0.7071067811865475
_DOC_LATERAL = 0.7071067811865475
_DOC_YAW = 0.7853981633974483
_REACH_ORDER = {'verified': 0, 'unverified': 1, 'refuted': 2}
_COUPLING = 'no_base_to_tcp_coupling'
_NO_ATTEMPT = 'no_recorded_seat_attempt'
_NO_RESIDUAL = 'no_recorded_residual'
_NO_SOLUTION = 'no_recorded_solution'
_NO_FOOTPRINT = 'no_chassis_footprint_model'


def _finite(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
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


def _bounded(pair, low, high):
    values = _vector(pair, 2)
    if values is None:
        return (float(low), float(high))
    return (min(values), max(values))


def _clean(value):
    return 0.0 if value == 0.0 else float(value)


def _wrap(angle):
    out = math.atan2(math.sin(angle), math.cos(angle))
    if out <= -_PI:
        out = _PI
    return float(out)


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
    forward = _bounded(permitted.get('forward_m'), -_DOC_FORWARD, _DOC_FORWARD)
    lateral = _bounded(permitted.get('lateral_m'), -_DOC_LATERAL, _DOC_LATERAL)
    yaw = _bounded(permitted.get('delta_yaw_rad'), -_DOC_YAW, _DOC_YAW)
    ladder = ((0.0, 0.0, 0.0),
              (forward[1], 0.0, 0.0),
              (forward[0], 0.0, 0.0),
              (0.0, lateral[1], 0.0),
              (0.0, lateral[0], 0.0),
              (0.0, 0.0, yaw[1]),
              (0.0, 0.0, yaw[0]))
    plan = []
    seen = set()
    for forward_m, lateral_m, delta_yaw in ladder:
        offset = (_clean(forward_m), _clean(lateral_m), _clean(delta_yaw))
        key = (round(offset[0], 6), round(offset[1], 6), round(offset[2], 6))
        if key in seen:
            continue
        seen.add(key)
        plan.append(offset)
    return plan


def _quat_mult(left, right):
    lw, lx, ly, lz = left
    rw, rx, ry, rz = right
    return [lw * rw - lx * rx - ly * ry - lz * rz,
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw]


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
    cos_yaw = math.cos(yaw)
    sin_yaw = math.sin(yaw)
    new_x = x + forward_m * cos_yaw - lateral_m * sin_yaw
    new_y = y + forward_m * sin_yaw + lateral_m * cos_yaw
    new_z = z
    new_yaw = _wrap(yaw + delta_yaw)
    dx = position[0] - new_x
    dy = position[1] - new_y
    dz = position[2] - new_z
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    cos_new = math.cos(new_yaw)
    sin_new = math.sin(new_yaw)
    local = [cos_new * dx + sin_new * dy,
             -sin_new * dx + cos_new * dy,
             dz]
    half = -0.5 * new_yaw
    turn = [math.cos(half), 0.0, 0.0, math.sin(half)]
    qw, qx, qy, qz = _quat_mult(turn, quaternion)
    axis_x = 1.0 - 2.0 * (qy * qy + qz * qz)
    axis_y = 2.0 * (qx * qy + qw * qz)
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


def _residual_reason(is_zero, record):
    if not is_zero:
        return _COUPLING
    if record is None:
        return _NO_ATTEMPT
    return _NO_RESIDUAL


def _joint4_reason(is_zero, record):
    if not is_zero:
        return _COUPLING
    if record is None:
        return _NO_ATTEMPT
    return _NO_SOLUTION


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
        joint4_reason = _joint4_reason(is_zero, record)
        if state == 'verified' and record['joint4_m'] is not None:
            joint4 = float(record['joint4_m'])
            joint4_reason = None
        residual_reason = _residual_reason(is_zero, record)
        placement['reach_state'] = state
        placement['seat_residual'] = {'position_m': None, 'orientation_rad': None}
        placement['predicted_joint4_m'] = joint4
        placement['clearance'] = {'predicted_m': None, 'state': 'unmeasured'}
        placement['unavailable_reason'] = {
            'seat_residual_position_m': residual_reason,
            'seat_residual_orientation_rad': residual_reason,
            'predicted_joint4_m': joint4_reason,
            'predicted_clearance_m': _NO_FOOTPRINT}
        key = (_REACH_ORDER[state],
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

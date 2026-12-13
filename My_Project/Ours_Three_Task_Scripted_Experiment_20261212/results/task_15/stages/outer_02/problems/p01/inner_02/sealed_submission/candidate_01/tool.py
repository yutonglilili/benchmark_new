import math

REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5
EPS = 1e-9


def _finite(value):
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
        if len(value) != size:
            return None
    except TypeError:
        return None
    out = []
    for item in value:
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return out


def _normalized(quat):
    if quat is None:
        return None
    norm = math.sqrt(sum(item * item for item in quat))
    if norm <= 1e-12:
        return None
    return [item / norm for item in quat]


def _base_pose(value):
    if not isinstance(value, dict):
        return None
    pose = {}
    for key in ('x', 'y', 'z', 'yaw_rad'):
        number = _finite(value.get(key))
        if number is None:
            return None
        pose[key] = number
    return pose


def _truth(value):
    if isinstance(value, str):
        return False
    return bool(value)


def _approach(quat):
    x, y, z, w = quat
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + w * z),
            2.0 * (x * z - w * y))


def _base_frame(target, base):
    if target is None or base is None:
        return None
    dx = target[0] - base['x']
    dy = target[1] - base['y']
    cosine = math.cos(base['yaw_rad'])
    sine = math.sin(base['yaw_rad'])
    forward = cosine * dx + sine * dy
    lateral = -sine * dx + cosine * dy
    return {'forward': forward,
            'lateral': lateral,
            'radius': math.hypot(forward, lateral),
            'height': target[2] - base['z']}


def _lift(value):
    joint = _finite(value)
    if joint is None:
        return None, 'joint_state_unavailable'
    if joint < -JOINT4_RANGE_TOL_M - EPS or joint > JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS:
        return None, 'joint4_out_of_range'
    return max(0.0, JOINT4_MAX_M - joint), None


def _envelope(radius, height, remaining):
    if radius is None or height is None:
        return None
    if radius > REACH_MAX_M + EPS:
        return 'beyond_max_reach'
    if radius < REACH_MIN_M - EPS:
        return 'inside_min_reach'
    if height < TCP_MIN_ABOVE_BASE_M - EPS:
        return 'below_min_tcp_height'
    if remaining is not None and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS:
        return 'joint4_headroom_insufficient'
    return None


def _probe_of(value):
    if not isinstance(value, dict):
        return None
    status = value.get('status')
    if status not in ('found', 'not_found', 'unavailable'):
        return None
    fields = {}
    for key in ('position_error_m', 'orientation_error_deg'):
        raw = value.get(key)
        if raw is None:
            fields[key] = (None, 'missing')
            continue
        number = _finite(raw)
        if number is None or number < 0.0:
            fields[key] = (None, 'invalid')
        else:
            fields[key] = (number, 'ok')
    return {'status': status, 'fields': fields}


def _residual(probe, key):
    if probe is None or probe['status'] != 'found':
        return None, 'pose_probe_unavailable'
    number, state = probe['fields'][key]
    if state == 'missing':
        return None, 'probe_residual_not_reported'
    if state == 'invalid':
        return None, 'probe_residual_invalid'
    return number, None


def _limits(data):
    raw = data.get('correction_limits')
    raw = raw if isinstance(raw, dict) else {}
    return _finite(raw.get('base_translation_max_m')), _finite(raw.get('min_inset_depth_m'))


def _base_shift(target, frame, violation, budget):
    if target is None or frame is None:
        return None
    radius = frame['radius']
    if radius <= EPS:
        return None
    bound = REACH_MAX_M if violation == 'beyond_max_reach' else REACH_MIN_M
    step = abs(radius - bound)
    sign = 1.0 if radius > bound else -1.0
    unit_forward = frame['forward'] / radius
    unit_lateral = frame['lateral'] / radius
    within = budget is not None and step <= budget + EPS
    return {'kind': 'base_translation',
            'base_translation_robot_m': [sign * step * unit_forward, sign * step * unit_lateral],
            'retract_along_approach_m': None,
            'resulting_target_position_world_m': [target[0], target[1], target[2]],
            'resulting_radius_m': bound,
            'within_limits': bool(within)}


def _retract(target, quat, base, violation, inset, min_depth):
    if violation != 'beyond_max_reach':
        return None
    if target is None or quat is None or base is None:
        return None
    ax, ay, az = _approach(quat)
    horizontal_sq = ax * ax + ay * ay
    if horizontal_sq < MIN_APPROACH_HORIZONTAL * MIN_APPROACH_HORIZONTAL - EPS:
        return None
    rel_x = target[0] - base['x']
    rel_y = target[1] - base['y']
    projection = rel_x * ax + rel_y * ay
    if projection <= 0.0:
        return None
    norm_sq = rel_x * rel_x + rel_y * rel_y
    discriminant = projection * projection - horizontal_sq * (norm_sq - REACH_MAX_M * REACH_MAX_M)
    if discriminant < 0.0:
        if discriminant < -EPS:
            return None
        discriminant = 0.0
    travel = (projection - math.sqrt(discriminant)) / horizontal_sq
    if travel <= 0.0:
        return None
    if inset is not None and min_depth is not None:
        within = travel <= max(0.0, inset - min_depth) + EPS
    else:
        within = False
    position = [target[0] - travel * ax, target[1] - travel * ay, target[2] - travel * az]
    return {'kind': 'approach_retract',
            'base_translation_robot_m': None,
            'retract_along_approach_m': travel,
            'resulting_target_position_world_m': position,
            'resulting_radius_m': REACH_MAX_M,
            'within_limits': bool(within)}


def _choose(candidates, payload_held):
    if payload_held is True:
        order = ('approach_retract', 'base_translation')
    else:
        order = ('base_translation', 'approach_retract')
    ordered = [candidates[name] for name in order if candidates.get(name) is not None]
    for candidate in ordered:
        if candidate['within_limits']:
            return candidate
    return ordered[0] if ordered else None


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    target = _vector(data.get('target_position_world_m'), 3)
    quat_raw = _vector(data.get('target_quaternion_xyzw'), 4)
    quat = _normalized(quat_raw)
    base = _base_pose(data.get('base'))
    frame = _base_frame(target, base)
    radius = frame['radius'] if frame is not None else None
    height = frame['height'] if frame is not None else None
    if target is None:
        frame_reason = 'target_position_unavailable'
    elif base is None:
        frame_reason = 'base_pose_unavailable'
    else:
        frame_reason = None

    remaining, joint_reason = _lift(data.get('joint4_position_m'))
    violation = _envelope(radius, height, remaining)
    inset = _finite(data.get('commanded_inset_depth_m'))
    budget, min_depth = _limits(data)

    candidates = {}
    if violation in ('beyond_max_reach', 'inside_min_reach'):
        candidates['base_translation'] = _base_shift(target, frame, violation, budget)
        candidates['approach_retract'] = _retract(target, quat, base, violation, inset, min_depth)
    correction = _choose(candidates, _truth(data.get('payload_held')))

    probe = _probe_of(data.get('pose_probe'))
    probe_status = probe['status'] if probe is not None else 'unavailable'
    residual_position, position_reason = _residual(probe, 'position_error_m')
    residual_orientation, orientation_reason = _residual(probe, 'orientation_error_deg')

    if violation in ('beyond_max_reach', 'inside_min_reach'):
        if correction is not None and correction['within_limits']:
            status = 'correction_required'
        else:
            status = 'infeasible'
    elif violation is not None:
        status = 'infeasible'
    elif target is None or quat is None or base is None:
        status = 'unknown'
    elif remaining is None:
        status = 'unknown'
    elif probe_status == 'unavailable':
        status = 'unknown'
    elif probe_status == 'not_found':
        status = 'infeasible'
    else:
        status = 'feasible'

    if violation is not None:
        binding = violation
    elif status == 'infeasible':
        binding = 'pose_probe_not_found'
    else:
        binding = None

    reachable = None
    if status == 'feasible':
        reachable = {'position_world_m': [target[0], target[1], target[2]],
                     'quaternion_xyzw': list(quat_raw)}

    if status == 'feasible':
        reachable_reason = None
    elif target is None or quat is None:
        reachable_reason = 'target_pose_unavailable'
    elif base is None:
        reachable_reason = 'base_pose_unavailable'
    elif violation is not None:
        reachable_reason = 'envelope_violation'
    elif remaining is None:
        reachable_reason = 'joint_state_unavailable'
    elif probe_status == 'unavailable':
        reachable_reason = 'pose_probe_unavailable'
    else:
        reachable_reason = 'pose_probe_not_found'

    return {
        'status': status,
        'binding_limit': binding,
        'joint4_travel_remaining_m': remaining,
        'target_radius_m': radius,
        'tcp_height_above_base_m': height,
        'reachable_pose': reachable,
        'residual_position_error_m': residual_position,
        'residual_orientation_error_deg': residual_orientation,
        'correction': correction,
        'unavailable_reason': {
            'target_radius_m': frame_reason,
            'tcp_height_above_base_m': frame_reason,
            'joint4_travel_remaining_m': joint_reason,
            'reachable_pose': reachable_reason,
            'residual_position_error_m': position_reason,
            'residual_orientation_error_deg': orientation_reason,
            'correction': None if correction is not None else 'no_admissible_correction',
        },
    }

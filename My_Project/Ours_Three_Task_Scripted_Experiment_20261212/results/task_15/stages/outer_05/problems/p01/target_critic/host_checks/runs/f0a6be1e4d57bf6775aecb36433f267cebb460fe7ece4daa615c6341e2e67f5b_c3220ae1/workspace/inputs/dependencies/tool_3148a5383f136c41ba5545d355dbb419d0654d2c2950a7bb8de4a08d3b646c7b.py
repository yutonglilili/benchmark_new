import math

REACH_MIN_M = 0.10
REACH_MAX_M = 0.65
ARM_MAX_ABOVE_BASE_M = 0.35
TCP_MIN_ABOVE_BASE_M = 0.02
JOINT4_MAX_M = 0.46
JOINT4_RANGE_TOL_M = 0.001
MIN_APPROACH_HORIZONTAL = 0.5
EPS = 1e-9


def _as_number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _as_list(value, length):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != length:
        return None
    numbers = [_as_number(item) for item in items]
    if any(number is None for number in numbers):
        return None
    return numbers


def _truth(value):
    if isinstance(value, str):
        return False
    return bool(value)


def _to_robot_frame(dx, dy, yaw_rad):
    cosine = math.cos(yaw_rad)
    sine = math.sin(yaw_rad)
    return cosine * dx + sine * dy, -sine * dx + cosine * dy


def _approach_column(quat):
    x, y, z, w = quat
    return (1.0 - 2.0 * (y * y + z * z),
            2.0 * (x * y + w * z),
            2.0 * (x * z - w * y))


def _envelope_rules(radius, height, remaining):
    return (
        ('beyond_max_reach', radius is not None and radius > REACH_MAX_M + EPS),
        ('inside_min_reach', radius is not None and radius < REACH_MIN_M - EPS),
        ('below_min_tcp_height', height is not None and height < TCP_MIN_ABOVE_BASE_M - EPS),
        ('joint4_headroom_insufficient', height is not None and remaining is not None
         and height > ARM_MAX_ABOVE_BASE_M + remaining + EPS),
    )


def _binding(radius, height, remaining):
    for name, holds in _envelope_rules(radius, height, remaining):
        if holds:
            return name
    return None


def _correction_options(target, quat, base, forward, lateral, radius, violation,
                        budget, min_depth, inset):
    options = {}
    if violation not in ('beyond_max_reach', 'inside_min_reach'):
        return options
    bound = REACH_MAX_M if violation == 'beyond_max_reach' else REACH_MIN_M
    if target is not None and radius is not None and radius > EPS:
        step = abs(radius - bound)
        sign = 1.0 if radius > bound else -1.0
        options['base_translation'] = {
            'kind': 'base_translation',
            'base_translation_robot_m': [sign * step * forward / radius,
                                         sign * step * lateral / radius],
            'retract_along_approach_m': None,
            'resulting_target_position_world_m': [target[0], target[1], target[2]],
            'resulting_radius_m': bound,
            'within_limits': bool(budget is not None and step <= budget + EPS),
        }
    if (violation == 'beyond_max_reach' and target is not None
            and quat is not None and base is not None):
        ax, ay, az = _approach_column(quat)
        horizontal_sq = ax * ax + ay * ay
        rel_x = target[0] - base['x']
        rel_y = target[1] - base['y']
        projection = rel_x * ax + rel_y * ay
        discriminant = projection * projection - horizontal_sq * (
            rel_x * rel_x + rel_y * rel_y - REACH_MAX_M * REACH_MAX_M)
        travel = None
        if (horizontal_sq >= MIN_APPROACH_HORIZONTAL * MIN_APPROACH_HORIZONTAL - EPS
                and projection > 0.0 and discriminant >= -EPS):
            candidate = (projection - math.sqrt(max(0.0, discriminant))) / horizontal_sq
            if candidate > 0.0:
                travel = candidate
        if travel is not None:
            within = False
            if inset is not None and min_depth is not None:
                within = travel <= max(0.0, inset - min_depth) + EPS
            options['approach_retract'] = {
                'kind': 'approach_retract',
                'base_translation_robot_m': None,
                'retract_along_approach_m': travel,
                'resulting_target_position_world_m': [target[0] - travel * ax,
                                                      target[1] - travel * ay,
                                                      target[2] - travel * az],
                'resulting_radius_m': REACH_MAX_M,
                'within_limits': bool(within),
            }
    return options


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    target = _as_list(data.get('target_position_world_m'), 3)
    quat_raw = _as_list(data.get('target_quaternion_xyzw'), 4)
    quat = None
    if quat_raw is not None:
        norm = math.sqrt(sum(value * value for value in quat_raw))
        if norm > 1e-12:
            quat = [value / norm for value in quat_raw]

    base = None
    raw_base = data.get('base')
    if isinstance(raw_base, dict):
        values = [_as_number(raw_base.get(key)) for key in ('x', 'y', 'z', 'yaw_rad')]
        if all(value is not None for value in values):
            base = dict(zip(('x', 'y', 'z', 'yaw_rad'), values))

    forward = None
    lateral = None
    radius = None
    height = None
    if target is not None and base is not None:
        forward, lateral = _to_robot_frame(target[0] - base['x'],
                                           target[1] - base['y'],
                                           base['yaw_rad'])
        radius = math.hypot(forward, lateral)
        height = target[2] - base['z']

    if target is None:
        frame_reason = 'target_position_unavailable'
    elif base is None:
        frame_reason = 'base_pose_unavailable'
    else:
        frame_reason = None

    remaining = None
    joint_reason = 'joint_state_unavailable'
    joint = _as_number(data.get('joint4_position_m'))
    if joint is not None:
        if joint < -JOINT4_RANGE_TOL_M - EPS or joint > JOINT4_MAX_M + JOINT4_RANGE_TOL_M + EPS:
            joint_reason = 'joint4_out_of_range'
        else:
            remaining = max(0.0, JOINT4_MAX_M - joint)
            joint_reason = None

    violation = _binding(radius, height, remaining)

    limits = data.get('correction_limits')
    limits = limits if isinstance(limits, dict) else {}
    budget = _as_number(limits.get('base_translation_max_m'))
    min_depth = _as_number(limits.get('min_inset_depth_m'))
    inset = _as_number(data.get('commanded_inset_depth_m'))

    options = _correction_options(target, quat, base, forward, lateral, radius, violation,
                                  budget, min_depth, inset)
    if _truth(data.get('payload_held')):
        order = ('approach_retract', 'base_translation')
    else:
        order = ('base_translation', 'approach_retract')
    ordered = [options[key] for key in order if key in options]
    correction = None
    for option in ordered:
        if option['within_limits']:
            correction = option
            break
    if correction is None and ordered:
        correction = ordered[0]

    probe_status = 'unavailable'
    residual_states = {'position_error_m': (None, 'missing'),
                       'orientation_error_deg': (None, 'missing')}
    raw_probe = data.get('pose_probe')
    if isinstance(raw_probe, dict) and raw_probe.get('status') in ('found', 'not_found', 'unavailable'):
        probe_status = raw_probe['status']
        for key in ('position_error_m', 'orientation_error_deg'):
            raw = raw_probe.get(key)
            if raw is None:
                continue
            number = _as_number(raw)
            if number is None or number < 0.0:
                residual_states[key] = (None, 'invalid')
            else:
                residual_states[key] = (number, 'ok')

    def residual(key):
        if probe_status != 'found':
            return None, 'pose_probe_unavailable'
        number, state = residual_states[key]
        if state == 'missing':
            return None, 'probe_residual_not_reported'
        if state == 'invalid':
            return None, 'probe_residual_invalid'
        return number, None

    residual_position, position_reason = residual('position_error_m')
    residual_orientation, orientation_reason = residual('orientation_error_deg')

    if violation in ('beyond_max_reach', 'inside_min_reach'):
        if correction is not None and correction['within_limits']:
            status = 'correction_required'
        else:
            status = 'infeasible'
    elif violation is not None:
        status = 'infeasible'
    elif target is None or quat is None or base is None or remaining is None:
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

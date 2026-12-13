import math

_BOUNDS_FALLBACK = (0.0, 0.46)
_LIFT_FALLBACK = 0.10
_ORIENTATION_TOL_FALLBACK = 0.017453292519943295
_TRANSVERSE_TOL_FALLBACK = 0.001
_JOINT4_TOL_FALLBACK = 1e-06
_SLAB_FALLBACK = 0.01
_CLOSING_KEYS = ('closing_width_m', 'closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status')
_JOINT4_LIMITATIONS = ('joint4_state_unavailable', 'current_tcp_unavailable', 'grasp_position_unavailable')


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _sequence(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _tuple_of(value, count):
    items = _sequence(value)
    if items is None or len(items) != count:
        return None
    numbers = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def _setting(value, fallback):
    number = _finite(value)
    return fallback if number is None else number


def _unit_quaternion(value):
    raw = _tuple_of(value, 4)
    if raw is None:
        return None
    x, y, z, w = raw
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm <= 0.0:
        return None
    return (x / norm, y / norm, z / norm, w / norm)


def _rotation_axes(quaternion):
    x, y, z, w = quaternion
    approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return approach, closing


def _shortest_angle(first, second):
    dot = abs(first[0] * second[0] + first[1] * second[1] + first[2] * second[2] + first[3] * second[3])
    if dot > 1.0:
        dot = 1.0
    return 2.0 * math.acos(dot)


def _point_cloud(value):
    items = _sequence(value)
    if items is None or len(items) == 0:
        return None
    points = []
    for item in items:
        point = _tuple_of(item, 3)
        if point is not None:
            points.append(point)
    return points


class _Lift(object):
    def __init__(self, joints, index, bounds):
        pair = _tuple_of(bounds, 2)
        upper = pair[1] if pair is not None else _BOUNDS_FALLBACK[1]
        self.position = None
        self.travel = None
        self.reason = 'joint_state_unavailable'
        values = _sequence(joints)
        if values is None or len(values) != 20:
            return
        if isinstance(index, bool) or not isinstance(index, int):
            return
        if index < 0 or index >= len(values):
            return
        position = _finite(values[index])
        if position is None:
            self.reason = 'joint4_not_finite'
            return
        self.position = position
        self.travel = upper - position
        self.reason = None


def _closing(points, grasp, axes, slab, finger_span):
    result = {'width': None, 'sigma': None, 'shortfall': None, 'status': 'unknown', 'used': 0,
              'reasons': dict((key, None) for key in _CLOSING_KEYS)}
    if points is None:
        gate = 'object_cloud_missing'
    elif grasp is None:
        gate = 'grasp_position_unavailable'
    elif axes is None:
        gate = 'closing_axis_unavailable'
    else:
        gate = None
    if gate is not None:
        for key in _CLOSING_KEYS:
            result['reasons'][key] = gate
        return result
    approach, closing_axis = axes
    offsets = []
    for point in points:
        dx = point[0] - grasp[0]
        dy = point[1] - grasp[1]
        dz = point[2] - grasp[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            offsets.append(dx * closing_axis[0] + dy * closing_axis[1] + dz * closing_axis[2])
    used = len(offsets)
    result['used'] = used
    if used == 0:
        for key in _CLOSING_KEYS:
            result['reasons'][key] = 'object_cloud_too_sparse_at_grasp_plane'
        return result
    width = max(offsets) - min(offsets)
    result['width'] = width
    if used < 2:
        for key in ('closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status'):
            result['reasons'][key] = 'too_few_points_for_sigma'
        return result
    mean = sum(offsets) / used
    accumulated = 0.0
    for value in offsets:
        delta = value - mean
        accumulated += delta * delta
    variance = accumulated / (used - 1)
    result['sigma'] = 2.0 * math.sqrt(variance) / math.sqrt(used)
    if finger_span is None:
        for key in ('closing_span_shortfall_m', 'closing_status'):
            result['reasons'][key] = 'finger_span_setting_unavailable'
        return result
    shortfall = width - finger_span
    result['shortfall'] = shortfall
    result['status'] = 'exceeded' if shortfall > 0.0 else 'ok'
    return result


def _record(item, position, context):
    entry = item if isinstance(item, dict) else {}
    index = entry.get('candidate_index')
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        index = position
    pregrasp = _tuple_of(entry.get('pregrasp_position_m'), 3)
    grasp = _tuple_of(entry.get('grasp_position_m'), 3)
    pregrasp_q = _unit_quaternion(entry.get('pregrasp_quaternion_xyzw'))
    grasp_q = _unit_quaternion(entry.get('grasp_quaternion_xyzw'))
    lift = context['lift']
    tcp = context['tcp']
    reasons = {}
    if pregrasp is None:
        transverse = None
        reasons['approach_transverse_m'] = 'pregrasp_position_unavailable'
    elif grasp is None:
        transverse = None
        reasons['approach_transverse_m'] = 'grasp_position_unavailable'
    else:
        transverse = math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
        reasons['approach_transverse_m'] = None
    if pregrasp_q is None:
        orientation = None
        reasons['approach_orientation_change_rad'] = 'pregrasp_quaternion_unavailable'
    elif grasp_q is None:
        orientation = None
        reasons['approach_orientation_change_rad'] = 'grasp_quaternion_unavailable'
    else:
        orientation = _shortest_angle(pregrasp_q, grasp_q)
        reasons['approach_orientation_change_rad'] = None
    if transverse is None or orientation is None:
        arm_motion = None
        reasons['arm_motion_required'] = 'approach_geometry_unavailable'
    else:
        arm_motion = bool(transverse > context['transverse_tol'] or orientation > context['orientation_tol'])
        reasons['arm_motion_required'] = None
    if grasp is None:
        rise = None
        reasons['required_joint4_rise_m'] = 'grasp_position_unavailable'
    elif tcp is None:
        rise = None
        reasons['required_joint4_rise_m'] = 'current_tcp_unavailable'
    else:
        rise = grasp[2] + context['postgrasp_lift'] - tcp[2]
        reasons['required_joint4_rise_m'] = None
    if rise is None:
        shortfall = None
        reasons['joint4_shortfall_m'] = reasons['required_joint4_rise_m']
    elif lift.travel is None:
        shortfall = None
        reasons['joint4_shortfall_m'] = lift.reason
    else:
        shortfall = max(0.0, rise - lift.travel)
        reasons['joint4_shortfall_m'] = None
    reasons['joint_limit_clamp'] = 'no_public_joint_target'
    reasons['needs_plan_beyond_step_budget'] = 'no_public_step_travel_model'
    axes = _rotation_axes(grasp_q) if grasp_q is not None else None
    closing = _closing(context['cloud'], grasp, axes, context['slab'], context['finger_span'])
    reasons.update(closing['reasons'])
    if shortfall is not None and shortfall > context['joint4_tol']:
        status = 'unrealizable'
        limitation = 'joint4_travel_exceeded'
    elif closing['status'] == 'exceeded':
        status = 'unrealizable'
        limitation = 'closing_span_exceeded'
    elif shortfall is None:
        status = 'unknown'
        limitation = reasons['joint4_shortfall_m']
        if limitation not in _JOINT4_LIMITATIONS:
            limitation = 'joint4_state_unavailable'
    else:
        status = 'realizable'
        limitation = 'none'
    return {
        'candidate_index': index,
        'approach_status': status,
        'binding_limitation': limitation,
        'approach_transverse_m': transverse,
        'approach_orientation_change_rad': orientation,
        'arm_motion_required': arm_motion,
        'required_joint4_rise_m': rise,
        'joint4_shortfall_m': shortfall,
        'joint_limit_clamp': None,
        'closing_width_m': closing['width'],
        'closing_width_sigma_m': closing['sigma'],
        'closing_span_shortfall_m': closing['shortfall'],
        'closing_status': closing['status'],
        'closing_points_used': closing['used'],
        'needs_plan_beyond_step_budget': None,
        'unavailable_reason': reasons,
    }


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    if isinstance(data.get('inputs'), dict) and 'candidates' not in data:
        data = data['inputs']
    finger_span = _finite(data.get('finger_span_max_m'))
    if finger_span is not None and finger_span < 0.0:
        finger_span = None
    lift = _Lift(data.get('joints_20d'), data.get('joint4_index'), data.get('joint4_bounds_m'))
    context = {
        'lift': lift,
        'tcp': _tuple_of(data.get('current_tcp_position_m'), 3),
        'cloud': _point_cloud(data.get('object_points')),
        'postgrasp_lift': _setting(data.get('postgrasp_lift_m'), _LIFT_FALLBACK),
        'orientation_tol': _setting(data.get('orientation_tolerance_rad'), _ORIENTATION_TOL_FALLBACK),
        'transverse_tol': _setting(data.get('transverse_tolerance_m'), _TRANSVERSE_TOL_FALLBACK),
        'joint4_tol': _setting(data.get('joint4_margin_tolerance_m'), _JOINT4_TOL_FALLBACK),
        'slab': _setting(data.get('grasp_plane_slab_m'), _SLAB_FALLBACK),
        'finger_span': finger_span,
    }
    raw = data.get('candidates')
    if not isinstance(raw, (list, tuple)):
        raw = []
    records = [_record(item, position, context) for position, item in enumerate(raw)]
    budget = data.get('step_budget_steps')
    if isinstance(budget, bool):
        budget = None
    elif isinstance(budget, float):
        budget = int(budget) if (math.isfinite(budget) and float(budget).is_integer()) else None
    elif not isinstance(budget, int):
        budget = None
    return {
        'n_candidates': len(records),
        'joint4_position_m': lift.position,
        'joint4_travel_remaining_m': lift.travel,
        'joint4_at_upper_bound': None if lift.travel is None else bool(lift.travel <= context['joint4_tol']),
        'step_budget_steps': budget,
        'unavailable_reason': {
            'joint4_position_m': lift.reason,
            'joint4_travel_remaining_m': lift.reason,
            'joint4_at_upper_bound': lift.reason,
            'step_budget_steps': None if budget is not None else 'caller_step_budget_unavailable',
        },
        'candidates': records,
    }

import math

_DEFAULTS = {
    'joint4_bounds_m': (0.0, 0.46),
    'postgrasp_lift_m': 0.10,
    'orientation_tolerance_rad': 0.017453292519943295,
    'transverse_tolerance_m': 0.001,
    'joint4_margin_tolerance_m': 1e-06,
    'grasp_plane_slab_m': 0.01,
}
_CLOSING_FIELDS = ('closing_width_m', 'closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status')
_JOINT4_LIMITATIONS = ('joint4_state_unavailable', 'current_tcp_unavailable', 'grasp_position_unavailable')


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _seq(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _vector(value, size):
    items = _seq(value)
    if items is None or len(items) != size:
        return None
    numbers = []
    for item in items:
        number = _finite(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _quaternion(value):
    numbers = _vector(value, 4)
    if numbers is None:
        return None
    norm = math.sqrt(sum(component * component for component in numbers))
    if norm <= 0.0:
        return None
    return [component / norm for component in numbers]


def _columns(quaternion):
    x, y, z, w = quaternion
    approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return approach, closing


def _relative_angle(first, second):
    ax, ay, az, aw = first
    bx, by, bz, bw = second
    w = aw * bw + ax * bx + ay * by + az * bz
    x = -aw * bx + ax * bw - ay * bz + az * by
    y = -aw * by + ax * bz + ay * bw - az * bx
    z = -aw * bz - ax * by + ay * bx + az * bw
    vector_norm = math.sqrt(x * x + y * y + z * z)
    return 2.0 * math.atan2(vector_norm, abs(w))


def _cloud(value):
    items = _seq(value)
    if items is None or len(items) == 0:
        return None
    points = []
    for item in items:
        point = _vector(item, 3)
        if point is not None:
            points.append(point)
    return points


def _transverse_pair(pregrasp, grasp):
    if pregrasp is None:
        return None, 'pregrasp_position_unavailable'
    if grasp is None:
        return None, 'grasp_position_unavailable'
    return math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1]), None


def _rotation_pair(pregrasp_q, grasp_q):
    if pregrasp_q is None:
        return None, 'pregrasp_quaternion_unavailable'
    if grasp_q is None:
        return None, 'grasp_quaternion_unavailable'
    return _relative_angle(pregrasp_q, grasp_q), None


def _rise_pair(grasp, tcp, lift_m):
    if grasp is None:
        return None, 'grasp_position_unavailable'
    if tcp is None:
        return None, 'current_tcp_unavailable'
    return grasp[2] + lift_m - tcp[2], None


def _shortfall_pair(rise_pair, travel, travel_reason):
    rise, rise_reason = rise_pair
    if rise is None:
        return None, rise_reason
    if travel is None:
        return None, travel_reason
    return max(0.0, rise - travel), None


def _closing(points, grasp, grasp_q, slab, finger_span):
    fields = dict((name, (None, None)) for name in _CLOSING_FIELDS)
    used = 0
    if points is None:
        gate = 'object_cloud_missing'
    elif grasp is None:
        gate = 'grasp_position_unavailable'
    elif grasp_q is None:
        gate = 'closing_axis_unavailable'
    else:
        gate = None
    if gate is not None:
        for name in _CLOSING_FIELDS:
            fields[name] = (None, gate)
        return fields, used
    approach, closing_axis = _columns(grasp_q)
    offsets = []
    for point in points:
        dx = point[0] - grasp[0]
        dy = point[1] - grasp[1]
        dz = point[2] - grasp[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            offsets.append(dx * closing_axis[0] + dy * closing_axis[1] + dz * closing_axis[2])
    used = len(offsets)
    if used == 0:
        for name in _CLOSING_FIELDS:
            fields[name] = (None, 'object_cloud_too_sparse_at_grasp_plane')
        return fields, used
    width = max(offsets) - min(offsets)
    fields['closing_width_m'] = (width, None)
    if used < 2:
        for name in ('closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status'):
            fields[name] = (None, 'too_few_points_for_sigma')
        return fields, used
    mean = math.fsum(offsets) / used
    spread = math.fsum((value - mean) ** 2 for value in offsets) / (used - 1)
    fields['closing_width_sigma_m'] = (2.0 * math.sqrt(spread) / math.sqrt(used), None)
    if finger_span is None:
        for name in ('closing_span_shortfall_m', 'closing_status'):
            fields[name] = (None, 'finger_span_setting_unavailable')
        return fields, used
    shortfall = width - finger_span
    fields['closing_span_shortfall_m'] = (shortfall, None)
    fields['closing_status'] = ('exceeded' if shortfall > 0.0 else 'ok', None)
    return fields, used


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    if isinstance(data.get('inputs'), dict) and 'candidates' not in data:
        data = data['inputs']
    bounds = _vector(data.get('joint4_bounds_m'), 2)
    upper = bounds[1] if bounds is not None else _DEFAULTS['joint4_bounds_m'][1]
    joints = _seq(data.get('joints_20d'))
    index = data.get('joint4_index')
    lift_position = None
    lift_travel = None
    lift_reason = 'joint_state_unavailable'
    if joints is not None and len(joints) == 20:
        if isinstance(index, int) and not isinstance(index, bool) and 0 <= index < 20:
            value = _finite(joints[index])
            if value is None:
                lift_reason = 'joint4_not_finite'
            else:
                lift_position = value
                lift_travel = upper - value
                lift_reason = None
    span = _finite(data.get('finger_span_max_m'))
    if span is not None and span < 0.0:
        span = None
    lift_m = _finite(data.get('postgrasp_lift_m'))
    if lift_m is None:
        lift_m = _DEFAULTS['postgrasp_lift_m']
    orientation_tol = _finite(data.get('orientation_tolerance_rad'))
    if orientation_tol is None:
        orientation_tol = _DEFAULTS['orientation_tolerance_rad']
    transverse_tol = _finite(data.get('transverse_tolerance_m'))
    if transverse_tol is None:
        transverse_tol = _DEFAULTS['transverse_tolerance_m']
    joint4_tol = _finite(data.get('joint4_margin_tolerance_m'))
    if joint4_tol is None:
        joint4_tol = _DEFAULTS['joint4_margin_tolerance_m']
    slab = _finite(data.get('grasp_plane_slab_m'))
    if slab is None:
        slab = _DEFAULTS['grasp_plane_slab_m']
    tcp = _vector(data.get('current_tcp_position_m'), 3)
    cloud = _cloud(data.get('object_points'))
    raw = data.get('candidates')
    if not isinstance(raw, (list, tuple)):
        raw = []
    records = []
    for position, item in enumerate(raw):
        entry = item if isinstance(item, dict) else {}
        idx = entry.get('candidate_index')
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0:
            idx = position
        pregrasp = _vector(entry.get('pregrasp_position_m'), 3)
        grasp = _vector(entry.get('grasp_position_m'), 3)
        pregrasp_q = _quaternion(entry.get('pregrasp_quaternion_xyzw'))
        grasp_q = _quaternion(entry.get('grasp_quaternion_xyzw'))
        transverse, transverse_reason = _transverse_pair(pregrasp, grasp)
        rotation, rotation_reason = _rotation_pair(pregrasp_q, grasp_q)
        if transverse is None or rotation is None:
            arm_motion = None
            arm_reason = 'approach_geometry_unavailable'
        else:
            arm_motion = bool(transverse > transverse_tol or rotation > orientation_tol)
            arm_reason = None
        rise_pair = _rise_pair(grasp, tcp, lift_m)
        shortfall, shortfall_reason = _shortfall_pair(rise_pair, lift_travel, lift_reason)
        fields, used = _closing(cloud, grasp, grasp_q, slab, span)
        closing_status = fields['closing_status'][0]
        if shortfall is not None and shortfall > joint4_tol:
            status = 'unrealizable'
            limitation = 'joint4_travel_exceeded'
        elif closing_status == 'exceeded':
            status = 'unrealizable'
            limitation = 'closing_span_exceeded'
        elif shortfall is None:
            status = 'unknown'
            limitation = shortfall_reason if shortfall_reason in _JOINT4_LIMITATIONS else 'joint4_state_unavailable'
        else:
            status = 'realizable'
            limitation = 'none'
        records.append({
            'candidate_index': idx,
            'approach_status': status,
            'binding_limitation': limitation,
            'approach_transverse_m': transverse,
            'approach_orientation_change_rad': rotation,
            'arm_motion_required': arm_motion,
            'required_joint4_rise_m': rise_pair[0],
            'joint4_shortfall_m': shortfall,
            'joint_limit_clamp': None,
            'closing_width_m': fields['closing_width_m'][0],
            'closing_width_sigma_m': fields['closing_width_sigma_m'][0],
            'closing_span_shortfall_m': fields['closing_span_shortfall_m'][0],
            'closing_status': fields['closing_status'][0],
            'closing_points_used': used,
            'needs_plan_beyond_step_budget': None,
            'unavailable_reason': {
                'approach_transverse_m': transverse_reason,
                'approach_orientation_change_rad': rotation_reason,
                'arm_motion_required': arm_reason,
                'required_joint4_rise_m': rise_pair[1],
                'joint4_shortfall_m': shortfall_reason,
                'joint_limit_clamp': 'no_public_joint_target',
                'closing_width_m': fields['closing_width_m'][1],
                'closing_width_sigma_m': fields['closing_width_sigma_m'][1],
                'closing_span_shortfall_m': fields['closing_span_shortfall_m'][1],
                'closing_status': fields['closing_status'][1],
                'needs_plan_beyond_step_budget': 'no_public_step_travel_model',
            },
        })
    budget = data.get('step_budget_steps')
    if isinstance(budget, bool):
        budget = None
    elif isinstance(budget, float):
        budget = int(budget) if (math.isfinite(budget) and float(budget).is_integer()) else None
    elif not isinstance(budget, int):
        budget = None
    return {
        'n_candidates': len(records),
        'joint4_position_m': lift_position,
        'joint4_travel_remaining_m': lift_travel,
        'joint4_at_upper_bound': None if lift_travel is None else bool(lift_travel <= joint4_tol),
        'step_budget_steps': budget,
        'unavailable_reason': {
            'joint4_position_m': lift_reason,
            'joint4_travel_remaining_m': lift_reason,
            'joint4_at_upper_bound': lift_reason,
            'step_budget_steps': None if budget is not None else 'caller_step_budget_unavailable',
        },
        'candidates': records,
    }

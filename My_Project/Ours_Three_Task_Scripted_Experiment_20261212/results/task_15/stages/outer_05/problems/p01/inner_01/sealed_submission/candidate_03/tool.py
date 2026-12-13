import math

try:
    import numpy as _np
except Exception:
    _np = None

_BOUNDS_FALLBACK = (0.0, 0.46)
_LIFT_FALLBACK = 0.10
_ORIENTATION_TOL_FALLBACK = 0.017453292519943295
_TRANSVERSE_TOL_FALLBACK = 0.001
_JOINT4_TOL_FALLBACK = 1e-06
_SLAB_FALLBACK = 0.01
_CLOSING_KEYS = ('closing_width_m', 'closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status')
_KNOWN_JOINT4_LIMITS = ('joint4_state_unavailable', 'current_tcp_unavailable', 'grasp_position_unavailable')


def _num(value):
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


def _vec(value, size):
    items = _seq(value)
    if items is None or len(items) != size:
        return None
    out = []
    for item in items:
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _unit(value):
    raw = _vec(value, 4)
    if raw is None:
        return None
    x, y, z, w = raw
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm <= 0.0:
        return None
    return (x / norm, y / norm, z / norm, w / norm)


def _axes(quaternion):
    x, y, z, w = quaternion
    approach = (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y + w * z), 2.0 * (x * z - w * y))
    closing = (2.0 * (x * y - w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z + w * x))
    return approach, closing


def _angle(first, second):
    dot = abs(first[0] * second[0] + first[1] * second[1] + first[2] * second[2] + first[3] * second[3])
    if dot > 1.0:
        dot = 1.0
    return 2.0 * math.acos(dot)


def _cloud(value):
    items = _seq(value)
    if items is None or len(items) == 0:
        return None
    points = []
    for item in items:
        point = _vec(item, 3)
        if point is not None:
            points.append(point)
    return points


def _project(points, grasp, approach, closing_axis, slab):
    if _np is not None:
        rel = _np.asarray(points, dtype=float) - _np.asarray(grasp, dtype=float)
        along = _np.dot(rel, _np.asarray(approach, dtype=float))
        mask = _np.abs(along) <= slab
        if not bool(mask.any()):
            return []
        projected = _np.dot(rel[mask], _np.asarray(closing_axis, dtype=float))
        return [float(value) for value in projected]
    offsets = []
    for point in points:
        dx = point[0] - grasp[0]
        dy = point[1] - grasp[1]
        dz = point[2] - grasp[2]
        if abs(dx * approach[0] + dy * approach[1] + dz * approach[2]) <= slab:
            offsets.append(dx * closing_axis[0] + dy * closing_axis[1] + dz * closing_axis[2])
    return offsets


def _extent(projected):
    if _np is not None:
        array = _np.asarray(projected, dtype=float)
        return float(array.max() - array.min())
    return max(projected) - min(projected)


def _sigma(projected):
    count = len(projected)
    if _np is not None:
        return 2.0 * float(_np.std(_np.asarray(projected, dtype=float), ddof=1)) / math.sqrt(count)
    mean = sum(projected) / count
    total = 0.0
    for value in projected:
        delta = value - mean
        total += delta * delta
    return 2.0 * math.sqrt(total / (count - 1)) / math.sqrt(count)


def _closing(points, grasp, quaternion, slab, span):
    fields = dict((key, (None, None)) for key in _CLOSING_KEYS)
    used = 0
    if points is None:
        gate = 'object_cloud_missing'
    elif grasp is None:
        gate = 'grasp_position_unavailable'
    elif quaternion is None:
        gate = 'closing_axis_unavailable'
    else:
        gate = None
    if gate is not None:
        for key in _CLOSING_KEYS:
            fields[key] = (None, gate)
        return fields, used
    approach, closing_axis = _axes(quaternion)
    projected = _project(points, grasp, approach, closing_axis, slab)
    used = len(projected)
    if used == 0:
        for key in _CLOSING_KEYS:
            fields[key] = (None, 'object_cloud_too_sparse_at_grasp_plane')
        return fields, used
    width = _extent(projected)
    fields['closing_width_m'] = (width, None)
    if used < 2:
        for key in ('closing_width_sigma_m', 'closing_span_shortfall_m', 'closing_status'):
            fields[key] = (None, 'too_few_points_for_sigma')
        return fields, used
    fields['closing_width_sigma_m'] = (_sigma(projected), None)
    if span is None:
        for key in ('closing_span_shortfall_m', 'closing_status'):
            fields[key] = (None, 'finger_span_setting_unavailable')
        return fields, used
    shortfall = width - span
    fields['closing_span_shortfall_m'] = (shortfall, None)
    fields['closing_status'] = ('exceeded' if shortfall > 0.0 else 'ok', None)
    return fields, used


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    if isinstance(data.get('inputs'), dict) and 'candidates' not in data:
        data = data['inputs']
    bounds = _vec(data.get('joint4_bounds_m'), 2)
    upper = bounds[1] if bounds is not None else _BOUNDS_FALLBACK[1]
    joints = _seq(data.get('joints_20d'))
    index = data.get('joint4_index')
    lift_position = None
    lift_travel = None
    lift_reason = 'joint_state_unavailable'
    if joints is not None and len(joints) == 20:
        if isinstance(index, int) and not isinstance(index, bool) and 0 <= index < 20:
            value = _num(joints[index])
            if value is None:
                lift_reason = 'joint4_not_finite'
            else:
                lift_position = value
                lift_travel = upper - value
                lift_reason = None
    span = _num(data.get('finger_span_max_m'))
    if span is not None and span < 0.0:
        span = None
    lift_m = _num(data.get('postgrasp_lift_m'))
    if lift_m is None:
        lift_m = _LIFT_FALLBACK
    orientation_tol = _num(data.get('orientation_tolerance_rad'))
    if orientation_tol is None:
        orientation_tol = _ORIENTATION_TOL_FALLBACK
    transverse_tol = _num(data.get('transverse_tolerance_m'))
    if transverse_tol is None:
        transverse_tol = _TRANSVERSE_TOL_FALLBACK
    joint4_tol = _num(data.get('joint4_margin_tolerance_m'))
    if joint4_tol is None:
        joint4_tol = _JOINT4_TOL_FALLBACK
    slab = _num(data.get('grasp_plane_slab_m'))
    if slab is None:
        slab = _SLAB_FALLBACK
    tcp = _vec(data.get('current_tcp_position_m'), 3)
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
        pregrasp = _vec(entry.get('pregrasp_position_m'), 3)
        grasp = _vec(entry.get('grasp_position_m'), 3)
        pregrasp_q = _unit(entry.get('pregrasp_quaternion_xyzw'))
        grasp_q = _unit(entry.get('grasp_quaternion_xyzw'))
        if pregrasp is None:
            transverse = None
            transverse_reason = 'pregrasp_position_unavailable'
        elif grasp is None:
            transverse = None
            transverse_reason = 'grasp_position_unavailable'
        else:
            transverse = math.hypot(grasp[0] - pregrasp[0], grasp[1] - pregrasp[1])
            transverse_reason = None
        if pregrasp_q is None:
            rotation = None
            rotation_reason = 'pregrasp_quaternion_unavailable'
        elif grasp_q is None:
            rotation = None
            rotation_reason = 'grasp_quaternion_unavailable'
        else:
            rotation = _angle(pregrasp_q, grasp_q)
            rotation_reason = None
        if transverse is None or rotation is None:
            arm_motion = None
            arm_reason = 'approach_geometry_unavailable'
        else:
            arm_motion = bool(transverse > transverse_tol or rotation > orientation_tol)
            arm_reason = None
        if grasp is None:
            rise = None
            rise_reason = 'grasp_position_unavailable'
        elif tcp is None:
            rise = None
            rise_reason = 'current_tcp_unavailable'
        else:
            rise = grasp[2] + lift_m - tcp[2]
            rise_reason = None
        if rise is None:
            shortfall = None
            shortfall_reason = rise_reason
        elif lift_travel is None:
            shortfall = None
            shortfall_reason = lift_reason
        else:
            shortfall = max(0.0, rise - lift_travel)
            shortfall_reason = None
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
            limitation = shortfall_reason if shortfall_reason in _KNOWN_JOINT4_LIMITS else 'joint4_state_unavailable'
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
            'required_joint4_rise_m': rise,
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
                'required_joint4_rise_m': rise_reason,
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

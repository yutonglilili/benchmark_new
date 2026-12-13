import math

import numpy as np

K_SIGMA = 2.0


def _finite_rows(raw):
    out = []
    if raw is None:
        return out
    try:
        items = list(raw)
    except Exception:
        return out
    for item in items:
        try:
            values = [float(x) for x in item]
        except Exception:
            continue
        if len(values) != 3:
            continue
        keep = True
        for value in values:
            if not math.isfinite(value):
                keep = False
                break
        if keep:
            out.append(values)
    return out


def _sigma(value):
    if value is None:
        return 0.0
    try:
        val = float(value)
    except Exception:
        return 0.0
    if not math.isfinite(val) or val < 0.0:
        return 0.0
    return val


def _number(value):
    if value is None:
        return None
    try:
        val = float(value)
    except Exception:
        return None
    if not math.isfinite(val):
        return None
    return val


def _gap(value):
    if value is None:
        return None
    try:
        return int(value)
    except Exception:
        return None


def _required(value):
    val = _number(value)
    if val is None or val < 0.0:
        return None
    return val


def _orient(vec):
    axis = np.asarray(vec, dtype=float).copy()
    norm = float(np.linalg.norm(axis))
    if norm > 0.0:
        axis = axis / norm
    best = 0
    for index in (1, 2):
        if abs(float(axis[index])) > abs(float(axis[best])):
            best = index
    if float(axis[best]) < 0.0:
        axis = -axis
    return axis


def _freshness(gap, door_time, handle_time):
    if gap is not None and gap > 4:
        return 'stale'
    if door_time is not None and handle_time is not None:
        if (handle_time - door_time) > 1.0:
            return 'stale'
        return 'verified'
    if gap is not None:
        return 'gap_only'
    return 'unknown'


def _reasons(default):
    keys = ('handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit',
            'bar_radius_m', 'bar_radius_sigma_m', 'bar_fit_residual_m',
            'required_pad_gap_m', 'protrusion_m', 'protrusion_sigma_m',
            'rear_clearance_m', 'rear_clearance_sigma_m', 'clearance_verdict')
    values = {}
    for key in keys:
        values[key] = default
    values['pinch_aperture_rad'] = 'gripper_calibration_not_public'
    return values


def _face(valid, reason, count, residual, normal, freshness):
    return {'valid': bool(valid), 'reason': reason,
            'inlier_count': None if count is None else int(count),
            'planarity_residual_m': residual,
            'normal_outward_unit': normal,
            'freshness': freshness}


def _reject(count, reason, required):
    return {'decision': 'reject', 'reject_reason': reason,
            'point_count': int(count),
            'handle_center_m': None, 'handle_center_sigma_m': None,
            'bar_axis_unit': None, 'bar_radius_m': None,
            'bar_radius_sigma_m': None, 'bar_fit_residual_m': None,
            'required_pad_gap_m': None, 'protrusion_m': None,
            'protrusion_sigma_m': None, 'rear_clearance_m': None,
            'rear_clearance_sigma_m': None,
            'required_clearance_m': required,
            'clearance_verdict': None, 'pinch_aperture_rad': None,
            'door_face': _face(False, reason, None, None, None, 'unknown'),
            'unavailable_reason': _reasons(reason)}


def _circle_fit(u, w):
    total = float(len(u))
    p1 = 2.0 * u
    p2 = 2.0 * w
    target = u * u + w * w
    m11 = float(np.sum(p1 * p1))
    m12 = float(np.sum(p1 * p2))
    m13 = float(np.sum(p1))
    m22 = float(np.sum(p2 * p2))
    m23 = float(np.sum(p2))
    matrix = np.array([[m11, m12, m13],
                       [m12, m22, m23],
                       [m13, m23, total]], dtype=float)
    vector = np.array([float(np.sum(p1 * target)),
                       float(np.sum(p2 * target)),
                       float(np.sum(target))], dtype=float)
    try:
        solution = np.linalg.solve(matrix, vector)
    except Exception:
        solution = np.linalg.lstsq(matrix, vector, rcond=None)[0]
    return float(solution[0]), float(solution[1]), float(solution[2])


def _check_missing(ctx):
    return ((not ctx['door_given']) or len(ctx['door_rows']) < 3), None


def _check_min_rows(ctx):
    return (len(ctx['door_rows']) < 50), None


def _check_plane_fit(ctx):
    pts = np.asarray(ctx['door_rows'], dtype=float)
    total = int(pts.shape[0])
    centroid = pts.mean(axis=0)
    spread = pts - centroid
    vals, vecs = np.linalg.eigh((spread.T @ spread) / float(max(total - 1, 1)))
    l0 = float(vals[0])
    l1 = float(vals[1])
    if (not math.isfinite(l1)) or l1 <= 0.0 or (not math.isfinite(l0)):
        return True, None
    if (l0 / l1) > 0.05:
        return True, None
    normal = np.asarray(vecs[:, 0], dtype=float)
    offsets = spread @ normal
    return False, {'points': pts, 'centroid': centroid, 'normal': normal,
                   'offsets': offsets, 'total': total}


def _check_mixed(ctx):
    offsets = ctx['offsets']
    total = ctx['total']
    median = float(np.median(offsets))
    ctx['median'] = median
    low = offsets[offsets <= median]
    high = offsets[offsets > median]
    if low.size == 0 or high.size == 0:
        return False, None
    smaller = int(min(low.size, high.size))
    step = abs(float(high.mean()) - float(low.mean()))
    return (step > 0.010 and (float(smaller) / float(total)) >= 0.20), None


def _check_planarity(ctx):
    offsets = ctx['offsets']
    median = ctx['median']
    total = ctx['total']
    mask = np.abs(offsets - median) <= 0.006
    count = int(np.count_nonzero(mask))
    if (float(count) / float(total)) < 0.50:
        return True, None
    band = offsets[mask]
    residual = math.sqrt(float(np.mean((band - band.mean()) ** 2)))
    ctx['mask'] = mask
    ctx['count'] = count
    ctx['residual'] = float(residual)
    return (residual > 0.020), None


def _check_stale(ctx):
    gap = ctx['gap']
    door_time = ctx['door_time']
    handle_time = ctx['handle_time']
    if gap is not None and gap > 4:
        return True, None
    if door_time is not None and handle_time is not None and (handle_time - door_time) > 1.0:
        return True, None
    return False, None


def _check_vertical(ctx):
    return (abs(float(ctx['normal'][2])) > 0.80), None


def _check_side(ctx):
    rows = ctx['points'][ctx['mask']]
    mean_face = rows.mean(axis=0)
    normal = ctx['normal']
    delta = np.asarray(ctx['centre'], dtype=float) - mean_face
    if float(normal @ delta) < 0.0:
        normal = -normal
    ctx['normal'] = normal
    ctx['mean_face'] = mean_face
    ctx['inlier_rows'] = rows
    return (abs(float(normal @ delta)) < 0.002), None


def _check_parallel(ctx):
    axis = np.asarray(ctx['axis'], dtype=float)
    normal = ctx['normal']
    if abs(float(normal @ axis)) > 0.30:
        return True, None
    rows = ctx['inlier_rows']
    mean_face = ctx['mean_face']
    shifted = rows - mean_face
    vals = np.linalg.eigh((shifted.T @ shifted) / float(max(len(rows) - 1, 1)))[0]
    ctx['lever_den'] = math.sqrt(max(float(vals[1]) + float(vals[2]), 0.0))
    return False, None


def _door_stage(ctx):
    checks = (
        ('door_reference_missing', _check_missing),
        ('door_face_unresolved', _check_min_rows),
        ('door_face_unresolved', _check_plane_fit),
        ('door_reference_mixed', _check_mixed),
        ('door_face_not_planar', _check_planarity),
        ('door_reference_stale', _check_stale),
        ('door_face_not_vertical', _check_vertical),
        ('door_normal_side_ambiguous', _check_side),
        ('bar_axis_not_face_parallel', _check_parallel),
    )
    for reason, check in checks:
        fired, payload = check(ctx)
        if fired:
            return reason
        if payload:
            ctx.update(payload)
    return None


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    handle_rows = _finite_rows(inputs.get('handle_points_m'))
    count = len(handle_rows)
    if count == 0:
        return _reject(0, 'no_detection', _required(inputs.get('required_clearance_m')))
    if count < 10:
        return _reject(count, 'too_few_points', _required(inputs.get('required_clearance_m')))

    required = _required(inputs.get('required_clearance_m'))
    point_sigma = _sigma(inputs.get('point_sigma_m'))
    plane_sigma = _sigma(inputs.get('plane_sigma_m'))
    points = np.asarray(handle_rows, dtype=float)
    centroid = points.mean(axis=0)
    centred = points - centroid
    vals, vecs = np.linalg.eigh((centred.T @ centred) / float(max(count - 1, 1)))
    v0 = np.asarray(vecs[:, 0], dtype=float)
    v1 = np.asarray(vecs[:, 1], dtype=float)
    axis = _orient(vecs[:, 2])
    u = centred @ v0
    w = centred @ v1
    uc, vc, kk = _circle_fit(u, w)
    rad_sq = kk + uc * uc + vc * vc
    if rad_sq > 0.0:
        radius = math.sqrt(rad_sq)
        distance = np.hypot(u - uc, w - vc)
        residual = math.sqrt(float(np.mean((distance - radius) ** 2)))
    else:
        radius = float('nan')
        residual = float('nan')
    if (not math.isfinite(radius)) or radius < 0.001 or radius > 0.060:
        return _reject(count, 'not_bar_like', required)
    if (not math.isfinite(residual)) or residual > max(0.0015, 0.15 * radius):
        return _reject(count, 'not_bar_like', required)
    if math.hypot(uc, vc) > 2.0 * radius:
        return _reject(count, 'bar_section_unidentified', required)

    centre = centroid + uc * v0 + vc * v1
    scale = math.sqrt(residual * residual + point_sigma * point_sigma) / math.sqrt(float(count))
    gap = _gap(inputs.get('door_call_gap'))
    door_time = _number(inputs.get('door_capture_time_s'))
    handle_time = _number(inputs.get('handle_capture_time_s'))
    freshness = _freshness(gap, door_time, handle_time)
    ctx = {'door_given': inputs.get('door_points_m') is not None,
           'door_rows': _finite_rows(inputs.get('door_points_m')),
           'gap': gap, 'door_time': door_time, 'handle_time': handle_time,
           'centre': centre, 'axis': axis}
    reason = _door_stage(ctx)

    result = {'decision': 'measure', 'reject_reason': None,
              'point_count': int(count),
              'handle_center_m': [float(v) for v in centre],
              'handle_center_sigma_m': [float(scale), float(scale), float(scale)],
              'bar_axis_unit': [float(v) for v in axis],
              'bar_radius_m': float(radius),
              'bar_radius_sigma_m': float(scale),
              'bar_fit_residual_m': float(residual),
              'required_pad_gap_m': float(2.0 * radius),
              'protrusion_m': None, 'protrusion_sigma_m': None,
              'rear_clearance_m': None, 'rear_clearance_sigma_m': None,
              'required_clearance_m': required,
              'clearance_verdict': None, 'pinch_aperture_rad': None,
              'door_face': _face(False, None, None, None, None, freshness),
              'unavailable_reason': _reasons(None)}
    if reason is not None:
        result['door_face']['reason'] = reason
        result['unavailable_reason']['protrusion_m'] = reason
        result['unavailable_reason']['protrusion_sigma_m'] = reason
        result['unavailable_reason']['rear_clearance_m'] = reason
        result['unavailable_reason']['rear_clearance_sigma_m'] = reason
        result['unavailable_reason']['clearance_verdict'] = reason
        return result

    normal = ctx['normal']
    mean_face = ctx['mean_face']
    result['door_face'] = _face(True, None, ctx['count'], float(ctx['residual']),
                                [float(v) for v in normal], freshness)
    offset = np.asarray(centre, dtype=float) - mean_face
    protrusion = float(offset @ normal)
    rear = float(protrusion - radius)
    delta = points - centre
    perpendicular = delta - np.outer(delta @ normal, normal)
    extent = 2.0 * float(np.max(np.linalg.norm(perpendicular, axis=1)))
    lever = 0.0
    if plane_sigma > 0.0 and ctx['lever_den'] > 0.0:
        lever = extent * plane_sigma / ctx['lever_den']
    prot_sigma = math.sqrt(scale * scale + plane_sigma * plane_sigma + lever * lever)
    rear_sigma = math.sqrt(prot_sigma * prot_sigma + scale * scale)
    result['protrusion_m'] = float(protrusion)
    result['protrusion_sigma_m'] = float(prot_sigma)
    result['rear_clearance_m'] = float(rear)
    result['rear_clearance_sigma_m'] = float(rear_sigma)
    if required is None:
        result['unavailable_reason']['clearance_verdict'] = 'required_clearance_not_declared'
    else:
        margin = rear - required
        bound = K_SIGMA * rear_sigma
        if margin > bound:
            result['clearance_verdict'] = 'fits'
        elif abs(margin) <= bound:
            result['clearance_verdict'] = 'marginal'
        else:
            result['clearance_verdict'] = 'too_tight'
    return result

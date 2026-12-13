import math

import numpy as np

K_SIGMA = 2.0


def _rows(raw):
    if raw is None:
        return np.zeros((0, 3), dtype=float)
    try:
        arr = np.asarray(raw, dtype=float)
    except Exception:
        return np.zeros((0, 3), dtype=float)
    if arr.size == 0:
        return np.zeros((0, 3), dtype=float)
    if arr.ndim == 1:
        if arr.size % 3 != 0:
            return np.zeros((0, 3), dtype=float)
        arr = arr.reshape((-1, 3))
    if arr.ndim != 2 or arr.shape[1] != 3:
        return np.zeros((0, 3), dtype=float)
    return np.ascontiguousarray(arr[np.isfinite(arr).all(axis=1)])


def _cov(centred):
    return (centred.T @ centred) / float(max(int(centred.shape[0]) - 1, 1))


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


def _call_gap(value):
    if value is None:
        return None
    try:
        return int(value)
    except Exception:
        return None


def _declared_clearance(value):
    val = _number(value)
    if val is None or val < 0.0:
        return None
    return val


def _oriented_axis(vec):
    axis = np.asarray(vec, dtype=float).copy()
    norm = float(np.linalg.norm(axis))
    if norm > 0.0:
        axis = axis / norm
    lead = int(np.argmax(np.abs(axis)))
    if float(axis[lead]) < 0.0:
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
    out = {}
    for key in keys:
        out[key] = default
    out['pinch_aperture_rad'] = 'gripper_calibration_not_public'
    return out


def _face(valid, reason, count, residual, normal, freshness):
    return {'valid': bool(valid), 'reason': reason,
            'inlier_count': None if count is None else int(count),
            'planarity_residual_m': residual,
            'normal_outward_unit': normal,
            'freshness': freshness}


def _reject(count, reason, inputs):
    return {'decision': 'reject', 'reject_reason': reason,
            'point_count': int(count),
            'handle_center_m': None, 'handle_center_sigma_m': None,
            'bar_axis_unit': None, 'bar_radius_m': None,
            'bar_radius_sigma_m': None, 'bar_fit_residual_m': None,
            'required_pad_gap_m': None, 'protrusion_m': None,
            'protrusion_sigma_m': None, 'rear_clearance_m': None,
            'rear_clearance_sigma_m': None,
            'required_clearance_m': _declared_clearance(inputs.get('required_clearance_m')),
            'clearance_verdict': None, 'pinch_aperture_rad': None,
            'door_face': _face(False, reason, None, None, None, 'unknown'),
            'unavailable_reason': _reasons(reason)}


def _bar_fit(points, point_sigma):
    count = int(points.shape[0])
    centroid = points.mean(axis=0)
    centred = points - centroid
    vals, vecs = np.linalg.eigh(_cov(centred))
    v0 = np.asarray(vecs[:, 0], dtype=float)
    v1 = np.asarray(vecs[:, 1], dtype=float)
    axis = _oriented_axis(vecs[:, 2])
    u = centred @ v0
    w = centred @ v1
    design = np.column_stack((2.0 * u, 2.0 * w, np.ones(count, dtype=float)))
    target = u * u + w * w
    sol = np.linalg.lstsq(design, target, rcond=None)[0]
    uc = float(sol[0])
    vc = float(sol[1])
    kk = float(sol[2])
    rad_sq = kk + uc * uc + vc * vc
    if rad_sq > 0.0:
        radius = math.sqrt(rad_sq)
        distance = np.hypot(u - uc, w - vc)
        residual = math.sqrt(float(np.mean((distance - radius) ** 2)))
    else:
        radius = float('nan')
        residual = float('nan')
    centre = centroid + uc * v0 + vc * v1
    scale = math.sqrt(residual * residual + point_sigma * point_sigma) / math.sqrt(float(count))
    return {'count': count, 'centre': centre, 'axis': axis, 'radius': radius,
            'residual': residual, 'scale': scale, 'uc': uc, 'vc': vc}


def _door_fit(door_points, door_given, centre, axis, gap, door_time, handle_time):
    info = {'reason': None, 'count': None, 'residual': None, 'normal': None,
            'm_face': None, 'L_d': 0.0}
    total = int(door_points.shape[0]) if door_given else 0
    if (not door_given) or total < 3:
        info['reason'] = 'door_reference_missing'
        return info
    if total < 50:
        info['reason'] = 'door_face_unresolved'
        return info
    mean_all = door_points.mean(axis=0)
    vals, vecs = np.linalg.eigh(_cov(door_points - mean_all))
    l0 = float(vals[0])
    l1 = float(vals[1])
    if (not math.isfinite(l1)) or l1 <= 0.0 or (not math.isfinite(l0)) or (l0 / l1) > 0.05:
        info['reason'] = 'door_face_unresolved'
        return info
    normal = np.asarray(vecs[:, 0], dtype=float)
    offsets = (door_points - mean_all) @ normal
    median = float(np.median(offsets))
    lower = offsets[offsets <= median]
    upper = offsets[offsets > median]
    if lower.size > 0 and upper.size > 0:
        smaller = int(min(lower.size, upper.size))
        step = abs(float(upper.mean()) - float(lower.mean()))
        if step > 0.010 and (float(smaller) / float(total)) >= 0.20:
            info['reason'] = 'door_reference_mixed'
            return info
    mask = np.abs(offsets - median) <= 0.006
    count = int(np.count_nonzero(mask))
    if (float(count) / float(total)) < 0.50:
        info['reason'] = 'door_face_not_planar'
        return info
    band = offsets[mask]
    residual = math.sqrt(float(np.mean((band - band.mean()) ** 2)))
    if residual > 0.020:
        info['reason'] = 'door_face_not_planar'
        return info
    inlier_rows = door_points[mask]
    m_face = inlier_rows.mean(axis=0)
    if (gap is not None and gap > 4) or (door_time is not None and handle_time is not None and (handle_time - door_time) > 1.0):
        info['reason'] = 'door_reference_stale'
        return info
    if abs(float(normal[2])) > 0.80:
        info['reason'] = 'door_face_not_vertical'
        return info
    delta = np.asarray(centre, dtype=float) - m_face
    if float(normal @ delta) < 0.0:
        normal = -normal
    if abs(float(normal @ delta)) < 0.002:
        info['reason'] = 'door_normal_side_ambiguous'
        return info
    if abs(float(normal @ np.asarray(axis, dtype=float))) > 0.30:
        info['reason'] = 'bar_axis_not_face_parallel'
        return info
    shifted = inlier_rows - m_face
    inlier_vals = np.linalg.eigh((shifted.T @ shifted) / float(max(count - 1, 1)))[0]
    lever_den = math.sqrt(max(float(inlier_vals[1]) + float(inlier_vals[2]), 0.0))
    info['count'] = count
    info['residual'] = float(residual)
    info['normal'] = normal
    info['m_face'] = m_face
    info['L_d'] = lever_den
    return info


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    points = _rows(inputs.get('handle_points_m'))
    count = int(points.shape[0])
    if count == 0:
        return _reject(0, 'no_detection', inputs)
    if count < 10:
        return _reject(count, 'too_few_points', inputs)
    bar = _bar_fit(points, _sigma(inputs.get('point_sigma_m')))
    radius = bar['radius']
    if (not math.isfinite(radius)) or radius < 0.001 or radius > 0.060:
        return _reject(count, 'not_bar_like', inputs)
    residual = bar['residual']
    if (not math.isfinite(residual)) or residual > max(0.0015, 0.15 * radius):
        return _reject(count, 'not_bar_like', inputs)
    if math.hypot(bar['uc'], bar['vc']) > 2.0 * radius:
        return _reject(count, 'bar_section_unidentified', inputs)

    scale = bar['scale']
    centre = bar['centre']
    axis = bar['axis']
    plane_sigma = _sigma(inputs.get('plane_sigma_m'))
    gap = _call_gap(inputs.get('door_call_gap'))
    door_time = _number(inputs.get('door_capture_time_s'))
    handle_time = _number(inputs.get('handle_capture_time_s'))
    freshness = _freshness(gap, door_time, handle_time)
    door_given = inputs.get('door_points_m') is not None
    door_points = _rows(inputs.get('door_points_m'))
    stage = _door_fit(door_points, door_given, centre, axis, gap, door_time, handle_time)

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
              'required_clearance_m': _declared_clearance(inputs.get('required_clearance_m')),
              'clearance_verdict': None, 'pinch_aperture_rad': None,
              'door_face': _face(False, None, None, None, None, freshness),
              'unavailable_reason': _reasons(None)}

    reason = stage['reason']
    if reason is not None:
        result['door_face']['reason'] = reason
        result['unavailable_reason']['protrusion_m'] = reason
        result['unavailable_reason']['protrusion_sigma_m'] = reason
        result['unavailable_reason']['rear_clearance_m'] = reason
        result['unavailable_reason']['rear_clearance_sigma_m'] = reason
        result['unavailable_reason']['clearance_verdict'] = reason
        return result

    normal = stage['normal']
    mean_face = stage['m_face']
    result['door_face'] = _face(True, None, stage['count'], float(stage['residual']),
                                [float(v) for v in normal], freshness)
    offset = np.asarray(centre, dtype=float) - mean_face
    protrusion = float(offset @ normal)
    rear = float(protrusion - radius)
    delta = points - centre
    perpendicular = delta - np.outer(delta @ normal, normal)
    extent = 2.0 * float(np.max(np.linalg.norm(perpendicular, axis=1)))
    lever = 0.0
    if plane_sigma > 0.0 and stage['L_d'] > 0.0:
        lever = extent * plane_sigma / stage['L_d']
    prot_sigma = math.sqrt(scale * scale + plane_sigma * plane_sigma + lever * lever)
    rear_sigma = math.sqrt(prot_sigma * prot_sigma + scale * scale)
    result['protrusion_m'] = float(protrusion)
    result['protrusion_sigma_m'] = float(prot_sigma)
    result['rear_clearance_m'] = float(rear)
    result['rear_clearance_sigma_m'] = float(rear_sigma)
    required = result['required_clearance_m']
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

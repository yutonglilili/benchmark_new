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
    out = dict((key, default) for key in keys)
    out['pinch_aperture_rad'] = 'gripper_calibration_not_public'
    return out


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


class _Estimator(object):

    def __init__(self, inputs):
        self.handle = _rows(inputs.get('handle_points_m'))
        self.door_given = inputs.get('door_points_m') is not None
        self.door = _rows(inputs.get('door_points_m'))
        self.point_sigma = _sigma(inputs.get('point_sigma_m'))
        self.plane_sigma = _sigma(inputs.get('plane_sigma_m'))
        self.required = _required(inputs.get('required_clearance_m'))
        self.gap = _gap(inputs.get('door_call_gap'))
        self.door_time = _number(inputs.get('door_capture_time_s'))
        self.handle_time = _number(inputs.get('handle_capture_time_s'))

    def _basis(self, pts):
        total = int(pts.shape[0])
        centroid = pts.mean(axis=0)
        centred = pts - centroid
        _, singular, vt = np.linalg.svd(centred, full_matrices=False)
        order = np.argsort(singular, kind='stable')
        scaled = (singular[order] ** 2) / float(max(total - 1, 1))
        return (centroid, centred, scaled,
                np.asarray(vt[order[0]], dtype=float),
                np.asarray(vt[order[1]], dtype=float),
                np.asarray(vt[order[2]], dtype=float))

    def bar(self):
        pts = self.handle
        total = int(pts.shape[0])
        centroid, centred, _, v0, v1, v2 = self._basis(pts)
        axis = _orient(v2)
        u = centred @ v0
        w = centred @ v1
        design = np.column_stack((2.0 * u, 2.0 * w, np.ones(total, dtype=float)))
        target = u * u + w * w
        sol = np.linalg.pinv(design) @ target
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
        scale = math.sqrt(residual * residual + self.point_sigma ** 2) / math.sqrt(float(total))
        return {'count': total, 'centre': centre, 'axis': axis, 'radius': radius,
                'residual': residual, 'scale': scale, 'uc': uc, 'vc': vc}

    def door_stage(self, centre, axis):
        record = {'reason': None, 'count': None, 'residual': None,
                  'normal': None, 'mean_face': None, 'lever': 0.0}
        pts = self.door
        total = int(pts.shape[0]) if self.door_given else 0
        if (not self.door_given) or total < 3:
            record['reason'] = 'door_reference_missing'
            return record
        if total < 50:
            record['reason'] = 'door_face_unresolved'
            return record
        mean_all, _, eigval, normal, _, _ = self._basis(pts)
        l0 = float(eigval[0])
        l1 = float(eigval[1])
        if (not math.isfinite(l1)) or l1 <= 0.0 or (not math.isfinite(l0)) or (l0 / l1) > 0.05:
            record['reason'] = 'door_face_unresolved'
            return record
        offsets = (pts - mean_all) @ normal
        median = float(np.median(offsets))
        low = offsets[offsets <= median]
        high = offsets[offsets > median]
        if low.size > 0 and high.size > 0:
            smaller = int(min(low.size, high.size))
            step = abs(float(high.mean()) - float(low.mean()))
            if step > 0.010 and (float(smaller) / float(total)) >= 0.20:
                record['reason'] = 'door_reference_mixed'
                return record
        mask = np.abs(offsets - median) <= 0.006
        count = int(np.count_nonzero(mask))
        if (float(count) / float(total)) < 0.50:
            record['reason'] = 'door_face_not_planar'
            return record
        band = offsets[mask]
        residual = math.sqrt(float(np.mean((band - band.mean()) ** 2)))
        if residual > 0.020:
            record['reason'] = 'door_face_not_planar'
            return record
        inlier_rows = pts[mask]
        mean_face = inlier_rows.mean(axis=0)
        if (self.gap is not None and self.gap > 4) or (
                self.door_time is not None and self.handle_time is not None
                and (self.handle_time - self.door_time) > 1.0):
            record['reason'] = 'door_reference_stale'
            return record
        if abs(float(normal[2])) > 0.80:
            record['reason'] = 'door_face_not_vertical'
            return record
        delta = np.asarray(centre, dtype=float) - mean_face
        if float(normal @ delta) < 0.0:
            normal = -normal
        if abs(float(normal @ delta)) < 0.002:
            record['reason'] = 'door_normal_side_ambiguous'
            return record
        if abs(float(normal @ np.asarray(axis, dtype=float))) > 0.30:
            record['reason'] = 'bar_axis_not_face_parallel'
            return record
        shifted = inlier_rows - mean_face
        inlier_vals = np.linalg.eigh((shifted.T @ shifted) / float(max(count - 1, 1)))[0]
        record['count'] = count
        record['residual'] = float(residual)
        record['normal'] = normal
        record['mean_face'] = mean_face
        record['lever'] = math.sqrt(max(float(inlier_vals[1]) + float(inlier_vals[2]), 0.0))
        return record

    def build(self):
        count = int(self.handle.shape[0])
        if count == 0:
            return _reject(0, 'no_detection', self.required)
        if count < 10:
            return _reject(count, 'too_few_points', self.required)
        bar = self.bar()
        radius = bar['radius']
        if (not math.isfinite(radius)) or radius < 0.001 or radius > 0.060:
            return _reject(count, 'not_bar_like', self.required)
        residual = bar['residual']
        if (not math.isfinite(residual)) or residual > max(0.0015, 0.15 * radius):
            return _reject(count, 'not_bar_like', self.required)
        if math.hypot(bar['uc'], bar['vc']) > 2.0 * radius:
            return _reject(count, 'bar_section_unidentified', self.required)
        centre = bar['centre']
        axis = bar['axis']
        scale = bar['scale']
        freshness = _freshness(self.gap, self.door_time, self.handle_time)
        stage = self.door_stage(centre, axis)
        out = {'decision': 'measure', 'reject_reason': None,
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
               'required_clearance_m': self.required,
               'clearance_verdict': None, 'pinch_aperture_rad': None,
               'door_face': _face(False, None, None, None, None, freshness),
               'unavailable_reason': _reasons(None)}
        if stage['reason'] is not None:
            reason = stage['reason']
            out['door_face']['reason'] = reason
            for key in ('protrusion_m', 'protrusion_sigma_m', 'rear_clearance_m',
                        'rear_clearance_sigma_m', 'clearance_verdict'):
                out['unavailable_reason'][key] = reason
            return out
        normal = stage['normal']
        mean_face = stage['mean_face']
        out['door_face'] = _face(True, None, stage['count'], float(stage['residual']),
                                 [float(v) for v in normal], freshness)
        offset = np.asarray(centre, dtype=float) - mean_face
        protrusion = float(offset @ normal)
        rear = float(protrusion - radius)
        delta = self.handle - centre
        perpendicular = delta - np.outer(delta @ normal, normal)
        extent = 2.0 * float(np.max(np.linalg.norm(perpendicular, axis=1)))
        lever = 0.0
        if self.plane_sigma > 0.0 and stage['lever'] > 0.0:
            lever = extent * self.plane_sigma / stage['lever']
        prot_sigma = math.sqrt(scale * scale + self.plane_sigma ** 2 + lever * lever)
        rear_sigma = math.sqrt(prot_sigma * prot_sigma + scale * scale)
        out['protrusion_m'] = float(protrusion)
        out['protrusion_sigma_m'] = float(prot_sigma)
        out['rear_clearance_m'] = float(rear)
        out['rear_clearance_sigma_m'] = float(rear_sigma)
        if self.required is None:
            out['unavailable_reason']['clearance_verdict'] = 'required_clearance_not_declared'
        else:
            margin = rear - self.required
            bound = K_SIGMA * rear_sigma
            if margin > bound:
                out['clearance_verdict'] = 'fits'
            elif abs(margin) <= bound:
                out['clearance_verdict'] = 'marginal'
            else:
                out['clearance_verdict'] = 'too_tight'
        return out


def run(inputs):
    if not isinstance(inputs, dict):
        inputs = {}
    return _Estimator(inputs).build()

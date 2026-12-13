import numpy as np

_KEYS = ['handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m',
         'bar_radius_sigma_m', 'bar_fit_residual_m', 'required_pad_gap_m', 'protrusion_m',
         'protrusion_sigma_m', 'rear_clearance_m', 'rear_clearance_sigma_m',
         'clearance_verdict', 'pinch_aperture_rad']


def classify_case(case, api):
    return {'evaluation_status': 'quality',
            'reason': 'same-observation handle and door clouds locate the clearance behind the bar'}


def _inputs(case):
    v = getattr(case, 'inputs', None)
    if v is None and isinstance(case, dict):
        v = case.get('inputs')
    return v if isinstance(v, dict) else {}


def _fin(v):
    try:
        x = float(v)
    except Exception:
        return None
    return x if np.isfinite(x) else None


def _cloud(v):
    if v is None:
        return None
    try:
        a = np.asarray(v, dtype=float)
    except Exception:
        return None
    if a.ndim != 2 or a.shape[1] != 3:
        return None
    a = a[np.isfinite(a).all(axis=1)]
    return a if a.shape[0] > 0 else None


def _blank(count, req):
    out = {'decision': 'measure', 'reject_reason': None, 'point_count': int(count),
           'required_clearance_m': req,
           'door_face': {'valid': False, 'reason': None, 'inlier_count': None,
                         'planarity_residual_m': None, 'normal_outward_unit': None,
                         'freshness': 'unknown'},
           'unavailable_reason': {}}
    for k in _KEYS:
        out[k] = None
        out['unavailable_reason'][k] = None
    out['unavailable_reason']['pinch_aperture_rad'] = 'gripper_calibration_not_public'
    return out


def _reject(out, count, reason):
    out['decision'] = 'reject'
    out['reject_reason'] = reason
    out['point_count'] = int(count)
    for k in _KEYS:
        out[k] = None
        out['unavailable_reason'][k] = reason
    out['unavailable_reason']['pinch_aperture_rad'] = 'gripper_calibration_not_public'
    out['door_face'] = {'valid': False, 'reason': reason, 'inlier_count': None,
                        'planarity_residual_m': None, 'normal_outward_unit': None,
                        'freshness': 'unknown'}
    return out


def expected_output(case, api):
    inp = _inputs(case)
    req = _fin(inp.get('required_clearance_m'))
    gap = _fin(inp.get('door_call_gap'))
    tdoor = _fin(inp.get('door_capture_time_s'))
    thandle = _fin(inp.get('handle_capture_time_s'))
    sp = _fin(inp.get('point_sigma_m'))
    sq = _fin(inp.get('plane_sigma_m'))
    sp = 0.0 if sp is None else sp
    sq = 0.0 if sq is None else sq
    P = _cloud(inp.get('handle_points_m'))
    n = 0 if P is None else int(P.shape[0])
    out = _blank(n, req)
    if n == 0:
        return _reject(out, 0, 'no_detection')
    if n < 10:
        return _reject(out, n, 'too_few_points')

    c = np.mean(P, axis=0)
    X = P - c
    cov = (X.T @ X) / float(max(n - 1, 1))
    vals, vecs = np.linalg.eigh(cov)
    a = np.array(vecs[:, 2], dtype=float)
    j = int(np.argmax(np.abs(a)))
    if a[j] < 0.0:
        a = -a
    v0 = np.array(vecs[:, 0], dtype=float)
    v1 = np.array(vecs[:, 1], dtype=float)
    u = X @ v0
    w = X @ v1
    A = np.column_stack([2.0 * u, 2.0 * w, np.ones(n)])
    b = u * u + w * w
    try:
        sol = np.linalg.lstsq(A, b, rcond=None)[0]
    except Exception:
        return _reject(out, n, 'not_bar_like')
    uc = float(sol[0])
    vc = float(sol[1])
    kk = float(sol[2])
    rad2 = kk + uc * uc + vc * vc
    if not (np.isfinite(uc) and np.isfinite(vc) and np.isfinite(rad2)) or rad2 <= 0.0:
        return _reject(out, n, 'not_bar_like')
    r = float(np.sqrt(rad2))
    radial = np.sqrt((u - uc) ** 2 + (w - vc) ** 2)
    resid = float(np.sqrt(np.mean((radial - r) ** 2)))
    if r < 0.001 or r > 0.060 or resid > max(0.0015, 0.15 * r):
        return _reject(out, n, 'not_bar_like')
    if float(np.hypot(uc, vc)) > 2.0 * r:
        return _reject(out, n, 'bar_section_unidentified')

    centre = c + uc * v0 + vc * v1
    s = float(np.sqrt(resid * resid + sp * sp) / np.sqrt(float(n)))
    out['handle_center_m'] = [float(centre[0]), float(centre[1]), float(centre[2])]
    out['handle_center_sigma_m'] = [s, s, s]
    out['bar_axis_unit'] = [float(a[0]), float(a[1]), float(a[2])]
    out['bar_radius_m'] = r
    out['bar_radius_sigma_m'] = s
    out['bar_fit_residual_m'] = resid
    out['required_pad_gap_m'] = 2.0 * r

    stale = False
    if gap is not None and gap > 4.0:
        stale = True
    if tdoor is not None and thandle is not None and (thandle - tdoor) > 1.0:
        stale = True
    if stale:
        fresh = 'stale'
    elif tdoor is not None and thandle is not None:
        fresh = 'verified'
    elif gap is not None:
        fresh = 'gap_only'
    else:
        fresh = 'unknown'
    out['door_face']['freshness'] = fresh

    D = _cloud(inp.get('door_points_m'))
    md = 0 if D is None else int(D.shape[0])
    dreason = None
    m_face = None
    nvec = None
    inl = None
    plres = None
    inmask = None
    if D is None or md < 3:
        dreason = 'door_reference_missing'
    elif md < 50:
        dreason = 'door_face_unresolved'
    else:
        mdc = np.mean(D, axis=0)
        Xd = D - mdc
        covd = (Xd.T @ Xd) / float(max(md - 1, 1))
        dvals, dvecs = np.linalg.eigh(covd)
        l0 = float(dvals[0])
        l1 = float(dvals[1])
        if (not np.isfinite(l1)) or l1 <= 0.0 or (l0 / l1) > 0.05:
            dreason = 'door_face_unresolved'
        else:
            nv = np.array(dvecs[:, 0], dtype=float)
            t = Xd @ nv
            med = float(np.median(t))
            lo = t[t <= med]
            hi = t[t > med]
            inmask = np.abs(t - med) <= 0.006
            ti = t[inmask]
            frac = float(np.count_nonzero(inmask)) / float(md)
            pres = float(np.sqrt(np.mean((ti - ti.mean()) ** 2))) if ti.size else 0.0
            mixed = False
            if lo.size and hi.size:
                gdiff = float(np.mean(hi) - np.mean(lo))
                share = float(min(lo.size, hi.size)) / float(md)
                mixed = (gdiff > 0.010) and (share >= 0.20)
            if mixed:
                dreason = 'door_reference_mixed'
            elif frac < 0.50 or pres > 0.020:
                dreason = 'door_face_not_planar'
            elif stale:
                dreason = 'door_reference_stale'
            elif abs(float(nv[2])) > 0.80:
                dreason = 'door_face_not_vertical'
            else:
                Di = D[inmask]
                m_face = np.mean(Di, axis=0)
                delta = centre - m_face
                if float(nv @ delta) < 0.0:
                    nv = -nv
                if abs(float(nv @ delta)) < 0.002:
                    dreason = 'door_normal_side_ambiguous'
                elif abs(float(a @ nv)) > 0.30:
                    dreason = 'bar_axis_not_face_parallel'
                else:
                    nvec = nv
                    inl = int(np.count_nonzero(inmask))
                    plres = pres

    out['door_face']['reason'] = dreason
    if dreason is not None:
        for k in ('protrusion_m', 'protrusion_sigma_m', 'rear_clearance_m', 'rear_clearance_sigma_m'):
            out['unavailable_reason'][k] = dreason
        out['unavailable_reason']['clearance_verdict'] = dreason
        return out

    out['door_face']['valid'] = True
    out['door_face']['inlier_count'] = inl
    out['door_face']['planarity_residual_m'] = plres
    out['door_face']['normal_outward_unit'] = [float(nvec[0]), float(nvec[1]), float(nvec[2])]
    prot = float((centre - m_face) @ nvec)
    dperp = P - centre
    dperp = dperp - np.outer(dperp @ nvec, nvec)
    Lh = 2.0 * float(np.max(np.linalg.norm(dperp, axis=1)))
    Di = D[inmask]
    Yi = Di - np.mean(Di, axis=0)
    covi = (Yi.T @ Yi) / float(max(Di.shape[0] - 1, 1))
    ei = np.sort(np.linalg.eigvalsh(covi))[::-1]
    Ld = float(np.sqrt(max(float(ei[0]), 0.0) + max(float(ei[1]), 0.0)))
    lever = (Lh * sq / Ld) if (sq > 0.0 and Ld > 0.0) else 0.0
    psig = float(np.sqrt(s * s + sq * sq + lever * lever))
    rclear = prot - r
    rsig = float(np.sqrt(psig * psig + s * s))
    out['protrusion_m'] = prot
    out['protrusion_sigma_m'] = psig
    out['rear_clearance_m'] = rclear
    out['rear_clearance_sigma_m'] = rsig
    if req is None:
        out['unavailable_reason']['clearance_verdict'] = 'required_clearance_not_declared'
    else:
        margin = rclear - req
        if margin > 2.0 * rsig:
            out['clearance_verdict'] = 'fits'
        elif margin < -2.0 * rsig:
            out['clearance_verdict'] = 'too_tight'
        else:
            out['clearance_verdict'] = 'marginal'
    return out


# Host-generated deterministic comparison; scientific settings in critic.json.
from types import SimpleNamespace as _HostCase
from critic_math import compare_expected as _host_compare
from validation import validate_output as _host_validate_output
_HOST_OUTPUT_SCHEMA = {'normal': {'type': 'object', 'additionalProperties': False, 'required': ['decision', 'reject_reason', 'point_count', 'handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m', 'bar_radius_sigma_m', 'bar_fit_residual_m', 'required_pad_gap_m', 'protrusion_m', 'protrusion_sigma_m', 'rear_clearance_m', 'rear_clearance_sigma_m', 'required_clearance_m', 'clearance_verdict', 'pinch_aperture_rad', 'door_face', 'unavailable_reason'], 'properties': {'decision': {'type': 'string', 'enum': ['measure', 'reject']}, 'reject_reason': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'point_count': {'type': 'integer', 'minimum': 0}, 'handle_center_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'handle_center_sigma_m': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'bar_axis_unit': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'bar_radius_m': {'type': ['number', 'null'], 'minimum': 0}, 'bar_radius_sigma_m': {'type': ['number', 'null'], 'minimum': 0}, 'bar_fit_residual_m': {'type': ['number', 'null'], 'minimum': 0}, 'required_pad_gap_m': {'type': ['number', 'null'], 'minimum': 0}, 'protrusion_m': {'type': ['number', 'null']}, 'protrusion_sigma_m': {'type': ['number', 'null'], 'minimum': 0}, 'rear_clearance_m': {'type': ['number', 'null']}, 'rear_clearance_sigma_m': {'type': ['number', 'null'], 'minimum': 0}, 'required_clearance_m': {'type': ['number', 'null'], 'minimum': 0}, 'clearance_verdict': {'type': ['string', 'null'], 'enum': ['fits', 'marginal', 'too_tight', None]}, 'pinch_aperture_rad': {'type': 'null'}, 'door_face': {'type': 'object', 'additionalProperties': False, 'required': ['valid', 'reason', 'inlier_count', 'planarity_residual_m', 'normal_outward_unit', 'freshness'], 'properties': {'valid': {'type': 'boolean'}, 'reason': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', None]}, 'inlier_count': {'type': ['integer', 'null'], 'minimum': 0}, 'planarity_residual_m': {'type': ['number', 'null'], 'minimum': 0}, 'normal_outward_unit': {'type': ['array', 'null'], 'items': {'type': 'number'}, 'minItems': 3, 'maxItems': 3}, 'freshness': {'type': 'string', 'enum': ['verified', 'gap_only', 'unknown', 'stale']}}}, 'unavailable_reason': {'type': 'object', 'additionalProperties': False, 'required': ['handle_center_m', 'handle_center_sigma_m', 'bar_axis_unit', 'bar_radius_m', 'bar_radius_sigma_m', 'bar_fit_residual_m', 'required_pad_gap_m', 'protrusion_m', 'protrusion_sigma_m', 'rear_clearance_m', 'rear_clearance_sigma_m', 'clearance_verdict', 'pinch_aperture_rad'], 'properties': {'handle_center_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'handle_center_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'bar_axis_unit': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'bar_radius_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'bar_radius_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'bar_fit_residual_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'required_pad_gap_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', None]}, 'protrusion_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', None]}, 'protrusion_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', None]}, 'rear_clearance_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', None]}, 'rear_clearance_sigma_m': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', None]}, 'clearance_verdict': {'type': ['string', 'null'], 'enum': ['no_detection', 'too_few_points', 'not_bar_like', 'bar_section_unidentified', 'door_reference_missing', 'door_face_unresolved', 'door_reference_mixed', 'door_face_not_planar', 'door_reference_stale', 'door_face_not_vertical', 'door_normal_side_ambiguous', 'bar_axis_not_face_parallel', 'required_clearance_not_declared', None]}, 'pinch_aperture_rad': {'type': ['string', 'null'], 'enum': ['gripper_calibration_not_public', None]}}}}}, 'rejection': None}

def _host_measure(output, case, api):
    expected = expected_output(case, api)
    _host_validate_output(expected, _HOST_OUTPUT_SCHEMA)
    return _host_compare(output, expected, api.parameters['host_comparison'])

def evaluate(output, case, api):
    return _host_measure(output, case, api)

def check_effect(event, api):
    if not event.checkpoint.reached:
        return {'status':'unknown','measurements':{},'reason':'output checkpoint unavailable'}
    if len(event.subjects) != 1:
        raise ValueError('expected-output recipe requires one subject')
    subject = event.subjects[0]
    case = _HostCase(inputs=subject.inputs, context=event.public_context)
    measured = _host_measure(subject.output, case, api)
    return {'status':'pass' if measured['score'] >= api.parameters['host_comparison']['effect_min_quality'] else 'fail',
            'measurements':measured['measurements'],'reason':'all independent expected output fields'}

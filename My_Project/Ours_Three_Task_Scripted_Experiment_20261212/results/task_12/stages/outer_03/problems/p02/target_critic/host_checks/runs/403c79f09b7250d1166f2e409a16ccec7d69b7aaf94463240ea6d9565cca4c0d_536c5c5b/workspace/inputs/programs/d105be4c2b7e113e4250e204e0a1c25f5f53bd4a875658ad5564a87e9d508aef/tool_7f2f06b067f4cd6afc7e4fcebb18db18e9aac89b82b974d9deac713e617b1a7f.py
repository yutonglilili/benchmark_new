import numpy as np

try:
    from scipy.spatial import KDTree as _KDTree
except Exception:
    _KDTree = None


def _cloud(value):
    if value is None:
        return np.empty((0, 3), dtype=float)
    try:
        arr = np.asarray(value, dtype=float)
    except Exception:
        return np.empty((0, 3), dtype=float)
    if arr.size == 0:
        return np.empty((0, 3), dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        try:
            arr = arr.reshape((-1, 3))
        except Exception:
            return np.empty((0, 3), dtype=float)
    return arr[np.isfinite(arr).all(axis=1)]


def _pca(P):
    c = np.mean(P, axis=0)
    X = P - c
    C = (X.T @ X) / float(max(P.shape[0] - 1, 1))
    vals, vecs = np.linalg.eigh(C)
    return c, np.asarray(vals, dtype=float), np.asarray(vecs, dtype=float)


def _oriented_axis(vecs):
    a = np.asarray(vecs[:, 2], dtype=float).copy()
    norm = float(np.linalg.norm(a))
    if norm > 0.0:
        a = a / norm
    j = int(np.argmax(np.abs(a)))
    if a[j] < 0.0:
        a = -a
    return a


def _nn_blocked(P):
    n = int(P.shape[0])
    out = np.empty(n, dtype=float)
    block = max(1, min(512, 1000000 // max(1, n)))
    for start in range(0, n, block):
        stop = min(n, start + block)
        q = P[start:stop]
        diff = q[:, None, :] - P[None, :, :]
        d2 = np.einsum('ijk,ijk->ij', diff, diff)
        rows = np.arange(stop - start)
        d2[rows, np.arange(start, stop)] = np.inf
        out[start:stop] = np.sqrt(np.min(d2, axis=1))
    return float(np.median(out))


def _nn_median(P):
    n = int(P.shape[0])
    if n <= 1400:
        diff = P[:, None, :] - P[None, :, :]
        d2 = np.einsum('ijk,ijk->ij', diff, diff)
        np.fill_diagonal(d2, np.inf)
        return float(np.median(np.sqrt(np.min(d2, axis=1))))
    if _KDTree is not None:
        try:
            dist, _ = _KDTree(P).query(P, k=2, workers=-1)
            return float(np.median(dist[:, 1]))
        except Exception:
            pass
    return _nn_blocked(P)


def _reject(N, reason):
    return {
        'decision': 'reject',
        'reject_reason': reason,
        'handle_center_m': None,
        'handle_center_sigma_m': None,
        'bar_axis_unit': None,
        'bar_radius_m': None,
        'bar_radius_sigma_m': None,
        'required_pad_gap_m': None,
        'protrusion_m': None,
        'protrusion_sigma_m': None,
        'pinch_aperture_rad': None,
        'point_count': int(N),
        'unavailable_reason': {
            'handle_center_m': reason,
            'bar_axis_unit': reason,
            'bar_radius_m': reason,
            'required_pad_gap_m': reason,
            'protrusion_m': reason,
            'pinch_aperture_rad': 'gripper_calibration_not_public',
        },
    }


def _door_plane(D, c, missing):
    if missing:
        return {'resolved': False, 'reason': 'door_plane_missing'}
    M = int(D.shape[0])
    if M < 50:
        return {'resolved': False, 'reason': 'door_plane_unresolved'}
    m, ld, Vd = _pca(D)
    l0d = float(ld[0])
    l1d = float(ld[1])
    if not np.isfinite(l1d) or l1d <= 0.0:
        return {'resolved': False, 'reason': 'door_plane_unresolved'}
    ratio = l0d / l1d
    if not np.isfinite(ratio) or ratio > 0.05:
        return {'resolved': False, 'reason': 'door_plane_unresolved'}
    n = np.asarray(Vd[:, 0], dtype=float).copy()
    delta = np.asarray(c, dtype=float) - m
    if float(n @ delta) < 0.0:
        n = -n
    q = float(np.max((D - m) @ n))
    return {'resolved': True, 'reason': None, 'm': m, 'n': n, 'q': q, 'l0d': l0d}


def run(inputs):
    P = _cloud(inputs.get('handle_points_m'))
    N = int(P.shape[0])
    if N == 0:
        return _reject(0, 'no_detection')
    if N < 10:
        return _reject(N, 'too_few_points')
    c, vals, vecs = _pca(P)
    l0 = float(vals[0])
    l1 = float(vals[1])
    l2 = float(vals[2])
    if l1 <= 0.0 or (l2 / l1) < 2.0 or (l0 / l1) < 0.05:
        return _reject(N, 'not_bar_like')
    D = _cloud(inputs.get('door_points_m'))
    missing = inputs.get('door_points_m') is None
    plane = _door_plane(D, c, missing)
    if plane['resolved'] and float(plane['q']) < 0.002:
        return _reject(N, 'handle_not_protruding')
    a = _oriented_axis(vecs)
    delta = P - c
    along = delta @ a
    perp = delta - along[:, None] * a
    r = float(np.max(np.linalg.norm(perp, axis=1)))
    s = _nn_median(P)
    if missing:
        prot_reason = 'door_plane_missing'
        prot = None
        psig = None
    elif not plane['resolved']:
        prot_reason = 'door_plane_unresolved'
        prot = None
        psig = None
    else:
        m = plane['m']
        nvec = plane['n']
        q = float(plane['q'])
        if abs(float(nvec @ (c - m))) < 0.001:
            prot_reason = 'door_normal_ambiguous'
            prot = None
            psig = None
        elif q > 0.08:
            prot_reason = 'door_plane_inconsistent'
            prot = None
            psig = None
        else:
            prot_reason = None
            prot = q
            psig = float(np.hypot(0.5 * s, np.sqrt(max(float(plane['l0d']), 0.0))))
    return {
        'decision': 'measure',
        'reject_reason': None,
        'handle_center_m': [float(x) for x in c],
        'handle_center_sigma_m': [float(0.5 * s), float(0.5 * s), float(0.5 * s)],
        'bar_axis_unit': [float(x) for x in a],
        'bar_radius_m': float(r),
        'bar_radius_sigma_m': float(0.5 * s),
        'required_pad_gap_m': float(2.0 * r),
        'protrusion_m': prot,
        'protrusion_sigma_m': psig,
        'pinch_aperture_rad': None,
        'point_count': N,
        'unavailable_reason': {
            'handle_center_m': None,
            'bar_axis_unit': None,
            'bar_radius_m': None,
            'required_pad_gap_m': None,
            'protrusion_m': prot_reason,
            'pinch_aperture_rad': 'gripper_calibration_not_public',
        },
    }

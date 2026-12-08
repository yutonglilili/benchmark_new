"""Cup grasp axis from multi-slab robust circle fits with a single-view calibration

Fits the cup body circle to the rim disc at three thicknesses plus a fixed-radius fit
on the rim band, averages the four centres and removes the systematic single-view bias
(the fitted centre always slides toward the camera by a few millimetres) with a fixed
linear calibration in the horizontal direction from the cloud AABB centre to its
centroid.  Heights come from the cloud top corrected for the depth tail and a fixed
cup height that switches from the standing height to 2R for a cup lying on its side.
"""

import numpy as np

R_BODY = 0.041          # published cup body radius (task contract)
CUP_HEIGHT = 0.1071     # cup body height, fixed asset dimension
LYING_HEIGHT = 0.082    # 2 * R_BODY: cup lying on its side
TOP_BIAS = 0.00236      # cloud top sits this far above the true cup top
MIN_POINTS = 12


def _band(P, frac):
    """Top `frac` of the cloud by height (rim neighbourhood)."""
    z = P[:, 2]
    thr = z.min() + (1.0 - frac) * (z.max() - z.min())
    B = P[z >= thr]
    return B if len(B) >= 6 else P


def _slab(P, thick):
    """Top `thick` metres of the cloud (rim disc, near-horizontal)."""
    z = P[:, 2]
    S = P[z >= z.max() - thick]
    return S if len(S) >= 6 else P


def _circle(A, r=None, c0=None, iters=80, hub=2.5, rmin=0.028, rmax=0.055):
    """Huber-IRLS Gauss-Newton circle fit; r=None -> free radius.

    Returns (centre_xy, radius, residuals |d|-r).
    """
    A = np.asarray(A, float)
    c = np.asarray(c0 if c0 is not None else A.mean(0), float)
    rr = float(r) if r is not None else 0.5 * (rmin + rmax)
    for _ in range(iters):
        d = A - c
        dist = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
        res = dist - rr
        s = 1.4826 * np.median(np.abs(res)) + 1e-6
        u = np.abs(res) / (hub * s)
        w = np.where(u <= 1.0, 1.0, 1.0 / np.maximum(u, 1e-9))
        J = np.c_[-d[:, 0] / dist, -d[:, 1] / dist]
        if r is None:
            J = np.c_[J, -np.ones_like(dist)]
            H = (J * w[:, None]).T @ J + 1e-9 * np.eye(3)
            g = (w[:, None] * res[:, None] * J).sum(0)
            try:
                step = np.linalg.solve(H, g)
            except np.linalg.LinAlgError:
                break
            sn = float(np.linalg.norm(step))
            if not np.isfinite(sn):
                break
            if sn > 0.02:
                step = step * (0.02 / sn)
            c = c - step[:2]
            rr = float(np.clip(rr - step[2], rmin, rmax))
        else:
            H = (J * w[:, None]).T @ J + 1e-9 * np.eye(2)
            g = (w[:, None] * res[:, None] * J).sum(0)
            try:
                step = np.linalg.solve(H, g)
            except np.linalg.LinAlgError:
                break
            sn = float(np.linalg.norm(step))
            if not np.isfinite(sn):
                break
            if sn > 0.02:
                step = step * (0.02 / sn)
            c = c - step
        if sn < 1e-11:
            break
    d = A - c
    dist = np.linalg.norm(d, axis=1)
    return c, rr, dist - rr


def _rim_normal_z(B):
    """|z| component of the plane normal fitted to the top band."""
    C = B - B.mean(0)
    _, V = np.linalg.eigh(C.T @ C)
    n = V[:, 0]
    nn = float(np.linalg.norm(n))
    return 1.0 if nn < 1e-12 else abs(float(n[2] / nn))


def _pca_axis_center(P):
    """Centre of a fixed-radius circle fitted to the cloud seen along its main axis."""
    c0 = P.mean(0)
    C = P - c0
    _, V = np.linalg.eigh(C.T @ C)
    u = V[:, -1]
    u = u / max(float(np.linalg.norm(u)), 1e-12)
    b1 = np.cross(u, np.array([0.0, 0.0, 1.0]))
    if np.linalg.norm(b1) < 1e-6:
        b1 = np.cross(u, np.array([1.0, 0.0, 0.0]))
    b1 = b1 / np.linalg.norm(b1)
    b2 = np.cross(u, b1)
    Q = np.c_[C @ b1, C @ b2]
    c2, _, _ = _circle(Q, R_BODY, c0=np.zeros(2))
    t = C @ u
    tc = 0.5 * (t.max() + t.min())
    return c0 + c2[0] * b1 + c2[1] * b2 + tc * u


def _view_dir(P):
    """Horizontal direction from the cloud AABB centre to its centroid (camera side)."""
    v = P.mean(0)[:2] - 0.5 * (P.min(0) + P.max(0))[:2]
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else np.zeros(2)


def _span_model(ratio):
    """Cup height seen along z: full height upright, 2R lying, linear ramp between."""
    if ratio >= 1.05:
        return CUP_HEIGHT
    if ratio <= 0.85:
        return LYING_HEIGHT
    return LYING_HEIGHT + (ratio - 0.85) / 0.20 * (CUP_HEIGHT - LYING_HEIGHT)

VIEW_COEF = np.array([[4.017, -2.240], [-0.424, -0.042], [0.647, -0.768]])  # mm; rows: intercept, view_x, view_y
TILT_PCA_WEIGHT = 0.75   # principal-axis weight for a tilted cup
LYING_PCA_WEIGHT = 0.50  # principal-axis weight for a cup on its side

def _axis_raw(P):
    """Average of three free-radius slab fits and one fixed-radius rim-band fit."""
    c0 = 0.5 * (P.min(0) + P.max(0))[:2]
    centres = []
    resid = []
    for A, r in ((_slab(P, 0.010)[:, :2], None),
                 (_slab(P, 0.020)[:, :2], None),
                 (_slab(P, 0.030)[:, :2], None),
                 (_band(P, 0.15)[:, :2], R_BODY)):
        c, _, res = _circle(A, r, c0=c0)
        centres.append(c)
        resid.append(res)
    return np.mean(np.array(centres), axis=0), np.concatenate(resid)


def _estimate(P):
    lo = P.min(0)
    hi = P.max(0)
    span = hi - lo
    midrange = 0.5 * (lo + hi)
    ratio = float(span[2] / max(span[0], span[1], 1e-9))
    nz = _rim_normal_z(_band(P, 0.15))
    upright = (ratio >= 1.05) and (nz >= 0.90)
    tilted = (ratio >= 1.05) and (nz < 0.90)
    resid = None
    if upright:
        raw, resid = _axis_raw(P)
        v = _view_dir(P)
        bias = (np.array([1.0, v[0], v[1]]) @ VIEW_COEF).astype(float) / 1000.0
        ax = np.asarray(raw, float) - bias
    else:
        try:
            c3 = np.asarray(_pca_axis_center(P)[:2], float)
        except Exception:
            c3 = midrange[:2]
        w = TILT_PCA_WEIGHT if tilted else LYING_PCA_WEIGHT
        ax = w * np.asarray(c3, float) + (1.0 - w) * midrange[:2]
    outlier = 0.15
    rms = 0.0
    if resid is not None and len(resid) > 4:
        med = float(np.median(resid))
        scale = 1.4826 * float(np.median(np.abs(resid - med))) + 1e-6
        outlier = float(np.mean(np.abs(resid - med) > max(3.0 * scale, 0.004)))
        rms = scale
    top = float(hi[2]) - TOP_BIAS
    height = _span_model(ratio)
    axis = [float(ax[0]), float(ax[1])]
    mid = float(top - 0.5 * height)
    support = float(top - height)
    if not all(np.isfinite(v) for v in axis + [mid, support]):
        return _fallback(P)
    verdict = "commit"
    if upright and rms > 0.02:
        verdict = "re-detect"
    return {"axis_xy_world": axis,
            "mid_height_z_world": mid,
            "radius_m": R_BODY,
            "approach_direction_world": [0.0, 0.0, -1.0],
            "support_z_world": support,
            "outlier_fraction": float(np.clip(outlier, 0.0, 1.0)),
            "verdict": verdict}



def _prepare(inputs):
    """Finite (N,3) world-frame point array from the public tool input."""
    pts = inputs["points_world"] if isinstance(inputs, dict) else inputs
    P = np.asarray(pts, dtype=float)
    if P.ndim != 2 or P.shape[0] < 1 or P.shape[1] < 3:
        raise ValueError("points_world is not an (N,3) array")
    P = P[:, :3]
    P = P[np.isfinite(P).all(axis=1)]
    if len(P) > 3:
        P = np.unique(P, axis=0)
    if len(P) < 1:
        raise ValueError("no finite rows")
    return P


def _fallback(P):
    """Degenerate or unusable cloud: geometric defaults, never commit."""
    if len(P) < 1:
        axis = [0.0, 0.0]
        mid = 0.0
    else:
        lo = P.min(0)
        hi = P.max(0)
        axis = [float(0.5 * (lo[0] + hi[0])), float(0.5 * (lo[1] + hi[1]))]
        mid = float(P[:, 2].mean())
    return {"axis_xy_world": axis,
            "mid_height_z_world": mid,
            "radius_m": R_BODY,
            "approach_direction_world": [0.0, 0.0, -1.0],
            "support_z_world": float(mid - 0.5 * CUP_HEIGHT),
            "outlier_fraction": 0.5,
            "verdict": "re-detect"}


def run(inputs):
    """Estimate the cup grasp-axis fields from one saved get_object_pose surface."""
    try:
        P = _prepare(inputs)
    except Exception:
        return _fallback(np.zeros((0, 3)))
    if len(P) < MIN_POINTS:
        return _fallback(P)
    try:
        return _estimate(P)
    except Exception:
        return _fallback(P)

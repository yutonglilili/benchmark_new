"""Cup grasp axis from single-view surface clouds: robust circle fits plus a
single-view bias calibration.

Observed on the recorded get_object_pose captures:

* The segmented cloud of a standing cup is the *near* half of the body wall plus
  the near part of the rim.  A circle fitted to such a one-sided arc always
  slides toward the camera, by 2-6 mm depending on how much of the arc is
  sampled.  The slide is systematic and smooth in the horizontal direction from
  the cloud AABB centre to its centroid (the only view cue available), so it is
  removed with a small fixed calibration on that cue.
* The cloud top sits a couple of millimetres above the true cup top and the bias
  shrinks as the cloud gets denser (larger centroid offset); a two-term model of
  the same cue corrects it.  The bottom of the cup is usually occluded by the
  support, so the stand height is reconstructed as
  ``cloud_top - top_bias - cup_height``.
* A cup lying on its side has a much smaller z-span than its horizontal span.
  There the axis is horizontal, so the axis position is taken from the mid-range
  of the cross-section (the symmetric support of the projected circle) blended
  with the cloud AABB centre, and the body height is 2R.
* Flat, sparse patches (a fragment of wall or support) cannot carry an axis;
  those are reported as ``re-detect``.

All constants below are geometric properties of the published cup mesh or
calibrations fitted on the recorded development captures; nothing is read from
the environment at run time.
"""

import numpy as np

R_BODY = 0.041          # published cup body radius (task contract)
CUP_HEIGHT = 0.1071     # standing cup body height (mesh dimension)
LYING_HEIGHT = 0.0813   # 2R-ish height of the cup lying on its side
MIN_POINTS = 30         # fewer rows than this cannot pin an axis
MIN_Z_SPAN = 0.030      # flatter than this is a patch, not a cup body

# delta = truth - raw_fit, in mm, as a function of [1, vx, vy, vx*vy, vx^2, vy^2]
# where v is the unit horizontal direction from the cloud AABB centre to its
# centroid (the single view cue).  Fitted on the recorded standing-cup captures.
VIEW_COEF_QUAD = np.array([
    [-3.076, 1.753],
    [-0.618, 0.203],
    [-0.696, 0.675],
    [0.085, -0.190],
    [-2.135, 1.299],
    [-0.941, 0.454],
])
# cloud_top - true_top in mm for a standing cup: a + b * |v|
TOP_BIAS_UPRIGHT = (3.057, -80.505)
TOP_BIAS_LYING = 1.25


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


def _circle(A, r=None, c0=None, iters=100, hub=2.5, rmin=0.028, rmax=0.055):
    """Huber-IRLS Gauss-Newton circle fit in a 2D plane; r=None -> free radius."""
    A = np.asarray(A, float)
    c = np.asarray(c0 if c0 is not None else A.mean(0), float)
    rr = float(r) if r is not None else 0.5 * (rmin + rmax)
    sn = np.inf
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


def _view_cue(P):
    """Unit horizontal direction from the cloud AABB centre to its centroid."""
    lo, hi = P.min(0), P.max(0)
    v = P.mean(0)[:2] - 0.5 * (lo[:2] + hi[:2])
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return np.zeros(2), 0.0
    return v / n, n


def _upright_axis(P):
    """Median-of-fits circle centre for a standing cup, before calibration."""
    lo, hi = P.min(0), P.max(0)
    c0 = 0.5 * (lo[:2] + hi[:2])
    centres, resid = [], []
    for thick in (0.010, 0.020, 0.030):
        c, _, res = _circle(_slab(P, thick)[:, :2], None, c0=c0)
        centres.append(c)
        resid.append(res)
    c, _, res = _circle(_band(P, 0.15)[:, :2], R_BODY, c0=c0)
    centres.append(c)
    resid.append(res)
    return np.mean(np.array(centres), axis=0), np.concatenate(resid)


def _lying_axis(P):
    """Axis of a horizontal cup: symmetric cross-section support + AABB centre."""
    lo, hi = P.min(0), P.max(0)
    midrange = 0.5 * (lo[:2] + hi[:2])
    cen = P.mean(0)
    C = P - cen
    _, V = np.linalg.eigh(C.T @ C)
    d = V[:, -1].copy()
    if d[2] < 0:
        d = -d
    nd = float(np.linalg.norm(d))
    if nd < 1e-9:
        return midrange
    d = d / nd
    b1 = np.cross(d, np.array([0.0, 0.0, 1.0]))
    nb = float(np.linalg.norm(b1))
    if nb < 1e-6:
        return midrange
    b1 = b1 / nb
    b2 = np.cross(d, b1)
    k = max(1, int(round(0.10 * len(P))))
    q1 = np.sort(C @ b1)
    c1 = 0.5 * float(q1[-k:].mean() + q1[:k].mean())
    q2 = np.sort(C @ b2)
    c2 = 0.5 * float(q2.max() + q2.min())
    t = C @ d
    cd = 0.5 * float(t.max() + t.min())
    axis3 = cen + cd * d + c1 * b1 + c2 * b2
    return 0.5 * np.asarray(axis3[:2], float) + 0.5 * midrange


def _planarity(P):
    """|z| of the thinnest PCA direction of the top band (rim disc) normal."""
    B = _band(P, 0.15)
    C = B - B.mean(0)
    _, V = np.linalg.eigh(C.T @ C)
    return abs(float(V[2, 0]))


def _estimate(P):
    lo, hi = P.min(0), P.max(0)
    span = hi - lo
    z_span = float(span[2])
    ratio = z_span / max(float(span[0]), float(span[1]), 1e-9)
    nz = _planarity(P)
    v, vn = _view_cue(P)
    upright = (ratio >= 1.05) and (nz >= 0.90)
    lying = (not upright) and (ratio <= 1.05) and (ratio >= 0.45)
    resid = None
    if upright:
        raw, resid = _upright_axis(P)
        feats = np.array([1.0, v[0], v[1], v[0] * v[1], v[0] * v[0], v[1] * v[1]])
        axis = np.asarray(raw, float) + (feats @ VIEW_COEF_QUAD) / 1000.0
        height = CUP_HEIGHT
        top_bias = (TOP_BIAS_UPRIGHT[0] + TOP_BIAS_UPRIGHT[1] * vn) / 1000.0
    elif lying:
        axis = _lying_axis(P)
        height = LYING_HEIGHT
        top_bias = TOP_BIAS_LYING / 1000.0
    else:
        axis = 0.5 * (lo[:2] + hi[:2])
        height = CUP_HEIGHT
        top_bias = (TOP_BIAS_UPRIGHT[0] + TOP_BIAS_UPRIGHT[1] * vn) / 1000.0
    top = float(hi[2]) - top_bias
    mid = top - 0.5 * height
    support = top - height
    if not np.all(np.isfinite([axis[0], axis[1], mid, support])):
        return _fallback(P)
    outlier = 0.15
    rms = 0.0
    if resid is not None and len(resid) > 4:
        med = float(np.median(resid))
        scale = 1.4826 * float(np.median(np.abs(resid - med))) + 1e-6
        outlier = float(np.mean(np.abs(resid - med) > max(3.0 * scale, 0.004)))
        rms = scale
    verdict = "commit"
    if len(P) < MIN_POINTS or z_span < MIN_Z_SPAN or rms > 0.02:
        verdict = "re-detect"
    elif not upright and not lying:
        verdict = "re-detect"
    return {
        "axis_xy_world": [float(axis[0]), float(axis[1])],
        "mid_height_z_world": float(mid),
        "radius_m": R_BODY,
        "approach_direction_world": [0.0, 0.0, -1.0],
        "support_z_world": float(support),
        "outlier_fraction": float(np.clip(outlier, 0.0, 1.0)),
        "verdict": verdict,
    }


def _fallback(P):
    """Degenerate cloud: mid-range defaults, never commit."""
    if len(P) < 1:
        axis = [0.0, 0.0]
        mid = 0.0
    else:
        lo, hi = P.min(0), P.max(0)
        axis = [float(0.5 * (lo[0] + hi[0])), float(0.5 * (lo[1] + hi[1]))]
        mid = float(P[:, 2].mean())
    return {
        "axis_xy_world": axis,
        "mid_height_z_world": mid,
        "radius_m": R_BODY,
        "approach_direction_world": [0.0, 0.0, -1.0],
        "support_z_world": float(mid - 0.5 * CUP_HEIGHT),
        "outlier_fraction": 0.5,
        "verdict": "re-detect",
    }


def run(inputs):
    """Estimate the cup grasp-axis fields from one saved get_object_pose surface."""
    try:
        P = _prepare(inputs)
    except Exception:
        return _fallback(np.zeros((0, 3)))
    if len(P) < 12:
        return _fallback(P)
    try:
        return _estimate(P)
    except Exception:
        return _fallback(P)

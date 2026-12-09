"""Door-panel surface frame from one filtered world point cloud (edge-anchored).

Given the world points of one segmented door-panel capture, return the panel
centre (world, m) and the unit panel-face normal (world, sign not significant).

Pipeline
--------
1. Trimmed PCA plane fit: a least-squares plane is refined by rejecting points
   whose signed distance exceeds ``max(k * MAD, floor)``; the plane point is
   the inlier mean shifted by the median residual, so the fit locks onto the
   dominant face instead of being dragged by handle / slab-edge points.
2. The face normal is horizontalised (the door panel is a vertical face, so the
   measured normal is projected into the world XY plane) and oriented outward
   (towards +X, i.e. away from the cabinet body / towards the room).
3. An orthonormal in-plane frame is built: ``ev`` = world +Z projected on the
   face, ``eh = ev x n``.
4. The in-plane centre is anchored on the two panel edges that a partial view
   still shows: the low-``ev`` edge (panel bottom) and the high-``eh`` edge
   (panel free side). Both are offset by the calibrated panel half-extents, so
   an occlusion window or a sliver that does not span the whole face does not
   pull the centre towards the observed points. The anchor is shrunk 10 %
   towards the observed-window midpoint, which leaves full-face views untouched
   and limits the error when the anchored edge is the truncated one.
5. The observed depth samples lie on the visible face, which sits about
   ``FACE_SETBACK`` in front of the panel mid-plane; the centre is moved back
   along -n by that amount.

Calibration priors come from the published door asset (E_door_7 spans
0.38 m x 0.016 m x 0.33 m, thin along the prim's local +Y, i.e. the panel face
normal is R @ (0, 1, 0)) and from the measured edge/face statistics of the
published preview captures.  Limitations: the panel size is assumed constant
(0.38 x 0.33 m), the setback is a constant 5 mm, and a cloud that only shows a
narrow window on the low-``eh`` side cannot reveal which side is truncated
(the centre is then biased along ``eh`` by up to the panel width).
"""
import numpy as np

# --- calibration priors (door mesh E_door_7 and preview edge statistics) ----
PANEL_HALF_WIDTH = 0.19    # 0.38 m panel width  / 2
PANEL_HALF_HEIGHT = 0.168  # 0.33 m panel height / 2 + ~3 mm observed edge bleed
FACE_SETBACK = 0.005       # visible face sits ~5 mm outside the panel mid-plane
MIDPOINT_SHRINK = 0.10     # edge anchor shrunk 10 % towards the observed midpoint

MIN_FIT_POINTS = 12
TRIM_K = 3.0
TRIM_FLOOR_M = 0.004
TRIM_ITERS = 8
EPS = 1e-12


def _as_cloud(raw):
    """Finite (N, 3) float cloud, or None when the value is unusable."""
    try:
        array = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    if array.ndim != 2 or array.shape[1] != 3:
        return None
    array = array[np.isfinite(array).all(axis=1)]
    if array.shape[0] < 3:
        return None
    return array


def _pca_plane(points):
    """Least-squares plane through ``points``: (mean, unit normal, singular values)."""
    mean = points.mean(axis=0)
    _, singular, vt = np.linalg.svd(points - mean, full_matrices=False)
    normal = vt[2]
    norm = float(np.linalg.norm(normal))
    if norm <= EPS:
        normal = np.array([0.0, 0.0, 1.0])
    else:
        normal = normal / norm
    return mean, normal, singular


def _robust_plane(points, k=TRIM_K, floor=TRIM_FLOOR_M, iters=TRIM_ITERS):
    """Trimmed PCA plane fit; returns (mean, normal, median_residual, inlier mask, mad)."""
    mean, normal, _ = _pca_plane(points)
    count = points.shape[0]
    keep_min = max(MIN_FIT_POINTS, int(0.1 * count))
    mask = np.ones(count, dtype=bool)
    residual = (points - mean) @ normal
    med = float(np.median(residual))
    mad = float(np.median(np.abs(residual - med))) * 1.4826
    for _ in range(iters):
        tol = max(k * max(mad, 1e-6), floor)
        new_mask = np.abs(residual - med) <= tol
        if int(new_mask.sum()) < keep_min or np.array_equal(new_mask, mask):
            break
        mask = new_mask
        mean, normal, _ = _pca_plane(points[mask])
        residual = (points - mean) @ normal
        med = float(np.median(residual))
        mad = float(np.median(np.abs(residual - med))) * 1.4826
    tol = max(k * max(mad, 1e-6), floor)
    mask = np.abs(residual - med) <= tol
    if int(mask.sum()) < keep_min:
        mask = np.ones(count, dtype=bool)
        med = 0.0
    return mean, normal, med, mask, mad


def _panel_frame(normal):
    """Horizontalised, outward-oriented face normal plus in-plane axes (ev, eh)."""
    n = np.asarray(normal, dtype=float)
    n = n / max(float(np.linalg.norm(n)), EPS)
    horizontal = np.array([n[0], n[1], 0.0])
    if np.linalg.norm(horizontal) <= 1e-9:
        horizontal = np.array([1.0, 0.0, 0.0])
    horizontal = horizontal / np.linalg.norm(horizontal)
    if horizontal[0] < 0.0:
        horizontal = -horizontal
    up = np.array([0.0, 0.0, 1.0])
    ev = up - float(up @ horizontal) * horizontal
    ev_norm = float(np.linalg.norm(ev))
    if ev_norm <= 1e-9:
        ev = np.array([0.0, 1.0, 0.0]) - float(np.array([0.0, 1.0, 0.0]) @ horizontal) * horizontal
        ev_norm = max(float(np.linalg.norm(ev)), EPS)
    ev = ev / ev_norm
    eh = np.cross(ev, horizontal)
    eh = eh / max(float(np.linalg.norm(eh)), EPS)
    return horizontal, eh, ev


def run(inputs):
    """Return {'center_world', 'normal_world', ...} for one door-panel cloud."""
    points = _as_cloud(inputs.get("points_world") if isinstance(inputs, dict) else None)
    if points is None:
        return {"center_world": [0.0, 0.0, 0.0], "normal_world": [1.0, 0.0, 0.0],
                "valid": False, "reason": "unusable points_world"}

    mean, normal, med, mask, mad = _robust_plane(points)
    inliers = points[mask]
    plane_point = mean + med * normal
    outward, eh, ev = _panel_frame(normal)

    u = (inliers - plane_point) @ eh
    v = (inliers - plane_point) @ ev
    u_lo, u_hi = float(np.min(u)), float(np.max(u))
    v_lo, v_hi = float(np.min(v)), float(np.max(v))

    # Edge anchor, shrunk 10 % towards the observed-window midpoint: the anchor
    # is unbiased when the panel edge is really in view (the usual case) and the
    # small midpoint term only limits the damage on a window that cuts the edge
    # on the anchored side.
    u_centre = (1.0 - MIDPOINT_SHRINK) * (u_hi - PANEL_HALF_WIDTH) + MIDPOINT_SHRINK * 0.5 * (u_lo + u_hi)
    v_centre = (1.0 - MIDPOINT_SHRINK) * (v_lo + PANEL_HALF_HEIGHT) + MIDPOINT_SHRINK * 0.5 * (v_lo + v_hi)

    centre = plane_point + u_centre * eh + v_centre * ev - FACE_SETBACK * outward

    diagnostics = {
        "valid": True,
        "point_count": int(points.shape[0]),
        "inlier_count": int(mask.sum()),
        "plane_mad_m": float(mad),
        "plane_median_residual_m": float(med),
        "u_range_m": [u_lo, u_hi],
        "v_range_m": [v_lo, v_hi],
        "panel_extent_used_m": [2.0 * PANEL_HALF_WIDTH, 2.0 * PANEL_HALF_HEIGHT],
    }
    return {
        "center_world": [float(c) for c in centre],
        "normal_world": [float(c) for c in outward],
        "diagnostics": diagnostics,
    }

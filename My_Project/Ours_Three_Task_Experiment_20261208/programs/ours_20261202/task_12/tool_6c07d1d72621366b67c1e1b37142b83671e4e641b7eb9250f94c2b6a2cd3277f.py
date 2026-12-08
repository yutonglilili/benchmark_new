"""Door-face frame recovery from one saved get_object_pose point capture.

The tool reads only the captured door surface points (world frame, metres) and
returns a door-aligned frame: centre, unit panel normal, unit hinge axis
(in-plane, closest to world up, positive Z), the width axis that closes the
right-handed triad, plus the visible spans, thickness and a planarity score.
No reported pose/quaternion is used or needed.
"""

import math

import numpy as np

# --- constants -------------------------------------------------------------
DOOR_WIDTH_M = 0.3795          # panel width of the captured door asset (m)
DOOR_HEIGHT_M = 0.3004         # panel height covered by the captures (m)
MAX_THICKNESS_M = 0.2          # critic rejects thicker "panels"
MIN_POINTS = 20                # contract: N >= 20 finite points
MIN_PATCH_SPAN_M = 0.03        # smaller than this is not a plannable patch
MIN_PATCH_DENSITY = 3000.0     # points per m^2 of fitted patch
MAX_PLANE_RMS_M = 0.010        # trimmed residual of a real surface sample
END_BAND_FRAC = 0.06
END_BAND_MIN_M = 0.012
CUT_RATIO = 0.8                # patch narrower than 0.8*prior -> one end cut
TRIM_SIGMA = 3.0
Z_PRIOR_OFFSET_M = 0.015    # constant hinge-axis prior correction (see card)
COMPLETE_WIDTH = True
UP = np.array([0.0, 0.0, 1.0])


def _refusal(reason, count=0):
    return {"usable": False, "reason": reason, "point_count": int(count)}


def _points(inputs):
    """Finite (N,3) float points from the capture, or (None, reason)."""
    if not isinstance(inputs, dict):
        return None, "capture inputs must be a mapping carrying points_world"
    raw = inputs.get("points_world")
    if raw is None:
        return None, "capture carries no points_world array"
    try:
        arr = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None, "points_world is not a numeric array"
    if arr.ndim != 2 or arr.shape[0] < MIN_POINTS or arr.shape[1] < 3:
        return None, "points_world is not an (N>=%d, 3) array" % MIN_POINTS
    arr = arr[:, :3]
    arr = arr[np.isfinite(arr).all(axis=1)]
    if len(arr) < MIN_POINTS:
        return None, "capture holds fewer than %d finite points" % MIN_POINTS
    return arr, None


def _pca(points):
    """Eigen-decomposition of the covariance, largest eigenvector first."""
    centre = points.mean(axis=0)
    centred = points - centre
    cov = (centred.T @ centred) / max(len(points), 1)
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    return centre, vectors[:, order[0]], vectors[:, order[1]], vectors[:, order[2]], values[order]


def _plane(points):
    """Robust panel plane: returns (centre, normal, trimmed residual rms).

    The thin PCA direction of a door patch is already the panel normal; the
    inliers of that plane are then refitted twice so that a stray occluding
    edge or handle does not tilt the plane.
    """
    centre, _e0, _e1, normal, values = _pca(points)
    if not np.all(np.isfinite(normal)) or values[1] <= 0.0:
        return None, None, None
    for _ in range(2):
        t = (points - centre) @ normal
        med = float(np.median(t))
        rms = float(np.sqrt(np.mean((t - med) ** 2)))
        keep = np.abs(t - med) <= max(TRIM_SIGMA * rms, 1e-6)
        if int(keep.sum()) < MIN_POINTS:
            break
        sub_centre, _s0, _s1, sub_normal, sub_values = _pca(points[keep])
        if sub_values[1] <= 0.0 or not np.all(np.isfinite(sub_normal)):
            break
        if abs(float(sub_normal @ normal)) > 0.5:
            normal = sub_normal if float(sub_normal @ normal) > 0.0 else -sub_normal
        centre = sub_centre
    t = (points - centre) @ normal
    med = float(np.median(t))
    rms = float(np.sqrt(np.mean((t - med) ** 2)))
    keep = np.abs(t - med) <= max(TRIM_SIGMA * rms, 1e-6)
    kept = t[keep] if int(keep.sum()) >= MIN_POINTS else t
    trimmed = float(np.sqrt(np.mean((kept - np.median(kept)) ** 2)))
    return centre, normal, trimmed


def _end_spread(u, t, width):
    """Thickness spread of the narrow band at each end of the u axis."""
    band = max(END_BAND_MIN_M, END_BAND_FRAC * width)
    lo = u <= float(u.min()) + band
    hi = u >= float(u.max()) - band

    def spread(mask):
        if int(mask.sum()) < 3:
            return float("inf")
        vals = t[mask]
        return float(np.percentile(vals, 95) - np.percentile(vals, 5))

    return spread(lo), spread(hi)


def _midrange(values, pct=0.5):
    lo, hi = np.percentile(values, [pct, 100.0 - pct])
    return 0.5 * (float(lo) + float(hi)), float(hi) - float(lo)


def run(inputs):
    points, reason = _points(inputs)
    if points is None:
        return _refusal(reason)

    centre0, normal, trimmed_rms = _plane(points)
    if centre0 is None or normal is None or trimmed_rms is None:
        return _refusal("capture geometry is degenerate; no panel plane", len(points))

    normal = normal / np.linalg.norm(normal)

    # hinge axis: world up projected into the panel plane
    hinge = UP - normal * float(UP @ normal)
    if float(np.linalg.norm(hinge)) < 1e-6:            # panel nearly horizontal
        _c, _e0, e1, _n, _v = _pca(points)
        hinge = e1 - normal * float(e1 @ normal)
        if float(np.linalg.norm(hinge)) < 1e-6:
            return _refusal("capture has no in-plane vertical axis", len(points))
    hinge = hinge / np.linalg.norm(hinge)
    if float(hinge[2]) < 0.0:
        hinge = -hinge
    width_axis = np.cross(hinge, normal)
    norm_w = float(np.linalg.norm(width_axis))
    if norm_w < 0.5:
        return _refusal("panel axes do not close a right-handed triad", len(points))
    width_axis = width_axis / norm_w

    centre_q = points - centre0
    u = centre_q @ width_axis
    v = centre_q @ hinge
    t = centre_q @ normal

    span_width = float(u.max() - u.min())
    span_height = float(v.max() - v.min())
    thickness = float(t.max() - t.min())

    # --- usability verdict -------------------------------------------------
    if thickness > MAX_THICKNESS_M:
        return _refusal("patch is %.3f m thick; not a door slab" % thickness, len(points))
    if min(span_width, span_height) < MIN_PATCH_SPAN_M:
        return _refusal("patch is smaller than a plannable door face", len(points))
    _cu, u_span = _midrange(u)
    _cv, v_span = _midrange(v)
    density = float(len(points)) / max(u_span * v_span, 1e-9)
    if trimmed_rms > MAX_PLANE_RMS_M or density < MIN_PATCH_DENSITY:
        return _refusal(
            "capture is an incoherent scatter (planar rms %.3f m, %.0f pts/m2), "
            "not a sampled door surface" % (trimmed_rms, density), len(points))

    # --- centre -----------------------------------------------------------
    centre_u = _cu
    centre_v = _cv
    centre_t, _ = _midrange(t)
    if COMPLETE_WIDTH and span_width < CUT_RATIO * DOOR_WIDTH_M:
        t_low, t_high = _end_spread(u, t, span_width)
        if t_low != t_high:
            # the end where the slab has (almost) no thickness is an occlusion
            # cut, not the panel edge: the panel continues past that end.
            if t_high < t_low:
                centre_u = float(u.min()) + 0.5 * DOOR_WIDTH_M
            else:
                centre_u = float(u.max()) - 0.5 * DOOR_WIDTH_M
    centre = centre0 + width_axis * centre_u + hinge * centre_v + normal * centre_t
    if Z_PRIOR_OFFSET_M:
        centre = centre + UP * Z_PRIOR_OFFSET_M

    widest = max(span_width, span_height)
    linearity = 1.0 - (thickness / widest if widest > 1e-9 else 1.0)
    return {
        "usable": True,
        "center_world": [float(x) for x in centre],
        "normal_world": [float(x) for x in normal],
        "hinge_axis_world": [float(x) for x in hinge],
        "width_axis_world": [float(x) for x in width_axis],
        "span_height_m": float(span_height),
        "span_width_m": float(span_width),
        "thickness_m": float(thickness),
        "surface_linearity": float(min(1.0, max(0.0, linearity))),
        "point_count": int(len(points)),
    }

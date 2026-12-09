"""Sanitised visible-surface volume for ONE saved ``get_object_pose`` door capture.

The tool turns the segmented world point cloud of a door panel into a volume a
recovery planner can trust (centre, world AABB, extent, planarity) and decides
whether the capture is usable at all.  Everything is computed from the cloud the
public localization returned; the pose it reported is used only as a redundant
sanity check on the geometry, never as the answer.

Estimator
---------
1.  Keep the finite rows of ``points_world`` (a capture with no usable rows, or
    fewer than ``MIN_POINTS`` of them, is not re-plannable).
2.  Principal-axis frame of the cloud (eigenvectors of the covariance, largest
    first).  A door panel seen from one camera is a flat slab, so the third axis
    is the panel normal.
3.  Robust spans along the three axes (2 %..98 % midrange).  If the slab is
    thicker than ``MAX_THICKNESS_RATIO`` of its widest in-plane span the segment
    is not a panel at all (a stale or wrong segment) and the capture is refused;
    the same holds for a patch that is too small to plan from.
4.  Slab filter: keep the points within ``max(3 * 1.4826 * MAD, 2 cm)`` of the
    median normal offset, which drops the few stray points that leak off the
    panel plane.
5.  Centre = midpoint of the 2 %..98 % span of the slab inliers expressed in the
    principal frame.  That trimmed midrange approximates the centre of the
    *oriented* bounding volume of the visible patch without being dragged by the
    handful of edge points that a single view always produces.
6.  Bounds = per-axis 5 %..95 % quantile box of the slab inliers (world frame),
    ``extent = bounds_max - bounds_min``.  The 5 % trim removes isolated stray
    points; it under-reports the extreme extents of the patch by roughly a
    millimetre or two, which is deliberate for a planning volume.
7.  Redundant gate: if the localization reported a pose more than
    ``MAX_REPORTED_OFFSET_M`` from this geometric centre, the reported pose and
    the segmented cloud describe different places, so the capture is refused.
    A missing (null / non-finite) reported pose is not evidence of a bad capture.

Known limitations
-----------------
*   A grazing view of the door yields a narrow sliver of points; the centre of
    such a patch can sit 0.1 m away from the centre of the whole visible door
    surface because only a strip of it was captured.  No estimator that sees
    only the strip can recover the missing surface, so a sliver answer should be
    treated as a lower-confidence answer (``surface_linearity`` stays high, but
    ``in_plane_span_m`` is small).
*   ``surface_linearity`` is ``1 - thickness / widest in-plane span`` from the
    trimmed principal spectrum; it is 1 for a paper-thin patch, and it is a
    shape descriptor, not a calibrated probability.
*   The frame is estimated from the captured points only, so the returned box is
    axis aligned in the world, not in the door's own frame.
"""
import numpy as np

MIN_POINTS = 10
MAX_THICKNESS_RATIO = 0.13
MIN_WIDE_SPAN_M = 0.08
MIN_NARROW_SPAN_M = 0.04
SLAB_SIGMA = 3.0
SLAB_MIN_HALF_WIDTH_M = 0.02
CENTER_TRIM_PCT = 2.0
BOUNDS_TRIM_PCT = 5.0
MAX_REPORTED_OFFSET_M = 1.0


def _fail(reason, point_count=0):
    """Refusal: a short reason, no made-up coordinates."""
    return {"usable": False,
            "reason": str(reason)[:160],
            "point_count": int(point_count),
            "center_method": "none"}


def _cloud(value):
    """(N,3) float array of the finite rows, or None."""
    try:
        arr = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.shape[0] < 1:
        return None
    return arr[np.isfinite(arr).all(axis=1)]


def _reported(value):
    try:
        vec = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vec.shape != (3,) or not np.isfinite(vec).all():
        return None
    return vec


def _principal_frame(pts):
    mean = pts.mean(axis=0)
    centred = pts - mean
    cov = centred.T @ centred / max(len(centred), 1)
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    return mean, vectors[:, order], np.clip(values[order], 0.0, None)


def _trim_span(values, pct):
    lo, hi = np.percentile(values, pct), np.percentile(values, 100.0 - pct)
    return float(hi - lo), float(lo), float(hi)


def run(inputs):
    if not isinstance(inputs, dict):
        return _fail("capture is not an input object")
    pts = _cloud(inputs.get("points_world"))
    if pts is None:
        return _fail("capture holds no (N,3) world point cloud")
    n = int(pts.shape[0])
    if n < MIN_POINTS:
        return _fail("only %d finite points, need %d" % (n, MIN_POINTS), n)

    mean, axes, _ = _principal_frame(pts)
    proj = (pts - mean) @ axes
    spans = [_trim_span(proj[:, i], CENTER_TRIM_PCT) for i in range(3)]
    wide = max(spans[0][0], spans[1][0])
    narrow = min(spans[0][0], spans[1][0])
    thin = spans[2][0]
    ratio = thin / wide if wide > 1e-9 else 1.0

    if ratio > MAX_THICKNESS_RATIO:
        return _fail("segment is %.0f mm thick across a %.0f mm patch (%.0f%% of its width): "
                     "not a planar door panel, stale or wrong segment"
                     % (1000.0 * thin, 1000.0 * wide, 100.0 * ratio), n)
    if wide < MIN_WIDE_SPAN_M or narrow < MIN_NARROW_SPAN_M:
        return _fail("visible patch spans only %.0f x %.0f mm, too small to re-plan from"
                     % (1000.0 * narrow, 1000.0 * wide), n)

    normal_off = proj[:, 2]
    median = float(np.median(normal_off))
    mad = 1.4826 * float(np.median(np.abs(normal_off - median))) + 1e-9
    keep = np.abs(normal_off - median) <= max(SLAB_SIGMA * mad, SLAB_MIN_HALF_WIDTH_M)
    inliers = int(keep.sum())
    if inliers < MIN_POINTS:
        return _fail("only %d of %d points lie on the panel slab" % (inliers, n), n)

    slab = pts[keep]
    local = proj[keep]
    lo = np.percentile(local, CENTER_TRIM_PCT, axis=0)
    hi = np.percentile(local, 100.0 - CENTER_TRIM_PCT, axis=0)
    center = mean + axes @ (0.5 * (lo + hi))

    bmin = np.percentile(slab, BOUNDS_TRIM_PCT, axis=0)
    bmax = np.percentile(slab, 100.0 - BOUNDS_TRIM_PCT, axis=0)
    center = np.clip(center, bmin, bmax)

    reported = _reported(inputs.get("reported_position_world"))
    offset = None
    if reported is not None:
        offset = float(np.linalg.norm(reported - center))
        if offset > MAX_REPORTED_OFFSET_M:
            return _fail("geometric centre is %.2f m from the pose the localization reported: "
                         "capture is not the door it claims to be" % offset, n)

    out = {
        "usable": True,
        "point_count": n,
        "center_world": [float(x) for x in center],
        "center_method": "pca_trimmed_oriented_midrange",
        "bounds_min_world": [float(x) for x in bmin],
        "bounds_max_world": [float(x) for x in bmax],
        "extent_world": [float(x) for x in (bmax - bmin)],
        "surface_linearity": float(np.clip(1.0 - ratio, 0.0, 1.0)),
        "panel_thickness_m": float(thin),
        "panel_normal_world": [float(x) for x in axes[:, 2]],
        "in_plane_span_m": [float(spans[0][0]), float(spans[1][0])],
        "inlier_point_count": int(inliers),
    }
    if offset is not None:
        out["reported_pose_offset_m"] = offset
    return out

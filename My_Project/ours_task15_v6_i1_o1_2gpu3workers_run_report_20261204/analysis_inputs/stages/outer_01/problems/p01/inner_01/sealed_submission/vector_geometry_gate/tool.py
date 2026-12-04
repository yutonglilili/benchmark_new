"""Plausibility gate + robust world geometry for one recorded ``get_object_pose``.

Decision problem (frozen): given the prepared public input of a single
``get_object_pose(target_entity, return_bbox_extent=True)`` read, decide whether
the returned world point set is a compact, physically plausible detection of the
requested entity and, when it is, hand back denoised docking/insertion geometry.

Method (definition-following, vectorised):

* P is every row of ``inputs["points"]`` that is finite in all three axes; a
  missing / malformed / zero-length array means N = 0.
* ``center_world``  = componentwise median of P.
* ``extent_m``      = per world axis, percentile(97.5) - percentile(2.5) of P.
* ``anchor_world``  = [median(P_x), median(P_y), percentile(P_z, 97.5)], the
  top-surface point a top-down grasp can approach.
* ``inlier_fraction`` = share of rows with |P_i - center_i| <= extent_i/2 + 1 cm
  on every axis; a compact shell/rim cloud keeps this high, a cloud with far
  outliers does not.
* accepted (``usable`` true) only when N >= 30, every robust extent component is
  finite, and max(extent) <= 0.35 m for a cup/mug prompt (0.90 m otherwise), so
  wall (about 1.7 m), counter (about 2.0 m) and slab segmentations are rejected.
* a rejection returns the four geometry keys as null while ``point_count`` still
  reports the observed N (0 when the segmentation was empty), which keeps the
  caller's diagnostics honest without leaking unusable geometry.

All arithmetic is float64 and the percentile convention is the linear
interpolation of the frozen definition, so the reported metres are the physical
quantities themselves and not rescaled model scores.
"""

import numpy as np

MIN_POINTS = 30
CUP_SIZE_LIMIT_M = 0.35
DEFAULT_SIZE_LIMIT_M = 0.90
INLIER_TOL_M = 0.01
LOW_Q = 2.5
HIGH_Q = 97.5

GEOMETRY_KEYS = ("anchor_world", "center_world", "extent_m", "inlier_fraction")


def _finite_points(value):
    """(N,3) float64 rows of finite numbers; anything unusable becomes (0,3)."""
    if value is None:
        return np.zeros((0, 3), dtype=float)
    try:
        array = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return np.zeros((0, 3), dtype=float)
    if array.size == 0:
        return np.zeros((0, 3), dtype=float)
    if array.ndim != 2 or array.shape[1] != 3:
        if array.size % 3:
            return np.zeros((0, 3), dtype=float)
        array = array.reshape(-1, 3)
    return array[np.isfinite(array).all(axis=1)]


def _requested_name(inputs):
    for key in ("requested_name", "target_entity"):
        value = inputs.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _size_limit(name):
    lowered = name.lower()
    if "cup" in lowered or "mug" in lowered:
        return CUP_SIZE_LIMIT_M
    return DEFAULT_SIZE_LIMIT_M


def _reject(count, reason):
    return dict(usable=False, reason=reason, anchor_world=None, center_world=None,
                extent_m=None, point_count=int(count), inlier_fraction=None)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    name = _requested_name(data)
    limit = _size_limit(name)
    points = _finite_points(data.get("points"))
    count = int(points.shape[0])

    if count == 0:
        return _reject(0, "empty segmentation: no finite world points for %r" % (name,))
    if count < MIN_POINTS:
        return _reject(count, "sparse segmentation: only %d finite points (< %d) for %r"
                       % (count, MIN_POINTS, name))

    low, high = np.percentile(points, [LOW_Q, HIGH_Q], axis=0)
    extent = high - low
    center = np.median(points, axis=0)
    anchor = np.array([center[0], center[1], high[2]], dtype=float)
    largest = float(extent.max())

    if not (np.isfinite(extent).all() and np.isfinite(center).all() and np.isfinite(anchor).all()):
        return _reject(count, "nonfinite robust geometry for %r" % (name,))

    inside = np.all(np.abs(points - center) <= extent / 2.0 + INLIER_TOL_M, axis=1)
    inlier = float(np.mean(inside))

    if largest > limit:
        return _reject(count, "implausible extent: robust size %.3f m exceeds the %.2f m %s limit "
                              "for %r (%d points, %.2f inliers)"
                       % (largest, limit, "cup/mug" if limit == CUP_SIZE_LIMIT_M else "generic",
                          name, count, inlier))

    return dict(usable=True,
                reason="compact %r detection: %d points, robust extent %.3f x %.3f x %.3f m "
                       "within the %.2f m limit, %.2f inlier coverage"
                       % (name, count, float(extent[0]), float(extent[1]), float(extent[2]),
                          limit, inlier),
                anchor_world=[float(v) for v in anchor],
                center_world=[float(v) for v in center],
                extent_m=[float(v) for v in extent],
                point_count=count,
                inlier_fraction=inlier)

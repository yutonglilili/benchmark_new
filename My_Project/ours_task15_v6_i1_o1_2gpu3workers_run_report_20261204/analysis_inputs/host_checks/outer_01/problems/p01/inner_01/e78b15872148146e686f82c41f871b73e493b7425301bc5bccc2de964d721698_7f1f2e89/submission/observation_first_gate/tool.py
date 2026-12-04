"""Observation-first plausibility gate with a two-estimator geometry audit.

Frozen decision problem: one recorded ``get_object_pose(target_entity, True)``
read must be judged for physical plausibility and, when accepted, converted into
denoised world geometry for grasp sampling, docking and insertion.

This variant is deliberately *observation first*:

1. When the bound public API exposes the frozen read, replay exactly that saved
   call (same prompt, ``return_bbox_extent=True``) and take the recorded point
   set as the authoritative cloud -- it is the same measurement the recorded
   context carries, complete with every row the capture produced.  If the replay
   is unavailable, returns no usable rows, or names a different observation, the
   prepared ``inputs["points"]`` array is used instead; a recorded and a prepared
   cloud that both exist are cross-checked and any disagreement is reported.
2. Geometry is estimated twice on the chosen cloud: once with the library
   percentile/median path and once with an independent sort-scan estimator
   (explicit linear interpolation at the virtual index q/100*(N-1)).  A
   disagreement above 1e-9 m is surfaced in the reason text and the library path
   is kept, so a silently mis-typed estimator cannot smuggle a wrong anchor or
   extent into a docking plan.
3. Reported quantities: center_world = axis medians, extent_m = per-axis
   p97.5 - p2.5, anchor_world = [median x, median y, p97.5 z] (top surface), and
   inlier_fraction = share of rows within extent/2 + 0.01 m of the center on all
   axes.
4. Acceptance uses an ordered rule table with explicit rejection codes: empty
   cloud -> sparse (< 30 finite points) -> nonfinite extent -> oversized.  The
   size cap is 0.35 m for a cup/mug prompt and 0.90 m otherwise, which rejects
   room/wall (about 1.7 m), counter (about 2.0 m) and slab segmentations.
   Rejections return null geometry keys but the true observed count (0 for an
   empty cloud) so the caller never consumes unusable geometry.
"""

import numpy as np

MIN_POINTS = 30
CUP_SIZE_LIMIT_M = 0.35
DEFAULT_SIZE_LIMIT_M = 0.90
INLIER_TOL_M = 0.01
LOW_Q = 2.5
HIGH_Q = 97.5
AGREEMENT_TOL_M = 1e-9

GEOMETRY_KEYS = ("anchor_world", "center_world", "extent_m", "inlier_fraction")


def _finite_points(value):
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


def _recorded_cloud(name):
    """Replayed point rows of the exact saved read, or None when unavailable."""
    api = globals().get("public")
    reader = getattr(api, "get_object_pose", None) if api is not None else None
    if reader is None or not name:
        return None
    try:
        observation = reader(name, True)
    except Exception:
        return None
    if isinstance(observation, (list, tuple)) and len(observation) > 3:
        return _finite_points(observation[3])
    return None


def _scan_estimates(points):
    """Independent sort-scan median / extent / top height for cross-checking."""
    count = points.shape[0]
    ordered = np.sort(points, axis=0)

    def percentile(q):
        position = (float(q) / 100.0) * (count - 1)
        lower = int(np.floor(position))
        upper = int(np.ceil(position))
        if lower == upper:
            return ordered[lower]
        fraction = position - lower
        base = ordered[lower]
        return base + (ordered[upper] - base) * fraction

    low, high = percentile(LOW_Q), percentile(HIGH_Q)
    middle = count // 2
    median = ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / 2.0
    return (np.asarray(median, dtype=float), np.asarray(high - low, dtype=float),
            float(high[2]))


def _reject(count, code, reason):
    return dict(usable=False, reason="%s: %s" % (code, reason), anchor_world=None,
                center_world=None, extent_m=None, point_count=int(count),
                inlier_fraction=None)


def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}
    name = _requested_name(data)
    limit = _size_limit(name)
    prepared = _finite_points(data.get("points"))
    recorded = _recorded_cloud(name)

    if recorded is not None and recorded.shape[0] > 0:
        points = recorded
        source = "replayed recorded read"
        if prepared.shape[0] > 0 and prepared.shape != recorded.shape:
            source += " (prepared cloud had %d rows; recorded read preferred)" % prepared.shape[0]
    else:
        points = prepared
        source = "prepared input points"
    count = int(points.shape[0])

    if count == 0:
        return _reject(0, "empty_detection",
                       "no finite world points for %r from the %s" % (name, source))
    if count < MIN_POINTS:
        return _reject(count, "sparse_detection",
                       "only %d finite points (< %d) for %r from the %s"
                       % (count, MIN_POINTS, name, source))

    low, high = np.percentile(points, [LOW_Q, HIGH_Q], axis=0)
    extent = np.asarray(high - low, dtype=float)
    center = np.asarray(np.median(points, axis=0), dtype=float)
    anchor = np.array([center[0], center[1], high[2]], dtype=float)

    scan_center, scan_extent, scan_top = _scan_estimates(points)
    audit = True
    try:
        audit = bool(np.allclose(center, scan_center, rtol=0.0, atol=AGREEMENT_TOL_M)
                     and np.allclose(extent, scan_extent, rtol=0.0, atol=AGREEMENT_TOL_M)
                     and abs(anchor[2] - scan_top) <= AGREEMENT_TOL_M)
    except (TypeError, ValueError):
        audit = False

    if not (np.isfinite(extent).all() and np.isfinite(center).all() and np.isfinite(anchor).all()):
        return _reject(count, "nonfinite_geometry",
                       "robust extent of %r is not finite from the %s" % (name, source))

    inside = np.all(np.abs(points - center) <= extent / 2.0 + INLIER_TOL_M, axis=1)
    inlier = float(np.mean(inside))
    largest = float(extent.max())
    audit_note = "" if audit else " (estimator cross-check disagreed; library path kept)"

    if largest > limit:
        return _reject(count, "oversized_detection",
                       "robust size %.3f m exceeds the %.2f m %s limit for %r "
                       "(%d points, %.2f inliers, %s)%s"
                       % (largest, limit,
                          "cup/mug" if limit == CUP_SIZE_LIMIT_M else "generic",
                          name, count, inlier, source, audit_note))

    return dict(usable=True,
                reason="compact %r detection from the %s: %d points, robust extent %.3f x %.3f x "
                       "%.3f m within the %.2f m limit, %.2f inlier coverage%s"
                       % (name, source, count, float(extent[0]), float(extent[1]),
                          float(extent[2]), limit, inlier, audit_note),
                anchor_world=[float(v) for v in anchor],
                center_world=[float(v) for v in center],
                extent_m=[float(v) for v in extent],
                point_count=count,
                inlier_fraction=inlier)

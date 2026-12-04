"""Plausibility gate + robust world geometry, dependency-free pure-Python scan.

Same frozen decision problem as the vectorised formulation, implemented without
NumPy so it can run in a minimal perception worker and so its numbers can be
audited line by line:

1. Read the recorded rows of ``inputs["points"]``, keep only rows whose three
   coordinates are finite, and treat a missing/malformed array as N = 0.
2. Sort each world axis once.  The linear-interpolation percentile of the frozen
   definition (virtual index q/100 * (N-1)) is then O(1) per axis, and the median
   is the middle order statistic (mean of the two middle ones for even N).
3. center_world = axis medians; extent_m = per-axis p97.5 - p2.5;
   anchor_world = [median x, median y, p97.5 z]; inlier_fraction = share of rows
   inside the box ``|P_i - center_i| <= extent_i / 2 + 0.01 m`` on every axis.
4. The acceptance gate is an ordered rule list: empty -> sparse (< 30 finite
   points) -> nonfinite extent -> oversized.  The size cap is 0.35 m when the
   requested prompt denotes a cup/mug and 0.90 m otherwise, which is what keeps
   wall (about 1.7 m), counter (about 2.0 m) and slab clouds out of grasp and
   docking planners.  Rejections return null geometry but the true observed
   count, and an empty cloud reports count 0.

No model scores, reference assets or stored coordinates are consulted: the
answer is a deterministic function of the recorded point cloud and prompt.
"""

import math

MIN_POINTS = 30
CUP_SIZE_LIMIT_M = 0.35
DEFAULT_SIZE_LIMIT_M = 0.90
INLIER_TOL_M = 0.01
LOW_Q = 2.5
HIGH_Q = 97.5


def _sequences(value):
    """Rows of the recorded cloud as plain Python lists, or [] when unusable."""
    if value is None:
        return []
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        try:
            value = value.tolist()
        except Exception:
            return []
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        return []
    rows = []
    for item in value:
        if hasattr(item, "tolist") and not isinstance(item, (list, tuple)):
            try:
                item = item.tolist()
            except Exception:
                continue
        if isinstance(item, (str, bytes)):
            continue
        try:
            row = [float(x) for x in item]
        except (TypeError, ValueError):
            try:
                row = [float(item)]
            except (TypeError, ValueError):
                continue
        rows.append(row)
    if rows and all(len(row) == 1 for row in rows):
        flat = [row[0] for row in rows]
        if flat and len(flat) % 3 == 0:
            rows = [flat[i:i + 3] for i in range(0, len(flat), 3)]
    return rows


def _finite_rows(value):
    rows = []
    for row in _sequences(value):
        if len(row) != 3:
            return []
        if all(math.isfinite(v) for v in row):
            rows.append(row)
    return rows


def _percentile(ordered, q):
    """Linear-interpolation percentile of an ascending sequence."""
    n = len(ordered)
    if n == 0:
        return float("nan")
    position = (float(q) / 100.0) * (n - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower < 0:
        return float(ordered[0])
    if lower == upper or upper >= n:
        return float(ordered[min(lower, n - 1)])
    base = float(ordered[lower])
    top = float(ordered[upper])
    fraction = position - lower
    if fraction >= 0.5:
        return top - (top - base) * (1.0 - fraction)
    return base + (top - base) * fraction


def _median(ordered):
    n = len(ordered)
    if n == 0:
        return float("nan")
    middle = n // 2
    if n % 2:
        return float(ordered[middle])
    return (float(ordered[middle - 1]) + float(ordered[middle])) / 2.0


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
    rows = _finite_rows(data.get("points"))
    count = len(rows)

    if count == 0:
        return _reject(0, "empty segmentation: no finite world rows for %r" % (name,))
    if count < MIN_POINTS:
        return _reject(count, "sparse segmentation: %d finite rows (< %d) for %r"
                       % (count, MIN_POINTS, name))

    axes = [sorted(row[axis] for row in rows) for axis in range(3)]
    median = [_median(axis) for axis in axes]
    low = [_percentile(axis, LOW_Q) for axis in axes]
    high = [_percentile(axis, HIGH_Q) for axis in axes]
    extent = [high[axis] - low[axis] for axis in range(3)]
    anchor = [median[0], median[1], high[2]]

    if not all(math.isfinite(v) for v in extent + median + anchor):
        return _reject(count, "nonfinite robust geometry for %r" % (name,))

    inside = 0
    for row in rows:
        if all(abs(row[axis] - median[axis]) <= extent[axis] / 2.0 + INLIER_TOL_M
               for axis in range(3)):
            inside += 1
    inlier = inside / float(count)
    largest = max(extent)

    if largest > limit:
        return _reject(count, "implausible extent: robust size %.3f m exceeds the %.2f m capacity "
                              "limit for %r (%d rows, %.2f inliers)"
                       % (largest, limit, name, count, inlier))

    return dict(usable=True,
                reason="compact %r detection: %d rows, sorted-scan extent %.3f x %.3f x %.3f m "
                       "within the %.2f m limit, %.2f inlier coverage"
                       % (name, count, extent[0], extent[1], extent[2], limit, inlier),
                anchor_world=[float(v) for v in anchor],
                center_world=[float(v) for v in median],
                extent_m=[float(v) for v in extent],
                point_count=count,
                inlier_fraction=inlier)

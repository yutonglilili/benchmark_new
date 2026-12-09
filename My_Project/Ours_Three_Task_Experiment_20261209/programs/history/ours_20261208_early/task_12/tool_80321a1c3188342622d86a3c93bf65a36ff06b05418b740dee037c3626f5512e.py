"""candidate_03 -- rotation-angle (Jacobi) axis solve with explicit sorted-order statistics.

Third, independently written implementation of the frozen p01 perception
reduction for exactly one recorded public ``lift2.get_object_pose`` observation
of the brown bedside table's door leaf (world frame, metres, z up, partial
single view).  The declared closed form is reproduced through a different
code path than the ``eigh``-column and the cofactor-form candidates:

  * the kept rows are selected with a boolean mask accumulated over the three
    world coordinates (any non-finite coordinate drops the whole row) and the
    retained count is taken from that mask, never from the recorded
    ``point_count`` field;
  * the world-xy covariance is assembled from centred sums, and the dominant
    in-plane axis comes from the closed-form rotation angle of a symmetric 2x2
    matrix, ``phi = 0.5 * atan2(2*cxy, cxx - cyy)``, i.e. ``(cos phi, sin phi)``,
    with the eigenvalue gap and an independent ``np.linalg.eigh`` cross-check
    used as acceptance tests; an isotropic, tied or disagreeing covariance
    falls back to the declared ``eigh`` axis instead of inventing a direction;
  * percentiles are computed by explicit sorted-order linear interpolation
    (``position = q * (n - 1)``, floor/ceil blend) instead of a library
    quantile call, and medians are the sorted middle value(s);
  * the seat is assembled by projecting the (p90 normal offset - 0.018 m,
    median tangent) pair back through the two unit directions and the output is
    assembled from an ordered field table and coerced to plain Python scalars.

Frozen declaration honoured: finite rows only; tangent canonicalised to a
non-negative x component (x == 0 implies non-negative y); normal = tangent
rotated +90 deg about world +Z; ``thickness_m = p90(O.n) - p10(O.n)``;
``lateral_span_m = p95(O.t) - p5(O.t)``; ``height_span_m = p95(z) - p5(z)``;
``pinch_seat = n*(p90(O.n) - 0.018) + t*median(O.t)`` in xy with
``z = median(z)``; ``pinch_axis = t``; ``approach_axis = -n``; ``lever_arm_m``
the plan-view centroid-to-seat distance; ``center_offset_m`` the centroid to
reported OBB centre distance (0.0 for the all-null refusal).

Status precedence: 0 kept rows -> ``no_detection``; 1..29 kept rows ->
``degenerate_cloud``; at least 30 kept rows with offset strictly greater than
0.05 m -> ``inconsistent_center`` (measured numerics still reported,
``usable`` false); otherwise ``usable``.  ``no_detection`` and
``degenerate_cloud`` carry the documented neutral frame.  The tool performs no
robot, perception or file operation and emits only finite, non-negative spans.
"""

import math

import numpy as np

MIN_ROWS = 30
CENTER_TOL_M = 0.05
SEAT_DEPTH_M = 0.018
GAP_TOL = 1e-12
MATCH_TOL = 1e-9

NEUTRAL = {
    "frame_tangent": [1.0, 0.0, 0.0],
    "frame_normal": [0.0, 1.0, 0.0],
    "pinch_axis": [1.0, 0.0, 0.0],
    "approach_axis": [0.0, -1.0, 0.0],
    "pinch_seat": [0.0, 0.0, 0.0],
}

FIELDS = (
    "status", "usable", "point_count", "centroid", "center_offset_m",
    "frame_tangent", "frame_normal", "thickness_m", "lateral_span_m",
    "height_span_m", "pinch_seat", "pinch_axis", "approach_axis", "lever_arm_m",
)


def _kept(value):
    """Finite (N, 3) rows, selected with an explicit per-row validity mask."""
    if value is None:
        return np.zeros((0, 3), dtype=np.float64)
    if isinstance(value, dict):
        value = value.get("items", value.get("sample"))
        if value is None:
            return np.zeros((0, 3), dtype=np.float64)
    try:
        rows = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return np.zeros((0, 3), dtype=np.float64)
    if rows.size == 0:
        return np.zeros((0, 3), dtype=np.float64)
    if rows.ndim == 1:
        if rows.size % 3:
            return np.zeros((0, 3), dtype=np.float64)
        rows = rows.reshape(-1, 3)
    if rows.ndim != 2 or rows.shape[1] != 3:
        return np.zeros((0, 3), dtype=np.float64)
    valid = np.ones(rows.shape[0], dtype=bool)
    for column in range(3):
        valid &= np.isfinite(rows[:, column])
    return rows[valid]


def _reported(value):
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("items", value.get("sample"))
        if value is None:
            return None
    try:
        vector = np.asarray(value, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vector.size < 3:
        return None
    usable = [float(vector[i]) for i in range(3)]
    if not all(math.isfinite(item) for item in usable):
        return None
    return usable


def _linear_percentile(values, percent):
    """Sorted-order linear interpolation percentile (numpy 'linear' convention)."""
    ordered = np.sort(np.asarray(values, dtype=np.float64))
    size = int(ordered.size)
    if size == 0:
        return 0.0
    if size == 1:
        return float(ordered[0])
    position = (float(percent) / 100.0) * float(size - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return float(ordered[lower])
    fraction = position - float(lower)
    return float(ordered[lower] + fraction * (ordered[upper] - ordered[lower]))


def _sorted_median(values):
    ordered = np.sort(np.asarray(values, dtype=np.float64))
    size = int(ordered.size)
    middle = size // 2
    if size % 2:
        return float(ordered[middle])
    return float(0.5 * (ordered[middle - 1] + ordered[middle]))


def _jacobi_axis(cxx, cxy, cyy):
    """Dominant axis from the symmetric rotation angle, or None when ill-posed."""
    trace = cxx + cyy
    delta = cxx - cyy
    discriminant = delta * delta + 4.0 * cxy * cxy
    if not (math.isfinite(discriminant) and math.isfinite(trace)):
        return None
    root = math.sqrt(discriminant if discriminant > 0.0 else 0.0)
    lmax = 0.5 * (trace + root)
    lmin = 0.5 * (trace - root)
    scale = max(abs(lmax), abs(lmin), 1e-300)
    if lmax - lmin <= GAP_TOL * scale:
        return None                                  # isotropic / tied covariance
    phi = 0.5 * math.atan2(2.0 * cxy, delta)
    return (math.cos(phi), math.sin(phi))


def _tangent(rows):
    """Canonical unit xy tangent: rotation-angle solve verified against eigh."""
    xy = rows[:, :2]
    count = float(rows.shape[0])
    mean_x = float(xy[:, 0].mean())
    mean_y = float(xy[:, 1].mean())
    dx = xy[:, 0] - mean_x
    dy = xy[:, 1] - mean_y
    cxx = float(np.sum(dx * dx) / count)
    cyy = float(np.sum(dy * dy) / count)
    cxy = float(np.sum(dx * dy) / count)
    if not (math.isfinite(cxx) and math.isfinite(cyy) and math.isfinite(cxy)):
        return None
    try:
        _values, vectors = np.linalg.eigh(np.array([[cxx, cxy], [cxy, cyy]], dtype=np.float64))
    except np.linalg.LinAlgError:
        return None
    reference = (float(vectors[0, 1]), float(vectors[1, 1]))
    reference_norm = math.hypot(reference[0], reference[1])
    if not math.isfinite(reference_norm) or reference_norm <= 0.0:
        return None
    reference = (reference[0] / reference_norm, reference[1] / reference_norm)

    analytic = _jacobi_axis(cxx, cxy, cyy)
    chosen = reference
    if analytic is not None:
        cross = abs(analytic[0] * reference[1] - analytic[1] * reference[0])
        dot = analytic[0] * reference[0] + analytic[1] * reference[1]
        if math.isfinite(cross) and math.isfinite(dot) and cross <= MATCH_TOL:
            chosen = analytic if dot >= 0.0 else (-analytic[0], -analytic[1])
    tx, ty = chosen
    if tx < 0.0 or (tx == 0.0 and ty < 0.0):
        tx, ty = -tx, -ty
    return (float(tx), float(ty))


def _neutral(status, count, centroid, offset):
    output = {
        "status": status,
        "usable": False,
        "point_count": int(count),
        "centroid": [float(centroid[0]), float(centroid[1]), float(centroid[2])],
        "center_offset_m": float(offset),
        "thickness_m": 0.0,
        "lateral_span_m": 0.0,
        "height_span_m": 0.0,
        "lever_arm_m": 0.0,
    }
    for key, value in NEUTRAL.items():
        output[key] = [float(item) for item in value]
    return {key: output[key] for key in FIELDS}


def _all_finite(output):
    for value in output.values():
        if isinstance(value, list):
            for item in value:
                if not math.isfinite(float(item)):
                    return False
        elif isinstance(value, float):
            if not math.isfinite(value):
                return False
    return True


def run(inputs):
    record = inputs if isinstance(inputs, dict) else {}
    rows = _kept(record.get("points"))
    count = int(rows.shape[0])
    reported = _reported(record.get("reported_position"))

    if count == 0:
        return _neutral("no_detection", 0, (0.0, 0.0, 0.0), 0.0)

    centroid = (float(rows[:, 0].mean()), float(rows[:, 1].mean()), float(rows[:, 2].mean()))
    offset = 0.0
    if reported is not None:
        offset = float(math.sqrt((centroid[0] - reported[0]) ** 2
                                 + (centroid[1] - reported[1]) ** 2
                                 + (centroid[2] - reported[2]) ** 2))

    if count < MIN_ROWS:
        return _neutral("degenerate_cloud", count, centroid, offset)

    tangent = _tangent(rows)
    if tangent is None:
        return _neutral("degenerate_cloud", count, centroid, offset)

    tx, ty = tangent
    nx, ny = -ty, tx

    heights = rows[:, 2]
    along_normal = rows[:, 0] * nx + rows[:, 1] * ny
    along_tangent = rows[:, 0] * tx + rows[:, 1] * ty

    front = _linear_percentile(along_normal, 90.0)
    rear = _linear_percentile(along_normal, 10.0)
    lateral_low = _linear_percentile(along_tangent, 5.0)
    lateral_high = _linear_percentile(along_tangent, 95.0)
    height_low = _linear_percentile(heights, 5.0)
    height_high = _linear_percentile(heights, 95.0)

    seat_tangent = _sorted_median(along_tangent)
    seat_height = _sorted_median(heights)
    seat_normal = front - SEAT_DEPTH_M
    seat_x = nx * seat_normal + tx * seat_tangent
    seat_y = ny * seat_normal + ty * seat_tangent

    output = {
        "status": "inconsistent_center" if (reported is not None and offset > CENTER_TOL_M) else "usable",
        "usable": bool(not (reported is not None and offset > CENTER_TOL_M)),
        "point_count": int(count),
        "centroid": [centroid[0], centroid[1], centroid[2]],
        "center_offset_m": float(offset),
        "frame_tangent": [tx, ty, 0.0],
        "frame_normal": [nx, ny, 0.0],
        "thickness_m": float(front - rear),
        "lateral_span_m": float(lateral_high - lateral_low),
        "height_span_m": float(height_high - height_low),
        "pinch_seat": [float(seat_x), float(seat_y), float(seat_height)],
        "pinch_axis": [tx, ty, 0.0],
        "approach_axis": [float(-nx), float(-ny), 0.0],
        "lever_arm_m": float(math.hypot(seat_x - centroid[0], seat_y - centroid[1])),
    }
    output = {key: output[key] for key in FIELDS}
    if not _all_finite(output):
        return _neutral("degenerate_cloud", count, centroid, offset)
    return output

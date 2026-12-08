"""candidate_02 -- analytic principal-axis reduction of one saved get_object_pose row set.

Second, independently written implementation of the frozen p01 perception
contract.  It returns exactly the declared closed-form reduction of ONE
recorded public ``lift2.get_object_pose('cabinet door')`` observation of the
brown bedside table's door leaf (world frame, metres, z up), but it reaches the
identical frame by a different numerical route:

  * the dominant in-plane direction is solved in CLOSED FORM from the 2x2
    symmetric world-xy covariance written out component by component
    (``lmax = tr/2 + sqrt(tr^2/4 - det)`` and an eigenvector row of the
    cofactor system), instead of reading ``np.linalg.eigh`` column 1;
  * that analytic tangent is then cross-checked against ``np.linalg.eigh`` of
    the same covariance and the eigh eigenvector is used whenever the two
    disagree by more than 1e-9 rad or the principal gap is numerically zero
    (isotropic / rank-deficient clouds), so an ill-conditioned or exactly
    degenerate cloud can never drift away from the declared reference;
  * percentiles are taken with ``np.quantile(..., method="linear")`` and the
    seat is assembled from explicit scalar components instead of 3-vector
    arithmetic.

Everything else follows the frozen declaration: finite rows only; tangent
canonicalised to non-negative x; normal = tangent rotated +90 deg about world
+Z; ``thickness = p90(O.n) - p10(O.n)``; ``lateral_span = p95(O.t) - p5(O.t)``;
``height_span = p95(z) - p5(z)``; ``pinch_seat = n*(front - 0.018) +
t*median(O.t)`` with z set to ``median(z)``; ``pinch_axis = t``;
``approach_axis = -n``.

Status precedence is fixed: 0 finite rows -> ``no_detection``; 1..7 rows ->
``degenerate_cloud``; otherwise the distance between the observed-row centroid
and the reported OBB centre is measured and anything strictly greater than
0.05 m is ``inconsistent_center``, else ``usable``.  Undefined-frame cases
carry the documented neutral numerics and ``usable`` false.  Nothing is
rejected, nothing is fabricated, no robot or perception call is made.
"""

import numpy as np

MIN_ROWS = 8
CENTER_TOL_M = 0.05
SEAT_DEPTH_M = 0.018
AXIS_MATCH_TOL = 1e-9          # analytic vs eigh angular agreement required


def _as_rows(value):
    """(N, 3) float64 rows for ndarray / canonical mapping / sequence / None."""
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
    if rows.ndim == 1:
        if rows.size % 3:
            return np.zeros((0, 3), dtype=np.float64)
        rows = rows.reshape(-1, 3)
    if rows.ndim != 2 or rows.shape[1] != 3:
        return np.zeros((0, 3), dtype=np.float64)
    return rows


def _kept_rows(value):
    rows = _as_rows(value)
    if rows.size == 0:
        return np.zeros((0, 3), dtype=np.float64)
    good = np.isfinite(rows).all(axis=1)
    return rows[good]


def _centre(value):
    """Reported OBB centre as a finite 3-vector, or None when unavailable."""
    if value is None:
        return None
    if isinstance(value, dict):
        value = value.get("items", value.get("sample"))
        if value is None:
            return None
    try:
        vec = np.asarray(value, dtype=np.float64).reshape(-1)
    except (TypeError, ValueError):
        return None
    if vec.size < 3 or not np.isfinite(vec[:3]).all():
        return None
    return np.array(vec[:3], dtype=np.float64)


def _principal_axis(cxx, cxy, cyy):
    """Closed-form unit dominant axis of [[cxx, cxy], [cxy, cyy]] in xy."""
    trace = cxx + cyy
    det = cxx * cyy - cxy * cxy
    disc_sq = 0.25 * trace * trace - det
    if not np.isfinite(disc_sq) or not np.isfinite(trace):
        return None
    lmax = 0.5 * trace + np.sqrt(disc_sq if disc_sq > 0.0 else 0.0)
    lmin = trace - lmax
    if not np.isfinite(lmax):
        return None
    if lmax - lmin <= 1e-12 * max(abs(lmax), 1e-300):
        return None                                   # isotropic: no dominant axis
    a = (cxy, lmax - cxx)
    b = (lmax - cyy, cxy)
    vector = a if (a[0] * a[0] + a[1] * a[1]) >= (b[0] * b[0] + b[1] * b[1]) else b
    norm = float(np.hypot(vector[0], vector[1]))
    if not np.isfinite(norm) or norm <= 0.0:
        return None
    return np.array([vector[0] / norm, vector[1] / norm], dtype=np.float64)


def _axis(cloud):
    """Unit xy tangent: analytic closed form, cross-checked against eigh."""
    xy = cloud[:, :2]
    count = float(cloud.shape[0])
    mean = xy.mean(axis=0)
    dx = xy[:, 0] - mean[0]
    dy = xy[:, 1] - mean[1]
    cxx = float(np.dot(dx, dx) / count)
    cyy = float(np.dot(dy, dy) / count)
    cxy = float(np.dot(dx, dy) / count)
    cov = np.array([[cxx, cxy], [cxy, cyy]], dtype=np.float64)
    if not np.isfinite(cov).all():
        return None
    _w, vectors = np.linalg.eigh(cov)
    reference = np.array([vectors[0, 1], vectors[1, 1]], dtype=np.float64)
    ref_norm = float(np.hypot(reference[0], reference[1]))
    if not np.isfinite(ref_norm) or ref_norm <= 0.0:
        return None
    reference = reference / ref_norm
    analytic = _principal_axis(cxx, cxy, cyy)
    if analytic is not None:
        cross = abs(analytic[0] * reference[1] - analytic[1] * reference[0])
        if np.isfinite(cross) and cross <= AXIS_MATCH_TOL:
            return analytic
    return reference


def _quantile(values, q):
    return float(np.quantile(values, q, method="linear"))


def _neutral(status, count, centroid, offset):
    return {
        "status": status,
        "usable": False,
        "point_count": int(count),
        "centroid": [float(centroid[0]), float(centroid[1]), float(centroid[2])],
        "center_offset_m": float(offset),
        "frame_tangent": [1.0, 0.0, 0.0],
        "frame_normal": [0.0, 1.0, 0.0],
        "thickness_m": 0.0,
        "lateral_span_m": 0.0,
        "height_span_m": 0.0,
        "pinch_seat": [0.0, 0.0, 0.0],
        "pinch_axis": [1.0, 0.0, 0.0],
        "approach_axis": [0.0, -1.0, 0.0],
    }


def run(inputs):
    record = inputs if isinstance(inputs, dict) else {}
    cloud = _kept_rows(record.get("points"))
    count = int(cloud.shape[0])
    reported = _centre(record.get("reported_position"))

    if count == 0:
        return _neutral("no_detection", 0, (0.0, 0.0, 0.0), 0.0)

    centroid = cloud.mean(axis=0)
    offset = 0.0 if reported is None else float(np.sqrt(float(np.sum((centroid - reported) ** 2))))

    axis = None if count < MIN_ROWS else _axis(cloud)
    if axis is None:
        status = "degenerate_cloud"
        return _neutral(status, count, centroid, offset)

    tx, ty = float(axis[0]), float(axis[1])
    if tx < 0.0 or (tx == 0.0 and ty < 0.0):
        tx, ty = -tx, -ty
    nx, ny = -ty, tx

    flat_x = cloud[:, 0]
    flat_y = cloud[:, 1]
    proj = flat_x * nx + flat_y * ny
    tang = flat_x * tx + flat_y * ty
    height = cloud[:, 2]

    front = _quantile(proj, 0.90)
    rear = _quantile(proj, 0.10)
    lateral_median = float(np.median(tang))
    height_median = float(np.median(height))
    thickness = front - rear
    lateral_span = _quantile(tang, 0.95) - _quantile(tang, 0.05)
    height_span = _quantile(height, 0.95) - _quantile(height, 0.05)

    depth = front - SEAT_DEPTH_M
    seat_x = nx * depth + tx * lateral_median
    seat_y = ny * depth + ty * lateral_median
    seat_z = height_median

    inconsistent = reported is not None and offset > CENTER_TOL_M
    status = "inconsistent_center" if inconsistent else "usable"

    return {
        "status": status,
        "usable": bool(not inconsistent),
        "point_count": count,
        "centroid": [float(centroid[0]), float(centroid[1]), float(centroid[2])],
        "center_offset_m": float(offset),
        "frame_tangent": [tx, ty, 0.0],
        "frame_normal": [nx, ny, 0.0],
        "thickness_m": float(thickness),
        "lateral_span_m": float(lateral_span),
        "height_span_m": float(height_span),
        "pinch_seat": [float(seat_x), float(seat_y), float(seat_z)],
        "pinch_axis": [tx, ty, 0.0],
        "approach_axis": [float(-nx), float(-ny), 0.0],
    }

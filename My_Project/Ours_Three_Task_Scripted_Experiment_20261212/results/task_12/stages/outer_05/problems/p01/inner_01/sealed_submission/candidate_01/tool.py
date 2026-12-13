import math

import numpy as np

_QKEYS = (
    "handle_center_m",
    "handle_center_sigma_m",
    "bar_axis_unit",
    "bar_radius_m",
    "bar_radius_sigma_m",
    "required_pad_gap_m",
    "cross_section_width_m",
    "cross_section_arc_rad",
)

MIN_POINTS = 12
MINOR_STD_RATIO = 0.08
ARC_DEFAULT_RAD = 0.60
THICKNESS_RATIO_MAX = 1.15
THICKNESS_TOL_M = 0.0005
RADIUS_MIN_DEFAULT_M = 0.0015
RADIUS_MAX_DEFAULT_M = 0.060
RESIDUAL_FLOOR_M = 0.0015
RESIDUAL_RATIO = 0.15


def _finite_number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _threshold(value, fallback):
    number = _finite_number(value)
    return fallback if number is None else number


def _finite_rows(raw):
    rows = []
    if raw is None:
        return rows
    try:
        entries = list(raw)
    except TypeError:
        return rows
    for row in entries:
        try:
            xyz = (float(row[0]), float(row[1]), float(row[2]))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if all(math.isfinite(component) for component in xyz):
            rows.append(xyz)
    return rows


def _rejected(reason, count, echo, declared):
    return {
        "decision": "reject",
        "reject_reason": reason,
        "point_count": int(count),
        "point_resolution_m": echo,
        "resolution_declared": bool(declared),
        "handle_center_m": None,
        "handle_center_sigma_m": None,
        "bar_axis_unit": None,
        "bar_radius_m": None,
        "bar_radius_sigma_m": None,
        "required_pad_gap_m": None,
        "cross_section_width_m": None,
        "cross_section_arc_rad": None,
        "unavailable_reason": dict((key, reason) for key in _QKEYS),
    }


def _hull_vertices(points):
    order = np.lexsort((points[:, 1], points[:, 0]))
    ordered = points[order]
    if ordered.shape[0] <= 2:
        return ordered
    keep = np.ones(ordered.shape[0], dtype=bool)
    keep[1:] = np.any(ordered[1:] != ordered[:-1], axis=1)
    ordered = ordered[keep]
    count = ordered.shape[0]
    if count <= 2:
        return ordered

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for idx in range(count):
        point = ordered[idx]
        while len(lower) >= 2 and turn(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper = []
    for idx in range(count - 1, -1, -1):
        point = ordered[idx]
        while len(upper) >= 2 and turn(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    return np.asarray(lower[:-1] + upper[:-1], dtype=float)


def _observed_width(u, w):
    points = np.column_stack([u, w])
    if points.shape[0] < 2:
        return 0.0
    hull = _hull_vertices(points)
    if hull.shape[0] < 2:
        return 0.0
    best = 0.0
    block = 256
    for start in range(0, hull.shape[0], block):
        chunk = hull[start:start + block]
        dx = chunk[:, None, 0] - hull[None, :, 0]
        dy = chunk[:, None, 1] - hull[None, :, 1]
        current = float(np.max(np.hypot(dx, dy)))
        if current > best:
            best = current
    return best


def run(inputs):
    data = {} if inputs is None else inputs
    raw = data.get("handle_points_m")
    echo = _finite_number(data.get("point_resolution_m"))
    declared = bool(echo is not None and echo > 0.0)
    radius_min = _threshold(data.get("min_bar_radius_m"), RADIUS_MIN_DEFAULT_M)
    radius_max = _threshold(data.get("max_bar_radius_m"), RADIUS_MAX_DEFAULT_M)
    arc_min = _threshold(data.get("min_arc_coverage_rad"), ARC_DEFAULT_RAD)

    rows = _finite_rows(raw)
    count = len(rows)
    if count == 0:
        return _rejected("no_detection", count, echo, declared)
    if count < MIN_POINTS:
        return _rejected("too_few_points", count, echo, declared)

    points = np.asarray(rows, dtype=float)
    centre_mean = points.mean(axis=0)
    centred = points - centre_mean
    covariance = (centred.T @ centred) / float(count - 1)
    values, vectors = np.linalg.eigh(covariance)
    lam0 = float(values[0])
    lam1 = float(values[1])
    if not (lam1 > 0.0) or lam0 < (MINOR_STD_RATIO ** 2) * lam1:
        return _rejected("cross_section_not_covered", count, echo, declared)

    e0 = vectors[:, 0]
    e1 = vectors[:, 1]
    e2 = vectors[:, 2]
    u = centred @ e0
    w = centred @ e1

    design = np.column_stack([u, w, np.ones(count, dtype=float)])
    rhs = u * u + w * w
    try:
        solution = np.linalg.lstsq(design, rhs, rcond=None)[0]
    except Exception:
        return _rejected("cross_section_not_covered", count, echo, declared)
    uc = float(solution[0]) / 2.0
    vc = float(solution[1]) / 2.0
    kappa = float(solution[2])
    radius_sq = kappa + uc * uc + vc * vc
    if not math.isfinite(radius_sq) or radius_sq <= 0.0:
        return _rejected("cross_section_not_covered", count, echo, declared)
    radius = math.sqrt(radius_sq)

    radial = np.hypot(u - uc, w - vc)
    eps = math.sqrt(float(np.mean((radial - radius) ** 2)))

    angles = np.sort(np.arctan2(w - vc, u - uc))
    gaps = list(np.diff(angles))
    gaps.append(float(angles[0]) + 2.0 * math.pi - float(angles[-1]))
    arc = 2.0 * math.pi - max(float(gap) for gap in gaps)
    if arc < arc_min:
        return _rejected("cross_section_not_covered", count, echo, declared)

    width = _observed_width(u, w)
    if 2.0 * radius > THICKNESS_RATIO_MAX * width + THICKNESS_TOL_M:
        return _rejected("thickness_inconsistent", count, echo, declared)
    if radius < radius_min or radius > radius_max:
        return _rejected("not_bar_like", count, echo, declared)
    if eps > max(RESIDUAL_FLOOR_M, RESIDUAL_RATIO * radius):
        return _rejected("not_bar_like", count, echo, declared)

    axis = np.asarray(e2, dtype=float)
    norm = float(np.linalg.norm(axis))
    if not (norm > 0.0) or not math.isfinite(norm):
        return _rejected("not_bar_like", count, echo, declared)
    axis = axis / norm
    lead = int(np.argmax(np.abs(axis)))
    if axis[lead] < 0.0:
        axis = -axis

    bar_centre = centre_mean + uc * e0 + vc * e1

    reasons = dict((key, None) for key in _QKEYS)
    if declared:
        sigma = max(float(echo), eps / math.sqrt(float(count)))
    else:
        sigma = None
        reasons["handle_center_sigma_m"] = "resolution_not_declared"
        reasons["bar_radius_sigma_m"] = "resolution_not_declared"

    return {
        "decision": "measure",
        "reject_reason": None,
        "point_count": int(count),
        "point_resolution_m": echo,
        "resolution_declared": declared,
        "handle_center_m": [float(bar_centre[0]), float(bar_centre[1]), float(bar_centre[2])],
        "handle_center_sigma_m": None if sigma is None else float(sigma),
        "bar_axis_unit": [float(axis[0]), float(axis[1]), float(axis[2])],
        "bar_radius_m": float(radius),
        "bar_radius_sigma_m": None if sigma is None else float(sigma),
        "required_pad_gap_m": float(2.0 * radius),
        "cross_section_width_m": float(width),
        "cross_section_arc_rad": float(arc),
        "unavailable_reason": reasons,
    }

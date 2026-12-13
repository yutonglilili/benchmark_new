import math

import numpy as np

_FIELDS = (
    "handle_center_m",
    "handle_center_sigma_m",
    "bar_axis_unit",
    "bar_radius_m",
    "bar_radius_sigma_m",
    "required_pad_gap_m",
    "cross_section_width_m",
    "cross_section_arc_rad",
)

_MIN_POINTS = 12
_MINOR_RATIO = 0.08
_ARC_MIN_DEFAULT = 0.60
_THICK_RATIO = 1.15
_THICK_TOL = 0.0005
_RADIUS_MIN_DEFAULT = 0.0015
_RADIUS_MAX_DEFAULT = 0.060
_EPS_FLOOR = 0.0015
_EPS_RATIO = 0.15


def _to_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _or(value, fallback):
    number = _to_float(value)
    return fallback if number is None else number


def _rows(raw):
    if raw is None:
        return []
    try:
        entries = list(raw)
    except TypeError:
        return []
    kept = []
    for entry in entries:
        try:
            values = (float(entry[0]), float(entry[1]), float(entry[2]))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(values[0]) and math.isfinite(values[1]) and math.isfinite(values[2]):
            kept.append(values)
    return kept


def _reject(reason, count, echo, declared):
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
        "unavailable_reason": dict((key, reason) for key in _FIELDS),
    }


def _hull(points):
    order = np.lexsort((points[:, 1], points[:, 0]))
    ordered = points[order]
    if ordered.shape[0] < 3:
        return ordered
    unique = np.ones(ordered.shape[0], dtype=bool)
    unique[1:] = np.any(ordered[1:] != ordered[:-1], axis=1)
    ordered = ordered[unique]
    if ordered.shape[0] < 3:
        return ordered

    lower = []
    for index in range(ordered.shape[0]):
        point = ordered[index]
        while len(lower) >= 2:
            ox, oy = lower[-2]
            ax, ay = lower[-1]
            if (ax - ox) * (point[1] - oy) - (ay - oy) * (point[0] - ox) > 0.0:
                break
            lower.pop()
        lower.append(point)

    upper = []
    for index in range(ordered.shape[0] - 1, -1, -1):
        point = ordered[index]
        while len(upper) >= 2:
            ox, oy = upper[-2]
            ax, ay = upper[-1]
            if (ax - ox) * (point[1] - oy) - (ay - oy) * (point[0] - ox) > 0.0:
                break
            upper.pop()
        upper.append(point)

    return np.asarray(lower[:-1] + upper[:-1], dtype=float)


def _width(u, w):
    points = np.column_stack([u, w])
    if points.shape[0] < 2:
        return 0.0
    hull = _hull(points)
    size = hull.shape[0]
    if size < 2:
        return 0.0
    best = 0.0
    block = 128
    for start in range(0, size, block):
        chunk = hull[start:start + block]
        dx = chunk[:, None, 0] - hull[None, :, 0]
        dy = chunk[:, None, 1] - hull[None, :, 1]
        value = float(np.max(dx * dx + dy * dy))
        if value > best:
            best = value
    return math.sqrt(best)


def run(inputs):
    data = {} if inputs is None else inputs
    echo = _to_float(data.get("point_resolution_m"))
    declared = bool(echo is not None and echo > 0.0)
    radius_min = _or(data.get("min_bar_radius_m"), _RADIUS_MIN_DEFAULT)
    radius_max = _or(data.get("max_bar_radius_m"), _RADIUS_MAX_DEFAULT)
    arc_min = _or(data.get("min_arc_coverage_rad"), _ARC_MIN_DEFAULT)

    rows = _rows(data.get("handle_points_m"))
    count = len(rows)
    if count == 0:
        return _reject("no_detection", count, echo, declared)
    if count < _MIN_POINTS:
        return _reject("too_few_points", count, echo, declared)

    cloud = np.asarray(rows, dtype=float)
    mean = cloud.mean(axis=0)
    centred = cloud - mean
    try:
        _u_svd, singular, right = np.linalg.svd(centred, full_matrices=False)
    except np.linalg.LinAlgError:
        return _reject("cross_section_not_covered", count, echo, declared)
    singular = np.asarray(singular, dtype=float)
    if singular.shape[0] < 3:
        return _reject("cross_section_not_covered", count, echo, declared)
    eigenvalues = (singular * singular) / float(count - 1)
    lam0 = float(eigenvalues[2])
    lam1 = float(eigenvalues[1])
    if not (lam1 > 0.0) or lam0 < (_MINOR_RATIO ** 2) * lam1:
        return _reject("cross_section_not_covered", count, echo, declared)

    e2 = right[0]
    e1 = right[1]
    e0 = right[2]
    u = centred @ e0
    w = centred @ e1

    design = np.column_stack([u, w, np.ones(count, dtype=float)])
    rhs = u * u + w * w
    normal = design.T @ design
    moment = design.T @ rhs
    try:
        solution = np.linalg.solve(normal, moment)
    except np.linalg.LinAlgError:
        solution = np.linalg.lstsq(design, rhs, rcond=None)[0]
    uc = float(solution[0]) / 2.0
    vc = float(solution[1]) / 2.0
    kappa = float(solution[2])
    radius_sq = kappa + uc * uc + vc * vc
    if not math.isfinite(radius_sq) or radius_sq <= 0.0:
        return _reject("cross_section_not_covered", count, echo, declared)
    radius = math.sqrt(radius_sq)

    radial = np.hypot(u - uc, w - vc)
    eps = math.sqrt(float(np.maximum(np.mean((radial - radius) ** 2), 0.0)))

    angles = np.sort(np.arctan2(w - vc, u - uc))
    gaps = np.empty(count, dtype=float)
    gaps[:count - 1] = np.diff(angles)
    gaps[count - 1] = float(angles[0]) + 2.0 * math.pi - float(angles[-1])
    arc = 2.0 * math.pi - float(np.max(gaps))
    if arc < arc_min:
        return _reject("cross_section_not_covered", count, echo, declared)

    width = _width(u, w)
    if 2.0 * radius > _THICK_RATIO * width + _THICK_TOL:
        return _reject("thickness_inconsistent", count, echo, declared)
    if radius < radius_min or radius > radius_max:
        return _reject("not_bar_like", count, echo, declared)
    if eps > max(_EPS_FLOOR, _EPS_RATIO * radius):
        return _reject("not_bar_like", count, echo, declared)

    axis = np.asarray(e2, dtype=float)
    norm = float(np.linalg.norm(axis))
    if not (norm > 0.0) or not math.isfinite(norm):
        return _reject("not_bar_like", count, echo, declared)
    axis = axis / norm
    lead = 0
    for index in range(1, 3):
        if abs(float(axis[index])) > abs(float(axis[lead])):
            lead = index
    if float(axis[lead]) < 0.0:
        axis = -axis

    centre = mean + uc * e0 + vc * e1

    reasons = dict((key, None) for key in _FIELDS)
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
        "handle_center_m": [float(centre[0]), float(centre[1]), float(centre[2])],
        "handle_center_sigma_m": None if sigma is None else float(sigma),
        "bar_axis_unit": [float(axis[0]), float(axis[1]), float(axis[2])],
        "bar_radius_m": float(radius),
        "bar_radius_sigma_m": None if sigma is None else float(sigma),
        "required_pad_gap_m": float(2.0 * radius),
        "cross_section_width_m": float(width),
        "cross_section_arc_rad": float(arc),
        "unavailable_reason": reasons,
    }

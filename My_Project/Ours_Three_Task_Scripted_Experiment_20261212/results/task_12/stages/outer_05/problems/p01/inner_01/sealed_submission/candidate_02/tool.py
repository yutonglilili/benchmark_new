import math

_KEYS = (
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
_MINOR_STD_RATIO = 0.08
_ARC_DEFAULT = 0.60
_THICK_RATIO = 1.15
_THICK_TOL = 0.0005
_RADIUS_MIN = 0.0015
_RADIUS_MAX = 0.060
_RES_FLOOR = 0.0015
_RES_RATIO = 0.15


def _float_or_none(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _limit(value, fallback):
    number = _float_or_none(value)
    return fallback if number is None else number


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
        "unavailable_reason": dict((key, reason) for key in _KEYS),
    }


def _load(raw):
    points = []
    if raw is None:
        return points
    try:
        items = list(raw)
    except TypeError:
        return points
    for item in items:
        try:
            triple = (float(item[0]), float(item[1]), float(item[2]))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        finite = True
        for value in triple:
            if not math.isfinite(value):
                finite = False
                break
        if finite:
            points.append(triple)
    return points


def _mean_cov(points):
    count = len(points)
    mx = sum(p[0] for p in points) / count
    my = sum(p[1] for p in points) / count
    mz = sum(p[2] for p in points) / count
    sxx = sxy = sxz = syy = syz = szz = 0.0
    for x, y, z in points:
        dx = x - mx
        dy = y - my
        dz = z - mz
        sxx += dx * dx
        sxy += dx * dy
        sxz += dx * dz
        syy += dy * dy
        syz += dy * dz
        szz += dz * dz
    denom = float(count - 1) if count > 1 else 1.0
    matrix = [
        [sxx / denom, sxy / denom, sxz / denom],
        [sxy / denom, syy / denom, syz / denom],
        [sxz / denom, syz / denom, szz / denom],
    ]
    return (mx, my, mz), matrix


def _eigh3(matrix):
    m = [row[:] for row in matrix]
    v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    for _sweep in range(60):
        off = abs(m[0][1]) + abs(m[0][2]) + abs(m[1][2])
        diag = abs(m[0][0]) + abs(m[1][1]) + abs(m[2][2])
        if off == 0.0 or (diag > 0.0 and off <= 1e-18 * diag):
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            apq = m[p][q]
            if apq == 0.0:
                continue
            app = m[p][p]
            aqq = m[q][q]
            tau = (aqq - app) / (2.0 * apq)
            if tau >= 0.0:
                t = 1.0 / (tau + math.sqrt(1.0 + tau * tau))
            else:
                t = -1.0 / (-tau + math.sqrt(1.0 + tau * tau))
            c = 1.0 / math.sqrt(1.0 + t * t)
            s = t * c
            for k in range(3):
                mkp = m[k][p]
                mkq = m[k][q]
                m[k][p] = c * mkp - s * mkq
                m[k][q] = s * mkp + c * mkq
            for k in range(3):
                mpk = m[p][k]
                mqk = m[q][k]
                m[p][k] = c * mpk - s * mqk
                m[q][k] = s * mpk + c * mqk
            for k in range(3):
                vkp = v[k][p]
                vkq = v[k][q]
                v[k][p] = c * vkp - s * vkq
                v[k][q] = s * vkp + c * vkq
    return [m[0][0], m[1][1], m[2][2]], v


def _solve3(matrix, rhs):
    aug = [list(matrix[r]) + [rhs[r]] for r in range(3)]
    for col in range(3):
        pivot = col
        for row in range(col + 1, 3):
            if abs(aug[row][col]) > abs(aug[pivot][col]):
                pivot = row
        if abs(aug[pivot][col]) == 0.0:
            return None
        if pivot != col:
            aug[col], aug[pivot] = aug[pivot], aug[col]
        head = aug[col][col]
        for row in range(col + 1, 3):
            factor = aug[row][col] / head
            if factor == 0.0:
                continue
            for k in range(col, 4):
                aug[row][k] -= factor * aug[col][k]
    solution = [0.0, 0.0, 0.0]
    for row in (2, 1, 0):
        acc = aug[row][3]
        for k in range(row + 1, 3):
            acc -= aug[row][k] * solution[k]
        if aug[row][row] == 0.0:
            return None
        solution[row] = acc / aug[row][row]
    return solution


def _hull2(points):
    ordered = sorted(set(points))
    if len(ordered) <= 2:
        return ordered

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for point in ordered:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(ordered):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _width(pairs):
    hull = _hull2(pairs)
    size = len(hull)
    if size < 2:
        return 0.0
    if size == 2:
        return _dist(hull[0], hull[1])
    if size <= 600:
        best = 0.0
        for i in range(size):
            for j in range(i + 1, size):
                value = _dist(hull[i], hull[j])
                if value > best:
                    best = value
        return best
    best = 0.0
    j = 1
    for i in range(size):
        ni = (i + 1) % size
        steps = 0
        while steps < size:
            nj = (j + 1) % size
            ex = hull[ni][0] - hull[i][0]
            ey = hull[ni][1] - hull[i][1]
            cur = abs(ex * (hull[j][1] - hull[i][1]) - ey * (hull[j][0] - hull[i][0]))
            nxt = abs(ex * (hull[nj][1] - hull[i][1]) - ey * (hull[nj][0] - hull[i][0]))
            if nxt > cur:
                j = nj
                steps += 1
            else:
                break
        value = _dist(hull[i], hull[j])
        if value > best:
            best = value
        value = _dist(hull[ni], hull[j])
        if value > best:
            best = value
    return best


def run(inputs):
    data = {} if inputs is None else inputs
    echo = _float_or_none(data.get("point_resolution_m"))
    declared = bool(echo is not None and echo > 0.0)
    radius_min = _limit(data.get("min_bar_radius_m"), _RADIUS_MIN)
    radius_max = _limit(data.get("max_bar_radius_m"), _RADIUS_MAX)
    arc_min = _limit(data.get("min_arc_coverage_rad"), _ARC_DEFAULT)

    points = _load(data.get("handle_points_m"))
    count = len(points)
    if count == 0:
        return _reject("no_detection", count, echo, declared)
    if count < _MIN_POINTS:
        return _reject("too_few_points", count, echo, declared)

    mean, cov = _mean_cov(points)
    values, vectors = _eigh3(cov)
    order = sorted(range(3), key=lambda index: values[index])
    e0 = [vectors[r][order[0]] for r in range(3)]
    e1 = [vectors[r][order[1]] for r in range(3)]
    e2 = [vectors[r][order[2]] for r in range(3)]
    lam0 = values[order[0]]
    lam1 = values[order[1]]
    if lam1 <= 0.0 or lam0 < (_MINOR_STD_RATIO ** 2) * lam1:
        return _reject("cross_section_not_covered", count, echo, declared)

    us = []
    ws = []
    for x, y, z in points:
        dx = x - mean[0]
        dy = y - mean[1]
        dz = z - mean[2]
        us.append(dx * e0[0] + dy * e0[1] + dz * e0[2])
        ws.append(dx * e1[0] + dy * e1[1] + dz * e1[2])

    suu = suw = sww = su = sw = bu = bw = bk = 0.0
    for index in range(count):
        u = us[index]
        w = ws[index]
        q = u * u + w * w
        suu += u * u
        suw += u * w
        sww += w * w
        su += u
        sw += w
        bu += u * q
        bw += w * q
        bk += q
    normal = [[suu, suw, su], [suw, sww, sw], [su, sw, float(count)]]
    solution = _solve3(normal, [bu, bw, bk])
    if solution is None:
        return _reject("cross_section_not_covered", count, echo, declared)
    uc = solution[0] / 2.0
    vc = solution[1] / 2.0
    kappa = solution[2]
    radius_sq = kappa + uc * uc + vc * vc
    if not math.isfinite(radius_sq) or radius_sq <= 0.0:
        return _reject("cross_section_not_covered", count, echo, declared)
    radius = math.sqrt(radius_sq)

    acc = 0.0
    for index in range(count):
        acc += (math.hypot(us[index] - uc, ws[index] - vc) - radius) ** 2
    eps = math.sqrt(acc / float(count))

    angles = sorted(math.atan2(ws[i] - vc, us[i] - uc) for i in range(count))
    largest = angles[0] + 2.0 * math.pi - angles[-1]
    for index in range(1, count):
        gap = angles[index] - angles[index - 1]
        if gap > largest:
            largest = gap
    arc = 2.0 * math.pi - largest
    if arc < arc_min:
        return _reject("cross_section_not_covered", count, echo, declared)

    width = _width(list(zip(us, ws)))
    if 2.0 * radius > _THICK_RATIO * width + _THICK_TOL:
        return _reject("thickness_inconsistent", count, echo, declared)
    if radius < radius_min or radius > radius_max:
        return _reject("not_bar_like", count, echo, declared)
    if eps > max(_RES_FLOOR, _RES_RATIO * radius):
        return _reject("not_bar_like", count, echo, declared)

    norm = math.sqrt(e2[0] * e2[0] + e2[1] * e2[1] + e2[2] * e2[2])
    if not (norm > 0.0) or not math.isfinite(norm):
        return _reject("not_bar_like", count, echo, declared)
    axis = [e2[0] / norm, e2[1] / norm, e2[2] / norm]
    lead = 0
    for index in range(1, 3):
        if abs(axis[index]) > abs(axis[lead]):
            lead = index
    if axis[lead] < 0.0:
        axis = [-axis[0], -axis[1], -axis[2]]

    centre = [
        mean[0] + uc * e0[0] + vc * e1[0],
        mean[1] + uc * e0[1] + vc * e1[1],
        mean[2] + uc * e0[2] + vc * e1[2],
    ]

    reasons = dict((key, None) for key in _KEYS)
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

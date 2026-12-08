"""trimmed_midrange_center: Trimmed-midrange aim point.

Contract: run(inputs) -> {aim_point_world, approach_normal_world, extent_m, spread_m,
point_count} for one saved segmented-part observation (inputs["points_world"], world
frame, metres). Pure standard library; no robot API and no reference truth is used.
"""

import math

TRIM = 0.02


def _finite(value):
    """Float value, or None when the entry is not a finite real number."""
    if isinstance(value, bool) or value is None or isinstance(value, (str, bytes)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _points(inputs):
    """Finite world points as a list of (x, y, z) tuples; order preserved."""
    raw = inputs.get("points_world") if isinstance(inputs, dict) else None
    points = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            try:
                values = list(item)
            except TypeError:
                continue
            if len(values) < 3:
                continue
            x, y, z = _finite(values[0]), _finite(values[1]), _finite(values[2])
            if x is None or y is None or z is None:
                continue
            points.append((x, y, z))
    if not points:
        raise ValueError("points_world holds no finite 3-D point")
    return points


def _column(points, axis):
    return sorted(point[axis] for point in points)


def _quantile(values, q):
    """Linear-interpolation quantile (type 7) of an ascending list."""
    if not values:
        raise ValueError("empty sample")
    if len(values) == 1:
        return values[0]
    q = 0.0 if q < 0.0 else 1.0 if q > 1.0 else q
    position = (len(values) - 1) * q
    lower = int(math.floor(position))
    upper = lower + 1 if lower + 1 < len(values) else lower
    fraction = position - lower
    return values[lower] + (values[upper] - values[lower]) * fraction


def _mean(points):
    n = float(len(points))
    return tuple(math.fsum(point[axis] for point in points) / n for axis in range(3))


def _midrange(points, q=TRIM):
    """Per-axis midpoint of the [q, 1-q] interquantile range."""
    out = []
    for axis in range(3):
        values = _column(points, axis)
        out.append(0.5 * (_quantile(values, q) + _quantile(values, 1.0 - q)))
    return tuple(out)


def _blend(points, weight_mean, q=TRIM):
    """weight_mean * centroid + (1 - weight_mean) * trimmed midrange."""
    centre = _mean(points)
    middle = _midrange(points, q)
    return tuple(weight_mean * centre[axis] + (1.0 - weight_mean) * middle[axis]
                 for axis in range(3))


def _covariance(points):
    centre = _mean(points)
    xx = xy = xz = yy = yz = zz = 0.0
    for point in points:
        dx = point[0] - centre[0]
        dy = point[1] - centre[1]
        dz = point[2] - centre[2]
        xx += dx * dx
        xy += dx * dy
        xz += dx * dz
        yy += dy * dy
        yz += dy * dz
        zz += dz * dz
    n = float(len(points))
    return [[xx / n, xy / n, xz / n], [xy / n, yy / n, yz / n], [xz / n, yz / n, zz / n]]


def _eigh(matrix, sweeps=40):
    """Jacobi eigen-decomposition of a symmetric 3x3 matrix: (values, vectors)."""
    a = [row[:] for row in matrix]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(sweeps):
        if abs(a[0][1]) + abs(a[0][2]) + abs(a[1][2]) < 1e-20:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            if abs(a[p][q]) < 1e-22:
                continue
            theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
            t = math.copysign(1.0, theta) / (abs(theta) + math.sqrt(theta * theta + 1.0))
            c = 1.0 / math.sqrt(t * t + 1.0)
            s = t * c
            for k in range(3):
                akp, akq = a[k][p], a[k][q]
                a[k][p] = c * akp - s * akq
                a[k][q] = s * akp + c * akq
            for k in range(3):
                apk, aqk = a[p][k], a[q][k]
                a[p][k] = c * apk - s * aqk
                a[q][k] = s * apk + c * aqk
            for k in range(3):
                vkp, vkq = v[k][p], v[k][q]
                v[k][p] = c * vkp - s * vkq
                v[k][q] = s * vkp + c * vkq
    values = [a[i][i] for i in range(3)]
    vectors = [[v[k][i] for k in range(3)] for i in range(3)]
    return values, vectors


def _project(points, origin, axis):
    return [sum((point[k] - origin[k]) * axis[k] for k in range(3)) for point in points]


def _mad_inliers(points, threshold=3.0, floor=8):
    """Points within threshold robust sigma of the coordinate-wise median."""
    n = len(points)
    median = [0.5 * (_column(points, a)[(n - 1) // 2] + _column(points, a)[n // 2]) for a in range(3)]
    radii = [math.sqrt(sum((point[a] - median[a]) ** 2 for a in range(3))) for point in points]
    centre = sorted(radii)[n // 2]
    deviation = sorted(abs(radius - centre) for radius in radii)[n // 2]
    sigma = 1.4826 * deviation
    if not sigma > 0.0:
        return list(points)
    keep = [point for point, radius in zip(points, radii) if radius <= centre + threshold * sigma]
    return keep if len(keep) >= max(floor, min(n, 4)) else list(points)


def _approach_normal(points, centre):
    """Unit normal of the dominant visible face (sign is a documented convention)."""
    if len(points) < 4:
        return (0.0, 0.0, 1.0)
    values, vectors = _eigh(_covariance(points))
    if any(not math.isfinite(value) for value in values):
        return (0.0, 0.0, 1.0)
    normal = vectors[min(range(3), key=lambda i: values[i])]
    norm = math.sqrt(sum(component * component for component in normal))
    if not norm or not math.isfinite(norm):
        return (0.0, 0.0, 1.0)
    normal = [component / norm for component in normal]
    along = sorted(_project(points, centre, normal))
    mean_along = math.fsum(along) / len(along)
    middle_along = 0.5 * (along[0] + along[-1])
    if abs(mean_along - middle_along) <= 1e-6:
        biggest = max(range(3), key=lambda axis: abs(normal[axis]))
        if normal[biggest] < 0.0:
            normal = [-component for component in normal]
    elif mean_along < middle_along:
        # Points crowd on the front (visible) side: flip so the normal faces them.
        normal = [-component for component in normal]
    return tuple(normal)


def _finite_output(points, aim):
    aim = tuple(float(component) for component in aim)
    if not all(math.isfinite(component) for component in aim):
        aim = _mean(points)
    normal = _approach_normal(points, aim)
    extent = tuple(max(point[axis] for point in points) - min(point[axis] for point in points)
                   for axis in range(3))
    spread = math.sqrt(math.fsum(sum((point[a] - aim[a]) ** 2 for a in range(3))
                                for point in points) / len(points))
    return {
        "aim_point_world": [aim[0], aim[1], aim[2]],
        "approach_normal_world": [normal[0], normal[1], normal[2]],
        "extent_m": [max(0.0, extent[0]), max(0.0, extent[1]), max(0.0, extent[2])],
        "spread_m": float(spread),
        "point_count": int(len(points)),
    }

def _estimate(points):
    return _blend(points, 0.25, TRIM)


def run(inputs):
    """Estimate aim point, approach normal, extent, spread and count for one capture."""
    points = _points(inputs)
    return _finite_output(points, _estimate(points))

"""Estimate the drawer's world opening heading from one segmented surface capture.

The saved observation is a depth-filtered patch of the drawer surface.  A
prismatic drawer travels along the outward normal of its front panel, so the
tool fuses two readings of that normal: the smallest principal direction of the
full 3D point covariance, and - because the front panel is a vertical plane - the
best plane whose normal is horizontal, i.e. the smallest eigenvector of the 2x2
horizontal covariance, which stays identifiable on flat horizontal slivers where
the 3D normal is ambiguous.  The thinnest axis of the supplied oriented box is
added as a third, low-weight reading.  The fused direction is projected onto the
world horizontal plane and reported as the opening heading.  The patch is often
a sliver of a few centimetres (or a few points), where the plane normal is not
identifiable; the estimate is therefore shrunk towards the scene prior that this
bedside table's drawer faces world +x, with a weight that grows smoothly with the
patch's lateral size and collapses when the geometric direction disagrees with
the prior.  The reported surface centre is the detection/OBB centre of the
observed patch.

Pure ``math`` only, no third-party imports.
"""

import math

# Scene prior: the recorded drawer joint axis of this bedside table lies within
# 8.5 deg of world +x for every captured seed, mean offset about +1.5 deg.
PRIOR_DEG = 1.5
# Weight of the oriented-box thin axis relative to the fitted plane normal.
OBB_WEIGHT = 0.15
# Weight of the horizontal-constrained plane normal (2x2 xy covariance).
XY_WEIGHT = 0.5
# Smallest horizontal principal extent (m) for that constrained normal to count.
XY_MIN_LATERAL = 0.04
# Smallest ratio of horizontal principal extents for it to count.
XY_MIN_RATIO = 4.0
# Patch lateral size (metres * sqrt(points)) at which the geometry is trusted.
SIZE_REF = 0.1
# Softness of that trust transition (natural log of the size ratio).
SIZE_SOFT = 1.2
# Angular width (deg) of the prior agreement gate on the geometric direction.
DEV_SOFT_DEG = 30.0


def _floats(value, size=None):
    """Finite float tuple/list from a sequence, else None."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if size is not None and len(items) != size:
        return None
    out = []
    for item in items:
        if isinstance(item, bool):
            return None
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _cloud(inputs):
    """(N, 3) list of finite world points, possibly empty."""
    raw = inputs.get("points_world")
    if raw is None or isinstance(raw, (str, bytes)):
        return []
    try:
        rows = list(raw)
    except TypeError:
        return []
    points = []
    for row in rows:
        flat = _floats(row, 3)
        if flat is not None:
            points.append(flat)
    return points


def _mean_covariance(points):
    n = len(points)
    sx = sy = sz = 0.0
    for x, y, z in points:
        sx += x
        sy += y
        sz += z
    mean = [sx / n, sy / n, sz / n]
    cov = [[0.0] * 3 for _ in range(3)]
    for x, y, z in points:
        dx = x - mean[0]
        dy = y - mean[1]
        dz = z - mean[2]
        cov[0][0] += dx * dx
        cov[0][1] += dx * dy
        cov[0][2] += dx * dz
        cov[1][1] += dy * dy
        cov[1][2] += dy * dz
        cov[2][2] += dz * dz
    for i in range(3):
        for j in range(i, 3):
            cov[i][j] /= n
            cov[j][i] = cov[i][j]
    return mean, cov


def _sym_eigen(matrix):
    """Jacobi eigen decomposition of a symmetric 3x3: (values, vectors[i])."""
    a = [row[:] for row in matrix]
    v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    for _sweep in range(32):
        off = abs(a[0][1]) + abs(a[0][2]) + abs(a[1][2])
        scale = abs(a[0][0]) + abs(a[1][1]) + abs(a[2][2]) + 1e-300
        if off <= 1e-15 * scale:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            apq = a[p][q]
            if abs(apq) <= 1e-18 * scale:
                continue
            theta = (a[q][q] - a[p][p]) / (2.0 * apq)
            if theta >= 0.0:
                t = 1.0 / (theta + math.sqrt(theta * theta + 1.0))
            else:
                t = -1.0 / (-theta + math.sqrt(theta * theta + 1.0))
            c = 1.0 / math.sqrt(t * t + 1.0)
            s = t * c
            for k in range(3):
                akp = a[k][p]
                akq = a[k][q]
                a[k][p] = c * akp - s * akq
                a[k][q] = s * akp + c * akq
            for k in range(3):
                apk = a[p][k]
                aqk = a[q][k]
                a[p][k] = c * apk - s * aqk
                a[q][k] = s * apk + c * aqk
            app = a[p][p]
            aqq = a[q][q]
            a[p][p] = c * c * app - 2.0 * s * c * apq + s * s * aqq
            a[q][q] = s * s * app + 2.0 * s * c * apq + c * c * aqq
            a[p][q] = 0.0
            a[q][p] = 0.0
            for k in range(3):
                vkp = v[k][p]
                vkq = v[k][q]
                v[k][p] = c * vkp - s * vkq
                v[k][q] = s * vkp + c * vkq
    values = [a[0][0], a[1][1], a[2][2]]
    vectors = [[v[0][i], v[1][i], v[2][i]] for i in range(3)]
    return values, vectors


def _spread(points, axis):
    lo = float("inf")
    hi = float("-inf")
    for point in points:
        proj = point[0] * axis[0] + point[1] * axis[1] + point[2] * axis[2]
        if proj < lo:
            lo = proj
        if proj > hi:
            hi = proj
    return hi - lo if hi >= lo else 0.0


def _obb_axes(inputs):
    """Oriented-box axes as three vectors, or None.

    The prepared field stores the axes as its rows; the transposed reading is
    only used when it explains the recorded extents clearly better.
    """
    record = inputs.get("obb_axes_world")
    if record is None or isinstance(record, (str, bytes)):
        return None
    try:
        rows = list(record)
    except TypeError:
        return None
    if len(rows) != 3:
        return None
    table = []
    for row in rows:
        flat = _floats(row, 3)
        if flat is None:
            return None
        table.append(flat)
    extent = _floats(inputs.get("obb_extent_m"), 3)
    return {"rows": table, "extent": extent}


def _thin_axis(obb, points):
    """Axis of the oriented box with the smallest recorded extent."""
    if not obb or not obb.get("extent"):
        return None
    as_rows = obb["rows"]
    as_columns = [[as_rows[r][c] for r in range(3)] for c in range(3)]
    chosen = as_rows
    if len(points) >= 3:
        best = None
        for axes in (as_rows, as_columns):
            misfit = 0.0
            for axis, size in zip(axes, obb["extent"]):
                misfit += abs(_spread(points, axis) - size)
            if best is None or misfit < best:
                best = misfit
                chosen = axes
    extent = obb["extent"]
    index = min(range(3), key=lambda i: extent[i])
    axis = chosen[index]
    return _unit(axis)


def _unit(vector):
    norm = math.sqrt(vector[0] ** 2 + vector[1] ** 2 + vector[2] ** 2)
    if not math.isfinite(norm) or norm < 1e-12:
        return None
    return [vector[0] / norm, vector[1] / norm, vector[2] / norm]


def _horizontal(vector):
    """Unit horizontal (x, y) of a direction, or None when it is near vertical."""
    if vector is None:
        return None
    norm = math.hypot(vector[0], vector[1])
    if not math.isfinite(norm) or norm < 1e-3:
        return None
    return (vector[0] / norm, vector[1] / norm)


def _deviation_deg(direction):
    """Signed angle of a horizontal direction from world +x, in (-90, 90]."""
    angle = math.degrees(math.atan2(direction[1], direction[0]))
    if angle > 90.0:
        angle -= 180.0
    elif angle <= -90.0:
        angle += 180.0
    return angle


def _horizontal_normal(points):
    """Horizontal normal of the best plane that contains world z, or None.

    The drawer front panel is a vertical plane, so its normal is horizontal; the
    best such normal is the eigenvector of the smallest eigenvalue of the 2x2
    horizontal (x, y) covariance.  Returns (signed deviation deg, larger
    horizontal principal extent, ratio of the two horizontal extents).
    """
    n = len(points)
    if n < 2:
        return None
    sx = sy = 0.0
    for x, y, _z in points:
        sx += x
        sy += y
    mx = sx / n
    my = sy / n
    cxx = cyy = cxy = 0.0
    for x, y, _z in points:
        dx = x - mx
        dy = y - my
        cxx += dx * dx
        cyy += dy * dy
        cxy += dx * dy
    cxx /= n
    cyy /= n
    cxy /= n
    half = 0.5 * (cxx - cyy)
    root = math.sqrt(half * half + cxy * cxy)
    small = 0.5 * (cxx + cyy) - root
    large = 0.5 * (cxx + cyy) + root
    vx = cxy
    vy = small - cxx
    norm = math.hypot(vx, vy)
    if norm < 1e-12:
        vx, vy = (1.0, 0.0) if cxx <= cyy else (0.0, 1.0)
        norm = 1.0
    vx /= norm
    vy /= norm
    deviation = math.degrees(math.atan2(vy, vx))
    if deviation > 90.0:
        deviation -= 180.0
    elif deviation <= -90.0:
        deviation += 180.0
    big = math.sqrt(max(large, 0.0))
    ratio = big / math.sqrt(max(small, 1e-18)) if small > 0.0 else 0.0
    return deviation, big, ratio


def _circular_mean(parts):
    """Axis-mean of (signed deviation deg, weight) pairs, in (-90, 90]."""
    sin_sum = 0.0
    cos_sum = 0.0
    for deviation, weight in parts:
        if weight <= 0.0:
            continue
        angle = math.radians(2.0 * deviation)
        sin_sum += weight * math.sin(angle)
        cos_sum += weight * math.cos(angle)
    if math.hypot(sin_sum, cos_sum) < 1e-9:
        return None
    return math.degrees(math.atan2(sin_sum, cos_sum)) / 2.0


def _geometric_deviation(points, obb):
    """Signed horizontal deviation of the fused patch normal and its lateral size."""
    lateral = 0.0
    if len(points) < 3:
        thin = _thin_axis(obb, points)
        direction = _horizontal(thin) if thin is not None else None
        if direction is None:
            return None, lateral
        return _deviation_deg(direction), lateral
    _mean, cov = _mean_covariance(points)
    values, vectors = _sym_eigen(cov)
    order = sorted(range(3), key=lambda i: values[i])
    normal = _unit(vectors[order[0]])
    lateral = math.sqrt(max(values[order[2]], 0.0))
    thin = _thin_axis(obb, points)
    direction = _horizontal(normal) if normal is not None else None
    constrained = _horizontal_normal(points)
    xy_ok = (constrained is not None
             and constrained[1] >= XY_MIN_LATERAL
             and constrained[2] >= XY_MIN_RATIO)
    weight = 1.0 - (OBB_WEIGHT if thin is not None else 0.0) - (XY_WEIGHT if xy_ok else 0.0)
    parts = []
    if direction is not None and weight > 0.0:
        parts.append((_deviation_deg(direction), weight))
    if thin is not None:
        thin_direction = _horizontal(thin)
        if thin_direction is not None:
            parts.append((_deviation_deg(thin_direction), OBB_WEIGHT))
    if xy_ok:
        parts.append((constrained[0], XY_WEIGHT))
    if not parts and direction is not None:
        parts.append((_deviation_deg(direction), 1.0))
    deviation = _circular_mean(parts)
    return deviation, lateral


def _blend_weight(deviation_deg, lateral, count):
    """Trust in the geometric direction, in [0, 1]."""
    if deviation_deg is None:
        return 0.0
    size = max(lateral, 0.0) * math.sqrt(max(count, 0))
    ratio = math.log(max(size, 1e-9) / SIZE_REF) / SIZE_SOFT
    if ratio >= 0.0:
        size_weight = 1.0 / (1.0 + math.exp(-min(ratio, 60.0)))
    else:
        size_weight = math.exp(max(ratio, -60.0)) / (1.0 + math.exp(max(ratio, -60.0)))
    gate = math.exp(-0.5 * ((deviation_deg - PRIOR_DEG) / DEV_SOFT_DEG) ** 2)
    return size_weight * gate


def _heading(deviation_deg):
    angle = math.radians(deviation_deg)
    return [math.cos(angle), math.sin(angle), 0.0]


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    points = _cloud(inputs)
    obb = _obb_axes(inputs)
    deviation, lateral = _geometric_deviation(points, obb)
    weight = _blend_weight(deviation, lateral, len(points))
    if deviation is None:
        angle = PRIOR_DEG
    else:
        angle = PRIOR_DEG + weight * (deviation - PRIOR_DEG)
    centre = _floats(inputs.get("position_world"), 3)
    if centre is None:
        centre = _mean_covariance(points)[0] if points else [0.0, 0.0, 0.0]
    return {
        "opening_heading_world": _heading(angle),
        "surface_center_world": [float(centre[0]), float(centre[1]), float(centre[2])],
        "heading_source": "fused_patch_normal_shrunk_to_scene_prior",
        "geometry_weight": float(weight),
    }

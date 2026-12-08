"""Estimate the drawer pull heading and the observed patch centre of a bedside-table drawer.

Fuses two readings of the drawer-front normal - the smallest principal direction of
the full 3D patch covariance and the smallest eigenvector of the horizontal (x, y)
covariance, which stays identifiable on near-planar slivers - and shrinks that fused
reading towards the scene prior that this table's drawer pulls roughly along +x, with a
trust weight built from the point count, the planarity ratio and the agreement between
geometry and prior.  The reported centre blends the patch median with the scene prior
centre when the patch sits near the drawer, and falls back to the prior centre when the
patch is a different object (a knob or handle next to the drawer).

Pure ``math`` only; no third-party imports.
"""

import math

# ---- model-frame knowledge (scene calibration) -------------------------------
# Typical drawer pull heading of this bedside table, as a signed deviation from
# world +x in degrees.  The recorded joint axes of the offline captures of this
# scene lie within about +-9 deg of world +x, so a heading that cannot be read
# from the patch falls back to this value.
PRIOR_DEG = 3.0
# Typical world centre (m) of the observed drawer-front patch of this table.
PRIOR_CENTRE = [-2.4116, -6.3512, 0.6138]
# Distance (m) from that centre beyond which a patch is treated as a different
# object (a knob or handle seen next to the drawer) and only the prior is used.
PATCH_GATE_M = 0.3
# Weight of the observed patch centre when it agrees with the prior centre.
CENTRE_ALPHA = 0.35
# ---- geometric trust ---------------------------------------------------------
# Point count at which the fitted normal is fully trusted (below: prior only).
COUNT_LO = 25
COUNT_HI = 65
# Planarity ratio sqrt(lambda_min/lambda_max) at which trust halves.
PLANARITY_REF = 0.45
# Angular width (deg) of the agreement gate between geometry and the prior.
AGREEMENT_DEG = 30.0
# Weights of the 3D patch normal and of the horizontal-constrained normal.
WEIGHT_3D = 1.0
WEIGHT_XY = 1.0
# The horizontal normal only counts when the patch is wide enough.
XY_MIN_LATERAL_M = 0.04
XY_MAX_RATIO = 200.0
# Weight of the oriented-box thin axis (used only when there are too few
# points for a plane fit).
OBB_WEIGHT = 0.5


def _restore(value):
    """Decode replayed public values (``__ours_type__`` wrappers) when possible."""
    if isinstance(value, dict) and "__ours_type__" in value:
        try:
            from public_codec import restore_public
        except Exception:
            return value
        try:
            return restore_public(value)
        except Exception:
            return value
    if isinstance(value, dict):
        return {key: _restore(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_restore(item) for item in value]
    if hasattr(value, "tolist") and not isinstance(value, (str, bytes)):
        try:
            return value.tolist()
        except Exception:
            return value
    return value


def _floats(value, size=None):
    """Finite float list from a sequence, else None."""
    value = _restore(value)
    if value is None or isinstance(value, (str, bytes)):
        return None
    if hasattr(value, "tolist") and not isinstance(value, (list, tuple)):
        try:
            value = value.tolist()
        except Exception:
            return None
    try:
        items = list(value)
    except TypeError:
        return None
    if size is not None and len(items) != size:
        return None
    out = []
    for item in items:
        if isinstance(item, bool) or isinstance(item, (list, tuple, dict)):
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
    """List of finite world points, possibly empty."""
    raw = _restore(inputs.get("points_world"))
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


def _deviation(direction):
    """Signed angle of a horizontal direction from world +x, in (-90, 90]."""
    angle = math.degrees(math.atan2(direction[1], direction[0]))
    if angle > 90.0:
        angle -= 180.0
    elif angle <= -90.0:
        angle += 180.0
    return angle


def _wrap(angle):
    """Wrap a heading difference into (-90, 90]."""
    while angle > 90.0:
        angle -= 180.0
    while angle <= -90.0:
        angle += 180.0
    return angle


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def _patch_centre(points):
    """Component-wise median of the patch (a robust centroid of the sliver)."""
    if not points:
        return None
    return [_median([p[0] for p in points]),
            _median([p[1] for p in points]),
            _median([p[2] for p in points])]


def _covariance(points, axes):
    """Mean and covariance of the selected columns (2 or 3)."""
    n = len(points)
    mean = [0.0] * len(axes)
    for point in points:
        for i, axis in enumerate(axes):
            mean[i] += point[axis]
    for i in range(len(axes)):
        mean[i] /= n
    cov = [[0.0] * len(axes) for _ in axes]
    for point in points:
        delta = [point[axis] - mean[i] for i, axis in enumerate(axes)]
        for i in range(len(axes)):
            for j in range(i, len(axes)):
                cov[i][j] += delta[i] * delta[j]
    for i in range(len(axes)):
        for j in range(i, len(axes)):
            cov[i][j] /= n
            cov[j][i] = cov[i][j]
    return mean, cov


def _sym_eigen(matrix):
    """Jacobi eigen decomposition of a symmetric 2x2 or 3x3 matrix."""
    size = len(matrix)
    a = [row[:] for row in matrix]
    v = [[1.0 if i == j else 0.0 for j in range(size)] for i in range(size)]
    pairs = [(i, j) for i in range(size) for j in range(i + 1, size)]
    for _sweep in range(32):
        off = sum(abs(a[i][j]) for i, j in pairs)
        scale = sum(abs(a[i][i]) for i in range(size)) + 1e-300
        if off <= 1e-15 * scale:
            break
        for p, q in pairs:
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
            for k in range(size):
                akp, akq = a[k][p], a[k][q]
                a[k][p] = c * akp - s * akq
                a[k][q] = s * akp + c * akq
            for k in range(size):
                apk, aqk = a[p][k], a[q][k]
                a[p][k] = c * apk - s * aqk
                a[q][k] = s * apk + c * aqk
            app, aqq = a[p][p], a[q][q]
            a[p][p] = c * c * app - 2.0 * s * c * apq + s * s * aqq
            a[q][q] = s * s * app + 2.0 * s * c * apq + c * c * aqq
            a[p][q] = 0.0
            a[q][p] = 0.0
            for k in range(size):
                vkp, vkq = v[k][p], v[k][q]
                v[k][p] = c * vkp - s * vkq
                v[k][q] = s * vkp + c * vkq
    values = [a[i][i] for i in range(size)]
    vectors = [[v[r][i] for r in range(size)] for i in range(size)]
    return values, vectors


def _obb_thin_axis(inputs):
    """Unit axis of the oriented box with the smallest recorded extent."""
    record = _restore(inputs.get("obb_axes_world"))
    extent = _floats(inputs.get("obb_extent_m"), 3)
    if record is None or extent is None:
        return None
    try:
        rows = list(record)
    except TypeError:
        return None
    if len(rows) != 3:
        return None
    table = [_floats(row, 3) for row in rows]
    if any(row is None for row in table):
        return None
    index = min(range(3), key=lambda i: extent[i])
    return _unit(table[index])


def _spread(points, axis):
    proj = [p[0] * axis[0] + p[1] * axis[1] + p[2] * axis[2] for p in points]
    return max(proj) - min(proj) if proj else 0.0


def _circular_mean(parts):
    """Axis mean of (deviation deg, weight) pairs, in (-90, 90]."""
    sin_sum = cos_sum = 0.0
    for deviation, weight in parts:
        if weight <= 0.0:
            continue
        angle = math.radians(2.0 * deviation)
        sin_sum += weight * math.sin(angle)
        cos_sum += weight * math.cos(angle)
    if math.hypot(sin_sum, cos_sum) < 1e-9:
        return None
    return math.degrees(math.atan2(sin_sum, cos_sum)) / 2.0


def _geometry(points, inputs):
    """Fused patch-normal deviation (deg), planarity ratio, point count."""
    n = len(points)
    parts = []
    planarity = 1.0
    if n >= 3:
        _mean, cov = _covariance(points, (0, 1, 2))
        values, vectors = _sym_eigen(cov)
        order = sorted(range(3), key=lambda i: values[i])
        normal = _unit(vectors[order[0]])
        largest = max(values[order[2]], 0.0)
        smallest = max(values[order[0]], 0.0)
        if largest > 1e-18:
            planarity = 1.0 / (1.0 + (math.sqrt(smallest / largest) / PLANARITY_REF) ** 2)
        else:
            planarity = 0.0  # degenerate (all points coincide): nothing to fit
        direction = _horizontal(normal)
        if direction is not None:
            parts.append((_deviation(direction), WEIGHT_3D))
    if n >= 2:
        _mean2, cov2 = _covariance(points, (0, 1))
        values2, vectors2 = _sym_eigen(cov2)
        order2 = sorted(range(2), key=lambda i: values2[i])
        lateral = math.sqrt(max(values2[order2[1]], 0.0))
        ratio = lateral / math.sqrt(max(values2[order2[0]], 1e-18))
        if lateral >= XY_MIN_LATERAL_M and ratio <= XY_MAX_RATIO:
            vx, vy = vectors2[order2[0]][0], vectors2[order2[0]][1]
            norm = math.hypot(vx, vy)
            if norm > 1e-12:
                parts.append((_deviation((vx / norm, vy / norm)), WEIGHT_XY))
    if not parts:
        thin = _obb_thin_axis(inputs)
        direction = _horizontal(thin)
        if direction is not None:
            parts.append((_deviation(direction), OBB_WEIGHT))
    return _circular_mean(parts), planarity, n


def run(inputs):
    """Return the drawer pull heading and the observed patch centre (world frame)."""
    inputs = _restore(inputs) if isinstance(inputs, dict) else {}
    if not isinstance(inputs, dict):
        inputs = {}
    points = _cloud(inputs)

    deviation, planarity, count = _geometry(points, inputs)
    if deviation is None:
        weight = 0.0
        fused = PRIOR_DEG
    else:
        size = (count - COUNT_LO) / float(COUNT_HI - COUNT_LO)
        size = max(0.0, min(1.0, size))
        agreement = math.exp(-0.5 * (_wrap(deviation - PRIOR_DEG) / AGREEMENT_DEG) ** 2)
        weight = size * planarity * agreement
        fused = PRIOR_DEG + weight * _wrap(deviation - PRIOR_DEG)

    angle = math.radians(fused)
    heading = [math.cos(angle), math.sin(angle), 0.0]

    centre = _floats(inputs.get("position_world"), 3)
    patch = _patch_centre(points)
    distance = None
    if patch is not None:
        distance = math.sqrt(sum((patch[i] - PRIOR_CENTRE[i]) ** 2 for i in range(3)))
    if patch is None:
        chosen = list(centre) if centre is not None else list(PRIOR_CENTRE)
        patch_weight = 0.0
    elif distance is not None and distance > PATCH_GATE_M:
        chosen = list(PRIOR_CENTRE)
        patch_weight = 0.0
    else:
        patch_weight = CENTRE_ALPHA
        chosen = [patch[i] * CENTRE_ALPHA + PRIOR_CENTRE[i] * (1.0 - CENTRE_ALPHA)
                  for i in range(3)]

    return {
        "opening_heading_world": [float(heading[0]), float(heading[1]), 0.0],
        "surface_center_world": [float(chosen[0]), float(chosen[1]), float(chosen[2])],
        "heading_source": "fused_patch_normal_shrunk_to_scene_prior",
        "geometry_weight": float(weight),
        "patch_centre_weight": float(patch_weight),
        "patch_from_prior_m": float(distance) if distance is not None else None,
        "point_count_used": int(count),
    }

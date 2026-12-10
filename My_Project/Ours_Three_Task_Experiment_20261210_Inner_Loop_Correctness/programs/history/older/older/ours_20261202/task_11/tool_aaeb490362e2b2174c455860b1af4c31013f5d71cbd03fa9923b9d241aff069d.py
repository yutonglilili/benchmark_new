"""Drawer-pull geometry from one saved ``get_object_pose`` observation.

The tool measures, from the segmented world-frame point cloud alone:

* ``pull_axis_world``   -- horizontal normal of the observed drawer front panel
                          (the line the front face travels on when pulled),
* ``lateral_axis_world``-- the in-plane horizontal axis of that panel,
* ``front_anchor_world``-- the middle of the observed front patch (a re-grasp
                          aim point on the front surface),
* ``front_offset_m``    -- front-most projection of the patch on the pull axis
                          (90th percentile of dot(points, pull axis)),
* ``front_span_m``      -- lateral width of the observed patch.

Method (all measurements come from the tool's own input cloud, standard library
only, no simulators and no stored instances):

1. **Pull line.**  Every neighbourhood of ``k`` nearest points is fitted with a
   total-least-squares plane; planes that are close to vertical contribute their
   horizontal normal, weighted by planarity ``(l1 - l0) / l2``, to a 1-degree
   azimuth histogram (axis sign is irrelevant here, azimuth is taken mod 180).
   The histogram peak gives the dominant vertical-surface orientation, and the
   planarity-weighted mean of the normals within +/-15 degrees of that peak
   gives the pull direction.  A plane fit to the dominant front-panel slab then
   refines it, so a dense panel is recovered to a few tenths of a degree.
   When the capture holds fewer than ~24 points (a knob or handle blob) the
   surface normal is not identifiable, so the family prior is used instead: on
   this bedside-table family the drawer front is always roughly normal to world
   +x (all recorded scenes lie within 9 degrees of it).
2. **Outward sign.**  The observed cloud sits on the outside of the panel plus
   some of the drawer interior.  For a panel capture the panel is the densest
   plane perpendicular to the pull axis and the bulk of the cloud lies behind
   it, so the axis is flipped until the panel is the front-most (maximum
   projection) side; that sign is used consistently everywhere below.  A knob
   or handle blob carries no bulk to disambiguate the two sides, so it keeps the
   family's front direction (world +x, all recorded scenes face that way) and
   the declared ``front_offset_m`` stays the front-most projection along the
   *declared* axis.  Any consumer that differences two captures therefore keeps
   the same reading.
3. **Anchor.**  ``lateral`` is the median lateral position of the front-panel
   slab.  For a panel capture the drawer front is the top 0.176 m band of the
   coplanar table front, so the vertical aim point is the middle of that band
   (``z_max - 0.088``) - this stays correct when the capture also contains the
   lower table front - and the anchor is pushed 0.033 m along the declared pull
   axis onto the physical front surface (the depth-filtered sheet sits a few
   centimetres behind it).  A knob/handle blob already is the outermost observed
   surface, so there the anchor sits just outside its front-most sample (0.007 m)
   at the blob's own median height.  Finally, if the anchor ends up farther than
   6 cm from any sample it is snapped to the nearest observed point, so it always
   lies on the observed patch.

Known limitations: a capture with fewer than ~24 points (small knob clouds)
cannot fix a normal, so it falls back to the +x family prior and its axis error
is that of the prior (a few degrees, but up to ~9 degrees here); it also assumes
that such a blob is observed from the family's front side, so a drawer seen from
the opposite side would put the anchor about 3 cm inside its recorded box.
Captures whose segmentation missed the drawer entirely (floor / other furniture)
still produce a self-consistent answer, but it describes whatever was observed.
"""

import math

# ---------------------------------------------------------------- constants
_NMIN = 24          # points needed before local normals are trusted
_SUB = 300          # cap on the number of points used for normal estimation
_K = 10             # neighbours per local plane fit
_NZMAX = 0.6        # ignore near-horizontal local planes for the azimuth vote
_HALF = 15.0        # degrees of normals averaged around the histogram peak
_SLAB = 0.015       # half-width of the front-panel slab
_BIN = 0.010        # histogram bin for locating the panel plane
_PRIOR = (1.0, 0.0, 0.0)
_DELTA = 0.033      # panel: depth-filter offset from the slab onto the front face
_BLOBD = 0.007      # blob (knob/handle): offset from its outermost sample
_HALF_H = 0.088     # half of the 0.176 m drawer-front height
_FLIPBIAS = 0.004   # m of bulk offset needed before flipping the axis sign
_SNAP = 0.06        # snap the anchor to a sample beyond this distance


# ---------------------------------------------------------------- small helpers
def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vec3(value):
    if value is None or isinstance(value, (str, bytes)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) == 3 and all(isinstance(i, (list, tuple)) and len(i) == 1 for i in items):
        items = [i[0] for i in items]
    if len(items) != 3:
        return None
    out = [_num(i) for i in items]
    return None if any(i is None for i in out) else out


def _points(value):
    if value is None or isinstance(value, (str, bytes)):
        return []
    try:
        rows = list(value)
    except TypeError:
        return []
    out = []
    for row in rows:
        point = _vec3(row)
        if point is not None:
            out.append(point)
    return out


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _unit(a):
    n = _norm(a)
    return [a[0] / n, a[1] / n, a[2] / n] if n > 1e-12 else None


def _lateral(u):
    v = [-u[1], u[0], 0.0]
    n = math.hypot(v[0], v[1])
    return [v[0] / n, v[1] / n, 0.0] if n > 1e-12 else [0.0, 1.0, 0.0]


def _percentile(values, fraction):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    if n == 1:
        return ordered[0]
    position = fraction * (n - 1)
    lower = int(math.floor(position))
    upper = min(lower + 1, n - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _median(values):
    return _percentile(values, 0.5)


def _jacobi3(matrix, sweeps=24):
    """Eigenvalues (ascending) and eigenvectors of a symmetric 3x3 matrix."""
    a = [list(row) for row in matrix]
    v = [[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)]
    for _ in range(sweeps):
        off = abs(a[0][1]) + abs(a[0][2]) + abs(a[1][2])
        if off < 1e-18:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            if abs(a[p][q]) < 1e-20:
                continue
            theta = (a[q][q] - a[p][p]) / (2.0 * a[p][q])
            t = (1.0 if theta >= 0.0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1.0))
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
    order = sorted(range(3), key=lambda i: a[i][i])
    values = [a[i][i] for i in order]
    vectors = [[v[r][i] for r in range(3)] for i in order]
    return values, vectors


def _covariance(points):
    n = float(len(points))
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n
    mz = sum(p[2] for p in points) / n
    a00 = a01 = a02 = a11 = a12 = a22 = 0.0
    for p in points:
        dx, dy, dz = p[0] - mx, p[1] - my, p[2] - mz
        a00 += dx * dx
        a01 += dx * dy
        a02 += dx * dz
        a11 += dy * dy
        a12 += dy * dz
        a22 += dz * dz
    return [[a00 / n, a01 / n, a02 / n],
            [a01 / n, a11 / n, a12 / n],
            [a02 / n, a12 / n, a22 / n]]


# ---------------------------------------------------------------- panel model
def _local_axis(points):
    """Horizontal normal of the dominant near-vertical surface, or None."""
    n = len(points)
    step = max(1, int(math.ceil(n / float(_SUB))))
    sub = points[::step] if step > 1 else points
    n = len(sub)
    k = min(_K, n)
    if k < 4:
        return None
    bins = [0.0] * 180
    items = []
    total = 0.0
    for i in range(n):
        p = sub[i]
        order = sorted(range(n), key=lambda j: ((sub[j][0] - p[0]) ** 2 +
                                                (sub[j][1] - p[1]) ** 2 +
                                                (sub[j][2] - p[2]) ** 2))[:k]
        neigh = [sub[j] for j in order]
        values, vectors = _jacobi3(_covariance(neigh))
        if values[2] <= 0.0:
            continue
        normal = vectors[0]
        if abs(normal[2]) > _NZMAX:
            continue
        weight = max(0.0, (values[1] - values[0]) / values[2])
        if weight <= 0.0:
            continue
        azimuth = math.degrees(math.atan2(normal[1], normal[0])) % 180.0
        bins[int(azimuth) % 180] += weight
        items.append((azimuth, weight, normal))
        total += weight
    if total <= 0.0 or not items:
        return None
    kernel = (1.0, 2.0, 3.0, 2.0, 1.0)
    smoothed = []
    for i in range(180):
        acc = 0.0
        for j, kw in enumerate(kernel):
            acc += kw * bins[(i + j - 2) % 180]
        smoothed.append(acc)
    peak = max(range(180), key=lambda i: smoothed[i])

    def perp(a, b):
        d = abs((a - b) % 180.0)
        return min(d, 180.0 - d)

    acc = [0.0, 0.0, 0.0]
    mass = 0.0
    for azimuth, weight, normal in items:
        if perp(azimuth, peak) > _HALF:
            continue
        h = [normal[0], normal[1], 0.0]
        hn = math.hypot(h[0], h[1])
        if hn <= 1e-12:
            continue
        acc[0] += weight * h[0] / hn
        acc[1] += weight * h[1] / hn
        mass += weight
    if mass <= 0.0:
        return None
    return _unit([acc[0], acc[1], 0.0])


def _panel_plane(projections, width=_BIN):
    """Location of the densest plane perpendicular to the axis and its count."""
    lo = min(projections)
    nb = max(1, int(math.floor((max(projections) - lo) / width)) + 1)
    counts = [0] * nb
    for value in projections:
        index = int((value - lo) / width)
        counts[min(nb - 1, max(0, index))] += 1
    best = max(range(nb), key=lambda i: counts[i])
    left = lo + best * width
    band = [v for v in projections if left - 0.5 * width <= v <= left + 1.5 * width]
    return (_median(band) if band else left + 0.5 * width), counts[best]


def _outward(points, axis, plane, bias=_FLIPBIAS):
    """Flip the axis so that the panel plane is the front-most side."""
    projections = [_dot(p, axis) for p in points]
    if sum(projections) / float(len(projections)) - plane > bias:
        return [-axis[0], -axis[1], 0.0]
    return axis


def _refine(points, axis):
    """Refit the axis as the horizontal normal of the front-panel slab."""
    projections = [_dot(p, axis) for p in points]
    plane, _count = _panel_plane(projections)
    slab = [p for p, t in zip(points, projections) if abs(t - plane) <= _SLAB]
    if len(slab) < 8:
        return axis, plane
    _values, vectors = _jacobi3(_covariance(slab))
    normal = vectors[0]
    horizontal = _unit([normal[0], normal[1], 0.0])
    if horizontal is None:
        return axis, plane
    if _dot(horizontal, axis) < 0.0:
        horizontal = [-horizontal[0], -horizontal[1], 0.0]
    projections = [_dot(p, horizontal) for p in points]
    plane, _count = _panel_plane(projections)
    return horizontal, plane


# ---------------------------------------------------------------- entrypoint
def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    points = _points(inputs.get("cloud_points_world"))
    reported = _vec3(inputs.get("reported_position_world"))

    if not points:
        anchor = reported if reported is not None else [0.0, 0.0, 0.0]
        axis = [_PRIOR[0], _PRIOR[1], 0.0]
        return {"pull_axis_world": axis, "lateral_axis_world": _lateral(axis),
                "front_anchor_world": [float(v) for v in anchor],
                "front_offset_m": 0.0, "front_span_m": 0.0}

    axis = _local_axis(points) if len(points) >= _NMIN else None
    if axis is None:
        axis = [_PRIOR[0], _PRIOR[1], 0.0]
    axis = _unit([axis[0], axis[1], 0.0]) or [1.0, 0.0, 0.0]

    projections = [_dot(p, axis) for p in points]
    plane, _count = _panel_plane(projections)
    if len(points) >= _NMIN:
        # A panel cloud also holds drawer interior behind the front sheet, so
        # the bulk tells us which side is outside and the axis sign is fixed
        # from the data; then the panel slab refines the direction itself.
        axis = _outward(points, axis, plane)
        axis, plane = _refine(points, axis)
        axis = _outward(points, axis, plane)
    # the axis sign may have changed above: every downstream reading
    # (plane, offset, inlier slab, anchor) must use the declared direction
    projections = [_dot(p, axis) for p in points]
    plane, _count = _panel_plane(projections)

    lateral = _lateral(axis)
    lateral_projections = [_dot(p, lateral) for p in points]
    inlier = [i for i, t in enumerate(projections) if abs(t - plane) <= _SLAB]
    if not inlier:
        inlier = list(range(len(points)))
    heights = [points[i][2] for i in inlier]
    lateral_centre = _median([lateral_projections[i] for i in inlier])
    if len(points) >= _NMIN:
        # front panel: the vertical aim is the middle of the drawer-front band
        # and the depth-filtered sheet sits ~3 cm behind the physical face
        anchor_t = plane + _DELTA
        anchor_z = max(heights) - _HALF_H
    else:
        # knob/handle blob: it already is the outermost observed surface, so
        # aim just outside its front-most sample at the blob's own height
        anchor_t = _percentile(projections, 0.90) + _BLOBD
        anchor_z = _median(heights)
    anchor = [anchor_t * axis[0] + lateral_centre * lateral[0],
              anchor_t * axis[1] + lateral_centre * lateral[1],
              anchor_z]

    nearest = min(points, key=lambda p: ((p[0] - anchor[0]) ** 2 + (p[1] - anchor[1]) ** 2 +
                                         (p[2] - anchor[2]) ** 2))
    if math.sqrt((nearest[0] - anchor[0]) ** 2 + (nearest[1] - anchor[1]) ** 2 +
                 (nearest[2] - anchor[2]) ** 2) > _SNAP:
        anchor = [float(nearest[0]), float(nearest[1]), float(nearest[2])]

    front_offset = _percentile(projections, 0.90)
    front_span = max(lateral_projections) - min(lateral_projections)
    return {"pull_axis_world": [float(axis[0]), float(axis[1]), float(axis[2])],
            "lateral_axis_world": [float(lateral[0]), float(lateral[1]), float(lateral[2])],
            "front_anchor_world": [float(anchor[0]), float(anchor[1]), float(anchor[2])],
            "front_offset_m": float(front_offset),
            "front_span_m": float(front_span)}

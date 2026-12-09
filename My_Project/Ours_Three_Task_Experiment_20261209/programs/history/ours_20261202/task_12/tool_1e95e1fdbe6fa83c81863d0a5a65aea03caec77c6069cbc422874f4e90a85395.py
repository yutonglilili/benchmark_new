"""pull_arc_face_frame: pull-arc geometry of one observed cabinet part.

Contract
--------
run(inputs) -> {center_world, outward_normal_world, lateral_axis_world,
hinge_axis_world, edge_low_world, edge_high_world, span_m, height_m,
point_count} for one saved segmented-part observation
(inputs["points_world"]: finite world XYZ points in metres, +Z up).
Pure standard library; no robot API call and no reference truth.

Method
------
1. centre = plain centroid of the observed points (the centre of the observed
   visible surface, which is where a pinch should close).
2. lateral axis = the horizontal direction along the part's dominant flat face.
   It is measured without any model: for a planar, depth-filtered visible face,
   almost every point falls inside a thin slab of one particular orientation, so
   the horizontal direction n that maximises the number of points inside a
   +-1 cm projection band is the face normal.  The maximisation is a coarse 2 deg
   sweep over [0, 180) followed by a 0.5 deg local refinement; all angles within
   2 % of the peak count are treated as tied and the tie is broken toward the
   maximum-variance horizontal direction (the usual face-width prior).
   lateral = that normal rotated +90 deg in the horizontal plane.
3. Dominance guard: the slab count only identifies a face when a sizeable share
   of the cloud actually lies on it.  If the best band holds less than
   FACE_DOMINANCE_MIN of the sampled points (a small, near-isotropic cloud such as
   a short handle bar, where no direction is more slab-like than the others), the
   face normal falls back to the covariance prior: the horizontal direction
   perpendicular to the maximum-variance horizontal direction.
4. Signs: lateral is flipped so that its x component is positive (y positive when
   x ~ 0), and the normal is flipped with it, so the frame is deterministic;
   normal = lateral rotated -90 deg in the horizontal plane.
5. edge_low_world / edge_high_world = the actual observed points with the
   smallest / largest projection on the lateral axis; span_m is the difference of
   those projections (the observed face width, i.e. the pull-arc moment arm) and
   height_m is the observed vertical extent.  The reported edges are sample points,
   not reconstructed corners, so every reported quantity is consistent with the
   cloud that was measured.
6. hinge_axis_world = world +Z: the door turns about a vertical revolute axis and
   the observed part (panel, or the bar mounted on it) is attached to that line at
   whatever opening angle it happens to have.

Known limitations
-----------------
* The span is the width of the *observed* patch, not of the whole door: a partial
  view (a strip next to the hinge, or a view clipped by the image border)
  under-reports the pull-arc radius, and the reported centre then lies on that
  strip.
* When the segmented cloud does not contain the door at all (a neighbouring
  cabinet or the floor), the measured span, centre and edges describe that other
  surface; the numbers are still self-consistent but they are not a door.
* Only the lateral axis is resolved up to 180 deg; the outward sign of the normal
  is a caller convention and may be flipped, and which of the two reported edges
  carries the hinge must be decided by the caller (e.g. from its handle position).
* For a very sparse or strongly non-planar cloud the slab-count direction can be
  noisier than the covariance prior; the dominance guard and the tie-break toward
  that prior limit, but do not remove, this sensitivity.
"""

import math

SLAB_HALF_M = 0.010          # half-width of the "planar face" projection band
HIST_BIN_M = 0.005           # projection histogram bin
COARSE_STEP_DEG = 2.0        # normal-direction sweep resolution
FINE_STEP_DEG = 0.5          # local refinement around the best coarse angles
TIE_FRACTION = 0.02          # counts within 2% of the best are treated as ties
FACE_DOMINANCE_MIN = 0.5     # share of points a face band must hold to be trusted
SWEEP_POINTS = 1200          # cap on points used for the direction sweep
EPS = 1e-12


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


def _subsample(points, cap=SWEEP_POINTS):
    """Deterministic stride thinning for the direction sweep."""
    count = len(points)
    if count <= cap:
        return points
    stride = int(math.ceil(count / float(cap)))
    return points[::stride]


def _principal_angle(sample):
    """Angle (deg, [0, 180)) of the maximum-variance horizontal direction."""
    count = float(len(sample))
    mx = math.fsum(point[0] for point in sample) / count
    my = math.fsum(point[1] for point in sample) / count
    sxx = sxy = syy = 0.0
    for x, y, _ in sample:
        dx = x - mx
        dy = y - my
        sxx += dx * dx
        sxy += dx * dy
        syy += dy * dy
    sxx /= count
    sxy /= count
    syy /= count
    mean = 0.5 * (sxx + syy)
    root = math.sqrt(max(0.0, 0.25 * (sxx - syy) ** 2 + sxy * sxy))
    major = mean + root
    if abs(sxy) > EPS or abs(sxx - major) > EPS:
        return math.degrees(math.atan2(sxy, major - syy)) % 180.0
    return 0.0 if sxx >= syy else 90.0


def _slab_count(sample, angle_deg, window_bins):
    """Max number of points inside one projection band of the given direction."""
    theta = math.radians(angle_deg)
    cosine, sine = math.cos(theta), math.sin(theta)
    projections = [x * cosine + y * sine for x, y, _ in sample]
    low = min(projections)
    high = max(projections)
    if (high - low) <= window_bins * HIST_BIN_M:
        return len(projections)
    counts = {}
    for value in projections:
        index = int((value - low) / HIST_BIN_M)
        counts[index] = counts.get(index, 0) + 1
    first = min(counts)
    last = max(counts)
    if last - first < window_bins:
        return len(projections)
    best = 0
    offset = first
    while offset + window_bins <= last:
        total = 0
        for index in range(offset, offset + window_bins + 1):
            total += counts.get(index, 0)
        if total > best:
            best = total
        offset += 1
    return best if best > 0 else max(counts.values())


def _face_normal(sample):
    """Face-normal angle (deg) and the share of the cloud its slab holds."""
    window_bins = max(1, int(round(2.0 * SLAB_HALF_M / HIST_BIN_M)))
    prior = (_principal_angle(sample) + 90.0) % 180.0
    angles = []
    counts = []
    angle = 0.0
    while angle < 180.0 - 1e-9:
        angles.append(angle)
        counts.append(_slab_count(sample, angle, window_bins))
        angle += COARSE_STEP_DEG
    best = max(counts) if counts else 0
    if best <= 0:
        return prior, 0.0
    threshold = (1.0 - TIE_FRACTION) * best
    refined = []
    for base in angles:
        if counts[angles.index(base)] < threshold:
            continue
        step = -FINE_STEP_DEG
        while step <= FINE_STEP_DEG + 1e-9:
            probe = (base + step) % 180.0
            refined.append((probe, _slab_count(sample, probe, window_bins)))
            step += FINE_STEP_DEG

    def _gap(a, b):
        diff = (a - b) % 180.0
        return min(diff, 180.0 - diff)

    if not refined:
        chosen = min(angles, key=lambda a: _gap(a, prior))
        return chosen, float(best) / float(len(sample))
    peak = max(count for _, count in refined)
    keep = [a for a, count in refined if count >= (1.0 - TIE_FRACTION) * peak]
    chosen = min(keep, key=lambda a: _gap(a, prior))
    return chosen, float(peak) / float(len(sample))


def _unit_horizontal(angle_deg):
    theta = math.radians(angle_deg)
    return math.cos(theta), math.sin(theta)


def run(inputs):
    """Measure the pull-arc frame, edge pair, span and height of one capture."""
    points = _points(inputs)
    count = len(points)
    sample = _subsample(points)

    face_angle, dominance = _face_normal(sample)
    prior_angle = (_principal_angle(sample) + 90.0) % 180.0
    normal_angle = face_angle if dominance >= FACE_DOMINANCE_MIN else prior_angle

    nx, ny = _unit_horizontal(normal_angle)
    lateral_x, lateral_y = -ny, nx           # lateral = normal turned +90 deg
    if lateral_x < 0.0 or (abs(lateral_x) <= EPS and lateral_y < 0.0):
        lateral_x, lateral_y = -lateral_x, -lateral_y
        nx, ny = -nx, -ny
    if abs(nx) <= EPS and abs(ny) <= EPS:
        nx, ny, lateral_x, lateral_y = 0.0, 1.0, 1.0, 0.0

    projections = [point[0] * lateral_x + point[1] * lateral_y for point in points]
    low_index = min(range(count), key=lambda index: projections[index])
    high_index = max(range(count), key=lambda index: projections[index])

    centre_x = math.fsum(point[0] for point in points) / count
    centre_y = math.fsum(point[1] for point in points) / count
    centre_z = math.fsum(point[2] for point in points) / count
    zs = [point[2] for point in points]

    return {
        "center_world": [float(centre_x), float(centre_y), float(centre_z)],
        "outward_normal_world": [float(nx), float(ny), 0.0],
        "lateral_axis_world": [float(lateral_x), float(lateral_y), 0.0],
        "hinge_axis_world": [0.0, 0.0, 1.0],
        "edge_low_world": [float(value) for value in points[low_index]],
        "edge_high_world": [float(value) for value in points[high_index]],
        "span_m": float(max(0.0, projections[high_index] - projections[low_index])),
        "height_m": float(max(0.0, max(zs) - min(zs))),
        "point_count": int(count),
    }

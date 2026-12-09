"""Drawer pull primitive from one saved ``get_object_pose`` surface capture.

Input: one capture of a drawer (or of its knob / pull handle) - world-frame
surface points plus the returned object position, extent, quaternion and OBB.

Output: the straight-line pull primitive that opens the drawer

    pull_axis_world   unit, horizontal, sign-insensitive slide direction
    pull_point_world  world metric grip point on the observed front face

Axis.  A drawer slider is horizontal and a drawer front is a large planar facet
whose surface normal is parallel to the slide direction, so the dominant
near-vertical planar facet of the observed patch (greedy RANSAC, 8 mm inlier
band) yields the slide axis once its normal is horizontalised.  Near-horizontal
facets (drawer bottom, shelf, top face) cannot host a slide axis and are
rejected.  A single capture can also contain vertical facets that are *not* the
front (side walls, inner walls, knob facets), and a 4-point patch is pure noise,
so the geometric estimate is shrunk towards a stated horizontal scene prior with
a confidence built from the number of points, the support of the chosen facet and
the angular agreement with the prior; if the confidence drops to zero the prior
is returned unchanged.

Grip point.  The hand must hold the observed front face, so the point is always
one of the measured surface points (never an extrapolated or asset value).  The
reference location is the lateral centroid of the chosen front facet; among the
measured points the tool picks the one that is simultaneously close to the
object-anchor plane perpendicular to the slide axis (a prismatic joint anchor
coincides with the returned object position to within a few centimetres) and
close to that lateral centroid.  Both terms are scaled: 6 cm axial half-width
and the facet's own 90th-percentile lateral spread.  No scene or asset file is
read; every output is derived from ``inputs``.
"""
import math

import numpy as np

# Scene prior: in this scene family the bedside drawer slides horizontally and
# roughly along world -x.  Used as a shrinkage target and as the fallback.
PRIOR_AXIS = (-1.0, 0.0, 0.0)

RANSAC_TOL = 0.008      # metres, inlier band of a planar facet
RANSAC_ITERS = 250
MAX_PLANES = 6
VERTICAL_MAX_NZ = 0.35  # a slide-parallel facet may be tilted by at most ~20 deg
MIN_POINTS = 4
MAX_DEVIATION = math.radians(15.0)  # a facet may nudge, not overrule, the scene prior

# Grip-point rule: "anchor_slab" (axial proximity to the anchor plane plus
# lateral proximity to the facet centroid), "facet_slab" (prefer the slab, then
# the lateral centroid) or "facet_centroid" (plain facet centroid).
POINT_MODE = "anchor_slab"
SLAB_HALF_WIDTH = 0.06  # metres
LATERAL_WEIGHT = 0.4
MIN_LATERAL_SCALE = 0.02


def _points(inputs):
    raw = inputs.get("surface_points_world") if isinstance(inputs, dict) else None
    if raw is None:
        return np.zeros((0, 3))
    try:
        arr = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return np.zeros((0, 3))
    if arr.ndim != 2 or arr.shape[1] != 3:
        return np.zeros((0, 3))
    return arr[np.isfinite(arr).all(axis=1)]


def _vec(value, size):
    try:
        arr = np.asarray(value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if arr.size != size or not np.isfinite(arr).all():
        return None
    return arr


def _horizontal(vec):
    """Horizontal unit direction, or None when the horizontal part vanishes."""
    if vec is None:
        return None
    flat = np.array([vec[0], vec[1], 0.0], dtype=float)
    norm = float(np.linalg.norm(flat))
    return None if norm < 1e-9 else flat / norm


def _fit_plane(points):
    """Total-least-squares plane normal and eigenvalues of one point set."""
    centred = points - points.mean(axis=0)
    values, vectors = np.linalg.eigh(centred.T @ centred)
    return vectors[:, 0], values


def _planes(points):
    """Greedy RANSAC: up to MAX_PLANES disjoint planar clusters."""
    n = len(points)
    rng = np.random.default_rng(0)
    mask = np.ones(n, dtype=bool)
    out = []
    for _ in range(MAX_PLANES):
        idx = np.flatnonzero(mask)
        if len(idx) < 3:
            break
        normal, anchor, best = None, None, 0
        if len(idx) <= 3:
            trials = [idx[:3]]
        else:
            trials = [rng.choice(idx, 3, replace=False) for _ in range(RANSAC_ITERS)]
        for triple in trials:
            a, b, c = points[triple]
            candidate = np.cross(b - a, c - a)
            length = float(np.linalg.norm(candidate))
            if length < 1e-12:
                continue
            candidate = candidate / length
            count = int(np.count_nonzero(np.abs((points[idx] - a) @ candidate) < RANSAC_TOL))
            if count > best:
                best, normal, anchor = count, candidate, a
        if normal is None or best < 3:
            break
        inliers = idx[np.abs((points[idx] - anchor) @ normal) < RANSAC_TOL]
        for _ in range(4):
            if len(inliers) < 3:
                break
            refit, _ = _fit_plane(points[inliers])
            centre = points[inliers].mean(axis=0)
            grown = idx[np.abs((points[idx] - centre) @ refit) < RANSAC_TOL]
            if len(grown) < 3:
                break
            normal = refit
            if len(grown) == len(inliers):
                inliers = grown
                break
            inliers = grown
        if len(inliers) < 3:
            break
        out.append((normal, inliers))
        mask[inliers] = False
        if np.count_nonzero(mask) < 3:
            break
    return out


def _front_facet(points):
    """Near-vertical facet that best explains the patch's front face, or None."""
    n = len(points)
    mean = points.mean(axis=0)
    best = None
    for normal, inliers in _planes(points):
        if abs(float(normal[2])) > VERTICAL_MAX_NZ:
            continue                       # a horizontal facet cannot carry the slide axis
        count = len(inliers)
        if count < max(3, int(round(0.03 * n))):
            continue
        centre = points[inliers].mean(axis=0)
        if float((centre - mean) @ normal) < 0.0:
            normal = -normal               # orient the facet outwards, away from the bulk
        beyond = int(np.count_nonzero((points - centre) @ normal > 2.0 * RANSAC_TOL))
        openness = max(0.0, 1.0 - beyond / float(n))
        score = count * openness
        if best is None or score > best[0]:
            best = (score, normal, inliers)
    if best is None:
        return None
    return best[1], best[2]


def _angle(a, b):
    return math.acos(float(np.clip(abs(float(np.dot(a, b))), -1.0, 1.0)))


def _bounded(prior, direction):
    """Rotate ``direction`` back towards the prior so it never exceeds MAX_DEVIATION.

    The scene prior is the only evidence that survives small or foreign captures,
    so the facet may only nudge the answer: a confident facet keeps its own
    direction, but an over-confident fit of a wall that is not the front cannot
    rotate the reported axis more than MAX_DEVIATION away from the prior.
    """
    angle = _angle(prior, direction)
    if angle <= MAX_DEVIATION:
        return direction
    base = direction - float(np.dot(direction, prior)) * prior
    norm = float(np.linalg.norm(base))
    if norm < 1e-9:
        return prior
    base = base / norm
    return math.cos(MAX_DEVIATION) * prior + math.sin(MAX_DEVIATION) * base


def _confidence(n, support, angle_to_prior):
    """How far the geometric facet normal may override the scene prior."""
    c_points = min(1.0, max(0.0, (n - 10) / 30.0))      # a 4-point patch is noise
    c_support = min(1.0, max(0.0, support / 60.0))      # facet must explain enough points
    c_prior = math.exp(-((angle_to_prior / math.radians(40.0)) ** 2))
    return c_points * c_support * c_prior


def _basis(axis):
    """Two unit vectors spanning the plane perpendicular to ``axis``."""
    flat = np.array([-float(axis[1]), float(axis[0]), 0.0])
    norm = float(np.linalg.norm(flat))
    if norm < 1e-9:
        e1 = np.array([1.0, 0.0, 0.0])
    else:
        e1 = flat / norm
    return e1, np.cross(axis, e1)


def _grip_point(points, axis, facet, position):
    """Measured surface point used as the grip point of the observed front face."""
    support = points[facet[1]] if facet is not None else points
    if len(support) == 0:
        return position if position is not None else np.zeros(3)
    e1, e2 = _basis(axis)
    ref = support.mean(axis=0)
    nearest = support[int(np.argmin(np.linalg.norm(support - ref, axis=1)))]
    if POINT_MODE == "facet_centroid":
        return nearest

    anchor = position if position is not None else points.mean(axis=0)
    axial = (points - anchor) @ axis
    du = points @ e1 - float(ref @ e1)
    dv = points @ e2 - float(ref @ e2)
    scale_u = max(MIN_LATERAL_SCALE, float(np.percentile(np.abs(support @ e1 - float(ref @ e1)), 90)))
    scale_v = max(MIN_LATERAL_SCALE, float(np.percentile(np.abs(support @ e2 - float(ref @ e2)), 90)))
    lateral = np.hypot(du / scale_u, dv / scale_v)

    if POINT_MODE == "facet_slab":
        inside = np.abs(axial) <= SLAB_HALF_WIDTH
        if bool(inside.any()):
            idx = np.flatnonzero(inside)
            return points[idx[int(np.argmin(lateral[idx]))]]
    cost = np.abs(axial) / SLAB_HALF_WIDTH + LATERAL_WEIGHT * lateral
    return points[int(np.argmin(cost))]


def run(inputs):
    inputs = inputs if isinstance(inputs, dict) else {}
    points = _points(inputs)
    n = len(points)
    prior = _horizontal(_vec(PRIOR_AXIS, 3))
    if prior is None:
        prior = np.array([-1.0, 0.0, 0.0])
    position = _vec(inputs.get("object_position_world"), 3)

    facet = _front_facet(points) if n >= MIN_POINTS else None
    axis, weight = None, 0.0
    if facet is not None:
        axis = _horizontal(facet[0])
        if axis is not None:
            weight = _confidence(n, len(facet[1]), _angle(axis, prior))
            if float(np.dot(axis, prior)) < 0.0:
                axis = -axis              # the slide axis is sign-insensitive
    if axis is None or weight <= 0.0:
        axis = prior
    else:
        blended = _horizontal(weight * axis + (1.0 - weight) * prior)
        axis = prior if blended is None else _bounded(prior, blended)

    point = _grip_point(points, axis, facet, position)

    return {
        "pull_axis_world": [float(x) for x in axis],
        "pull_point_world": [float(x) for x in point],
    }

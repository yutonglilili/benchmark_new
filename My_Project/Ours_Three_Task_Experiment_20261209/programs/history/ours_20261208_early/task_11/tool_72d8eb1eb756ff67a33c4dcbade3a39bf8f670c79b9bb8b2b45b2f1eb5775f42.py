"""Candidate 03: deterministic RANSAC face consensus plus a radial band scan.

Method
------
1. Validate the recorded world-frame cloud, the object position the same
   recorded get_object_pose call reported and the declared usable opening band.
   Malformed, non-numeric, non-finite or degenerate evidence raises ValueError;
   nothing is invented or zero-filled.
2. Estimate the drawer-front plane by deterministic RANSAC over fixed-seed
   triplets: each hypothesis is a cross-product plane, the winner is the one
   with the largest 6 mm consensus, ties broken by smaller median residual, and
   the final plane is an eigen refit on the consensus set. A consensus that is
   too small falls back to the full-cloud PCA plane, so the tool never depends
   on one lucky triplet.
3. Project the reported detection centre onto the winning plane and describe
   every record by its in-plane radius from that focus and its out-of-plane
   offset. Records are scanned in increasing radius, which is a pair search over
   the recorded front face rather than over the whole scene: each record in the
   band is considered as a pad and the partner is chosen by opening agreement
   with a mid-band target, midpoint proximity to the focus and how symmetric the
   pair sits about the focus (preferring the two pads on opposite sides of it).
4. Re-score the finalists by the amount of recorded material inside the jaw
   corridor between the pads; a pair that closes on a gap loses to one that
   closes on observed material.
5. Emit the two selected records verbatim as pads (material offsets exactly
   zero), the exact pad midpoint as the TCP, the unit pad-to-pad direction as
   the closing axis and the RANSAC plane normal re-orthogonalised against that
   closing axis as the approach direction.

Metres, Lift2 world frame, unoriented unit directions, positive width inside the
declared band: the frozen contract, unchanged.
"""

import numpy as np

_RANSAC_SEED = 20240607
_RANSAC_HYPOTHESES = 48
_INLIER_M = 0.006
_MIN_CONSENSUS = 12
_TARGET_FRACTION = 0.5
_SPAN_FRACTION = 0.10
_RADIAL_ANCHORS = 512
_WIDTH_WEIGHT = 0.5
_REACH_WEIGHT = 1.0
_OFFSET_WEIGHT = 0.8
_SYMMETRY_WEIGHT = 0.02
_CORRIDOR_RADIUS_M = 0.012
_CORRIDOR_MARGIN_M = 0.001
_FINALISTS = 6


def _decode(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be a mapping")
    required = ("points_world_m", "observed_object_center_world_m",
                "min_pinch_width_m", "max_pinch_width_m")
    missing = [key for key in required if key not in inputs]
    if missing:
        raise ValueError("recorded drawer inputs are incomplete: " + ", ".join(missing))
    try:
        points = np.asarray(inputs["points_world_m"], dtype=float)
        centre = np.asarray(inputs["observed_object_center_world_m"], dtype=float).reshape(-1)
        low = float(inputs["min_pinch_width_m"])
        high = float(inputs["max_pinch_width_m"])
    except (TypeError, ValueError) as exc:
        raise ValueError("recorded drawer inputs are not numeric: " + str(exc))
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 8:
        raise ValueError("points_world_m must hold at least 8 rows of [x, y, z]")
    if not np.all(np.isfinite(points)):
        raise ValueError("recorded drawer cloud carries a non-finite coordinate")
    if centre.size != 3 or not np.all(np.isfinite(centre)):
        raise ValueError("observed_object_center_world_m must be three finite values")
    if not (np.isfinite(low) and np.isfinite(high)) or low <= 0.0 or high <= 0.0:
        raise ValueError("the declared pinch-width band must be positive and finite")
    return points, centre, low, high


def _normalised(vector):
    vector = np.asarray(vector, dtype=float)
    length = float(np.linalg.norm(vector))
    if not np.isfinite(length) or length <= 1e-12:
        return None
    return vector / length


def _plane_from(indices_points):
    centroid = indices_points.mean(axis=0)
    centred = indices_points - centroid
    cov = centred.T @ centred / float(len(indices_points))
    values, vectors = np.linalg.eigh(cov)
    if not np.all(np.isfinite(values)) or float(values[2]) <= 1e-12:
        # Zero-extent evidence: keep a deterministic orthonormal frame so the
        # pair search can still report that no recorded pair fits the band
        # instead of aborting on a geometric special case.
        return (centroid, np.array([0.0, 0.0, 1.0]),
                np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0]))
    normal = _normalised(vectors[:, 0])
    major = _normalised(vectors[:, 2])
    if normal is None or major is None:
        raise ValueError("recorded drawer cloud has no usable plane frame")
    major = major - float(major @ normal) * normal
    major = _normalised(major)
    if major is None:
        axis = int(np.argmin(np.abs(normal)))
        basis = np.zeros(3)
        basis[axis] = 1.0
        major = _normalised(basis - float(basis @ normal) * normal)
        if major is None:
            raise ValueError("recorded drawer cloud has no usable in-plane axis")
    minor = _normalised(np.cross(normal, major))
    if minor is None:
        raise ValueError("recorded drawer cloud has no usable in-plane axis")
    return centroid, normal, major, minor


def _ransac_plane(points):
    """Deterministic RANSAC consensus plane with a PCA refit."""
    count = len(points)
    generator = np.random.default_rng(_RANSAC_SEED)
    best = None
    for _ in range(_RANSAC_HYPOTHESES):
        picks = generator.choice(count, size=3, replace=False)
        anchor = points[int(picks[0])]
        first = points[int(picks[1])] - anchor
        second = points[int(picks[2])] - anchor
        normal = _normalised(np.cross(first, second))
        if normal is None:
            continue
        signed = (points - anchor) @ normal
        shift = float(np.median(signed))
        deviation = np.abs(signed - shift)
        consensus = int(np.count_nonzero(deviation <= _INLIER_M))
        if consensus < 3:
            continue
        median = float(np.median(deviation))
        if best is None or consensus > best[0] or (consensus == best[0] and median < best[1]):
            best = (consensus, median, normal, anchor, shift)
    centroid = normal = major = minor = None
    if best is not None and best[0] >= _MIN_CONSENSUS:
        signed = (points - best[3]) @ best[2]
        deviation = np.abs(signed - best[4])
        mask = deviation <= 1.5 * _INLIER_M
        if int(np.count_nonzero(mask)) >= _MIN_CONSENSUS:
            centroid, normal, major, minor = _plane_from(points[mask])
    if normal is None:
        centroid, normal, major, minor = _plane_from(points)
    key = int(np.argmax(np.abs(normal)))
    if normal[key] < 0.0:
        normal = -normal
    return centroid, normal, major, minor


def _target_opening(low, high):
    span = high - low
    inner_low = low + _SPAN_FRACTION * span
    inner_high = high - _SPAN_FRACTION * span
    if inner_low > inner_high:
        inner_low, inner_high = low, high
    return float(min(max(low + _TARGET_FRACTION * span, inner_low), inner_high))


def _corridor_support(points, pad0, pad1):
    axis = pad1 - pad0
    width = float(np.linalg.norm(axis))
    if not np.isfinite(width) or width <= 0.0:
        return 0
    unit = axis / width
    relative = points - 0.5 * (pad0 + pad1)
    axial = relative @ unit
    radial = np.linalg.norm(relative - axial[:, None] * unit, axis=1)
    inside = ((np.abs(axial) <= 0.5 * width - _CORRIDOR_MARGIN_M)
              & (radial <= _CORRIDOR_RADIUS_M))
    return int(np.count_nonzero(inside))


def _perpendicular(seed, closing, spare):
    for vector in (seed, spare, np.array([0.0, 0.0, 1.0]),
                   np.array([0.0, 1.0, 0.0]), np.array([1.0, 0.0, 0.0])):
        vector = np.asarray(vector, dtype=float)
        vector = vector - float(vector @ closing) * closing
        unit = _normalised(vector)
        if unit is not None:
            return unit
    axis = int(np.argmin(np.abs(closing)))
    basis = np.zeros(3)
    basis[axis] = 1.0
    vector = basis - float(basis @ closing) * closing
    return vector / float(np.linalg.norm(vector))


def _scan(points, anchors, normal, centroid, focus, low, high, target):
    """One pass over the anchors, each picking its best in-band partner."""
    finalists = []
    for index in anchors:
        index = int(index)
        delta = points - points[index]
        widths = np.sqrt(np.sum(delta * delta, axis=1))
        usable = (widths >= low) & (widths <= high)
        usable[index] = False
        if not np.any(usable):
            continue
        middles = 0.5 * (points + points[index])
        offset = np.abs((middles - centroid) @ normal)
        reach = np.linalg.norm(middles - focus, axis=1)
        arms = points - focus
        norms = np.linalg.norm(arms, axis=1)
        safe = np.maximum(norms, 1e-12) * max(float(norms[index]), 1e-12)
        symmetry = (arms @ arms[index]) / safe
        rank = np.where(usable,
                        _WIDTH_WEIGHT * np.abs(widths - target)
                        + _REACH_WEIGHT * reach
                        + _OFFSET_WEIGHT * offset
                        - _SYMMETRY_WEIGHT * symmetry,
                        np.inf)
        partner = int(np.argmin(rank))
        if np.isfinite(rank[partner]):
            finalists.append((float(rank[partner]), index, partner))
    if not finalists:
        return None
    finalists.sort(key=lambda row: (row[0], row[1], row[2]))
    best = None
    for rank, first, second in finalists[:_FINALISTS]:
        support = _corridor_support(points, points[first], points[second])
        score = rank - 0.0012 * float(min(support, 8))
        if best is None or score < best[0]:
            best = (score, first, second)
    return best


def run(inputs):
    points, centre, low, high = _decode(inputs)
    if low > high:
        return {"pinch_declared": False,
                "reason": "declared pinch-width band is empty (minimum exceeds maximum)"}
    target = _target_opening(low, high)
    centroid, normal, major, minor = _ransac_plane(points)

    offset_all = (points - centroid) @ normal
    focus = centre - float((centre - centroid) @ normal) * normal
    relative = points - focus
    along = relative @ normal
    radius = np.linalg.norm(relative - along[:, None] * normal, axis=1)
    near = np.nonzero(np.abs(offset_all) <= _INLIER_M)[0]
    if near.size < 4:
        near = np.arange(len(points))
    order = near[np.argsort(radius[near], kind="stable")]

    best = _scan(points, order[:min(order.size, _RADIAL_ANCHORS)],
                 normal, centroid, focus, low, high, target)
    if best is None:
        best = _scan(points, order, normal, centroid, focus, low, high, target)
    if best is None:
        best = _scan(points, np.arange(len(points)),
                     normal, centroid, focus, low, high, target)
    if best is None:
        return {"pinch_declared": False,
                "reason": "no recorded point pair spans an opening inside the declared band"}

    _, first, second = best
    pad0 = np.array(points[first], dtype=float)
    pad1 = np.array(points[second], dtype=float)
    axis = pad1 - pad0
    width = float(np.linalg.norm(axis))
    if not np.isfinite(width) or width <= 0.0 or width < low - 1e-12 or width > high + 1e-12:
        return {"pinch_declared": False,
                "reason": "the selected recorded contact pair is degenerate for the declared band"}
    closing = axis / width
    tcp = 0.5 * (pad0 + pad1)
    approach = _perpendicular(normal, closing, major)

    return {
        "pinch_declared": True,
        "pad_points_world_m": [[float(value) for value in pad0],
                               [float(value) for value in pad1]],
        "tcp_world_m": [float(value) for value in tcp],
        "pinch_width_m": float(width),
        "closing_axis_world": [float(value) for value in closing],
        "approach_axis_world": [float(value) for value in approach],
        "pad_material_offset_m": [0.0, 0.0],
    }

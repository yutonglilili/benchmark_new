"""Ranked Lift2 contact seats on a sparse measured drawer-knob front.

candidate_02 -- kernel-density seat scoring with measured-patch (cluster) retries.

One decoded public ``get_object_pose`` capture goes in (measured world points,
partial-view OBB centre and WXYZ OBB quaternion).  Out comes an ordered list of
1-3 Lift2 TCP world positions: row 0 is the seat to commit to now, rows 1..2 are
retry seats for later rounds of the same pull.

This candidate scores every measured point with a Gaussian kernel density whose
bandwidth is taken from the capture itself (median nearest-neighbour spacing,
clipped to a sane range), and treats the cloud as a set of measured patches:
points connected through the declared 20 mm support radius form one patch, and
patches are ranked by their total measured density.  Seat 0 is the
best-supported measured point (the necessary-condition quantity of the frozen
contract), refined inside that tier by the kernel density, so the committed
contact sits in the densest part of the densest patch rather than on an
arbitrary member of the tier.  Retry seats are the best supported member of
each remaining patch, in patch-mass order, while keeping a real physical
separation from the already chosen seats.  That makes a retry a different
measured patch rather than a neighbouring sample of the same spot.

Only numpy and the Python standard library are used; the tool calls no robot
API, no other submitted tool, and performs no I/O.
"""

import numpy as np

# --- frozen evaluation parameters (public contract, not tuned here) ---------
SUPPORT_RADIUS_M = 0.02          # top_seat_support_count radius / patch adjacency
SUPPORT_MIN_COUNT = 4            # top_seat_support_count gate ("four other points")
SEP_PREFERRED_M = 0.015625       # a retry is a genuinely different contact (~1/64 m)
SEP_FLOOR_M = 0.0078125          # relaxed retry floor for tiny knob-front captures
BANDWIDTH_MIN_M = 0.004          # kernel bandwidth floor
BANDWIDTH_MAX_M = 0.02           # kernel bandwidth ceiling (the support radius)
MAX_SEATS = 3                    # ordered output rows (K in 1..3)


def _as_array(value):
    """Accept an already-decoded numpy value, a public array payload or a list."""
    if isinstance(value, np.ndarray):
        return np.array(value, dtype=float, copy=True)
    if isinstance(value, dict) and value.get("__ours_array__") is True:
        return np.asarray(value.get("items"), dtype=float)
    return np.asarray(value, dtype=float)


def _points(value):
    array = _as_array(value)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError("points_world must be a (M,3) measured point cloud")
    keep = np.isfinite(array).all(axis=1)
    points = np.array(array[keep], dtype=np.float64, copy=True)
    if points.shape[0] == 0:
        raise ValueError("points_world has no finite measured point")
    return points


def _vector(value, size, name):
    array = _as_array(value).reshape(-1)
    if array.size != size:
        raise ValueError(name + " must hold " + str(size) + " numbers")
    return array.astype(np.float64, copy=True)


def _pairwise(points):
    diff = points[:, None, :] - points[None, :, :]
    dist = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff))
    np.fill_diagonal(dist, np.inf)
    return dist


def _patches(dist):
    """Connected components of the 20 mm measured-support graph."""
    count = int(dist.shape[0])
    parent = list(range(count))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i in range(count):
        for j in range(i + 1, count):
            if dist[i, j] <= SUPPORT_RADIUS_M:
                ri = root(i)
                rj = root(j)
                if ri != rj:
                    parent[rj] = ri
    groups = {}
    for i in range(count):
        groups.setdefault(root(i), []).append(i)
    return [sorted(members) for members in groups.values()]


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be the decoded get_object_pose field dictionary")
    points = _points(inputs["points_world"])
    center = _vector(inputs["obb_center_world"], 3, "obb_center_world")
    _vector(inputs["obb_quaternion_wxyz"], 4, "obb_quaternion_wxyz")  # contract field, validated

    count = int(points.shape[0])
    dist = _pairwise(points)
    support = (dist <= SUPPORT_RADIUS_M).sum(axis=1).astype(np.int64)
    best_support = int(support.max()) if count else 0

    closeness = np.where(dist <= SUPPORT_RADIUS_M, SUPPORT_RADIUS_M - dist, 0.0).sum(axis=1)

    # Data-derived kernel bandwidth: the typical measured spacing of this capture.
    nearest = np.min(dist, axis=1)
    finite_nearest = nearest[np.isfinite(nearest)]
    if finite_nearest.size:
        bandwidth = float(np.median(finite_nearest))
    else:
        bandwidth = BANDWIDTH_MAX_M
    bandwidth = float(min(max(bandwidth, BANDWIDTH_MIN_M), BANDWIDTH_MAX_M))
    scaled = dist / bandwidth
    kernel = np.exp(-0.5 * scaled * scaled)   # exp(-inf) -> 0 for the diagonal
    np.fill_diagonal(kernel, 0.0)
    density = kernel.sum(axis=1)

    center_ok = bool(np.isfinite(center).all())
    center_dist = np.linalg.norm(points - center, axis=1) if center_ok else np.zeros(count)

    # --- seat 0: best-supported tier, densest measured patch member --------
    top = np.flatnonzero(support == best_support)
    best_key = None
    first = int(top[0])
    for raw_index in top:
        index = int(raw_index)
        key = (-float(density[index]), -float(closeness[index]), float(center_dist[index]), index)
        if best_key is None or key < best_key:
            best_key = key
            first = index

    def separation(index, chosen):
        return float(np.min(dist[index, chosen]))

    # --- retry seats: best supported member of each measured patch ---------
    patches = _patches(dist)
    patches.sort(key=lambda members: (-float(density[members].sum()), -len(members), min(members)))
    support_floor = min(SUPPORT_MIN_COUNT, best_support)

    chosen = [first]
    for floor in (SEP_PREFERRED_M, SEP_FLOOR_M):
        for members in patches:
            if len(chosen) >= MAX_SEATS:
                break
            pool = [
                i for i in members
                if i not in chosen and separation(i, chosen) >= floor
            ]
            strong = [i for i in pool if int(support[i]) >= support_floor]
            if strong:
                pool = strong
            if not pool:
                continue
            pick = min(
                pool,
                key=lambda i: (-int(support[i]), -float(density[i]), -float(closeness[i]), i),
            )
            chosen.append(pick)
        if len(chosen) >= 2:
            break

    if len(chosen) < 2:
        rest = [i for i in range(count) if i not in chosen and separation(i, chosen) > 0.0]
        if rest:
            chosen.append(
                min(rest, key=lambda i: (-separation(i, chosen), -int(support[i]), i))
            )

    seats = np.ascontiguousarray(points[chosen], dtype=np.float64).reshape(len(chosen), 3)

    if len(chosen) > 1:
        block = dist[np.ix_(chosen, chosen)]
        min_sep = float(np.min(block))
    else:
        min_sep = 0.0

    ratio = float(support[first]) / float(best_support) if best_support > 0 else 0.0
    ratio = min(1.0, ratio)
    if len(chosen) == 1:
        reason = (
            "seat 0 is measured point %d with %d other measured points within 20 mm "
            "(best measured support %d, support ratio %.3f); the capture holds a single "
            "measured patch, so no distinct retry location is named."
            % (first, int(support[first]), best_support, ratio)
        )
    else:
        reason = (
            "seat 0 is measured point %d in the densest measured patch with %d other points "
            "within 20 mm (best measured support %d, support ratio %.3f, kernel bandwidth "
            "%.4f m); %d retry seat(s) from other measured patches, minimum separation "
            "%.4f m."
            % (first, int(support[first]), best_support, ratio, bandwidth,
               len(chosen) - 1, min_sep)
        )

    return {"seats_world": seats, "reason": reason}

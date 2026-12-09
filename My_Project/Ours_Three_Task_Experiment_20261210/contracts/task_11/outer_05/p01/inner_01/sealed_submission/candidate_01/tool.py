"""Ranked Lift2 contact seats on a sparse measured drawer-knob front.

candidate_01 -- hard-support greedy ranking with maximin retry separation.

One decoded public ``get_object_pose`` capture goes in (measured world points,
partial-view OBB centre and WXYZ OBB quaternion).  Out comes an ordered list of
1-3 Lift2 TCP world positions: row 0 is the seat to commit to now, rows 1..2 are
retry seats for later rounds of the same pull.

The decision is made on the measured cloud itself, never on invented geometry:
every returned seat is one of the measured points, so its distance to the
nearest measured surface point is exactly zero.  The first seat is the measured
point carrying the largest number of other measured points inside the declared
20 mm support radius (the necessary-condition quantity of the frozen contract),
with a deterministic tie-break towards the tightest patch and then towards the
measured OBB centre.  Retry seats are picked by greedy farthest-point
(maximin) selection over supported measured points, so the returned rows name
locations that are as far apart as the capture allows instead of repeating the
same contact.

Only numpy and the Python standard library are used; the tool calls no robot
API, no other submitted tool, and performs no I/O.
"""

import numpy as np

# --- frozen evaluation parameters (public contract, not tuned here) ---------
SUPPORT_RADIUS_M = 0.02          # top_seat_support_count radius
SUPPORT_MIN_COUNT = 4            # top_seat_support_count gate ("four other points")
SEP_PREFERRED_M = 0.015625       # a retry is a genuinely different contact (~1/64 m)
SEP_FLOOR_M = 0.0078125          # relaxed retry floor for tiny knob-front captures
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

    # Tightness of the measured patch around each point: larger is a denser patch.
    closeness = np.where(dist <= SUPPORT_RADIUS_M, SUPPORT_RADIUS_M - dist, 0.0).sum(axis=1)
    center_ok = bool(np.isfinite(center).all())
    center_dist = np.linalg.norm(points - center, axis=1) if center_ok else np.zeros(count)

    # --- seat 0: best-supported measured location ---------------------------
    top = np.flatnonzero(support == best_support)
    best_key = None
    first = int(top[0])
    for raw_index in top:
        index = int(raw_index)
        key = (-float(closeness[index]), float(center_dist[index]), index)
        if best_key is None or key < best_key:
            best_key = key
            first = index

    def separation(index, chosen):
        return float(np.min(dist[index, chosen]))

    chosen = [first]
    support_floor = min(SUPPORT_MIN_COUNT, best_support)
    for floor in (SEP_PREFERRED_M, SEP_FLOOR_M):
        pool = [int(i) for i in np.flatnonzero(support >= support_floor)]
        if len(pool) < 2:
            pool = list(range(count))
        while len(chosen) < MAX_SEATS:
            candidates = [i for i in pool if i not in chosen and separation(i, chosen) >= floor]
            if not candidates:
                break
            pick = min(
                candidates,
                key=lambda i: (
                    -separation(i, chosen),
                    -int(support[i]),
                    -float(closeness[i]),
                    float(center_dist[i]),
                    i,
                ),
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
            "(best measured support %d, support ratio %.3f); no second measured location "
            "is distinct from it, so no retry seat is named."
            % (first, int(support[first]), best_support, ratio)
        )
    else:
        reason = (
            "seat 0 is measured point %d with %d other measured points within 20 mm "
            "(best measured support %d, support ratio %.3f); %d retry seat(s) on other "
            "supported measured points, minimum seat separation %.4f m."
            % (first, int(support[first]), best_support, ratio, len(chosen) - 1, min_sep)
        )

    return {"seats_world": seats, "reason": reason}

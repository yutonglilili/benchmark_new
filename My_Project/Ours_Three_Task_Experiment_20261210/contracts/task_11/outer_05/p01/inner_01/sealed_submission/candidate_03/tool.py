"""Ranked Lift2 contact seats on a sparse measured drawer-knob front.

candidate_03 -- OBB tangent-plane occupancy voting with angular retry sectors.

One decoded public ``get_object_pose`` capture goes in (measured world points,
partial-view OBB centre and WXYZ OBB quaternion).  Out comes an ordered list of
1-3 Lift2 TCP world positions: row 0 is the seat to commit to now, rows 1..2 are
retry seats for later rounds of the same pull.

This candidate uses the measured OBB orientation as a coarse voting frame.  The
partial-view OBB quaternion gives three orthonormal axes; the axis closest to
the measured surface normal (the thinnest measured direction) is used as the
front normal and the other two span the front plane.  Measured points are
projected into that plane and voted into 20 mm occupancy cells, so the seat is
chosen from the best-supported measured tier by the occupancy mass of its cell
and only then by the exact measured support and patch tightness.  Retry seats
are drawn one per angular sector around the committed seat, in sector-mass
order, so a retry reaches the front from a different direction rather than
repeating the same contact.  Every returned row is a measured point.

Only numpy and the Python standard library are used; the tool calls no robot
API, no other submitted tool, and performs no I/O.
"""

import numpy as np

# --- frozen evaluation parameters (public contract, not tuned here) ---------
SUPPORT_RADIUS_M = 0.02          # top_seat_support_count radius / occupancy cell size
SUPPORT_MIN_COUNT = 4            # top_seat_support_count gate ("four other points")
SEP_PREFERRED_M = 0.015625       # a retry is a genuinely different contact (~1/64 m)
SEP_FLOOR_M = 0.0078125          # relaxed retry floor for tiny knob-front captures
SECTOR_COUNT = 4                 # angular retry sectors around the committed seat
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


def _rotation_wxyz(quaternion):
    """Rotation whose columns are the measured OBB axes in the world frame."""
    q = np.asarray(quaternion, dtype=float).reshape(-1)
    if q.size != 4:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm <= 1e-12:
        return None
    w, x, y, z = (q / norm).tolist()
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float64,
    )


def _pca_normal(points):
    """Smallest-variance measured direction, or None when the cloud is too small."""
    if points.shape[0] < 3:
        return None
    centered = points - points.mean(axis=0)
    covariance = centered.T @ centered / float(points.shape[0])
    try:
        _, vectors = np.linalg.eigh(covariance)
    except np.linalg.LinAlgError:
        return None
    normal = np.asarray(vectors[:, 0], dtype=float)
    norm = float(np.linalg.norm(normal))
    if not np.isfinite(norm) or norm <= 1e-12:
        return None
    return normal / norm


def _tangent_basis(points, center, quaternion):
    """Two orthonormal in-plane axes of the measured front, best effort."""
    origin = center if bool(np.isfinite(center).all()) else points.mean(axis=0)
    axes = _rotation_wxyz(quaternion)
    normal = _pca_normal(points)
    if axes is None:
        if normal is None:
            return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), origin
        centered = points - origin
        covariance = centered.T @ centered / float(max(points.shape[0], 1))
        try:
            values, vectors = np.linalg.eigh(covariance)
        except np.linalg.LinAlgError:
            return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), origin
        u = np.asarray(vectors[:, int(np.argmax(values))], dtype=float)
        u = u - normal * float(np.dot(u, normal))
        norm = float(np.linalg.norm(u))
        if not np.isfinite(norm) or norm <= 1e-12:
            u = np.array([1.0, 0.0, 0.0])
        else:
            u = u / norm
        v = np.cross(normal, u)
        norm = float(np.linalg.norm(v))
        v = v / norm if np.isfinite(norm) and norm > 1e-12 else np.array([0.0, 1.0, 0.0])
        return u, v, origin
    if normal is not None:
        alignment = [abs(float(np.dot(axes[:, k], normal))) for k in range(3)]
        thin = int(np.argmax(alignment))
    else:
        spreads = [float(np.var((points - origin) @ axes[:, k])) for k in range(3)]
        thin = int(np.argmin(spreads))
    others = [k for k in range(3) if k != thin]
    return axes[:, others[0]], axes[:, others[1]], origin


def run(inputs):
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be the decoded get_object_pose field dictionary")
    points = _points(inputs["points_world"])
    center = _vector(inputs["obb_center_world"], 3, "obb_center_world")
    quaternion = _vector(inputs["obb_quaternion_wxyz"], 4, "obb_quaternion_wxyz")

    count = int(points.shape[0])
    dist = _pairwise(points)
    support = (dist <= SUPPORT_RADIUS_M).sum(axis=1).astype(np.int64)
    best_support = int(support.max()) if count else 0
    closeness = np.where(dist <= SUPPORT_RADIUS_M, SUPPORT_RADIUS_M - dist, 0.0).sum(axis=1)

    # --- coarse occupancy vote in the measured front plane -----------------
    u, v, origin = _tangent_basis(points, center, quaternion)
    basis = np.stack([u, v], axis=1)
    uv = (points - origin) @ basis
    cells = np.floor(uv / SUPPORT_RADIUS_M).astype(np.int64)
    tally = {}
    for row in cells.tolist():
        key = (int(row[0]), int(row[1]))
        tally[key] = tally.get(key, 0) + 1
    cell_count = np.array([tally[(int(a), int(b))] for a, b in cells.tolist()], dtype=np.int64)
    radial_from_origin = np.linalg.norm(uv, axis=1)

    # --- seat 0: best-supported tier, most populated tangent cell ----------
    top = np.flatnonzero(support == best_support)
    best_key = None
    first = int(top[0])
    for raw_index in top:
        index = int(raw_index)
        key = (
            -int(cell_count[index]),
            -float(closeness[index]),
            float(radial_from_origin[index]),
            index,
        )
        if best_key is None or key < best_key:
            best_key = key
            first = index

    def separation(index, chosen):
        return float(np.min(dist[index, chosen]))

    # --- retry seats: one per angular sector, heaviest sector first --------
    relative = uv - uv[first]
    radial = np.linalg.norm(relative, axis=1)
    theta = np.arctan2(relative[:, 1], relative[:, 0])
    raw_sector = np.floor((theta + np.pi) / (np.pi / float(SECTOR_COUNT))).astype(np.int64)
    sector = np.clip(raw_sector, 0, SECTOR_COUNT - 1)
    sector_members = [np.flatnonzero(sector == s) for s in range(SECTOR_COUNT)]
    sector_order = sorted(
        range(SECTOR_COUNT),
        key=lambda s: (
            -float(support[sector_members[s]].sum()),
            -int(sector_members[s].size),
            s,
        ),
    )

    support_floor = min(SUPPORT_MIN_COUNT, best_support)
    chosen = [first]
    for floor in (SEP_PREFERRED_M, SEP_FLOOR_M):
        for s in sector_order:
            if len(chosen) >= MAX_SEATS:
                break
            members = [int(i) for i in sector_members[s] if int(i) not in chosen]
            pool = [i for i in members if separation(i, chosen) >= floor]
            strong = [i for i in pool if int(support[i]) >= support_floor]
            if strong:
                pool = strong
            if not pool:
                continue
            pick = min(
                pool,
                key=lambda i: (
                    -int(support[i]),
                    -int(cell_count[i]),
                    -float(closeness[i]),
                    -float(radial[i]),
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
            "seat 0 is measured point %d in the most populated 20 mm tangent cell with %d "
            "other measured points within 20 mm (best measured support %d, support ratio "
            "%.3f); no other angular sector offers a distinct measured location, so no "
            "retry seat is named."
            % (first, int(support[first]), best_support, ratio)
        )
    else:
        reason = (
            "seat 0 is measured point %d in the most populated 20 mm tangent cell with %d "
            "other measured points within 20 mm (best measured support %d, support ratio "
            "%.3f); %d retry seat(s) from angular sectors around it, minimum separation "
            "%.4f m."
            % (first, int(support[first]), best_support, ratio, len(chosen) - 1, min_sep)
        )

    return {"seats_world": seats, "reason": reason}

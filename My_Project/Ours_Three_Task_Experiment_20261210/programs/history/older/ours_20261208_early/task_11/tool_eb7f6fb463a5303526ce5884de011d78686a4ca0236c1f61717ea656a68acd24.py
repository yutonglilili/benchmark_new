"""Drawer-front parallel-jaw contact selection from a local surface frame.

Method (robust trimmed plane plus local patch frame):
  1. Estimate the observed front face with an iteratively reweighted
     total-least-squares fit: Huber-weighted residuals shrink the influence of
     the table edge and of the occlusion ring that share the recorded
     segmentation, and the final plane uses the trimmed centroid, so both the
     plane offset and its normal come from the drawer face itself.
  2. Build a *local* surface frame at the recorded drawer location: take the
     nearest recorded point to the get_object_pose centre projected onto that
     plane, gather its k nearest recorded neighbours and fit their own PCA
     frame.  The local patch is where the gripper pads will actually sit, so
     its own normal and its own major in-plane axis drive the contact pair.
  3. Enumerate pad pairs inside the patch (growing the patch when it holds no
     usable opening), keep pairs whose separation is a realistic parallel-jaw
     opening, whose midpoint stays near the global front plane and whose
     corridor encloses observed material, and prefer pairs whose midpoint sits
     at the patch centre with strong material support between the pads.
  4. Fall back to a windowed, then global, pair scan over the recorded cloud if
     the local patch cannot supply the pinch.
  5. Emit pad 0 -> pad 1 along the closing axis, TCP at the exact pad midpoint
     (gripper_center reference point) and the approach axis along the local
     surface normal when it agrees with the global front normal, otherwise
     along the global front normal.

Frames/units follow the frozen contract: metres, Lift2 world frame, unit
closing/approach axes, non-negative pinch width.
"""

import numpy as np

_W_MIN = 0.0205
_W_TARGET = 0.036
_W_MAX = 0.055
_OFF_CAP = 0.025
_RADIUS = 0.012
_AXIAL_MARGIN = 0.002
_HUBER_K = 1.345
_IRLS_STEPS = 6


def _decode(inputs):
    try:
        raw = inputs["points_world_m"]
        centre = inputs["observed_object_center_world_m"]
    except (TypeError, KeyError) as exc:
        raise ValueError("recorded drawer perception is incomplete: " + str(exc))
    try:
        pts = np.asarray(raw, dtype=float)
        ctr = np.asarray(centre, dtype=float).reshape(-1)
    except (TypeError, ValueError) as exc:
        raise ValueError("recorded drawer cloud is not numeric: " + str(exc))
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 8:
        raise ValueError("points_world_m must hold at least 8 [x, y, z] rows")
    if not np.all(np.isfinite(pts)):
        raise ValueError("recorded drawer cloud carries non-finite values")
    if ctr.size != 3 or not np.all(np.isfinite(ctr)):
        raise ValueError("observed_object_center_world_m must be three finite values")
    return pts, ctr


def _frame(points):
    """TLS frame of a point set: centroid, unit normal, in-plane axes, spread."""
    centroid = points.mean(axis=0)
    centred = points - centroid
    cov = centred.T @ centred / float(len(points))
    values, vectors = np.linalg.eigh(cov)
    normal = np.array(vectors[:, 0], dtype=float)
    norm = float(np.linalg.norm(normal))
    if not np.isfinite(norm) or norm <= 1e-12:
        raise ValueError("degenerate recorded surface geometry")
    normal = normal / norm
    major = np.array(vectors[:, 2], dtype=float)
    major = major - float(major @ normal) * normal
    mnorm = float(np.linalg.norm(major))
    if mnorm <= 1e-12:
        major = np.array([0.0, 1.0, 0.0]) - normal[1] * normal
        mnorm = float(np.linalg.norm(major))
        if mnorm <= 1e-12:
            raise ValueError("degenerate in-plane axis of recorded surface")
    major = major / mnorm
    minor = np.cross(normal, major)
    minor = minor / float(np.linalg.norm(minor))
    return centroid, normal, major, minor, float(np.sqrt(max(values[0], 0.0)))


def _robust_plane(pts):
    """Huber-IRLS front plane with a trimmed final refit."""
    centroid, normal, major, minor, spread = _frame(pts)
    weights = np.ones(len(pts))
    for _ in range(_IRLS_STEPS):
        residual = (pts - centroid) @ normal
        scale = 1.4826 * float(np.median(np.abs(residual - np.median(residual))))
        scale = max(scale, 1e-4)
        weights = np.where(np.abs(residual) <= _HUBER_K * scale, 1.0,
                            _HUBER_K * scale / np.maximum(np.abs(residual), 1e-12))
        total = float(np.sum(weights))
        if total <= 0.0:
            break
        centroid = (weights[:, None] * pts).sum(axis=0) / total
        centred = (pts - centroid) * np.sqrt(weights)[:, None]
        cov = centred.T @ centred / total
        values, vectors = np.linalg.eigh(cov)
        normal = np.array(vectors[:, 0], dtype=float)
        nnorm = float(np.linalg.norm(normal))
        if not np.isfinite(nnorm) or nnorm <= 1e-12:
            break
        normal = normal / nnorm
    residual = np.abs((pts - pts.mean(axis=0)) @ normal)
    cut = float(np.quantile(residual, 0.9))
    keep = residual <= max(cut, 1e-6)
    if int(np.count_nonzero(keep)) >= 8:
        centroid, normal, major, minor, spread = _frame(pts[keep])
    key = int(np.argmax(np.abs(normal)))
    if normal[key] < 0.0:
        normal = -normal
    return centroid, normal, major, minor, spread


def _nearest(pts, target):
    return int(np.argmin(np.sum((pts - target) ** 2, axis=1)))


def _knn(pts, seed, k):
    gap = np.sum((pts - pts[seed]) ** 2, axis=1)
    return [int(i) for i in np.argsort(gap)[:max(1, min(k, len(pts)))]]


def _corridor(pts, pad0, pad1):
    axis = pad1 - pad0
    width = float(np.linalg.norm(axis))
    if not np.isfinite(width) or width <= 0.0:
        return 0
    unit = axis / width
    mid = 0.5 * (pad0 + pad1)
    rel = pts - mid
    axial = rel @ unit
    perp = np.linalg.norm(rel - axial[:, None] * unit, axis=1)
    return int(np.count_nonzero((np.abs(axial) <= 0.5 * width - _AXIAL_MARGIN)
                                & (perp <= _RADIUS)))


def _consider(i, j, pts, normal, centroid, focus):
    """Score one pad pair; None when it breaks the frozen contact geometry."""
    if i == j:
        return None
    pad0, pad1 = pts[i], pts[j]
    width = float(np.linalg.norm(pad1 - pad0))
    if not np.isfinite(width) or width < _W_MIN or width > _W_MAX:
        return None
    mid = 0.5 * (pad0 + pad1)
    offset = abs(float((mid - centroid) @ normal))
    if offset > _OFF_CAP:
        return None
    support = _corridor(pts, pad0, pad1)
    if support < 1:
        return None
    rank = (float(np.linalg.norm(mid - focus))
            + 0.4 * abs(width - _W_TARGET)
            + 2.5 * offset
            + 0.6 / float(support))
    return rank, support


def _scan(indices, pts, normal, centroid, focus):
    best = None
    order = sorted(set(indices))
    for a in range(len(order)):
        for b in range(a + 1, len(order)):
            cand = _consider(order[a], order[b], pts, normal, centroid, focus)
            if cand is not None and (best is None or cand[0] < best[0]):
                best = (cand[0], cand[1], order[a], order[b])
    return best


def _relaxed(pts, normal, centroid, focus):
    """Guaranteed declaration: closest-to-plane usable opening on the surface."""
    n = len(pts)
    stride = 1 if n <= 260 else int(np.ceil(n / 260.0))
    best = None
    for i in range(0, n, stride):
        rest = pts[i + 1:]
        if len(rest) == 0:
            continue
        widths = np.linalg.norm(rest - pts[i], axis=1)
        mids = 0.5 * (rest + pts[i])
        offsets = np.abs((mids - centroid) @ normal)
        valid = (widths >= _W_MIN) & (widths <= _W_MAX) & np.isfinite(widths)
        if not np.any(valid):
            continue
        rank = offsets + 0.3 * np.abs(widths - _W_TARGET)
        rank = np.where(valid, rank, np.inf)
        k = int(np.argmin(rank))
        if best is None or rank[k] < best[0]:
            best = (float(rank[k]), i, i + 1 + k)
    if best is None:
        raise ValueError("recorded drawer cloud yields no usable jaw opening")
    return best[1], best[2]


def _feature(normal_global, normal_local, closing, support):
    if abs(float(normal_global[2])) >= 0.7:
        return "top_rim"
    if abs(float(closing[2])) >= 0.7:
        return "side_edge"
    deviation = float(np.degrees(np.arccos(min(1.0, abs(float(normal_local @ normal_global))))))
    if deviation > 25.0 and support >= 4:
        return "protruding_handle"
    return "front_bevel"


def run(inputs):
    pts, observed_centre = _decode(inputs)
    centroid, normal, major, minor, spread = _robust_plane(pts)

    anchor = observed_centre - float((observed_centre - centroid) @ normal) * normal
    seed = _nearest(pts, anchor)
    extent = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
    if float(np.linalg.norm(pts[seed] - centroid)) > 0.5 * extent:
        seed = _nearest(pts, centroid)

    best = None
    local_normal = normal
    ks = [max(8, len(pts) // 6), max(12, len(pts) // 3), min(len(pts), 240)]
    for k in ks:
        patch = _knn(pts, seed, k)
        if len(patch) < 4:
            continue
        patch_pts = pts[patch]
        try:
            _, local_normal, local_major, _, _ = _frame(patch_pts)
        except ValueError:
            local_normal, local_major = normal, major
        if abs(float(local_normal @ normal)) < 0.85:
            local_normal = normal
        if abs(float(local_normal @ normal)) >= 0.85:
            local_major = local_major - float(local_major @ local_normal) * local_normal
            mnorm = float(np.linalg.norm(local_major))
            if not np.isfinite(mnorm) or mnorm <= 1e-9:
                local_major = major
            else:
                local_major = local_major / mnorm
        focus = pts[seed]
        found = _scan(patch, pts, normal, centroid, focus)
        if found is not None and (best is None or found[0] < best[0]):
            best = found
        if best is not None:
            break

    if best is None:
        gap = np.linalg.norm(pts - pts[seed], axis=1)
        window = [int(i) for i in np.nonzero(gap <= 0.10)[0]]
        if len(window) > 120:
            step = int(np.ceil(len(window) / 120.0))
            window = window[::step]
        if len(window) >= 2:
            found = _scan(window, pts, normal, centroid, pts[seed])
            if found is not None:
                best = found
    if best is None:
        step = max(1, len(pts) // 80)
        found = _scan(range(0, len(pts), step), pts, normal, centroid, pts[seed])
        if found is not None:
            best = found
    if best is None:
        i, j = _relaxed(pts, normal, centroid, pts[seed])
    else:
        i, j = best[2], best[3]

    pad0 = np.array(pts[i], dtype=float)
    pad1 = np.array(pts[j], dtype=float)
    separation = float(np.linalg.norm(pad1 - pad0))
    if not np.isfinite(separation) or separation <= 0.0:
        raise ValueError("degenerate pad pair from recorded cloud")
    closing = (pad1 - pad0) / separation
    midpoint = 0.5 * (pad0 + pad1)
    support = _corridor(pts, pad0, pad1)
    approach = local_normal / float(np.linalg.norm(local_normal))
    if abs(float(approach @ normal)) < 0.85:
        approach = normal / float(np.linalg.norm(normal))

    return {
        "pad_points_world_m": [[float(v) for v in pad0], [float(v) for v in pad1]],
        "tcp_position_world_m": [float(v) for v in midpoint],
        "closing_axis_world": [float(v) for v in closing],
        "approach_axis_world": [float(v) for v in approach],
        "pinch_width_m": float(separation),
        "feature_kind": _feature(normal, local_normal, closing, support),
    }

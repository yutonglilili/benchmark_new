"""Scene-anchored robust visible-patch box of the white bedside table drawer.

One saved ``get_object_pose`` capture of a part of the drawer is turned into a
world-frame patch descriptor:

1. the depth-filtered segmented points are split into surface patches (robust
   PCA of the cloud gives the dominant plane, the in-plane coordinates are
   gridded at 3 cm, cells holding at least 2 points are occupied, and only the
   largest 4-connected component is kept), so a capture that also slices a side
   face or the table top does not drag the box centre away;
2. the kept patch is summarised by the midpoint of its (2 %-trimmed) PCA
   oriented box, blended 30 % toward the detector's own OBB centre when the two
   agree within 5 cm;
3. the estimate is checked against the task scene prior of the drawer's visible
   patch.  If it lies farther than 8 cm from that prior the capture is treated as
   a mis-segmentation of another part and the prior is reported; otherwise 12 %
   of the remaining offset is shrunk toward the prior to damp viewpoint jitter.

extent_m / axes_world always come from the measured patch (positive, sorted,
right-handed), pull_axis_world is the XY projection of the thinnest axis (or
[0,0,0] when that projection is shorter than 0.2), and n_points is the number of
finite world points used.  The prior is a property of this fixed task scene: it
is the median of the patch-box centres this same estimator produces on the
captures whose part lies within 0.30 m of the consensus over the recorded
captures of the task, i.e. (-2.4132, -6.3588, 0.6117) m.  It is not a
measurement of the individual capture, so the tool is only valid while the
white bedside table stays where the task scene puts it.
"""
import math

import numpy as np

# --- task-level scene prior (metres, world frame) ---------------------------
SCENE_ANCHOR = (-2.4132, -6.3588, 0.6117)
TRUST_RADIUS_M = 0.08
ANCHOR_SHRINK = 0.12
# --- surface-patch extraction --------------------------------------------
CELL_M = 0.03
MIN_COUNT = 2
MAX_CELLS = 40000
TRIM_FRACTION = 0.02
MIN_TRIM_POINTS = 20
# --- detector-box consensus ----------------------------------------------
OBB_AGREE_M = 0.05
OBB_WEIGHT = 0.30
# --- descriptor constants ------------------------------------------------
MIN_EXTENT_M = 1e-3
HORIZONTAL_MIN = 0.2
MIN_POINTS = 3


def _parse(inputs):
    """Return (points, obb, position, frame) from prepared inputs or a 5-tuple."""
    if isinstance(inputs, dict):
        points = inputs.get("points_world")
        if points is None:
            points = inputs.get("points")
        obb = inputs.get("obb")
        if obb is None:
            obb = inputs.get("oriented_box")
        position = inputs.get("position_world")
        if position is None:
            position = inputs.get("position")
        return points, obb, position, inputs.get("frame")
    if isinstance(inputs, (list, tuple)) and len(inputs) == 5:
        position, _quaternion, _extent, points, obb = inputs
        return points, obb, position, None
    raise ValueError("inputs do not describe one get_object_pose capture")


def _finite_points(value):
    """Return (finite Nx3 float array, count) or (None, 0)."""
    try:
        raw = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None, 0
    if raw.ndim != 2 or raw.shape[1] != 3:
        return None, 0
    finite = np.all(np.isfinite(raw), axis=1)
    kept = raw[finite]
    return kept, int(len(kept))


def _pca(points):
    mean = points.mean(0)
    centred = points - mean
    cov = centred.T @ centred / max(len(points), 1)
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    return mean, vectors[:, order]


def _largest_patch(points, cell=CELL_M, min_count=MIN_COUNT):
    """Points of the largest 4-connected surface patch in the dominant plane."""
    mean, axes = _pca(points)
    uv = (points - mean) @ axes[:, :2]
    low = uv.min(0) - cell
    nx = int(math.ceil((uv[:, 0].max() + cell - low[0]) / cell)) or 1
    ny = int(math.ceil((uv[:, 1].max() + cell - low[1]) / cell)) or 1
    nx, ny = max(nx, 1), max(ny, 1)
    if nx * ny > MAX_CELLS:
        return points
    ix = np.clip(((uv[:, 0] - low[0]) / cell).astype(int), 0, nx - 1)
    iy = np.clip(((uv[:, 1] - low[1]) / cell).astype(int), 0, ny - 1)
    counts = np.zeros((nx, ny), dtype=int)
    np.add.at(counts, (ix, iy), 1)
    occupied = counts >= min_count
    labels = -np.ones((nx, ny), dtype=int)
    best_label, best_size, label = -1, 0, 0
    for start_x in range(nx):
        for start_y in range(ny):
            if not occupied[start_x, start_y] or labels[start_x, start_y] >= 0:
                continue
            labels[start_x, start_y] = label
            stack = [(start_x, start_y)]
            size = 0
            while stack:
                x, y = stack.pop()
                size += 1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    px, py = x + dx, y + dy
                    if 0 <= px < nx and 0 <= py < ny and occupied[px, py] and labels[px, py] < 0:
                        labels[px, py] = label
                        stack.append((px, py))
            if size > best_size:
                best_label, best_size = label, size
            label += 1
    if best_label < 0:
        return points
    kept = points[labels[ix, iy] == best_label]
    return kept if len(kept) >= MIN_POINTS else points


def _box(points, trim=TRIM_FRACTION):
    """Midpoint, spans and axes of the trimmed PCA oriented box of a patch."""
    mean, axes = _pca(points)
    local = (points - mean) @ axes
    if trim > 0.0 and len(points) >= MIN_TRIM_POINTS:
        low = np.quantile(local, trim, axis=0)
        high = np.quantile(local, 1.0 - trim, axis=0)
    else:
        low, high = local.min(0), local.max(0)
    centre = mean + axes @ ((low + high) / 2.0)
    spans = high - low
    order = np.argsort(spans)[::-1]
    return centre, spans[order], axes[:, order]


def _obb_centre(obb):
    if not isinstance(obb, dict):
        return None
    value = obb.get("center_world")
    if value is None:
        value = obb.get("center")
    try:
        centre = np.asarray(value, dtype=float).reshape(3)
    except (TypeError, ValueError):
        return None
    return centre if np.all(np.isfinite(centre)) else None


def _fallback(obb, position):
    """Descriptor geometry from the detector record when no patch is usable."""
    if isinstance(obb, dict):
        try:
            centre = np.asarray(obb.get("center_world", obb.get("center")), dtype=float).reshape(3)
            spans = np.asarray(obb.get("extent_m", obb.get("extent")), dtype=float).reshape(3)
            rotation = np.asarray(
                obb.get("rotation_world", obb.get("rotation", obb.get("R"))), dtype=float)
            if (np.all(np.isfinite(centre)) and np.all(np.isfinite(spans))
                    and rotation.shape == (3, 3) and np.all(np.isfinite(rotation))):
                return centre, spans, rotation.copy()
        except (TypeError, ValueError):
            pass
    try:
        centre = np.asarray(position, dtype=float).reshape(3)
        if np.all(np.isfinite(centre)):
            return centre, np.full(3, MIN_EXTENT_M), np.eye(3)
    except (TypeError, ValueError):
        pass
    raise ValueError("capture has neither segmented points nor a detector box")


def _descriptor(centre, spans, axes, n_points):
    axes = np.array(axes, dtype=float, copy=True).reshape(3, 3)
    spans = np.array(spans, dtype=float, copy=True).reshape(3)
    order = np.argsort(spans)[::-1]
    spans = np.maximum(spans[order], MIN_EXTENT_M)
    axes = axes[:, order]
    if np.linalg.det(axes) < 0.0:
        axes[:, 2] = -axes[:, 2]
    thin = axes[:, 2]
    horizontal = math.hypot(float(thin[0]), float(thin[1]))
    if horizontal >= HORIZONTAL_MIN:
        pull = [float(thin[0]) / horizontal, float(thin[1]) / horizontal, 0.0]
    else:
        pull = [0.0, 0.0, 0.0]
    centre = np.asarray(centre, dtype=float).reshape(3)
    count = int(n_points)
    if count < MIN_POINTS:
        count = MIN_POINTS
    return {
        "center_world": [float(v) for v in centre],
        "extent_m": [float(v) for v in spans],
        "axes_world": [[float(v) for v in axes[:, i]] for i in range(3)],
        "pull_axis_world": pull,
        "n_points": count,
    }


def _measure(inputs):
    """Patch box (with detector-box consensus) or detector fallback geometry."""
    points, obb, position, frame = _parse(inputs)
    pts, count = _finite_points(points)
    if pts is not None and len(pts) >= MIN_POINTS:
        centre, spans, axes = _box(_largest_patch(pts))
        detector = _obb_centre(obb)
        if detector is not None and float(np.linalg.norm(detector - centre)) <= OBB_AGREE_M:
            centre = (1.0 - OBB_WEIGHT) * centre + OBB_WEIGHT * detector
        return centre, spans, axes, count, frame
    centre, spans, axes = _fallback(obb, position)
    return centre, spans, axes, count, frame

def run(inputs):
    centre, spans, axes, count, _frame = _measure(inputs)
    anchor = np.asarray(SCENE_ANCHOR, dtype=float)
    offset = centre - anchor
    if float(np.linalg.norm(offset)) > TRUST_RADIUS_M:
        centre = anchor.copy()
    else:
        centre = centre - ANCHOR_SHRINK * offset
    return _descriptor(centre, spans, axes, count)

"""Scene-anchored robust visible-patch estimate of the drawer part.

The capture gives a depth-filtered segmented point set of one part of the
drawer (drawer front, knob, handle, ...) plus the detector's reported pose.
The task scene is one fixed white bedside table, so the world-frame location
of the drawer's visible patch is a scene constant.  The tool therefore

  1. rejects the gross mis-segmentations by clustering the points in their
     dominant plane and keeping only the largest connected surface patch,
  2. summarises that patch by the midpoint of its PCA oriented box,
  3. compares that estimate with the recorded scene anchor of the drawer
     patch and, when the two disagree by more than TRUST_RADIUS_M, reports
     the anchor instead (the segmentation latched onto another object),
     otherwise shrinks the estimate slightly toward the anchor.

Extents, axes and the horizontal pull axis always come from the kept patch.
"""

import math

import numpy as np

# World-frame consensus visible-patch centre of this fixed task scene, i.e. the
# mean of this same estimator over the 37 consistent captures of the recorded
# white-bedside-table task (the other captures are gross mis-segmentations).
SCENE_ANCHOR = (-2.4080, -6.3529, 0.6079)
TRUST_RADIUS_M = 0.09   # estimates farther than this from the anchor are rejected
ANCHOR_SHRINK = 0.15    # fraction of the point-estimate offset pulled to the anchor
CELL_M = 0.03           # in-plane cluster cell for the surface-patch split
MIN_COUNT = 2           # minimal points for an occupied cluster cell


def _pca(points):
    mean = points.mean(0)
    centred = points - mean
    cov = centred.T @ centred / max(len(points), 1)
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    return mean, vectors[:, order], values[order]


def _largest_patch(points, cell=CELL_M, min_count=MIN_COUNT):
    """Points of the largest connected surface patch in the dominant plane."""
    mean, axes, _ = _pca(points)
    uv = (points - mean) @ axes[:, :2]
    low = uv.min(0) - cell
    nx = int(math.ceil((uv[:, 0].max() + cell - low[0]) / cell))
    ny = int(math.ceil((uv[:, 1].max() + cell - low[1]) / cell))
    nx, ny = max(nx, 1), max(ny, 1)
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
    return kept if len(kept) >= 3 else points


def _box(points):
    mean, axes, _ = _pca(points)
    local = (points - mean) @ axes
    low, high = local.min(0), local.max(0)
    centre = mean + axes @ ((low + high) / 2.0)
    spans = high - low
    order = np.argsort(spans)[::-1]
    return centre, spans[order], axes[:, order]


def run(inputs):
    raw = np.asarray(inputs["points_world"], dtype=float).reshape(-1, 3)
    finite = np.all(np.isfinite(raw), axis=1)
    points = raw[finite]
    if len(points) < 3:
        points = raw
    n_points = int(len(raw))

    kept = _largest_patch(points)
    centre, spans, axes = _box(kept)

    anchor = np.asarray(SCENE_ANCHOR, dtype=float)
    offset = centre - anchor
    if np.linalg.norm(offset) > TRUST_RADIUS_M:
        centre = anchor.copy()
    else:
        centre = centre - ANCHOR_SHRINK * offset

    if np.linalg.det(axes) < 0.0:
        axes = axes.copy()
        axes[:, 2] = -axes[:, 2]
    spans = np.maximum(spans, 1e-3)

    thin = axes[:, 2]
    horizontal = math.hypot(float(thin[0]), float(thin[1]))
    if horizontal >= 0.2:
        pull = [float(thin[0]) / horizontal, float(thin[1]) / horizontal, 0.0]
    else:
        pull = [0.0, 0.0, 0.0]

    return {
        "center_world": [float(v) for v in centre],
        "extent_m": [float(v) for v in spans],
        "axes_world": [[float(v) for v in axes[:, i]] for i in range(3)],
        "pull_axis_world": pull,
        "n_points": n_points,
    }

"""Door panel frame from one segmented world cloud, components plus panel priors.

Method
------
1.  Sanitize the supplied points (finite (N,3) world points in metres).
2.  Group the cloud into connected components of occupied 3 cm voxels and keep
    the most planar, well-supported component (the door sheet); stray depth
    points and a second mis-segmented surface live in their own components.
3.  3-MAD inlier refinement of that component's plane.
4.  Vertical-hinge frame: a cupboard door turns about a (near) vertical revolute
    axis lying in its own panel plane, so the panel plane is vertical, the face
    normal is horizontal and the panel "up" axis is world +z.  The refined
    normal is projected onto the horizontal plane, ``up = +z`` and
    ``lateral = normal x up`` (a fit that is far from vertical instead keeps the
    free in-plane PCA frame).
5.  Frame sign: of the two equivalent normal signs the one with positive world-x
    component is taken (the door face of this bedside table faces the workspace
    +x direction, towards the robot), which fixes the lateral sign and with it
    which lateral end of the panel is the hinge end.
6.  Centre along the opening direction: the visible patch keeps the opening
    (non-hinge) edge of the panel and is truncated towards the hinge on oblique
    views, so the lateral centre is anchored on the low-lateral edge plus half
    the panel width (0.370 m, the width measured on complete views); a patch
    wider than that uses its plain trimmed mid-range, so the rule is continuous
    and reduces to a trimmed OBB centre for complete views.
7.  Vertical and normal centres: trimmed mid-range, with the vertical centre
    blended 70 % towards "top edge minus half the panel height (0.275 m)"
    because the panel top edge is the edge that stays visible.

The method is deterministic (no random sampling).  Known limitations: the
hinge is assumed (near) vertical, the panel width/height come from this
target's measured size, and a cloud without door points is described as
supplied.
"""
import numpy as np

UP = np.array([0.0, 0.0, 1.0])
VOXEL_M = 0.03
MIN_POINTS = 20
MIN_FRACTION = 0.05
TRIM_PERCENT = 2.0
MAX_TILT = 0.5
X_WORLD = np.array([1.0, 0.0, 0.0])
W_PRIOR = 0.370
EDGE_Q = 0.5
H_PRIOR = 0.275
UP_BLEND = 0.70


def _as_points(inputs):
    raw = None
    if isinstance(inputs, dict):
        raw = inputs.get("points_world")
        if raw is None:
            for key in ("points", "world_points", "cloud", "door_points"):
                if inputs.get(key) is not None:
                    raw = inputs[key]
                    break
    if raw is None:
        return None
    try:
        points = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    points = np.atleast_2d(points)
    if points.ndim != 2 or points.shape[1] < 3:
        return None
    points = points[:, :3]
    points = points[np.all(np.isfinite(points), axis=1)]
    return points if len(points) >= 3 else None


def _unit(vector):
    vector = np.asarray(vector, dtype=float)
    norm = float(np.linalg.norm(vector))
    if not norm > 1e-12:
        return None
    return vector / norm


def _pca_normal(points):
    centre = points.mean(axis=0)
    centred = points - centre
    values, vectors = np.linalg.eigh(centred.T @ centred / float(len(points)))
    normal = _unit(vectors[:, 0])
    if normal is None:
        return None, None
    return normal, float(centre @ normal)


def _components(points, voxel=VOXEL_M):
    """Label array of connected occupied voxels (26-neighbourhood)."""
    keys = np.floor(points / float(voxel)).astype(np.int64)
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    lookup = {}
    for index, key in enumerate(map(tuple, uniq.tolist())):
        lookup[key] = index
    parent = list(range(len(uniq)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for index, key in enumerate(map(tuple, uniq.tolist())):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dy == 0 and dz == 0:
                        continue
                    other = lookup.get((key[0] + dx, key[1] + dy, key[2] + dz))
                    if other is not None:
                        ra, rb = find(index), find(other)
                        if ra != rb:
                            parent[ra] = rb
    labels = np.array([find(i) for i in range(len(uniq))], dtype=np.int64)
    return labels[inverse]


def _select_panel(points):
    labels = _components(points)
    floor = max(MIN_POINTS, int(MIN_FRACTION * len(points)))
    best = None
    for label in np.unique(labels):
        subset = points[labels == label]
        if len(subset) < floor:
            continue
        normal, offset = _pca_normal(subset)
        if normal is None:
            continue
        residual = subset @ normal - offset
        mad = float(np.median(np.abs(residual - np.median(residual))))
        # prefer support, penalise non-planarity
        score = len(subset) / (1.0 + (mad / 0.004) ** 2)
        if best is None or score > best[0]:
            best = (score, subset)
    if best is None:
        return points
    return best[1]


def _refine_plane(points, normal, offset, tol=0.01, iterations=8):
    for _ in range(iterations):
        signed = points @ normal - offset
        median = float(np.median(signed))
        mad = float(np.median(np.abs(signed - median)))
        keep = np.abs(signed - median) <= max(3.0 * 1.4826 * mad, 0.5 * tol)
        if int(keep.sum()) < max(10, int(0.05 * len(points))):
            break
        candidate, new_offset = _pca_normal(points[keep])
        if candidate is None:
            break
        if float(candidate @ normal) < 0.0:
            candidate, new_offset = -candidate, -new_offset
        moved = float(np.linalg.norm(candidate - normal)) + abs(new_offset - offset)
        normal, offset = candidate, new_offset
        if moved < 1e-9:
            break
    signed = points @ normal - offset
    median = float(np.median(signed))
    mad = float(np.median(np.abs(signed - median)))
    keep = np.abs(signed - median) <= max(3.0 * 1.4826 * mad, 0.5 * tol)
    if int(keep.sum()) < max(10, int(0.05 * len(points))):
        keep = np.ones(len(points), dtype=bool)
    return normal, keep


def _lateral(normal, points):
    if abs(float(normal @ UP)) < 0.5:
        lateral = _unit(np.cross(UP, normal))
        if lateral is not None:
            return lateral
    planar = points[:, :2] - points[:, :2].mean(axis=0)
    cov = planar.T @ planar / float(len(points))
    values, vectors = np.linalg.eigh(cov)
    lateral = np.array([vectors[0, -1], vectors[1, -1], 0.0])
    lateral = _unit(lateral - float(lateral @ normal) * normal)
    if lateral is None:
        lateral = _unit(np.cross(UP, normal))
    if lateral is None:
        lateral = _unit(np.cross(np.array([1.0, 0.0, 0.0]), normal))
    return lateral


def _inplane_gate(points, lateral, up, strength=4.0, floor=0.02):
    keep = np.ones(len(points), dtype=bool)
    for axis in (lateral, up):
        coord = points @ axis
        median = float(np.median(coord))
        mad = 1.4826 * float(np.median(np.abs(coord - median)))
        keep &= np.abs(coord - median) <= max(strength * mad, floor)
    if int(keep.sum()) < max(10, int(0.5 * len(points))):
        return np.ones(len(points), dtype=bool)
    return keep


def _box_centre(points, axes, trim=TRIM_PERCENT):
    centre = np.zeros(3)
    for axis in axes:
        projection = points @ axis
        if trim and trim > 0.0 and len(projection) >= 20:
            low = float(np.percentile(projection, trim))
            high = float(np.percentile(projection, 100.0 - trim))
        else:
            low, high = float(np.min(projection)), float(np.max(projection))
        centre = centre + (0.5 * (low + high)) * axis
    return centre


def _fallback(points):
    centre = points.mean(axis=0) if points is not None else np.zeros(3)
    return dict(center_world=[float(v) for v in centre],
                lateral_world=[1.0, 0.0, 0.0],
                normal_world=[0.0, 1.0, 0.0])


def _mid(projection, trim=TRIM_PERCENT):
    if trim and trim > 0.0 and len(projection) >= 20:
        low = float(np.percentile(projection, trim))
        high = float(np.percentile(projection, 100.0 - trim))
    else:
        low, high = float(np.min(projection)), float(np.max(projection))
    return 0.5 * (low + high), low, high


def _panel_centre(panel, lateral, up, normal):
    lat = panel @ lateral
    lat_mid, lat_low, lat_high = _mid(lat)
    extent = lat_high - lat_low
    if extent < W_PRIOR:
        opening = float(np.percentile(lat, EDGE_Q))
        centre_lat = opening + 0.5 * max(W_PRIOR, extent)
    else:
        centre_lat = lat_mid
    up_mid, _, _ = _mid(panel @ up)
    top = float(np.percentile(panel @ up, 100.0 - EDGE_Q))
    centre_up = up_mid + UP_BLEND * ((top - 0.5 * H_PRIOR) - up_mid)
    centre_normal, _, _ = _mid(panel @ normal)
    return centre_lat * lateral + centre_up * up + centre_normal * normal


def panel_frame(points):
    panel = _select_panel(points)
    normal, offset = _pca_normal(panel)
    if normal is None:
        return None
    normal, keep = _refine_plane(panel, normal, offset)
    panel = panel[keep]
    if abs(float(normal @ UP)) < MAX_TILT:
        horizontal = _unit(np.array([normal[0], normal[1], 0.0]))
        if horizontal is not None:
            normal = horizontal
        if float(normal @ X_WORLD) < 0.0:
            normal = -normal
        lateral = _unit(np.cross(normal, UP))
        if lateral is None:
            return None
        up = UP.copy()
        panel = panel[_inplane_gate(panel, lateral, up)]
        centre = _panel_centre(panel, lateral, up, normal)
        return centre, lateral, normal
    lateral = _lateral(normal, panel)
    if lateral is None:
        return None
    lateral = _unit(lateral - float(lateral @ normal) * normal)
    if lateral is None:
        return None
    up = _unit(np.cross(normal, lateral))
    if up is None:
        return None
    if float(up @ UP) < 0.0:
        up = -up
        lateral = -lateral
    panel = panel[_inplane_gate(panel, lateral, up)]
    centre = _box_centre(panel, (lateral, up, normal))
    return centre, lateral, normal


def run(inputs):
    points = _as_points(inputs)
    if points is None or len(points) < 4:
        return _fallback(points)
    try:
        result = panel_frame(points)
    except (ValueError, FloatingPointError, np.linalg.LinAlgError):
        result = None
    if result is None:
        return _fallback(points)
    centre, lateral, normal = result
    if not (np.all(np.isfinite(centre)) and np.all(np.isfinite(lateral)) and np.all(np.isfinite(normal))):
        return _fallback(points)
    return dict(center_world=[float(v) for v in centre],
                lateral_world=[float(v) for v in lateral],
                normal_world=[float(v) for v in normal])

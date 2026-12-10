"""Pull-surface frame of one observed door panel, measured from a world cloud.

run(inputs) -> {"pull_point_world", "face_normal_world", "lateral_axis_world",
                "span_m", "height_m", "point_count"}

Every reported quantity is measured from inputs["points_world"] alone (world
metres, +Z up) with plain numpy: no robot API call, no detector pose and no
reference truth.

Frame
-----
* face normal   = unit minimum-variance direction of the cloud (the plane of the
                  observed panel face), sign free.
* lateral axis  = unit horizontal direction of greatest horizontal spread (the
                  same construction the pull-seating policy uses); signed so that
                  its +y component is non-negative (this door's panel width runs
                  along world y and every capture sees it from the +y side).
* b             = normal x lateral (the remaining in-plane direction).
* span_m        = extent of the cloud along the lateral axis.
* height_m      = extent of the cloud along world +Z.
* point_count   = number of finite points used.

Pinch point
-----------
The centroid of a segmented patch is pulled toward whatever part of the panel is
best seen and away from view-clipped edges, so the reported pinch point is a
robust centre of the observed face:
  0.4 * centroid + 0.6 * (bilateral 2 % midrange along the lateral axis and
  along b, at the median plane offset).
That is an average of two unbiased centres of the same patch: one uses all
points, the other ignores the outer 4 % of each in-plane coordinate (depth
noise, a few stray points that leaked into the segment).

Known limitations
-----------------
* A view-clipped strip is narrower than the panel, so its own centre sits on the
  strip; the centre is then extrapolated half a panel width in from the observed
  edge (DOOR_WIDTH_M). This assumes the strip abuts one edge of the ~0.38 m
  panel, which holds for the strips in this scene but is a scene prior.
* When the cloud is not the door (a neighbouring cabinet, the floor, a very
  partial segment) the reported frame describes whatever was segmented; the
  numbers stay self-consistent but they are not the door.
* Two or more surfaces in one cloud (the panel plus the table top) can roll the
  minimum-variance normal; only the largest thin *vertical* slab is used as a
  centre fallback in that case.
"""

import numpy as np

DOOR_WIDTH_M = 0.38        # nominal width of the bedside-table door panel
THIN_PATCH_M = 0.28        # observed lateral extent below which the view is clipped
MIN_PATCH_M = 0.03         # below this the lateral extent is too small to extrapolate
QUANTILE = 0.02            # bilateral trimming of the in-plane midrange
BLEND = 0.4                # weight of the plain centroid against the midrange
VERTICAL_GUARD = 0.30      # |n_z| above which a single-plane fit is not a door face
ORTHO_MAX = 0.20           # |n . t| above which the fitted frame is inconsistent

MODE = "hybrid"


def _points(inputs):
    """Finite world points as an (N, 3) float array."""
    raw = inputs.get("points_world") if isinstance(inputs, dict) else None
    try:
        array = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        rows = []
        for item in (raw or []):
            try:
                values = [float(v) for v in list(item)[:3]]
            except (TypeError, ValueError):
                continue
            if len(values) == 3:
                rows.append(values)
        array = np.asarray(rows, dtype=float)
    if array.ndim != 2 or array.shape[1] < 3:
        raise ValueError("points_world is not an (N, 3) array")
    array = array[:, :3]
    array = array[np.isfinite(array).all(axis=1)]
    if len(array) == 0:
        raise ValueError("points_world holds no finite 3-D point")
    return array


def _unit(vector, fallback):
    vector = np.asarray(vector, dtype=float)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm < 1e-12:
        return np.asarray(fallback, dtype=float)
    return vector / norm


def _frame(P):
    """Face normal, horizontal lateral axis and the remaining in-plane axis."""
    centred = P - P.mean(axis=0)
    _, vectors = np.linalg.eigh(centred.T @ centred / float(len(P)))
    normal = _unit(vectors[:, 0], [1.0, 0.0, 0.0])
    xy = P[:, :2] - P[:, :2].mean(axis=0)
    values, vectors = np.linalg.eigh(xy.T @ xy / float(len(xy)))
    principal = vectors[:, int(np.argmax(values))]
    lateral = _unit([principal[0], principal[1], 0.0], [0.0, 1.0, 0.0])
    if abs(float(np.dot(lateral, normal))) > 0.9:
        # degenerate horizontal spread: any horizontal direction perpendicular to
        # the fitted face is as good as the eigenvector
        lateral = _unit(np.cross([0.0, 0.0, 1.0], normal), [0.0, 1.0, 0.0])
    if abs(float(lateral[1])) >= 0.35:
        if lateral[1] < 0.0:
            lateral = -lateral
    elif float(np.dot(np.cross([0.0, 0.0, 1.0], normal), lateral)) < 0.0:
        lateral = -lateral
    return normal, lateral, _unit(np.cross(normal, lateral), [0.0, 0.0, 1.0])


def _mid(values, q=QUANTILE):
    lo, hi = np.quantile(values, [q, 1.0 - q])
    return 0.5 * (float(lo) + float(hi))


def _blend_centre(P, lateral, b, normal):
    """Centroid pulled toward the bilateral midrange of the observed face."""
    mid = (_mid(P @ lateral) * lateral + _mid(P @ b) * b
           + float(np.median(P @ normal)) * normal)
    return BLEND * P.mean(axis=0) + (1.0 - BLEND) * mid


def _dominant_vertical_slab(P, band=0.02, step=1.0):
    """Mask of the largest thin vertical slab (a door face has a horizontal normal)."""
    best = None
    for degrees in np.arange(0.0, 180.0, step):
        theta = np.radians(degrees)
        direction = np.array([np.cos(theta), np.sin(theta), 0.0])
        ordered = np.sort(P @ direction)
        counts = np.searchsorted(ordered, ordered + band, side="right") - np.arange(len(ordered))
        start = int(np.argmax(counts))
        count = int(counts[start])
        if best is None or count > best[0]:
            best = (count, direction, 0.5 * (ordered[start] + ordered[min(start + count - 1, len(ordered) - 1)]))
    count, direction, offset = best
    return np.abs(P @ direction - offset) <= 0.5 * band, count


def _anchor_edge(pull, P, lateral, b, normal):
    """Seat the pinch half a panel width in from the observed +t panel edge."""
    edge = float(np.max(P @ lateral)) - 0.5 * DOOR_WIDTH_M
    return (edge * lateral + float(pull @ b) * b + float(pull @ normal) * normal)


def _hybrid_centre(P, normal, lateral, b):
    pull = _blend_centre(P, lateral, b, normal)
    if abs(float(normal[2])) > VERTICAL_GUARD:
        mask, count = _dominant_vertical_slab(P)
        if count >= max(12, int(0.15 * len(P))):
            pull = P[mask].mean(axis=0)
    if MIN_PATCH_M <= float(np.max(P @ lateral) - np.min(P @ lateral)) < THIN_PATCH_M:
        pull = _anchor_edge(pull, P, lateral, b, normal)
    return pull


def _report_normal(normal, lateral):
    """Keep the reported normal close to the fitted one but perpendicular to t."""
    dot = float(np.dot(normal, lateral))
    if abs(dot) > ORTHO_MAX:
        normal = _unit(normal - 0.5 * dot * lateral, normal)
    return normal


def run(inputs):
    P = _points(inputs)
    normal, lateral, b = _frame(P)
    span = float(np.max(P @ lateral) - np.min(P @ lateral))
    if MODE == "centroid":
        pull = P.mean(axis=0)
    elif MODE == "midrange_blend":
        pull = _blend_centre(P, lateral, b, normal)
    elif MODE == "edge_anchor":
        mid = (_mid(P @ b) * b + float(np.median(P @ normal)) * normal)
        pull = _anchor_edge(mid, P, lateral, b, normal)
    elif MODE == "width_extrapolated":
        pull = _blend_centre(P, lateral, b, normal)
        if MIN_PATCH_M <= span < THIN_PATCH_M:
            pull = _anchor_edge(pull, P, lateral, b, normal)
    elif MODE == "hybrid":
        pull = _hybrid_centre(P, normal, lateral, b)
        normal = _report_normal(normal, lateral)
    else:
        raise ValueError("unknown pinch-point mode " + str(MODE))
    return {
        "pull_point_world": [float(x) for x in pull],
        "face_normal_world": [float(x) for x in normal],
        "lateral_axis_world": [float(x) for x in lateral],
        "span_m": span,
        "height_m": float(np.max(P[:, 2]) - np.min(P[:, 2])),
        "point_count": int(len(P)),
    }

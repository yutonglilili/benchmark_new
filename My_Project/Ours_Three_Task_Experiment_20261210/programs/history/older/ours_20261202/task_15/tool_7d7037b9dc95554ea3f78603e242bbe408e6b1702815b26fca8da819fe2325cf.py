"""Visible-surface summariser for one saved ``get_object_pose`` cloud.

Input (public perception contract, see target.json / contract.json)
------------------------------------------------------------------
``points_world`` : (N, 3) world-frame metres, the segmented depth samples of the
                   queried entity (outlier rows already dropped by the preparer,
                   even-stride subsampled to at most 6000 rows).
``target_entity``: text label of the recorded query ("orange cup", "open
                   cabinet", ...).
``camera_id`` / ``camera_frame`` : recorded selectors of the saved observation
                   (not used numerically, only carried through).
``n_points``     : number of rows of ``points_world``.

Output
------
``center_world`` : [x, y, z] metres, world frame - centre of the *observed*
                   surface (not the unobserved interior).
``extent_m``     : [ex, ey, ez] metres - world-axis span of the observed surface.
``point_count``  : integer number of input rows the estimate used.

Method
------
1. Sanitising: non-finite rows are dropped; exact duplicate returns are not
   merged because the even-stride subsample already de-correlates them, but the
   estimator below is built from order statistics, so repeated returns cannot
   drag it.
2. Detached-blob assembly (small/mid clouds, <= 3000 rows): the cloud is split
   into radius-6 cm connected components.  The largest component is the entity
   body; a second component is re-attached only when it is statistically the
   same surface, i.e. its point density per unit of its two largest AABB axes is
   within a factor two of the body's density *and* its centroid is within
   0.35 m of the body centroid (this is the "same object split by an occluding
   edge" case).  Sparse detached fragments 7 cm away with a very different
   surface density are other objects (a shelf, the worktop, the robot) and are
   discarded.  That is what keeps a cup from being pulled upwards by the shelf
   above it.
3. Contaminated-segmentation fallback: when the whole cloud already spans more
   than 0.7 m along some world axis it cannot be a single table-top entity, so
   the segmentation leaked into the counter/wall/floor.  The estimator then
   keeps the points of the densest 0.40 m cube of the cloud (density is counted
   on a 3-cell grid, so the search is O(N)); that compact high-support region is
   the entity, and the surrounding leaked surfaces are ignored.
4. Centre: PCA-aligned oriented bounding box of the kept samples, taking the
   midpoint of the 0.5 % / 99.5 % projection extremes on each principal axis.
   The clipped extremes make the centre insensitive to a handful of stray
   returns while reproducing the centre of the *visible* patch rather than the
   unobserved interior (a plain centroid is biased towards the most densely
   sampled side, a plain min/max box towards single outliers).
5. Extent: world-axis span (max - min) of the kept samples, scaled by 1.05.
   The recorded surface boxes are world-axis boxes of the visible vertices, and
   a depth cloud sees a subset of those vertices, so the raw span is
   systematically a few percent short.

Known limitations
-----------------
* A single view only sees one side of the entity; the vertical centre of a
  hollow cup is the centre of the visible wall patch, which is close to, but not
  identical with, the object centre.
* The connected-component assembly and the density fallback use metric
  thresholds calibrated on table-top scale entities (5-50 cm).  A much larger
  entity, or several objects of the same density touching each other, can be
  merged or mis-selected.
* If the segmentation contains *no* sample of the queried entity at all, no
  geometric estimator can recover it; the reported centre is then the measured
  (wrong) surface and the caller should treat a large disagreement with its own
  detector as a failure signal.
* The function never raises: unusable input yields a finite zero-ish output with
  ``point_count`` 1 so that the caller can detect the degenerate case.
"""

import numpy as np

# ---- metric calibration constants (object scale, metres) -------------------
LINK_RADIUS_M = 0.06        # surface continuity for the component assembly
ASSEMBLY_MAX_ROWS = 3000    # only cups / small clutter are de-composed
DENSITY_RATIO = (0.5, 2.0)  # same-surface test between components
ASSEMBLY_DISTANCE_M = 0.35  # max centroid separation for re-attaching a blob
CONTAMINATED_SPAN_M = 0.70  # a larger cloud cannot be one table-top entity
WINDOW_M = 0.40             # densest-cube search window for contaminated clouds
WINDOW_FILL = 1.02          # small slack so border points are kept
EXTENT_SCALE = 1.05         # depth clouds see a subset of the surface vertices
TRIM_PERCENT = 0.5          # projection percentile clipped at both ends
MIN_ROWS = 4


def _cloud(value):
    """(N, 3) finite float64 array, or None when the value is not a cloud."""
    if isinstance(value, dict):
        value = value.get("points_world", value.get("points"))
    if value is None:
        return None
    try:
        raw = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if raw.ndim != 2 or raw.shape[1] != 3 or raw.shape[0] == 0:
        return None
    return raw[np.isfinite(raw).all(axis=1)]


def _principal_axes(points):
    centre = points.mean(axis=0)
    centred = points - centre
    covariance = centred.T @ centred / max(len(points), 1)
    try:
        _, vectors = np.linalg.eigh(covariance)
    except np.linalg.LinAlgError:
        return centre, np.eye(3)
    return centre, vectors[:, ::-1]


def _obb_centre(points, percent=TRIM_PERCENT):
    """Midpoint of the clipped projection extremes on the principal axes."""
    centre, axes = _principal_axes(points)
    projection = (points - centre) @ axes
    if percent and len(points) >= 20:
        low = np.percentile(projection, percent, axis=0)
        high = np.percentile(projection, 100.0 - percent, axis=0)
    else:
        low, high = projection.min(axis=0), projection.max(axis=0)
    return centre + axes @ ((low + high) / 2.0)


def _components(points, radius):
    """Integer component label per row, 8/26-connected at ``radius`` metres."""
    count = len(points)
    parent = list(range(count))

    def find(index):
        root = index
        while parent[root] != root:
            parent[root] = parent[parent[root]]
            root = parent[root]
        return root

    cell = max(radius, 1e-6)
    keys = np.floor(points / cell).astype(np.int64)
    buckets = {}
    for index, key in enumerate(map(tuple, keys)):
        buckets.setdefault(key, []).append(index)
    radius2 = radius * radius
    for key, members in buckets.items():
        neighbours = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    other = buckets.get((key[0] + dx, key[1] + dy, key[2] + dz))
                    if other:
                        neighbours.extend(other)
        candidates = np.asarray(neighbours, dtype=np.int64)
        block = points[candidates]
        for index in members:
            delta = block - points[index]
            close = candidates[(delta * delta).sum(axis=1) <= radius2]
            root = find(index)
            for other in close:
                root_other = find(int(other))
                if root_other != root:
                    parent[root_other] = root
    labels = np.asarray([find(i) for i in range(count)], dtype=np.int64)
    _, compact = np.unique(labels, return_inverse=True)
    return compact


def _surface_density(points):
    """Rows per square metre of the two largest world-axis extents."""
    extent = np.sort(points.max(axis=0) - points.min(axis=0))
    return len(points) / max(float(extent[-1] * extent[-2]), 1e-6)


def _assemble(points):
    """Largest component plus components that are statistically the same body."""
    if len(points) < 12 or len(points) > ASSEMBLY_MAX_ROWS:
        return points
    labels = _components(points, LINK_RADIUS_M)
    unique, counts = np.unique(labels, return_counts=True)
    if len(unique) <= 1:
        return points
    main = int(unique[int(np.argmax(counts))])
    body = points[labels == main]
    body_density = _surface_density(body)
    body_centre = body.mean(axis=0)
    keep = labels == main
    for label in unique:
        if int(label) == main:
            continue
        part = points[labels == label]
        ratio = _surface_density(part) / max(body_density, 1e-9)
        if (DENSITY_RATIO[0] <= ratio <= DENSITY_RATIO[1]
                and float(np.linalg.norm(part.mean(axis=0) - body_centre)) <= ASSEMBLY_DISTANCE_M):
            keep |= labels == label
    return points[keep]


def _densest_window(points, window):
    """Rows of the densest ``window``-sized world-axis cube (grid counting)."""
    low = points.min(axis=0)
    cell = max(window / 3.0, 1e-6)
    index = np.floor((points - low) / cell).astype(np.int64)
    shape = tuple(int(v) + 1 for v in index.max(axis=0))
    occupied = np.zeros(shape, dtype=np.float64)
    np.add.at(occupied, (index[:, 0], index[:, 1], index[:, 2]), 1.0)
    total = np.zeros(shape, dtype=np.float64)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                source = occupied[max(0, -dx):shape[0] - max(0, dx),
                                  max(0, -dy):shape[1] - max(0, dy),
                                  max(0, -dz):shape[2] - max(0, dz)]
                total[max(0, dx):shape[0] - max(0, -dx),
                      max(0, dy):shape[1] - max(0, -dy),
                      max(0, dz):shape[2] - max(0, -dz)] += source
    peak = np.unravel_index(int(np.argmax(total)), total.shape)
    centre = low + (np.asarray(peak, dtype=np.float64) + 0.5) * cell
    inside = np.all(np.abs(points - centre) <= window * 0.5 * WINDOW_FILL, axis=1)
    return points[inside] if int(inside.sum()) >= 8 else None


def _summarise(points):
    """(centre, extent, rows_used) for a sanitised cloud."""
    kept = points
    span = points.max(axis=0) - points.min(axis=0)
    if float(span.max()) > CONTAMINATED_SPAN_M:
        subset = _densest_window(points, WINDOW_M)
        if subset is not None:
            kept = subset
    else:
        kept = _assemble(points)
    centre = _obb_centre(kept)
    extent = (kept.max(axis=0) - kept.min(axis=0)) * EXTENT_SCALE
    return centre, np.maximum(extent, 0.0), int(len(kept))


def run(inputs):
    """Estimate the world-frame centre and span of the observed surface."""
    fallback = {"center_world": [0.0, 0.0, 0.0], "extent_m": [0.0, 0.0, 0.0],
                "point_count": 1}
    try:
        data = inputs if isinstance(inputs, dict) else {}
        points = _cloud(data.get("points_world", data.get("points")))
        if points is None or len(points) < MIN_ROWS:
            return fallback
        centre, extent, used = _summarise(points)
        if not np.isfinite(centre).all() or not np.isfinite(extent).all():
            return fallback
        limit = data.get("n_points")
        if isinstance(limit, bool) or not isinstance(limit, (int, float)):
            limit = len(points)
        limit = int(limit) if float(limit) == float(int(limit)) else len(points)
        used = int(min(max(used, 1), max(limit, 1)))
        return {"center_world": [float(v) for v in centre],
                "extent_m": [float(max(v, 0.0)) for v in extent],
                "point_count": used}
    except Exception:
        return fallback

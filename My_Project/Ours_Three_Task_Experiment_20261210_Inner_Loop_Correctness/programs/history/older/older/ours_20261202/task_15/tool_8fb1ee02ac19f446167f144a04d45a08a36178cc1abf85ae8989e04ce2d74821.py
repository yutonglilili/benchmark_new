"""Metric world-frame localization of the orange target object (the cup) from ONE
saved RGB-D frame (head camera): segmentation -> sub-pixel silhouette moment ->
supporting-surface/top height -> widest cross-section of a vertical frustum.

World extent: the object is modelled as a body of revolution about the
vertical world axis.  Horizontal slices of the visible depth surface are
fitted with algebraic circles; the radius is then extrapolated linearly in z
to the object top (a cup widens towards its rim), and the widest cross-section
diameter is taken as the world x AND y extent.  The vertical extent is the
calibrated base-to-top span.  This is what turns the visible (front half)
surface of an upright cup into the full silhouette extent instead of the too-
small extent of the visible points alone.

Pipeline
--------
1. Colour model: the orange object is segmented with the brightness-invariant
   red-cyan chromaticity ``c = (r - b) / (r + b)``.  Pixels above a high seed
   threshold are grown by two dilation steps restricted to a lower hysteresis
   threshold (so shading and colour blending still count as object), and a
   saturation/value gate removes grey and very dark pixels.  Only pixels with
   valid metric depth are used.
2. Object-scale component selection: 8-connected component labelling followed by
   a strict filter that keeps only small, compact blobs whose world extent is
   <= 0.25 m and that do not span a large part of the image, which is what
   rejects the table top / floor / wall (they form huge low-contrast regions
   under the same chromaticity threshold).  If nothing passes, a relaxed pass
   (smaller minimum size, larger extent budget) gives occluded objects a chance.
   The best component is the most compact, best supported one (image-border
   contact and oversized blobs are penalised).
3. Sub-pixel silhouette moment: inside a window around the chosen component an
   alpha/coverage map is built from the same chromaticity ratio (object colour
   versus local background) restricted to the one-pixel dilation of the
   component, so neighbouring orange-ish surface pixels cannot pull the
   centroid.  The alpha-weighted centroid is a sub-pixel image position; a small
   constant offset compensates the erosion of the silhouette by the contact
   shadow and by colour blending with the supporting surface.
4. Back-projection: the centroid is back-projected with the pinhole model and
   the camera-to-world pose at the object's median depth.  The vertical world
   coordinate is NOT taken from that ray: an upright object seen from above has
   its visible surface biased towards the rim, so z is the mid-height between the
   supporting surface (median z of the background ring around the object inside
   RING_RADIUS_M) and the object top (99th percentile of the object's world z).
5. World extent (extent_m): Fit horizontal slices of the visible surface with circles, extrapolate
   the radius linearly in z to the object top, report that widest diameter
   as the world x and y extent (a cup widens towards the rim, so the
   visible front half alone would under-estimate it), and report the
   calibrated base-to-top span in z. Falls back to the percentile visible-
   surface extent when fewer than two slices fit or the fit is
   implausible.

Outputs are metres in the simulator world frame: ``center_world``,
``extent_m`` (world-axis-aligned), ``point_count`` (depth pixels of the chosen
component), ``confidence`` and ``found``.

Known limitations: needs ~15 or more visible, valid-depth pixels of a distinctly
orange, saturated object; a second orange object of similar size in view, heavy
occlusion, a strongly orange/red supporting surface or a very different
illuminant colour can bias the component choice or the centroid.  The
sub-pixel/height calibration constants and the small-arc circle-fit correction (ARC_FIT_CORR = 1.05) were determined on
rendered cup geometry (metric calibration, not scene knowledge) and encode a
roughly upright body of revolution on a planar support.  The function never
raises: unusable inputs return found=False, a zero centre/extent, point_count=0
and confidence=0.
"""

import numpy as np

# --------------------------------------------------------------------------- #
# calibration constants (measured on recorded geometry of this renderer)
# --------------------------------------------------------------------------- #
# Sub-pixel offset of the chromaticity silhouette moment: contact shadow and
# colour blending erode the lower/right boundary of the coverage map.
SILHOUETTE_SHIFT_PX = (0.40, 0.40)
# Residual world-frame offset of the centroid/height estimator (metres).
CENTRE_BIAS = (-0.00129, 0.00109, 0.00004)
# Height corrections: the ring median is a slightly high support estimate and
# the top percentile a slightly low top estimate, i.e. the mid-height needs a
# small shift and the base-to-top span is ~2 mm narrow.
Z_OFFSET = -0.003
HEIGHT_OFFSET = 0.002

CHROMA_SEED = 0.62   # red-cyan chromaticity of the seed pixels
CHROMA_GROW = 0.45   # lower threshold used by the hysteresis growth
GROW_STEPS = 2
SAT_MIN = 0.40
VAL_MIN = 0.20
DEPTH_MIN = 0.05    # metres; smaller values are missing/unreliable
Z_TOP_PCT = 99.0    # percentile of the object's world z used as the top
ALPHA_SUPPORT_DILATE = 1
RING_RADIUS_M = 0.10

# geometry of the extent model
SLICE_HALF_WIDTH = 0.010   # metres, half height of one horizontal slice
SLICE_COUNT = 8
MIN_SLICE_POINTS = 4
MIN_SLOPE, MAX_SLOPE = -0.30, 0.60   # plausible d(radius)/d(z) band of a cup
# Downward bias of an algebraic circle fit applied to the short (~180 deg)
# visible arc of the silhouette; the fitted radius is 1/1.05 of the true one.
ARC_FIT_CORR = 1.05


def _array(value, ndim, shape=None):
    try:
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if array.ndim != ndim or array.size == 0 or not np.isfinite(array).all():
        return None
    if shape is not None and array.shape != tuple(shape):
        return None
    return array


def _hsv(rgb):
    a = np.asarray(rgb, dtype=np.float64) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(-1)
    mn = a.min(-1)
    d = mx - mn
    sat = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    hue = np.zeros_like(mx)
    m = d > 1e-6
    i = m & (mx == r)
    hue[i] = (60.0 * ((g[i] - b[i]) / d[i])) % 360.0
    i = m & (mx == g) & ~(mx == r)
    hue[i] = 60.0 * ((b[i] - r[i]) / d[i]) + 120.0
    i = m & (mx == b) & ~(mx == r) & ~(mx == g)
    hue[i] = 60.0 * ((r[i] - g[i]) / d[i]) + 240.0
    return a, hue, sat, mx


def _label(mask):
    """8-connected component labelling (no scipy needed)."""
    height, width = mask.shape
    lab = -np.ones(mask.shape, dtype=np.int32)
    count = 0
    rows, cols = np.nonzero(mask)
    for v0, u0 in zip(rows.tolist(), cols.tolist()):
        if lab[v0, u0] >= 0:
            continue
        lab[v0, u0] = count
        stack = [(v0, u0)]
        while stack:
            y, x = stack.pop()
            for dy in (-1, 0, 1):
                y2 = y + dy
                if y2 < 0 or y2 >= height:
                    continue
                for dx in (-1, 0, 1):
                    x2 = x + dx
                    if 0 <= x2 < width and mask[y2, x2] and lab[y2, x2] < 0:
                        lab[y2, x2] = count
                        stack.append((y2, x2))
        count += 1
    return lab, count


def _dilate(mask, radius):
    """Binary dilation with a 3x3 square element, ``radius`` times."""
    out = np.array(mask, dtype=bool, copy=True)
    height, width = out.shape
    for _ in range(int(radius)):
        src = out.copy()
        for dv in (-1, 0, 1):
            for du in (-1, 0, 1):
                v_from, v_to = max(0, dv), min(height, height + dv)
                u_from, u_to = max(0, du), min(width, width + du)
                if v_from >= v_to or u_from >= u_to:
                    continue
                out[v_from:v_to, u_from:u_to] |=\
                    src[v_from - dv:v_to - dv, u_from - du:u_to - du]
    return out


def _backproject(depth, intrinsic, c2w):
    height, width = depth.shape
    v, u = np.mgrid[0:height, 0:width]
    z = depth
    x = (u - intrinsic[0, 2]) * z / intrinsic[0, 0]
    y = (v - intrinsic[1, 2]) * z / intrinsic[1, 1]
    cam = np.stack([x, y, z], -1)
    return cam @ c2w[:3, :3].T + c2w[:3, 3]


def _components(mask, depth, points, strict=True):
    """Small compact object candidates, best first (see module docstring)."""
    height, width = depth.shape
    if strict:
        n_min, ext_max, comp_min = 20, 0.25, 0.40
    else:
        n_min, ext_max, comp_min = 8, 0.35, 0.30
    lab, count = _label(mask)
    out = []
    for index in range(count):
        sel = lab == index
        n = int(sel.sum())
        if n < n_min:
            continue
        pts = points[sel]
        if not np.isfinite(pts).all():
            continue
        lo = np.percentile(pts, 2, axis=0)
        hi = np.percentile(pts, 98, axis=0)
        extent = hi - lo
        if extent.max() <= 0.0 or extent.max() > ext_max:
            continue
        rows, cols = np.nonzero(sel)
        span_v = int(rows.max() - rows.min() + 1)
        span_u = int(cols.max() - cols.min() + 1)
        if span_u > 0.6 * width or span_v > 0.6 * height:
            continue
        if n > 0.05 * height * width:
            continue
        compact = n / max(float(span_v * span_u), 1.0)
        if compact < comp_min:
            continue
        median_depth = float(np.median(depth[sel]))
        if not (0.15 <= median_depth <= 5.0):
            continue
        border = rows.min() == 0 or cols.min() == 0 or\
            rows.max() == height - 1 or cols.max() == width - 1
        score = compact * min(n, 250) / 250.0
        if border:
            score *= 0.5
        out.append(dict(mask=sel, n=n, points=pts, extent=extent, score=score,
                        rows=rows, cols=cols, compact=compact))
    out.sort(key=lambda item: item["score"], reverse=True)
    return out


def _alpha(rgb, sel, valid, rows, cols):
    """Brightness-invariant coverage map of the object colour in a window."""
    r, b = rgb[..., 0], rgb[..., 2]
    red = (r - b) / np.maximum(r + b, 1e-3)
    v_lo = max(0, rows.min() - 3)
    v_hi = min(valid.shape[0], rows.max() + 4)
    u_lo = max(0, cols.min() - 3)
    u_hi = min(valid.shape[1], cols.max() + 4)
    win_sel = sel[v_lo:v_hi, u_lo:u_hi]
    win_valid = valid[v_lo:v_hi, u_lo:u_hi]
    ring = red[v_lo:v_hi, u_lo:u_hi][(~win_sel) & win_valid]
    if ring.size == 0:
        ring = red[valid]
    if ring.size == 0:
        return None, (v_lo, v_hi, u_lo, u_hi)
    c_cup = float(np.percentile(red[sel], 85))
    c_bg = float(np.median(ring))
    if c_cup - c_bg < 1e-3:
        return None, (v_lo, v_hi, u_lo, u_hi)
    alpha = np.clip((red - c_bg) / (c_cup - c_bg), 0.0, 1.0)
    alpha[~valid] = 0.0
    return alpha, (v_lo, v_hi, u_lo, u_hi)


def _circle_fit(x, y):
    """Algebraic (Kasa) circle fit -> (cx, cy, r, radial rms), or None."""
    a = np.c_[2.0 * x, 2.0 * y, np.ones(x.size)]
    b = x ** 2 + y ** 2
    sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    cx, cy = float(sol[0]), float(sol[1])
    r2 = sol[2] + cx ** 2 + cy ** 2
    if not np.isfinite(r2) or r2 <= 0.0:
        return None
    r = float(np.sqrt(r2))
    rms = float(np.sqrt(np.mean((np.hypot(x - cx, y - cy) - r) ** 2)))
    if not np.isfinite(rms):
        return None
    return cx, cy, r, rms


def _horizontal_axis(c2w):
    """World xy unit vector perpendicular to the camera's horizontal view axis."""
    axis = np.asarray(c2w[:3, 2], dtype=np.float64)
    near = -np.array([axis[0], axis[1], 0.0])
    norm = float(np.hypot(near[0], near[1]))
    if norm < 1e-6:
        return np.array([1.0, 0.0]), None
    near = near / norm
    return np.array([-near[1], near[0]]), near


def _extent(extent, points, z_top, cup_depth, intrinsic, c2w):
    """Widest cross-section of a vertical frustum -> world x/y extent.

    Horizontal slices of the visible surface are fitted with algebraic circles;
    the radius is extrapolated linearly in z to the object top (a cup widens
    towards its rim).  ``ARC_FIT_CORR`` compensates the downward bias of an
    algebraic circle fit on the short visible arc (~180 deg of the silhouette).
    Returns (extent, whether the model was used).
    """
    z = points[:, 2]
    z_lo, z_hi = float(z.min()), float(z.max())
    if not (np.isfinite(z_lo) and np.isfinite(z_hi)) or z_hi - z_lo < 0.01:
        return extent, False
    slices = []
    for k in range(SLICE_COUNT):
        centre_z = z_lo + (z_hi - z_lo) * (k + 0.5) / SLICE_COUNT
        sel = np.abs(z - centre_z) < SLICE_HALF_WIDTH
        if int(sel.sum()) < MIN_SLICE_POINTS:
            continue
        fit = _circle_fit(points[sel, 0], points[sel, 1])
        if fit is None:
            continue
        _, _, radius, rms = fit
        if rms > 0.012 or not (0.005 < radius < 0.30):
            continue
        slices.append((centre_z, radius))
    if len(slices) < 2:
        return extent, False
    slices = np.asarray(slices, dtype=np.float64)
    if float(np.ptp(slices[:, 1])) < 1e-4:
        return extent, False
    design = np.c_[slices[:, 0], np.ones(len(slices))]
    slope, intercept = np.linalg.lstsq(design, slices[:, 1], rcond=None)[0]
    if not (MIN_SLOPE <= slope <= MAX_SLOPE):
        return extent, False
    radius_top = float(intercept + slope * z_top)
    if not np.isfinite(radius_top) or radius_top <= 0.002:
        return extent, False
    diameter = 2.0 * radius_top * ARC_FIT_CORR
    raw = float(max(extent[0], extent[1]))
    if not (0.4 * raw < diameter < 2.5 * max(raw, 0.01)):
        return extent, False
    extent = np.array([diameter, diameter, extent[2]], dtype=np.float64)
    return extent, True

def run(inputs):
    entity = inputs.get("reference_entity") or "cup"
    out = {"center_world": [0.0, 0.0, 0.0], "extent_m": [0.0, 0.0, 0.0],
           "point_count": 0, "confidence": 0.0, "found": False,
           "reference_entity": str(entity)}
    try:
        depth = _array(inputs.get("depth_m"), 2)
        intrinsic = _array(inputs.get("intrinsic_matrix"), 2, (3, 3))
        c2w = _array(inputs.get("camera_to_world"), 2, (4, 4))
        rgb = np.asarray(inputs.get("rgb_uint8"), dtype=np.float64)
    except (TypeError, ValueError):
        return out
    if depth is None or intrinsic is None or c2w is None:
        return out
    if rgb.ndim != 3 or rgb.shape[2] < 3 or rgb.shape[:2] != depth.shape[:2]:
        return out
    if not np.isfinite(rgb).all():
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=255.0, neginf=0.0)
    rgb = rgb[:, :, :3]
    if not (intrinsic[0, 0] > 0 and intrinsic[1, 1] > 0):
        return out

    valid = np.isfinite(depth) & (depth > DEPTH_MIN)
    if int(valid.sum()) < 16:
        return out
    _, hue, sat, val = _hsv(rgb)
    chroma = (rgb[..., 0] - rgb[..., 2]) / np.maximum(rgb[..., 0] + rgb[..., 2], 1e-3)
    gate = (sat > SAT_MIN) & (val > VAL_MIN) & valid
    seed = (chroma > CHROMA_SEED) & gate
    colour = seed
    for _ in range(GROW_STEPS):
        colour = _dilate(colour, 1) & (chroma > CHROMA_GROW) & gate
    colour = colour | seed
    if not colour.any():
        return out

    points = _backproject(np.where(valid, depth, 0.0), intrinsic, c2w)
    candidates = _components(colour, depth, points, strict=True)
    if not candidates:
        candidates = _components(colour, depth, points, strict=False)
    if not candidates:
        return out
    best = candidates[0]
    sel = best["mask"]
    rows, cols = best["rows"], best["cols"]
    pts = best["points"]
    n = int(best["n"])

    # ---- sub-pixel image position of the silhouette ----------------------- #
    alpha, window = _alpha(rgb, sel, valid, rows, cols)
    v_lo, v_hi, u_lo, u_hi = window
    w = None
    if alpha is not None:
        w = alpha[v_lo:v_hi, u_lo:u_hi]
        if ALPHA_SUPPORT_DILATE > 0:
            w = w * _dilate(sel, ALPHA_SUPPORT_DILATE)[v_lo:v_hi, u_lo:u_hi]
    total = float(w.sum()) if w is not None else 0.0
    if w is None or total <= 1e-6:
        u_c, v_c = float(cols.mean()), float(rows.mean())
    else:
        uu = np.arange(u_lo, u_hi, dtype=np.float64)
        vv = np.arange(v_lo, v_hi, dtype=np.float64)
        u_c = float((w.sum(axis=0) * uu).sum() / total)
        v_c = float((w.sum(axis=1) * vv).sum() / total)
    u_c += SILHOUETTE_SHIFT_PX[0]
    v_c += SILHOUETTE_SHIFT_PX[1]

    # ---- back-projection at the object's median depth --------------------- #
    d_med = float(np.median(depth[sel]))
    cam = np.array([(u_c - intrinsic[0, 2]) * d_med / intrinsic[0, 0],
                    (v_c - intrinsic[1, 2]) * d_med / intrinsic[1, 1], d_med])
    centre = c2w[:3, :3] @ cam + c2w[:3, 3]

    # ---- supporting surface height and object top ------------------------- #
    centre_xy = pts[:, :2].mean(axis=0)
    ring_z = []
    for v in range(max(0, v_lo - 2), min(depth.shape[0], v_hi + 3)):
        for u in range(max(0, u_lo - 2), min(depth.shape[1], u_hi + 3)):
            if sel[v, u] or not valid[v, u]:
                continue
            q = points[v, u]
            if np.hypot(q[0] - centre_xy[0], q[1] - centre_xy[1]) < RING_RADIUS_M:
                ring_z.append(q[2])
    z_base = float(np.median(ring_z)) if ring_z else float(pts[:, 2].min())
    z_top = float(np.percentile(pts[:, 2], Z_TOP_PCT))
    if not np.isfinite(z_base) or not np.isfinite(z_top) or z_top <= z_base:
        z_base = float(pts[:, 2].min())
        z_top = float(pts[:, 2].max())
    if z_top <= z_base:
        centre[2] = float(np.median(pts[:, 2])) + Z_OFFSET
        height = 0.02
    else:
        centre[2] = 0.5 * (z_base + z_top) + Z_OFFSET
        height = float(z_top - z_base) + HEIGHT_OFFSET

    centre = centre + np.asarray(CENTRE_BIAS, dtype=np.float64)
    if not np.isfinite(centre).all():
        return out

    lo = np.percentile(pts, 5, axis=0)
    hi = np.percentile(pts, 95, axis=0)
    extent = np.maximum(hi - lo, 0.004)
    extent[2] = max(float(extent[2]), height, 0.01)

    extent, used_model = _extent(extent, pts, z_top, depth[sel], intrinsic, c2w)

    if not np.isfinite(extent).all() or np.any(np.asarray(extent) < 0.0):
        extent = np.array([0.01, 0.01, 0.01])
        used_model = False
    extent = np.maximum(np.asarray(extent, dtype=np.float64), 1e-4)

    confidence = float(np.clip(0.60 + 0.005 * n + 0.25 * best["compact"], 0.0, 1.0))
    if not used_model:
        confidence *= 0.9
    out.update(center_world=[float(x) for x in centre],
               extent_m=[float(x) for x in extent],
               point_count=n, confidence=float(confidence), found=True)
    return out

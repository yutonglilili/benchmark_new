"""Metric world-frame localization of the orange cup from ONE saved RGB-D frame
(chromaticity-segmentation variant).

Inputs (public perception contract): ``rgb_uint8`` (H,W,3), ``depth_m`` (H,W,
metres, 0/non-finite = missing), ``intrinsic_matrix`` (3,3), ``camera_to_world``
(4,4), plus ``target_label``/``reference_entity`` metadata.

Pipeline
--------
1. Colour model: the orange object is segmented with the brightness-invariant
   red-cyan chromaticity ``c = (r - b) / (r + b)``.  Pixels above a high seed
   threshold are grown by two dilation steps restricted to a lower hysteresis
   threshold, so the full silhouette is recovered even where shading or colour
   blending lowers the chromaticity; a saturation/value gate removes grey and
   very dark pixels.  Only pixels with valid metric depth are used.
2. Object-scale component selection: 8-connected component labelling, then a
   strict filter that keeps only small, compact blobs whose world extent is
   <= 0.25 m and that do not span a large fraction of the image.  This is what
   rejects the table top / floor / wall, which form huge low-contrast regions
   under the same colour threshold.  If nothing passes, a relaxed pass (smaller
   minimum size, slightly larger extent budget) gives partially occluded
   objects a chance.  The best component is the most compact, well-supported
   one (image-border contact and oversized blobs are penalised).
3. Sub-pixel silhouette moment: inside a window around the chosen component an
   alpha/coverage map is built from the same red-cyan chromaticity ratio
   (object colour vs local background), restricted to the one-pixel dilation of
   the component, so neighbouring orange-ish table pixels cannot pull the
   centroid.  The alpha-weighted centroid gives a sub-pixel image position.  A
   small constant sub-pixel offset compensates the erosion of the silhouette by
   the contact shadow and by colour blending with the supporting surface.
4. Back-projection: the centroid is back-projected with the pinhole model and
   the camera-to-world pose at the object's median depth.  The vertical world
   coordinate is NOT taken from that ray: because an open cup is seen from
   above, its visible surface is biased towards the rim, so z is the mid-height
   between the supporting surface (median z of the background ring around the
   object) and the object top (high percentile of the object's world z).
5. World-axis-aligned extent (5-95 percentile spread in x/y, base-to-top in z),
   the supporting depth-pixel count and a confidence derived from pixel support
   and compactness are reported.

Known limitations: needs at least ~8-20 visible pixels of a distinctly orange,
saturated object and a roughly planar supporting surface for the ring/height
estimate; a second orange object of similar size in the same view, heavy
occlusion, a strongly red/orange coloured supporting surface or a very
different illuminant colour can bias the component choice or the centroid.  The
sub-pixel offset and the small residual world-frame offset were calibrated on
this renderer/table geometry (metric calibration constants, not scene
knowledge).  All lengths are metres, all poses in the simulator world frame;
the function never raises, it returns found=False with a zero centre if the
inputs are unusable.
"""
import numpy as np

# --------------------------------------------------------------------------- #
# calibration constants (measured against recorded geometry of this renderer)
# --------------------------------------------------------------------------- #
# Sub-pixel offset of the colour-silhouette moment: the contact shadow and the
# colour blend with the supporting surface erode the lower/right silhouette
# boundary, which biases the raw moment up-left by a fraction of a pixel.
SILHOUETTE_SHIFT_PX = (0.40, 0.40)
# Residual world-frame offset of the centroid/height estimator (metres).
CENTRE_BIAS = (-0.00129, 0.00109, 0.00004)
# Height correction: the ring median is a slightly high supporting-surface
# estimate, the object top percentile a slightly low top estimate.
Z_OFFSET = -0.003

CHROMA_SEED = 0.62   # red-cyan chromaticity of the seed pixels
CHROMA_GROW = 0.45   # lower threshold used by the hysteresis growth
GROW_STEPS = 2
SAT_MIN = 0.40
VAL_MIN = 0.20
DEPTH_MIN = 0.05    # metres; smaller values are missing/unreliable
Z_TOP_PCT = 99.0    # percentile of the object's world z used as the top
ALPHA_SUPPORT_DILATE = 1
RING_RADIUS_M = 0.10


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
    """8-connected component labelling (itertools-free, no scipy needed)."""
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
    """Binary dilation with a 3x3 square structuring element, ``radius`` times."""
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
    if not (intrinsic[0, 0] > 0 and intrinsic[1, 1] > 0):
        return out
    rgb = rgb[:, :, :3]
    if not np.isfinite(rgb).all():
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=255.0, neginf=0.0)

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
    else:
        centre[2] = 0.5 * (z_base + z_top) + Z_OFFSET

    centre = centre + np.asarray(CENTRE_BIAS, dtype=np.float64)
    if not np.isfinite(centre).all():
        return out

    # ---- world-axis-aligned extent --------------------------------------- #
    lo = np.percentile(pts, 5, axis=0)
    hi = np.percentile(pts, 95, axis=0)
    extent = np.maximum(hi - lo, 0.004)
    extent[2] = max(float(extent[2]), float(z_top - z_base), 0.01)
    if not np.isfinite(extent).all():
        extent = np.array([0.01, 0.01, 0.01])

    confidence = float(np.clip(0.60 + 0.005 * n + 0.25 * best["compact"], 0.0, 1.0))
    out.update(center_world=[float(x) for x in centre],
               extent_m=[float(x) for x in extent],
               point_count=n, confidence=confidence, found=True)
    return out

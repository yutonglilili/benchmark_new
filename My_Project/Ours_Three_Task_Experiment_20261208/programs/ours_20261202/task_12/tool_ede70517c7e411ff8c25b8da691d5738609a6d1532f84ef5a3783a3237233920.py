"""Door face frame from one saved door capture (panel-prior completion, end-evidence edge side)."""

import numpy as np

UP = np.array([0.0, 0.0, 1.0])

# --- asset priors (bedside-table door panel, calibrated on prepared captures) ---
PANEL_WIDTH_M = 0.3795          # full panel width; half width anchors the completion
HALF_WIDTH_M = 0.5 * PANEL_WIDTH_M
CUT_RATIO = 0.8          # a visible width below this fraction of the panel is a sliver
FORCE_SIDE = None        # width-completion side override: None | 'lo' | 'hi'
USE_END_EVIDENCE = True   # decide the free-edge side from end-band thickness noise
USE_HANDLE_MASK = True     # drop a protruding knob blob before end-band statistics
BAND_FRAC = 0.06                # end band = max(BAND_MIN, BAND_FRAC * visible width)
BAND_MIN = 0.012
MAD_TIE = 0.0003                # MAD difference below this counts as a tie
SPREAD_TIE = 0.0010             # 95-5 spread difference below this counts as a tie
USE_TOP_ANCHOR = True       # narrow slivers: anchor height on the visible top edge
TOP_ANCHOR_M = 0.160            # visible top edge sits this far above the panel centre
NARROW_WIDTH_M = 0.25           # width below which the height is top-edge anchored
UP_OFFSET_M = 0.015             # small upward bias correction of the trimmed midrange
UP_OFFSET_WIDE_M = 0.026    # same correction for wide (non top-anchored) clouds
NORMAL_OFFSET_M = -0.005   # small correction along the panel normal
PCT_UV = 0.25                   # percentile clip of the in-plane midrange
PCT_T = 0.5                     # percentile clip of the thickness midrange

# --- refusal gates (a door slab is thin, plannable, planar and dense) ---
MAX_THICKNESS_M = 0.20
MIN_SPAN_M = 0.03
MIN_DENSITY_PTS_M2 = 3000.0
MAX_PLANE_RMS_M = 0.010
PLANE_K = 3.0                   # robust plane fit: keep |t - median| <= K * 1.4826 * MAD
PLANE_ITERS = 3
MIN_POINTS = 20


def _refusal(reason, count=0):
    return {"usable": False, "reason": str(reason), "point_count": int(count)}


def _pca(points):
    c = points.mean(axis=0)
    q = points - c
    vals, vecs = np.linalg.eigh((q.T @ q) / max(len(points), 1))
    order = np.argsort(vals)[::-1]
    return c, vecs[:, order[0]], vecs[:, order[1]], vecs[:, order[2]], vals[order]


def _fit_plane(points):
    """Robust (MAD-trimmed, iteratively re-fitted) plane; returns centre, normal, inlier rms."""
    c, _e0, _e1, n, vals = _pca(points)
    if not np.all(np.isfinite(n)) or vals[1] <= 0.0:
        return None, None, None
    for _ in range(PLANE_ITERS):
        t = (points - c) @ n
        med = float(np.median(t))
        mad = 1.4826 * float(np.median(np.abs(t - med)))
        keep = np.abs(t - med) <= max(PLANE_K * mad, 2e-3)
        if int(keep.sum()) < MIN_POINTS:
            break
        c2, _a2, _b2, n2, v2 = _pca(points[keep])
        if v2[1] <= 0.0 or not np.all(np.isfinite(n2)):
            break
        if abs(float(n2 @ n)) > 0.5:
            n = n2 if float(n2 @ n) > 0.0 else -n2
        c = c2
    t = (points - c) @ n
    med = float(np.median(t))
    mad = 1.4826 * float(np.median(np.abs(t - med)))
    keep = np.abs(t - med) <= max(PLANE_K * mad, 2e-3)
    kept = t[keep] if int(keep.sum()) >= MIN_POINTS else t
    rms = float(np.sqrt(np.mean((kept - np.median(kept)) ** 2)))
    return c, n, rms


def _midrange(values, pct):
    lo, hi = np.percentile(values, [pct, 100.0 - pct])
    return 0.5 * (float(lo) + float(hi)), float(hi) - float(lo)


def _offplane_clusters(u, v, t, eps=0.008, min_count=8):
    """Connected blobs of points that sit clearly off the fitted panel plane."""
    med = float(np.median(t))
    mad = 1.4826 * float(np.median(np.abs(t - med)))
    idx = np.flatnonzero(np.abs(t - med) > max(3.0 * mad, 0.0035))
    if idx.size < min_count:
        return []
    grid = {}
    for i in idx:
        grid.setdefault((int(np.floor(u[i] / eps)), int(np.floor(v[i] / eps))), []).append(i)
    seen = set()
    out = []
    for key in list(grid):
        if key in seen:
            continue
        stack = [key]
        comp = []
        while stack:
            k = stack.pop()
            if k in seen:
                continue
            seen.add(k)
            comp.extend(grid[k])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nk = (k[0] + dx, k[1] + dy)
                    if nk in grid and nk not in seen:
                        stack.append(nk)
        if len(comp) >= min_count:
            out.append(np.array(comp))
    return out


def _knob_mask(u, v, t):
    """Mask of the door knob/handle blob: compact in u, elongated in v, protruding."""
    best = None
    for comp in _offplane_clusters(u, v, t):
        uu, vv, tt = u[comp], v[comp], t[comp]
        du = float(uu.max() - uu.min())
        dv = float(vv.max() - vv.min())
        dt = float(np.median(tt) - np.median(t))
        if du > 0.030 or dv > 0.10 or dv < 0.015 or abs(dt) < 0.008:
            continue
        if best is None or len(comp) > best[0]:
            best = (len(comp), comp)
    return None if best is None else best[1]


def _end_band(u, t, span):
    """Thickness statistics of the two width-direction end bands."""
    band = max(BAND_MIN, BAND_FRAC * span)
    med = float(np.median(t))
    out = []
    for mask in (u <= float(u.min()) + band, u >= float(u.max()) - band):
        if int(mask.sum()) < 3:
            out.append(None)
            continue
        vals = t[mask]
        out.append({"mad": 1.4826 * float(np.median(np.abs(vals - np.median(vals)))),
                    "spread": float(np.percentile(vals, 95) - np.percentile(vals, 5))})
    return out[0], out[1]


def _free_edge_side(u, v, t, span):
    """Which end of the visible stripe is the real (free) panel edge: 'lo', 'hi' or None."""
    keep = np.ones(len(u), bool)
    if USE_HANDLE_MASK:
        mask = _knob_mask(u, v, t)
        if mask is not None:
            keep[mask] = False
    lo, hi = _end_band(u[keep], t[keep], span)
    if lo is None or hi is None:
        return None
    # a real panel edge carries a bevel / rounded rim (moderate thickness noise),
    # an occlusion cut is either perfectly clean or an irregular flying-pixel smear.
    if abs(hi["mad"] - lo["mad"]) > MAD_TIE:
        return "lo" if lo["mad"] > hi["mad"] else "hi"
    if abs(hi["spread"] - lo["spread"]) > SPREAD_TIE:
        return "lo" if lo["spread"] > hi["spread"] else "hi"
    return None


def run(inputs):
    raw = inputs.get("points_world") if isinstance(inputs, dict) else None
    if raw is None:
        return _refusal("no points_world in the capture")
    try:
        arr = np.asarray(raw, dtype=float)
    except Exception:
        return _refusal("points_world is not numeric")
    if arr.ndim != 2 or arr.shape[0] < MIN_POINTS or arr.shape[1] < 3:
        return _refusal("points_world is not an (N>=%d, 3) array" % MIN_POINTS)
    arr = arr[:, :3]
    arr = arr[np.isfinite(arr).all(axis=1)]
    if len(arr) < MIN_POINTS:
        return _refusal("fewer than %d finite points" % MIN_POINTS)
    points = arr

    centre0, normal, rms = _fit_plane(points)
    if centre0 is None:
        return _refusal("degenerate point distribution")
    normal = normal / np.linalg.norm(normal)

    # hinge axis: in-plane, upright (non-negative world Z); width axis closes the triad
    hinge = UP - normal * float(UP @ normal)
    if float(np.linalg.norm(hinge)) < 1e-6:
        _c, _e0, e1, _n, _v = _pca(points)
        hinge = e1 - normal * float(e1 @ normal)
        if float(np.linalg.norm(hinge)) < 1e-6:
            return _refusal("panel normal parallel to gravity, hinge axis undefined", len(points))
    hinge = hinge / np.linalg.norm(hinge)
    if float(hinge[2]) < 0.0:
        hinge = -hinge
    wa = np.cross(hinge, normal)
    wa = wa / np.linalg.norm(wa)

    q = points - centre0
    u = q @ wa
    v = q @ hinge
    t = q @ normal
    span_w = float(u.max() - u.min())
    span_h = float(v.max() - v.min())
    thickness = float(t.max() - t.min())

    if thickness > MAX_THICKNESS_M:
        return _refusal("too thick for a door slab (%.3f m along the fitted normal)" % thickness,
                        len(points))
    if min(span_w, span_h) < MIN_SPAN_M:
        return _refusal("visible patch smaller than a plannable door face", len(points))
    cu0, us = _midrange(u, PCT_UV)
    cv0, vs = _midrange(v, PCT_UV)
    density = float(len(points)) / max(us * vs, 1e-9)
    if rms > MAX_PLANE_RMS_M or density < MIN_DENSITY_PTS_M2:
        return _refusal("incoherent scatter (plane rms %.3f m, %.0f pts/m2)" % (rms, density),
                        len(points))

    # --- width: complete a sliver to half a panel width from the free-edge end ---
    centre_u = cu0
    if span_w < CUT_RATIO * PANEL_WIDTH_M:
        u_min = float(u.min())
        u_max = float(u.max())
        side = FORCE_SIDE
        if side is None and USE_END_EVIDENCE:
            side = _free_edge_side(u, v, t, span_w)
        if side is None:
            side = "hi"
        centre_u = u_min + HALF_WIDTH_M if side == "lo" else u_max - HALF_WIDTH_M

    # --- height: trimmed midrange, top-edge anchored for narrow slivers ---
    cv = cv0
    up_off = UP_OFFSET_M
    if USE_TOP_ANCHOR and span_w < NARROW_WIDTH_M:
        cv = float(np.percentile(v, 99.5)) - TOP_ANCHOR_M
    else:
        up_off = UP_OFFSET_WIDE_M

    centre = centre0 + wa * centre_u + hinge * cv + normal * _midrange(t, PCT_T)[0]
    if up_off:
        centre = centre + UP * up_off
    if NORMAL_OFFSET_M:
        centre = centre + normal * NORMAL_OFFSET_M

    widest = max(span_w, span_h)
    linearity = 1.0 - (thickness / widest if widest > 1e-9 else 1.0)
    return {"usable": True,
            "center_world": [float(x) for x in centre],
            "normal_world": [float(x) for x in normal],
            "hinge_axis_world": [float(x) for x in hinge],
            "width_axis_world": [float(x) for x in wa],
            "span_width_m": span_w,
            "span_height_m": span_h,
            "thickness_m": thickness,
            "surface_linearity": float(min(1.0, max(0.0, linearity))),
            "point_count": int(len(points))}

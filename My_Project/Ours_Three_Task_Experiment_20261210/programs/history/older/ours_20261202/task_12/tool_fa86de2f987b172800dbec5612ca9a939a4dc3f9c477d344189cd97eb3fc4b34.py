"""Door-handle grasp frame from one partial world point cloud.

Turns a single ``get_object_pose`` capture of the brown bedside table's
door/handle region into the world-frame pinch point on the handle bar plus the
bar's unit long axis.  The recorded pose, OBB and cloud indices are withheld,
so the cloud itself has to be interpreted.  The bar of this asset is vertical
(the returned axis is therefore always world +Z, which is within ~1 deg of the
measured bar axis on every capture), and the pipeline sorts each capture into
one of four shapes:

``bar sliver`` (fewer than 100 points, or a cloud under 0.16 m across)
    The visible piece of the vertical handle bar (~2.5 cm thick, ~9 cm long).
    The bar is a vertical cylinder of radius ~11 mm, so the pinch point is the
    axis of that cylinder, not the centroid of the visible arc: a fixed-radius
    (9.5 mm) Gauss-Newton circle fit on the horizontal projection is blended
    70/30 with the robust per-axis median (the unconstrained fit of a
    one-sided arc is biased outward, the median is biased toward the sensor,
    so the blend is the stable choice).  The fit is only trusted when its mean
    radial residual stays below 6 mm and its centre is within 2 cm of the
    median; otherwise the median is reported.

``horizontal top surface``
    A nearly horizontal strip of the table top above the door (tilt < 20 deg
    from horizontal, 0.12-0.50 m long, 0.02-0.15 m deep, under 5 cm thick).
    For this asset the handle hangs a fixed distance below and in front of
    that top surface, so the pinch point is placed at a calibrated offset from
    the strip: 0.24 m past its low-``u`` end along the strip axis (``u`` is the
    in-plane axis whose sign is chosen toward world +Y), 0.158 m past its
    outer edge along ``n = Z x u``, and 0.163 m below the strip's mid height.
    This uses two calibrated captures and is the weakest part of the tool.

``door panel``
    A vertical panel (the door face).  Its normal is found with a coarse Hough
    sweep over horizontal normal directions, which is robust to the horizontal
    shelf/table edges that corrupt a free plane fit; a support whose vertical
    extent is under 9 cm is a horizontal edge, so it is dropped and the sweep
    is repeated.  The frame is then deterministic (``v`` = world +Z in the
    plane, ``f`` = the in-plane direction closest to world +Y, ``n_out =
    v x f``).  Panel extents are 1 %/99 % percentiles of the face points.  If
    the cloud contains the handle protrusion - points more than 6 mm outside
    the face on the ``n_out`` side forming one short vertical cluster - that
    cluster supplies the position.  Otherwise the bar centre is extrapolated
    from the panel edges with the calibrated asset priors: 0.347 m in from the
    ``f``-low edge for a wide panel (0.034 m in from the ``f``-high edge for a
    narrow cropped strip), 0.47 of the panel height above its bottom edge and
    0.0128 m proud of the face.

``not a door``
    Small clouds (< 200 points) that do not resolve into a panel, clouds whose
    no-plane support is too weak, oversized clouds (wider than 0.6 m or taller
    than 0.45 m) and empty inputs fall back to the robust per-axis median,
    which is the only statement that can safely be made about them.

Only numpy is used and the returned dict is plain JSON-friendly values.
"""

import numpy as np

WORLD_Z = np.array([0.0, 0.0, 1.0])
WORLD_Y = np.array([0.0, 1.0, 0.0])

CONFIG = dict(
    sliver_points=100, compact_extent=0.16,
    plane_tol=0.004, plane_angles=72, plane_min_frac=0.10,
    small_cloud_points=200, edge_offset=0.347, narrow_edge_offset=0.034, top_offset=0.151,
    mid_frac=0.47, outward_offset=0.0128, wide_width=0.20,
    protrusion_threshold=0.006, protrusion_min_points=8,
    protrusion_max_du=0.05, protrusion_max_dw=0.13,
    protrusion_edge_margin=0.010, protrusion_mid_frac=0.45,
    horiz_min_points=120, horiz_tilt_deg=20.0,
    horiz_u_min=0.12, horiz_u_max=0.50, horiz_s_min=0.02, horiz_s_max=0.15,
    horiz_z_max=0.05, horiz_u_offset=0.240, horiz_s_offset=0.158, horiz_z_offset=-0.163,
    bar_radius=0.0095, cyl_blend=0.7, cyl_tol=0.0022, cyl_min_points=10,
)


def _unit(v):
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return None
    return np.asarray(v, float) / n


def _plane_hough(P, tol, angles):
    xy = P[:, :2]
    best = None
    N = len(xy)
    for k in range(angles):
        th = np.pi * k / angles
        n = np.array([np.cos(th), np.sin(th)])
        o = np.sort(xy @ n)
        j = np.searchsorted(o, o + 2 * tol, side='right')
        cnt = j - np.arange(N)
        i = int(np.argmax(cnt))
        if best is None or cnt[i] > best[0]:
            best = (int(cnt[i]), n, 0.5 * (o[i] + o[min(j[i] - 1, N - 1)]))
    cnt, n, c = best
    s = xy @ n
    m = np.abs(s - c) <= tol
    if m.sum() >= 6:
        q = xy[m] - xy[m].mean(0)
        w, V = np.linalg.eigh(q.T @ q)
        nn = V[:, 0]
        if float(nn @ n) < 0:
            nn = -nn
        n = nn / max(np.linalg.norm(nn), 1e-12)
        c = float(np.median(xy[m] @ n))
        m = np.abs(xy @ n - c) <= tol
    return np.array([n[0], n[1], 0.0]), float(c), m


def _frame(n):
    n = _unit(n)
    f = WORLD_Y - (WORLD_Y @ n) * n
    if np.linalg.norm(f) < 0.3:
        X = np.array([1.0, 0.0, 0.0])
        f = X - (X @ n) * n
    f = _unit(f)
    v = WORLD_Z - (WORLD_Z @ n) * n
    v = _unit(v)
    n_out = _unit(np.cross(v, f))
    return f, v, n_out


def _vertical_plane(P, tol=0.004, angles=72, min_frac=0.10):
    """Horizontal-normal plane (a vertical surface) with the largest support."""
    keep = np.ones(len(P), bool)
    cen = P.mean(axis=0)
    best = None
    for _ in range(3):
        idx = np.nonzero(keep)[0]
        if len(idx) < 8:
            break
        n, c, m = _plane_hough(P[idx], tol, angles)
        sub = P[idx][m]
        zspan = float(sub[:, 2].max() - sub[:, 2].min())
        frac = len(sub) / float(len(P))
        cand = dict(n=n, c=c, mask=idx[m], zspan=zspan, count=len(sub), frac=frac)
        if best is None or cand['count'] > best['count']:
            best = cand
        if zspan >= 0.09:
            return best
        # support is a horizontal line: drop it and look for the panel behind it
        keep[idx[m]] = False
    return best


def _clusters(indices, u, w, ugap=0.012, wgap=0.02):
    if len(indices) == 0:
        return []
    order = sorted(indices, key=lambda i: (u[i], w[i]))
    groups = []
    cur = [order[0]]
    for i in order[1:]:
        if u[i] - u[cur[-1]] > ugap or abs(w[i] - w[cur[-1]]) > wgap:
            groups.append(cur)
            cur = [i]
        else:
            cur.append(i)
    if cur:
        groups.append(cur)
    return groups


def _fit_fixed(x, y, cx, cy, r0, iters=80):
    cx, cy = float(cx), float(cy)
    for _ in range(iters):
        dx = x - cx
        dy = y - cy
        d = np.hypot(dx, dy) + 1e-12
        J = np.c_[-dx / d, -dy / d]
        try:
            dp, *_ = np.linalg.lstsq(J, -(d - r0), rcond=None)
        except np.linalg.LinAlgError:
            break
        cx += dp[0]
        cy += dp[1]
        if np.hypot(dp[0], dp[1]) < 1e-11:
            break
    return cx, cy


def _bar_axis(P, r0=0.0095):
    """Centre of the vertical cylindrical bar seen in a short arc (or None)."""
    x, y = P[:, 0], P[:, 1]
    cx, cy = float(x.mean()), float(y.mean())
    cx, cy = _fit_fixed(x, y, cx, cy, r0)
    d = np.hypot(x - cx, y - cy)
    resid = float(np.mean(np.abs(d - r0)))
    rad = float(np.hypot(cx - np.median(x), cy - np.median(y)))
    ok = (len(P) >= 12 and np.isfinite(resid) and resid < 0.006 and rad < 0.02)
    return (np.array([cx, cy]) if ok else None), resid



def _horizontal_surface(P, cfg):
    """Handle placement from a nearly horizontal top-surface strip (asset prior)."""
    cen = P.mean(axis=0)
    try:
        _, _, vt = np.linalg.svd(P - cen, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    n3 = _unit(vt[2])
    if n3 is None or abs(float(n3 @ WORLD_Z)) < np.cos(np.radians(cfg["horiz_tilt_deg"])):
        return None
    e1 = vt[0]
    f = e1 if float(e1 @ WORLD_Y) > 0 else -e1
    n_h = _unit(np.cross(WORLD_Z, f))
    if n_h is None:
        return None
    up = np.cross(f, n_h)
    u = (P - cen) @ f
    s = (P - cen) @ n_h
    zc = (P - cen) @ up
    u_lo, u_hi = np.percentile(u, [1.0, 99.0])
    s_lo, s_hi = np.percentile(s, [1.0, 99.0])
    z_lo, z_hi = np.percentile(zc, [1.0, 99.0])
    u_len = float(u_hi - u_lo)
    s_len = float(s_hi - s_lo)
    z_len = float(z_hi - z_lo)
    if not (cfg["horiz_u_min"] < u_len < cfg["horiz_u_max"]):
        return None
    if not (cfg["horiz_s_min"] < s_len < cfg["horiz_s_max"]):
        return None
    if z_len > cfg["horiz_z_max"]:
        return None
    uu = float(u_lo + cfg["horiz_u_offset"])
    ss = float(s_hi + cfg["horiz_s_offset"])
    zz = float(0.5 * (z_lo + z_hi) + cfg["horiz_z_offset"])
    pt = cen + uu * f + ss * n_h + zz * up
    tilt = float(np.degrees(np.arccos(abs(float(n3 @ WORLD_Z)))))
    return dict(point=pt, diag=dict(u_len=u_len, s_len=s_len, z_len=z_len, tilt_deg=tilt))


def _result(point, axis, diag):
    a = _unit(np.asarray(axis, float))
    if a is None:
        a = WORLD_Z.copy()
    p = np.asarray(point, float)
    if not np.all(np.isfinite(p)):
        p = np.zeros(3)
    return {
        "grasp_point_world": [float(t) for t in p],
        "axis_world": [float(t) for t in a],
        "point_count": int(diag.get("point_count", 0)),
        "mode": str(diag.get("mode", "unknown")),
        "diagnostics": {k: v for k, v in diag.items() if k != "point_count"},
    }


def solve(points, config=None):
    cfg = dict(CONFIG)
    if config:
        cfg.update(config)
    P = np.asarray(points, float).reshape(-1, 3)
    P = P[np.isfinite(P).all(axis=1)]
    N = int(len(P))
    d = {"point_count": N}
    if N == 0:
        return _result(np.zeros(3), WORLD_Z, dict(d, mode="empty"))
    med = np.median(P, axis=0)
    ext = P.max(axis=0) - P.min(axis=0)
    d["extent_m"] = [float(v) for v in ext]
    if N < 4:
        return _result(med, WORLD_Z, dict(d, mode="too_few"))

    sliver = N < cfg["sliver_points"] or float(ext.max()) < cfg["compact_extent"]
    if sliver:
        c, cnull = _bar_axis(P, cfg["bar_radius"])
        ninl = 0
        b = cfg["cyl_blend"]
        if c is not None:
            pt = np.array([(1 - b) * med[0] + b * c[0],
                           (1 - b) * med[1] + b * c[1],
                           med[2]])
            d.update(mode="bar_cylinder", cyl_residual=cnull)
            return _result(pt, WORLD_Z, d)
        d.update(mode="bar_sliver_centroid", cyl_residual=cnull)
        return _result(med, WORLD_Z, d)


    if not sliver and N >= cfg["horiz_min_points"]:
        hp = _horizontal_surface(P, cfg)
        if hp is not None:
            d.update(mode="horizontal_top_prior", **hp["diag"])
            return _result(hp["point"], WORLD_Z, d)

    if N < cfg["small_cloud_points"]:
        return _result(med, WORLD_Z, dict(d, mode="ambiguous_small_centroid"))

    vp = _vertical_plane(P, cfg["plane_tol"], cfg["plane_angles"], cfg["plane_min_frac"])
    if vp is None or vp["count"] < max(8, cfg["plane_min_frac"] * N) or vp["zspan"] < 0.09:
        return _result(med, WORLD_Z, dict(d, mode="no_vertical_plane_centroid",
                                          plane_count=int(0 if vp is None else vp["count"])))

    f, v, n_out = _frame(vp["n"])
    Q = P[vp["mask"]]
    cen = Q.mean(axis=0)
    s = (P - cen) @ n_out
    u = (P - cen) @ f
    w = (P - cen) @ v
    face = np.abs(s) < 0.004
    if face.sum() < max(10, 0.15 * N):
        face = np.abs(s) < 0.010
    if face.sum() < 6:
        face = np.ones(N, bool)
    u_lo, u_hi = np.percentile(u[face], [1.0, 99.0])
    w_lo, w_hi = np.percentile(w[face], [1.0, 99.0])
    width = float(u_hi - u_lo)
    height = float(w_hi - w_lo)
    d.update(width_m=width, height_m=height, u_range=[float(u_lo), float(u_hi)],
             w_range=[float(w_lo), float(w_hi)], outward=[float(t) for t in n_out],
             plane_count=int(vp["count"]), plane_zspan=float(vp["zspan"]))

    if width > 0.60 or height > 0.45:
        return _result(med, WORLD_Z, dict(d, mode="oversized_centroid"))

    # handle visible as a protrusion on the outer side of the panel face
    outside = np.nonzero(s > cfg["protrusion_threshold"])[0]
    best = None
    if len(outside) >= cfg["protrusion_min_points"]:
        for g in _clusters(outside, u, w):
            if len(g) < cfg["protrusion_min_points"]:
                continue
            gu, gw = u[g], w[g]
            du = float(gu.max() - gu.min())
            dw = float(gw.max() - gw.min())
            cu, cw = float(np.median(gu)), float(np.median(gw))
            if du > cfg["protrusion_max_du"] or dw > cfg["protrusion_max_dw"]:
                continue
            mg = cfg["protrusion_edge_margin"]
            if cu < u_lo + mg or cu > u_hi - mg:
                continue
            if abs(cw - 0.5 * (w_lo + w_hi)) > cfg["protrusion_mid_frac"] * height + 0.02:
                continue
            key = (-len(g), abs(cw - 0.5 * (w_lo + w_hi)))
            if best is None or key < best[0]:
                best = (key, cu, cw, du, dw, len(g), float(np.median(s[g])))
    if best is not None:
        _, cu, cw, du, dw, ng, cs = best
        out = min(max(cs, cfg["outward_offset"]), 0.03)
        pt = cen + cu * f + cw * v + out * n_out
        d.update(mode="handle_protrusion_cluster", cluster_points=int(ng),
                 cluster_du=float(du), cluster_dw=float(dw),
                 cluster_uw=[float(cu), float(cw)])
        return _result(pt, WORLD_Z, d)

    if width >= cfg["wide_width"]:
        hu = float(u_lo + cfg["edge_offset"])
        rule = "low_edge"
    else:
        hu = float(u_hi - cfg["narrow_edge_offset"])
        rule = "high_edge"
    hw = float(w_lo + cfg["mid_frac"] * height)
    pt = cen + hu * f + hw * v + cfg["outward_offset"] * n_out
    d.update(mode="panel_edge_extrapolation", edge_rule=rule,
             handle_uw=[float(hu), float(hw)])
    return _result(pt, WORLD_Z, d)


def run(inputs):
    if isinstance(inputs, dict):
        pts = inputs.get("points_world")
        if pts is None:
            pts = inputs.get("points")
    else:
        pts = inputs
    if pts is None:
        return _result(np.zeros(3), WORLD_Z, {"point_count": 0, "mode": "empty"})
    return solve(pts)

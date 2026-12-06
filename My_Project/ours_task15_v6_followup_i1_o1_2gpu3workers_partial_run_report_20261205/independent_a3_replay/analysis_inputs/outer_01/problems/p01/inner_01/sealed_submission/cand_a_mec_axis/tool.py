"""Top-down grasp pose for the orange cup from one recorded world-frame cloud.

Candidate A: lateral centre from a trimmed *minimum enclosing circle* of the
projected cloud (the cup cross-section is contained in the disc around its
axis, so the smallest disc that still covers the visible surface is centred on
that axis), vertical grip point a fixed margin below the observed cloud top.

Only numpy is used; the function never raises for a schema-valid case and
always returns one grasp pose.
"""

import base64
import io
import math

import numpy as np

# Contract gates: grip >= 15.625 mm below the cloud top, approach close to -Z.
_GATE_DEPTH_M = 0.015625
_DEFAULT_DEPTH_M = 0.028
_MIN_DEPTH_M = 0.025
_MAX_DEPTH_M = 0.050


def _field(container, name):
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def _as_array(value):
    if value is None:
        return None
    if isinstance(value, dict):
        payload = value.get("npy")
        if isinstance(payload, str):
            try:
                value = np.load(io.BytesIO(base64.b64decode(payload, validate=True)),
                                allow_pickle=False)
            except Exception:
                return None
        else:
            value = value.get("items")
            if value is None:
                return None
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if arr.size == 0:
        return None
    return arr


def _cloud(inputs):
    arr = _as_array(_field(inputs, "cup_cloud_world"))
    if arr is None:
        return None
    if arr.ndim != 2:
        if arr.size % 3:
            return None
        arr = arr.reshape(-1, 3)
    if arr.shape[1] != 3:
        if arr.shape[0] == 3:
            arr = arr.T
        else:
            return None
    arr = np.array(arr, dtype=np.float64, copy=True)
    arr = arr[np.isfinite(arr).all(axis=1)]
    if arr.shape[0] < 3:
        return None
    return arr


def _circumcircle(a, b, c):
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    cx, cy = float(c[0]), float(c[1])
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if not math.isfinite(d) or abs(d) < 1e-12:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    if not (math.isfinite(ux) and math.isfinite(uy) and math.isfinite(r)):
        return None
    return np.array([ux, uy], dtype=np.float64), r


def _pair_circle(a, b):
    centre = 0.5 * (a + b)
    return centre, 0.5 * float(np.hypot(*(a - b)))


def _mec(points, seed=20240517):
    """Smallest enclosing circle of 2-D points (Welzl, deterministic order)."""
    n = points.shape[0]
    order = np.random.default_rng(seed).permutation(n)
    pts = points[order]
    centre = pts[0].copy()
    r2 = 0.0
    tol = 1e-18
    for i in range(1, n):
        if float(np.sum((pts[i] - centre) ** 2)) <= r2 * (1.0 + 1e-12) + tol:
            continue
        centre = pts[i].copy()
        r2 = 0.0
        for j in range(i):
            if float(np.sum((pts[j] - centre) ** 2)) <= r2 * (1.0 + 1e-12) + tol:
                continue
            centre, r = _pair_circle(pts[i], pts[j])
            r2 = r * r
            for k in range(j):
                if float(np.sum((pts[k] - centre) ** 2)) <= r2 * (1.0 + 1e-12) + tol:
                    continue
                circ = _circumcircle(pts[i], pts[j], pts[k])
                if circ is None:
                    best = max(
                        ((pts[i], pts[j]), (pts[i], pts[k]), (pts[j], pts[k])),
                        key=lambda pair: float(np.sum((pair[0] - pair[1]) ** 2)),
                    )
                    circ = _pair_circle(best[0], best[1])
                centre, r = circ
                r2 = r * r
    return centre, math.sqrt(max(r2, 0.0))


def _trim(XY):
    """Drop far outliers with a robust radial fence around the median."""
    keep = np.arange(XY.shape[0])
    for _ in range(3):
        pts = XY[keep]
        if pts.shape[0] <= 8:
            break
        d = np.linalg.norm(pts - np.median(pts, axis=0), axis=1)
        q25, q75 = np.percentile(d, [25.0, 75.0])
        fence = q75 + 1.5 * (q75 - q25) + 1e-12
        if not math.isfinite(fence):
            break
        sel = d <= fence
        if bool(sel.all()):
            break
        if int(sel.sum()) < max(8, int(0.5 * pts.shape[0])):
            break
        keep = keep[sel]
    return XY[keep]


def _midrange_centre(XY):
    lo = np.percentile(XY, 3.0, axis=0)
    hi = np.percentile(XY, 97.0, axis=0)
    return 0.5 * (lo + hi)


def _lateral_centre(XY):
    pts = _trim(XY)
    centre = None
    try:
        centre, radius = _mec(pts)
        if not (np.isfinite(centre).all() and math.isfinite(radius)):
            centre = None
    except (ValueError, FloatingPointError, np.linalg.LinAlgError):
        centre = None
    fallback = _midrange_centre(XY)
    if centre is None:
        centre = fallback
    lo = np.percentile(XY, 2.0, axis=0)
    hi = np.percentile(XY, 98.0, axis=0)
    centre = np.clip(centre, lo, hi)
    if not np.isfinite(centre).all():
        centre = _midrange_centre(XY)
    return centre


def _grip_depth(z):
    top = float(np.max(z))
    if z.shape[0] >= 4:
        p5, p95 = np.percentile(z, [5.0, 95.0])
        height = float(p95 - p5)
    else:
        height = float(np.max(z) - np.min(z))
    if not math.isfinite(height) or height <= 0.0:
        return _DEFAULT_DEPTH_M
    depth = 0.45 * height
    depth = max(_MIN_DEPTH_M, min(_MAX_DEPTH_M, depth))
    if not math.isfinite(depth) or depth < _GATE_DEPTH_M:
        depth = _DEFAULT_DEPTH_M
    return depth


def run(inputs):
    cloud = _cloud(inputs)
    if cloud is None:
        return {
            "grasp_position_world": np.zeros(3, dtype=np.float32),
            "approach_axis_world": np.array([0.0, 0.0, -1.0], dtype=np.float32),
        }

    XY = cloud[:, :2]
    centre = _lateral_centre(XY)
    top = float(np.max(cloud[:, 2]))
    depth = _grip_depth(cloud[:, 2])
    grasp = np.array([centre[0], centre[1], top - depth], dtype=np.float64)
    if not np.isfinite(grasp).all():
        grasp = np.array([centre[0], centre[1], top - _DEFAULT_DEPTH_M], dtype=np.float64)
    axis = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    return {
        "grasp_position_world": np.asarray(grasp, dtype=np.float32),
        "approach_axis_world": np.asarray(axis, dtype=np.float32),
    }

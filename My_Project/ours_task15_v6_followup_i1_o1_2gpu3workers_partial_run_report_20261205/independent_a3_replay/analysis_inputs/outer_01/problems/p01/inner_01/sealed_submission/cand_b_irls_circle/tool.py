"""Top-down grasp pose for the orange cup from one recorded world-frame cloud.

Candidate B: lateral centre from a robust *geometric circle fit* of the cloud
projected on the table plane (Kasa algebraic start, then Tukey-weighted
Gauss-Newton on radial residuals, which removes the algebraic bias for partial
rim arcs).  The approach direction is the inward normal of a robust plane fitted
to the upper rim band, i.e. a near-vertical approach tilted at most 10 degrees.

Only numpy is used; the function never raises for a schema-valid case and always
returns one grasp pose.
"""

import base64
import io
import math

import numpy as np

_GATE_DEPTH_M = 0.015625
_DEFAULT_DEPTH_M = 0.028
_MIN_DEPTH_M = 0.025
_MAX_DEPTH_M = 0.050
_MIN_TILT_COS = 0.985  # ~10 degrees off vertical at most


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


def _kasa_centre(XY):
    x = XY[:, 0]
    y = XY[:, 1]
    mx = float(np.mean(x))
    my = float(np.mean(y))
    u = x - mx
    v = y - my
    suu = float(np.sum(u * u))
    svv = float(np.sum(v * v))
    suv = float(np.sum(u * v))
    su = float(np.sum(u))
    sv = float(np.sum(v))
    n = float(len(u))
    w = u * u + v * v
    b = np.array([-float(np.sum(w * u)), -float(np.sum(w * v)), -float(np.sum(w))])
    A = np.array([[suu, suv, su], [suv, svv, sv], [su, sv, n]])
    try:
        sol = np.linalg.solve(A, b)
    except np.linalg.LinAlgError:
        return None
    if not np.isfinite(sol).all():
        return None
    cx = -0.5 * sol[0] + mx
    cy = -0.5 * sol[1] + my
    r2 = 0.25 * (sol[0] ** 2 + sol[1] ** 2) - sol[2]
    if not (math.isfinite(cx) and math.isfinite(cy)):
        return None
    radius = math.sqrt(r2) if math.isfinite(r2) and r2 > 0.0 else 0.0
    return np.array([cx, cy], dtype=np.float64), radius


def _geometric_refine(XY, centre, radius):
    c = np.array(centre, dtype=np.float64)
    R = float(radius) if radius > 1e-6 else float(np.median(np.linalg.norm(XY - c, axis=1)))
    if not math.isfinite(R) or R <= 1e-9:
        R = 0.03
    for _ in range(40):
        diff = XY - c
        dist = np.linalg.norm(diff, axis=1)
        dist = np.maximum(dist, 1e-9)
        res = dist - R
        med = float(np.median(res))
        mad = float(np.median(np.abs(res - med)))
        sigma = 1.4826 * mad + 1e-6
        u = res / sigma
        w = np.where(np.abs(u) < 4.685, (1.0 - (u / 4.685) ** 2) ** 2, 0.0)
        if float(np.sum(w)) < 4.0:
            break
        jx = -diff[:, 0] / dist
        jy = -diff[:, 1] / dist
        jr = -np.ones_like(dist)
        J = np.stack([jx, jy, jr], axis=1) * np.sqrt(w)[:, None]
        r = res * np.sqrt(w)
        try:
            step, *_ = np.linalg.lstsq(J, -r, rcond=None)
        except np.linalg.LinAlgError:
            break
        if not np.isfinite(step).all():
            break
        norm = float(np.linalg.norm(step[:2]))
        if norm > 0.05:
            step = step * (0.05 / norm)
        c = c + step[:2]
        R = R + float(step[2])
        if not (np.isfinite(c).all() and math.isfinite(R)):
            return centre, radius
        if norm < 1e-7 and abs(float(step[2])) < 1e-7:
            break
    return c, R


def _midrange_centre(XY):
    return 0.5 * (np.percentile(XY, 3.0, axis=0) + np.percentile(XY, 97.0, axis=0))


def _lateral_centre(XY):
    fallback = _midrange_centre(XY)
    centre = None
    start = _kasa_centre(XY)
    if start is not None:
        try:
            centre, radius = _geometric_refine(XY, start[0], start[1])
        except (ValueError, FloatingPointError, np.linalg.LinAlgError):
            centre = None
        else:
            # A wild fit (radius unphysical for a cup cross-section) is rejected.
            span = float(np.ptp(XY, axis=0).max())
            if (not np.isfinite(centre).all() or not math.isfinite(radius)
                    or radius < 0.15 * max(span, 1e-3)
                    or radius > 1.50 * max(span, 1e-3)):
                centre = None
    if centre is None:
        centre = fallback
    lo = np.percentile(XY, 2.0, axis=0)
    hi = np.percentile(XY, 98.0, axis=0)
    centre = np.clip(centre, lo, hi)
    if not np.isfinite(centre).all():
        centre = fallback
    return centre


def _grip_depth(z):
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


def _approach(cloud):
    """Inward normal of the rim band, clamped to a near-vertical approach."""
    vertical = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    z = cloud[:, 2]
    try:
        q = float(np.percentile(z, 75.0))
        band = cloud[z >= q]
        if band.shape[0] < 6:
            return vertical
        A = np.column_stack([band[:, 0] - band[:, 0].mean(), band[:, 1] - band[:, 1].mean()])
        rhs = band[:, 2] - band[:, 2].mean()
        coef, *_ = np.linalg.lstsq(A, rhs, rcond=None)
        if not np.isfinite(coef).all():
            return vertical
        normal = np.array([-coef[0], -coef[1], 1.0], dtype=np.float64)
        norm = float(np.linalg.norm(normal))
        if not math.isfinite(norm) or norm < 1e-9:
            return vertical
        down = -normal / norm
        if not np.isfinite(down).all():
            return vertical
        if -float(down[2]) < _MIN_TILT_COS:
            return vertical
        return down
    except (ValueError, FloatingPointError, np.linalg.LinAlgError):
        return vertical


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
    axis = _approach(cloud)
    if not (np.isfinite(axis).all() and float(np.linalg.norm(axis)) > 0.5):
        axis = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    return {
        "grasp_position_world": np.asarray(grasp, dtype=np.float32),
        "approach_axis_world": np.asarray(axis, dtype=np.float32),
    }

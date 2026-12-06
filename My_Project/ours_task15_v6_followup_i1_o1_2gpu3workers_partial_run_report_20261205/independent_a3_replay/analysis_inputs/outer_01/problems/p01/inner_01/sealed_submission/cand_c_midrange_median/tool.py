"""Top-down grasp pose for the orange cup from one recorded world-frame cloud.

Candidate C: lateral centre from a *min-max fair (directionally averaged
midrange) centre*: for many table-plane orientations the trimmed mid-range of
the projected cloud is computed, each orientation yields a centre estimate, and
the geometric median of those estimates is taken.  A mid-range is independent of
point density (it only uses the supporting extremes), and averaging over
orientations removes the single-direction bias of one min-max box.

The grip height is a rim-relative drop that combines the recorded OBB side
lengths with the observed vertical span, and is floored so that the drop from
the cloud top always clears the 15.625 mm contract gate.

Only numpy is used; the function never raises for a schema-valid case and always
returns one grasp pose.
"""

import base64
import io
import math

import numpy as np

_GATE_DEPTH_M = 0.015625
_HARD_MIN_DEPTH_M = 0.020   # keeps a numeric margin over the contract gate
_MIN_DEPTH_M = 0.026
_MAX_DEPTH_M = 0.045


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


def _extent(inputs):
    arr = _as_array(_field(inputs, "cup_obb_extent_m"))
    if arr is None:
        return None
    arr = np.ravel(arr)
    if arr.size != 3 or not np.isfinite(arr).all() or bool((arr <= 0.0).any()):
        return None
    return arr


def _geometric_median(points):
    pts = np.asarray(points, dtype=np.float64)
    centre = np.mean(pts, axis=0)
    for _ in range(50):
        d = np.linalg.norm(pts - centre, axis=1)
        hit = d < 1e-12
        if bool(hit.any()):
            centre = pts[int(np.flatnonzero(hit)[0])].copy()
            break
        w = 1.0 / d
        new = np.sum(pts * w[:, None], axis=0) / float(np.sum(w))
        if not np.isfinite(new).all():
            break
        shift = float(np.linalg.norm(new - centre))
        centre = new
        if shift < 1e-10:
            break
    return centre


def _midrange_centres(XY, step_deg=5.0, trim=3.0):
    estimates = []
    for deg in np.arange(0.0, 180.0, step_deg):
        a = math.radians(float(deg))
        u = np.array([math.cos(a), math.sin(a)], dtype=np.float64)
        v = np.array([-math.sin(a), math.cos(a)], dtype=np.float64)
        pu = XY @ u
        pv = XY @ v
        lo_u, hi_u = np.percentile(pu, [trim, 100.0 - trim])
        lo_v, hi_v = np.percentile(pv, [trim, 100.0 - trim])
        est = 0.5 * (lo_u + hi_u) * u + 0.5 * (lo_v + hi_v) * v
        if np.isfinite(est).all():
            estimates.append(est)
    return estimates


def _lateral_centre(XY):
    lo = np.percentile(XY, 2.0, axis=0)
    hi = np.percentile(XY, 98.0, axis=0)
    fallback = 0.5 * (lo + hi)
    if not np.isfinite(fallback).all():
        fallback = np.mean(XY, axis=0)
    estimates = _midrange_centres(XY)
    if len(estimates) >= 3:
        centre = _geometric_median(estimates)
    else:
        centre = fallback
    if not np.isfinite(centre).all():
        centre = fallback
    centre = np.clip(centre, lo, hi)
    if not np.isfinite(centre).all():
        centre = fallback
    return centre


def _grip_depth(z, extent):
    top = float(np.max(z))
    if z.shape[0] >= 4:
        p5, p95 = np.percentile(z, [5.0, 95.0])
        span = float(p95 - p5)
    else:
        span = float(np.max(z) - np.min(z))
    height = span if math.isfinite(span) and span > 0.0 else 0.0
    if extent is not None:
        obb_height = float(np.max(extent))
        if math.isfinite(obb_height) and obb_height > 0.0:
            height = 0.5 * height + 0.5 * min(obb_height, 0.25)
    if not math.isfinite(height) or height <= 0.0:
        depth = 0.028
    else:
        depth = 0.45 * height
    depth = max(_MIN_DEPTH_M, min(_MAX_DEPTH_M, depth))
    # Final floor: the drop from the observed cloud top must clear the gate.
    if not math.isfinite(depth):
        depth = 0.028
    depth = max(depth, _HARD_MIN_DEPTH_M)
    if not math.isfinite(top):
        depth = max(depth, _MIN_DEPTH_M)
    return depth, top


def run(inputs):
    cloud = _cloud(inputs)
    if cloud is None:
        return {
            "grasp_position_world": np.zeros(3, dtype=np.float32),
            "approach_axis_world": np.array([0.0, 0.0, -1.0], dtype=np.float32),
        }

    extent = _extent(inputs)
    XY = cloud[:, :2]
    centre = _lateral_centre(XY)
    depth, top = _grip_depth(cloud[:, 2], extent)
    grasp = np.array([centre[0], centre[1], top - depth], dtype=np.float64)
    if not np.isfinite(grasp).all():
        grasp = np.array([centre[0], centre[1], top - 0.028], dtype=np.float64)
    axis = np.array([0.0, 0.0, -1.0], dtype=np.float64)
    return {
        "grasp_position_world": np.asarray(grasp, dtype=np.float32),
        "approach_axis_world": np.asarray(axis, dtype=np.float32),
    }

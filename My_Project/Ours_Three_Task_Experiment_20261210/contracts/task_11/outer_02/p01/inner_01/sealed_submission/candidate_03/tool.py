"""Candidate 03 - directional mode seeking over a 1-D residual histogram, then a
farthest-point contact ladder on the measured band.

Decision method
---------------
* Plane: instead of hypothesis sampling or trimmed squares, a deterministic set
  of candidate directions (the three supplied partial-view OBB axes, the three
  world axes, the whole-cloud total-least-squares normal and 48 fixed
  Fibonacci-sphere directions) is scored by a sliding residual histogram of
  width 20 mm: for every direction the widest-populated 1-D window of the
  projected cloud is measured.  A direction only qualifies if its window holds
  at least 65 % of the best window population, so a small dense facet cannot
  win over the observed front band; among the qualifying directions the one
  whose window is spatially widest in the plane (largest in-plane RMS radius)
  is kept, which prefers the extended front panel over a compact facet.  The
  declared plane is a biweight-style iterative trimmed least-squares refit of
  that window (six passes keeping the 80 % smallest residuals), so the normal
  follows the measured mode rather than the raw cloud average.
* Outward sign: both signs of the fitted plane are scored against the observed
  cloud; the sign with fewer points beyond the contact plane on the declared
  outward side (the published ranking metric) wins, with the narrower forward
  residual tail and then the away-from-OBB-centre side as deterministic ties.
* Ladder: farthest-point sampling directly on the measured band, which
  maximises the reach of the ladder.  The first selected point is the band
  point nearest the band centroid, each further point maximises its distance to
  the already selected set while staying at least 50 mm away, and the final
  order is best support first (number of measured band points within 30 mm), so
  the consumer's first attempt is the best supported measured contact and later
  entries are genuinely different, widely separated contacts.
* All probes are projected onto the common plane through probes[0] normal to
  the declared outward normal (plane offset exactly zero) and share one Lift2
  orientation: +X = -outward_normal, +Y = in-plane world +Z (the principal
  in-plane axis when world +Z is nearly parallel to the normal), +Z = +X cross
  +Y, quaternion XYZW, gripper_center reference point.

Abstention: null normal and null ladder when the cloud is missing, non-finite,
not three points, collapsed to a point/line, when no residual mode reaches
12 % of the points, or when fewer than two measured coplanar points can be
separated by the declared 0.03125 m.
"""

import base64
import io
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.050
PLANE_TOL_M = 0.03125
WINDOW_M = 0.020
SLAB_TRIES = (0.018, 0.030)
MIN_CONSENSUS_FRAC = 0.12
MODE_KEEP_FRAC = 0.65
DIRECTIONS = 48
REFINE_ITERS = 6
FIT_CAP = 8000


def _restore(value):
    if isinstance(value, np.ndarray):
        return value
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            try:
                raw = base64.b64decode(value["npy"], validate=True)
                return np.load(io.BytesIO(raw), allow_pickle=False)
            except Exception:
                return None
        if kind == "dict":
            return {k: _restore(v) for k, v in value.get("items", {}).items()}
        if kind in ("list", "tuple"):
            return [_restore(v) for v in value.get("items", [])]
        if kind == "float":
            try:
                return float(value.get("value"))
            except Exception:
                return None
        if value.get("__ours_array__") is True and "items" in value:
            try:
                return np.asarray(value["items"], dtype=float)
            except Exception:
                return None
        return {k: _restore(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        try:
            return np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return list(value)
    return value


def _field(data, *names):
    for name in names:
        if name in data:
            return _restore(data[name])
    return None


def _points(data):
    arr = _field(data, "points_world", "surface_points_world")
    if arr is None:
        return None
    try:
        pts = np.asarray(arr, dtype=float)
    except (TypeError, ValueError):
        return None
    if pts.ndim != 2 or pts.shape[1] != 3:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if pts.shape[0] < 3:
        return None
    return pts


def _unit(vec):
    arr = np.asarray(vec, dtype=float).reshape(3)
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    return arr / nrm


def _abstain(reason):
    return {"outward_normal_world": None, "probes": None, "reason": reason}


def _quat_rotation(quat):
    q = np.asarray(quat, dtype=float).reshape(4)
    nrm = float(np.linalg.norm(q))
    if not math.isfinite(nrm) or nrm < 1e-9:
        return None
    w, x, y, z = (q / nrm).tolist()
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def _obb_axes(data):
    quat = _field(data, "obb_quaternion_wxyz", "observed_obb_quaternion_wxyz")
    axes = []
    if quat is not None:
        rot = _quat_rotation(quat)
        if rot is not None:
            for k in range(3):
                axis = _unit(rot[:, k])
                if axis is not None:
                    axes.append(axis)
    return axes


def _tls(points):
    if points.shape[0] < 3:
        return None
    centre = points.mean(axis=0)
    try:
        _u, sing, vt = np.linalg.svd(points - centre, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    if float(sing[1]) < 1e-7:
        return None
    normal = _unit(vt[2])
    if normal is None:
        return None
    return centre, normal


def _mode(points, normal, width):
    """Widest-populated 1-D residual window along ``normal``."""
    proj = points @ normal
    order = np.argsort(proj, kind="stable")
    sorted_proj = proj[order]
    upper = np.searchsorted(sorted_proj, sorted_proj + width, side="right")
    counts = upper - np.arange(sorted_proj.size)
    if counts.size == 0:
        return None
    best = int(np.argmax(counts))
    count = int(counts[best])
    if count < 3:
        return None
    window = order[best:best + count]
    return window, float(sorted_proj[best]), float(sorted_proj[best + count - 1])


def _inplane_rms(points, normal):
    if points.shape[0] < 2:
        return 0.0
    centred = points - points.mean(axis=0)
    radial = centred - np.outer(centred @ normal, normal)
    return float(np.sqrt(np.mean(np.sum(radial ** 2, axis=1))))


def _refine(points, normal):
    fit = _tls(points)
    if fit is None:
        return None
    centre, normal = fit
    h = max(3, int(math.ceil(0.8 * points.shape[0])))
    for _ in range(REFINE_ITERS):
        resid = np.abs((points - centre) @ normal)
        keep = np.argsort(resid, kind="stable")[:h]
        nxt = _tls(points[keep])
        if nxt is None:
            return centre, normal
        c2, n2 = nxt
        if float(n2 @ normal) < 0.0:
            n2 = -n2
        moved = float(np.linalg.norm(c2 - centre)) + float(np.linalg.norm(n2 - normal))
        centre, normal = c2, n2
        if moved < 1e-12:
            break
    return centre, normal


def _orient(pts, normal, anchor, obb_centre):
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        resid = (pts - anchor) @ cand
        occupancy = float(np.mean(resid > PLANE_TOL_M))
        wide = float(np.mean(resid > 0.15))
        tail = float(np.max(resid))
        away = 0.0
        if obb_centre is not None:
            away = -float((anchor - np.asarray(obb_centre, dtype=float).reshape(3)) @ cand)
        key = (round(occupancy, 9), round(wide, 9), round(tail, 9), round(away, 9))
        if best is None or key < best[0]:
            best = (key, cand)
    return best[1]


def _principal(points, normal):
    centred = points - points.mean(axis=0)
    flat = centred - np.outer(centred @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    u = _unit(np.asarray(vt[0], dtype=float) - normal * float(vt[0] @ normal))
    return u


def _frame(normal, finger_hint):
    approach = _unit(-np.asarray(normal, dtype=float))
    if approach is None:
        return None
    up = np.array([0.0, 0.0, 1.0])
    finger = up - approach * float(up @ approach)
    if float(np.linalg.norm(finger)) < 0.5:
        hint = np.asarray(finger_hint, dtype=float).reshape(3)
        finger = hint - approach * float(hint @ approach)
    if float(np.linalg.norm(finger)) < 1e-9:
        for ref in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])):
            finger = ref - approach * float(ref @ approach)
            if float(np.linalg.norm(finger)) > 1e-6:
                break
    finger = _unit(finger)
    if finger is None:
        return None
    binormal = _unit(np.cross(approach, finger))
    if binormal is None:
        return None
    return np.column_stack([approach, finger, binormal])


def _quat_xyzw(rot):
    r = np.asarray(rot, dtype=float)
    tr = float(r[0, 0] + r[1, 1] + r[2, 2])
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (r[2, 1] - r[1, 2]) / s
        y = (r[0, 2] - r[2, 0]) / s
        z = (r[1, 0] - r[0, 1]) / s
    elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
        s = math.sqrt(1.0 + r[0, 0] - r[1, 1] - r[2, 2]) * 2.0
        w = (r[2, 1] - r[1, 2]) / s
        x = 0.25 * s
        y = (r[0, 1] + r[1, 0]) / s
        z = (r[0, 2] + r[2, 0]) / s
    elif r[1, 1] > r[2, 2]:
        s = math.sqrt(1.0 + r[1, 1] - r[0, 0] - r[2, 2]) * 2.0
        w = (r[0, 2] - r[2, 0]) / s
        x = (r[0, 1] + r[1, 0]) / s
        y = 0.25 * s
        z = (r[1, 2] + r[2, 1]) / s
    else:
        s = math.sqrt(1.0 + r[2, 2] - r[0, 0] - r[1, 1]) * 2.0
        w = (r[1, 0] - r[0, 1]) / s
        x = (r[0, 2] + r[2, 0]) / s
        y = (r[1, 2] + r[2, 1]) / s
        z = 0.25 * s
    quat = np.array([x, y, z, w], dtype=float)
    nrm = float(np.linalg.norm(quat))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    quat = quat / nrm
    if quat[3] < 0.0:
        quat = -quat
    return quat


def _min_sep(points):
    worst = float("inf")
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            worst = min(worst, float(np.linalg.norm(points[i] - points[j])))
    return worst


def _fps_ladder(pool, normal, target):
    """Farthest-point sampling over measured band points, best supported first."""
    ref = pool.mean(axis=0)
    first = int(np.argmin(np.linalg.norm(pool - ref, axis=1)))
    chosen = [first]
    while len(chosen) < target:
        stacked = pool[chosen]
        gap = np.min(np.linalg.norm(pool[:, None, :] - stacked[None, :, :], axis=2), axis=1)
        j = int(np.argmax(gap))
        if float(gap[j]) < SEP_TARGET_M:
            break
        chosen.append(j)
    if len(chosen) < 2:
        return None
    support = []
    for j in chosen:
        d = np.linalg.norm(pool - pool[j], axis=1)
        support.append(int(np.sum(d <= 0.03)))
    order = sorted(range(len(chosen)), key=lambda k: (-support[k], -float(np.linalg.norm(pool[chosen[k]] - ref)), chosen[k]))
    return [pool[chosen[k]].copy() for k in order]


def _widest_pair(pool):
    n = pool.shape[0]
    if n > 400:
        pick = np.linspace(0, n - 1, 400).astype(int)
        sub = pool[pick]
    else:
        sub = pool
    delta = sub[:, None, :] - sub[None, :, :]
    dist = np.linalg.norm(delta, axis=2)
    i, j = np.unravel_index(int(np.argmax(dist)), dist.shape)
    return [sub[i].copy(), sub[j].copy()]


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("input is not a decoded get_object_pose context")
        pts = _points(data)
        if pts is None:
            return _abstain("no usable segmented world point cloud with three or more finite 3-D points")

        centre = pts.mean(axis=0)
        try:
            _uu, sing, _vt = np.linalg.svd(pts - centre, full_matrices=False)
        except np.linalg.LinAlgError:
            return _abstain("point-cloud decomposition failed")
        if sing.size < 3 or not np.all(np.isfinite(sing)):
            return _abstain("degenerate point cloud")
        if float(sing[0]) < 1e-9 or float(sing[1]) < 1e-7:
            return _abstain("point cloud collapses to a point or a line")

        step = max(1, int(math.ceil(pts.shape[0] / float(FIT_CAP))))
        sub = pts[::step]

        seeds = []
        for axis in _obb_axes(data):
            seeds.append(axis)
        for axis in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]),
                     np.array([0.0, 0.0, 1.0])):
            seeds.append(axis)
        global_fit = _tls(sub)
        if global_fit is not None:
            seeds.append(global_fit[1])
        golden = math.pi * (3.0 - math.sqrt(5.0))
        for i in range(DIRECTIONS):
            z = 1.0 - 2.0 * (i + 0.5) / DIRECTIONS
            radius = math.sqrt(max(0.0, 1.0 - z * z))
            theta = golden * i
            seeds.append(np.array([radius * math.cos(theta), radius * math.sin(theta), z]))

        scored = []
        for seed in seeds:
            cand = _unit(seed)
            if cand is None:
                continue
            found = _mode(sub, cand, WINDOW_M)
            if found is None:
                continue
            window, _lo, _hi = found
            spread = _inplane_rms(sub[window], cand)
            scored.append((-float(window.size), -spread, cand))
        if not scored:
            return _abstain("no residual mode with three or more measured points")
        scored.sort(key=lambda item: (item[0], item[1]))
        best_count = -scored[0][0]
        qualified = [item for item in scored
                     if -item[0] >= max(3.0, MODE_KEEP_FRAC * best_count)]
        qualified.sort(key=lambda item: (item[1], item[0]))
        seed_normal = qualified[0][2]
        found = _mode(sub, seed_normal, WINDOW_M)
        if found is None:
            return _abstain("no usable residual mode along the selected direction")
        window, _lo, _hi = found
        mode_points = sub[window]
        if float(mode_points.shape[0]) < max(3.0, MIN_CONSENSUS_FRAC * sub.shape[0]):
            return _abstain("no dominant front-band mode in the cloud")
        fit = _refine(mode_points, seed_normal)
        if fit is None:
            return _abstain("mode plane decomposition failed")
        plane_centre, plane_normal = fit

        pool = None
        for slab in SLAB_TRIES:
            resid = (pts - plane_centre) @ plane_normal
            mask = np.abs(resid) <= slab
            if int(np.sum(mask)) >= 2:
                pool = pts[mask]
                break
        if pool is None:
            resid = np.abs((pts - plane_centre) @ plane_normal)
            keep = np.argsort(resid, kind="stable")[:max(2, min(12, pts.shape[0]))]
            pool = pts[keep]
        if pool.shape[0] < 2:
            return _abstain("fewer than two measured coplanar contact candidates")

        tight_mask = np.abs((pts - plane_centre) @ plane_normal) <= SLAB_TRIES[0]
        anchor = pool.mean(axis=0)
        if int(np.sum(tight_mask)) >= 4:
            tight = pts[tight_mask]
            anchor = tight[int(np.argmin(np.sum((tight - tight.mean(axis=0)) ** 2, axis=1)))].copy()
        obb_centre = _field(data, "obb_center_world", "observed_obb_center_world")
        normal = _orient(pts, plane_normal, anchor, obb_centre)
        if _unit(normal) is None:
            return _abstain("no finite plane normal")

        flat_pool = pool - np.outer((pool - anchor) @ normal, normal)
        axis_hint = _principal(flat_pool, normal)
        extent = _field(data, "obb_extent_m", "observed_obb_extent_m")
        longest = 0.0
        try:
            longest = float(np.max(np.asarray(extent, dtype=float)))
        except Exception:
            longest = 0.0
        target = 4 if longest >= 0.12 else 3

        positions = None
        while target >= 2:
            positions = _fps_ladder(flat_pool, normal, target)
            if positions is not None and len(positions) >= 2:
                break
            positions = None
            target -= 1
        if positions is None or len(positions) < 2:
            positions = _widest_pair(flat_pool)
        if len(positions) < 2:
            return _abstain("fewer than two separated coplanar contact points")

        p0 = np.asarray(positions[0], dtype=float).reshape(3)
        flat_positions = []
        for p in positions:
            p = np.asarray(p, dtype=float).reshape(3)
            flat_positions.append(p - normal * float((p - p0) @ normal))
        keep = list(flat_positions)
        while len(keep) > 2 and _min_sep(keep) < MIN_SEP_M:
            worst = None
            for i in range(len(keep)):
                for j in range(i + 1, len(keep)):
                    dist = float(np.linalg.norm(keep[i] - keep[j]))
                    if worst is None or dist < worst[0]:
                        worst = (dist, j)
            if worst is None:
                break
            keep.pop(worst[1])
        if len(keep) < 2 or _min_sep(keep) < MIN_SEP_M:
            return _abstain("cannot separate two measured coplanar contact points "
                            "by the declared 0.03125 m")

        rot = _frame(normal, axis_hint)
        if rot is None:
            return _abstain("no finite probe orientation")
        quat = _quat_xyzw(rot)
        if quat is None:
            return _abstain("no finite probe quaternion")

        probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                   "quaternion_xyzw": quat.copy()} for p in keep[:4]]
        if len(probes) < 2:
            return _abstain("fewer than two final probes")
        offsets = [abs(float((p["position_world"] - p0) @ normal)) for p in probes]
        reason = ("histogram_mode: window %.3f m holds %d/%d points along the selected "
                  "direction; %d measured probes, min separation %.3f m, max plane "
                  "offset %.4f m; TCP +X = -outward"
                  % (WINDOW_M, int(mode_points.shape[0]), int(sub.shape[0]), len(probes),
                     _min_sep(keep), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

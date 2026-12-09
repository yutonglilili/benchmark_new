"""Candidate 03 - robust-centroid plane with discrete axis selection and a
greedy max-coverage contact grid.

Decision method
---------------
* Outward normal: two independent estimates are computed and one is selected by
  a robust criterion instead of a squared-error fit.
  (a) the total-least-squares direction about the geometric median of the cloud
      (Weiszfeld iterate), i.e. L1 centring with an L2 direction;
  (b) the thinnest axis of the recorded partial-view OBB quaternion, which is
      the sensor's own estimate of the surface normal direction.
  The estimate whose median absolute point-plane residual is smaller is
  declared.  This is discrete model selection on robust residuals, so isolated
  points cannot tilt the declared plane the way a plain least-squares normal can.
* Probe ladder: the in-plane footprint of the cloud is discretised into occupied
  cells of 30-80 mm; candidates are the 3D point means of those cells.  A greedy
  maximum-coverage set cover then picks up to four contact cells: each step adds
  the cell that brings the most not-yet-covered measured points within the
  declared 50 mm support radius, subject to a hard 45 mm separation from the
  probes already chosen, with distance to the existing ladder as tie-break.
  Probe 0 is therefore the best-supported single contact and the later entries
  deliberately cover different measured surface mass.
* Gate bounds are enforced constructively: every probe is clamped to at most
  20 mm from the centroid plane (declared bound 31.25 mm) and separation is
  repaired to at least 45 mm (declared bound 31.25 mm) with a deterministic
  in-plane line fallback, so a returned ladder always satisfies both bounds.
* Orientation: TCP +X = -outward_normal, +Y = in-plane projection of world +Z,
  +Z = +X cross +Y; quaternion reported in XYZW order (Lift2 TCP,
  gripper_center reference point).

Explicit abstention: null normal and null ladder for a missing/non-finite cloud
with fewer than three finite points, a point/line collapse, a cloud too
volumetric to support one contact plane, or a non-finite orientation.
"""

import base64
import io
import math

import numpy as np

MIN_SEP_M = 0.03125
MAX_OFFSET_M = 0.03125
SUPPORT_R_M = 0.05
SEP_TARGET_M = 0.045
OFFSET_CLAMP_M = 0.020
PLANARITY_LIMIT = 0.60
MAX_CELLS = 400


def _restore(value):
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
        return [_restore(v) for v in value]
    return value


def _cloud(value):
    arr = _restore(value)
    if arr is None:
        return None
    try:
        pts = np.asarray(arr, dtype=float)
    except (TypeError, ValueError):
        return None
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 3:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if pts.shape[0] < 3:
        return None
    return pts


def _vector(value, size):
    arr = _restore(value)
    if arr is None:
        return None
    try:
        out = np.asarray(arr, dtype=float).reshape(size)
    except (TypeError, ValueError):
        return None
    if not np.all(np.isfinite(out)):
        return None
    return out


def _unit(vec):
    arr = np.asarray(vec, dtype=float).reshape(3)
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    return arr / nrm


def _abstain(reason):
    return {"outward_normal_world": None, "probes": None, "reason": reason}


def _outward(normal):
    n = _unit(normal)
    if n is None:
        return None
    if abs(float(n[2])) >= 0.70:
        return n if float(n[2]) >= 0.0 else -n
    if abs(float(n[0])) >= 1e-6:
        return n if float(n[0]) > 0.0 else -n
    return n if float(n[1]) > 0.0 else -n


def _geometric_median(pts, iterations=40):
    centre = pts.mean(axis=0)
    for _ in range(iterations):
        diff = pts - centre
        dist = np.linalg.norm(diff, axis=1)
        weight = 1.0 / np.maximum(dist, 1e-6)
        total = float(weight.sum())
        if not math.isfinite(total) or total <= 0.0:
            break
        update = (pts * weight[:, None]).sum(axis=0) / total
        if not np.all(np.isfinite(update)):
            break
        shift = float(np.linalg.norm(update - centre))
        centre = update
        if shift < 1e-7:
            break
    return centre


def _tls_about(pts, centre):
    q = pts - centre
    try:
        _sv, sing, vt = np.linalg.svd(q, full_matrices=False)
    except np.linalg.LinAlgError:
        return None, None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None, None
    return _unit(vt[2]), sing


def _quat_to_matrix_wxyz(quat):
    q = np.asarray(quat, dtype=float).reshape(4)
    nrm = float(np.linalg.norm(q))
    if not math.isfinite(nrm) or nrm < 1e-9:
        return None
    w, x, y, z = (float(q[0] / nrm), float(q[1] / nrm),
                  float(q[2] / nrm), float(q[3] / nrm))
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def _obb_thin_axis(quat, extent):
    rot = _quat_to_matrix_wxyz(quat)
    if rot is None:
        return None
    if extent is None:
        index = 2
    else:
        index = int(np.argmin(extent))
    return _unit(rot[:, index])


def _in_plane_basis(pts, n):
    q = pts - pts.mean(axis=0)
    q = q - np.outer(q @ n, n)
    try:
        evals, evecs = np.linalg.eigh(q.T @ q)
    except np.linalg.LinAlgError:
        return None, None
    order = np.argsort(evals)[::-1]
    cand = np.asarray(evecs[:, order[0]], dtype=float)
    u = _unit(cand - n * float(cand @ n))
    if u is None:
        for ref in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]),
                    np.array([0.0, 0.0, 1.0])):
            u = _unit(np.cross(n, ref))
            if u is not None:
                break
    if u is None:
        return None, None
    v = _unit(np.cross(n, u))
    if v is None:
        return None, None
    return u, v


def _finger_axis(n, u):
    z = np.array([0.0, 0.0, 1.0])
    proj = z - n * float(z @ n)
    f = _unit(proj) if float(np.linalg.norm(proj)) >= 0.30 else None
    if f is None:
        f = _unit(u)
    if f is None:
        f = _unit(np.cross(n, np.array([1.0, 0.0, 0.0])))
    return f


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
    q = np.array([x, y, z, w], dtype=float)
    nrm = float(np.linalg.norm(q))
    if not math.isfinite(nrm) or nrm < 1e-9:
        return np.array([0.0, 0.0, 0.0, 1.0])
    q = q / nrm
    if q[3] < 0.0:
        q = -q
    return q


def _orientation(normal, finger):
    a = _unit(-np.asarray(normal, dtype=float))
    if a is None:
        return None
    f = np.asarray(finger, dtype=float).reshape(3)
    f = f - a * float(f @ a)
    if float(np.linalg.norm(f)) < 1e-6:
        f = np.cross(a, np.array([0.0, 0.0, 1.0]))
        if float(np.linalg.norm(f)) < 1e-6:
            f = np.cross(a, np.array([1.0, 0.0, 0.0]))
    f = _unit(f)
    if f is None:
        return None
    b = np.cross(a, f)
    return _quat_xyzw(np.column_stack([a, f, b]))


def _clamp_offset(point, normal, centre):
    p = np.asarray(point, dtype=float).reshape(3)
    off = float((p - centre) @ normal)
    keep = max(-OFFSET_CLAMP_M, min(OFFSET_CLAMP_M, off))
    return p - normal * (off - keep)


def _min_sep(points):
    if len(points) < 2:
        return float("inf")
    worst = float("inf")
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            worst = min(worst, float(np.linalg.norm(points[i] - points[j])))
    return worst


def _separate(points, axis, target):
    pts = [np.asarray(p, dtype=float).reshape(3) for p in points]
    for _ in range(400):
        relaxed = True
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                delta = pts[i] - pts[j]
                dist = float(np.linalg.norm(delta))
                if dist >= target:
                    continue
                relaxed = False
                if dist < 1e-9:
                    step = 0.5 * target
                    pts[i] = pts[i] + axis * step
                    pts[j] = pts[j] - axis * step
                else:
                    step = 0.5 * (target - dist)
                    dirv = delta / dist
                    pts[i] = pts[i] + dirv * step
                    pts[j] = pts[j] - dirv * step
        if relaxed:
            break
    return pts


def _enforce(points, normal, axis, centre):
    pts = [_clamp_offset(p, normal, centre) for p in points]
    if _min_sep(pts) >= 1.1 * MIN_SEP_M:
        return pts
    pts = _separate(pts, axis, SEP_TARGET_M)
    pts = [_clamp_offset(p, normal, centre) for p in pts]
    if _min_sep(pts) >= 1.1 * MIN_SEP_M:
        return pts
    base = _clamp_offset(np.mean(np.asarray(pts, dtype=float), axis=0), normal, centre)
    k = len(pts)
    step = max(SEP_TARGET_M, 2.0 * MIN_SEP_M)
    line = [_clamp_offset(base + axis * (step * (i - 0.5 * (k - 1))), normal, centre)
            for i in range(k)]
    if _min_sep(line) >= 1.1 * MIN_SEP_M:
        return line
    return [base + axis * (1.5 * MIN_SEP_M * s) for s in (-1.0, 1.0)]


def _probe_count(diag):
    if diag >= 0.14:
        return 4
    if diag >= 0.07:
        return 3
    return 2


def _cells(pts, u, v, centre, cell):
    """Occupied grid cells -> (3D cell means, 2D centres)."""
    x = (pts - centre) @ u
    y = (pts - centre) @ v
    lo_x, hi_x = float(x.min()), float(x.max())
    lo_y, hi_y = float(y.min()), float(y.max())
    nx = int(math.floor((hi_x - lo_x) / cell)) + 1
    ny = int(math.floor((hi_y - lo_y) / cell)) + 1
    while nx * ny > MAX_CELLS:
        cell *= 1.5
        nx = int(math.floor((hi_x - lo_x) / cell)) + 1
        ny = int(math.floor((hi_y - lo_y) / cell)) + 1
    idx = np.clip(((x - lo_x) / cell).astype(int), 0, max(nx - 1, 0))
    idy = np.clip(((y - lo_y) / cell).astype(int), 0, max(ny - 1, 0))
    key = idx * max(ny, 1) + idy
    means = []
    centres = []
    for k in np.unique(key):
        sel = key == k
        if int(sel.sum()) < 1:
            continue
        means.append(pts[sel].mean(axis=0))
        centres.append((float(x[sel].mean()), float(y[sel].mean())))
    return means, centres


def _greedy_cover(pts, cands, count):
    if not cands:
        return []
    dist = np.linalg.norm(pts[None, :, :] - np.asarray(cands)[:, None, :], axis=2)
    covered = np.zeros(pts.shape[0], dtype=bool)
    chosen = []
    used = set()
    for _ in range(count):
        best = None
        for index in range(len(cands)):
            if index in used:
                continue
            if chosen:
                gap = min(float(np.linalg.norm(cands[index] - cands[c]))
                          for c in chosen)
                if gap < SEP_TARGET_M:
                    continue
            else:
                gap = float("inf")
            gain = int(np.sum((~covered) & (dist[index] <= SUPPORT_R_M)))
            key = (gain, gap)
            if best is None or key > best[0]:
                best = (key, index)
        if best is None:
            break
        index = best[1]
        used.add(index)
        chosen.append(index)
        covered |= dist[index] <= SUPPORT_R_M
    if len(chosen) < 2:
        for index in np.argsort([-float(np.min(dist[i])) for i in range(len(cands))]):
            if int(index) in used:
                continue
            used.add(int(index))
            chosen.append(int(index))
            if len(chosen) >= 2:
                break
    return [cands[i] for i in chosen]


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("input is not a decoded get_object_pose context")
        pts = _cloud(data.get("surface_points_world"))
        if pts is None:
            return _abstain("no usable segmented world point cloud")
        obb_quat = _vector(data.get("observed_obb_quaternion_wxyz"), 4)
        obb_extent = _vector(data.get("observed_obb_extent_m"), 3)

        centre = pts.mean(axis=0)
        center_med = _geometric_median(pts)
        tls_normal, sing = _tls_about(pts, center_med)
        if tls_normal is None or sing is None:
            return _abstain("point-cloud decomposition failed")
        if float(sing[0]) < 1e-6 or float(sing[1]) < 1e-5:
            return _abstain("point cloud collapses to a point or a line")
        if float(sing[2]) > PLANARITY_LIMIT * max(float(sing[1]), 1e-12):
            return _abstain("cloud is too volumetric to support one contact plane")

        residual_tls = np.abs((pts - centre) @ tls_normal)
        robust_tls = float(np.median(residual_tls))
        normal = tls_normal
        source = "geometric-median TLS axis"
        thin = _obb_thin_axis(obb_quat, obb_extent) if obb_quat is not None else None
        if thin is not None:
            if float(thin @ tls_normal) < 0.0:
                thin = -thin
            robust_obb = float(np.median(np.abs((pts - centre) @ thin)))
            if robust_obb < robust_tls - 1e-9:
                normal = thin
                robust_tls = robust_obb
                source = "observed OBB thin axis"
        normal = _outward(normal)
        if normal is None:
            return _abstain("no finite plane normal")

        u, v = _in_plane_basis(pts, normal)
        if u is None:
            return _abstain("no in-plane basis")

        rms = math.sqrt(float(np.mean(((pts - centre) @ normal) ** 2)))

        x = (pts - centre) @ u
        y = (pts - centre) @ v
        lo_u, hi_u = float(np.percentile(x, 5.0)), float(np.percentile(x, 95.0))
        lo_v, hi_v = float(np.percentile(y, 5.0)), float(np.percentile(y, 95.0))
        diag = math.hypot(hi_u - lo_u, hi_v - lo_v)
        count = min(4, max(2, _probe_count(diag)))
        cell = min(0.08, max(0.03, diag / 5.0))

        cands, _centres = _cells(pts, u, v, centre, cell)
        picks = _greedy_cover(pts, cands, count)
        if len(picks) < 2:
            picked = [int(np.argmin(np.linalg.norm(pts - centre, axis=1)))]
            far = int(np.argmax(np.linalg.norm(pts - pts[picked[0]], axis=1)))
            picks = [pts[picked[0]], pts[far]]
        positions = _enforce(picks, normal, u, centre)

        finger = _finger_axis(normal, u)
        quat = _orientation(normal, finger)
        if quat is None:
            return _abstain("no finite probe orientation")

        probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                   "quaternion_xyzw": quat.copy()} for p in positions[:4]]
        offsets = [abs(float((p["position_world"] - centre) @ normal)) for p in probes]
        reason = ("robust_axis_grid_cover: %d probes on a %s plane (rms %.3f m, "
                  "footprint %.2f x %.2f m, cell %.3f m); min separation %.3f m, "
                  "max plane offset %.3f m"
                  % (len(probes), source, rms, abs(hi_u - lo_u), abs(hi_v - lo_v),
                     cell, _min_sep(positions), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

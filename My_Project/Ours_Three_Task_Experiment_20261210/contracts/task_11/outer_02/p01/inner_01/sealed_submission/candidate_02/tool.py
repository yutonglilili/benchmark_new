"""Candidate 02 - OBB-seeded least-trimmed-squares plane + OBB-grid stratified ladder.

Decision method
---------------
* Plane: least-trimmed squares (LTS).  Several deterministic seed normals are
  tried: the three axes of the supplied partial-view OBB quaternion, the three
  world axes, and the whole-cloud total-least-squares normal.  From every seed
  LTS repeatedly refits the total-least-squares plane of the h = 55 % smallest
  residual points until the plane stops moving, so one small facet can win
  without a random hypothesis stream.  The seed whose trimmed consensus has the
  most points inside the 20 mm tolerance (30 mm when the first pass is too
  thin), and inside which the measured band still spans enough in-plane
  distance to host a ladder, is kept.  The declared plane is the LTS refit, so
  the normal comes from a hard trimmed subset rather than from all points.
* Outward sign: both signs of the plane are scored against the observed cloud;
  the sign with fewer points beyond the contact plane on the declared outward
  side (the published ranking metric) wins, ties fall back to the narrower
  forward residual tail and then to the sign that points away from the OBB
  centre.
* Ladder: OBB-aligned stratified grid.  The two OBB axes with the largest
  in-plane component (Gram-Schmidt orthogonalised) define a 3x3 grid over the
  measured band's in-plane box.  The best supported cell supplies the first
  probe, further probes are the cell representatives that are farthest from
  the already chosen ones among cells with at least a fifth of the best cell's
  support, and a deterministic maximin fill over measured band points tops the
  ladder up.  Every probe is a measured cloud point, so it is a contact point
  on the observed surface rather than reconstructed geometry.
* All probes are projected onto the common plane through probes[0] normal to
  the declared outward normal (plane offset exactly zero) and one common Lift2
  orientation is used: +X = -outward_normal, +Y = in-plane world +Z (the
  principal in-plane axis when world +Z is nearly parallel to the normal),
  +Z = +X cross +Y, quaternion XYZW, gripper_center reference point.

Abstention: null normal and null ladder when the cloud is missing, non-finite,
not three points, collapsed to a point/line, when no trimmed plane consensus
reaches 12 % of the points, or when fewer than two measured coplanar points can
be separated by the declared 0.03125 m.
"""

import base64
import io
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.050
PLANE_TOL_M = 0.03125
SLAB_TRIES = (0.020, 0.030)
TOL_TRIES = (0.020, 0.030)
TRIM_FRAC = 0.55
MIN_CONSENSUS_FRAC = 0.12
LTS_ITERS = 30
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
    extent = _field(data, "obb_extent_m", "observed_obb_extent_m")
    return axes, extent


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


def _lts(points, seed):
    n = points.shape[0]
    h = max(3, int(math.ceil(TRIM_FRAC * n)))
    centre = points.mean(axis=0)
    normal = _unit(seed)
    if normal is None:
        return None
    for _ in range(LTS_ITERS):
        resid = np.abs((points - centre) @ normal)
        keep = np.argsort(resid, kind="stable")[:h]
        fit = _tls(points[keep])
        if fit is None:
            return None
        centre_new, normal_new = fit
        if float(normal_new @ normal) < 0.0:
            normal_new = -normal_new
        moved = float(np.linalg.norm(centre_new - centre)) + float(np.linalg.norm(normal_new - normal))
        centre, normal = centre_new, normal_new
        if moved < 1e-12:
            break
    resid = np.abs((points - centre) @ normal)
    trimmed = np.sort(resid)[:h]
    scale = float(math.sqrt(float(np.mean(trimmed ** 2))))
    return centre, normal, scale


def _inplane_basis(points, normal, axes):
    """Prefer the two OBB axes with the largest in-plane component."""
    ranked = []
    for axis in axes:
        flat = axis - normal * float(axis @ normal)
        nrm = float(np.linalg.norm(flat))
        ranked.append((nrm, axis))
    ranked.sort(key=lambda item: -item[0])
    basis = []
    for nrm, _axis in ranked:
        if nrm < 0.35:
            continue
        cand = _unit(_axis - normal * float(_axis @ normal))
        if cand is None:
            continue
        for prev in basis:
            cand = cand - prev * float(cand @ prev)
            cand = _unit(cand)
            if cand is None:
                break
        if cand is None:
            continue
        if any(abs(float(cand @ prev)) > 0.95 for prev in basis):
            continue
        basis.append(cand)
        if len(basis) == 2:
            break
    if len(basis) < 2:
        centred = points - points.mean(axis=0)
        flat = centred - np.outer(centred @ normal, normal)
        try:
            _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
        except np.linalg.LinAlgError:
            return None, None
        if sing.size < 3 or not np.all(np.isfinite(sing)):
            return None, None
        u = _unit(np.asarray(vt[0], dtype=float) - normal * float(vt[0] @ normal))
        if u is None:
            return None, None
        v = _unit(np.cross(normal, u))
        if v is None:
            return None, None
        return u, v
    u = basis[0]
    if len(basis) == 1:
        v = _unit(np.cross(normal, u))
    else:
        v = _unit(basis[1] - u * float(basis[1] @ u))
    if v is None:
        return None, None
    return u, v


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


def _spread(xy):
    """Reach of a 2-D point set, bounded by twice its radius about the centroid.

    Using the radius instead of every pairwise distance keeps the cost linear in
    the number of measured points for large clouds.
    """
    if xy.shape[0] < 2:
        return 0.0
    centred = xy - xy.mean(axis=0)
    return 2.0 * float(np.max(np.linalg.norm(centred, axis=1)))


def _grid_ladder(pool, normal, axes, target):
    u, v = _inplane_basis(pool, normal, axes)
    if u is None:
        return None, None
    ref = pool.mean(axis=0)
    xy = np.column_stack([(pool - ref) @ u, (pool - ref) @ v])
    lo = np.percentile(xy, 2.0, axis=0)
    hi = np.percentile(xy, 98.0, axis=0)
    span = np.maximum(hi - lo, 0.01)
    cells = []
    for iu in range(3):
        for iv in range(3):
            a0 = lo[0] + span[0] * iu / 3.0
            a1 = lo[0] + span[0] * (iu + 1) / 3.0
            b0 = lo[1] + span[1] * iv / 3.0
            b1 = lo[1] + span[1] * (iv + 1) / 3.0
            mask = ((xy[:, 0] >= a0) & (xy[:, 0] <= a1) &
                    (xy[:, 1] >= b0) & (xy[:, 1] <= b1))
            count = int(np.sum(mask))
            if count < 1:
                continue
            centroid = np.array([0.5 * (a0 + a1), 0.5 * (b0 + b1)])
            idx = np.flatnonzero(mask)
            near = idx[int(np.argmin(np.linalg.norm(xy[idx] - centroid, axis=1)))]
            cells.append((count, near, xy[near].copy()))
    if not cells:
        return None, None
    cells.sort(key=lambda item: (-item[0], item[1]))
    top = cells[0][0]
    chosen = [cells[0][1]]
    floor = max(1, int(math.ceil(0.2 * top)))
    while len(chosen) < target:
        pick = None
        for count, idx, coords in cells:
            if count < floor or idx in chosen:
                continue
            gap = min(float(np.linalg.norm(coords - xy[j])) for j in chosen)
            if gap < SEP_TARGET_M:
                continue
            key = (-gap, -count, idx)
            if pick is None or key < pick[0]:
                pick = (key, idx)
        if pick is None:
            break
        chosen.append(pick[1])
    if len(chosen) < target:
        while len(chosen) < target:
            stacked = xy[chosen]
            gap = np.min(np.linalg.norm(xy[:, None, :] - stacked[None, :, :], axis=2), axis=1)
            j = int(np.argmax(gap))
            if float(gap[j]) < SEP_TARGET_M:
                break
            chosen.append(j)
    if len(chosen) < 2:
        return None, None
    return [pool[j].copy() for j in chosen], u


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

        obb_axes, _extent = _obb_axes(data)
        seeds = list(obb_axes)
        for axis in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]),
                     np.array([0.0, 0.0, 1.0])):
            seeds.append(axis)
        global_fit = _tls(sub)
        if global_fit is not None:
            seeds.append(global_fit[1])

        best = None
        tol_used = TOL_TRIES[0]
        for tol in TOL_TRIES:
            tol_used = tol
            for seed in seeds:
                fit = _lts(sub, seed)
                if fit is None:
                    continue
                plane_centre, plane_normal, scale = fit
                resid = np.abs((sub - plane_centre) @ plane_normal)
                mask = resid <= tol
                count = int(np.sum(mask))
                if count < 3:
                    continue
                basis_u, basis_v = _inplane_basis(sub[mask], plane_normal, obb_axes)
                spread = 0.0
                if basis_u is not None:
                    band = sub[mask]
                    spread = _spread(np.column_stack([(band - band.mean(axis=0)) @ basis_u,
                                                      (band - band.mean(axis=0)) @ basis_v]))
                usable = spread >= 0.045
                key = (0 if usable else 1, -count, scale)
                if best is None or key < best[0]:
                    best = (key, plane_centre, plane_normal, count, tol)
            if best is not None and float(best[3]) >= max(3.0, MIN_CONSENSUS_FRAC * sub.shape[0]):
                break
        if best is None:
            return _abstain("no trimmed plane consensus supported by the observed cloud")
        _key, plane_centre, plane_normal, count, tol_used = best
        if float(count) < max(3.0, MIN_CONSENSUS_FRAC * sub.shape[0]):
            return _abstain("no dominant trimmed plane consensus in the cloud")

        obb_centre = _field(data, "obb_center_world", "observed_obb_center_world")
        pool = None
        band_resid = None
        for slab in SLAB_TRIES:
            resid = (pts - plane_centre) @ plane_normal
            mask = np.abs(resid) <= slab
            if int(np.sum(mask)) >= 2:
                pool = pts[mask]
                band_resid = float(np.mean(resid[mask]))
                break
        if pool is None:
            resid = np.abs((pts - plane_centre) @ plane_normal)
            keep = np.argsort(resid, kind="stable")[:max(2, min(12, pts.shape[0]))]
            pool = pts[keep]
            band_resid = float(np.mean((pool - plane_centre) @ plane_normal))
        if pool.shape[0] < 2:
            return _abstain("fewer than two measured coplanar contact candidates")

        anchor = pool.mean(axis=0)
        if int(np.sum(np.abs((pts - plane_centre) @ plane_normal) <= SLAB_TRIES[0])) >= 4:
            tight = pts[np.abs((pts - plane_centre) @ plane_normal) <= SLAB_TRIES[0]]
            anchor = tight[int(np.argmin(np.sum((tight - tight.mean(axis=0)) ** 2, axis=1)))].copy()
        normal = _orient(pts, plane_normal, anchor, obb_centre)
        if _unit(normal) is None:
            return _abstain("no finite plane normal")

        target = 4 if _spread(np.column_stack([(pool - pool.mean(axis=0)) @ normal,
                                               np.zeros(pool.shape[0])])) >= 0.14 else 3
        ladder = _grid_ladder(pool, normal, obb_axes, target)
        if ladder is None and target > 2:
            target = 2
            ladder = _grid_ladder(pool, normal, obb_axes, target)
        if ladder is None:
            positions, axis_hint = _widest_pair(pool), None
        else:
            positions, axis_hint = ladder
        if positions is None or len(positions) < 2:
            positions, axis_hint = _widest_pair(pool), None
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
        reason = ("obb_seeded_lts: %d/%d points inside %.3f m of the trimmed plane "
                  "(scale %.4f m); %d measured probes, min separation %.3f m, "
                  "max plane offset %.4f m; TCP +X = -outward"
                  % (int(count), int(sub.shape[0]), tol_used, float(best[0][2]),
                     len(probes), _min_sep(keep), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

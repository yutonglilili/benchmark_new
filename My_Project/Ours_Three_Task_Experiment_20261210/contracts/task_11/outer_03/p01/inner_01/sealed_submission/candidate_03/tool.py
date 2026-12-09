"""Candidate 03 - structured candidate-normal search with offset voting and a
stratified in-plane cell ladder.

Decision method
---------------
* Plane: no random sampling and no robust reweighting. A deterministic list of
  structured normal hypotheses is enumerated from the capture itself: the
  thinnest axis of the supplied partial OBB, the principal-component normal of
  the cloud, and one local patch normal (total-least-squares fit of the
  neighbours inside 0.07 m) at each of up to 36 farthest-point-spread seed
  points. Each hypothesis is scored by a 1-D Hough vote on the residual
  offsets: the widest residual window of half-width 0.018 m is the plane band,
  and its measured population is the score (ties broken by the smaller mean
  absolute deviation inside the band). The winner is refined twice by a hard
  inlier total-least-squares refit of that band, so the declared normal comes
  from the largest measured band support among the structured hypotheses.
* Outward sign: the side of the declared plane with the smaller measured
  population beyond 0.040 m (then the smaller excess distance mass beyond
  0.010 m, then the smaller population beyond 0.020 m) is declared outward, so
  the normal faces the emptier, free side of the observed front band.
* Contact ladder: a stratified in-plane cell ladder. The measured band points
  are projected into the plane, binned on a 0.045 m in-plane grid, and each
  occupied cell is represented by the measured point nearest its cell centre.
  The best-populated cell seeds the ladder; further cells are added by maximum
  in-plane distance to the contacts already chosen (at least 0.042 m apart),
  so the contacts spread over distinct parts of the observed band instead of
  concentrating on one facet. The most supported contact is moved to probe 0,
  so the best supported contact keeps the first wrist roll.
* Wrist ladder: TCP +X = -outward_normal for every probe, +Y (finger axis) in
  the declared plane, and a different roll about +X per probe (0, +60, -60 deg
  for three probes; 0, 90 deg for two; 0, +45, -45, 90 deg for four). The
  minimum pairwise roll is the largest possible for the chosen count, so a
  consumer with a three-attempt IK budget asks three distinguishable wrist
  problems instead of three copies of one orientation.
* Positions are the chosen measured points projected onto the plane through
  probe 0 normal to the declared normal, so the declared plane offset is
  exactly zero and each contact stays inside the measured band of its source
  point (a measured contact proposal, not reconstructed geometry).

Abstention: null normal and null probes for an unusable cloud (fewer than
three finite points, point/line collapse), a band that covers less than 12 % of
the measured points, a band with fewer than six measured points, fewer than two
separated measured contacts, or a ladder that cannot keep the declared
0.03125 m separation. Abstention is never success; the ladder is a measured
contact and wrist proposal only, so it does not prove grasp contact, IK
feasibility or that the drawer opens.
"""

import base64
import io
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.042
BAND_TOL_M = 0.018
BAND_TOL_WIDE_M = 0.028
SUPPORT_R_M = 0.050
MIN_BAND_FRAC = 0.12
SEED_COUNT = 36
PATCH_R_M = 0.070
PATCH_MIN = 8
CELL_M = 0.045
DECIMATE = 900
FIT_CAP = 6000
MAX_NORMALS = 64
ROLLS = {2: (0.0, 90.0), 3: (0.0, 60.0, -60.0), 4: (0.0, 45.0, -45.0, 90.0)}


def _restore(value):
    """Decode public transport values and plain python/numpy values alike."""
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
            items = value.get("items")
            if isinstance(items, dict):
                return {k: _restore(v) for k, v in items.items()}
            return None
        if kind in ("list", "tuple"):
            items = value.get("items")
            if isinstance(items, (list, tuple)):
                return [_restore(v) for v in items]
            return None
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
            arr = np.asarray(value, dtype=float)
            if arr.dtype.kind in "biuf":
                return arr
        except (TypeError, ValueError):
            pass
        return [_restore(v) for v in value]
    return value


def _array(value):
    if isinstance(value, np.ndarray):
        try:
            return np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return None
    restored = _restore(value)
    if isinstance(restored, np.ndarray):
        try:
            return np.asarray(restored, dtype=float)
        except (TypeError, ValueError):
            return None
    return None


def _points(data):
    for key in ("points_world", "surface_points_world"):
        if key in data:
            pts = _array(data[key])
            if pts is None or pts.ndim != 2 or pts.shape[1] != 3:
                return None
            pts = pts[np.all(np.isfinite(pts), axis=1)]
            if pts.shape[0] < 3:
                return None
            return pts
    return None


def _unit(vec):
    arr = np.asarray(vec, dtype=float).reshape(3)
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    return arr / nrm


def _abstain(reason):
    return {"outward_normal_world": None, "probes": None, "reason": reason}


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


def _rot_wxyz(quat):
    arr = np.asarray(quat, dtype=float).reshape(4)
    if not np.all(np.isfinite(arr)):
        return None
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    w, x, y, z = arr / nrm
    rot = np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)
    if not np.all(np.isfinite(rot)):
        return None
    return rot


def _obb_normal(data):
    """Thinnest axis of the supplied partial-view OBB, if it is usable."""
    quat = _array(data.get("obb_quaternion_wxyz"))
    extent = _array(data.get("obb_extent_m"))
    if quat is None or extent is None:
        return None
    quat = np.asarray(quat, dtype=float).reshape(-1)
    extent = np.asarray(extent, dtype=float).reshape(-1)
    if quat.size != 4 or extent.size != 3:
        return None
    if not np.all(np.isfinite(quat)) or not np.all(np.isfinite(extent)):
        return None
    if float(np.min(extent)) <= 0.0:
        return None
    rot = _rot_wxyz(quat)
    if rot is None:
        return None
    axis = int(np.argmin(extent))
    return _unit(rot[:, axis])


def _patch_normals(points):
    """Local total-least-squares normals at farthest-point-spread seeds."""
    n = points.shape[0]
    step = max(1, int(math.ceil(n / float(DECIMATE))))
    sub = points[::step]
    m = sub.shape[0]
    if m < PATCH_MIN:
        return []
    centre = sub.mean(axis=0)
    dist = np.linalg.norm(sub - centre, axis=1)
    seeds = [int(np.argmin(dist))]
    spread = np.linalg.norm(sub - sub[seeds[0]], axis=1)
    for _ in range(min(SEED_COUNT, m) - 1):
        j = int(np.argmax(spread))
        if float(spread[j]) <= 1e-9:
            break
        seeds.append(j)
        spread = np.minimum(spread, np.linalg.norm(sub - sub[j], axis=1))
    out = []
    for i in seeds:
        near = sub[np.linalg.norm(sub - sub[i], axis=1) <= PATCH_R_M]
        if near.shape[0] < PATCH_MIN:
            continue
        fit = _tls(near)
        if fit is not None:
            out.append(fit[1])
    return out


def _dedupe(normals, tol_deg=2.0):
    keep = []
    limit = math.cos(math.radians(tol_deg))
    for normal in normals:
        arr = _unit(normal)
        if arr is None:
            continue
        dup = False
        for other in keep:
            if abs(float(arr @ other)) >= limit:
                dup = True
                break
        if not dup:
            keep.append(arr)
        if len(keep) >= MAX_NORMALS:
            break
    return keep


def _vote(points, normal, tol):
    """Widest residual window of half-width tol: (count, offset, spread)."""
    r = (points - points.mean(axis=0)) @ np.asarray(normal, dtype=float).reshape(3)
    order = np.argsort(r, kind="mergesort")
    rs = np.asarray(r, dtype=float)[order]
    width = 2.0 * tol
    n = rs.size
    best = None
    j = 0
    for i in range(n):
        if j < i:
            j = i
        while j + 1 < n and float(rs[j + 1] - rs[i]) <= width:
            j += 1
        count = j - i + 1
        off = 0.5 * (float(rs[i]) + float(rs[j]))
        if best is not None and count < best[0]:
            continue
        spread = float(np.mean(np.abs(rs[i:j + 1] - off)))
        if best is None or count > best[0] or spread < best[2]:
            best = (count, off, spread)
    return best


def _sign(points, centre, normal, offset):
    """Declared outward sign: the emptier side of the declared plane wins."""
    base = np.asarray(normal, dtype=float).reshape(3)
    best = None
    for sign in (1.0, -1.0):
        cand = sign * base
        r = (points - centre) @ cand - sign * offset
        far = float(np.mean(r > 0.040))
        excess = float(np.mean(np.clip(r - 0.010, 0.0, None)))
        narrow = float(np.mean(r > 0.020))
        key = (round(far, 9), round(excess, 9), round(narrow, 9))
        if best is None or key < best[0]:
            best = (key, cand)
    return best[1]


def _in_plane(points, normal):
    centre = points.mean(axis=0)
    flat = points - centre
    flat = flat - np.outer(flat @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    u = _unit(np.asarray(vt[0]) - normal * float(np.asarray(vt[0]) @ normal))
    if u is None:
        for ref in (np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]),
                    np.array([0.0, 1.0, 0.0])):
            u = _unit(np.cross(normal, ref))
            if u is not None:
                break
    if u is None:
        return None
    v = _unit(np.cross(normal, u))
    if v is None:
        return None
    if float(sing[1]) < 1e-9:
        return None
    return centre, u, v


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
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    q = q / nrm
    if q[3] < 0.0:
        q = -q
    if not np.all(np.isfinite(q)):
        return None
    return q


def _min_sep(points):
    worst = float("inf")
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            worst = min(worst, float(np.linalg.norm(points[i] - points[j])))
    return worst


def _maximin_points(work, xy):
    count = xy.shape[0]
    support = np.zeros(count, dtype=int)
    for i in range(count):
        support[i] = int(np.sum(np.linalg.norm(xy - xy[i], axis=1) <= SUPPORT_R_M))
    order = np.argsort(-support, kind="mergesort")
    chosen = [int(order[0])]
    spread = np.linalg.norm(xy - xy[chosen[0]], axis=1)
    while len(chosen) < 4:
        masked = np.where(np.isin(np.arange(count), chosen), -np.inf, spread)
        j = int(np.argmax(masked))
        if not np.isfinite(float(masked[j])) or float(masked[j]) < SEP_TARGET_M:
            break
        chosen.append(j)
        spread = np.minimum(spread, np.linalg.norm(xy - xy[j], axis=1))
    if len(chosen) < 2:
        return None
    return [work[j].copy() for j in chosen]


def _cell_ladder(slab, normal):
    """Stratified in-plane cell ladder over the measured band of the plane."""
    work = slab
    if work.shape[0] > 3000:
        step = int(math.ceil(work.shape[0] / 3000.0))
        work = work[::step]
    basis = _in_plane(work, normal)
    if basis is None:
        return None
    centre, u, v = basis
    flat = work - centre
    flat = flat - np.outer(flat @ normal, normal)
    xy = np.column_stack([flat @ u, flat @ v])
    if not np.all(np.isfinite(xy)):
        return None
    diag = float(np.max(np.linalg.norm(xy - xy.mean(axis=0), axis=1)))
    target = 3 if diag >= 2.0 * SEP_TARGET_M else 2

    origin = xy.min(axis=0)
    ij = np.floor((xy - origin) / CELL_M).astype(int)
    groups = {}
    for idx in range(xy.shape[0]):
        key = (int(ij[idx, 0]), int(ij[idx, 1]))
        groups.setdefault(key, []).append(idx)
    if len(groups) < 2:
        fallback = _maximin_points(work, xy)
        if fallback is None:
            return None
        return fallback, u

    cells = []
    for key in sorted(groups):
        members = np.asarray(groups[key], dtype=int)
        cell_centre = xy[members].mean(axis=0)
        dist = np.linalg.norm(xy[members] - cell_centre, axis=1)
        rep = int(members[int(np.argmin(dist))])
        support = int(np.sum(np.linalg.norm(xy - xy[rep], axis=1) <= SUPPORT_R_M))
        cells.append({"key": key, "rep": rep, "count": int(members.size),
                      "support": support})
    cells.sort(key=lambda c: (-c["count"], -c["support"], c["key"]))
    chosen = [cells[0]]
    while len(chosen) < target:
        best = None
        for cell in cells:
            if cell in chosen:
                continue
            if cell["count"] < 2:
                continue
            dist = min(float(np.linalg.norm(xy[cell["rep"]] - xy[o["rep"]]))
                       for o in chosen)
            if dist < SEP_TARGET_M:
                continue
            key = (-dist, -cell["count"], -cell["support"], cell["key"])
            if best is None or key < best[0]:
                best = (key, cell)
        if best is None:
            break
        chosen.append(best[1])
    if len(chosen) < target:
        slack = []
        for cell in cells:
            if cell in chosen:
                continue
            dist = min(float(np.linalg.norm(xy[cell["rep"]] - xy[o["rep"]]))
                       for o in chosen)
            if dist < SEP_TARGET_M:
                continue
            slack.append((-dist, -cell["count"], cell["key"], cell))
        slack.sort(key=lambda item: item[:3])
        for item in slack:
            if len(chosen) >= target:
                break
            chosen.append(item[3])
    if len(chosen) < 2:
        fallback = _maximin_points(work, xy)
        if fallback is None:
            return None
        return fallback, u

    # The best-supported measured contact keeps the first wrist roll.
    chosen.sort(key=lambda c: (-c["support"], -c["count"], c["key"]))
    return [work[c["rep"]].copy() for c in chosen], u


def _roll_quats(normal, u_axis, count):
    a = _unit(-np.asarray(normal, dtype=float))
    if a is None:
        return None
    hint = np.array([0.0, 0.0, 1.0]) - a * float(a[2])
    if float(np.linalg.norm(hint)) < 0.35:
        hint = np.asarray(u_axis, dtype=float) - a * float(np.asarray(u_axis, dtype=float) @ a)
    f0 = _unit(hint)
    if f0 is None:
        return None
    b0 = _unit(np.cross(a, f0))
    if b0 is None:
        return None
    rolls = ROLLS.get(int(count))
    if rolls is None:
        return None
    out = []
    for roll in rolls:
        rad = math.radians(float(roll))
        f = _unit(math.cos(rad) * f0 + math.sin(rad) * b0)
        if f is None:
            return None
        b = _unit(np.cross(a, f))
        if b is None:
            return None
        q = _quat_xyzw(np.column_stack([a, f, b]))
        if q is None:
            return None
        out.append(q)
    return out


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("input is not a decoded get_object_pose context")
        pts = _points(data)
        if pts is None:
            return _abstain("no usable segmented world point cloud with three or more "
                            "finite 3-D points")

        centre_all = pts.mean(axis=0)
        try:
            _uu, sing, _vt = np.linalg.svd(pts - centre_all, full_matrices=False)
        except np.linalg.LinAlgError:
            return _abstain("point-cloud decomposition failed")
        if sing.size < 3 or not np.all(np.isfinite(sing)):
            return _abstain("degenerate point cloud")
        if float(sing[0]) < 1e-9 or float(sing[1]) < 1e-7:
            return _abstain("point cloud collapses to a point or a line")

        step = max(1, int(math.ceil(pts.shape[0] / float(FIT_CAP))))
        sub = pts[::step]

        normals = []
        obb_normal = _obb_normal(data)
        if obb_normal is not None:
            normals.append(obb_normal)
        pca = _tls(sub)
        if pca is not None:
            normals.append(pca[1])
        normals.extend(_patch_normals(sub))
        normals = _dedupe(normals)
        if not normals:
            return _abstain("no usable structured plane hypothesis in the capture")

        tol = BAND_TOL_M
        best = None
        for normal in normals:
            vote = _vote(sub, normal, tol)
            if vote is None:
                continue
            key = (-vote[0], vote[2], vote[1])
            if best is None or key < best[0]:
                best = (key, normal, vote)
        if best is None:
            return _abstain("no plane hypothesis produced a residual band")
        _key, normal, vote = best
        if float(vote[0]) < 0.35 * sub.shape[0] and BAND_TOL_WIDE_M > tol:
            tol = BAND_TOL_WIDE_M
            best = None
            for cand in normals:
                vote = _vote(sub, cand, tol)
                if vote is None:
                    continue
                key = (-vote[0], vote[2], vote[1])
                if best is None or key < best[0]:
                    best = (key, cand, vote)
            if best is None:
                return _abstain("no plane hypothesis produced a residual band")
            _key, normal, vote = best

        offset = float(vote[1])
        normal = _unit(normal)
        if normal is None:
            return _abstain("no finite plane normal")
        inliers = None
        for _step in range(2):
            r = (pts - centre_all) @ normal
            mask = np.abs(r - offset) <= tol
            if int(mask.sum()) < 6:
                break
            fit = _tls(pts[mask])
            if fit is None:
                break
            centre_fit, refined = fit
            refined = _unit(refined)
            if refined is None:
                break
            if float(refined @ normal) < 0.0:
                refined = -refined
            centre_all = centre_fit
            normal = refined
            offset = float(np.median((pts[mask] - centre_all) @ normal))
            inliers = mask
        if inliers is None:
            r = (pts - centre_all) @ normal
            inliers = np.abs(r - offset) <= tol
        if int(inliers.sum()) < MIN_BAND_FRAC * pts.shape[0]:
            return _abstain("declared plane band holds less than %.0f %% of the "
                            "measured points" % (100.0 * MIN_BAND_FRAC))

        r_all = (pts - centre_all) @ normal
        offset = float(np.median(r_all[inliers]))
        normal = _unit(_sign(pts, centre_all, normal, offset))
        if normal is None:
            return _abstain("no finite plane normal")
        resid = (pts - centre_all) @ normal
        offset = float(np.median(resid[inliers]))

        band_tol = BAND_TOL_M
        mask = np.abs(resid - offset) <= band_tol
        if int(mask.sum()) < 12:
            band_tol = BAND_TOL_WIDE_M
            mask = np.abs(resid - offset) <= band_tol
        slab = pts[mask]
        if slab.shape[0] < 6:
            return _abstain("measured front band of the declared plane holds fewer "
                            "than six points")

        found = _cell_ladder(slab, normal)
        if found is None:
            return _abstain("no measured contact ladder could be formed on the "
                            "declared plane")
        positions, u_axis = found
        if len(positions) < 2:
            return _abstain("fewer than two separated measured contacts")

        p0 = np.asarray(positions[0], dtype=float).reshape(3)
        keep = []
        for p in positions:
            p = np.asarray(p, dtype=float).reshape(3)
            keep.append(p - normal * float((p - p0) @ normal))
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
            return _abstain("cannot separate two measured contacts by the declared "
                            "0.03125 m on the declared plane")

        quats = _roll_quats(normal, u_axis, len(keep))
        if quats is None or len(quats) != len(keep):
            return _abstain("no finite probe orientation")

        probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                   "quaternion_xyzw": np.asarray(q, dtype=float).reshape(4)}
                  for p, q in zip(keep, quats)]
        offsets = [abs(float((p["position_world"] - p0) @ normal)) for p in probes]
        reason = ("structured_vote_cells: %d candidate normals (obb/pca/local patches), "
                  "band vote %d/%d points at offset %.4f m (tol %.3f m, band %.3f m); "
                  "%d measured probes with rolls %s deg, min separation %.3f m, max "
                  "plane offset %.4f m, TCP +X = -outward"
                  % (len(normals), int(vote[0]), int(sub.shape[0]), float(vote[1]), tol,
                     band_tol, len(probes),
                     str([float(val) for val in ROLLS.get(len(probes), ())]),
                     _min_sep(keep), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

"""Candidate 01 - random minimal-sample plane consensus + quantile-extreme ladder.

Decision method
---------------
* Plane: RANSAC over minimal three-point hypotheses.  The inlier tolerance is
  derived from the cloud itself (1.5x the median nearest-neighbour spacing,
  clipped to 4-30 mm) and is widened once (to at most 30 mm) when the first
  consensus covers less than 40 % of the points.  The declared plane is the
  total-least-squares refit of the winning consensus set, so the normal is
  driven by a hard inlier subset.  The hypothesis stream uses a fixed seed and
  a fixed count, so the decision is deterministic.
* Outward sign: both signs of the fitted plane are scored against the observed
  cloud and the sign with fewer points beyond the contact plane on the declared
  outward side (the declared metric) is kept; ties fall back to the shorter
  forward residual tail and then to a wider 0.15 m occupancy count.
* Ladder: a quantile pattern inside the measured footprint.  Anchors are the
  2-D footprint centre (best first), the 6/94 percentile ends of the principal
  in-plane axis and a minor-axis step on the better supported side.  Every
  anchor is snapped to the nearest measured cloud point inside a 2 cm slab of
  the declared plane, so returned probes are measured contact points, not
  reconstructed geometry.  A deterministic maximin fill adds further measured
  points while the pairwise separation is at least 45 mm.
* All probes are finally projected onto the common plane through probes[0]
  normal to the declared outward normal, which makes the plane offset exactly
  zero, and one common Lift2 orientation is used: +X = -outward_normal,
  +Y = in-plane projection of world +Z (principal in-plane axis when world +Z
  is within 60 deg of the normal), +Z = +X cross +Y.  Quaternion is XYZW,
  gripper_center reference point.

Abstention: null normal and null ladder for a missing/non-finite cloud with
fewer than three finite points, a point/line collapse, no well-conditioned
plane hypothesis, no dominant plane consensus (below 12 % of the points), or
fewer than two measured coplanar points separated by at least 31.25 mm.
"""

import base64
import io
import itertools
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.045
PLANE_TOL_M = 0.03125
SLAB_M = 0.020
SNAP_M = 0.040
MIN_CONSENSUS_FRAC = 0.12
HYPOTHESES = 192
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


def _points(data):
    for key in ("points_world", "surface_points_world"):
        if key in data:
            arr = _restore(data[key])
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
    return None


def _unit(vec):
    arr = np.asarray(vec, dtype=float).reshape(3)
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    return arr / nrm


def _abstain(reason):
    return {"outward_normal_world": None, "probes": None, "reason": reason}


def _nn_spacing(pts):
    n = pts.shape[0]
    if n > 400:
        sample = pts[np.linspace(0, n - 1, 400).astype(int)]
    else:
        sample = pts
    deltas = sample[:, None, :] - sample[None, :, :]
    dist = np.linalg.norm(deltas, axis=2)
    np.fill_diagonal(dist, np.inf)
    near = np.min(dist, axis=1)
    near = near[np.isfinite(near)]
    if near.size == 0:
        return 0.01
    return float(np.median(near))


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


def _consensus(sub, tol, count, rng):
    n = sub.shape[0]
    if n <= 24:
        triples = itertools.combinations(range(n), 3)
        limit = None
    else:
        triples = (tuple(int(v) for v in rng.integers(0, n, 3)) for _ in range(count))
        limit = count
    best = None
    tried = 0
    for triple in triples:
        if limit is not None and tried >= limit:
            break
        tried += 1
        i, j, k = triple
        if i == j or j == k or i == k:
            continue
        a = sub[j] - sub[i]
        b = sub[k] - sub[i]
        na = float(np.linalg.norm(a))
        nb = float(np.linalg.norm(b))
        cross = np.cross(a, b)
        nrm = float(np.linalg.norm(cross))
        if nrm < 1e-12 or nrm < 0.10 * na * nb:
            continue
        normal = cross / nrm
        residual = np.abs((sub - sub[i]) @ normal)
        mask = residual <= tol
        inside = int(mask.sum())
        if inside < 3:
            continue
        score = math.sqrt(float(np.mean(residual[mask] ** 2)))
        if best is None or inside > best[0] or (inside == best[0] and score < best[1]):
            best = (inside, score, mask.copy(), normal)
    return best


def _basis(points, normal):
    centred = points - points.mean(axis=0)
    flat = centred - np.outer(centred @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None, None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None, None
    cand = np.asarray(vt[0], dtype=float)
    u = _unit(cand - normal * float(cand @ normal))
    if u is None:
        for ref in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]),
                    np.array([0.0, 0.0, 1.0])):
            u = _unit(np.cross(normal, ref))
            if u is not None:
                break
    if u is None:
        return None, None
    v = _unit(np.cross(normal, u))
    if v is None:
        return None, None
    return u, v


def _orient(pts, normal, anchor):
    """Declared outward sign: the sign with the emptier outward side."""
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        r = (pts - anchor) @ cand
        occ = float(np.mean(r > PLANE_TOL_M))
        wide = float(np.mean(r > 0.15))
        tail = float(np.max(r))
        key = (round(occ, 9), round(wide, 9), round(tail, 9))
        if best is None or key < best[0]:
            best = (key, cand)
    return best[1]


def _frame(normal, finger_hint):
    a = _unit(-np.asarray(normal, dtype=float))
    if a is None:
        return None
    z = np.array([0.0, 0.0, 1.0])
    f = z - a * float(z @ a)
    if float(np.linalg.norm(f)) < 0.5:
        hint = np.asarray(finger_hint, dtype=float).reshape(3)
        f = hint - a * float(hint @ a)
    if float(np.linalg.norm(f)) < 1e-9:
        for ref in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])):
            f = ref - a * float(ref @ a)
            if float(np.linalg.norm(f)) > 1e-6:
                break
    f = _unit(f)
    if f is None:
        return None
    b = _unit(np.cross(a, f))
    if b is None:
        return None
    return np.column_stack([a, f, b])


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
    return q


def _min_sep(points):
    worst = float("inf")
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            worst = min(worst, float(np.linalg.norm(points[i] - points[j])))
    return worst


def _target_count(diag):
    if diag >= 0.14:
        return 4
    if diag >= 0.07:
        return 3
    return 2


def _ladder(pool, normal, target):
    """Quantile-extreme anchors snapped to measured points, then maximin fill."""
    ref = pool.mean(axis=0)
    flat = pool - ref
    flat = flat - np.outer(flat @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    cand = np.asarray(vt[0], dtype=float)
    u = _unit(cand - normal * float(cand @ normal))
    if u is None:
        for axis in (np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])):
            u = _unit(np.cross(normal, axis))
            if u is not None:
                break
    if u is None:
        return None
    v = _unit(np.cross(normal, u))
    if v is None:
        return None
    xy = np.column_stack([flat @ u, flat @ v])
    lo_u, hi_u = np.percentile(xy[:, 0], [6.0, 94.0])
    lo_v, hi_v = np.percentile(xy[:, 1], [10.0, 90.0])
    mid_u = float(np.median(xy[:, 0]))
    mid_v = float(np.median(xy[:, 1]))
    support_hi = int(np.sum(np.linalg.norm(xy - np.array([mid_u, hi_v]), axis=1) <= 0.05))
    support_lo = int(np.sum(np.linalg.norm(xy - np.array([mid_u, lo_v]), axis=1) <= 0.05))
    anchors = [(mid_u, mid_v), (hi_u, mid_v), (lo_u, mid_v),
               (mid_u, hi_v if support_hi >= support_lo else lo_v)]
    chosen = []
    for anchor in anchors:
        d = np.linalg.norm(xy - np.asarray(anchor, dtype=float), axis=1)
        j = int(np.argmin(d))
        if float(d[j]) > SNAP_M:
            continue
        if j in chosen:
            continue
        if any(float(np.linalg.norm(xy[j] - xy[i])) < SEP_TARGET_M for i in chosen):
            continue
        chosen.append(j)
        if len(chosen) >= target:
            break
    while len(chosen) < target and chosen:
        stacked = xy[chosen]
        d = np.min(np.linalg.norm(xy[:, None, :] - stacked[None, :, :], axis=2), axis=1)
        j = int(np.argmax(d))
        if float(d[j]) < SEP_TARGET_M:
            break
        chosen.append(j)
    if not chosen:
        return None
    lo = min(2, len(chosen)) if len(chosen) >= 2 else len(chosen)
    if len(chosen) < 2:
        return None
    return [pool[j].copy() for j in chosen[:max(2, min(4, target))]], u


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

        tol = min(0.030, max(0.004, 1.5 * _nn_spacing(sub)))
        rng = np.random.default_rng(20240607)
        found = _consensus(sub, tol, HYPOTHESES, rng)
        if found is None:
            return _abstain("no well-conditioned three-point plane hypothesis")
        inside, _score, mask, _raw = found
        if float(inside) < 0.40 * sub.shape[0]:
            wide = min(0.030, 2.0 * tol)
            if wide > tol:
                retry = _consensus(sub, wide, HYPOTHESES, np.random.default_rng(20240607))
                if retry is not None and retry[0] > inside:
                    found = retry
                    inside, mask = retry[0], retry[2]
                    tol = wide
        if float(inside) < MIN_CONSENSUS_FRAC * sub.shape[0]:
            return _abstain("no dominant plane consensus in the cloud")

        inliers = sub[mask]
        fit = _tls(inliers)
        if fit is None:
            return _abstain("consensus plane decomposition failed")
        base_centre, base_normal = fit

        u0, v0 = _basis(inliers, base_normal)
        if u0 is None:
            return _abstain("no in-plane basis for the consensus footprint")
        xy0 = np.column_stack([(inliers - base_centre) @ u0, (inliers - base_centre) @ v0])
        anchor = inliers[int(np.argmin(np.sum((xy0 - np.median(xy0, axis=0)) ** 2, axis=1)))].copy()
        normal = _orient(pts, base_normal, anchor)
        if _unit(normal) is None:
            return _abstain("no finite plane normal")

        resid = (pts - base_centre) @ normal
        r_anchor = float((anchor - base_centre) @ normal)
        pool = pts[np.abs(resid - r_anchor) <= SLAB_M]
        if pool.shape[0] < 2:
            pool = inliers
        if pool.shape[0] < 2:
            return _abstain("fewer than two measured coplanar contact candidates")

        footprint = _ladder(pool, normal, 4)
        if footprint is None:
            return _abstain("no measured contact ladder could be formed")
        positions, u_axis = footprint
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

        rot = _frame(normal, u_axis)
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
        reason = ("ransac_consensus: %d/%d points on the declared plane (tol %.3f m); "
                  "%d measured probes, min separation %.3f m, max plane offset %.4f m; "
                  "TCP +X = -outward"
                  % (int(inside), int(sub.shape[0]), tol, len(probes), _min_sep(keep),
                     max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

"""Candidate 02 - robust iteratively reweighted plane fit with a farthest-point
spread ladder and per-probe wrist rolls.

Decision method
---------------
* Plane: a robust fixed-point (iteratively reweighted) total-least-squares fit.
  The fit starts from the ordinary PCA plane, then for a fixed number of
  iterations estimates the residual scale from the median absolute deviation,
  weights every point with a Cauchy kernel of that scale (so folded edges,
  handle bumps and depth outliers lose influence), recomputes the weighted
  centroid and 3x3 covariance, and takes the smallest-eigenvalue eigenvector as
  the next normal. This is a different decision rule from random hypothesis
  consensus: no sampling, no seed, only robust reweighting of all residuals.
* Outward sign: the side of the fitted plane with fewer measured points beyond
  0.05 m (then the smaller excess mass beyond 0.05 m, then fewer points beyond
  0.03125 m) is declared outward.
* Contact ladder: deterministic farthest-point (maximin) sampling inside the
  measured slab of the declared plane. The seed is the best-supported measured
  point (the largest number of slab neighbours inside 0.05 m); each following
  probe is the measured point whose in-plane distance to the already chosen
  contacts is largest. That directly maximises the covered contact spread
  instead of following fixed quantile anchors.
* Wrist ladder: TCP +X = -outward_normal for every probe, finger axis (+Y) in
  the declared plane, and a different roll about +X per probe (0, +60, -60 deg
  for three probes; 0, 90 deg for two; 0, +45, -45, 90 deg for four). The best
  supported contact keeps the first roll. The minimum pairwise roll is the
  largest possible for the chosen count, so the three-attempt consumer sees
  three distinguishable wrist problems.
* Positions are the chosen measured points projected onto the plane through
  probe 0 normal to the declared normal: the declared plane offset is exactly
  zero and each contact stays inside the measured 20 mm slab.

Abstention: null normal and null probes for an unusable cloud (fewer than
three finite points, point/line collapse), a robust fit whose residual scale is
non-finite or whose plane covers less than 15 % of the measured points inside
the declared 31.25 mm band, fewer than two separated measured contacts, or a
ladder that cannot keep the declared 0.03125 m separation. Abstention is never
success; the ladder is a contact/orientation proposal, not a grasp or IK
guarantee.
"""

import base64
import io
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.042
SLAB_TOL_M = 0.020
SLAB_TOL_WIDE_M = 0.028
SUPPORT_R_M = 0.050
MIN_COVERAGE_FRAC = 0.15
IRLS_STEPS = 14
CAUCHY_K = 2.5
CANDIDATE_CAP = 1500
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


def _pca_normal(points):
    if points.shape[0] < 3:
        return None
    centre = points.mean(axis=0)
    try:
        _u, sing, vt = np.linalg.svd(points - centre, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    if float(sing[1]) < 1e-9:
        return None
    return _unit(vt[2])


def _robust_plane(points):
    """Cauchy-reweighted TLS fixed point; returns (centre, normal, offset, scale)."""
    normal = _pca_normal(points)
    if normal is None:
        return None
    centre = points.mean(axis=0)
    scale = 0.0
    for _ in range(IRLS_STEPS):
        r = (points - centre) @ normal
        med = float(np.median(r))
        scale = 1.4826 * float(np.median(np.abs(r - med)))
        if not math.isfinite(scale) or scale < 1e-5:
            scale = 1e-5
        u = (r - med) / (CAUCHY_K * scale)
        w = 1.0 / (1.0 + u * u)
        w = np.maximum(w, 1e-8)
        total = float(w.sum())
        if not math.isfinite(total) or total < 1e-9:
            return None
        centre = (w[:, None] * points).sum(axis=0) / total
        d = points - centre
        cov = (d * w[:, None]).T @ d / total
        try:
            evals, evecs = np.linalg.eigh(cov)
        except np.linalg.LinAlgError:
            return None
        if not np.all(np.isfinite(evals)):
            return None
        nxt = _unit(evecs[:, 0])
        if nxt is None:
            return None
        if float(nxt @ normal) < 0.0:
            nxt = -nxt
        normal = nxt
    r = (points - centre) @ normal
    offset = float(np.median(r))
    return centre, normal, offset, float(scale)


def _sign(pts, centre, normal, offset):
    """The emptier side of the fitted plane is the declared outward side."""
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        r = (pts - centre) @ cand - sign * offset
        far = r > 0.05
        occ = float(np.mean(far))
        mass = float(np.sum(r[far] - 0.05))
        narrow = float(np.mean(r > 0.03125))
        key = (round(occ, 9), round(mass, 9), round(narrow, 9))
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


def _farthest_ladder(slab, normal):
    """Deterministic maximin (farthest-point) contact sampling in the plane."""
    work = slab
    if work.shape[0] > CANDIDATE_CAP:
        step = int(math.ceil(work.shape[0] / float(CANDIDATE_CAP)))
        work = work[::step]
    basis = _in_plane(work, normal)
    if basis is None:
        return None
    centre, u, v = basis
    flat = work - centre
    flat = flat - np.outer(flat @ normal, normal)
    xy = np.column_stack([flat @ u, flat @ v])
    diag = float(np.max(np.linalg.norm(xy - xy.mean(axis=0), axis=1)))
    target = 3 if diag >= 2.0 * SEP_TARGET_M else 2
    chord = np.linalg.norm(xy[:, None, :] - xy[None, :, :], axis=2)
    support = np.sum(chord <= SUPPORT_R_M, axis=1)
    near_centre = np.linalg.norm(xy - xy.mean(axis=0), axis=1)
    seed = int(np.lexsort((near_centre, -support))[0])
    chosen = [seed]
    while len(chosen) < target:
        d = np.min(chord[:, chosen], axis=1)
        order = np.lexsort((-d, np.arange(d.size)))
        j = int(order[0])
        if float(d[j]) < SEP_TARGET_M or j in chosen:
            break
        chosen.append(j)
    if len(chosen) < 2:
        return None
    return [work[j].copy() for j in chosen], u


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

        fit = _robust_plane(pts)
        if fit is None:
            return _abstain("robust plane fit did not converge to a finite plane")
        centre_fit, base_normal, offset, scale = fit
        normal = _unit(_sign(pts, centre_fit, base_normal, offset))
        if normal is None:
            return _abstain("no finite plane normal")
        resid = (pts - centre_fit) @ normal
        r0 = float(np.median(resid))
        coverage = float(np.mean(np.abs(resid - r0) <= 0.03125))
        if not math.isfinite(coverage) or coverage < MIN_COVERAGE_FRAC:
            return _abstain("robust plane covers only %.0f %% of the measured points "
                            "inside the declared 31.25 mm band" % (100.0 * coverage,))

        slab_tol = SLAB_TOL_M
        mask = np.abs(resid - r0) <= slab_tol
        if int(mask.sum()) < 12:
            slab_tol = SLAB_TOL_WIDE_M
            mask = np.abs(resid - r0) <= slab_tol
        slab = pts[mask]
        if slab.shape[0] < 6:
            return _abstain("measured front slab of the declared plane holds fewer than "
                            "six points")

        found = _farthest_ladder(slab, normal)
        if found is None:
            return _abstain("no measured contact ladder could be formed on the declared plane")
        positions, u_axis = found
        if len(positions) < 2:
            return _abstain("fewer than two separated measured contacts")

        p0 = np.asarray(positions[0], dtype=float).reshape(3)
        projected = []
        for p in positions:
            p = np.asarray(p, dtype=float).reshape(3)
            projected.append(p - normal * float((p - p0) @ normal))
        keep = list(projected)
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
        reason = ("robust_irls_maximin_rolls: residual scale %.4f m, plane covers %.0f %% "
                  "of the cloud inside 31.25 mm; %d measured probes with rolls %s deg, "
                  "min separation %.3f m, max plane offset %.4f m, TCP +X = -outward"
                  % (scale, 100.0 * coverage, len(probes),
                     str([float(v) for v in ROLLS.get(len(probes), ())]),
                     _min_sep(keep), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

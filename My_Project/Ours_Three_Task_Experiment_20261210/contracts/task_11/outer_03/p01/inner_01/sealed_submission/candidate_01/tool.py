"""Candidate 01 - seeded minimal-sample plane consensus with a quantile-extreme,
roll-split contact ladder.

Decision method
---------------
* Plane: RANSAC over minimal three-point hypotheses with a fixed seed and a
  fixed hypothesis count. The inlier tolerance is derived from the cloud
  itself (1.5x the median nearest-neighbour spacing, clipped to 4-30 mm) and
  widened once when the first consensus covers less than 40 % of the points.
  The declared plane is the total-least-squares refit of the winning consensus
  set, so the normal is driven by a hard inlier subset. The hypothesis stream
  is deterministic.
* Outward sign: the side of the fitted plane with fewer measured points beyond
  0.05 m (then beyond 0.03125 m, then the shorter positive residual tail) is
  declared outward, so the declared normal faces the emptier, free side of the
  observed front band.
* Contact ladder: quantile-extreme anchors inside the measured slab of the
  declared plane (2-D centre first, then the 6/94 percentile ends of the
  principal in-plane axis, then a minor-axis step on the better supported
  side). Every anchor is snapped to a measured cloud point; a deterministic
  maximin fill adds a further measured point when the quantile anchors
  collapse. The best-supported measured contact becomes probe 0, so the best
  supported contact keeps the first wrist roll.
* Wrist ladder: every probe keeps TCP +X = -outward_normal and +Y inside the
  declared plane, but the roll about +X differs per probe (0, +60, -60 deg for
  three probes; 0, 90 deg for two; 0, +45, -45, 90 deg for four). That is the
  largest achievable minimum pairwise roll for the chosen probe count, so a
  consumer with a three-attempt IK budget asks three distinguishable wrist
  problems instead of three copies of one orientation.
* Probe positions are the selected measured points projected onto the plane
  through probe 0 normal to the declared normal: the plane offset is exactly
  zero and every contact stays inside the 20 mm measured slab of its source
  point, so it remains a measured contact proposal, not reconstructed
  geometry.

Abstention: null normal and null probes for a missing/non-finite cloud with
fewer than three finite points, a point/line collapse, no dominant plane
consensus (below 12 % of the points), a slab with fewer than three usable
measured contacts, or a ladder that cannot keep the declared 0.03125 m
separation. Abstention is never success. A returned ladder is a measured
contact and wrist proposal only: it does not prove grasp contact, IK
feasibility or that the drawer opens.
"""

import base64
import io
import itertools
import math

import numpy as np

MIN_SEP_M = 0.03125
SEP_TARGET_M = 0.042
SLAB_TOL_M = 0.020
SLAB_TOL_WIDE_M = 0.028
SNAP_M = 0.050
SUPPORT_R_M = 0.050
MIN_CONSENSUS_FRAC = 0.12
HYPOTHESES = 192
FIT_CAP = 6000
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


def _orient(pts, centre, normal, r0):
    """Declared outward sign: the emptier side of the fitted plane wins."""
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        r = (pts - centre) @ cand - sign * r0
        occ = float(np.mean(r > 0.05))
        narrow = float(np.mean(r > 0.03125))
        tail = float(np.max(r))
        key = (round(occ, 9), round(narrow, 9), round(tail, 9))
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


def _support(xy, index, radius=SUPPORT_R_M):
    d = np.linalg.norm(xy - xy[index], axis=1)
    return int(np.sum(d <= radius))


def _anchors(slab, normal):
    """Quantile-extreme anchors snapped to measured slab points, then maximin."""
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
    lo_u, hi_u = np.percentile(xy[:, 0], [6.0, 94.0])
    lo_v, hi_v = np.percentile(xy[:, 1], [10.0, 90.0])
    mid_u = float(np.median(xy[:, 0]))
    mid_v = float(np.median(xy[:, 1]))
    hi_support = int(np.sum(np.linalg.norm(xy - np.array([mid_u, hi_v]), axis=1) <= SUPPORT_R_M))
    lo_support = int(np.sum(np.linalg.norm(xy - np.array([mid_u, lo_v]), axis=1) <= SUPPORT_R_M))
    anchors = [(mid_u, mid_v), (float(hi_u), mid_v), (float(lo_u), mid_v),
               (mid_u, float(hi_v) if hi_support >= lo_support else float(lo_v))]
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
        if float(d[j]) < SEP_TARGET_M or j in chosen:
            break
        chosen.append(j)
    if len(chosen) < 2:
        return None
    # The best-supported measured contact keeps the first wrist roll.
    support = [_support(xy, j) for j in chosen]
    best = int(np.argmax(np.asarray(support, dtype=float)))
    if best > 0:
        chosen = [chosen[best]] + chosen[:best] + chosen[best + 1:]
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
        f = math.cos(rad) * f0 + math.sin(rad) * b0
        f = _unit(f)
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
        tol = min(0.030, max(0.004, 1.5 * _nn_spacing(sub)))
        found = _consensus(sub, tol, HYPOTHESES, np.random.default_rng(20240607))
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
        centre_fit, base_normal = fit

        r_raw = (pts - centre_fit) @ base_normal
        r0 = float(np.median(r_raw))
        normal = _unit(_orient(pts, centre_fit, base_normal, r0))
        if normal is None:
            return _abstain("no finite plane normal")
        resid = (pts - centre_fit) @ normal
        r0 = float(np.median(resid))

        slab_tol = SLAB_TOL_M
        mask = np.abs(resid - r0) <= slab_tol
        if int(mask.sum()) < 12:
            slab_tol = SLAB_TOL_WIDE_M
            mask = np.abs(resid - r0) <= slab_tol
        slab = pts[mask]
        if slab.shape[0] < 6:
            return _abstain("measured front slab of the declared plane holds fewer than "
                            "six points")

        found_ladder = _anchors(slab, normal)
        if found_ladder is None:
            return _abstain("no measured contact ladder could be formed on the declared plane")
        positions, u_axis = found_ladder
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
        reason = ("ransac_consensus_rolls: %d/%d points on the declared plane "
                  "(tol %.3f m, slab %.3f m); %d measured probes with rolls %s deg, "
                  "min separation %.3f m, max plane offset %.4f m, TCP +X = -outward"
                  % (int(inside), int(sub.shape[0]), tol, slab_tol, len(probes),
                     str([float(v) for v in ROLLS.get(len(probes), ())]),
                     _min_sep(keep), max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

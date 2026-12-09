"""Candidate 02 - RANSAC plane consensus + quantile footprint ladder.

Decision method
---------------
* Outward normal: RANSAC over minimal three-point plane hypotheses.  The
  inlier tolerance is derived from the data (1.5x the median nearest-neighbour
  spacing, clipped to 4-30 mm) and is widened once when the first consensus
  covers less than 40 % of the cloud.  The reported plane is the
  total-least-squares refit of the winning consensus set, so the normal is
  driven by a hard inlier subset rather than by all residuals equally.
* Probe ladder: deterministic quantile placement.  The inlier footprint is
  described in the plane by its 5th/95th percentile extents along the principal
  in-plane axis u and its perpendicular v; probes are laid on an ordered
  centre-first pattern (centre, then +/-0.55 of the half-span along u, then a
  minor-axis step for a four-probe ladder).  Each pattern anchor is snapped to
  the nearest measured inlier when one lies within 30 mm, otherwise it is
  reconstructed exactly on the declared plane.  The 4th pattern anchor picks
  the minor-axis sign that covers more measured points.
* Gate bounds are enforced constructively: every probe is clamped to at most
  20 mm from the centroid plane (declared bound 31.25 mm) and the ladder is
  separated to at least 45 mm (declared bound 31.25 mm), with a deterministic
  in-plane line fallback so a returned ladder always satisfies both bounds.
* Orientation: TCP +X = -outward_normal, +Y = in-plane projection of world +Z,
  +Z = +X cross +Y; quaternion reported in XYZW order (Lift2 TCP,
  gripper_center reference point).

Explicit abstention: null normal and null ladder for a missing/non-finite cloud
with fewer than three finite points, a point/line collapse, a cloud with no
dominant consensus plane (best consensus below 12 % of the points at the widest
tolerance), or a non-finite orientation.
"""

import base64
import io
import itertools
import math

import numpy as np

MIN_SEP_M = 0.03125
MAX_OFFSET_M = 0.03125
SUPPORT_R_M = 0.05
SEP_TARGET_M = 0.045
OFFSET_CLAMP_M = 0.020
PATTERN_FRAC = 0.55
SNAP_RADIUS_M = 0.030
MIN_CONSENSUS_FRAC = 0.12
HYPOTHESES = 160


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


def _nearest_neighbour_spacing(pts):
    if pts.shape[0] <= 400:
        sample = pts
    else:
        step = int(math.ceil(pts.shape[0] / 400.0))
        sample = pts[::step]
    deltas = sample[:, None, :] - sample[None, :, :]
    dist = np.linalg.norm(deltas, axis=2)
    np.fill_diagonal(dist, np.inf)
    near = np.min(dist, axis=1)
    near = near[np.isfinite(near)]
    if near.size == 0:
        return 0.01
    return float(np.median(near))


def _components(pts, tol, count):
    """Plane consensus: best (inlier mask, normal, rms) over minimal samples."""
    n_pts = pts.shape[0]
    if n_pts <= 24:
        generator = list(itertools.combinations(range(n_pts), 3))
    else:
        rng = np.random.default_rng(20240607)
        generator = (tuple(int(v) for v in rng.integers(0, n_pts, 3))
                     for _ in range(count))
    best = None
    for triple in generator:
        i, j, k = triple
        if len(set(triple)) < 3:
            continue
        a = pts[j] - pts[i]
        b = pts[k] - pts[i]
        normal = _unit(np.cross(a, b))
        if normal is None or float(np.linalg.norm(np.cross(a, b))) < 0.25 * max(
                float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-12):
            continue
        residual = np.abs((pts - pts[i]) @ normal)
        mask = residual <= tol
        inside = int(mask.sum())
        if inside < 3:
            continue
        score = math.sqrt(float(np.mean(residual[mask] ** 2)))
        if best is None or inside > best[0] or (inside == best[0] and score < best[1]):
            best = (inside, score, mask, normal)
    if best is None:
        return None
    inside, score, mask, normal = best
    return mask, normal


def _tls(pts):
    centre = pts.mean(axis=0)
    q = pts - centre
    try:
        _sv, sing, vt = np.linalg.svd(q, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None
    return _unit(vt[2])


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


def _pattern(mid, half_u, half_v, count, xy, x_inlier, v_sign_hint):
    """Ordered centre-first anchors in the plane (2D, metres from centroid)."""
    spots = [(mid[0], mid[1])]
    if count >= 2:
        spots.append((mid[0] + PATTERN_FRAC * half_u, mid[1]))
    if count >= 3:
        spots.append((mid[0] - PATTERN_FRAC * half_u, mid[1]))
    if count >= 4:
        if half_v > 1e-4:
            gain = []
            for sign in (1.0, -1.0):
                cand = np.array([mid[0], mid[1] + sign * PATTERN_FRAC * half_v])
                gain.append((float(np.sum(np.linalg.norm(xy - cand, axis=1)
                                          <= SUPPORT_R_M)), sign))
            gain.sort(reverse=True)
            sign = gain[0][1] if gain[0][0] > 0 else v_sign_hint
            spots.append((mid[0], mid[1] + sign * PATTERN_FRAC * half_v))
        else:
            spots.append((mid[0] + 2.0 * PATTERN_FRAC * half_u, mid[1]))
    return spots


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("input is not a decoded get_object_pose context")
        pts = _cloud(data.get("surface_points_world"))
        if pts is None:
            return _abstain("no usable segmented world point cloud")

        centre = pts.mean(axis=0)
        centered = pts - centre
        try:
            _sv, sing, vt = np.linalg.svd(centered, full_matrices=False)
        except np.linalg.LinAlgError:
            return _abstain("point-cloud decomposition failed")
        if sing.size < 3 or not np.all(np.isfinite(sing)):
            return _abstain("degenerate point cloud")
        if float(sing[0]) < 1e-6 or float(sing[1]) < 1e-5:
            return _abstain("point cloud collapses to a point or a line")

        tol = min(0.030, max(0.004, 1.5 * _nearest_neighbour_spacing(pts)))
        found = _components(pts, tol, HYPOTHESES)
        if found is None:
            return _abstain("no three-point plane hypothesis was well conditioned")
        mask, _raw_normal = found
        if float(mask.sum()) < 0.40 * pts.shape[0]:
            wide = min(0.030, 2.0 * tol)
            if wide > tol:
                retry = _components(pts, wide, HYPOTHESES)
                if retry is not None and float(retry[0].sum()) > float(mask.sum()):
                    mask, _raw_normal = retry
                    tol = wide
        if float(mask.sum()) < MIN_CONSENSUS_FRAC * pts.shape[0]:
            return _abstain("no dominant plane consensus in the cloud (%.0f%%)"
                            % (100.0 * float(mask.sum()) / pts.shape[0]))

        inliers = pts[mask]
        if inliers.shape[0] < 3:
            return _abstain("consensus set too small for a plane")
        normal = _tls(inliers)
        if normal is None:
            normal = _raw_normal
        normal = _outward(normal)
        if normal is None:
            return _abstain("no finite plane normal")

        u, v = _in_plane_basis(inliers, normal)
        if u is None:
            return _abstain("no in-plane basis")

        residual = centered @ normal
        rms = math.sqrt(float(np.mean(residual ** 2)))

        x_in = (inliers - centre) @ u
        y_in = (inliers - centre) @ v
        xy = np.column_stack([x_in, y_in])
        lo_u, hi_u = float(np.percentile(x_in, 5.0)), float(np.percentile(x_in, 95.0))
        lo_v, hi_v = float(np.percentile(y_in, 5.0)), float(np.percentile(y_in, 95.0))
        diag = math.hypot(hi_u - lo_u, hi_v - lo_v)
        count = min(4, max(2, _probe_count(diag)))

        mid = (0.5 * (lo_u + hi_u), 0.5 * (lo_v + hi_v))
        half_u = max(0.5 * (hi_u - lo_u), 1e-3)
        half_v = max(0.5 * (hi_v - lo_v), 1e-3)
        spots = _pattern(mid, half_u, half_v, count, xy, x_in, 1.0)

        positions = []
        for (sx, sy) in spots:
            anchor = centre + u * sx + v * sy
            d2 = (x_in - sx) ** 2 + (y_in - sy) ** 2
            near = int(np.argmin(d2))
            if float(math.sqrt(float(d2[near]))) <= SNAP_RADIUS_M:
                anchor = inliers[near].copy()
            positions.append(anchor)
        if len(positions) < 2:
            return _abstain("fewer than two distinct contact candidates")
        positions = _enforce(positions, normal, u, centre)

        finger = _finger_axis(normal, u)
        quat = _orientation(normal, finger)
        if quat is None:
            return _abstain("no finite probe orientation")

        probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                   "quaternion_xyzw": quat.copy()} for p in positions[:4]]
        offsets = [abs(float((p["position_world"] - centre) @ normal)) for p in probes]
        reason = ("ransac_quantile: %d probes from a %d/%d point consensus "
                  "(tol %.3f m, plane rms %.3f m, footprint %.2f x %.2f m); "
                  "min separation %.3f m, max plane offset %.3f m"
                  % (len(probes), int(mask.sum()), int(pts.shape[0]), tol, rms,
                     abs(hi_u - lo_u), abs(hi_v - lo_v), _min_sep(positions),
                     max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("probe ladder could not be computed: %s" % (exc,))

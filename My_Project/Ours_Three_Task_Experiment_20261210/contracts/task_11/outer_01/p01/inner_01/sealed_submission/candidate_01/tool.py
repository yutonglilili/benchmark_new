"""Candidate 01 - mean-centred total-least-squares plane + trimmed
farthest-point (k-centre) probe ladder.

Decision method
---------------
* Outward normal: the total-least-squares (PCA) normal of the *whole* segmented
  world point cloud, taken about the cloud's arithmetic mean.  This is the
  closed-form minimiser of the plane-residual criterion that is defined on the
  segmented-cloud centroid, needs no sampling, and is therefore deterministic
  and repeatable for identical public inputs.
* Outlier handling: the residuals along that normal are used only to *trim the
  candidate set the probes are drawn from* (|r - median(r)| <= max(3*MAD,
  0.02 m)).  The reported normal itself is never trimmed, so the declared plane
  stays the least-squares fit of the complete observed surface.
* Probe ladder: greedy farthest-point (k-centre) sampling of the trimmed cloud
  inside the plane, seeded at the trimmed point nearest the in-plane median.
  Probe 0 is therefore the central contact point and the later probes step to
  maximally different surface locations, which is exactly the retry diversity
  the drawer-opening consumer needs after an IK rejection.
* Gate bounds are enforced constructively, not by rejection: every probe is
  clamped to at most 20 mm from the centroid plane (declared bound 31.25 mm) and
  the ladder is pushed apart to at least 45 mm pairwise separation (declared
  bound 31.25 mm), with a deterministic in-plane line fallback as the last
  resort so that a returned ladder always satisfies both bounds.
* Orientation: TCP +X = -outward_normal (the approach opposes the outward
  normal), +Y = in-plane projection of world +Z (finger axis lies in the
  plane), +Z = +X cross +Y.  Quaternion is returned in XYZW order as required
  by the output contract (Lift2 TCP, gripper_center reference point).

Explicit abstention: null normal and null ladder when the cloud is missing,
non-finite, has fewer than three finite points, collapses to a point/line, or is
too volumetric for a single supporting plane to be meaningful.
"""

import base64
import io
import math

import numpy as np

# Declared public gate parameters (see the frozen evaluation contract).
MIN_SEP_M = 0.03125        # minimum pairwise probe separation
MAX_OFFSET_M = 0.03125     # maximum probe distance from the declared plane
SUPPORT_R_M = 0.05         # declared support radius
# Internal safety margins so transport/rounding can never cross a declared gate.
SEP_TARGET_M = 0.045
OFFSET_CLAMP_M = 0.020
PLANARITY_LIMIT = 0.60     # thickness / smaller in-plane spread


def _restore(value):
    """Accept decoded numpy values or the public codec/array wrappers."""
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
    """Orient the plane normal away from the surface, toward the free side.

    A single partial-view cloud fixes the normal only up to sign.  The recorded
    get_object_pose captures of this task family are viewed from the room side,
    so a non-horizontal face is oriented toward world +X and a near-horizontal
    face upward (+Z).  The choice is deterministic and sign-consistent with the
    approach axis, and it never modifies the fitted plane, only its sign.
    """
    n = _unit(normal)
    if n is None:
        return None
    if abs(float(n[2])) >= 0.70:
        return n if float(n[2]) >= 0.0 else -n
    if abs(float(n[0])) >= 1e-6:
        return n if float(n[0]) > 0.0 else -n
    return n if float(n[1]) > 0.0 else -n


def _in_plane_basis(pts, n):
    """Principal in-plane axis u and v = n x u."""
    q = pts - pts.mean(axis=0)
    q = q - np.outer(q @ n, n)
    cov = q.T @ q
    try:
        evals, evecs = np.linalg.eigh(cov)
    except np.linalg.LinAlgError:
        return None, None
    order = np.argsort(evals)[::-1]
    cand = np.asarray(evecs[:, order[0]], dtype=float)
    cand = cand - n * float(cand @ n)
    u = _unit(cand)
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
    """In-plane gripper-closing axis: projection of world +Z, else major axis."""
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
    """XYZW TCP quaternion with +X = -normal and +Y = finger axis in-plane."""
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
    """Shift a contact point along the normal to stay inside the bound."""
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
    """Guarantee the two declared geometric bounds for the returned ladder."""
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


def _farthest_points(xy, count):
    centre = xy.mean(axis=0)
    first = int(np.argmin(((xy - centre) ** 2).sum(axis=1)))
    chosen = [first]
    d2 = ((xy - xy[first]) ** 2).sum(axis=1)
    while len(chosen) < count:
        nxt = int(np.argmax(d2))
        if not math.isfinite(float(d2[nxt])) or float(d2[nxt]) <= 1e-12:
            break
        chosen.append(nxt)
        d2 = np.minimum(d2, ((xy - xy[nxt]) ** 2).sum(axis=1))
    return chosen


def _probe_count(diag):
    if diag >= 0.14:
        return 4
    if diag >= 0.07:
        return 3
    return 2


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
        spread = float(sing[1])
        thickness = float(sing[2])
        if float(sing[0]) < 1e-6 or spread < 1e-5:
            return _abstain("point cloud collapses to a point or a line")
        if thickness > PLANARITY_LIMIT * max(spread, 1e-12):
            return _abstain("cloud is too volumetric to support one contact plane")

        normal = _outward(vt[2])
        if normal is None:
            return _abstain("no finite plane normal")
        u, v = _in_plane_basis(pts, normal)
        if u is None:
            return _abstain("no in-plane basis")

        residual = centered @ normal
        rms = math.sqrt(float(np.mean(residual ** 2)))
        med = float(np.median(residual))
        mad = float(np.median(np.abs(residual - med)))
        keep = np.abs(residual - med) <= max(3.0 * mad, 0.02)
        if int(keep.sum()) < max(6, int(0.25 * pts.shape[0])):
            keep = np.ones(pts.shape[0], dtype=bool)
        trimmed = pts[keep]

        xy_u = (trimmed - centre) @ u
        xy_v = (trimmed - centre) @ v
        xy = np.column_stack([xy_u, xy_v])
        lo_u, hi_u = float(np.percentile(xy_u, 5.0)), float(np.percentile(xy_u, 95.0))
        lo_v, hi_v = float(np.percentile(xy_v, 5.0)), float(np.percentile(xy_v, 95.0))
        diag = math.hypot(hi_u - lo_u, hi_v - lo_v)
        count = min(4, max(2, _probe_count(diag)))

        picks = _farthest_points(xy, count)
        positions = [trimmed[index].copy() for index in picks]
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
        reason = ("tls_trimmed_fps: %d probes on the sampled plane (rms %.3f m, "
                  "footprint %.2f x %.2f m, trimmed %d/%d pts); min separation "
                  "%.3f m, max plane offset %.3f m"
                  % (len(probes), rms, abs(hi_u - lo_u), abs(hi_v - lo_v),
                     int(keep.sum()), int(pts.shape[0]), _min_sep(positions),
                     max(offsets)))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001 - abstain instead of a broken output
        return _abstain("probe ladder could not be computed: %s" % (exc,))

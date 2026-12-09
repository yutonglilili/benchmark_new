"""Sparse-capture Lift2 finger-seat ladder for the measured drawer-knob front.

One decoded public get_object_pose context goes in; either a usable ladder
(outward front normal in the world frame plus 2-4 finger seats on the measured
knob front, every seat carrying its own wrist roll about the shared approach
axis) or an honest abstention (null normal, null probes, nonempty reason) comes
out.  Geometry is never invented: every seat is a measured point, the declared
normal comes from the measured points themselves, and a seat is only accepted
when the declared front band explains it.
"""

import base64
import io
import math

import numpy as np

# --- declared public constants (frozen evaluation parameters) ---------------
MIN_SEP_M = 0.0078125        # min_probe_separation_m gate
SEP_REQ_M = 0.0090           # internal selection margin above that gate
SEAT_RADIUS_M = 0.0078125    # max_probe_surface_distance_m gate
PLANE_OFFSET_M = 0.006       # max_probe_plane_offset_m gate
OFFSET_LEVELS_M = (0.0035, 0.0050, 0.0058)   # offset bands tried in order
SPREAD_REF_M = 0.020         # contact_spread_m ranking reference
ROLL_REF_DEG = 90.0          # probe_roll_diversity_deg ranking reference


def _restore(value):
    """Decode public transport values and already-decoded python/numpy values."""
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


def _finite_points(value):
    pts = _array(value)
    if pts is None:
        return None
    if pts.ndim != 2 or pts.shape[1] != 3:
        return None
    try:
        mask = np.all(np.isfinite(pts), axis=1)
    except (TypeError, ValueError):
        return None
    return pts[mask]


def _points(data):
    """Finite (N,3) measured cloud of three or more points, else None."""
    for key in ("points_world", "surface_points_world"):
        if key in data:
            pts = _finite_points(data[key])
            if pts is None or pts.shape[0] < 3:
                return None
            return pts
    return None


def _unit(vec):
    arr = np.asarray(vec, dtype=float).reshape(3)
    nrm = float(np.linalg.norm(arr))
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    out = arr / nrm
    if not np.all(np.isfinite(out)):
        return None
    return out


def _abstain(reason):
    return {"outward_normal_world": None, "probes": None, "reason": str(reason)}


def _pca(points):
    centre = points.mean(axis=0)
    try:
        _u, sing, vt = np.linalg.svd(points - centre, full_matrices=False)
    except np.linalg.LinAlgError:
        return None, None, None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None, None, None
    return centre, _unit(vt[2]), sing


def _thin_normal(subset, ref):
    """Thin-axis direction of a subset, oriented like ref."""
    if subset is None or subset.shape[0] < 3:
        return None
    centre = subset.mean(axis=0)
    d = subset - centre
    cov = d.T @ d
    if not np.all(np.isfinite(cov)):
        return None
    try:
        _evals, evecs = np.linalg.eigh(cov)
    except np.linalg.LinAlgError:
        return None
    cand = _unit(evecs[:, 0])
    if cand is None:
        return None
    if ref is not None and float(cand @ np.asarray(ref, dtype=float).reshape(3)) < 0.0:
        cand = -cand
    return cand


def _offsets(points, centre, normal):
    return np.abs((points - centre) @ normal)


def _in_plane(points, normal):
    """Deterministic in-plane frame (centre, u, v) of the measured patch."""
    centre = points.mean(axis=0)
    flat = points - centre
    flat = flat - np.outer(flat @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    cand = None
    if sing.size >= 2:
        cand = _unit(np.asarray(vt[0]) - normal * float(np.asarray(vt[0]) @ normal))
    if cand is None:
        for ref in (np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0]),
                    np.array([0.0, 1.0, 0.0])):
            cand = _unit(np.cross(normal, ref))
            if cand is not None:
                break
    if cand is None:
        return None
    v = _unit(np.cross(normal, cand))
    if v is None:
        return None
    return centre, cand, v


def _quat_xyzw(rot):
    """Unit XYZW quaternion (w >= 0) of a rotation whose columns are TCP axes."""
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


def _rot_from_quat_xyzw(q):
    """Rotation matrix of a unit XYZW quaternion, or None."""
    arr = np.asarray(q, dtype=float).reshape(4)
    x, y, z, w = (float(v) for v in arr)
    nrm = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None
    x, y, z, w = x / nrm, y / nrm, z / nrm, w / nrm
    rot = np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)
    if not np.all(np.isfinite(rot)):
        return None
    return rot


def _sign(points, centre, normal):
    """Declared outward convention: the emptier side of the fitted front plane.

    The measured cloud is one partial view, so the free (robot-facing) side
    carries fewer measured points beyond a 50 mm stand-off.  The A4 consumer
    re-signs the declared normal toward its own base anyway; the declaration is
    kept deterministic and unit length.
    """
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        r = (points - centre) @ cand
        occ = float(np.mean(r > 0.05))
        mass = float(np.sum(np.clip(r - 0.05, 0.0, None)))
        narrow = float(np.mean(r > 0.03125))
        key = (round(occ, 9), round(mass, 9), round(narrow, 9))
        if best is None or key < best[0]:
            best = (key, cand)
    if best is None:
        return _unit(normal)
    arr = np.asarray(best[1], dtype=float)
    if best[0] == (0.0, 0.0, 0.0):
        k = int(np.argmax(np.abs(arr)))
        if arr[k] < 0.0:
            arr = -arr
    return _unit(arr)


def _min_sep(points):
    arr = np.asarray(points, dtype=float)
    worst = float("inf")
    for i in range(len(arr)):
        for j in range(i + 1, len(arr)):
            worst = min(worst, float(np.linalg.norm(arr[i] - arr[j])))
    return worst


def _target_count(radius_max):
    """Wanted probe count from the measured in-plane radius of the patch."""
    diameter = 2.0 * float(radius_max)
    if diameter >= 0.030:
        return 4
    if diameter >= 0.018:
        return 3
    return 2


def _roll_quats(normal, u_axis, count):
    """Per-seat wrist rolls about the shared approach axis -outward_normal."""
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
    rolls = TARGET_ROLLS.get(int(count))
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


def _obb_hint(data):
    """Measured OBB thin axis as an extra front-normal hypothesis."""
    quat = _array(data.get("obb_quaternion_wxyz"))
    ext = _array(data.get("obb_extent_m"))
    if quat is None or ext is None:
        return None, ""
    quat = np.asarray(quat, dtype=float).reshape(-1)
    ext = np.asarray(ext, dtype=float).reshape(-1)
    if quat.size != 4 or ext.size != 3:
        return None, ""
    if not np.all(np.isfinite(quat)) or not np.all(np.isfinite(ext)):
        return None, ""
    if float(np.min(ext)) <= 0.0:
        return None, ""
    w, x, y, z = (float(v) for v in quat)
    nrm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(nrm) or nrm < 1e-12:
        return None, ""
    w, x, y, z = w / nrm, x / nrm, y / nrm, z / nrm
    rot = np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)
    k = int(np.argmin(ext))
    thin = _unit(rot[:, k])
    if thin is None:
        return None, ""
    return thin, ("obb_thin_axis: measured OBB thin side %.4f m" % float(ext[k]))


def _farthest_pair(pool):
    if pool.shape[0] < 2:
        return None
    chord = np.linalg.norm(pool[:, None, :] - pool[None, :, :], axis=2)
    flat = int(np.argmax(chord))
    i, j = divmod(flat, pool.shape[0])
    if i == j:
        return None
    return [pool[i].copy(), pool[j].copy()]


def _ladder(pts, centre, normal, u_axis, v_axis):
    """Seat selection at the tightest declared front band that carries a ladder."""
    notes = []
    for tol in OFFSET_LEVELS_M:
        off = _offsets(pts, centre, normal)
        pool = pts[off <= tol]
        notes.append("|offset|<=%.4f m keeps %d/%d measured points"
                     % (tol, pool.shape[0], pts.shape[0]))
        if pool.shape[0] < 2:
            continue
        seats = _seats(pool, centre, normal, u_axis, v_axis)
        if seats is None or len(seats) < 2:
            continue
        seat_arr = np.asarray(seats, dtype=float)
        if _min_sep(seat_arr) < SEP_REQ_M:
            continue
        if float(_offsets(seat_arr, centre, normal).max()) > PLANE_OFFSET_M - 1e-9:
            continue
        return seats, tol, notes
    off = _offsets(pts, centre, normal)
    pool = pts[off <= OFFSET_LEVELS_M[-1]]
    if pool.shape[0] >= 2:
        seats = _farthest_pair(pool)
        if seats is not None and _min_sep(np.asarray(seats)) >= MIN_SEP_M:
            notes.append("widest measured pair inside the declared %.4f m band"
                         % OFFSET_LEVELS_M[-1])
            return seats, OFFSET_LEVELS_M[-1], notes
    return None, None, notes


def _accept(pts, centre, normal, probes):
    """Hard local re-check of the declared contract for one emitted ladder."""
    if not 2 <= len(probes) <= 4:
        return False, "probe count %d outside 2..4" % len(probes)
    unit = _unit(normal)
    if unit is None:
        return False, "normal is not a finite vector"
    if abs(float(np.linalg.norm(np.asarray(normal, dtype=float).reshape(3))) - 1.0) > 1e-9:
        return False, "normal is not unit length"
    pos = np.asarray([np.asarray(p["position_world"], dtype=float).reshape(3)
                      for p in probes], dtype=float)
    if pos.shape != (len(probes), 3) or not np.all(np.isfinite(pos)):
        return False, "non-finite seat"
    off = float(_offsets(pos, centre, unit).max())
    if off > PLANE_OFFSET_M - 1e-9:
        return False, "plane offset %.6f m" % off
    sep = _min_sep(pos)
    if sep < MIN_SEP_M:
        return False, "seat separation %.6f m" % sep
    surf = float(np.max(np.min(np.linalg.norm(
        pos[:, None, :] - np.asarray(pts, dtype=float)[None, :, :], axis=2), axis=1)))
    if surf > SEAT_RADIUS_M - 1e-12:
        return False, "seat-to-measured-point distance %.6f m" % surf
    for p in probes:
        q = np.asarray(p["quaternion_xyzw"], dtype=float).reshape(-1)
        if q.size != 4 or not np.all(np.isfinite(q)):
            return False, "non-finite probe quaternion"
        if abs(float(np.linalg.norm(q)) - 1.0) > 1e-9:
            return False, "probe quaternion is not unit length"
        rot = _rot_from_quat_xyzw(q)
        if rot is None:
            return False, "probe quaternion has no rotation"
        if float(np.asarray(rot, dtype=float)[:, 0] @ unit) > -0.999999:
            return False, "approach axis is not -outward_normal"
    return True, ""


# ============================================================================
# Variant decision method: deterministic MSAC front-plane consensus
# ============================================================================
METHOD = "msac_front_plane"
TARGET_ROLLS = {2: (0.0, 90.0),
                3: (0.0, 60.0, 120.0),
                4: (0.0, 45.0, 90.0, 135.0)}
MSAC_BAND_M = 0.0035
MSAC_ENUM_MAX_N = 26
MSAC_MAX_HYPOTHESES = 1200
MSAC_SEED = 20240617
MSAC_REFINE_STEPS = 4


def _hypotheses(n):
    """Deterministic 3-point hypothesis list (exhaustive when the cloud is small)."""
    if n <= MSAC_ENUM_MAX_N:
        out = []
        for i in range(n):
            for j in range(i + 1, n):
                for k in range(j + 1, n):
                    out.append((i, j, k))
        return out
    rng = np.random.default_rng(MSAC_SEED)
    out = []
    for _ in range(MSAC_MAX_HYPOTHESES):
        pick = rng.choice(n, size=3, replace=False)
        out.append((int(pick[0]), int(pick[1]), int(pick[2])))
    return out


def _consensus(pts, centre, normal, band):
    resid = _offsets(pts, centre, normal)
    inside = resid <= band
    count = int(np.count_nonzero(inside))
    truncated = float(np.sum(np.minimum(resid, band) ** 2))
    return count, truncated


def _plane_normal(pts, centre, normal_pca):
    """MSAC: best consensus of deterministic 3-point hypotheses, then TLS refit."""
    n = int(pts.shape[0])
    band = MSAC_BAND_M
    best = None
    tried = 0
    for (i, j, k) in _hypotheses(n):
        tried += 1
        e1 = pts[j] - pts[i]
        e2 = pts[k] - pts[i]
        cross = np.cross(e1, e2)
        if float(np.linalg.norm(cross)) < 1e-12:
            continue
        cand = _unit(cross)
        if cand is None:
            continue
        if normal_pca is not None and float(cand @ normal_pca) < 0.0:
            cand = -cand
        count, truncated = _consensus(pts, centre, cand, band)
        if count < 3:
            continue
        key = (-count, truncated)
        if best is None or key < best[0]:
            best = (key, cand, count)
    if best is None:
        return None
    normal = best[1]
    best_count = int(best[2])
    moved = 0
    for _ in range(MSAC_REFINE_STEPS):
        inside = _offsets(pts, centre, normal) <= band
        if int(np.count_nonzero(inside)) < 3:
            break
        cand = _thin_normal(pts[inside], normal)
        if cand is None:
            break
        delta = abs(float(cand @ normal) - 1.0)
        normal = cand
        moved += 1
        if delta < 1e-12:
            break
    kept = int(np.count_nonzero(_offsets(pts, centre, normal) <= band))
    note = ("msac_front_plane: %d deterministic three-point front hypotheses over %d measured "
            "points, best consensus %d points inside a %.4f m band, %d closed-form TLS "
            "refinements, final band holds %d points"
            % (tried, n, best_count, band, moved, kept))
    return normal, note


def _seats(pool, centre, normal, u_axis, v_axis):
    """Maximin (farthest-point) spread over the measured front band.

    The first seat is the measured point with the largest in-plane radius from
    the patch centre; each next seat is the measured point whose distance to the
    already chosen seats is largest, so the ladder straddles the visible knob
    front instead of clustering on one side of it.
    """
    flat = pool - centre
    plane = flat - np.outer(flat @ normal, normal)
    radius = np.linalg.norm(plane, axis=1)
    target = _target_count(float(radius.max()) if radius.size else 0.0)
    chosen = [int(np.argmax(radius))]
    while len(chosen) < min(target, 4):
        gap = np.min(np.linalg.norm(pool[:, None, :] - pool[chosen][None, :, :], axis=2), axis=1)
        gap[chosen] = -1.0
        j = int(np.argmax(gap))
        if float(gap[j]) < SEP_REQ_M:
            break
        if j in chosen:
            break
        chosen.append(j)
    if len(chosen) < 2:
        return None
    order = np.argsort(radius[chosen], kind="stable")
    return [pool[chosen[int(k)]].copy() for k in order]


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("the input is not one decoded get_object_pose context")
        pts = _points(data)
        if pts is None:
            return _abstain("the capture supplies fewer than three finite world points, so "
                            "no measured knob front can be defined")
        centre, normal_pca, sing = _pca(pts)
        if centre is None or normal_pca is None or sing is None:
            return _abstain("the measured cloud decomposition failed; no front can be defined")
        if float(sing[0]) < 1e-9:
            return _abstain("the measured cloud collapses to a single point; no front can be "
                            "defined")
        if float(sing[1]) < 1e-3 * float(sing[0]):
            return _abstain("the measured cloud collapses to a line; the front normal is "
                            "undefined")

        hypotheses = []
        primary = _plane_normal(pts, centre, normal_pca)
        if primary is not None:
            hypotheses.append(primary)
        hypotheses.append((normal_pca,
                           "pca_thin: unweighted thin axis of the measured cloud"))
        hint, hint_note = _obb_hint(data)
        if hint is not None:
            hypotheses.append((hint, hint_note))

        notes = []
        for normal_raw, method_note in hypotheses:
            if normal_raw is None:
                continue
            normal = _sign(pts, centre, normal_raw)
            if normal is None:
                notes.append("%s: no finite normal" % method_note)
                continue
            frame = _in_plane(pts, normal)
            if frame is None:
                notes.append("%s: no in-plane frame" % method_note)
                continue
            _c, u_axis, v_axis = frame
            seats, tol, ladder_notes = _ladder(pts, centre, normal, u_axis, v_axis)
            notes.append("%s -> %s" % (method_note, "; ".join(ladder_notes)))
            if seats is None or len(seats) < 2:
                continue
            seats = [np.asarray(s, dtype=float).reshape(3) for s in seats[:4]]
            if len(seats) < 2:
                continue
            quats = _roll_quats(normal, u_axis, len(seats))
            if quats is None or len(quats) != len(seats):
                notes.append("%s: no finite probe orientation" % method_note)
                continue
            probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                       "quaternion_xyzw": np.asarray(q, dtype=float).reshape(4)}
                      for p, q in zip(seats, quats)]
            ok, why = _accept(pts, centre, normal, probes)
            if not ok:
                notes.append("%s: rejected (%s)" % (method_note, why))
                continue
            seat_arr = np.asarray(seats, dtype=float)
            rolls = [float(v) for v in TARGET_ROLLS[len(seats)]]
            reason = ("%s; %d measured knob-front seats inside the declared %.4f m front band "
                      "(max |plane offset| %.5f m), min seat separation %.5f m, measured "
                      "contact spread %.5f m, per-seat wrist rolls %s deg about TCP +X = "
                      "-outward_normal with TCP +Y in the declared front plane; the outward "
                      "sign is the declared emptier-side convention and is re-conciled by the "
                      "consumer"
                      % (method_note, len(probes), float(tol),
                         float(_offsets(seat_arr, centre, normal).max()),
                         _min_sep(seat_arr),
                         float(np.max(np.linalg.norm(
                             seat_arr[:, None, :] - seat_arr[None, :, :], axis=2))),
                         str(rolls)))
            return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                    "probes": probes, "reason": reason}
        return _abstain("the measured points do not define a front that carries two seats at "
                        "least 0.0078125 m apart inside the declared 0.006 m plane band; "
                        + " | ".join(notes))
    except Exception as exc:  # noqa: BLE001
        return _abstain("the finger-seat ladder could not be computed: %s" % (exc,))

"""Sparse-capture Lift2 finger-seat ladder - OBB-anchored direction search.

Decision method (candidate_02)
------------------------------
* Front normal: a parameterised direction search, not a consensus sampler. The
  candidate directions are a deterministic Fibonacci sphere (256 directions)
  plus the declared OBB thin axis, its opposite and the PCA thin direction.
  Every direction is scored by how much of the measured cloud it can explain -
  the count of measured points inside the declared 6 mm front band about the
  measured centroid - then by the median absolute offset, then by agreement with
  the OBB thin axis, which is the only orientation prior the public capture
  carries. The winner is accepted as the declared front normal.
* Outward sign: declared convention - the emptier side of the fitted plane; the
  OBB axis order is sign ambiguous, so the sign is not read from the OBB.
* Seat ladder: angular-sector binning of the in-plane offsets about the measured
  in-plane centroid. The patch is split into 2-4 equal sectors and each sector
  contributes its farthest measured point, so the seats cover different sides of
  the visible knob front instead of piling up on one ridge. Seats are *measured
  points* (seat-to-measured-point distance exactly zero) and the sector count is
  reduced until every pair clears the separation gate.
* Wrist ladder: TCP +X = -outward_normal for every probe, +Y in the declared
  front plane, with one roll per probe about +X (0/90 for two, 0/60/120 for
  three, 0/45/90/135 for four); max pairwise finger-axis angle is 90/120/135 deg.

Abstention: null normal and null probes for a cloud with fewer than three finite
points, a point/line collapse, no finite fitted normal, or a measured patch with
no two sectors that keep the declared 0.0078125 m separation at an offset the
declared normal explains. Abstention is never success.
"""

import base64
import io
import math

import numpy as np

# --- declared public constants (mirrors the frozen evaluation parameters) ----
MIN_SEP_M = 0.0078125          # min_probe_separation_m gate
SEP_REQ_M = 0.0090             # internal safety margin above the gate
SEAT_RADIUS_M = 0.0078125      # max_probe_surface_distance_m gate
PLANE_OFFSET_M = 0.006         # max_probe_plane_offset_m gate
OFFSET_LEVELS_M = (0.0035, 0.0050, 0.0058)   # < PLANE_OFFSET_M with margin
SPREAD_REF_M = 0.020           # contact_spread_m ranking reference
ROLL_REF_DEG = 90.0            # probe_roll_diversity_deg ranking reference
TARGET_ROLLS = {2: (0.0, 90.0),
                3: (0.0, 60.0, 120.0),
                4: (0.0, 45.0, 90.0, 135.0)}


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


def _points(data):
    """Finite (N,3) measured cloud, or None when the evidence is unusable."""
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


def _pca(points):
    centre = points.mean(axis=0)
    try:
        _u, sing, vt = np.linalg.svd(points - centre, full_matrices=False)
    except np.linalg.LinAlgError:
        return None, None, None
    if sing.size < 3 or not np.all(np.isfinite(sing)):
        return None, None, None
    return centre, _unit(vt[2]), sing


def _in_plane(points, normal):
    """Deterministic in-plane frame (u, v) of the measured patch."""
    centre = points.mean(axis=0)
    flat = points - centre
    flat = flat - np.outer(flat @ normal, normal)
    try:
        _u, sing, vt = np.linalg.svd(flat, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    u = float(sing[0]) if sing.size else 0.0
    cand = None
    if sing.size >= 2 and math.isfinite(u):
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


def _sign(points, centre, normal):
    """Declared outward convention: the emptier side of the fitted plane.

    The measured cloud is a partial view, so the free (robot-facing) side has
    fewer measured points beyond a 50 mm stand-off. Ties are broken
    deterministically on the largest-magnitude component; the A4 consumer
    re-signs the declared normal toward its own base anyway.
    """
    best = None
    for sign in (1.0, -1.0):
        cand = sign * np.asarray(normal, dtype=float)
        r = (points - centre) @ cand
        far = r > 0.05
        occ = float(np.mean(far))
        mass = float(np.sum(r[far] - 0.05))
        narrow = float(np.mean(r > 0.03125))
        key = (round(occ, 9), round(mass, 9), round(narrow, 9))
        if best is None or key < best[0]:
            best = (key, cand, sign)
    if best is None:
        return _unit(normal)
    if best[0] == (0.0, 0.0, 0.0):
        arr = best[1]
        k = int(np.argmax(np.abs(arr)))
        if arr[k] < 0.0:
            arr = -arr
    return _unit(arr)


def _min_sep(points):
    worst = float("inf")
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            worst = min(worst, float(np.linalg.norm(points[i] - points[j])))
    return worst


def _target_count(radius_max):
    """Probe count from the measured in-plane radius of the patch."""
    diameter = 2.0 * float(radius_max)
    if diameter >= 0.030:
        return 4
    if diameter >= 0.018:
        return 3
    return 2


def _roll_quats(normal, u_axis, count):
    """Per-probe wrist rolls about the shared approach axis -outward_normal."""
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


def _farthest_pair(pool):
    """Last-resort two seats: the measured pair with the largest separation."""
    chord = np.linalg.norm(pool[:, None, :] - pool[None, :, :], axis=2)
    flat = int(np.argmax(chord))
    i, j = divmod(flat, pool.shape[0])
    if i == j:
        return None
    return [pool[i].copy(), pool[j].copy()]


def _ladder(pts, centre, normal, u_axis, v_axis):
    """Seat selection at the tightest offset level that supports a legal ladder."""
    notes = []
    for tol in OFFSET_LEVELS_M:
        off = np.abs((pts - centre) @ normal)
        pool = pts[off <= tol]
        notes.append("|offset|<=%.4f m keeps %d/%d measured points" % (tol, pool.shape[0], pts.shape[0]))
        if pool.shape[0] < 2:
            continue
        seats = _seats(pool, centre, normal, u_axis, v_axis)
        if seats is None or len(seats) < 2:
            continue
        if _min_sep(seats) < SEP_REQ_M:
            continue
        return seats, tol, notes
    # deepest offset level, farthest measured pair as the honest fallback
    off = np.abs((pts - centre) @ normal)
    pool = pts[off <= OFFSET_LEVELS_M[-1]]
    if pool.shape[0] >= 2:
        seats = _farthest_pair(pool)
        if seats is not None and _min_sep(seats) >= MIN_SEP_M:
            return seats, OFFSET_LEVELS_M[-1], notes
    return None, None, notes


def run(inputs):
    try:
        data = _restore(inputs)
        if not isinstance(data, dict):
            return _abstain("input is not one decoded get_object_pose context")
        pts = _points(data)
        if pts is None:
            return _abstain("the capture supplies no world point cloud with three or more "
                            "finite 3-D points, so no front can be defined")

        centre, normal_pca, sing = _pca(pts)
        if centre is None or normal_pca is None or sing is None:
            return _abstain("point-cloud decomposition failed; no front can be defined")
        if float(sing[0]) < 1e-9:
            return _abstain("measured cloud collapses to a single point")
        if float(sing[1]) < 1e-3 * float(sing[0]):
            return _abstain("measured cloud collapses to a line; the front normal is undefined")

        found = _plane_normal(pts, data, centre, normal_pca)
        if found is None:
            return _abstain("no finite front normal is supported by the measured points")
        normal_raw, method_note = found
        normal = _sign(pts, centre, normal_raw)
        if normal is None:
            return _abstain("no finite front normal is supported by the measured points")

        frame = _in_plane(pts, normal)
        if frame is None:
            return _abstain("no in-plane frame could be built on the declared front")
        _c, u_axis, v_axis = frame

        seats, tol, notes = _ladder(pts, centre, normal, u_axis, v_axis)
        if seats is None or len(seats) < 2:
            return _abstain("the measured points do not support two seats separated by the "
                            "declared 0.0078125 m on a front the declared normal explains "
                            "(" + "; ".join(notes) + ")")
        seats = seats[:4]
        if len(seats) < 2:
            return _abstain("fewer than two measured contact seats survive the separation gate")

        quats = _roll_quats(normal, u_axis, len(seats))
        if quats is None or len(quats) != len(seats):
            return _abstain("no finite probe orientation could be constructed")

        probes = [{"position_world": np.asarray(p, dtype=float).reshape(3),
                   "quaternion_xyzw": np.asarray(q, dtype=float).reshape(4)}
                  for p, q in zip(seats, quats)]

        offsets = [abs(float((p - centre) @ normal)) for p in seats]
        rolls = TARGET_ROLLS[len(seats)]
        reason = ("%s; %d measured seats at |plane offset| <= %.4f m, min separation %.4f m, "
                  "per-seat wrist rolls %s deg about TCP +X = -outward_normal, TCP +Y in the "
                  "declared front plane; outward sign is the declared convention and is "
                  "re-conciled by the consumer"
                  % (method_note, len(probes), max(offsets), _min_sep(seats),
                     str([float(v) for v in rolls])))
        return {"outward_normal_world": np.asarray(normal, dtype=float).reshape(3),
                "probes": probes, "reason": reason}
    except Exception as exc:  # noqa: BLE001
        return _abstain("finger-seat ladder could not be computed: %s" % (exc,))


# --- OBB-anchored direction search ------------------------------------------
BAND_M = 0.0058            # declared front band used to score one direction
FIB_DIRECTIONS = 256


def _quat_wxyz_matrix(quat):
    """Rotation of a WXYZ quaternion, or None when it is unusable."""
    arr = _array(quat)
    if arr is None or arr.shape != (4,):
        return None
    if not np.all(np.isfinite(arr)):
        return None
    w, x, y, z = (float(v) for v in arr)
    nrm = math.sqrt(w * w + x * x + y * y + z * z)
    if not math.isfinite(nrm) or nrm < 1e-9:
        return None
    w, x, y, z = w / nrm, x / nrm, y / nrm, z / nrm
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _obb_prior(data):
    """Thin-axis direction of the declared partial-view OBB, or None."""
    rot = _quat_wxyz_matrix(data.get("obb_quaternion_wxyz") if isinstance(data, dict) else None)
    extent = _array(data.get("obb_extent_m") if isinstance(data, dict) else None)
    if rot is None or extent is None or extent.shape != (3,):
        return None
    if not np.all(np.isfinite(extent)):
        return None
    axis = int(np.argmin(extent))
    return _unit(rot[:, axis])


def _fibonacci(count):
    i = np.arange(count, dtype=float) + 0.5
    z = 1.0 - 2.0 * i / float(count)
    r = np.sqrt(np.clip(1.0 - z * z, 0.0, 1.0))
    theta = math.pi * (1.0 + math.sqrt(5.0)) * i
    return np.column_stack([r * np.cos(theta), r * np.sin(theta), z])


def _plane_normal(pts, data, centre, normal_pca):
    prior = _obb_prior(data)
    dirs = _fibonacci(FIB_DIRECTIONS)
    extra = [d for d in (prior, None if prior is None else -prior, normal_pca,
                         None if normal_pca is None else -normal_pca,
                         np.array([0.0, 0.0, 1.0])) if d is not None]
    dirs = np.vstack([dirs, np.asarray(extra, dtype=float)])
    norm = np.linalg.norm(dirs, axis=1)
    keep = norm > 1e-12
    dirs = dirs[keep] / norm[keep][:, None]
    if dirs.shape[0] == 0:
        return None

    offs = np.abs((pts[None, :, :] - centre) @ dirs.T)      # (D, N)
    in_band = np.sum(offs <= BAND_M, axis=1)
    med = np.median(offs, axis=1)
    align = np.abs(dirs @ prior) if prior is not None else np.zeros(dirs.shape[0])
    order = np.lexsort((np.arange(dirs.shape[0]), -align, med, -in_band))
    best = int(order[0])
    normal = _unit(dirs[best])
    if normal is None:
        return None
    note = ("obb_anchored_direction_search: %d candidate directions scored by declared-band "
            "coverage, winner explains %d/%d measured points inside %.4f m with median "
            "|offset| %.4f m (OBB thin-axis prior %s)"
            % (dirs.shape[0], int(in_band[best]), int(pts.shape[0]), BAND_M,
               float(med[best]), "used" if prior is not None else "unavailable"))
    return normal, note


# --- angular-sector seat ladder ---------------------------------------------
def _seats(pool, centre, normal, u_axis, v_axis):
    flat = pool - centre
    xy = np.column_stack([flat @ u_axis, flat @ v_axis])
    radius = np.linalg.norm(xy, axis=1)
    angles = np.arctan2(xy[:, 1], xy[:, 0])
    target = min(_target_count(float(radius.max()) if radius.size else 0.0),
                 int(pool.shape[0]))
    for count in range(int(target), 1, -1):
        edges = np.linspace(-math.pi, math.pi, count + 1)
        bin_id = np.clip(np.digitize(angles, edges) - 1, 0, count - 1)
        chosen = []
        for sector in range(count):
            cand = np.where(bin_id == sector)[0]
            if cand.size == 0:
                continue
            j = int(cand[np.lexsort((cand, -radius[cand]))[0]])
            chosen.append(j)
        if len(chosen) < 2:
            continue
        seats = [pool[j].copy() for j in chosen]
        if _min_sep(seats) >= SEP_REQ_M:
            order = np.lexsort((np.arange(len(seats)), np.asarray([radius[j] for j in chosen])))
            return [seats[int(k)] for k in order]
    return None

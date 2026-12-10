"""candidate_03 -- weighted rank aggregation over several independent rankers.

Decision method
---------------
Rather than collapsing everything into a single hand-weighted score, this tool
runs a small committee of *independent* rankers that each look at one aspect of
the public evidence, converts each ranker into a rank order, and fuses the rank
orders with a weighted Borda count.  A candidate therefore has to be consistently
good, not merely good on one axis, to win:

  R1  lateral distance of the gripper centre from a blended (cloud + sampler
      consensus) upright-axis estimate                                weight 3.0
  R2  closing-axis perpendicularity error |90deg - angle(+Y, axis)|  weight 3.0
  R3  lateral distance from the cloud-only circle-fit axis           weight 1.5
  R4  lateral distance from the sampler-only consensus axis          weight 1.5
  R5  vertical offset from the cup mid height                        weight 1.0
  R6  |gripper-centre distance to the observed cloud - cup radius|
      (the centre of a well-framed grasp sits one radius from the
      observed wall, not on it and not in free space)                 weight 1.0
  R7  approach-axis verticality |approach . cup axis| (a side grasp
      keeps the wrist clear of the table/shelf)                      weight 0.75
  R8  jaw symmetry |d+ - d-| for pads placed at the estimated radius  weight 1.0

Rankers whose evidence is absent (for example a cloud-based ranker with N = 0)
are skipped and the remaining weights are renormalised, so an empty surface
observation degrades gracefully instead of forcing a rejection: the sampler can
still have produced geometric candidates.  Ties are broken by a continuous
weighted sum of the same normalised measurements, then by candidate index.

The final ordering is lexicographic in (standoff tier, Borda score, continuous
tie-break, index); unusable entries go last, so the result is always a full
permutation of the K aligned indices.  World metres and XYZW quaternions with
+X approach, +Y closing, +Z binormal follow the frozen contract unchanged.
"""

import numpy as np

STANDOFF_MIN = 0.03
STANDOFF_MAX = 0.18
UP = np.array([0.0, 0.0, 1.0])


# --------------------------------------------------------------------------
# input normalisation
# --------------------------------------------------------------------------
def _unwrap(value):
    if isinstance(value, dict):
        if value.get("__ours_type__") == "dict" and isinstance(value.get("items"), dict):
            return value["items"]
    return value


def _to_array(value):
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        try:
            return np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict):
        payload = value
        if payload.get("__ours_type__") == "dict" and isinstance(payload.get("items"), dict):
            payload = payload["items"]
        if "npy" in payload:
            import base64
            import io

            try:
                raw = base64.b64decode(payload["npy"])
                return np.asarray(np.load(io.BytesIO(raw), allow_pickle=False), dtype=float)
            except Exception:
                return None
        if "items" in payload:
            items = payload.get("items")
            try:
                arr = np.asarray(items if items is not None else [], dtype=float)
            except (TypeError, ValueError):
                return None
            shape = payload.get("shape")
            if isinstance(shape, (list, tuple)) and arr.ndim == 1 and len(shape) == 2:
                try:
                    total = int(shape[0]) * int(shape[1])
                except (TypeError, ValueError):
                    total = -1
                if arr.size == total and total >= 0:
                    arr = arr.reshape(int(shape[0]), int(shape[1]))
            return arr
        return None
    try:
        return np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None


def rows(value, width):
    arr = _to_array(_unwrap(value))
    if arr is None:
        return np.zeros((0, width))
    arr = np.asarray(arr, dtype=float)
    if arr.size == 0:
        return np.zeros((0, width))
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.ndim > 2:
        arr = arr.reshape(arr.shape[0], -1)
    if arr.shape[1] < width:
        return np.zeros((0, width))
    return arr[:, :width]


def finite_rows(value, width):
    arr = rows(value, width)
    if arr.shape[0] == 0:
        return np.zeros((0, width))
    return arr[np.all(np.isfinite(arr), axis=1)]


def quat_matrix(q):
    q = np.asarray(q, dtype=float).reshape(4)
    n = float(np.linalg.norm(q))
    if not np.isfinite(n) or n < 1e-9:
        return None
    x, y, z, w = q / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------
def circle_fit(points2):
    points2 = np.asarray(points2, dtype=float)
    if points2.shape[0] < 6:
        return None
    mean = points2.mean(axis=0)
    q = points2 - mean
    a = np.c_[2.0 * q[:, 0], 2.0 * q[:, 1], np.ones(len(q))]
    b = (q ** 2).sum(axis=1)
    try:
        sol, *_ = np.linalg.lstsq(a, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(sol)):
        return None
    centre = sol[:2] + mean
    r2 = sol[2] + float(sol[0] ** 2 + sol[1] ** 2)
    if not np.isfinite(r2) or r2 <= 0:
        return None
    return centre, float(np.sqrt(r2))


def robust_circle(points2):
    points2 = np.asarray(points2, dtype=float)
    keep = np.ones(len(points2), dtype=bool)
    result = None
    for _ in range(6):
        sel = points2[keep]
        if sel.shape[0] < 8:
            break
        got = circle_fit(sel)
        if got is None:
            return None
        centre, radius = got
        dist = np.linalg.norm(points2 - centre, axis=1)
        residual = np.abs(dist - radius)
        med = float(np.median(residual))
        mad = float(np.median(np.abs(residual - med))) * 1.4826 + 1e-6
        thresh = max(0.006, med + 2.5 * mad)
        new_keep = residual <= thresh
        if new_keep.sum() < 8:
            break
        result = (centre, radius, float(new_keep.mean()))
        if np.array_equal(new_keep, keep):
            break
        keep = new_keep
    return result


def consensus_centre(points3, band=0.008):
    points3 = np.asarray(points3, dtype=float)
    if points3.shape[0] == 0:
        return None
    if points3.shape[0] == 1:
        return points3[0].copy()
    dist = np.linalg.norm(points3[:, None, :] - points3[None, :, :], axis=2)
    weight = (dist <= band).sum(axis=1)
    best = int(np.argmax(weight))
    core = points3[dist[best] <= band]
    centre = core.mean(axis=0)
    core2 = points3[np.linalg.norm(points3 - centre, axis=1) <= band]
    return (core2.mean(axis=0) if core2.shape[0] else centre)


def perp_error_deg(closing, axis):
    n = float(np.linalg.norm(axis))
    if not np.isfinite(n) or n < 1e-9:
        return 90.0
    cosine = float(np.clip(abs(float(np.dot(closing, axis / n))), 0.0, 1.0))
    return float(np.degrees(np.arcsin(cosine)))


def lateral_to(name, position, point, axis=UP):
    if point is None:
        return None
    n = float(np.linalg.norm(axis))
    v = np.asarray(position, dtype=float) - np.asarray(point, dtype=float)
    if not np.isfinite(n) or n < 1e-9:
        return float(np.linalg.norm(v))
    u = np.asarray(axis, dtype=float) / n
    return float(np.linalg.norm(v - float(np.dot(v, u)) * u))


# --------------------------------------------------------------------------
# candidate table
# --------------------------------------------------------------------------
class Candidate(object):
    __slots__ = ("idx", "valid", "pos", "pre", "closing", "approach", "standoff")

    def __init__(self, idx):
        self.idx = idx
        self.valid = False
        self.pos = None
        self.pre = None
        self.closing = None
        self.approach = None
        self.standoff = float("nan")


def build_candidates(grasp_pos, pre_pos, grasp_q, pre_q):
    count = int(grasp_pos.shape[0])
    out = []
    for i in range(count):
        cand = Candidate(i)
        if i >= pre_pos.shape[0] or i >= grasp_q.shape[0] or i >= pre_q.shape[0]:
            out.append(cand)
            continue
        pos = np.asarray(grasp_pos[i], dtype=float)
        pre = np.asarray(pre_pos[i], dtype=float)
        if not (np.all(np.isfinite(pos)) and np.all(np.isfinite(pre))):
            out.append(cand)
            continue
        rot = quat_matrix(grasp_q[i])
        if rot is None:
            out.append(cand)
            continue
        cand.pos = pos
        cand.pre = pre
        cand.closing = rot[:, 1]
        cand.approach = rot[:, 0]
        cand.standoff = float(np.linalg.norm(pre - pos))
        cand.valid = True
        out.append(cand)
    return out


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
def run(inputs):
    data = _unwrap(inputs if isinstance(inputs, dict) else {})
    if not isinstance(data, dict):
        data = {}

    grasp_pos = rows(data.get("grasp_positions"), 3)
    pre_pos = rows(data.get("pregrasp_positions"), 3)
    grasp_q = rows(data.get("grasp_quaternions_xyzw"), 4)
    pre_q = rows(data.get("pregrasp_quaternions_xyzw"), 4)
    cloud = finite_rows(data.get("observed_cloud"), 3)

    cands = build_candidates(grasp_pos, pre_pos, grasp_q, pre_q)
    if len(cands) == 0:
        return {
            "status": "no_candidate",
            "reason": "the aligned candidate lists are empty for this view",
        }

    axis = UP.copy()
    valid = [c for c in cands if c.valid]
    positions = np.array([c.pos for c in valid], dtype=float) if valid else np.zeros((0, 3))

    # ---- scene evidence -------------------------------------------------
    z_mid = None
    if cloud.shape[0] >= 8:
        z_mid = float(np.median(cloud[:, 2]))
    elif positions.shape[0]:
        z_mid = float(np.median(positions[:, 2]))

    cloud_centre = None
    cloud_radius = None
    if cloud.shape[0] >= 24:
        spread = float(np.max(np.ptp(cloud[:, :2], axis=0)))
        if spread > 0.01:
            fit = robust_circle(cloud[:, :2])
            if fit is not None:
                centre2, r_fit, inlier = fit
                if 0.012 <= r_fit <= 0.09 and inlier >= 0.4:
                    cloud_centre = np.asarray(centre2, dtype=float)
                    if 0.015 <= r_fit <= 0.07:
                        cloud_radius = float(r_fit)
            if cloud_centre is None:
                lo = np.percentile(cloud[:, :2], 10.0, axis=0)
                hi = np.percentile(cloud[:, :2], 90.0, axis=0)
                cloud_centre = 0.5 * (lo + hi)
    if cloud_radius is None and cloud.shape[0] >= 8:
        lo = np.percentile(cloud[:, :2], 5.0, axis=0)
        hi = np.percentile(cloud[:, :2], 95.0, axis=0)
        cloud_radius = float(np.clip(0.5 * float(np.max(hi - lo)), 0.015, 0.06))
    if cloud_radius is None:
        cloud_radius = 0.030

    consensus = None
    if positions.shape[0]:
        got = consensus_centre(positions[:, :2])
        if got is not None:
            consensus = np.asarray(got, dtype=float).reshape(2)

    blended = None
    if cloud_centre is not None and consensus is not None:
        blended = 0.5 * (np.asarray(cloud_centre, dtype=float).reshape(2) + consensus)
    elif cloud_centre is not None:
        blended = np.asarray(cloud_centre, dtype=float).reshape(2)
    elif consensus is not None:
        blended = consensus
    blended3 = None
    if blended is not None:
        blended3 = np.array([float(blended[0]), float(blended[1]),
                             float(z_mid if z_mid is not None else 0.0)])
    cloud3 = None
    if cloud_centre is not None:
        cloud3 = np.array([float(cloud_centre[0]), float(cloud_centre[1]),
                           float(z_mid if z_mid is not None else 0.0)])
    consensus3 = None
    if consensus is not None:
        consensus3 = np.array([float(consensus[0]), float(consensus[1]),
                               float(z_mid if z_mid is not None else 0.0)])

    # ---- per-candidate measurements -------------------------------------
    measurements = {}
    for cand in cands:
        if not cand.valid:
            continue
        standoff = cand.standoff if np.isfinite(cand.standoff) else STANDOFF_MIN
        over = max(0.0, STANDOFF_MIN - standoff) + max(0.0, standoff - STANDOFF_MAX)
        values = {
            "tier": 0 if over <= 1e-9 else 1,
            "r1": lateral_to("blend", cand.pos, blended3, axis),
            "r2": perp_error_deg(cand.closing, axis),
            "r3": lateral_to("cloud", cand.pos, cloud3, axis),
            "r4": lateral_to("consensus", cand.pos, consensus3, axis),
            "r5": (abs(float(cand.pos[2]) - z_mid) if z_mid is not None else None),
            "r6": None,
            "r7": abs(float(np.dot(cand.approach, axis / float(np.linalg.norm(axis))))),
            "r8": None,
        }
        if cloud.shape[0]:
            centre_gap = float(np.min(np.linalg.norm(cloud - cand.pos[None, :], axis=1)))
            values["r6"] = abs(centre_gap - cloud_radius)
            pad_plus = cand.pos + cloud_radius * cand.closing
            pad_minus = cand.pos - cloud_radius * cand.closing
            d_plus = float(np.linalg.norm((pad_plus - cons_or_zero(blended3)) -
                                          float(np.dot(pad_plus - cons_or_zero(blended3), axis)) * axis))
            d_minus = float(np.linalg.norm((pad_minus - cons_or_zero(blended3)) -
                                           float(np.dot(pad_minus - cons_or_zero(blended3), axis)) * axis))
            values["r8"] = 0.5 * abs(d_plus - d_minus)
        measurements[cand.idx] = values

    weights = {
        "r1": 3.0, "r2": 3.0, "r3": 1.5, "r4": 1.5,
        "r5": 1.0, "r6": 1.0, "r7": 0.75, "r8": 1.0,
    }
    keys = [k for k in ("r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8")
            if any(measurements[i][k] is not None for i in measurements)]

    # ---- weighted Borda fusion -----------------------------------------
    borda = dict((i, 0.0) for i in measurements)
    continuous = dict((i, 0.0) for i in measurements)
    for key in keys:
        pool = [(measurements[i][key], i) for i in measurements if measurements[i][key] is not None]
        if len(pool) < 1:
            continue
        pool.sort()
        span = 0.0
        if len(pool) > 1:
            span = float(pool[-1][0]) - float(pool[0][0])
        weight = weights.get(key, 1.0)
        for rank, (value, i) in enumerate(pool):
            borda[i] += weight * float(rank)
            if span > 1e-12:
                continuous[i] += weight * (float(value) - float(pool[0][0])) / span
            else:
                continuous[i] += 0.0

    scored = []
    for cand in cands:
        if not cand.valid:
            scored.append(((1, 1e9, 1e9, float(cand.idx)), cand.idx))
            continue
        values = measurements[cand.idx]
        scored.append(((values["tier"], borda[cand.idx], continuous[cand.idx], float(cand.idx)),
                       cand.idx))
    scored.sort(key=lambda item: item[0])
    order = [int(idx) for _key, idx in scored]
    return {"selection_index": int(order[0]), "ranking": order}


def cons_or_zero(point):
    if point is None:
        return np.zeros(3)
    return np.asarray(point, dtype=float)

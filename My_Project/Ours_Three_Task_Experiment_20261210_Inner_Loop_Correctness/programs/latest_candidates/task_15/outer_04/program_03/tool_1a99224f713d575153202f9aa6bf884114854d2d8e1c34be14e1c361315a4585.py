"""candidate_02 -- multi-hypothesis jaw-straddle simulation.

Decision method
---------------
Instead of scoring candidates against one fixed axis estimate, this tool models
the physical act of closing the jaws:

1. It builds a small set of explicit *cup-axis hypotheses* from public evidence
   only:
      - H_cloud: a trimmed algebraic circle fit through the observed surface
        cloud projected to world XY (plausibility-gated by the fitted radius and
        the inlier fraction);
      - H_consensus: the densest cluster of the sampler's own candidate
        positions (its object-centre vote);
      - H_cloudmean: the robust central region of the observed cloud;
      - H_median: the per-axis median of the candidate positions.
   Each hypothesis carries a weight derived from its own reliability, so no
   single estimator decides the answer alone.
2. For every candidate it places the two finger pads at
   p +/- r * closing_axis (r = cup radius estimated from the same evidence) and
   evaluates, per hypothesis:
      - the *height mismatch* of the two pads along the cup axis (pads must sit
        at the same height on the wall, so a closing axis aligned with the cup
        axis scores worst);
      - the *wall alignment* error of each pad against the cylinder of radius r
        (both pads should land on the wall, not in free space);
      - pad *symmetry* (|d+ - d-|), which penalises gripping a single wall;
      - the centre-to-axis lateral offset (one jaw would otherwise close on the
        far wall while the other misses);
      - vertical offset from the cup mid height;
      - pad-level support by the observed cloud, when a cloud exists.
3. Hypothesis scores are combined with a 0.6/0.4 mean/max blend (the max term
   keeps the decision from depending on a single possibly-biased hypothesis).
4. The ranking sorts by an explicit standoff tier (the sampler's declared
   0.03-0.18 m window) and then by the blended score.  Unusable entries are
   appended last so the ranking is always a full permutation of the K indices.

World-frame metres and XYZW quaternions with +X approach, +Y closing and
+Z binormal are used exactly as the frozen contract declares them.
"""

import numpy as np

STANDOFF_MIN = 0.03
STANDOFF_MAX = 0.18
UP = np.array([0.0, 0.0, 1.0])
DEFAULT_RADIUS = 0.030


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
# hypotheses
# --------------------------------------------------------------------------
def build_hypotheses(cands, cloud):
    """Return (hypotheses, radius, z_mid) where hypotheses are (centre2, weight)."""
    valid_pos = np.array([c.pos for c in cands if c.valid], dtype=float)
    z_mid = None
    if cloud.shape[0] >= 8:
        z_mid = float(np.median(cloud[:, 2]))
    elif valid_pos.shape[0]:
        z_mid = float(np.median(valid_pos[:, 2]))

    radius = None
    hyps = []

    if cloud.shape[0] >= 24:
        spread = float(np.max(np.ptp(cloud[:, :2], axis=0)))
        if spread > 0.01:
            fit = robust_circle(cloud[:, :2])
            if fit is not None:
                centre2, r_fit, inlier = fit
                if 0.012 <= r_fit <= 0.09:
                    quality = float(np.clip((inlier - 0.35) / 0.45, 0.0, 1.0))
                    if 0.015 <= r_fit <= 0.07:
                        radius = float(r_fit)
                    weight = float(np.clip(quality, 0.05, 1.0))
                    hyps.append((np.asarray(centre2, dtype=float), weight))
            lo = np.percentile(cloud[:, :2], 10.0, axis=0)
            hi = np.percentile(cloud[:, :2], 90.0, axis=0)
            hyps.append((0.5 * (lo + hi), 0.25))
            if radius is None:
                radius = float(np.clip(0.5 * float(np.max(hi - lo)), 0.015, 0.06))

    if valid_pos.shape[0]:
        cons = consensus_centre(valid_pos[:, :2])
        if cons is not None:
            cons = np.asarray(cons, dtype=float).reshape(2)
            dist = np.linalg.norm(valid_pos[:, :2] - cons[None, :], axis=1)
            agree = float((dist <= 0.01).mean())
            hyps.append((cons, float(np.clip(0.55 + 0.45 * agree, 0.15, 1.0))))
        med = np.median(valid_pos[:, :2], axis=0)
        hyps.append((np.asarray(med, dtype=float).reshape(2), 0.35))

    if radius is None or not np.isfinite(radius):
        radius = DEFAULT_RADIUS
    return hyps, float(radius), z_mid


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
            "reason": "no aligned pregrasp/grasp pair was supplied for this view",
        }

    hyps, radius, z_mid = build_hypotheses(cands, cloud)
    axis = UP.copy()
    radius = max(1e-3, float(radius))

    scored = []
    for cand in cands:
        if not cand.valid:
            scored.append(((1, 1e9, float(cand.idx)), cand.idx))
            continue

        standoff = cand.standoff if np.isfinite(cand.standoff) else STANDOFF_MIN
        over = max(0.0, STANDOFF_MIN - standoff) + max(0.0, standoff - STANDOFF_MAX)
        tier = 0 if over <= 1e-9 else 1

        closing = np.asarray(cand.closing, dtype=float)
        pad_plus = cand.pos + radius * closing
        pad_minus = cand.pos - radius * closing
        axial_mismatch = abs(float(np.dot(pad_plus - pad_minus, axis))) / 2.0

        per_hyp = []
        for centre2, weight in hyps:
            origin = np.array([centre2[0], centre2[1], 0.0])
            lateral = float(np.linalg.norm((cand.pos - origin) - float(np.dot(cand.pos - origin, axis)) * axis))
            d_plus = float(np.linalg.norm((pad_plus - origin) - float(np.dot(pad_plus - origin, axis)) * axis))
            d_minus = float(np.linalg.norm((pad_minus - origin) - float(np.dot(pad_minus - origin, axis)) * axis))
            wall = 0.5 * (abs(d_plus - radius) + abs(d_minus - radius))
            symmetry = 0.5 * abs(d_plus - d_minus)
            value = (1000.0 * axial_mismatch
                     + 1000.0 * wall
                     + 300.0 * symmetry
                     + 1000.0 * lateral)
            per_hyp.append((weight, value))
        if per_hyp:
            total_w = sum(w for w, _ in per_hyp)
            mean_value = sum(w * v for w, v in per_hyp) / max(total_w, 1e-9)
            max_value = max(v for _w, v in per_hyp)
            score = 0.6 * mean_value + 0.4 * max_value
        else:
            score = 1e6

        if z_mid is not None:
            score += 40.0 * max(0.0, abs(float(cand.pos[2]) - z_mid) - 0.045)

        if cloud.shape[0]:
            d_plus_cloud = float(np.min(np.linalg.norm(cloud - pad_plus[None, :], axis=1)))
            d_minus_cloud = float(np.min(np.linalg.norm(cloud - pad_minus[None, :], axis=1)))
            pad_gap = min(d_plus_cloud, d_minus_cloud)
            score += 200.0 * max(0.0, pad_gap - 0.03)

        scored.append(((tier, score, float(cand.idx)), cand.idx))

    scored.sort(key=lambda item: item[0])
    order = [int(idx) for _key, idx in scored]
    return {"selection_index": int(order[0]), "ranking": order}

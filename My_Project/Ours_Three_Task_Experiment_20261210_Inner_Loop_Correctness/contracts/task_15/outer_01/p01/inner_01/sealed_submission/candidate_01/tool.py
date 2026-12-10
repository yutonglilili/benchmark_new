"""candidate_01 -- robust axis estimation plus a deterministic tiered cost.

Decision method
---------------
1. Normalise the aligned (pregrasp, grasp) candidate lists and the observed cup
   cloud without assuming a particular transport encoding.
2. Estimate the cup upright axis line from public evidence only:
     * a trimmed algebraic circle fit through the observed surface cloud
       (world XY projection), accepted when the fitted radius is physically
       plausible for a cup and the inlier fraction is high;
     * a density-consensus centre of the sampler's own candidate positions
       (the sampler places several template families around its object
       estimate, so the densest cluster is a good object-centre prior);
       the two estimates are blended by their estimated reliability.
   The vertical span (z) of the cup is taken from the cloud when available,
   otherwise from the candidate positions themselves.
3. Score every candidate with an explicit cost built from the frozen metric
   semantics:
     - lateral distance of the gripper centre from the estimated upright axis
       (dominant term, scale 1000 per metre, exactly as the critic weights it);
     - closing-axis perpendicularity error in degrees, |90deg - angle(+Y, axis)|;
     - vertical offset of the gripper centre from the cup mid height;
     - distance from the gripper centre to the nearest observed cloud point
       (only a mild term: a centred grasp of a cup sits ~one radius away);
     - excess of the gripper centre outside a generously expanded cup AABB,
       so centres clearly above/below/beside the cup are demoted;
     - a lexicographic standoff tier using the sampler's declared 0.03-0.18 m
       window, so an out-of-window pair never outranks an in-window pair.
4. Sort by (standoff tier, cost, index).  Invalid entries (non-finite numbers or
   missing aligned partners) are emitted after all usable candidates so the
   returned ranking is always a full permutation of the K indices.

Coordinate conventions are those of the frozen contract: world-frame Lift2 TCP
positions in metres, XYZW quaternions whose columns are +X approach, +Y
closing, +Z binormal.  No frame is transposed or reinterpreted here.
"""

import numpy as np

STANDOFF_MIN = 0.03
STANDOFF_MAX = 0.18
UP = np.array([0.0, 0.0, 1.0])


# --------------------------------------------------------------------------
# input normalisation
# --------------------------------------------------------------------------
def _unwrap(value):
    """Accept a decoded value, a raw codec dict, or a JSON array descriptor."""
    if isinstance(value, dict):
        if value.get("__ours_type__") == "dict" and isinstance(value.get("items"), dict):
            return value["items"]
        if value.get("__ours_array__") and "items" in value:
            return value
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
    """Return an (n, width) float array, preserving row identity (no filtering)."""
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
    keep = np.all(np.isfinite(arr), axis=1)
    return arr[keep]


def quat_matrix(q):
    """XYZW unit quaternion -> 3x3 rotation mapping TCP-local vectors to world."""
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
    """Trimmed algebraic circle fit; returns (centre2, radius, inlier_fraction)."""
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
    """Densest cluster centroid of the sampler's own candidate positions."""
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


def axis_lateral(position, point, axis):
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
    __slots__ = ("idx", "valid", "pos", "pre", "rotation", "closing", "approach", "standoff")

    def __init__(self, idx):
        self.idx = idx
        self.valid = False
        self.pos = None
        self.pre = None
        self.rotation = None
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
        cand.rotation = rot
        cand.closing = rot[:, 1]
        cand.approach = rot[:, 0]
        cand.standoff = float(np.linalg.norm(pre - pos))
        cand.valid = True
        out.append(cand)
    return out


# --------------------------------------------------------------------------
# scene estimate
# --------------------------------------------------------------------------
def estimate_scene(cands, cloud):
    valid = [c for c in cands if c.valid]
    positions = np.array([c.pos for c in valid], dtype=float) if valid else np.zeros((0, 3))
    info = {
        "z_mid": None, "z_lo": None, "z_hi": None,
        "centre": None, "source": "none", "cloud_n": int(cloud.shape[0]),
    }
    if cloud.shape[0] >= 8:
        info["z_lo"] = float(np.percentile(cloud[:, 2], 2.0))
        info["z_hi"] = float(np.percentile(cloud[:, 2], 98.0))
        info["z_mid"] = float(np.median(cloud[:, 2]))
    elif positions.shape[0]:
        zs = positions[:, 2]
        info["z_mid"] = float(np.median(zs))
        info["z_lo"] = float(np.percentile(zs, 10.0)) - 0.02
        info["z_hi"] = float(np.percentile(zs, 90.0)) + 0.02

    cloud_centre = None
    cloud_weight = 0.0
    if cloud.shape[0] >= 24:
        spread = float(np.max(np.ptp(cloud[:, :2], axis=0)))
        if spread > 0.01:
            fit = robust_circle(cloud[:, :2])
            if fit is not None:
                centre2, radius, inlier = fit
                if 0.012 <= radius <= 0.09:
                    quality = float(np.clip((inlier - 0.35) / 0.45, 0.0, 1.0))
                    scale = 1.0 if 0.018 <= radius <= 0.07 else 0.6
                    cloud_centre = np.asarray(centre2, dtype=float)
                    cloud_weight = float(np.clip(quality * scale, 0.0, 1.0))
            if cloud_centre is None:
                lo = np.percentile(cloud[:, :2], 10.0, axis=0)
                hi = np.percentile(cloud[:, :2], 90.0, axis=0)
                cloud_centre = 0.5 * (lo + hi)
                cloud_weight = 0.25

    cand_centre = consensus_centre(positions[:, :2]) if positions.shape[0] else None
    cand_weight = 0.0
    if cand_centre is not None:
        cand_centre = np.asarray(cand_centre, dtype=float).reshape(2)
        if cloud_centre is None:
            cand_weight = 1.0
        else:
            dist = np.linalg.norm(positions[:, :2] - cand_centre[None, :], axis=1)
            agree = float((dist <= 0.01).mean())
            cand_weight = float(np.clip(0.6 + 0.4 * agree, 0.2, 1.0))

    centre2 = None
    if cloud_centre is not None and cand_centre is not None:
        total = cloud_weight + cand_weight
        if total <= 0:
            centre2 = cloud_centre
            info["source"] = "cloud"
        else:
            centre2 = (cloud_weight * cloud_centre + cand_weight * cand_centre) / total
            info["source"] = "cloud+consensus"
    elif cloud_centre is not None:
        centre2 = cloud_centre
        info["source"] = "cloud"
    elif cand_centre is not None:
        centre2 = cand_centre
        info["source"] = "consensus"

    if centre2 is not None:
        z = info["z_mid"] if info["z_mid"] is not None else 0.0
        info["centre"] = np.array([float(centre2[0]), float(centre2[1]), float(z)])
    return info


def _cup_box(cands, cloud, scene):
    """Generous world AABB of the cup, used only to demote clearly wrong centres."""
    if cloud.shape[0] >= 8:
        lo = np.percentile(cloud, 2.0, axis=0)
        hi = np.percentile(cloud, 98.0, axis=0)
    else:
        positions = np.array([c.pos for c in cands if c.valid], dtype=float)
        if positions.shape[0] == 0:
            return None
        lo = np.percentile(positions, 10.0, axis=0)
        hi = np.percentile(positions, 90.0, axis=0)
        if scene["z_mid"] is not None:
            lo[2] = min(lo[2], scene["z_mid"] - 0.045)
            hi[2] = max(hi[2], scene["z_mid"] + 0.045)
    return lo, hi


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
            "reason": "sample_grasp_pose returned no aligned pregrasp/grasp pair for this view",
        }

    scene = estimate_scene(cands, cloud)
    centre = scene["centre"]
    axis = UP.copy()
    z_mid = scene["z_mid"]
    box = _cup_box(cands, cloud, scene)

    scored = []
    for cand in cands:
        if not cand.valid:
            scored.append(((1, 1e9, float(cand.idx)), cand.idx))
            continue
        if centre is not None:
            lateral = axis_lateral(cand.pos, centre, axis)
        else:
            lateral = 0.0
        perp = perp_error_deg(cand.closing, axis)
        standoff = cand.standoff
        if not np.isfinite(standoff):
            standoff = STANDOFF_MIN
        over = max(0.0, STANDOFF_MIN - standoff) + max(0.0, standoff - STANDOFF_MAX)
        tier = 0 if over <= 1e-9 else 1

        z_pen = 0.0
        if z_mid is not None:
            z_pen = 40.0 * max(0.0, abs(float(cand.pos[2]) - z_mid) - 0.045)

        surf_pen = 0.0
        if cloud.shape[0]:
            dist = float(np.min(np.linalg.norm(cloud - cand.pos[None, :], axis=1)))
            surf_pen = 120.0 * max(0.0, dist - 0.06)

        box_pen = 0.0
        if box is not None:
            lo, hi = box
            excess = np.maximum(lo - 0.04 - cand.pos, cand.pos - hi - 0.04)
            outside = float(np.linalg.norm(np.maximum(excess, 0.0)))
            box_pen = 5000.0 * outside

        cost = 1000.0 * lateral + perp + z_pen + surf_pen + box_pen
        scored.append(((tier, cost, float(cand.idx)), cand.idx))

    scored.sort(key=lambda item: item[0])
    order = [int(idx) for _key, idx in scored]
    return {"selection_index": int(order[0]), "ranking": order}

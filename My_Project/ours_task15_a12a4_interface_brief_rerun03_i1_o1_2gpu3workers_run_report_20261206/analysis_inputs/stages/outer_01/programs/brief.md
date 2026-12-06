# A4 stage brief

Source version: af47c41c54e44689c72b6531a5c5e831d482ebc72665f97bbec275f61e9c64b3

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{
  "task": "Put the orange cup into the open cabinet.",
  "problem": null,
  "target": null
}

## program

{
  "entry": {
    "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
    "file": "inputs/programs/3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769/code.py",
    "inherited_aliases": {}
  },
  "functions": [
    {
      "name": "log",
      "line": 81
    },
    {
      "name": "elapsed",
      "line": 88
    },
    {
      "name": "terminated",
      "line": 92
    },
    {
      "name": "call",
      "line": 96
    },
    {
      "name": "flat",
      "line": 116
    },
    {
      "name": "arr3",
      "line": 132
    },
    {
      "name": "finite_points",
      "line": 136
    },
    {
      "name": "base_pose",
      "line": 154
    },
    {
      "name": "base_axes",
      "line": 177
    },
    {
      "name": "tcp_now",
      "line": 182
    },
    {
      "name": "joints_now",
      "line": 195
    },
    {
      "name": "xyzw_to_wxyz",
      "line": 201
    },
    {
      "name": "to_base_xy",
      "line": 208
    },
    {
      "name": "from_base",
      "line": 217
    },
    {
      "name": "base_frame_xy",
      "line": 223
    },
    {
      "name": "tcp_clear_of_self",
      "line": 229
    },
    {
      "name": "support_top_z",
      "line": 243
    },
    {
      "name": "pose_cloud",
      "line": 268
    },
    {
      "name": "locate",
      "line": 307
    },
    {
      "name": "best_mask",
      "line": 317
    },
    {
      "name": "mask_locator",
      "line": 340
    },
    {
      "name": "same_surface",
      "line": 396
    },
    {
      "name": "go_to_pose",
      "line": 418
    },
    {
      "name": "planned_dock",
      "line": 437
    },
    {
      "name": "support_goal",
      "line": 456
    },
    {
      "name": "face_down_quat",
      "line": 479
    },
    {
      "name": "rank_grasps",
      "line": 491
    },
    {
      "name": "fallback_grasp",
      "line": 537
    },
    {
      "name": "grasp_verdict",
      "line": 553
    },
    {
      "name": "verify_hold",
      "line": 560
    },
    {
      "name": "attempt_grasp",
      "line": 594
    },
    {
      "name": "step_ok",
      "line": 629
    },
    {
      "name": "orientation_now",
      "line": 639
    },
    {
      "name": "joint_rung",
      "line": 652
    },
    {
      "name": "tcp_move",
      "line": 677
    },
    {
      "name": "carry_to",
      "line": 703
    },
    {
      "name": "lower_to",
      "line": 722
    },
    {
      "name": "cabinet_geometry",
      "line": 744
    },
    {
      "name": "align_for_insert",
      "line": 816
    },
    {
      "name": "carry_insert",
      "line": 869
    },
    {
      "name": "verify_place",
      "line": 968
    },
    {
      "name": "lift_headroom",
      "line": 1004
    },
    {
      "name": "small_base_align",
      "line": 1029
    },
    {
      "name": "recovery_geom",
      "line": 1072
    },
    {
      "name": "recovery_place",
      "line": 1091
    },
    {
      "name": "recovery_drop",
      "line": 1164
    }
  ],
  "inherited_aliases": {}
}

## program_source

{
  "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
  "complete": true,
  "files": {
    "program:code.py": {
      "file": "inputs/programs/3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769/code.py",
      "sha256": "5191123d3eccc0ce16cd81e753652d89d1e90f23b0fa9408d4b1e187869352ff"
    }
  },
  "query": {
    "source": "incumbent"
  }
}

### "program:code.py"

```python
"""Lift2 policy: put the orange cup into the open cabinet.

Top-level phases (executed in order):

  0. observe, then localize the support / cup / cabinet with a prompt ladder plus
     geometric acceptance gates (see localize.md),
  1. planner-validated dock on the counter beside the cup, then re-observe and
     re-localize from the docked view (keep the pre-dock model when a fresh
     segmentation disagrees, see the re-segmentation gate),
  2. sample + rank grasp candidates by depth below the observed cup top and
     lateral offset, grasp with arm 0, verify the hold from public feedback,
  3. re-derive the cabinet's front-opening geometry from its world cloud and the
     current base pose, translate the base so the opening sits in front of the
     held cup, carry / insert horizontally through the front opening, lower onto
     the observed interior floor, release, withdraw,
  4. best-effort re-observation and a single RESULT log line.

Every tool call goes through `call`, which turns a tool error into evidence and
latches on "motion is disabled after termination".  All motion phases are
bounded in wall clock.  Nothing here assumes a seed-specific coordinate: every
pose is derived from a segmented world cloud plus the freshly read base pose.
"""

import math
import time

import numpy as np

try:  # SciPy is part of the deployed image; keep the import non-fatal.
    from scipy.spatial.transform import Rotation as Rot
except Exception:  # pragma: no cover
    Rot = None

T0 = time.time()
HALT = [False]
RESULT = False

# ---- wall-clock budget (seconds since program start) ------------------------
T_RETRY_LATEST_S = 115.0
T_GRASP_END_S = 175.0
T_CARRY_END_S = 250.0

# ---- round-3 recovery ------------------------------------------------------
# A second placement attempt that runs ONLY when the main pipeline ended with
# the episode still alive.  The recorded development evidence shows every
# rewarded trial ended the episode inside the main pipeline (a failed tilted
# pregrasp, a payload loss while the base drove toward the opening, or an
# insertion), so this block cannot take a reward away from those paths: where
# the episode terminated it is a no-op.  What it adds is (a) lift headroom from
# the shared prismatic joint4 (the main pipeline only ever used joint4 to
# descend) and (b) one more, deeper insertion with a looser joint guard.
T_RECOVERY_GRASP_LATEST_S = 135.0
T_RECOVERY_PLACE_LATEST_S = 205.0
T_RECOVERY_DROP_LATEST_S = 232.0
T_RECOVERY_END_S = 246.0
LIFT_MAX_M = 0.46
JOINT_GUARD = [1.0]

# ---- prompt ladders --------------------------------------------------------
CUP_PROMPTS = ("orange cup", "the orange cup", "small orange cup", "cup", "mug", "red cup")
CABINET_PROMPTS = ("open cabinet", "the open cabinet", "cabinet", "open box",
                   "wooden cabinet", "box")
SUPPORT_PROMPTS = ("kitchen counter", "counter", "countertop",
                   "white marble counter", "table")
# short ladder for a re-detection made while the gripper is at the object
RECHECK_PROMPTS = ("orange cup", "cup", "mug")

# ---- gate sizes (class-scale hypotheses, re-derive per instance) ------------
CUP_MAX_DIM_M = 0.16
CABINET_MAX_DIM_M = 0.95
MIN_CUP_POINTS = 18
MIN_CABINET_POINTS = 60
MIN_SUPPORT_POINTS = 150
SUPPORT_MIN_SPREAD_M = 0.05
SELF_REJECT_M = 0.24


# ===========================================================================
# logging / guards
# ===========================================================================
def log(msg):
    try:
        print("[%6.1f] %s" % (time.time() - T0, msg), flush=True)
    except Exception:
        pass


def elapsed():
    return time.time() - T0


def terminated():
    return bool(HALT[0])


def call(label, fn, *args, **kwargs):
    """Invoke one tool; a tool error becomes evidence, never a crash."""
    if HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


# ===========================================================================
# small geometry / state helpers (every one coerces its input)
# ===========================================================================
def flat(x, n=None):
    if x is None:
        return None
    try:
        out = np.asarray(x, dtype=float).reshape(-1)
    except Exception:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if n is not None:
        if out.size < n:
            return None
        out = out[:n]
    return out


def arr3(x):
    return flat(x, 3)


def finite_points(points):
    if points is None:
        return None
    try:
        pts = np.asarray(points, dtype=float)
    except Exception:
        return None
    if pts.size == 0:
        return None
    if pts.ndim != 2 or pts.shape[1] < 3:
        if pts.size % 3 != 0:
            return None
        pts = pts.reshape(-1, 3)
    pts = pts[:, :3]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    return pts if len(pts) else None


def base_pose():
    """(world base position (3,), yaw rad) or (None, None)."""
    out = call("base", get_robot_position)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    pos = arr3(out[0])
    if pos is None:
        return None, None
    yaw = None
    if len(out) >= 3:
        try:
            yaw = float(np.asarray(out[2], dtype=float).reshape(-1)[0])
        except Exception:
            yaw = None
    if yaw is None or not np.isfinite(yaw):
        q = flat(out[1], 4)
        if q is not None:
            yaw = 2.0 * math.atan2(float(q[2]), float(q[3]))
    if yaw is None or not np.isfinite(yaw):
        return None, None
    return pos, float(yaw)


def base_axes(yaw):
    return (np.array([math.cos(yaw), math.sin(yaw)]),
            np.array([-math.sin(yaw), math.cos(yaw)]))


def tcp_now(arm=0):
    """(TCP world position (3,), orientation xyzw) or (None, None)."""
    out = call("tcp%d" % arm, get_current_eef_pose, arm)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    pos = arr3(out[0])
    q = flat(out[1], 4)
    if q is not None:
        n = float(np.linalg.norm(q))
        q = q / n if n > 1e-6 else None
    return pos, q


def joints_now():
    out = call("joints", get_current_joint_positions)
    j = flat(out, 20)
    return j


def xyzw_to_wxyz(q):
    q = flat(q, 4)
    if q is None:
        return None
    return np.array([q[3], q[0], q[1], q[2]], dtype=float)


def to_base_xy(points_xy, base_xy, yaw):
    """World XY -> base frame (forward, lateral) arrays."""
    p = np.asarray(points_xy, dtype=float).reshape(-1, 2)
    b = np.asarray(base_xy, dtype=float).reshape(-1)[:2]
    xax, yax = base_axes(float(yaw))
    d = p - b.reshape(1, 2)
    return d @ xax, d @ yax


def from_base(base_xy, yaw, forward, lateral):
    b = np.asarray(base_xy, dtype=float).reshape(-1)[:2]
    xax, yax = base_axes(float(yaw))
    return b + float(forward) * xax + float(lateral) * yax


def base_frame_xy(point, base_xy, yaw):
    f, l = to_base_xy(np.asarray(point, dtype=float).reshape(-1)[:2].reshape(1, 2),
                      base_xy, yaw)
    return float(f[0]), float(l[0])


def tcp_clear_of_self(centre, radius=SELF_REJECT_M):
    c = arr3(centre)
    if c is None:
        return False
    for arm in (0, 1):
        p, _q = tcp_now(arm)
        if p is not None and float(np.linalg.norm(p - c)) <= radius:
            return False
    return True


# ===========================================================================
# perception
# ===========================================================================
def support_top_z(points, bin_m=0.005, min_fraction=0.12):
    """Modal plane height of a support cloud (never its max z)."""
    pts = finite_points(points)
    if pts is None or len(pts) < 30:
        return None
    z = pts[:, 2]
    if float(np.max(z) - np.min(z)) < 3.0 * bin_m:
        return None
    edges = np.arange(float(np.min(z)), float(np.max(z)) + bin_m, bin_m)
    if len(edges) < 3:
        return None
    count, edges = np.histogram(z, bins=edges)
    best = int(np.argmax(count))
    fraction = float(count[best]) / float(len(z))
    if fraction < min_fraction:
        return None
    sel = np.abs(z - 0.5 * (edges[best] + edges[best + 1])) <= 0.010
    if int(sel.sum()) < 20:
        return None
    plane = float(np.median(z[sel]))
    log("support plane z=%.3f m (%.0f%% of %d points, top %.3f)"
        % (plane, 100.0 * fraction, len(pts), float(np.max(z))))
    return plane


def pose_cloud(prompt, tag, max_dim=None, min_pts=20, min_spread=0.0,
               above_z=None, self_m=SELF_REJECT_M):
    """One gated detection -> dict, or None."""
    out = call(tag + ":" + prompt, get_object_pose, prompt, True)
    if not isinstance(out, (tuple, list)) or len(out) < 5 or out[0] is None:
        log("%s: %r below threshold" % (tag, prompt))
        return None
    pts = finite_points(out[3])
    if pts is None or len(pts) < min_pts:
        log("%s: %r -> %s points (need %d)"
            % (tag, prompt, None if pts is None else len(pts), min_pts))
        return None
    extent = flat(out[2], 3)
    if max_dim is not None and extent is not None and float(np.max(np.abs(extent))) > max_dim:
        log("%s: %r extent %s exceeds %.2f m (container-sized blob)"
            % (tag, prompt, np.round(extent, 3).tolist(), max_dim))
        return None
    centre = np.median(pts, axis=0)
    span = float(np.max(np.ptp(pts, axis=0)))
    if max_dim is not None and span > 2.2 * max_dim:
        log("%s: %r cloud span %.3f m is not object-sized" % (tag, prompt, span))
        return None
    if min_spread > 0.0 and float(np.max(np.std(pts[:, :2], axis=0))) < min_spread:
        log("%s: %r cloud is a planar sliver (spread too small)" % (tag, prompt))
        return None
    if above_z is not None and float(centre[2]) < float(above_z) + 0.02:
        log("%s: %r centre z %.3f is not above the support plane %.3f"
            % (tag, prompt, float(centre[2]), float(above_z)))
        return None
    if not tcp_clear_of_self(centre, self_m):
        log("%s: %r centre is at the robot's own gripper; rejected" % (tag, prompt))
        return None
    log("%s: %r accepted, %d points, centre %s, extent %s"
        % (tag, prompt, len(pts), np.round(centre, 3).tolist(),
           None if extent is None else np.round(extent, 3).tolist()))
    return {"prompt": prompt, "pts": pts, "centre": centre,
            "pos": arr3(out[0]), "extent": extent, "n": len(pts)}


def locate(prompts, tag, max_dim=None, min_pts=20, min_spread=0.0, above_z=None,
           self_m=SELF_REJECT_M):
    for prompt in prompts:
        got = pose_cloud(prompt, tag, max_dim, min_pts, min_spread, above_z, self_m)
        if got is not None:
            return got
    log("%s: no prompt in the ladder produced a usable cloud" % tag)
    return None


def best_mask(results, shape):
    if not isinstance(results, list) or not results:
        return None
    best = max(results, key=lambda r: float(r.get("score", 0.0) or 0.0))
    mask = best.get("mask")
    if mask is None:
        return None
    try:
        m = np.asarray(mask)
    except Exception:
        return None
    if m.ndim == 3:
        m = m[..., 0] if m.shape[-1] <= 4 else m[0]
    if shape is not None and m.shape != tuple(shape):
        try:
            import cv2
            m = cv2.resize(m.astype(np.uint8), (int(shape[1]), int(shape[0])),
                           interpolation=cv2.INTER_NEAREST)
        except Exception:
            return None
    return (m > 0.5)


def mask_locator(rgb, depth, label, point_prompts, text_prompts, tag,
                 max_dim=None, min_pts=20, above_z=None, self_m=SELF_REJECT_M):
    """Point-prompt -> mask -> get_object_pose(mask=...) fallback, same gates."""
    if rgb is None or depth is None:
        return None
    shape = np.asarray(depth).shape
    mask = None
    for prompt in point_prompts:
        pm = call(tag + ":molmo", point_prompt_molmo, rgb, prompt)
        point = None
        if isinstance(pm, dict):
            for _k, v in pm.items():
                try:
                    u, vv = v
                except Exception:
                    continue
                if u is not None and vv is not None:
                    point = (float(u), float(vv))
                    break
        if point is None:
            continue
        mask = best_mask(call(tag + ":sam3", segment_sam3_point_prompt, rgb, point), shape)
        if mask is not None:
            log("%s: point prompt %r at %s produced a mask (%d px)"
                % (tag, prompt, point, int(mask.sum())))
            break
    if mask is None:
        for prompt in text_prompts:
            mask = best_mask(call(tag + ":sam3t", segment_sam3_text_prompt, rgb, prompt), shape)
            if mask is not None:
                log("%s: text prompt %r produced a mask (%d px)"
                    % (tag, prompt, int(mask.sum())))
                break
    if mask is None or int(mask.sum()) < 8:
        log("%s: no usable mask from the point/text fallback" % tag)
        return None
    out = call(tag + ":pose", get_object_pose, label, True, None, mask)
    if not isinstance(out, (tuple, list)) or len(out) < 5 or out[0] is None:
        return None
    pts = finite_points(out[3])
    if pts is None or len(pts) < min_pts:
        return None
    extent = flat(out[2], 3)
    if max_dim is not None and extent is not None and float(np.max(np.abs(extent))) > max_dim:
        return None
    centre = np.median(pts, axis=0)
    if above_z is not None and float(centre[2]) < float(above_z) + 0.02:
        return None
    if not tcp_clear_of_self(centre, self_m):
        return None
    log("%s: mask cloud accepted, %d points, centre %s"
        % (tag, len(pts), np.round(centre, 3).tolist()))
    return {"prompt": label, "pts": pts, "centre": centre,
            "pos": arr3(out[0]), "extent": extent, "n": len(pts)}


def same_surface(fresh, ref, span_frac=0.60, dz_max=0.25):
    """Is a re-segmentation the object we already modelled?"""
    if fresh is None:
        return False
    if ref is None:
        return True
    s_f = float(np.max(np.ptp(fresh["pts"], axis=0)))
    s_r = float(np.max(np.ptp(ref["pts"], axis=0)))
    dz = abs(float(fresh["centre"][2]) - float(ref["centre"][2]))
    if s_r > 1e-3 and abs(s_f - s_r) / s_r > span_frac:
        log("re-segmentation: span %.2f -> %.2f m (reject, keep the earlier model)"
            % (s_r, s_f))
        return False
    if dz > dz_max:
        log("re-segmentation: height moved %.2f m (reject, keep the earlier model)" % dz)
        return False
    return True


# ===========================================================================
# navigation
# ===========================================================================
def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    g = flat(goal, 3)
    if g is None:
        log("%s: unreadable goal" % label)
        return False
    res = call(label, navigate_to_pose, (float(g[0]), float(g[1]), float(g[2])))
    if not isinstance(res, dict):
        return bool(res)
    ok = bool(res.get("success"))
    alt = bool(res.get("alternative_candidate_reached"))
    log("%s: success=%s alt=%s candidate=%s failure=%s final=%s shortfall=%s"
        % (label, ok, alt, res.get("candidate_number"), res.get("failure_code"),
           res.get("final_pose"), res.get("distance_from_requested_goal_m")))
    return ok or alt


def planned_dock(support_pts, target_pts, label):
    if support_pts is None or target_pts is None:
        return None
    pose = call(label, get_navigation_pose,
                np.asarray(support_pts, dtype=float),
                np.asarray(target_pts, dtype=float))
    g = flat(pose, 3)
    if g is None:
        return None
    sup = np.asarray(support_pts, dtype=float).reshape(-1, 3)
    dist = float(np.min(np.linalg.norm(sup[:, :2] - g[:2].reshape(1, 2), axis=1)))
    log("%s: planner dock %s, %.3f m from the nearest support point"
        % (label, np.round(g, 3).tolist(), dist))
    if dist > 1.6:
        log("%s: planner pose is not beside the segmented support; rejected" % label)
        return None
    return (float(g[0]), float(g[1]), float(g[2]))


def support_goal(support_pts, standoff=0.60):
    """Support-only dock rung: one standoff out from the base-side support edge."""
    pts = finite_points(support_pts)
    base, yaw = base_pose()
    if pts is None or base is None:
        return None
    top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
    if len(top) < 10:
        top = pts
    f, l = to_base_xy(top[:, :2], base, yaw)
    f_near = float(np.percentile(f, 5.0))
    l_c = float(np.percentile(l, 50.0))
    goal_f = f_near - float(standoff)
    xy = from_base(base, yaw, goal_f, l_c)
    goal = (float(xy[0]), float(xy[1]), float(yaw))
    log("support-only dock %s (base-frame forward %.2f, lateral %+.2f)"
        % (np.round(goal, 3).tolist(), goal_f, l_c))
    return goal


# ===========================================================================
# grasping
# ===========================================================================
def face_down_quat():
    """TCP orientation with the approach axis (+X) pointing down (xyzw)."""
    if Rot is None:
        return None
    rot = np.array([[0.0, 0.0, 1.0],
                    [0.0, 1.0, 0.0],
                    [-1.0, 0.0, 0.0]])
    q = Rot.from_matrix(rot).as_quat()
    n = float(np.linalg.norm(q))
    return q / n if n > 1e-6 else None


def rank_grasps(pregrasps, grasps, pts):
    """Rank aligned candidates by depth below the cloud top and lateral offset."""
    pts = finite_points(pts)
    if pts is None or not isinstance(pregrasps, list) or not isinstance(grasps, list):
        return []
    top = float(np.percentile(pts[:, 2], 98.0))
    centre = np.median(pts, axis=0)
    items = []
    for i in range(min(len(pregrasps), len(grasps))):
        try:
            g_pos = arr3(grasps[i][0])
            g_q = flat(grasps[i][1], 4)
            pre = (arr3(pregrasps[i][0]), flat(pregrasps[i][1], 4))
        except Exception:
            continue
        if g_pos is None or g_q is None or pre[0] is None or pre[1] is None:
            continue
        down = 0.0
        if Rot is not None:
            try:
                down = float(Rot.from_quat(g_q).apply(np.array([1.0, 0.0, 0.0]))[2])
            except Exception:
                down = 0.0
        items.append({"idx": i, "g_pos": g_pos, "g_q": g_q, "pregrasp": pre,
                      "down": down,
                      "dxy": float(np.linalg.norm(g_pos[:2] - centre[:2]))})
    if not items:
        return []
    tiers = (
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.020,
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.010,
        lambda c: c["down"] <= -0.55 and c["g_pos"][2] <= top - 0.003,
        lambda c: abs(c["down"]) >= 0.30,
        lambda c: True,
    )
    shortlist = []
    for tier, pred in enumerate(tiers):
        shortlist = [c for c in items if pred(c)]
        if shortlist:
            shortlist.sort(key=lambda c: (round(c["dxy"] / 0.02), c["down"],
                                          round(abs(c["g_pos"][2] - centre[2]), 2)))
            log("grasp rank: %d/%d candidates in tier %d" % (len(shortlist), len(items), tier))
            return shortlist
    return shortlist


def fallback_grasp(pts):
    """Top-down grasp at the observed cup's own axis when the sampler gives nothing."""
    pts = finite_points(pts)
    q = face_down_quat()
    if pts is None or q is None or len(pts) < 8:
        return None
    centre = np.median(pts, axis=0)
    top = float(np.percentile(pts[:, 2], 98.0))
    bottom = float(np.percentile(pts[:, 2], 5.0))
    gz = float(np.clip(top - 0.35 * max(0.01, top - bottom), bottom + 0.02, top - 0.004))
    g_pos = np.array([centre[0], centre[1], gz], dtype=float)
    pre_pos = g_pos + np.array([0.0, 0.0, 0.07])
    return {"idx": -1, "g_pos": g_pos, "g_q": q, "pregrasp": (pre_pos, q),
            "down": -1.0, "dxy": 0.0}


def grasp_verdict(res):
    res = res if isinstance(res, dict) else {}
    mode = str(res.get("contact_mode_after_lift"))
    return bool(res.get("success") and res.get("object_retained")
                and res.get("contact_after_lift") and mode != "none")


def verify_hold(res, cup_pts, tag):
    """Only a positive tool verdict or a measured cup rise counts as a hold."""
    res = res if isinstance(res, dict) else {}
    ok_tool = grasp_verdict(res)
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    mode = str(res.get("contact_mode_after_lift"))
    log("%s: verdict success=%s retained=%s contact_after_lift=%s mode=%s "
        "failure=%s/%s in_hand=%s"
        % (tag, res.get("success"), res.get("object_retained"),
           res.get("contact_after_lift"), mode, res.get("failure_phase"),
           res.get("failure_code"), in_hand))
    if ok_tool or bool(in_hand):
        return True, "tool/in-hand evidence"
    # no positive tool verdict: the cup's own displacement decides.  The closed
    # gripper sits at the cup, so the re-detection must not self-reject it.
    obs = call(tag + ":observe", get_env_observation)
    got = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        got = locate(RECHECK_PROMPTS, tag + ":recheck", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                     self_m=0.06)
    base_pts = finite_points(cup_pts)
    z0 = None if base_pts is None else float(np.median(base_pts[:, 2]))
    if got is None or z0 is None:
        # not segmentable while the gripper is right there is NOT evidence of a
        # hold; only a measured rise or a positive tool verdict is.
        log("%s: no displacement measurement available; treating the grasp as a miss"
            % tag)
        return False, "no positive evidence of a hold"
    dz = float(got["centre"][2]) - z0
    if dz > 0.03:
        return True, "cup rose %.3f m" % dz
    return False, "cup still in place (dz %+.3f m)" % dz


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample from the current view, rank, try up to max_candidates. -> (res, cand, held, why)"""
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, 5)
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    ranked = rank_grasps(preg, gras, cup["pts"]) if preg and gras else []
    if not ranked:
        fb = fallback_grasp(cup["pts"])
        if fb is not None:
            ranked = [fb]
            log("%s: sampler produced no usable candidate; using a top-down fallback" % tag)
    if not ranked:
        return None, None, False, "no grasp candidate"
    for k, cand in enumerate(ranked[:max_candidates]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k),
                   grasp_object, cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                   cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        log("%s attempt %d: idx %s z %.3f dxy %.3f down %+.2f -> held=%s (%s)"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]), cand["dxy"],
               float(cand["down"]), held, why))
        if held:
            return res, cand, True, why
    return None, None, False, "no verified hold"


# ===========================================================================
# carry / place
# ===========================================================================
def step_ok(before, after, goal, expected_m, tol=0.050, fraction=0.40):
    if after is None:
        return False
    goal = np.asarray(goal, dtype=float).reshape(3)
    if expected_m is None or float(expected_m) <= 1e-6:
        return float(np.linalg.norm(np.asarray(after) - goal)) <= tol
    adv = 0.0 if before is None else float(np.linalg.norm(np.asarray(after) - before))
    return adv >= max(0.006, fraction * float(expected_m))


def orientation_now(fallback=None):
    _pos, q = tcp_now(0)
    if q is not None:
        return q
    if fallback is None:
        return None
    fq = flat(fallback, 4)
    if fq is None:
        return None
    n = float(np.linalg.norm(fq))
    return fq / n if n > 1e-6 else None


def joint_rung(goal, q, label, before, expected_m, max_joint_delta=None):
    """Execute the solve_ik target for `goal` directly; judge it by measured advance."""
    qw = xyzw_to_wxyz(q)
    if qw is None:
        return None
    target = call(label + "-ik", solve_ik, goal, qw, 0, include_lift=True)
    tgt = flat(target, 20)
    if tgt is None:
        return None
    cur = joints_now()
    lim = float(JOINT_GUARD[0]) if max_joint_delta is None else float(max_joint_delta)
    if cur is not None:
        delta = float(np.max(np.abs(tgt[4:10] - cur[4:10])))
        if delta > lim:
            log("%s: joint solution is %.2f rad from the current arm; refused"
                % (label, delta))
            return None
    call(label + "-joint", move_to_joint_positions, tgt, 30, 12)
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    log("%s: joint rung advanced=%.3f accept=%s" % (label, adv, ok))
    return bool(ok)


def tcp_move(goal, quat, label, expected_m=None):
    """One Cartesian step: joint-space execution of the IK target first (a planner
    rejection is about the trajectory, not the goal), `move_hand` as the fallback.
    Neither return value decides the step; the measured TCP advance does."""
    goal = np.asarray(goal, dtype=float).reshape(3)
    q = orientation_now(quat)
    if q is None:
        log("%s: no readable orientation; not moving" % label)
        return False
    before, _bq = tcp_now(0)
    if not (HALT[0] or elapsed() > T_CARRY_END_S):
        if joint_rung(goal, q, label, before, expected_m):
            return True
    if HALT[0] or elapsed() > T_CARRY_END_S:
        return False
    q2 = orientation_now(q)
    tool = call(label + "-cart", move_hand, (goal, q2), 0, True)
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    err = None if after is None else float(np.linalg.norm(after - goal))
    log("%s: cart tool=%s advanced=%.3f end_err=%s accept=%s"
        % (label, tool, adv, "n/a" if err is None else "%.3f" % err, ok))
    return bool(ok)


def carry_to(goal, quat, label, hop=0.20, max_hops=4):
    goal = np.asarray(goal, dtype=float).reshape(3)
    for i in range(max_hops):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        here, _q = tcp_now(0)
        if here is None:
            return False
        d = float(np.linalg.norm(goal - here))
        if d <= 0.025:
            return True
        step = goal if d <= hop else here + (goal - here) * (hop / d)
        expect = float(np.linalg.norm(step - here))
        if not tcp_move(step, quat, "%s-%d" % (label, i + 1), expected_m=expect):
            return False
    here, _q = tcp_now(0)
    return here is not None and float(np.linalg.norm(goal - here)) <= 0.045


def lower_to(goal_z, quat, label):
    here, _q = tcp_now(0)
    if here is None:
        return False
    dz = float(here[2] - float(goal_z))
    if dz <= 0.004:
        return True
    goal = np.array([here[0], here[1], float(goal_z)], dtype=float)
    if tcp_move(goal, quat, label + "-cart", expected_m=dz):
        return True
    cur = joints_now()
    if cur is None or dz > float(cur[3]) - 0.006:
        log("%s: no joint4 travel left for a %.3f m descent" % (label, dz))
        return False
    call(label + "-lift", move_lift, float(cur[3] - dz), 240)
    after, _q2 = tcp_now(0)
    fell = 0.0 if after is None else float(here[2] - after[2])
    log("%s: lift rung joint4 %.3f -> %.3f, TCP fell %.3f m (asked %.3f)"
        % (label, float(cur[3]), float(cur[3] - dz), fell, dz))
    return fell >= max(0.006, 0.45 * dz)


def cabinet_geometry(cloud_pts):
    """Front-opening geometry of the destination from its world cloud + current base."""
    pts = finite_points(cloud_pts)
    base, yaw = base_pose()
    if pts is None or len(pts) < 20 or base is None:
        return None
    f, l = to_base_xy(pts[:, :2], base, yaw)
    z = pts[:, 2]
    f_front = float(np.percentile(f, 5.0))
    if f_front < 0.05:
        log("cabinet geometry: front face at %.3f m base-forward (not in front)" % f_front)
        return None
    z_lo = float(np.percentile(z, 5.0))
    z_hi = float(np.percentile(z, 97.0))
    near = f <= f_front + 0.05
    if int(near.sum()) < 12:
        near = f <= float(np.percentile(f, 15.0))
    l_near = l[near] if int(near.sum()) >= 6 else l
    z_near = np.sort(z[near]) if int(near.sum()) >= 6 else np.sort(z)
    # the opening is a vertical gap only in the *middle* of the front face: the
    # side pillars and the top slab cover every height across the whole face.
    l_mid = float(np.median(l_near))
    l_half = 0.5 * max(0.02, float(np.percentile(l_near, 97.0)
                                   - np.percentile(l_near, 3.0)))
    band = near & (np.abs(l - l_mid) <= 0.45 * l_half)
    z_band = np.sort(z[band])
    if len(z_band) < 12:
        z_band = z_near
    op_lo = op_hi = None
    if len(z_band) >= 12:
        lo_b = max(z_lo + 0.020, float(z_band[0]) + 0.015)
        hi_b = min(z_hi - 0.008, float(z_band[-1]) - 0.008)
        gap = 0.0
        for i in range(len(z_band) - 1):
            a = float(z_band[i])
            b = float(z_band[i + 1])
            if a < lo_b or b > hi_b or (b - a) <= gap:
                continue
            gap = b - a
            op_lo, op_hi = a, b
        if gap < 0.030:
            op_lo = op_hi = None
    floor_z = None
    inside = (f > f_front + 0.045) & (z < z_hi - 0.015)
    if int(inside.sum()) >= 20:
        zi = z[inside]
        edges = np.arange(float(np.min(zi)), float(np.max(zi)) + 0.005, 0.005)
        if len(edges) >= 4:
            cnt, edges = np.histogram(zi, bins=edges)
            k = int(np.argmax(cnt))
            if float(cnt[k]) / float(len(zi)) >= 0.18:
                sel = np.abs(zi - 0.5 * (edges[k] + edges[k + 1])) <= 0.010
                if int(sel.sum()) >= 8:
                    floor_z = float(np.median(zi[sel]))
    f_back = float(np.percentile(f, 95.0))
    geom = {"f_front": f_front,
            "l_c": float(np.median(l_near)),
            "l_open_lo": float(np.percentile(l_near, 3.0)),
            "l_open_hi": float(np.percentile(l_near, 97.0)),
            "z_lo": z_lo, "z_hi": z_hi,
            "op_lo": op_lo, "op_hi": op_hi,
            "floor_z": floor_z,
            "depth": max(0.0, f_back - f_front)}
    log("cabinet geometry: front %.3f m, lateral centre %+.3f (open %.3f..%.3f), "
        "z %.3f..%.3f, opening %s, interior floor %s, depth %.3f"
        % (f_front, geom["l_c"], geom["l_open_lo"], geom["l_open_hi"], z_lo, z_hi,
           "%.3f..%.3f" % (op_lo, op_hi) if op_lo is not None else "not resolved",
           "%.3f" % floor_z if floor_z is not None else "not resolved",
           geom["depth"]))
    return geom


def align_for_insert(cloud_pts, gap=0.14, max_steps=3, tol=0.035):
    """Translate the base until the opening sits `gap` m in front of the held cup."""
    moved_total = 0.0
    for step in range(max_steps):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        geom = cabinet_geometry(cloud_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = geom["f_front"] - float(gap)
        dest_l = geom["l_c"]
        resid_f = dest_f - f_tcp
        resid_l = dest_l - l_tcp
        dist = float(math.hypot(resid_f, resid_l))
        log("align %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), residual %.3f m"
            % (step + 1, f_tcp, l_tcp, dest_f, dest_l, dist))
        if dist <= tol:
            return True
        fwd = float(np.clip(resid_f, -0.22, 0.22))
        lat = float(np.clip(resid_l, -0.25, 0.25))
        if step:
            fwd *= 0.6
            lat *= 0.6
        if f_tcp + fwd > geom["f_front"] - 0.06:
            fwd = max(-0.22, geom["f_front"] - 0.06 - f_tcp)
        if abs(fwd) < 1e-3 and abs(lat) < 1e-3:
            return True
        if moved_total + math.hypot(fwd, lat) > 0.85:
            log("align: base translation budget reached")
            return False
        before_base, _by = base_pose()
        moved = call("align%d" % (step + 1), navigate_relative,
                     forward_m=fwd, lateral_m=lat)
        if isinstance(moved, dict):
            log("align %d: success=%s failure=%s" %
                (step + 1, moved.get("success"), moved.get("failure_code")))
            if moved.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("align: payload contact lost; stopping base motion")
                return False
        after_base, _ay = base_pose()
        gain = 0.0
        if before_base is not None and after_base is not None:
            gain = float(np.linalg.norm(after_base[:2] - before_base[:2]))
        moved_total += gain
        if gain < 0.008:
            log("align: base did not translate (asked forward %.3f, lateral %.3f)" % (fwd, lat))
            return False
    return False


def carry_insert(cloud_pts, grip_offset, cup_h):
    """Carry the held cup through the observed front opening and release it."""
    geom = cabinet_geometry(cloud_pts)
    base, yaw = base_pose()
    if geom is None or base is None:
        log("place: no usable cabinet geometry")
        return False
    lip = geom["op_lo"]
    floor = geom["floor_z"]
    if lip is None:
        lip = floor if floor is not None else geom["z_lo"] + 0.05
    if floor is None or floor > lip + 0.04 or floor < lip - 0.05:
        floor = lip
    op_hi = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    rest_bottom = max(floor, lip) + 0.004
    clear = float(np.clip(op_hi - rest_bottom - cup_h - 0.015, 0.004, 0.020))
    cross_bottom = max(floor, lip) + clear
    z_cross = cross_bottom + grip_offset
    z_rest = rest_bottom + grip_offset
    inset = float(np.clip(0.5 * geom["depth"], 0.045, 0.090))
    l_c = geom["l_c"]
    half_w = 0.5 * max(0.0, geom["l_open_hi"] - geom["l_open_lo"])
    log("place plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f -> cross %.3f "
        "(headroom %.3f) rest %.3f inset %.3f half-width %.3f"
        % (lip, floor, op_hi, cup_h, grip_offset, cross_bottom,
           op_hi - cross_bottom, rest_bottom, inset, half_w))
    if (op_hi - cross_bottom) - cup_h < 0.045:
        log("place plan: opening headroom is tight for a top-down hold; attempting anyway")

    q = orientation_now(None)
    if q is None:
        log("place: no readable TCP orientation")
        return False
    pre_xy = from_base(base, yaw, geom["f_front"] - 0.10, l_c)
    pre = np.array([pre_xy[0], pre_xy[1], z_cross], dtype=float)
    if not carry_to(pre, q, "pre-place", hop=0.20, max_hops=4):
        log("place: could not reach the pre-insert point in front of the opening")
        return False

    for j, f_goal in enumerate((geom["f_front"] + 0.02, geom["f_front"] + inset)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _q = tcp_now(0)
        if here is None:
            break
        f_now, _l_now = base_frame_xy(here, base, yaw)
        expect = f_goal - f_now
        if expect <= 0.006:
            continue
        xy = from_base(base, yaw, f_goal, l_c)
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        qq = orientation_now(q)
        if tcp_move(goal, qq, "insert%d" % (j + 1), expected_m=expect):
            continue
        if HALT[0]:
            break
        log("insert%d: refused at %.3f m of travel; retrying once at the same aim"
            % (j + 1, expect))
        if not tcp_move(goal, orientation_now(qq), "insert%d-retry" % (j + 1),
                        expected_m=expect):
            log("insert%d: the insertion could not be completed" % (j + 1))
            break

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable before the final descent; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    if not lower_to(z_rest, orientation_now(q), "lower"):
        log("place: could not lower onto the observed interior floor; releasing from here")

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable at the release check; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom_here = float(here[2]) - float(grip_offset)
    inside_f = f_here >= geom["f_front"] - 0.005
    inside_l = abs(l_here - l_c) <= max(0.030, half_w - 0.015)
    supported = bottom_here >= max(floor, lip) - 0.020
    log("release guard: forward %.3f (face %.3f) lateral %.3f (centre %+.3f +- %.3f) "
        "cup bottom %.3f (rest %.3f) -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here, rest_bottom,
           inside_f and inside_l and supported))
    if not (inside_f and inside_l and supported):
        log("place: holding the cup because the release point is not inside the observed opening")
        return False

    call("release", open_gripper, 0)
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 "release-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 "withdraw", expected_m=0.13)
    return True


def verify_place(cloud_pts):
    """Best-effort post-release check: is the cup inside the observed opening?"""
    obs = call("observe:final", get_env_observation)
    rgb = obs[0] if isinstance(obs, (tuple, list)) and len(obs) >= 2 else None
    if rgb is None:
        log("VERIFY: no final observation available")
        return None
    # the gripper sits ~0.15 m from the released cup, so relax the self-radius
    got = locate(CUP_PROMPTS, "verify:cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 self_m=0.06)
    if got is None and rgb is not None:
        got = mask_locator(rgb, obs[1], "orange cup", ("the orange cup",),
                           ("orange cup", "cup"), "verify:cup-mask", CUP_MAX_DIM_M,
                           MIN_CUP_POINTS, self_m=0.06)
    if got is None:
        log("VERIFY: the cup is not segmentable from the final view (may be occluded)")
        return None
    base, yaw = base_pose()
    if base is None:
        return None
    f_c, l_c2 = base_frame_xy(got["centre"], base, yaw)
    log("VERIFY: cup centre at base-frame forward %.3f, lateral %+.3f, z %.3f"
        % (f_c, l_c2, float(got["centre"][2])))
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    inside = (f_c > geom["f_front"] - 0.01
              and abs(l_c2 - geom["l_c"]) < 0.15
              and float(got["centre"][2]) < geom["z_hi"])
    log("VERIFY: inside the observed cabinet footprint = %s" % inside)
    return bool(inside)


# ===========================================================================
# round-3 recovery helpers
# ===========================================================================
def lift_headroom(need_m=0.10):
    """Raise the shared prismatic lift (joint4, 0..0.46 m).

    The main pipeline only ever used joint4 to *descend* (`lower_to`), so a cup
    whose bottom sits below the observed front lip could never be lifted over
    it.  Returns the measured joint4 change in metres."""
    cur = joints_now()
    if cur is None:
        log("recovery: joint state unreadable; no lift change")
        return 0.0
    j4 = float(cur[3])
    want = float(min(LIFT_MAX_M, j4 + max(0.0, float(need_m))))
    if want <= j4 + 0.004:
        log("recovery: joint4 %.3f m is already at the lift limit %.2f m"
            % (j4, LIFT_MAX_M))
        return 0.0
    call("recovery-lift", move_lift, want, 240)
    after = joints_now()
    if after is None:
        return 0.0
    j4b = float(after[3])
    log("recovery: joint4 %.3f -> %.3f m (asked %.3f)" % (j4, j4b, want))
    return j4b - j4


def small_base_align(geom_pts, gap=0.10, max_steps=3, tol_f=0.030, tol_l=0.025):
    """Bring the held cup in front of the opening with small single-axis moves."""
    for k in range(max_steps):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        geom = cabinet_geometry(geom_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = float(geom["f_front"]) - float(gap)
        resid_f = dest_f - f_tcp
        resid_l = float(geom["l_c"]) - l_tcp
        log("recovery align %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), "
            "residual %.3f m" % (k + 1, f_tcp, l_tcp, dest_f,
                                 float(geom["l_c"]), math.hypot(resid_f, resid_l)))
        if abs(resid_f) <= tol_f and abs(resid_l) <= tol_l:
            return True
        if abs(resid_l) >= 0.020:
            fwd, lat = 0.0, float(np.clip(resid_l, -0.13, 0.13))
        else:
            fwd, lat = float(np.clip(resid_f, -0.10, 0.10)), 0.0
        before, _b = base_pose()
        res = call("recovery-align%d" % (k + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("recovery align %d: success=%s failure=%s"
                % (k + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("recovery align: payload contact lost; stopping base motion")
                return False
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        if gain < 0.008:
            log("recovery align: the base did not move (asked fwd %.3f lat %.3f)"
                % (fwd, lat))
            return False
    return False


def recovery_geom(cloud_pts):
    """Opening geometry with the rest height expressed as a cup-bottom height."""
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    lip = geom["op_lo"] if geom["op_lo"] is not None else geom["floor_z"]
    if lip is None:
        lip = float(geom["z_lo"]) + 0.05
    floor = geom["floor_z"]
    if floor is None or floor < lip - 0.06:
        floor = lip
    top = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    depth = max(0.02, float(geom["depth"]))
    half_w = 0.5 * max(0.0, float(geom["l_open_hi"]) - float(geom["l_open_lo"]))
    return {"f_front": float(geom["f_front"]), "l_c": float(geom["l_c"]),
            "lip": float(lip), "floor": float(floor), "top": float(top),
            "depth": depth, "half_w": half_w}


def recovery_place(cloud_pts, grip_offset, cup_h, deep_extra=0.05):
    """Insert the held cup through the observed front opening and release it
    deeper inside than the main pipeline aimed for."""
    g = recovery_geom(cloud_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if g is None or base is None or q is None:
        log("recovery place: no usable geometry/orientation")
        return False
    rest = max(g["lip"], g["floor"]) + 0.006
    clear = float(np.clip(g["top"] - rest - float(cup_h) - 0.020, 0.006, 0.030))
    z_cross = rest + clear + float(grip_offset)
    z_rest = rest + float(grip_offset)
    inset = float(min(max(0.5 * g["depth"], 0.055) + float(deep_extra),
                      0.55 * g["depth"] + 0.020, 0.14))
    log("recovery plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f -> "
        "cross bottom %.3f rest %.3f inset %.3f half-width %.3f"
        % (g["lip"], g["floor"], g["top"], cup_h, grip_offset,
           rest + clear, rest, inset, g["half_w"]))
    pre_xy = from_base(base, yaw, g["f_front"] - 0.09, g["l_c"])
    pre = np.array([pre_xy[0], pre_xy[1], z_cross], dtype=float)
    if not carry_to(pre, q, "recovery-pre", hop=0.15, max_hops=3):
        log("recovery place: the pre-insert point could not be reached")
        return False
    for j, f_goal in enumerate((g["f_front"] + 0.03, g["f_front"] + inset)):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        here, _q = tcp_now(0)
        if here is None:
            return False
        f_now, _l = base_frame_xy(here, base, yaw)
        expect = float(f_goal - f_now)
        if expect <= 0.008:
            continue
        xy = from_base(base, yaw, f_goal, g["l_c"])
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        if not tcp_move(goal, orientation_now(q),
                        "recovery-insert%d" % (j + 1), expected_m=expect):
            log("recovery-insert%d: no forward progress at %.3f m of travel"
                % (j + 1, expect))
            break
    here, _q = tcp_now(0)
    if here is not None and not lower_to(z_rest, orientation_now(q), "recovery-lower"):
        log("recovery place: the descent onto the interior floor did not complete")
    here, _q = tcp_now(0)
    if here is None:
        log("recovery place: TCP unreadable at the release check; keeping hold")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom = float(here[2]) - float(grip_offset)
    inside_f = f_here >= g["f_front"] - 0.020
    inside_l = abs(l_here - g["l_c"]) <= max(0.030, g["half_w"] - 0.010)
    log("recovery release check: forward %.3f (face %.3f) lateral %.3f "
        "(centre %+.3f +- %.3f) cup bottom %.3f (lip %.3f rest %.3f)"
        % (f_here, g["f_front"], l_here, g["l_c"], g["half_w"], bottom,
           g["lip"], rest))
    if not (inside_f and inside_l):
        log("recovery place: the cup is not in front of the opening; keeping hold")
        return False
    if bottom < g["lip"] - 0.030:
        log("recovery place: cup bottom %.3f m is still below the observed lip "
            "%.3f m; releasing from here anyway" % (bottom, g["lip"]))
    call("recovery-release", open_gripper, 0)
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.040]), q2,
                 "recovery-up", expected_m=0.040)
        back_xy = from_base(base, yaw, f_here - 0.12, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.040]), q2,
                 "recovery-withdraw", expected_m=0.12)
    return True


def recovery_drop(cloud_pts, grip_offset):
    """Last attempt: hold the cup just in front of the opening with its bottom
    above the lip, then open the gripper so it falls toward the opening."""
    g = recovery_geom(cloud_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if g is None or base is None or q is None:
        return False
    z_drop = max(g["lip"], g["floor"]) + 0.045 + float(grip_offset)
    for f_off in (0.030, -0.010):
        if HALT[0] or elapsed() > T_RECOVERY_END_S:
            return False
        xy = from_base(base, yaw, g["f_front"] + f_off, g["l_c"])
        goal = np.array([xy[0], xy[1], z_drop], dtype=float)
        if carry_to(goal, q, "recovery-drop", hop=0.12, max_hops=3):
            call("recovery-drop-release", open_gripper, 0)
            log("recovery drop: released the cup at forward %.3f m (face %.3f) "
                "with the bottom about %.3f m"
                % (g["f_front"] + f_off, g["f_front"], z_drop - grip_offset))
            return True
    log("recovery drop: the drop point could not be reached")
    return False


# ===========================================================================
# phase 0 - observe and localize
# ===========================================================================
log("=== observe ===")
obs = call("observe:start", get_env_observation)
rgb, depth = (obs[0], obs[1]) if isinstance(obs, (tuple, list)) and len(obs) >= 2 else (None, None)
ctx = call("room", get_room_context)
if isinstance(ctx, dict):
    log("room: current=%r destinations=%s"
        % (ctx.get("current_room"),
           sorted((ctx.get("destinations_world_xyyaw") or {}).keys())))

support = locate(SUPPORT_PROMPTS, "support", None, MIN_SUPPORT_POINTS,
                 min_spread=SUPPORT_MIN_SPREAD_M)
support_z = support_top_z(support["pts"]) if support is not None else None
cup0 = locate(CUP_PROMPTS, "cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
              above_z=support_z)
if cup0 is None:
    cup0 = mask_locator(rgb, depth, "orange cup", ("the orange cup", "orange cup"),
                        ("orange cup", "cup"), "cup-mask", CUP_MAX_DIM_M,
                        MIN_CUP_POINTS, above_z=support_z)
cab0 = locate(CABINET_PROMPTS, "cabinet", CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
              above_z=support_z)
if cab0 is None:
    cab0 = mask_locator(rgb, depth, "open cabinet", ("the open cabinet", "cabinet"),
                        ("open cabinet", "cabinet"), "cabinet-mask",
                        CABINET_MAX_DIM_M, MIN_CABINET_POINTS, above_z=support_z)
log("localized at start: cup=%s cabinet=%s support=%s"
    % (cup0 is not None, cab0 is not None, support is not None))

# ===========================================================================
# phase 1 - dock beside the cup, then re-localize from the docked view
# ===========================================================================
log("=== dock ===")
dock_goal = None
try:
    if support is not None and cup0 is not None:
        dock_goal = planned_dock(support["pts"], cup0["pts"], "dock:cup")
    elif support is not None and cab0 is not None:
        dock_goal = planned_dock(support["pts"], cab0["pts"], "dock:cabinet")
    elif support is not None:
        dock_goal = support_goal(support["pts"])
except Exception as exc:
    log("dock planning raised: %r" % (exc,))
docked = go_to_pose(dock_goal, "dock")
if not docked and not HALT[0]:
    call("dock:nudge", navigate_relative, forward_m=0.15)
log("dock reached=%s at %.1f s" % (docked, elapsed()))

obs = call("observe:docked", get_env_observation)
cup = None
cab = None
if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
    cup = locate(CUP_PROMPTS, "cup@dock", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 above_z=support_z)
    cab = locate(CABINET_PROMPTS, "cabinet@dock", CABINET_MAX_DIM_M,
                 MIN_CABINET_POINTS, above_z=support_z)
if cup is None:
    cup = cup0
    log("cup: keeping the pre-dock model (no usable docked detection)")
if cab is not None and not same_surface(cab, cab0):
    log("cabinet: the docked segmentation disagrees with the start model; keeping the start model")
    cab = cab0
elif cab is None:
    cab = cab0

# ===========================================================================
# phase 2 - grasp
# ===========================================================================
log("=== grasp ===")
moving = False
cand = None
if cup is not None:
    try:
        _res, cand, moving, why = attempt_grasp(cup, "grasp", 3)
        log("grasp result: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
        if not moving and not HALT[0] and elapsed() < T_RETRY_LATEST_S:
            log("grasp: retrying once from a retracted view")
            call("retract", goto_home_joint_position, 0)
            obs2 = call("observe:retry", get_env_observation)
            cup_r = None
            if isinstance(obs2, (tuple, list)) and len(obs2) >= 2 and obs2[0] is not None:
                cup_r = locate(CUP_PROMPTS, "cup@retry", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                               above_z=support_z, self_m=0.06)
            if cup_r is not None and float(np.linalg.norm(
                    cup_r["centre"][:2] - cup["centre"][:2])) <= 0.25:
                cup = cup_r
                _res, cand, moving, why = attempt_grasp(cup, "grasp-retry", 2)
                log("grasp retry: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
            else:
                log("grasp: retry skipped, the cup was not re-detected at its place")
    except Exception as exc:
        log("grasp phase raised: %r" % (exc,))
else:
    log("grasp: no localized cup")

cup_pts = finite_points(cup["pts"]) if cup is not None else None
grip_offset = 0.055
cup_h = 0.090
if cup_pts is not None:
    z_bottom = float(np.percentile(cup_pts[:, 2], 5.0))
    z_top = float(np.percentile(cup_pts[:, 2], 98.0))
    cup_h = float(np.clip(z_top - z_bottom, 0.02, 0.20))
    if cand is not None:
        grip_offset = float(np.clip(float(cand["g_pos"][2]) - z_bottom, 0.0, 0.20))
    log("cup model: bottom %.3f top %.3f height %.3f, grip offset %.3f"
        % (z_bottom, z_top, cup_h, grip_offset))

if moving:
    call("save:grasped", save_current_observation, "grasped")

# ===========================================================================
# phase 3 - align, insert, release
# ===========================================================================
log("=== place ===")
placed = False
if moving and cab is not None:
    try:
        align_for_insert(cab["pts"])
        placed = carry_insert(cab["pts"], grip_offset, cup_h)
    except Exception as exc:
        log("place phase raised: %r" % (exc,))
elif moving:
    log("place: no localized cabinet, keeping the cup in hand")
else:
    log("place: nothing held, no placement attempted")
log("place finished: released=%s at %.1f s" % (placed, elapsed()))

# ===========================================================================
# phase 4 - final evidence
# ===========================================================================
log("=== verify ===")
verified = None
try:
    if placed:
        call("save:placed", save_current_observation, "placed")
        verified = verify_place(cab["pts"]) if cab is not None else None
except Exception as exc:
    log("verification raised: %r" % (exc,))

if terminated():
    log("episode terminated during the policy (tool context expired)")

RESULT = bool(placed) and (verified is not False)
log("RESULT %s (released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
    % (RESULT, placed, verified, moving, docked, elapsed()))

# ===========================================================================
# round-3 recovery - only if the episode is still alive
# ===========================================================================
if not terminated() and elapsed() < T_RECOVERY_PLACE_LATEST_S:
    log("=== recovery ===")
    JOINT_GUARD[0] = 1.25
    try:
        # `moving` is the main pipeline's hold flag; after a release it is stale,
        # so re-measure it once before any recovery motion.
        if moving:
            in_hand_now = call("recovery:in-hand", check_object_in_hand, 0)
            if in_hand_now is False:
                log("recovery: the gripper is empty (previous release); "
                    "treating the cup as free")
                moving = False
        # (a) nothing held: one more grasp from the current (docked) view
        if not moving and elapsed() < T_RECOVERY_GRASP_LATEST_S:
            T_GRASP_END_S = max(T_GRASP_END_S, 190.0)
            # Re-seat the shared lift in the regime that produced every recorded
            # hold (joint4 0.333-0.40 m, parent seeds 5 and 9): every recorded
            # *first* attempt started at joint4 0.451 and failed.  Retract first so
            # the descent cannot drag the empty gripper through the cup.
            call("recovery:retract", goto_home_joint_position, 0)
            try:
                cur_j = joints_now()
                if cur_j is not None and float(cur_j[3]) > 0.40:
                    call("recovery:lift-seat", move_lift, 0.35, 240)
                    again_j = joints_now()
                    log("recovery: joint4 re-seated %.3f -> %.3f m for the extra grasp"
                        % (float(cur_j[3]),
                           float(again_j[3]) if again_j is not None else float("nan")))
            except Exception as exc:
                log("recovery: lift re-seat skipped (%r)" % (exc,))
            obs3 = call("recovery:observe", get_env_observation)
            cup3 = None
            if isinstance(obs3, (tuple, list)) and len(obs3) >= 2 and obs3[0] is not None:
                cup3 = locate(CUP_PROMPTS, "recovery:cup", CUP_MAX_DIM_M,
                              MIN_CUP_POINTS, above_z=support_z, self_m=0.06)
            if cup3 is None:
                log("recovery grasp: the cup is not segmentable from the current view")
            elif cup is not None and float(np.linalg.norm(
                    cup3["centre"][:2] - cup["centre"][:2])) > 0.55:
                log("recovery grasp: the detected cup moved %.3f m from the start model; skipped"
                    % float(np.linalg.norm(cup3["centre"][:2] - cup["centre"][:2])))
            else:
                _r3, cand3, moving3, why3 = attempt_grasp(cup3, "recovery-grasp", 2)
                log("recovery grasp: held=%s (%s) at %.1f s"
                    % (moving3, why3, elapsed()))
                if moving3:
                    cup = cup3
                    moving = True
                    pts3 = finite_points(cup3["pts"])
                    if pts3 is not None:
                        zb = float(np.percentile(pts3[:, 2], 5.0))
                        zt = float(np.percentile(pts3[:, 2], 98.0))
                        cup_h = float(np.clip(zt - zb, 0.02, 0.20))
                        if cand3 is not None:
                            grip_offset = float(np.clip(
                                float(cand3["g_pos"][2]) - zb, 0.0, 0.20))
                        log("recovery cup model: bottom %.3f top %.3f height %.3f grip %.3f"
                            % (zb, zt, cup_h, grip_offset))
                    call("save:recovery-grasped", save_current_observation,
                         "recovery_grasped")

        # (b) hold the cup, raise the lift and insert it once more, deeper
        if moving and cab is not None and not terminated() \
                and elapsed() < T_RECOVERY_PLACE_LATEST_S:
            lift_headroom(0.10)
            # the recorded held seeds needed ~0.5 m of lateral travel to reach
            # the opening centre, so allow four short one-axis steps
            small_base_align(cab["pts"], gap=0.10, max_steps=4)
            if not (HALT[0] or elapsed() > T_RECOVERY_END_S):
                if recovery_place(cab["pts"], grip_offset, cup_h):
                    placed = True
                    verified = verify_place(cab["pts"])
                    log("recovery place: released and checked (verified=%s)" % verified)

        # (c) still holding and nothing inserted: release over the opening
        if moving and cab is not None and not placed and not terminated() \
                and elapsed() < T_RECOVERY_DROP_LATEST_S:
            lift_headroom(0.05)
            small_base_align(cab["pts"], gap=0.08, max_steps=2)
            recovery_drop(cab["pts"], grip_offset)
    except Exception as exc:
        log("recovery raised: %r" % (exc,))

    if terminated():
        log("episode terminated during the recovery")
    RESULT = RESULT or bool(placed and verified is not False)
    log("RESULT-2 %s (released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
        % (RESULT, placed, verified, moving, docked, elapsed()))

```

## program_results

{
  "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769": {
    "executions": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    }
  }
}

## execution_summary

{
  "current_wave": {
    "executions": [
      {
        "execution_id": "bec8bd823c1392d3263d6625eef02afa313c4f2675cc0a081090d965bc0202e8",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 1,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "d7e83f66cee2dadbcc229d722a486e0d54611409ba49eac70f1a6f99cd998bcb"
      },
      {
        "execution_id": "16636ce9cfe147c2b802a2a324fe027db2d3ee36c51efb2da6539e098d5e3c25",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 7,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "18724221bef84a0503597e58a167ba7f82886025f8ac114f328d8e470935b1fa"
      },
      {
        "execution_id": "392889245e529116f75e30d1d3a3ea60d969fdbbbd8f47e7b192b84fb1b4e24a",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 2,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "192b3606b357f605f099759aff0aaee9a79548776b6b64ef7fc4e124ee9ec3dc"
      },
      {
        "execution_id": "7909c5e71bfd30af6fa173d38638859b14d9713f7aa2fff809daa31994dd00f2",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 8,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "d0c2efe51dc454a488d195d1a430119ad40601eeb4029cefe997606624e924ec"
      },
      {
        "execution_id": "d2e89bf451ccea49d212cefd8957d68b92bb39ea2af0283aa2577203fc82ac2e",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 3,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "5147fd38f669c1078b97c50721bd35d89eb0346f33f9e216fb0ef0c89988aeb0"
      },
      {
        "execution_id": "9cc2a519bbfe3265fc209a7a6afb2a6cd9c2452d98d838a93838aa0a69af32d0",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 9,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "350607e0d726226aa681dfc594cedf1169ec9ac7f64faaff66d88a2766d45937"
      },
      {
        "execution_id": "caa4ef2ad28f999e911b521415ca4ce4893fa9c4aa220783435ab397b017bded",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 4,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "cb5386a8c33436065260cece5467f94d5e43f44684295080e56f0aee33d6549f"
      },
      {
        "execution_id": "cff8886bfed1a2083d0ea49ec737d9baaf1e36e23fb158952af855e2ccba6f2e",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 10,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "7682112d11fc2a19951b6876a8bcfcfae1788c85990b5ff9470e4f0c18ed919c"
      },
      {
        "execution_id": "9ad5ff85e962e957a2e532ca0507941ab76da956ddeece53fe9ea71343833e86",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 5,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "040bb9ed82d7989fecca83837c9c5d52175a85c0c83111c5b1d9161f6b9f64c3"
      },
      {
        "execution_id": "104abd71a9e00f8661306a7326307997c09ce9bd62812c50d30c171a59d00922",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 11,
        "task_outcome": "success",
        "progress": 1.0,
        "public_call_evidence": "recorded",
        "source_identity": "c5ce91ca343128abed1e7fd444c399f9d0a53d2fccbbbb2bfed9738ee8cf8391"
      },
      {
        "execution_id": "7ced57ff94a58553b9e13e5f9c49fc2d2c8b90cfda995bd9aadff4fc7d394621",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 6,
        "task_outcome": "success",
        "progress": 1.0,
        "public_call_evidence": "recorded",
        "source_identity": "fbe79182f0978a5687ed45a6c38e6f27eec488626de48193415146ce46c4b88a"
      },
      {
        "execution_id": "05a844aeee4ec61dd7cdce98e49c0345fda8ac8392307c14fa4d5f607769c355",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 12,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "852b0455b9a65dd318ea075e4e35e47047ec70384f2a3305790d0af8ff9b69d0"
      }
    ],
    "execution_count": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    },
    "seeds": [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9,
      10,
      11,
      12
    ],
    "public_calls": 987,
    "operations": [
      {
        "operation": "check_object_in_hand",
        "calls": 40,
        "statuses": {
          "returned": 40
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_current_eef_pose",
        "calls": 340,
        "statuses": {
          "returned": 340
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_current_joint_positions",
        "calls": 33,
        "statuses": {
          "returned": 33
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "ndarray",
            "shape": [
              20
            ],
            "dtype": "float64"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_env_observation",
        "calls": 66,
        "statuses": {
          "returned": 66
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_navigation_pose",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 3,
            "item_types": [
              "float"
            ],
            "sampled_items": 3
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_object_pose",
        "calls": 260,
        "statuses": {
          "returned": 260
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 5,
            "item_types": [
              "ndarray",
              "oriented_box"
            ],
            "sampled_items": 5
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_robot_position",
        "calls": 67,
        "statuses": {
          "returned": 67
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 3,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 3
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_room_context",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "base_pose_world_xyyaw": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "current_room": {
                "type": "str"
              },
              "destinations_world_xyyaw": {
                "type": "dict",
                "fields": {
                  "bedroom": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "dining_room": {
                    "type": "dict",
                    "fields": {
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "kitchen": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "living_room": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "observation_2": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  }
                }
              },
              "map_cache_hit": {
                "type": "bool"
              },
              "map_image": {
                "type": "str"
              },
              "map_origin_world_xy": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "float"
                ],
                "sampled_items": 2
              },
              "map_resolution_m": {
                "type": "float"
              },
              "map_size_xy": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "int"
                ],
                "sampled_items": 2
              },
              "rooms": {
                "type": "list",
                "length": 4,
                "item_types": [
                  "str"
                ],
                "sampled_items": 4
              },
              "success": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "goto_home_joint_position",
        "calls": 8,
        "statuses": {
          "returned": 8
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "grasp_object",
        "calls": 38,
        "statuses": {
          "returned": 37,
          "raised": 1
        },
        "linked_contexts": 0,
        "recorded_errors": {
          "Robot motion is disabled after termination": 1
        },
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "arm": {
                "type": "int"
              },
              "contact_after_lift": {
                "type": "bool"
              },
              "contact_at_grasp": {
                "type": "bool"
              },
              "contact_mode_after_lift": {
                "type": "str"
              },
              "contact_mode_at_grasp": {
                "type": "str"
              },
              "error": {
                "type": "NoneType"
              },
              "exception_type": {
                "type": "NoneType"
              },
              "failure_code": {
                "type": "str"
              },
              "failure_phase": {
                "type": "str"
              },
              "grasp_reached": {
                "type": "bool"
              },
              "gripper_closed": {
                "type": "bool"
              },
              "object_name": {
                "type": "str"
              },
              "object_retained": {
                "type": "bool"
              },
              "phase_durations_s": {
                "type": "dict",
                "fields": {
                  "grasp_execute": {
                    "type": "float"
                  },
                  "grasp_ik": {
                    "type": "float"
                  },
                  "open_gripper": {
                    "type": "float"
                  },
                  "pregrasp_plan_execute": {
                    "type": "float"
                  }
                }
              },
              "postgrasp_lift_reached": {
                "type": "bool"
              },
              "pregrasp_reached": {
                "type": "bool"
              },
              "retention_established": {
                "type": "bool"
              },
              "success": {
                "type": "bool"
              },
              "total_duration_s": {
                "type": "float"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_hand",
        "calls": 7,
        "statuses": {
          "returned": 7
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_lift",
        "calls": 6,
        "statuses": {
          "returned": 6
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_to_joint_positions",
        "calls": 20,
        "statuses": {
          "returned": 19,
          "raised": 1
        },
        "linked_contexts": 0,
        "recorded_errors": {
          "Robot motion is disabled after termination": 1
        },
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "navigate_relative",
        "calls": 13,
        "statuses": {
          "returned": 13
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "failure_code": {
                "type": "str"
              },
              "fallback_candidates_used": {
                "type": "bool"
              },
              "final_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "final_position_error_m": {
                "type": "float"
              },
              "final_yaw_error_rad": {
                "type": "float"
              },
              "planner": {
                "type": "dict",
                "fields": {
                  "angular_ramp_steps": {
                    "type": "int"
                  },
                  "candidate_count": {
                    "type": "int"
                  },
                  "candidate_goal_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "candidate_index": {
                    "type": "int"
                  },
                  "candidate_number": {
                    "type": "int"
                  },
                  "candidate_yaw_error": {
                    "type": "float"
                  },
                  "command_plan_steps": {
                    "type": "int"
                  },
                  "distance_to_candidate_goal": {
                    "type": "float"
                  },
                  "executed": {
                    "type": "bool"
                  },
                  "execution_steps": {
                    "type": "int"
                  },
                  "execution_time_s": {
                    "type": "float"
                  },
                  "execution_waypoint_count": {
                    "type": "int"
                  },
                  "execution_waypoints_xyyaw": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "failure_code": {
                    "type": "str"
                  },
                  "failure_reason": {
                    "type": "str"
                  },
                  "final_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "footprint_radius_m": {
                    "type": "float"
                  },
                  "footprint_scope": {
                    "type": "str"
                  },
                  "goal_cell": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "int"
                    ],
                    "sampled_items": 2
                  },
                  "holding_payload": {
                    "type": "bool"
                  },
                  "map_cache_hit": {
                    "type": "bool"
                  },
                  "max_steps": {
                    "type": "int"
                  },
                  "motion_within_tolerance": {
                    "type": "bool"
                  },
                  "movement_max_steps": {
                    "type": "int"
                  },
                  "navigation_cache": {
                    "type": "dict",
                    "fields": {
                      "carried_record_count": {
                        "type": "int"
                      },
                      "dynamic_record_count": {
                        "type": "int"
                      },
                      "key": {
                        "type": "str"
                      },
                      "path": {
                        "type": "str"
                      },
                      "schema_version": {
                        "type": "str"
                      },
                      "static_seed_status": {
                        "type": "NoneType"
                      },
                      "status": {
                        "type": "str"
                      },
                      "tier": {
                        "type": "str"
                      }
                    }
                  },
                  "navigation_debug_call_number": {
                    "type": "int"
                  },
                  "navigation_debug_movement_number": {
                    "type": "int"
                  },
                  "num_path_cells": {
                    "type": "int"
                  },
                  "num_path_waypoints": {
                    "type": "int"
                  },
                  "path_cells": {
                    "type": "list",
                    "length": 19,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 8
                  },
                  "path_cost": {
                    "type": "float"
                  },
                  "path_length": {
                    "type": "float"
                  },
                  "path_waypoints_xy": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "path_waypoints_xyyaw": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "path_xy": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "planned": {
                    "type": "bool"
                  },
                  "planning_time_s": {
                    "type": "float"
                  },
                  "prepared_plan_reused": {
                    "type": "bool"
                  },
                  "reached": {
                    "type": "bool"
                  },
                  "reached_path_waypoint_index": {
                    "type": "int"
                  },
                  "requested_goal_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "snapped_goal": {
                    "type": "bool"
                  },
                  "snapped_start": {
                    "type": "bool"
                  },
                  "start_cell": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "int"
                    ],
                    "sampled_items": 2
                  },
                  "start_footprint_overlap_cell_count": {
                    "type": "int"
                  },
                  "start_overlap_escape_enabled": {
                    "type": "bool"
                  },
                  "start_overlap_escape_used": {
                    "type": "bool"
                  },
                  "start_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "stop_confirmation_max_steps": {
                    "type": "int"
                  },
                  "stop_confirmation_required_steps": {
                    "type": "int"
                  },
                  "stop_confirmation_started": {
                    "type": "bool"
                  },
                  "stop_confirmation_steps": {
                    "type": "int"
                  },
                  "stop_confirmed": {
                    "type": "bool"
                  },
                  "stop_xy_tolerance": {
                    "type": "float"
                  },
                  "stop_yaw_tolerance": {
                    "type": "float"
                  },
                  "sweep_collision_free": {
                    "type": "bool"
                  },
                  "sweep_overlap_cell_count": {
                    "type": "int"
                  },
                  "sweep_sampled_pose_count": {
                    "type": "int"
                  },
                  "task_success_terminated": {
                    "type": "bool"
                  },
                  "translation_ramp_steps": {
                    "type": "int"
                  }
                }
              },
              "requested_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "requested_local_delta": {
                "type": "dict",
                "fields": {
                  "delta_yaw": {
                    "type": "float"
                  },
                  "forward_m": {
                    "type": "float"
                  },
                  "lateral_m": {
                    "type": "float"
                  }
                }
              },
              "requested_tolerances": {
                "type": "dict",
                "fields": {
                  "xy_m": {
                    "type": "float"
                  },
                  "yaw_rad": {
                    "type": "float"
                  }
                }
              },
              "success": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "navigate_to_pose",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "alternative_candidate_reached": {
                "type": "bool"
              },
              "candidate_attempts": {
                "type": "list",
                "length": 1,
                "item_types": [
                  "dict"
                ],
                "sampled_items": 1
              },
              "candidate_count": {
                "type": "int"
              },
              "candidate_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "candidate_goal_reached": {
                "type": "bool"
              },
              "candidate_index": {
                "type": "int"
              },
              "candidate_number": {
                "type": "int"
              },
              "candidate_yaw_error": {
                "type": "float"
              },
              "distance_from_requested_goal_m": {
                "type": "float"
              },
              "distance_to_candidate_goal": {
                "type": "float"
              },
              "failure_code": {
                "type": "NoneType"
              },
              "failure_reason": {
                "type": "NoneType"
              },
              "final_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "message": {
                "type": "str"
              },
              "movement_performed": {
                "type": "bool"
              },
              "navigation_debug_call_number": {
                "type": "int"
              },
              "navigation_progress_m": {
                "type": "float"
              },
              "next_action_allowed": {
                "type": "bool"
              },
              "requested_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "requested_goal_reached": {
                "type": "bool"
              },
              "selected_candidate_is_requested_goal": {
                "type": "bool"
              },
              "selected_candidate_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "success": {
                "type": "bool"
              },
              "waypoint_index": {
                "type": "int"
              },
              "waypoint_number": {
                "type": "int"
              },
              "waypoint_xyyaw": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "zero_motion_fallback": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "open_gripper",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "NoneType"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "point_prompt_molmo",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "the orange cup": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "NoneType"
                ],
                "sampled_items": 2
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "sample_grasp_pose",
        "calls": 16,
        "statuses": {
          "returned": 16
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "list"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "save_current_observation",
        "calls": 6,
        "statuses": {
          "returned": 6
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "NoneType"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "segment_sam3_text_prompt",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 0,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 1,
            "item_types": [
              "dict"
            ],
            "sampled_items": 1
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "solve_ik",
        "calls": 25,
        "statuses": {
          "returned": 22,
          "raised": 3
        },
        "linked_contexts": 0,
        "recorded_errors": {
          "Lift2 left arm+lift IK failed after 20 deterministic starts (best position error=0.0426 m, orientation error=14.80 deg)": 2,
          "Lift2 left arm+lift IK failed after 20 deterministic starts (best position error=0.0398 m, orientation error=13.71 deg)": 1
        },
        "output_structure_examples": [
          {
            "type": "ndarray",
            "shape": [
              20
            ],
            "dtype": "float64"
          }
        ],
        "examples_count": 1
      }
    ],
    "coverage": {
      "monitors_recorded": 12,
      "linked_calls": 0
    },
    "unit": "distinct execution_id; public invocation per execution; no causal attribution"
  },
  "allowed_history": {
    "executions": {
      "same_as": "current_wave.executions"
    },
    "execution_count": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    },
    "seeds": [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9,
      10,
      11,
      12
    ],
    "public_calls": 987,
    "operations": {
      "same_as": "current_wave.operations"
    },
    "coverage": {
      "monitors_recorded": 12,
      "linked_calls": 0
    },
    "unit": "distinct execution_id; public invocation per execution; no causal attribution"
  },
  "deduplication": "execution_id in last three allowed waves",
  "details_file": "inputs/details/public_execution_facts.json",
  "display_note": "Observed scopes are identical here. Their counts remain separate; identical execution/operation details are displayed once. packet_read returns the complete original facts."
}

## problem_summaries

[
  {
    "problem": {
      "Q": "manipulation",
      "id": "p01",
      "problem": "Program 3efa75b4 finished 10 of 12 recorded executions at progress 0.0; sample_grasp_pose was called 16 times and returned 6-16 world-frame pregrasp/grasp proposals per call, while check_object_in_hand reported no retained object on most grasp attempts. The recorded policy ranked proposals with ad-hoc heuristics (rank_grasps/fallback_grasp) and never checked that the emitted pregrasp/grasp pair is mutually consistent (standoff along the physical approach axis) or that the grasp orientation is a feasible top-down approach for the cup at cabinet height. Missing reusable capability: turn one recorded sample_grasp_pose proposal bundle into a single geometrically self-consistent top-down grasp decision whose poses are the recorded proposal values rather than new or mixed poses.",
      "use_plan": "Public input source: one recorded sample_grasp_pose observation per prepared capture (args ['orange cup', 0.06, 5]; 6-16 pregrasp/grasp pose pairs, world frame, metres and xyzw unit quaternions); prepare_inputs extracts exactly that context into object_name, pregrasp_distance_m, graspnet_top_k and candidates. Invocation condition: at the point where the current policy calls sample_grasp_pose and then ranks candidates, i.e. immediately before every grasp_object attempt. Consumption: when the critic reports ready, A4 passes grasp_pose and pregrasp_pose from the selected candidate verbatim as grasp_object(pregrasp_pose, grasp_pose, object_name); when not ready the decision is discarded and proposals are resampled from a fresh observation instead of executing an inconsistent pair. Effect: grasp_object is only attempted when the emitted pose matches the recorded proposal within 5 mm per component, the emitted pregrasp standoff matches the recorded 0.06 m within 2 mm, and the grasp approach axis is within 35 deg of straight down."
    },
    "objective": "From one recorded sample_grasp_pose proposal bundle for the orange cup, choose one candidate index and emit that candidate's grasp and pregrasp poses as the decision consumed by grasp_object, such that the emitted poses are the recorded proposal values (not fabricated or mixed), the pregrasp standoff matches the recorded pregrasp_distance_m, and the grasp approach axis is a feasible top-down approach.",
    "epoch_id": "a1ca5fb1456a7169aabaef6e7e80ea53dcc9b09e6330a94473cd6c3678a7261c",
    "handoff": [
      {
        "version": "ca0dc15015f28666b3ce1f7356f78c893b67c2cf2265449e6efd1e01814b1c83",
        "ranking": {
          "case_count": 16,
          "coverage": {
            "all_fixed_cases_verified": true,
            "case_count": 16,
            "eligible": true,
            "evaluable_cases_ready": true,
            "expected_rejection_count": 0,
            "hard_contract_pass_rate": 1.0,
            "quality_count": 16,
            "ready": true,
            "rejection_correct_rate": null,
            "score_q": 2456099,
            "seed_coverage": {
              "1": {
                "quality": 1
              },
              "10": {
                "quality": 2
              },
              "11": {
                "quality": 1
              },
              "12": {
                "quality": 1
              },
              "2": {
                "quality": 1
              },
              "3": {
                "quality": 2
              },
              "4": {
                "quality": 2
              },
              "5": {
                "quality": 1
              },
              "6": {
                "quality": 1
              },
              "7": {
                "quality": 1
              },
              "8": {
                "quality": 2
              },
              "9": {
                "quality": 1
              }
            },
            "unscorable_count": 0
          },
          "rank": 1,
          "score_q": 2456099,
          "valid_case_count": 16
        }
      }
    ]
  },
  {
    "problem": {
      "Q": "navigation",
      "id": "p02",
      "problem": "All 12 recorded get_room_context observations return the same destination table (4 rooms, 6 named points) plus the base pose, yet the recorded policy computed its own docking points (planned_dock/support_goal/small_base_align) instead of resolving a recorded room destination into a navigation goal; the run spent 12 navigate_to_pose calls and 10 of 12 executions ended at progress 0.0. Missing reusable capability: resolve a requested room destination name from the recorded destination table into its exact recorded world SE(2) goal and the planar travel distance from the current base pose, so that the next navigate_to_pose call targets a recorded point instead of an invented coordinate.",
      "use_plan": "Public input source: one recorded get_room_context observation per prepared capture, reduced to base_pose_world_xyyaw and destinations_world_xyyaw; prepare_inputs extracts requested_destination 'kitchen.observation_1' only when that key is present in the record and raises InputUnavailable otherwise. Invocation condition: after get_room_context and before calling navigate_to_pose for a cross-room or observation trip. Consumption: when the critic reports ready, A4 passes goal_pose_world_xyyaw as pose_2d to navigate_to_pose and may log planar_distance_m for routing; when the goal is unresolved the rejection branch is consumed by re-reading the room context or choosing another recorded point, never by inventing coordinates. Effect: the emitted goal equals the recorded destination pose within 1 mm per component and 0.01 deg in yaw, and the reported planar distance matches the recorded-base-to-recorded-goal SE(2) distance within 1 mm."
    },
    "objective": "From one recorded get_room_context destination table and the recorded base pose, resolve the requested room.point destination ('kitchen.observation_1') into its exact recorded world SE(2) goal [x_m, y_m, yaw_rad] and the planar travel distance from the recorded base pose, so that the next navigate_to_pose call targets a recorded point instead of an invented docking coordinate.",
    "epoch_id": "cbf7d3ce250c326da0a41c49153ca93998cda5b8d71162c49005679b5c75f2a8",
    "handoff": [
      {
        "version": "80d27df9417ea8ffd923ad8210b86b6648f428efc24558786d97bd612d935301",
        "ranking": {
          "case_count": 12,
          "coverage": {
            "all_fixed_cases_verified": true,
            "case_count": 12,
            "eligible": true,
            "evaluable_cases_ready": true,
            "expected_rejection_count": 0,
            "hard_contract_pass_rate": 1.0,
            "quality_count": 12,
            "ready": true,
            "rejection_correct_rate": null,
            "score_q": 3000000,
            "seed_coverage": {
              "1": {
                "quality": 1
              },
              "10": {
                "quality": 1
              },
              "11": {
                "quality": 1
              },
              "12": {
                "quality": 1
              },
              "2": {
                "quality": 1
              },
              "3": {
                "quality": 1
              },
              "4": {
                "quality": 1
              },
              "5": {
                "quality": 1
              },
              "6": {
                "quality": 1
              },
              "7": {
                "quality": 1
              },
              "8": {
                "quality": 1
              },
              "9": {
                "quality": 1
              }
            },
            "unscorable_count": 0
          },
          "rank": 1,
          "score_q": 3000000,
          "valid_case_count": 12
        }
      }
    ]
  }
]

## candidate_contracts

[
  {
    "version": "80d27df9417ea8ffd923ad8210b86b6648f428efc24558786d97bd612d935301",
    "alias": "trial_w01_p02",
    "signature": "run(inputs)",
    "locked": false,
    "contract": {
      "Q": [
        "navigation"
      ],
      "input_description": "One recorded public get_room_context observation reduced to three fields, all in the world frame. base_pose_world_xyyaw is the robot base pose [x_m, y_m, yaw_rad] as recorded at that call (yaw is the base +X heading measured from world +X about world +Z, so negative yaw is a normal world value). destinations_world_xyyaw is the recorded nested destination table {room_name: {point_name: [x_m, y_m, yaw_rad]}}: outer keys are rooms (kitchen, living_room, dining_room, bedroom) and inner keys are that room's transfer/observation points, not every room having the same points; the recorded captures here carry four rooms and six points, and the requested point is one of them. requested_destination is the 'room.point' key to resolve ('kitchen.observation_1'); it names the entry of destinations_world_xyyaw that must be used, and a bare room name is not used here. All numbers are ordinary JSON numbers in metres or radians; negative coordinates and negative yaw are valid world values and must not be rejected. No field is nullable: an empty destination table, a non-finite number or an absent requested key is an input-contract violation, and the preparer reports it as InputUnavailable instead of preparing a case.",
      "input_schema": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "additionalProperties": false,
        "properties": {
          "base_pose_world_xyyaw": {
            "items": {
              "type": "number"
            },
            "maxItems": 3,
            "minItems": 3,
            "type": "array"
          },
          "destinations_world_xyyaw": {
            "additionalProperties": {
              "additionalProperties": {
                "items": {
                  "type": "number"
                },
                "maxItems": 3,
                "minItems": 3,
                "type": "array"
              },
              "minProperties": 1,
              "type": "object"
            },
            "minProperties": 1,
            "type": "object"
          },
          "requested_destination": {
            "minLength": 3,
            "pattern": "^[A-Za-z0-9_]+\\.[A-Za-z0-9_]+$",
            "type": "string"
          }
        },
        "required": [
          "base_pose_world_xyyaw",
          "destinations_world_xyyaw",
          "requested_destination"
        ],
        "type": "object"
      },
      "local_goals": [
        {
          "Q": "navigation",
          "checker_id": "navigation_goal_quality",
          "checkpoint": "subject_output_available",
          "goal_id": "navigation_goal_quality",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "navigation_goal_quality",
          "reference_ids": [],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "From one recorded get_room_context destination table and the recorded base pose, resolve the requested room.point destination ('kitchen.observation_1') into its exact recorded world SE(2) goal [x_m, y_m, yaw_rad] and the planar travel distance from the recorded base pose, so that the next navigate_to_pose call targets a recorded point instead of an invented docking coordinate.",
      "output_description": "Normal branch: the navigation goal decision. goal_pose_world_xyyaw must be the recorded destination pose [x_m, y_m, yaw_rad] of inputs.requested_destination copied from inputs.destinations_world_xyyaw (world frame; no re-derivation, no snapping and no yaw re-ordering) and planar_distance_m must be the planar (xy-only, z ignored) Euclidean distance in metres from inputs.base_pose_world_xyyaw[0:2] to that recorded destination xy, which is nonnegative. Comparison rules: goal_xy_error_mm = 1000 * max(|dx|, |dy|) over the two planar components, rounded to 0.001 mm; goal_yaw_error_deg = the absolute wrapped angular difference |wrap_to_(-180,180](goal_yaw - recorded_yaw)| in degrees, rounded to 0.001 deg; planar_distance_error_mm = 1000 * |planar_distance_m - hypot(destination_x - base_x, destination_y - base_y)|, rounded to 0.001 mm. Either field may be null, and null is the declared way to say the destination could not be resolved (for example a requested key that is absent from the recorded table): the normal schema still accepts it, the affected measurement is then unavailable, and such an output is never ready. Empty arrays, missing keys, non-finite numbers and negative planar_distance_m still violate the hard normal schema and are contract errors, not rejections. Rejection branch is undeclared: every recorded context used here contains the requested destination, so an unresolvable goal is expressed as null (not ready), never as a fabricated coordinate.",
      "output_handling": {
        "normal": "A4 consumes the decision only when the critic reports ready: it passes goal_pose_world_xyyaw as pose_2d to navigate_to_pose and may log planar_distance_m for route bookkeeping. When ready is false the goal is discarded: the policy re-reads get_room_context or chooses another recorded point, and it must not navigate to an invented coordinate or to a partially copied pose.",
        "rejection": null
      },
      "output_schema": {
        "normal": {
          "$schema": "https://json-schema.org/draft/2020-12/schema",
          "additionalProperties": false,
          "properties": {
            "goal_pose_world_xyyaw": {
              "items": {
                "type": "number"
              },
              "maxItems": 3,
              "minItems": 3,
              "type": [
                "array",
                "null"
              ]
            },
            "planar_distance_m": {
              "minimum": 0,
              "type": [
                "number",
                "null"
              ]
            }
          },
          "required": [
            "goal_pose_world_xyyaw",
            "planar_distance_m"
          ],
          "type": "object"
        },
        "rejection": null
      },
      "primary_Q": "navigation",
      "primary_goal_ids": [
        "navigation_goal_quality"
      ]
    },
    "card_judgment": {
      "applicability": "One recorded get_room_context context with finite base_pose_world_xyyaw, a non-empty nested destinations_world_xyyaw table, and a requested 'room.point' key present in that table; world-frame metres and radians.",
      "dependencies": [],
      "entry": "run(inputs)",
      "function": "Resolve the requested recorded room.point destination into its exact world SE(2) goal and the planar travel distance from the recorded base pose.",
      "limitations": [
        "Returns both declared nulls when no matching nested entry exists or values are unusable; it never fabricates or partially copies a pose.",
        "Scans recorded mapping keys without normalizing names; case or spelling changes from the recorded table are treated as unresolved.",
        "The planar distance is Euclidean base-to-destination xy distance, not a collision-free route length."
      ],
      "method": "Partition requested_destination into room and point, scan the recorded nested room table for matching inner keys, copy the matched pose unchanged, and compute the xy distance with math.sqrt(dx*dx + dy*dy).",
      "name": "nested_destination_scanner",
      "tool": "tool.py"
    },
    "use_plan": "Public input source: one recorded get_room_context observation per prepared capture, reduced to base_pose_world_xyyaw and destinations_world_xyyaw; prepare_inputs extracts requested_destination 'kitchen.observation_1' only when that key is present in the record and raises InputUnavailable otherwise. Invocation condition: after get_room_context and before calling navigate_to_pose for a cross-room or observation trip. Consumption: when the critic reports ready, A4 passes goal_pose_world_xyyaw as pose_2d to navigate_to_pose and may log planar_distance_m for routing; when the goal is unresolved the rejection branch is consumed by re-reading the room context or choosing another recorded point, never by inventing coordinates. Effect: the emitted goal equals the recorded destination pose within 1 mm per component and 0.01 deg in yaw, and the reported planar distance matches the recorded-base-to-recorded-goal SE(2) distance within 1 mm.",
    "dependencies": [],
    "code_file": "inputs/dependencies/tool_80d27df9417ea8ffd923ad8210b86b6648f428efc24558786d97bd612d935301.py",
    "prepare_file": "inputs/dependencies/prepare_80d27df9417ea8ffd923ad8210b86b6648f428efc24558786d97bd612d935301.py",
    "source": "inputs/details/candidates.json"
  },
  {
    "version": "ca0dc15015f28666b3ce1f7356f78c893b67c2cf2265449e6efd1e01814b1c83",
    "alias": "trial_w01_p01",
    "signature": "run(inputs)",
    "locked": false,
    "contract": {
      "Q": [
        "manipulation"
      ],
      "input_description": "One recorded public sample_grasp_pose observation (world frame). object_name is the caller label passed to the tool ('orange cup'); pregrasp_distance_m is the recorded standoff argument in metres (0.06); graspnet_top_k is the recorded candidate cap (integer >= 1); candidates is the recorded aligned proposal list, index 0-based and in recorded order, each element carrying pregrasp_position_world and grasp_position_world as [x_m, y_m, z_m] in the world frame and pregrasp_quaternion_xyzw / grasp_quaternion_xyzw as [qx, qy, qz, qw] unit quaternions (xyzw order, scalar last) in the world frame. No field is nullable: the recorded contexts used here always returned at least one proposal; an empty candidate list is an input-contract violation, not a valid missing case. Values are ordinary JSON numbers in metres or unit-quaternion components; negative coordinates are valid world coordinates and must not be rejected. The list is not sorted by quality and the index space is local to this observation.",
      "input_schema": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "additionalProperties": false,
        "properties": {
          "candidates": {
            "items": {
              "additionalProperties": false,
              "properties": {
                "grasp_position_world": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "grasp_quaternion_xyzw": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 4,
                  "minItems": 4,
                  "type": "array"
                },
                "pregrasp_position_world": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "pregrasp_quaternion_xyzw": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 4,
                  "minItems": 4,
                  "type": "array"
                }
              },
              "required": [
                "pregrasp_position_world",
                "pregrasp_quaternion_xyzw",
                "grasp_position_world",
                "grasp_quaternion_xyzw"
              ],
              "type": "object"
            },
            "minItems": 1,
            "type": "array"
          },
          "graspnet_top_k": {
            "minimum": 1,
            "type": "integer"
          },
          "object_name": {
            "minLength": 1,
            "type": "string"
          },
          "pregrasp_distance_m": {
            "exclusiveMinimum": 0,
            "type": "number"
          }
        },
        "required": [
          "object_name",
          "pregrasp_distance_m",
          "graspnet_top_k",
          "candidates"
        ],
        "type": "object"
      },
      "local_goals": [
        {
          "Q": "manipulation",
          "checker_id": "grasp_decision_quality",
          "checkpoint": "subject_output_available",
          "goal_id": "grasp_decision_quality",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "grasp_decision_quality",
          "reference_ids": [],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "From one recorded sample_grasp_pose proposal bundle for the orange cup, choose one candidate index and emit that candidate's grasp and pregrasp poses as the decision consumed by grasp_object, such that the emitted poses are the recorded proposal values (not fabricated or mixed), the pregrasp standoff matches the recorded pregrasp_distance_m, and the grasp approach axis is a feasible top-down approach.",
      "output_description": "Normal branch: the grasp decision. selected_index is the chosen 0-based index into inputs.candidates. grasp_pose.position_world and grasp_pose.quaternion_xyzw must be the recorded candidate's grasp_position_world and grasp_quaternion_xyzw (world frame, metres, xyzw); pregrasp_pose.position_world and pregrasp_pose.quaternion_xyzw must be the same candidate's pregrasp_position_world and pregrasp_quaternion_xyzw. Copied values are compared per component: pose_match_error_mm = 1000 * max over the six coordinates (grasp xyz, pregrasp xyz) of |output - recorded|, rounded to 0.001 mm. pregrasp_standoff_error_mm = 1000 * | ||p_grasp - p_pregrasp|| - pregrasp_distance_m | computed from the output positions, rounded to 0.001 mm. approach_tilt_deg = degrees of arccos(clip(-u_z, -1, 1)) where u = R(q_grasp) * [0,0,1] is the grasp approach axis (third column of the rotation matrix of the output grasp quaternion, declared xyzw, non-unit quaternions are normalised first) and world -Z is straight down, rounded to 0.001 deg; if the output quaternion is zero-length or selected_index is outside inputs.candidates this measurement is unavailable (null/absent), which is reported as unknown and can never be ready. Missing/null values, empty arrays or an out-of-range index are not rejection: the branch schema still accepts them and the critic reports the affected metric as unavailable. Rejection branch is undeclared: every recorded context used here contains at least one proposal, so 'no feasible candidate' must be expressed by selecting the least-bad existing index and accepting a not-ready score, not by omitting the decision.",
      "output_handling": {
        "normal": "A4 consumes the decision only when the critic reports ready: it calls grasp_object((pregrasp_pose.position_world, pregrasp_pose.quaternion_xyzw), (grasp_pose.position_world, grasp_pose.quaternion_xyzw), object_name) and records selected_index. When ready is false the decision is discarded and the policy resamples sample_grasp_pose from a fresh observation instead of executing a pose pair whose copied values, standoff or approach tilt failed a gate.",
        "rejection": null
      },
      "output_schema": {
        "normal": {
          "$schema": "https://json-schema.org/draft/2020-12/schema",
          "additionalProperties": false,
          "properties": {
            "grasp_pose": {
              "additionalProperties": false,
              "properties": {
                "position_world": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "quaternion_xyzw": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 4,
                  "minItems": 4,
                  "type": "array"
                }
              },
              "required": [
                "position_world",
                "quaternion_xyzw"
              ],
              "type": "object"
            },
            "pregrasp_pose": {
              "additionalProperties": false,
              "properties": {
                "position_world": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "quaternion_xyzw": {
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 4,
                  "minItems": 4,
                  "type": "array"
                }
              },
              "required": [
                "position_world",
                "quaternion_xyzw"
              ],
              "type": "object"
            },
            "selected_index": {
              "minimum": 0,
              "type": "integer"
            }
          },
          "required": [
            "selected_index",
            "grasp_pose",
            "pregrasp_pose"
          ],
          "type": "object"
        },
        "rejection": null
      },
      "primary_Q": "manipulation",
      "primary_goal_ids": [
        "grasp_decision_quality"
      ]
    },
    "card_judgment": {
      "applicability": "One recorded sample_grasp_pose observation for the manipulation target with at least one aligned pregrasp/grasp proposal in world metres/xyzw. Suited to bundles where many proposals exist and the policy wants the pose pair with the most gate headroom rather than the first workable one.",
      "dependencies": {
        "frozen_contracts": [
          "lift2.sample_grasp_pose@1 (aligned world-frame proposal semantics, xyzw)",
          "p01 output contract: selected_index names one recorded candidate, poses copied verbatim"
        ],
        "python": "standard library only (math)",
        "tools": []
      },
      "kind": "grasp_decision",
      "limitations": [
        "Margin maximisation is a proxy for grasp quality; it does not model finger width versus cup diameter, contact friction or cabinet clearance, and a high-margin index can still be a poor physical grasp.",
        "Approach tilt uses the TCP +X axis because that is the recorded Lift2 approach convention and the operative gate definition; a third-column (TCP +Z) interpretation is not supported by this tool.",
        "Poses are never adjusted, so an infeasible bundle produces a not-ready decision rather than a corrected pose.",
        "Zero-length quaternions are treated as an infinite tilt (never favoured) but are still selectable when they are the only proposals.",
        "No IK, collision or reachability check is performed; the recorded proposal list is the sole geometry source."
      ],
      "method": [
        "Copy every candidate's recorded positions and xyzw quaternions unchanged; the tool only ranks existing proposals.",
        "Normalise each grasp quaternion and take the first rotation-matrix column as the Lift2 TCP +X approach axis; compute approach_tilt_deg against world -Z.",
        "Compute pregrasp_standoff_error_mm = 1000 * | ||p_grasp - p_pregrasp|| - pregrasp_distance_m | from the recorded positions.",
        "Express both gates as relative slack: (35 - tilt)/35 and (2 mm - standoff_error_mm)/2 mm.",
        "Choose the candidate with the largest minimum slack (maximin), tie-breaking on approach tilt, then standoff error, then the lowest recorded index.",
        "When every proposal has negative worst-case slack, the largest-slack recorded index is emitted anyway, so the critic sees a not-ready score instead of a missing decision."
      ],
      "name": "topdown_margin_maximax",
      "operation": "sample_grasp_pose",
      "summary": "Reusable capability: convert one recorded sample_grasp_pose proposal bundle into a single grasp decision by maximising the worst-case remaining margin of the recorded pregrasp/grasp pair against the standoff and top-down approach gates."
    },
    "use_plan": "Public input source: one recorded sample_grasp_pose observation per prepared capture (args ['orange cup', 0.06, 5]; 6-16 pregrasp/grasp pose pairs, world frame, metres and xyzw unit quaternions); prepare_inputs extracts exactly that context into object_name, pregrasp_distance_m, graspnet_top_k and candidates. Invocation condition: at the point where the current policy calls sample_grasp_pose and then ranks candidates, i.e. immediately before every grasp_object attempt. Consumption: when the critic reports ready, A4 passes grasp_pose and pregrasp_pose from the selected candidate verbatim as grasp_object(pregrasp_pose, grasp_pose, object_name); when not ready the decision is discarded and proposals are resampled from a fresh observation instead of executing an inconsistent pair. Effect: grasp_object is only attempted when the emitted pose matches the recorded proposal within 5 mm per component, the emitted pregrasp standoff matches the recorded 0.06 m within 2 mm, and the grasp approach axis is within 35 deg of straight down.",
    "dependencies": [],
    "code_file": "inputs/dependencies/tool_ca0dc15015f28666b3ce1f7356f78c893b67c2cf2265449e6efd1e01814b1c83.py",
    "prepare_file": "inputs/dependencies/prepare_ca0dc15015f28666b3ce1f7356f78c893b67c2cf2265449e6efd1e01814b1c83.py",
    "source": "inputs/details/candidates.json"
  }
]

## tools

[
  {
    "alias": "check_object_in_hand",
    "version": "lift2.check_object_in_hand@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand.",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "check_object_in_hand"
      ]
    }
  },
  {
    "alias": "close_gripper",
    "version": "lift2.close_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "close_gripper"
      ]
    }
  },
  {
    "alias": "find_object_base_rotate",
    "version": "lift2.find_object_base_rotate@1",
    "signature": "(object_name: 'str') -> 'bool'",
    "purpose": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "find_object_base_rotate"
      ]
    }
  },
  {
    "alias": "get_current_eef_pose",
    "version": "lift2.get_current_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read",
    "interface": {
      "frame": "world",
      "quaternion": "xyzw"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_current_eef_pose"
      ]
    }
  },
  {
    "alias": "get_current_joint_positions",
    "version": "lift2.get_current_joint_positions@1",
    "signature": "() -> 'np.ndarray'",
    "purpose": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.",
      "joint_order": [
        "joint1",
        "joint2",
        "joint3",
        "joint4",
        "left_joint11",
        "left_joint12",
        "left_joint13",
        "left_joint14",
        "left_joint15",
        "left_joint16",
        "right_joint21",
        "right_joint22",
        "right_joint23",
        "right_joint24",
        "right_joint25",
        "right_joint26",
        "left_joint17",
        "left_joint18",
        "right_joint27",
        "right_joint28"
      ],
      "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order",
      "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_current_joint_positions"
      ]
    }
  },
  {
    "alias": "get_env_observation",
    "version": "lift2.get_env_observation@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_env_observation"
      ]
    }
  },
  {
    "alias": "get_navigation_pose",
    "version": "lift2.get_navigation_pose@1",
    "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'",
    "purpose": "world x, y, yaw tuple",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds",
      "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.",
      "returns": "world x, y, yaw tuple"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_navigation_pose"
      ]
    }
  },
  {
    "alias": "get_object_pose",
    "version": "lift2.get_object_pose@1",
    "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'",
    "purpose": "position, quaternion, optional OBB extent, filtered points, OBB",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.",
      "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.",
      "low_score": "five None values",
      "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.",
      "quaternion": "wxyz",
      "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.",
      "returns": "position, quaternion, optional OBB extent, filtered points, OBB"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_object_pose"
      ]
    }
  },
  {
    "alias": "get_robot_position",
    "version": "lift2.get_robot_position@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'",
    "purpose": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "quaternion": "xyzw",
      "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_robot_position"
      ]
    }
  },
  {
    "alias": "get_robot_relative_eef_pose",
    "version": "lift2.get_robot_relative_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read",
    "interface": {
      "frame": "robot base",
      "quaternion": "xyzw"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_robot_relative_eef_pose"
      ]
    }
  },
  {
    "alias": "get_room_context",
    "version": "lift2.get_room_context@1",
    "signature": "() -> 'dict'",
    "purpose": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).",
      "result_fields": {
        "base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]",
        "current_room": "room name or null",
        "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.",
        "map_cache_hit": "bool",
        "map_image": "readable PNG file path",
        "map_origin_world_xy": "[x_m, y_m]",
        "map_resolution_m": "metres per cell",
        "map_size_xy": "[width_cells, height_cells]",
        "rooms": "available room names",
        "success": "bool"
      },
      "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations",
      "rooms": [
        "kitchen",
        "living_room",
        "dining_room",
        "bedroom"
      ],
      "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_room_context"
      ]
    }
  },
  {
    "alias": "get_room_navigation_route",
    "version": "lift2.get_room_navigation_route@1",
    "signature": "(destination: 'str') -> 'dict'",
    "purpose": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points",
      "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.",
      "parameters": [
        "destination"
      ],
      "result_fields": {
        "destination": "room.point",
        "destination_room": "room name",
        "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure",
        "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]",
        "path_length_m": "float, on success",
        "route_id": "string, on success",
        "route_image": "readable PNG path, on success",
        "source_room": "room name or null",
        "success": "bool",
        "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"
      },
      "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_room_navigation_route"
      ]
    }
  },
  {
    "alias": "get_sam3_mask",
    "version": "lift2.get_sam3_mask@1",
    "signature": "(object_name: 'str') -> 'np.integer'",
    "purpose": "highest-score mask pixel count",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when no detection exists",
      "returns": "highest-score mask pixel count"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_sam3_mask"
      ]
    }
  },
  {
    "alias": "goto_home_joint_position",
    "version": "lift2.goto_home_joint_position@1",
    "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "goto_home_joint_position"
      ]
    }
  },
  {
    "alias": "grasp_object",
    "version": "lift2.grasp_object@1",
    "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'",
    "purpose": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "field_scope": {
        "contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations",
        "gripper_closed": "close command state, not measured finger aperture",
        "object_retained": "alias of contact_after_lift, not independently measured sustained retention",
        "retention_established": "false on the formal path; no synthetic attachment is created"
      },
      "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.",
      "quaternion": "xyzw",
      "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.",
      "stable_fields": [
        "success",
        "object_name",
        "arm",
        "pregrasp_reached",
        "grasp_reached",
        "gripper_closed",
        "contact_at_grasp",
        "contact_after_lift",
        "contact_mode_at_grasp",
        "contact_mode_after_lift",
        "object_retained",
        "postgrasp_lift_reached",
        "failure_phase",
        "failure_code",
        "error",
        "exception_type"
      ],
      "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "grasp_object"
      ]
    }
  },
  {
    "alias": "lift_arm",
    "version": "lift2.lift_arm@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "lift_arm"
      ]
    }
  },
  {
    "alias": "measure_surface_clearance",
    "version": "lift2.measure_surface_clearance@1",
    "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'",
    "purpose": "structured chassis/torso-to-surface clearance measurement in world coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "parameters": [
        "P_surface",
        "surface_kind"
      ],
      "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates",
      "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "measure_surface_clearance"
      ]
    }
  },
  {
    "alias": "move_hand",
    "version": "lift2.move_hand@1",
    "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "quaternion": "xyzw",
      "returns": "bool"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_hand"
      ]
    }
  },
  {
    "alias": "move_lift",
    "version": "lift2.move_lift@1",
    "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_lift"
      ]
    }
  },
  {
    "alias": "move_to_joint_positions",
    "version": "lift2.move_to_joint_positions@1",
    "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target",
      "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.",
      "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_to_joint_positions"
      ]
    }
  },
  {
    "alias": "navigate_relative",
    "version": "lift2.navigate_relative@1",
    "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'",
    "purpose": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "bounds": {
        "absolute_delta_yaw_degrees": 45.0,
        "final_xy_tolerance_m": [
          0.002,
          0.01
        ],
        "final_yaw_tolerance_radians": [
          0.004363323129985824,
          0.05235987755982989
        ],
        "translation_m": 1.0
      },
      "defaults": [
        0.0,
        0.0,
        0.0,
        0.01,
        0.05235987755982989
      ],
      "parameters": [
        "forward_m",
        "lateral_m",
        "delta_yaw",
        "final_xy_tolerance",
        "final_yaw_tolerance"
      ],
      "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "navigate_relative"
      ]
    }
  },
  {
    "alias": "navigate_to_pose",
    "version": "lift2.navigate_to_pose@1",
    "signature": "(pose_2d)",
    "purpose": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue",
      "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.",
      "parameters": [
        "pose_2d"
      ],
      "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "navigate_to_pose"
      ]
    }
  },
  {
    "alias": "open_gripper",
    "version": "lift2.open_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "None"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "open_gripper"
      ]
    }
  },
  {
    "alias": "point_prompt_molmo",
    "version": "lift2.point_prompt_molmo@1",
    "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'",
    "purpose": "mapping from prompt to optional pixel coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "mapping from prompt to optional pixel coordinates",
      "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "point_prompt_molmo"
      ]
    }
  },
  {
    "alias": "sample_grasp_pose",
    "version": "lift2.sample_grasp_pose@1",
    "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'",
    "purpose": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.",
      "grasp_depth_adjustment_bounds_m": [
        -0.02,
        0.04
      ],
      "graspnet_top_k_bounds": [
        1,
        5
      ],
      "low_score": "(None, None)",
      "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support",
      "pregrasp_distance_bounds_m": [
        0.03,
        0.18
      ],
      "quaternion": "xyzw",
      "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "sample_grasp_pose"
      ]
    }
  },
  {
    "alias": "save_current_observation",
    "version": "lift2.save_current_observation@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact",
    "interface": {
      "artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.",
      "returns": "None"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "save_current_observation"
      ]
    }
  },
  {
    "alias": "segment_sam3_point_prompt",
    "version": "lift2.segment_sam3_point_prompt@1",
    "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "SAM3 result list",
      "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "segment_sam3_point_prompt"
      ]
    }
  },
  {
    "alias": "segment_sam3_text_prompt",
    "version": "lift2.segment_sam3_text_prompt@1",
    "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "SAM3 result list",
      "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "segment_sam3_text_prompt"
      ]
    }
  },
  {
    "alias": "solve_ik",
    "version": "lift2.solve_ik@1",
    "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'",
    "purpose": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.",
      "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.",
      "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world",
      "quaternion": "wxyz",
      "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false",
      "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "solve_ik"
      ]
    }
  },
  {
    "alias": "write_video",
    "version": "lift2.write_video@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact",
    "interface": {
      "coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.",
      "returns": "None",
      "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "write_video"
      ]
    }
  },
  {
    "alias": "trial_w01_p02",
    "version": "80d27df9417ea8ffd923ad8210b86b6648f428efc24558786d97bd612d935301",
    "signature": "run(inputs)",
    "purpose": "nested_destination_scanner",
    "locked": false,
    "side_effect": null,
    "interface": {
      "Q": [
        "navigation"
      ],
      "input_description": "One recorded public get_room_context observation reduced to three fields, all in the world frame. base_pose_world_xyyaw is the robot base pose [x_m, y_m, yaw_rad] as recorded at that call (yaw is the base +X heading measured from world +X about world +Z, so negative yaw is a normal world value). destinations_world_xyyaw is the recorded nested destination table {room_name: {point_name: [x_m, y_m, yaw_rad]}}: outer keys are rooms (kitchen, living_room, dining_room, bedroom) and inner keys are that room's transfer/observation points, not every room having the same points; the recorded captures here carry four rooms and six points, and the requested point is one of them. requested_destination is the 'room.point' key to resolve ('kitchen.observation_1'); it names the entry of destinations_world_xyyaw that must be used, and a bare room name is not used here. All numbers are ordinary JSON numbers in metres or radians; negative coordinates and negative yaw are valid world values and must not be rejected. No field is nullable: an empty destination table, a non-finite number or an absent requested key is an input-contract violation, and the preparer reports it as InputUnavailable instead of preparing a case.",
      "local_goals": [
        {
          "Q": "navigation",
          "checker_id": "navigation_goal_quality",
          "checkpoint": "subject_output_available",
          "goal_id": "navigation_goal_quality",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "navigation_goal_quality",
          "reference_ids": [],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "From one recorded get_room_context destination table and the recorded base pose, resolve the requested room.point destination ('kitchen.observation_1') into its exact recorded world SE(2) goal [x_m, y_m, yaw_rad] and the planar travel distance from the recorded base pose, so that the next navigate_to_pose call targets a recorded point instead of an invented docking coordinate.",
      "output_description": "Normal branch: the navigation goal decision. goal_pose_world_xyyaw must be the recorded destination pose [x_m, y_m, yaw_rad] of inputs.requested_destination copied from inputs.destinations_world_xyyaw (world frame; no re-derivation, no snapping and no yaw re-ordering) and planar_distance_m must be the planar (xy-only, z ignored) Euclidean distance in metres from inputs.base_pose_world_xyyaw[0:2] to that recorded destination xy, which is nonnegative. Comparison rules: goal_xy_error_mm = 1000 * max(|dx|, |dy|) over the two planar components, rounded to 0.001 mm; goal_yaw_error_deg = the absolute wrapped angular difference |wrap_to_(-180,180](goal_yaw - recorded_yaw)| in degrees, rounded to 0.001 deg; planar_distance_error_mm = 1000 * |planar_distance_m - hypot(destination_x - base_x, destination_y - base_y)|, rounded to 0.001 mm. Either field may be null, and null is the declared way to say the destination could not be resolved (for example a requested key that is absent from the recorded table): the normal schema still accepts it, the affected measurement is then unavailable, and such an output is never ready. Empty arrays, missing keys, non-finite numbers and negative planar_distance_m still violate the hard normal schema and are contract errors, not rejections. Rejection branch is undeclared: every recorded context used here contains the requested destination, so an unresolvable goal is expressed as null (not ready), never as a fabricated coordinate.",
      "output_handling": {
        "normal": "A4 consumes the decision only when the critic reports ready: it passes goal_pose_world_xyyaw as pose_2d to navigate_to_pose and may log planar_distance_m for route bookkeeping. When ready is false the goal is discarded: the policy re-reads get_room_context or chooses another recorded point, and it must not navigate to an invented coordinate or to a partially copied pose.",
        "rejection": null
      },
      "primary_Q": "navigation",
      "primary_goal_ids": [
        "navigation_goal_quality"
      ]
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "trial_w01_p02"
      ]
    }
  },
  {
    "alias": "trial_w01_p01",
    "version": "ca0dc15015f28666b3ce1f7356f78c893b67c2cf2265449e6efd1e01814b1c83",
    "signature": "run(inputs)",
    "purpose": "topdown_margin_maximax",
    "locked": false,
    "side_effect": null,
    "interface": {
      "Q": [
        "manipulation"
      ],
      "input_description": "One recorded public sample_grasp_pose observation (world frame). object_name is the caller label passed to the tool ('orange cup'); pregrasp_distance_m is the recorded standoff argument in metres (0.06); graspnet_top_k is the recorded candidate cap (integer >= 1); candidates is the recorded aligned proposal list, index 0-based and in recorded order, each element carrying pregrasp_position_world and grasp_position_world as [x_m, y_m, z_m] in the world frame and pregrasp_quaternion_xyzw / grasp_quaternion_xyzw as [qx, qy, qz, qw] unit quaternions (xyzw order, scalar last) in the world frame. No field is nullable: the recorded contexts used here always returned at least one proposal; an empty candidate list is an input-contract violation, not a valid missing case. Values are ordinary JSON numbers in metres or unit-quaternion components; negative coordinates are valid world coordinates and must not be rejected. The list is not sorted by quality and the index space is local to this observation.",
      "local_goals": [
        {
          "Q": "manipulation",
          "checker_id": "grasp_decision_quality",
          "checkpoint": "subject_output_available",
          "goal_id": "grasp_decision_quality",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "grasp_decision_quality",
          "reference_ids": [],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "From one recorded sample_grasp_pose proposal bundle for the orange cup, choose one candidate index and emit that candidate's grasp and pregrasp poses as the decision consumed by grasp_object, such that the emitted poses are the recorded proposal values (not fabricated or mixed), the pregrasp standoff matches the recorded pregrasp_distance_m, and the grasp approach axis is a feasible top-down approach.",
      "output_description": "Normal branch: the grasp decision. selected_index is the chosen 0-based index into inputs.candidates. grasp_pose.position_world and grasp_pose.quaternion_xyzw must be the recorded candidate's grasp_position_world and grasp_quaternion_xyzw (world frame, metres, xyzw); pregrasp_pose.position_world and pregrasp_pose.quaternion_xyzw must be the same candidate's pregrasp_position_world and pregrasp_quaternion_xyzw. Copied values are compared per component: pose_match_error_mm = 1000 * max over the six coordinates (grasp xyz, pregrasp xyz) of |output - recorded|, rounded to 0.001 mm. pregrasp_standoff_error_mm = 1000 * | ||p_grasp - p_pregrasp|| - pregrasp_distance_m | computed from the output positions, rounded to 0.001 mm. approach_tilt_deg = degrees of arccos(clip(-u_z, -1, 1)) where u = R(q_grasp) * [0,0,1] is the grasp approach axis (third column of the rotation matrix of the output grasp quaternion, declared xyzw, non-unit quaternions are normalised first) and world -Z is straight down, rounded to 0.001 deg; if the output quaternion is zero-length or selected_index is outside inputs.candidates this measurement is unavailable (null/absent), which is reported as unknown and can never be ready. Missing/null values, empty arrays or an out-of-range index are not rejection: the branch schema still accepts them and the critic reports the affected metric as unavailable. Rejection branch is undeclared: every recorded context used here contains at least one proposal, so 'no feasible candidate' must be expressed by selecting the least-bad existing index and accepting a not-ready score, not by omitting the decision.",
      "output_handling": {
        "normal": "A4 consumes the decision only when the critic reports ready: it calls grasp_object((pregrasp_pose.position_world, pregrasp_pose.quaternion_xyzw), (grasp_pose.position_world, grasp_pose.quaternion_xyzw), object_name) and records selected_index. When ready is false the decision is discarded and the policy resamples sample_grasp_pose from a fresh observation instead of executing a pose pair whose copied values, standoff or approach tilt failed a gate.",
        "rejection": null
      },
      "primary_Q": "manipulation",
      "primary_goal_ids": [
        "grasp_decision_quality"
      ]
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "trial_w01_p01"
      ]
    }
  }
]

## Available materials

{"available_sections": ["candidate_contracts", "deliverables", "execution_details", "execution_summary", "feedback", "objective", "problem_summaries", "program", "program_results", "program_source", "results", "tools"], "sources": ["incumbent", "program:code.py", "runtime:runtime.py", "trial_w01_p02", "trial_w01_p01"], "query_types": ["sections", "tools", "source"]}

## Deliver and check

["<program>/policy.py", "<program>/tool_requirements.json"]

{
  "reader": "packet_read({\"sections\": [\"tools\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": "packet_read({\"source\":\"incumbent\"})",
  "self_test": "self_test({})",
  "integration": "context=tools.latest_observation()\nwith tools.effect(context) as scope:\n    value=scope.call(exact_alias) # or scope.call(exact_alias, inputs=declared_public_inputs)\n    # Consume normal/rejection by the frozen schema and output_handling."
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with native packet_read. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. full=true exports original large values; an export is distinct from fully displaying them.

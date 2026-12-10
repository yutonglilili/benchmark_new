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

# ---- runtime bindings supplied to run_task(public, tools) ------------------
PUBLIC = None
TOOLS = None
CANDIDATE_ALIAS = "trial_w01_p01"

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
# public tool bindings
# ===========================================================================
def _api(name):
    if PUBLIC is None:
        raise RuntimeError("public API is not bound: " + name)
    return getattr(PUBLIC, name)

def get_env_observation(*a, **k):
    return _api("get_env_observation")(*a, **k)


def get_object_pose(*a, **k):
    return _api("get_object_pose")(*a, **k)


def get_robot_position(*a, **k):
    return _api("get_robot_position")(*a, **k)


def get_current_eef_pose(*a, **k):
    return _api("get_current_eef_pose")(*a, **k)


def get_current_joint_positions(*a, **k):
    return _api("get_current_joint_positions")(*a, **k)


def get_navigation_pose(*a, **k):
    return _api("get_navigation_pose")(*a, **k)


def navigate_to_pose(*a, **k):
    return _api("navigate_to_pose")(*a, **k)


def navigate_relative(*a, **k):
    return _api("navigate_relative")(*a, **k)


def sample_grasp_pose(*a, **k):
    return _api("sample_grasp_pose")(*a, **k)


def grasp_object(*a, **k):
    return _api("grasp_object")(*a, **k)


def check_object_in_hand(*a, **k):
    return _api("check_object_in_hand")(*a, **k)


def point_prompt_molmo(*a, **k):
    return _api("point_prompt_molmo")(*a, **k)


def segment_sam3_point_prompt(*a, **k):
    return _api("segment_sam3_point_prompt")(*a, **k)


def segment_sam3_text_prompt(*a, **k):
    return _api("segment_sam3_text_prompt")(*a, **k)


def solve_ik(*a, **k):
    return _api("solve_ik")(*a, **k)


def move_to_joint_positions(*a, **k):
    return _api("move_to_joint_positions")(*a, **k)


def move_hand(*a, **k):
    return _api("move_hand")(*a, **k)


def move_lift(*a, **k):
    return _api("move_lift")(*a, **k)


def open_gripper(*a, **k):
    return _api("open_gripper")(*a, **k)


def goto_home_joint_position(*a, **k):
    return _api("goto_home_joint_position")(*a, **k)


def save_current_observation(*a, **k):
    return _api("save_current_observation")(*a, **k)


def get_room_context(*a, **k):
    return _api("get_room_context")(*a, **k)


def get_robot_relative_eef_pose(*a, **k):
    return _api("get_robot_relative_eef_pose")(*a, **k)


def get_sam3_mask(*a, **k):
    return _api("get_sam3_mask")(*a, **k)


def close_gripper(*a, **k):
    return _api("close_gripper")(*a, **k)


def find_object_base_rotate(*a, **k):
    return _api("find_object_base_rotate")(*a, **k)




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


def _candidate_arrays(preg, gras):
    """Compact aligned sampler output into candidate rows plus original indices."""
    keep = []
    if not isinstance(preg, list) or not isinstance(gras, list):
        return keep
    for i in range(min(len(preg), len(gras))):
        try:
            pp = arr3(preg[i][0])
            pq = flat(preg[i][1], 4)
            gp = arr3(gras[i][0])
            gq = flat(gras[i][1], 4)
        except Exception:
            continue
        if pp is None or pq is None or gp is None or gq is None:
            continue
        nq = float(np.linalg.norm(pq))
        ng = float(np.linalg.norm(gq))
        if nq < 1e-6 or ng < 1e-6:
            continue
        keep.append({"idx": int(i), "g_pos": gp, "g_q": gq / ng,
                     "pregrasp": (pp, pq / nq), "down": _down_component(gq),
                     "dxy": 0.0})
    return keep


def _down_component(q):
    if Rot is None:
        return 0.0
    try:
        return float(Rot.from_quat(q).apply(np.array([1.0, 0.0, 0.0]))[2])
    except Exception:
        return 0.0


def _candidate_payload(keep, pts, object_name):
    """The frozen explicit input: current-view aligned candidates and cup cloud."""
    cloud = finite_points(pts)
    if cloud is None:
        cloud = np.zeros((0, 3), dtype=float)
    if keep:
        pre_pos = np.asarray([row["pregrasp"][0] for row in keep], dtype=float).reshape(-1, 3)
        pre_q = np.asarray([row["pregrasp"][1] for row in keep], dtype=float).reshape(-1, 4)
        grasp_pos = np.asarray([row["g_pos"] for row in keep], dtype=float).reshape(-1, 3)
        grasp_q = np.asarray([row["g_q"] for row in keep], dtype=float).reshape(-1, 4)
    else:
        pre_pos = np.zeros((0, 3), dtype=float)
        pre_q = np.zeros((0, 4), dtype=float)
        grasp_pos = np.zeros((0, 3), dtype=float)
        grasp_q = np.zeros((0, 4), dtype=float)
    return {
        "object_name": str(object_name),
        "pregrasp_positions": pre_pos,
        "pregrasp_quaternions_xyzw": pre_q,
        "grasp_positions": grasp_pos,
        "grasp_quaternions_xyzw": grasp_q,
        "observed_cloud": np.asarray(cloud, dtype=float).reshape(-1, 3),
    }


def _candidate_branch(out, count):
    """Consume the frozen normal/rejection branch; never parse the reason text."""
    if isinstance(out, dict) and "status" in out:
        if out.get("status") == "no_candidate" and isinstance(out.get("reason"), str) and out["reason"]:
            return "rejection", []
        return "unusable", []
    if not isinstance(out, dict):
        return "unusable", []
    try:
        sel = int(out["selection_index"])
        ranking = [int(i) for i in out["ranking"]]
    except Exception:
        return "unusable", []
    if not (0 <= sel < count):
        return "unusable", []
    order = []
    for i in ranking:
        if 0 <= i < count and i not in order:
            order.append(i)
    if sel in order:
        order.remove(sel)
    order = [sel] + order
    for i in range(count):
        if i not in order:
            order.append(i)
    return "normal", order


def _run_ranked(ranked, cup, tag, max_candidates):
    """Execute the ordered candidates until one is verified or the budget ends."""
    if not ranked:
        return None, None, False, "no ranked candidate"
    for k, cand in enumerate(ranked[:int(max_candidates)]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k),
                   grasp_object, cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                   cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        log("%s attempt %d: idx %s z %.3f down %+.2f -> held=%s (%s)"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]),
               float(cand["down"]), held, why))
        if held:
            return res, cand, True, why
    return None, None, False, "no verified hold"


def _fallback_attempt(cup, tag, why):
    """Declared recovery branch: a synthetic top-down grasp from the observed cloud."""
    fb = fallback_grasp(cup["pts"])
    if fb is None:
        log("%s: %s and no usable synthetic fallback" % (tag, why))
        return None, None, False, "no grasp candidate"
    log("%s: %s; using the declared top-down recovery grasp from the observed cloud"
        % (tag, why))
    res = call(tag + ":fallback-grasp", grasp_object, fb["pregrasp"],
               (fb["g_pos"], fb["g_q"]), cup["prompt"], 0)
    held, why2 = verify_hold(res, cup["pts"], tag + ":fallback")
    log("%s fallback: held=%s (%s)" % (tag, held, why2))
    return (res, fb, True, why2) if held else (None, None, False, why2)


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample the current view, let the frozen candidate tool order the aligned
    pairs, and execute that order.  -> (res, cand, held, why)"""
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, 5)
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    keep = _candidate_arrays(preg, gras) if preg and gras else []
    log("%s: sample_grasp_pose returned %d aligned pairs" % (tag, len(keep)))
    payload = _candidate_payload(keep, cup["pts"], cup["prompt"])
    branch, order = "error", []
    context = None
    if TOOLS is not None:
        try:
            context = TOOLS.latest_observation()
        except Exception as exc:
            log("%s: no public context for the candidate decision (%r)" % (tag, exc))
            context = None
    if TOOLS is not None and context is None:
        log("%s: no public observation context; candidate tool not called" % tag)
    elif TOOLS is not None:
        try:
            with TOOLS.effect(context) as scope:
                try:
                    out = scope.call(CANDIDATE_ALIAS, inputs=payload)
                except Exception as exc:
                    log("%s: candidate tool raised %r" % (tag, exc))
                    out = None
                branch, order = _candidate_branch(out, len(keep))
                log("%s: candidate decision branch=%s order=%s"
                    % (tag, branch, order[:6]))
                if branch == "normal":
                    ranked = [keep[pos] for pos in order]
                    return _run_ranked(ranked, cup, tag, max_candidates)
                if branch == "rejection":
                    log("%s: candidate tool rejected this view; no candidate is executed" % tag)
                else:
                    log("%s: candidate output was not usable; no candidate is executed" % tag)
        except Exception as exc:
            log("%s: candidate decision block raised %r; using the observed ranking"
                % (tag, exc))
            branch = "error"
    if branch == "rejection":
        # The frozen contract forbids executing any candidate from a rejected view.
        # The caller's retry path re-observes and re-samples before the next attempt.
        return None, None, False, "candidate rejection: re-observe and re-sample"
    if branch == "unusable":
        return None, None, False, "candidate output unusable: no candidate executed"
    if branch == "error":
        ranked = rank_grasps(preg, gras, cup["pts"])
        if ranked:
            log("%s: candidate-tool error fallback to the observed ranking (%d rows)"
                % (tag, len(ranked)))
            return _run_ranked(ranked, cup, tag, max_candidates)
    return _fallback_attempt(cup, tag, "candidate branch=%s" % branch)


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


def _run():
    """One complete attempt for the supplied task instance."""
    global RESULT, T_GRASP_END_S, T0, JOINT_GUARD, HALT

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


def run_task(public, tools):
    """Bind the live public API and the generated-tool runtime, then run once."""
    global PUBLIC, TOOLS, T0, HALT, RESULT, JOINT_GUARD, T_GRASP_END_S
    PUBLIC = public
    TOOLS = tools
    T0 = time.time()
    HALT[0] = False
    RESULT = False
    JOINT_GUARD[0] = 1.0
    T_GRASP_END_S = 175.0
    try:
        _run()
    except Exception as exc:
        log("policy raised: %r" % (exc,))
    return bool(RESULT)


# ===========================================================================
# A4 integration layer.
#
# This block is appended after the inherited policy body and deliberately
# re-defines `_run` and `run_task` (later module-level definitions win).  The
# inherited helpers above stay in use; the alternatives below add:
#
#   * honest consumption of every motion-tool boolean, judged together with a
#     measured TCP/joint change (a refused motion never leads to a release),
#   * a bounded, observation-changing grasp ladder instead of identical retries
#     (fresh view + lift re-seat + sampler standoff/top-k/depth variation),
#   * PAYLOAD_CONTACT_LOST as a re-grasp trigger from the last public cup
#     observation, never as "keep driving the base",
#   * a strict release gate and one bounded post-release verification that
#     reports inside / outside / unverified instead of claiming "placed".
#
# MODE selects the strategy under test:
#   two_stage    - default sampler first; lift re-seat only on the retry view
#   reseat_first - lift re-seat before the first grasp view
#   arm_first    - placement prefers arm-only transport, base moves only if the
#                  pre-insert point is out of reach
#   pre_align    - empty-handed base pre-alignment to the opening before the
#                  grasp, so the held insertion is arm-only
# ===========================================================================
MODE = 'reseat_first'
USE_TOOL = True

GRASP_VIEWS = (
    {"pregrasp": 0.06, "top_k": 5, "depth": 0.00},
    {"pregrasp": 0.09, "top_k": 5, "depth": 0.00},
    {"pregrasp": 0.05, "top_k": 4, "depth": 0.02},
)
GRASP_VIEW_LIMIT = 3
GRASP_CANDIDATES_PER_VIEW = 2
# failure codes that mean "this view cannot execute a grasp"; retrying another
# index from the same view wastes the attempt budget, so the ladder changes view
VIEW_FAILURE_CODES = ("GRASP_EXECUTION_FAILED", "PREGRASP_PLANNING_FAILED",
                      "PREGRASP_PLAN_EXECUTE_FAILED")
LIFT_SEAT_M = 0.36
CUP_POINT_PROMPTS = ("the orange cup", "orange cup")
CAB_POINT_PROMPTS = ("the open cabinet", "open cabinet")


# ---------------------------------------------------------------------------
# lift seating / observation refresh
# ---------------------------------------------------------------------------
def seat_lift(target=LIFT_SEAT_M):
    """Lower/raise joint4 into the regime that produced recorded holds."""
    cur = joints_now()
    if cur is None:
        log("seat: joint state unreadable; lift unchanged")
        return None
    j4 = float(cur[3])
    if j4 <= float(target) + 0.02:
        log("seat: joint4 %.3f m already at/below %.2f m" % (j4, float(target)))
        return j4
    ret = call("seat:lift", move_lift, float(target), 240)
    after = joints_now()
    j4b = None
    if after is not None:
        j4b = float(after[3])
    log("seat: joint4 %.3f -> %s m (asked %.3f, tool_ok=%s)"
        % (j4, "n/a" if j4b is None else "%.3f" % j4b, float(target), ret))
    if j4b is None or (j4 - j4b) < 0.01:
        log("seat: joint4 did not move; the sampler keeps the current lift")
    return j4b


def refresh_cup(ref, tag, support_z, max_move=0.30):
    """Re-observe the cup from the current view (label ladder + mask fallback)."""
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        log("%s: no observation for the cup refresh" % tag)
        return None
    got = locate(CUP_PROMPTS, tag, CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 above_z=support_z, self_m=0.06)
    if got is None:
        got = mask_locator(obs[0], obs[1], "orange cup", CUP_POINT_PROMPTS,
                           ("orange cup", "cup"), tag + ":mask", CUP_MAX_DIM_M,
                           MIN_CUP_POINTS, above_z=support_z, self_m=0.06)
    if got is None:
        log("%s: the cup is not segmentable from this view" % tag)
        return None
    if ref is not None:
        moved = float(np.linalg.norm(got["centre"][:2] - ref["centre"][:2]))
        if moved > float(max_move):
            log("%s: fresh cup centre is %.3f m from the reference (> %.2f m); "
                "keeping the reference" % (tag, moved, float(max_move)))
            return None
        log("%s: fresh cup accepted at %.3f m from the reference" % (tag, moved))
    return got


def refresh_cab(ref, tag, support_z):
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        return None
    got = locate(CABINET_PROMPTS, tag, CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                 above_z=support_z, self_m=0.06)
    if got is None:
        got = mask_locator(obs[0], obs[1], "open cabinet", CAB_POINT_PROMPTS,
                           ("open cabinet", "cabinet"), tag + ":mask",
                           CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                           above_z=support_z, self_m=0.06)
    if got is None:
        return None
    if ref is not None and not same_surface(got, ref):
        log("%s: the fresh cabinet segmentation disagrees with the earlier model; "
            "keeping the earlier model" % tag)
        return None
    return got


# ---------------------------------------------------------------------------
# grasp ladder
# ---------------------------------------------------------------------------
def _run_ranked_v2(ranked, cup, tag, max_candidates):
    """Execute the ordered candidates; stop a view early on an execution-level fail."""
    if not ranked:
        return None, None, False, "no ranked candidate"
    for k, cand in enumerate(ranked[:int(max_candidates)]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        res = call("%s:grasp%d" % (tag, k), grasp_object, cand["pregrasp"],
                   (cand["g_pos"], cand["g_q"]), cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        code = str(res.get("failure_code")) if isinstance(res, dict) else ""
        phase = str(res.get("failure_phase")) if isinstance(res, dict) else ""
        log("%s attempt %d: idx %s z %.3f down %+.2f -> held=%s (%s) phase=%s code=%s"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]),
               float(cand["down"]), held, why, phase, code))
        if held:
            return res, cand, True, why
        if code in VIEW_FAILURE_CODES:
            log("%s: %s on attempt %d; ending this view to change the observation"
                % (tag, code, k + 1))
            break
    return None, None, False, "no verified hold"


def attempt_grasp_v2(cup, tag, params, max_candidates):
    """Sample one view, let the frozen candidate tool order the pairs, execute.

    -> (res, cand, held, why, rejected)
    """
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"],
                 float(params["pregrasp"]), int(params["top_k"]),
                 float(params["depth"]))
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    keep = _candidate_arrays(preg, gras) if preg and gras else []
    log("%s: sample_grasp_pose(pregrasp=%.2f, top_k=%d, depth=%+.2f) -> %d aligned pairs"
        % (tag, params["pregrasp"], params["top_k"], params["depth"], len(keep)))
    if not keep:
        return None, None, False, "no candidate pair", False

    branch, order = "error", []
    if USE_TOOL and TOOLS is not None:
        payload = _candidate_payload(keep, cup["pts"], cup["prompt"])
        context = None
        try:
            context = TOOLS.latest_observation()
        except Exception as exc:
            log("%s: no public context for the candidate decision (%r)" % (tag, exc))
            context = None
        if context is None:
            log("%s: no public observation context; candidate tool not called" % tag)
        else:
            try:
                with TOOLS.effect(context) as scope:
                    out = None
                    try:
                        out = scope.call(CANDIDATE_ALIAS, inputs=payload)
                    except Exception as exc:
                        log("%s: candidate tool raised %r" % (tag, exc))
                    branch, order = _candidate_branch(out, len(keep))
                    log("%s: candidate decision branch=%s order=%s"
                        % (tag, branch, order[:8]))
                    if branch == "normal":
                        ranked = [keep[pos] for pos in order]
                        res, cand, held, why = _run_ranked_v2(ranked, cup, tag,
                                                              max_candidates)
                        return res, cand, held, why, False
            except Exception as exc:
                log("%s: candidate effect block raised %r" % (tag, exc))
                branch = "error"

    if branch == "rejection":
        # The frozen contract forbids executing a candidate from a rejected view;
        # the caller re-observes and re-samples instead of counting an attempt.
        return None, None, False, "candidate rejection: re-observe and re-sample", True
    if branch == "unusable":
        return None, None, False, "candidate output unusable: no candidate executed", False
    if branch == "error":
        ranked = rank_grasps(preg, gras, cup["pts"])
        if not ranked:
            res, cand, held, why = _fallback_attempt(
                cup, tag, "candidate branch=%s" % branch)
            return res, cand, held, why, False
        log("%s: candidate-tool error fallback to the observed ranking (%d rows)"
            % (tag, len(ranked)))
    else:
        ranked = rank_grasps(preg, gras, cup["pts"])
        if not ranked:
            return None, None, False, "no ranked candidate", False
    res, cand, held, why = _run_ranked_v2(ranked, cup, tag, max_candidates)
    return res, cand, held, why, False


def grasp_phase(cup, support_z, tag):
    """Bounded grasp ladder that changes observation/standoff between views.

    -> (held, cup_model, candidate, why)
    """
    if cup is None:
        return False, None, None, "no cup model"
    if MODE == "reseat_first":
        call(tag + ":retract0", goto_home_joint_position, 0)
        seat_lift(LIFT_SEAT_M)
        fresh = refresh_cup(cup, tag + ":reseat", support_z)
        if fresh is not None:
            cup = fresh
            log("%s: cup observation refreshed after the pre-grasp lift re-seat" % tag)
    for vi in range(GRASP_VIEW_LIMIT):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            log("%s: grasp ladder stopped at view %d (halt=%s elapsed=%.1f)"
                % (tag, vi, HALT[0], elapsed()))
            break
        params = GRASP_VIEWS[vi]
        if vi > 0:
            call("%s:retract%d" % (tag, vi), goto_home_joint_position, 0)
            if MODE == "two_stage" and vi == 1:
                seat_lift(LIFT_SEAT_M)
            if vi >= 2:
                moved = call("%s:nudge%d" % (tag, vi), navigate_relative,
                             forward_m=-0.05, lateral_m=0.05)
                if isinstance(moved, dict):
                    log("%s: view-change nudge success=%s failure=%s"
                        % (tag, moved.get("success"), moved.get("failure_code")))
            fresh = refresh_cup(cup, "%s:view%d" % (tag, vi), support_z)
            if fresh is not None:
                cup = fresh
            else:
                log("%s: view %d keeps the earlier cup model" % (tag, vi))
        res, cand, held, why, rejected = attempt_grasp_v2(
            cup, "%s:v%d" % (tag, vi), params, GRASP_CANDIDATES_PER_VIEW)
        log("%s: view %d held=%s (%s)" % (tag, vi, held, why))
        if held:
            return True, cup, cand, why
        if rejected:
            continue
    return False, cup, None, "no verified hold after the bounded grasp ladder"


def cup_model(cup, cand, fallback_offset=0.055, fallback_h=0.090):
    pts = finite_points(cup["pts"]) if cup is not None else None
    if pts is None:
        return None, float(fallback_h), float(fallback_offset)
    z_bottom = float(np.percentile(pts[:, 2], 5.0))
    z_top = float(np.percentile(pts[:, 2], 98.0))
    h = float(np.clip(z_top - z_bottom, 0.02, 0.20))
    off = float(fallback_offset)
    if cand is not None:
        off = float(np.clip(float(cand["g_pos"][2]) - z_bottom, 0.0, 0.20))
    log("cup model: bottom %.3f top %.3f height %.3f, grip offset %.3f"
        % (z_bottom, z_top, h, off))
    return pts, h, off


# ---------------------------------------------------------------------------
# placement: geometry plan, payload-aware alignment, strict release
# ---------------------------------------------------------------------------
def plan_heights(geom, grip_offset, cup_h, deep=0.05):
    lip = geom["op_lo"] if geom["op_lo"] is not None else geom["floor_z"]
    if lip is None:
        lip = float(geom["z_lo"]) + 0.05
    floor = geom["floor_z"]
    if floor is None or floor < lip - 0.06:
        floor = lip
    top = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    depth = max(0.02, float(geom["depth"]))
    half_w = 0.5 * max(0.0, float(geom["l_open_hi"]) - float(geom["l_open_lo"]))
    rest = max(float(lip), float(floor)) + 0.006
    clear = float(np.clip(float(top) - rest - float(cup_h) - 0.020, 0.006, 0.030))
    inset = float(min(max(0.5 * depth, 0.055) + float(deep),
                      0.55 * depth + 0.020, 0.14))
    return {"f_front": float(geom["f_front"]), "l_c": float(geom["l_c"]),
            "lip": float(lip), "floor": float(floor), "top": float(top),
            "depth": depth, "half_w": half_w, "rest": rest,
            "z_cross": rest + clear + float(grip_offset),
            "z_rest": rest + float(grip_offset), "inset": inset}


def payload_aware_align(geom_pts, tag, gap=0.11, max_steps=4):
    """Base translation toward the opening; PAYLOAD_CONTACT_LOST stops it at once."""
    moved_total = 0.0
    for step in range(int(max_steps)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return "timeout"
        geom = cabinet_geometry(geom_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return "no_geometry"
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        dest_f = geom["f_front"] - float(gap)
        resid_f = dest_f - f_tcp
        resid_l = float(geom["l_c"]) - l_tcp
        log("%s %d: held (%.3f, %+.3f) -> dest (%.3f, %+.3f), residual %.3f m"
            % (tag, step + 1, f_tcp, l_tcp, dest_f, float(geom["l_c"]),
               math.hypot(resid_f, resid_l)))
        if abs(resid_f) <= 0.030 and abs(resid_l) <= 0.030:
            return "ok"
        fwd = float(np.clip(resid_f, -0.18, 0.18))
        lat = float(np.clip(resid_l, -0.20, 0.20))
        if step:
            fwd *= 0.6
            lat *= 0.6
        if f_tcp + fwd > geom["f_front"] - 0.06:
            fwd = max(-0.18, geom["f_front"] - 0.06 - f_tcp)
        if abs(fwd) < 1e-3 and abs(lat) < 1e-3:
            return "ok"
        before, _b = base_pose()
        res = call("%s%d" % (tag, step + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("%s %d: success=%s failure=%s alternative=%s"
                % (tag, step + 1, res.get("success"), res.get("failure_code"),
                   res.get("alternative_candidate_reached")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("%s: payload contact lost; base motion stops here" % tag)
                return "payload_lost"
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        moved_total += gain
        if gain < 0.006:
            log("%s: the base did not translate (asked forward %.3f lateral %.3f)"
                % (tag, fwd, lat))
            return "stuck"
        if moved_total > 0.90:
            return "budget"
    return "max_steps"


def release_gate(geom, plan, f_here, l_here, bottom):
    inside_f = f_here >= geom["f_front"] + 0.005
    tol_l = max(0.025, plan["half_w"] - 0.020)
    inside_l = abs(l_here - geom["l_c"]) <= tol_l
    low_ok = bottom >= max(plan["floor"], plan["lip"]) - 0.035
    high_ok = bottom <= plan["top"] + 0.030
    ok = bool(inside_f and inside_l and low_ok and high_ok)
    log("release gate: forward %.3f (face %.3f +0.005) lateral %+.3f "
        "(centre %+.3f tol %.3f) bottom %.3f (rest %.3f top %.3f) -> %s"
        % (f_here, geom["f_front"], l_here, geom["l_c"], tol_l, bottom,
           plan["rest"], plan["top"], ok))
    return ok


def insert_and_release(geom_pts, cup, grip_offset, cup_h, tag,
                       prefer_arm=False, allow_base=True, deep=0.05):
    """Align, insert horizontally, descend, gate the release, verify.

    -> dict(released, verified, payload_lost, reason)
    """
    out = {"released": False, "verified": None, "payload_lost": False, "reason": ""}
    geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if geom is None or base is None or q is None:
        out["reason"] = "no geometry/base/orientation"
        return out
    plan = plan_heights(geom, grip_offset, cup_h, deep)
    log("%s plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f cross bottom "
        "%.3f rest %.3f inset %.3f half-width %.3f"
        % (tag, plan["lip"], plan["floor"], plan["top"], cup_h, grip_offset,
           plan["z_cross"] - grip_offset, plan["rest"], plan["inset"],
           plan["half_w"]))

    def preinsert_point():
        cur_geom = cabinet_geometry(geom_pts)
        cur_base, cur_yaw = base_pose()
        if cur_geom is None or cur_base is None:
            return None
        cur_plan = plan_heights(cur_geom, grip_offset, cup_h, deep)
        xy = from_base(cur_base, cur_yaw, cur_geom["f_front"] - 0.09,
                       cur_geom["l_c"])
        return (np.array([xy[0], xy[1], cur_plan["z_cross"]], dtype=float),
                cur_geom)

    reached = False
    if prefer_arm:
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point"
            return out
        reached = carry_to(pre[0], q, tag + "-pre", hop=0.15, max_hops=4)
        if not reached:
            log("%s: the pre-insert point was not reached with the base fixed" % tag)
    if not reached:
        if not allow_base:
            out["reason"] = "pre-insert unreachable with the base fixed"
            return out
        status = payload_aware_align(geom_pts, tag + "-align", gap=0.11, max_steps=4)
        log("%s: base alignment status=%s" % (tag, status))
        if status == "payload_lost":
            out["payload_lost"] = True
            out["reason"] = "PAYLOAD_CONTACT_LOST while aligning"
            return out
        if status != "ok":
            # a non-converged alignment is not a refusal: keep the incumbent's
            # behaviour of attempting the insertion from the measured pose and
            # let the release gate decide with measured values.
            log("%s: base alignment did not converge (%s); attempting the "
                "insertion from the measured pose" % (tag, status))
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point after alignment"
            return out
        if not carry_to(pre[0], q, tag + "-pre2", hop=0.15, max_hops=4):
            out["reason"] = "pre-insert unreachable after alignment"
            return out
    geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    if geom is None or base is None:
        out["reason"] = "no geometry after alignment"
        return out
    plan = plan_heights(geom, grip_offset, cup_h, deep)

    # ---- horizontal insertion, judged by measured advance ------------------
    for j, f_goal in enumerate((geom["f_front"] + 0.03,
                                geom["f_front"] + plan["inset"])):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _h = tcp_now(0)
        if here is None:
            break
        f_now, _l_now = base_frame_xy(here, base, yaw)
        expect = float(f_goal - f_now)
        if expect <= 0.008:
            continue
        xy = from_base(base, yaw, f_goal, geom["l_c"])
        goal = np.array([xy[0], xy[1], plan["z_cross"]], dtype=float)
        ok = tcp_move(goal, orientation_now(q), "%s-insert%d" % (tag, j + 1),
                      expected_m=expect)
        if not ok:
            log("%s: insert%d was refused at %.3f m; one retry at the same aim"
                % (tag, j + 1, expect))
            ok = tcp_move(goal, orientation_now(q),
                          "%s-insert%dr" % (tag, j + 1), expected_m=expect)
        here2, _h2 = tcp_now(0)
        if here2 is None:
            break
        f_after, _l2 = base_frame_xy(here2, base, yaw)
        adv = float(f_after - f_now)
        log("%s: insert%d measured advance %.3f m (expected %.3f), tool_accept=%s"
            % (tag, j + 1, adv, expect, ok))
        if adv < max(0.008, 0.5 * expect):
            log("%s: insert%d made no accepted forward progress; the release gate "
                "will decide with the measured pose" % (tag, j + 1))

    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable before the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    if f_here < geom["f_front"] - 0.005:
        out["reason"] = ("the cup never reached the observed opening face "
                         "(forward %.3f < face %.3f -0.005)"
                         % (f_here, geom["f_front"]))
        log("%s: %s; keeping hold" % (tag, out["reason"]))
        return out

    lowered = lower_to(plan["z_rest"], orientation_now(q), tag + "-lower")
    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable after the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom = float(here[2]) - float(grip_offset)
    log("%s: descent accepted=%s, measured forward %.3f lateral %+.3f cup bottom %.3f"
        % (tag, lowered, f_here, l_here, bottom))
    gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        push_xy = from_base(base, yaw, max(f_here, geom["f_front"] + 0.035),
                            geom["l_c"])
        tcp_move(np.array([push_xy[0], push_xy[1], here[2]]), orientation_now(q),
                 tag + "-press", expected_m=0.03)
        here, _h = tcp_now(0)
        if here is not None:
            f_here, l_here = base_frame_xy(here, base, yaw)
            bottom = float(here[2]) - float(grip_offset)
        gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        out["reason"] = "release gate refused; holding the cup"
        log("%s: %s" % (tag, out["reason"]))
        return out

    call(tag + "-release", open_gripper, 0)
    out["released"] = True
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 tag + "-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 tag + "-withdraw", expected_m=0.13)
    return out


def verify_place_bounded(cab_pts):
    """One bounded post-release check: inside / outside / unverified."""
    obs = call("verify:observe", get_env_observation)
    rgb = depth = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2:
        rgb, depth = obs[0], obs[1]
    got = locate(CUP_PROMPTS, "verify:cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 self_m=0.06)
    if got is None and rgb is not None:
        got = mask_locator(rgb, depth, "orange cup", CUP_POINT_PROMPTS,
                           ("orange cup", "cup"), "verify:cup-mask",
                           CUP_MAX_DIM_M, MIN_CUP_POINTS, self_m=0.06)
    if got is None:
        log("VERIFY: unverified - the cup is not segmentable from the final view")
        return "unverified"
    base, yaw = base_pose()
    if base is None:
        log("VERIFY: unverified - base pose unreadable")
        return "unverified"
    f_c, l_c2 = base_frame_xy(got["centre"], base, yaw)
    geom = cabinet_geometry(cab_pts) if cab_pts is not None else None
    if geom is None:
        log("VERIFY: unverified - cup at base-frame forward %.3f lateral %+.3f, "
            "no cabinet model" % (f_c, l_c2))
        return "unverified"
    inside = bool(f_c > geom["f_front"] + 0.010
                  and abs(l_c2 - geom["l_c"]) < 0.16
                  and (geom["z_lo"] - 0.03) < float(got["centre"][2]) < (geom["z_hi"] + 0.03))
    log("VERIFY: cup centre at base-frame forward %.3f lateral %+.3f z %.3f; "
        "cabinet face %.3f centre %+.3f -> %s"
        % (f_c, l_c2, float(got["centre"][2]), geom["f_front"], geom["l_c"],
           "inside" if inside else "outside"))
    return "inside" if inside else "outside"


# ---------------------------------------------------------------------------
# PAYLOAD_CONTACT_LOST recovery
# ---------------------------------------------------------------------------
def payload_recovery(cup, support_z, tag):
    """After payload contact loss: measure, then re-grasp from a fresh observation.

    -> (held, cup_model, candidate, why)
    """
    call(tag + ":save", save_current_observation, "payload_lost")
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    here, _q = tcp_now(0)
    fresh = refresh_cup(cup, tag + ":cup", support_z, max_move=1.20)
    dist_tcp = None
    if fresh is not None and here is not None:
        dist_tcp = float(np.linalg.norm(fresh["centre"] - here))
    log("%s: in_hand=%s fresh_cup=%s distance_to_tcp=%s"
        % (tag, in_hand, fresh is not None,
           "n/a" if dist_tcp is None else "%.3f" % dist_tcp))
    if fresh is None:
        if in_hand is True:
            return True, cup, None, "tool reports a hold and the cup is not separately visible"
        return False, cup, None, "no public cup evidence after payload loss"
    if dist_tcp is not None and dist_tcp < 0.10 and in_hand is not False:
        return True, cup, None, "cup still at the gripper (contact loss not reproduced)"
    call(tag + ":retract", goto_home_joint_position, 0)
    seat_lift(0.35)
    target = refresh_cup(fresh, tag + ":regrasp-view", support_z, max_move=0.60)
    if target is None:
        target = fresh
    held, cup2, cand, why = grasp_phase(target, support_z, tag + ":regrasp")
    log("%s: re-grasp held=%s (%s)" % (tag, held, why))
    return held, cup2, cand, why


# ---------------------------------------------------------------------------
# empty-handed base pre-alignment (MODE == "pre_align")
# ---------------------------------------------------------------------------
def prealign_to_cabinet(cab, cup, support_z, tag, max_steps=3):
    """Move the base (empty-handed) so the opening faces the arm, keeping the cup
    inside the arm workspace; re-localize both afterwards."""
    for step in range(int(max_steps)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        geom = cabinet_geometry(cab["pts"])
        base, yaw = base_pose()
        if geom is None or base is None:
            return cab, cup
        resid_f = float(geom["f_front"]) - 0.32
        resid_l = float(geom["l_c"])
        if abs(resid_f) <= 0.040 and abs(resid_l) <= 0.040:
            log("%s %d: already aligned (residual forward %+.3f lateral %+.3f)"
                % (tag, step + 1, resid_f, resid_l))
            return cab, cup
        fwd = float(np.clip(resid_f, -0.15, 0.15))
        lat = float(np.clip(resid_l, -0.15, 0.15))
        if cup is not None:
            cup_f, cup_l = base_frame_xy(cup["centre"], base, yaw)
            # after the move the cup sits at (cup_f - fwd, cup_l - lat)
            fwd = float(np.clip(fwd, -0.15, max(0.0, cup_f - 0.18)))
            lat = float(np.clip(lat, cup_l - 0.35, cup_l + 0.35))
        if abs(fwd) < 0.015 and abs(lat) < 0.015:
            log("%s %d: the workspace guard allows no further move" % (tag, step + 1))
            return cab, cup
        res = call("%s%d" % (tag, step + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("%s %d: success=%s failure=%s" %
                (tag, step + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                return cab, cup
            if res.get("success") is False and not res.get("movement_performed", False):
                return cab, cup
        fresh_cup = refresh_cup(cup, tag + ":cup%d" % (step + 1), support_z,
                                max_move=1.0)
        if fresh_cup is not None:
            cup = fresh_cup
        fresh_cab = refresh_cab(cab, tag + ":cab%d" % (step + 1), support_z)
        if fresh_cab is not None:
            cab = fresh_cab
    return cab, cup


# ---------------------------------------------------------------------------
# main policy
# ---------------------------------------------------------------------------
def _run():
    """One complete attempt for the supplied task instance."""
    global RESULT, T_GRASP_END_S, T0, JOINT_GUARD, HALT

    log("=== observe (mode=%s, candidate_tool=%s) ===" % (MODE, USE_TOOL))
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
        cup0 = mask_locator(rgb, depth, "orange cup", CUP_POINT_PROMPTS,
                            ("orange cup", "cup"), "cup-mask", CUP_MAX_DIM_M,
                            MIN_CUP_POINTS, above_z=support_z)
    cab0 = locate(CABINET_PROMPTS, "cabinet", CABINET_MAX_DIM_M,
                  MIN_CABINET_POINTS, above_z=support_z)
    if cab0 is None:
        cab0 = mask_locator(rgb, depth, "open cabinet", CAB_POINT_PROMPTS,
                            ("open cabinet", "cabinet"), "cabinet-mask",
                            CABINET_MAX_DIM_M, MIN_CABINET_POINTS,
                            above_z=support_z)
    log("localized at start: cup=%s cabinet=%s support=%s"
        % (cup0 is not None, cab0 is not None, support is not None))

    # ---- dock beside the cup ------------------------------------------------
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
        log("cabinet: the docked segmentation disagrees with the start model; "
            "keeping the start model")
        cab = cab0
    elif cab is None:
        cab = cab0

    # ---- optional empty-handed pre-alignment to the opening -----------------
    if MODE == "pre_align" and cab is not None and not HALT[0]:
        log("=== pre-align (empty-handed) ===")
        try:
            cab, cup = prealign_to_cabinet(cab, cup, support_z, "pre-align")
            log("pre-align: cup=%s cabinet=%s" % (cup is not None, cab is not None))
        except Exception as exc:
            log("pre-align raised: %r" % (exc,))

    # ---- grasp --------------------------------------------------------------
    log("=== grasp ===")
    moving = False
    cand = None
    if cup is not None:
        try:
            moving, cup, cand, why = grasp_phase(cup, support_z, "grasp")
            log("grasp result: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
        except Exception as exc:
            log("grasp phase raised: %r" % (exc,))
    else:
        log("grasp: no localized cup")

    cup_pts, cup_h, grip_offset = cup_model(cup, cand)
    if moving:
        call("save:grasped", save_current_observation, "grasped")

    # ---- place --------------------------------------------------------------
    log("=== place ===")
    released = False
    verified = None
    if moving and cab is None and not terminated():
        cab = refresh_cab(None, "cabinet:late", support_z)
    if moving and cab is not None:
        try:
            out = insert_and_release(cab["pts"], cup, grip_offset, cup_h, "place",
                                     prefer_arm=(MODE == "arm_first"), allow_base=True)
            released = bool(out["released"])
            log("place: released=%s reason=%s" % (released, out["reason"]))
            if out["payload_lost"] and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                log("=== payload recovery ===")
                held2, cup2, cand2, why2 = payload_recovery(cup, support_z, "payload")
                if held2 and cup2 is not None:
                    cup = cup2
                    moving = True
                    cup_pts, cup_h, grip_offset = cup_model(cup, cand2)
                    out2 = insert_and_release(cab["pts"], cup, grip_offset, cup_h,
                                              "payload-place", prefer_arm=True,
                                              allow_base=False)
                    released = released or bool(out2["released"])
                    log("payload-place: released=%s reason=%s"
                        % (out2["released"], out2["reason"]))
                    if out2["payload_lost"]:
                        log("payload-place: contact lost again; no further base motion")
                else:
                    moving = False
                    log("payload recovery: no re-grasp (%s)" % why2)
        except Exception as exc:
            log("place phase raised: %r" % (exc,))
    elif moving:
        log("place: no localized cabinet, keeping the cup in hand")
    else:
        log("place: nothing held, no placement attempted")

    # ---- bounded verification ----------------------------------------------
    log("=== verify ===")
    if released:
        call("save:placed", save_current_observation, "placed")
        try:
            verified = verify_place_bounded(cab["pts"] if cab is not None else None)
        except Exception as exc:
            log("verification raised: %r" % (exc,))
            verified = "unverified"
        log("VERIFY RESULT: %s" % verified)
    log("place finished: released=%s verified=%s at %.1f s"
        % (released, verified, elapsed()))

    if terminated():
        log("episode terminated during the policy (tool context expired)")

    RESULT = bool(released and verified != "outside")
    log("RESULT %s (mode=%s released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
        % (RESULT, MODE, released, verified, moving, docked, elapsed()))

    # ---- bounded recovery (only while the episode is alive) -----------------
    if not terminated() and elapsed() < T_RECOVERY_PLACE_LATEST_S:
        log("=== recovery ===")
        JOINT_GUARD[0] = 1.25
        try:
            if moving:
                in_hand_now = call("recovery:in-hand", check_object_in_hand, 0)
                if in_hand_now is False:
                    log("recovery: the gripper is empty (previous release); "
                        "the cup is treated as free")
                    moving = False
            if (not moving) and elapsed() < T_RECOVERY_GRASP_LATEST_S:
                T_GRASP_END_S = max(T_GRASP_END_S, 190.0)
                call("recovery:retract", goto_home_joint_position, 0)
                seat_lift(0.35)
                fresh = refresh_cup(cup, "recovery:cup", support_z, max_move=0.60)
                if fresh is None:
                    log("recovery grasp: the cup is not segmentable from this view")
                else:
                    moving, cup, cand, why = grasp_phase(fresh, support_z,
                                                         "recovery-grasp")
                    log("recovery grasp: held=%s (%s) at %.1f s"
                        % (moving, why, elapsed()))
                    if moving:
                        cup_pts, cup_h, grip_offset = cup_model(cup, cand)
                        call("save:recovery-grasped", save_current_observation,
                             "recovery_grasped")
            if moving and cab is not None and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                lift_headroom(0.10)
                small_base_align(cab["pts"], gap=0.10, max_steps=4)
                if not (HALT[0] or elapsed() > T_RECOVERY_END_S):
                    out3 = insert_and_release(cab["pts"], cup, grip_offset, cup_h,
                                              "recovery-place", prefer_arm=True,
                                              allow_base=False)
                    log("recovery place: released=%s reason=%s"
                        % (out3["released"], out3["reason"]))
                    if out3["released"]:
                        released = True
                        verified = verify_place_bounded(cab["pts"])
                        log("recovery place: verified=%s" % verified)
            if moving and cab is not None and not released and not terminated() \
                    and elapsed() < T_RECOVERY_DROP_LATEST_S:
                lift_headroom(0.05)
                small_base_align(cab["pts"], gap=0.08, max_steps=2)
                if recovery_drop(cab["pts"], grip_offset):
                    verified = verify_place_bounded(cab["pts"])
                    log("recovery drop: verified=%s" % verified)
        except Exception as exc:
            log("recovery raised: %r" % (exc,))

        if terminated():
            log("episode terminated during the recovery")
        RESULT = RESULT or bool(released and verified != "outside")
        log("RESULT-2 %s (mode=%s released=%s verified=%s held=%s docked=%s elapsed=%.1fs)"
            % (RESULT, MODE, released, verified, moving, docked, elapsed()))


def run_task(public, tools):
    """Bind the live public API and the generated-tool runtime, then run once."""
    global PUBLIC, TOOLS, T0, HALT, RESULT, JOINT_GUARD, T_GRASP_END_S
    PUBLIC = public
    TOOLS = tools
    T0 = time.time()
    HALT[0] = False
    RESULT = False
    JOINT_GUARD[0] = 1.0
    T_GRASP_END_S = 175.0
    try:
        _run()
    except Exception as exc:
        log("policy raised: %r" % (exc,))
    return bool(RESULT)



# ===========================================================================
# A4 round-4 integration (appended after the A4 layer above).
#
# Earlier definitions stay in force; only the module-level names re-bound here
# change, and they are resolved at call time from _run, so the inherited control
# flow is preserved while three recorded development failure modes are answered
# with a *different* action instead of a repeated one:
#
#   1. a mask-derived cup pose that is not the cup (it floats above the counter
#      and disagrees with the prior cup model) may no longer replace that model,
#      so grasps are no longer sampled at a distractor blob;
#   2. an arm step that the shared-lift trajectory refuses is retried with joint4
#      locked before it is reported as blocked;
#   3. a blocked horizontal insertion is re-planned (crossing height) and then
#      answered with the measured forward shortfall handed to the base, because
#      the arm planner ignores external scene obstacles while the base planner
#      does not;
#   4. after a re-grasp the hold is confirmed from two independent public signals
#      (retention bookkeeping plus one label probe) before the cup is driven.
#
# The strategy flags at the end of this block are the per-program knobs; each
# submitted program differs in exactly the flag(s) named in its description.
# ===========================================================================
CUP_MAX_ABOVE_SUPPORT_M = 0.16
MASK_AGREE_XY_M = 0.10
MASK_AGREE_DZ_M = 0.05
CROSSING_OFFSETS_M = (0.0, 0.020, -0.025)
INSERT_ATTEMPT_LIMIT = 3
BASE_STEP_MAX_M = 0.12

# per-program strategy flags (overridden at the end of this block)
RESEAT_BEFORE_FIRST_VIEW = True
RESEAT_AT_VIEW_ONE = True
ARM_FIRST_TRANSPORT = False


def cup_height_ok(cand, support_z, tag="cup"):
    """A cup surface centroid must sit just above its own support plane.

    Mask-derived candidates carry no semantic identity, so a blob that floats a
    hand's width above the counter cannot be the cup even when the mask is large.
    """
    if cand is None:
        return False
    if support_z is None:
        return True
    dz = float(cand["centre"][2]) - float(support_z)
    if dz < 0.005 or dz > CUP_MAX_ABOVE_SUPPORT_M:
        log("%s: cup candidate centre is %.3f m above the support plane "
            "(allowed 0.005..%.2f m); rejected"
            % (tag, dz, CUP_MAX_ABOVE_SUPPORT_M))
        return False
    return True


_mask_locator_inherited = mask_locator


def mask_locator(rgb, depth, label, point_prompts, text_prompts, tag,
                 max_dim=None, min_pts=20, above_z=None, self_m=SELF_REJECT_M):
    """Inherited mask fallback plus the support-height gate for cup candidates."""
    got = _mask_locator_inherited(rgb, depth, label, point_prompts, text_prompts,
                                  tag, max_dim, min_pts, above_z, self_m)
    if got is not None and str(label) == "orange cup" and above_z is not None:
        if not cup_height_ok(got, above_z, tag):
            return None
    return got


_tcp_move_inherited = tcp_move


def tcp_move(goal, quat, label, expected_m=None):
    """Inherited Cartesian step plus a joint4-locked retry when it did not move.

    A step that the arm cannot make while coordinating the shared lift is retried
    with joint4 fixed (move_hand(allow_lift=False)) before it is reported as
    blocked.  The measured TCP advance still decides, never the tool boolean.
    """
    before, _bq = tcp_now(0)
    ok = _tcp_move_inherited(goal, quat, label, expected_m)
    if ok or HALT[0] or elapsed() > T_CARRY_END_S:
        return bool(ok)
    goal_v = np.asarray(goal, dtype=float).reshape(3)
    q = orientation_now(quat)
    if q is None:
        log("%s: no readable orientation for the locked-lift retry" % label)
        return False
    if before is None:
        return False
    tool = call(label + "-cart-lock", move_hand, (goal_v, q), 0, False)
    after, _aq = tcp_now(0)
    ok2 = step_ok(before, after, goal_v, expected_m)
    adv = 0.0 if after is None else float(np.linalg.norm(after - before))
    log("%s: cart-lock (joint4 fixed) tool=%s total_advance=%.3f accept=%s"
        % (label, tool, adv, ok2))
    return bool(ok2)


def refresh_cup(ref, tag, support_z, max_move=0.30):
    """Re-observe the cup; a mask-only pose must agree with the prior model.

    A label detection may move up to `max_move` from the reference.  A
    mask-derived candidate has no semantic identity, so it must additionally
    agree with the prior cup model in horizontal offset and height; otherwise the
    earlier model is kept (and the caller's view/standoff ladder changes instead
    of grasping a blob that is not the cup).
    """
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        log("%s: no observation for the cup refresh" % tag)
        return None
    got = locate(CUP_PROMPTS, tag, CUP_MAX_DIM_M, MIN_CUP_POINTS,
                 above_z=support_z, self_m=0.06)
    from_mask = False
    if got is None:
        got = _mask_locator_inherited(obs[0], obs[1], "orange cup",
                                      CUP_POINT_PROMPTS, ("orange cup", "cup"),
                                      tag + ":mask", CUP_MAX_DIM_M,
                                      MIN_CUP_POINTS, above_z=support_z,
                                      self_m=0.06)
        from_mask = True
    if got is None:
        log("%s: the cup is not segmentable from this view" % tag)
        return None
    if not cup_height_ok(got, support_z, tag):
        return None
    if ref is None:
        return got
    moved = float(np.linalg.norm(got["centre"][:2] - ref["centre"][:2]))
    dz = abs(float(got["centre"][2]) - float(ref["centre"][2]))
    if from_mask:
        if moved > MASK_AGREE_XY_M or dz > MASK_AGREE_DZ_M:
            log("%s: mask-only cup candidate is %.3f m across and %.3f m in z "
                "from the prior cup model (> %.2f / %.2f m); keeping the prior "
                "model" % (tag, moved, dz, MASK_AGREE_XY_M, MASK_AGREE_DZ_M))
            return None
        log("%s: mask-only cup candidate agrees with the prior model "
            "(%.3f m across, %.3f m in z)" % (tag, moved, dz))
        return got
    if moved > float(max_move):
        log("%s: fresh cup centre is %.3f m from the reference (> %.2f m); "
            "keeping the reference" % (tag, moved, float(max_move)))
        return None
    log("%s: fresh cup accepted at %.3f m from the reference" % (tag, moved))
    return got


def attempt_grasp_ranked(cup, tag, params, max_candidates):
    """Control consumer path: identical sampling chain, observed ranking only.

    Used when the candidate decision is deliberately not requested, so the same
    action chain runs with the inherited depth/lateral ranking instead.  Nothing
    is reported as an error and no rejection is invented.

    -> (res, cand, held, why, rejected)
    """
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"],
                 float(params["pregrasp"]), int(params["top_k"]),
                 float(params["depth"]))
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    keep = _candidate_arrays(preg, gras) if preg and gras else []
    log("%s: sample_grasp_pose(pregrasp=%.2f, top_k=%d, depth=%+.2f) -> %d aligned "
        "pairs (candidate decision not requested)"
        % (tag, params["pregrasp"], params["top_k"], params["depth"], len(keep)))
    if not keep:
        return None, None, False, "no candidate pair", False
    ranked = rank_grasps(preg, gras, cup["pts"])
    if not ranked:
        res, cand, held, why = _fallback_attempt(
            cup, tag, "no observed ranking from this view")
        return res, cand, held, why, False
    log("%s: observed ranking over %d rows" % (tag, len(ranked)))
    res, cand, held, why = _run_ranked_v2(ranked, cup, tag, max_candidates)
    return res, cand, held, why, False


def grasp_phase(cup, support_z, tag):
    """Bounded grasp ladder; the lift-seat timing is an explicit flag rather than
    a MODE string test, so strategy variants stay single-factor.

    -> (held, cup_model, candidate, why)
    """
    if cup is None:
        return False, None, None, "no cup model"
    if RESEAT_BEFORE_FIRST_VIEW:
        call(tag + ":retract0", goto_home_joint_position, 0)
        seat_lift(LIFT_SEAT_M)
        fresh = refresh_cup(cup, tag + ":reseat", support_z)
        if fresh is not None:
            cup = fresh
            log("%s: cup observation refreshed after the pre-grasp lift re-seat" % tag)
    for vi in range(GRASP_VIEW_LIMIT):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            log("%s: grasp ladder stopped at view %d (halt=%s elapsed=%.1f)"
                % (tag, vi, HALT[0], elapsed()))
            break
        params = GRASP_VIEWS[vi]
        if vi > 0:
            call("%s:retract%d" % (tag, vi), goto_home_joint_position, 0)
            if RESEAT_AT_VIEW_ONE and vi == 1:
                seat_lift(LIFT_SEAT_M)
            if vi >= 2:
                moved = call("%s:nudge%d" % (tag, vi), navigate_relative,
                             forward_m=-0.05, lateral_m=0.05)
                if isinstance(moved, dict):
                    log("%s: view-change nudge success=%s failure=%s"
                        % (tag, moved.get("success"), moved.get("failure_code")))
            fresh = refresh_cup(cup, "%s:view%d" % (tag, vi), support_z)
            if fresh is not None:
                cup = fresh
            else:
                log("%s: view %d keeps the earlier cup model" % (tag, vi))
        attempt = attempt_grasp_v2 if USE_TOOL else attempt_grasp_ranked
        res, cand, held, why, rejected = attempt(
            cup, "%s:v%d" % (tag, vi), params, GRASP_CANDIDATES_PER_VIEW)
        log("%s: view %d held=%s (%s)" % (tag, vi, held, why))
        if held:
            return True, cup, cand, why
        if rejected:
            continue
    return False, cup, None, "no verified hold after the bounded grasp ladder"


def base_advance(distance_m, label):
    """Advance the base forward by a bounded, measured distance.

    -> True (moved), False (refused or no movement), or "payload_lost".
    """
    d = float(np.clip(float(distance_m), 0.0, BASE_STEP_MAX_M))
    if d < 0.008:
        log("%s: the measured shortfall %.3f m is too small for a base step"
            % (label, d))
        return False
    before, _b = base_pose()
    res = call(label, navigate_relative, forward_m=d, lateral_m=0.0)
    if isinstance(res, dict):
        log("%s: success=%s failure=%s alternative=%s"
            % (label, res.get("success"), res.get("failure_code"),
               res.get("alternative_candidate_reached")))
        if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
            log("%s: payload contact lost; the base motion stops here" % label)
            return "payload_lost"
    after, _a = base_pose()
    gain = 0.0 if (before is None or after is None) else float(
        np.linalg.norm(after[:2] - before[:2]))
    log("%s: the base moved %.3f m forward (asked %.3f m)" % (label, gain, d))
    return gain >= 0.006


def insert_forward(geom_pts, grip_offset, cup_h, deep, quat, tag, allow_base=True):
    """Drive the held cup through the observed front opening.

    Each step re-derives the opening from the current base pose, so a base step
    inside the loop never leaves stale base-frame coordinates behind.  A refused
    insertion is answered with a re-planned crossing height and then with the
    measured forward shortfall handed to the base.

    -> dict(ok, payload_lost, reason, forward, lateral, geom, plan)
    """
    state = {"ok": False, "payload_lost": False, "reason": "",
             "forward": None, "lateral": None, "geom": None, "plan": None}
    for attempt in range(INSERT_ATTEMPT_LIMIT):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            state["reason"] = "carry deadline during the insertion"
            break
        geom = cabinet_geometry(geom_pts)
        base, yaw = base_pose()
        here, _h = tcp_now(0)
        if geom is None or base is None or here is None:
            state["reason"] = "no geometry/base/TCP for the insertion"
            break
        plan = plan_heights(geom, grip_offset, cup_h, deep)
        state["geom"], state["plan"] = geom, plan
        f_here, l_here = base_frame_xy(here, base, yaw)
        state["forward"], state["lateral"] = f_here, l_here
        if f_here >= geom["f_front"] + plan["inset"] - 0.010:
            state["ok"] = True
            log("%s: already at the insertion depth (forward %.3f, face %.3f)"
                % (tag, f_here, geom["f_front"]))
            break
        f_goal = float(min(geom["f_front"] + plan["inset"],
                           max(geom["f_front"] + 0.030, f_here + 0.045)))
        expect = float(f_goal - f_here)
        if expect <= 0.008:
            state["ok"] = True
            break
        advanced = 0.0
        for k, dz in enumerate(CROSSING_OFFSETS_M):
            z_try = float(plan["z_cross"]) + float(dz)
            if z_try < plan["z_rest"] + 0.004 or z_try > plan["top"] - 0.010:
                log("%s: crossing height %.3f m is outside the observed opening; "
                    "skipped" % (tag, z_try))
                continue
            xy = from_base(base, yaw, f_goal, geom["l_c"])
            goal = np.array([xy[0], xy[1], z_try], dtype=float)
            ok = tcp_move(goal, orientation_now(quat),
                          "%s-fwd%d-z%d" % (tag, attempt + 1, k), expected_m=expect)
            now, _n = tcp_now(0)
            if now is None:
                break
            f_now, l_now = base_frame_xy(now, base, yaw)
            advanced = float(f_now - f_here)
            state["forward"], state["lateral"] = f_now, l_now
            log("%s: attempt %d crossing %+0.0f mm -> measured forward advance "
                "%.3f m (aim %.3f, expect %.3f, tool=%s)"
                % (tag, attempt + 1, float(dz) * 1000.0, advanced, f_goal,
                   expect, ok))
            if advanced >= max(0.008, 0.5 * expect):
                break
        if advanced >= max(0.008, 0.5 * expect):
            continue
        if not allow_base:
            state["reason"] = ("the arm came %.3f m short of the opening face and "
                               "the base is fixed for this attempt" % advanced)
            log("%s: %s; keeping hold" % (tag, state["reason"]))
            break
        shortfall = float(max(0.0, expect - max(0.0, advanced)))
        moved = base_advance(shortfall, "%s-base%d" % (tag, attempt + 1))
        if moved == "payload_lost":
            state["payload_lost"] = True
            state["reason"] = ("PAYLOAD_CONTACT_LOST while driving the base "
                               "toward the opening")
            return state
        if not moved:
            state["reason"] = ("the arm could not advance and the base could not "
                               "close the %.3f m shortfall" % shortfall)
            break
    if state["geom"] is not None and state["forward"] is not None:
        state["ok"] = bool(state["forward"] >= state["geom"]["f_front"] + 0.005)
    return state


def insert_and_release(geom_pts, cup, grip_offset, cup_h, tag,
                       prefer_arm=False, allow_base=True, deep=0.05):
    """Align, insert (with the blocked-insertion answer), descend, gate the
    release with measured values, then withdraw.

    -> dict(released, verified, payload_lost, reason)
    """
    out = {"released": False, "verified": None, "payload_lost": False, "reason": ""}
    geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    q = orientation_now(None)
    if geom is None or base is None or q is None:
        out["reason"] = "no geometry/base/orientation"
        return out
    plan = plan_heights(geom, grip_offset, cup_h, deep)
    log("%s plan: lip %.3f floor %.3f top %.3f cup_h %.3f grip %.3f cross bottom "
        "%.3f rest %.3f inset %.3f half-width %.3f"
        % (tag, plan["lip"], plan["floor"], plan["top"], cup_h, grip_offset,
           plan["z_cross"] - grip_offset, plan["rest"], plan["inset"],
           plan["half_w"]))
    # in the pre-alignment strategy the base was placed for the opening while
    # empty-handed, so the held transport is arm-first there as well
    arm_first = bool(prefer_arm) or bool(ARM_FIRST_TRANSPORT)

    def preinsert_point():
        cur_geom = cabinet_geometry(geom_pts)
        cur_base, cur_yaw = base_pose()
        if cur_geom is None or cur_base is None:
            return None
        cur_plan = plan_heights(cur_geom, grip_offset, cup_h, deep)
        xy = from_base(cur_base, cur_yaw, cur_geom["f_front"] - 0.09,
                       cur_geom["l_c"])
        return (np.array([xy[0], xy[1], cur_plan["z_cross"]], dtype=float),
                cur_geom)

    reached = False
    if arm_first:
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point"
            return out
        reached = carry_to(pre[0], q, tag + "-pre", hop=0.15, max_hops=4)
        if not reached:
            log("%s: the pre-insert point was not reached with the base fixed" % tag)
    if not reached:
        if not allow_base:
            out["reason"] = "pre-insert unreachable with the base fixed"
            return out
        status = payload_aware_align(geom_pts, tag + "-align", gap=0.11, max_steps=4)
        log("%s: base alignment status=%s" % (tag, status))
        if status == "payload_lost":
            out["payload_lost"] = True
            out["reason"] = "PAYLOAD_CONTACT_LOST while aligning"
            return out
        if status != "ok":
            # a non-converged alignment is not a refusal: attempt the insertion
            # from the measured pose and let the release gate decide on measured
            # values.
            log("%s: base alignment did not converge (%s); attempting the "
                "insertion from the measured pose" % (tag, status))
        pre = preinsert_point()
        if pre is None:
            out["reason"] = "no pre-insert point after alignment"
            return out
        if not carry_to(pre[0], q, tag + "-pre2", hop=0.15, max_hops=4):
            out["reason"] = "pre-insert unreachable after alignment"
            return out

    # ---- horizontal insertion, judged by measured advance ------------------
    ins = insert_forward(geom_pts, grip_offset, cup_h, deep, q, tag + "-ins",
                         allow_base=allow_base)
    if ins["payload_lost"]:
        out["payload_lost"] = True
        out["reason"] = ins["reason"]
        return out
    fresh_geom = cabinet_geometry(geom_pts)
    base, yaw = base_pose()
    if fresh_geom is not None:
        geom = fresh_geom
        plan = plan_heights(geom, grip_offset, cup_h, deep)
    elif ins["geom"] is not None:
        geom, plan = ins["geom"], ins["plan"]
    if geom is None or base is None:
        out["reason"] = "no geometry after the insertion"
        return out

    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable before the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    log("%s: insertion end at forward %.3f m (face %.3f m, aim %.3f m), "
        "lateral %+.3f" % (tag, f_here, geom["f_front"],
                           geom["f_front"] + plan["inset"], l_here))
    if f_here < geom["f_front"] - 0.005:
        out["reason"] = ("the cup never reached the observed opening face "
                         "(forward %.3f < face %.3f -0.005)"
                         % (f_here, geom["f_front"]))
        log("%s: %s; keeping hold" % (tag, out["reason"]))
        return out

    lowered = lower_to(plan["z_rest"], orientation_now(q), tag + "-lower")
    here, _h = tcp_now(0)
    if here is None:
        out["reason"] = "TCP unreadable after the descent; keeping hold"
        return out
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom = float(here[2]) - float(grip_offset)
    log("%s: descent accepted=%s, measured forward %.3f lateral %+.3f cup bottom %.3f"
        % (tag, lowered, f_here, l_here, bottom))
    gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        push_xy = from_base(base, yaw, max(f_here, geom["f_front"] + 0.035),
                            geom["l_c"])
        tcp_move(np.array([push_xy[0], push_xy[1], here[2]]), orientation_now(q),
                 tag + "-press", expected_m=0.03)
        here, _h = tcp_now(0)
        if here is not None:
            f_here, l_here = base_frame_xy(here, base, yaw)
            bottom = float(here[2]) - float(grip_offset)
        gate = release_gate(geom, plan, f_here, l_here, bottom)
    if not gate:
        out["reason"] = "release gate refused; holding the cup"
        log("%s: %s" % (tag, out["reason"]))
        return out

    call(tag + "-release", open_gripper, 0)
    out["released"] = True
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 tag + "-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 tag + "-withdraw", expected_m=0.13)
    return out


def confirm_hold(cup, support_z, tag):
    """Cross-check a re-grasp from two independent public signals.

    -> (bool, why)
    """
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    obs = call(tag + ":observe", get_env_observation)
    probe = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        probe = locate(CUP_PROMPTS, tag + ":probe", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                       self_m=0.02)
    tcp, _q = tcp_now(0)
    near_tcp = None
    if probe is not None and tcp is not None:
        near_tcp = float(np.linalg.norm(probe["centre"] - tcp))
    at_place = None
    if probe is not None and cup is not None:
        at_place = float(np.linalg.norm(probe["centre"][:2] - cup["centre"][:2]))
    log("%s: in_hand=%s probe=%s distance_to_tcp=%s distance_to_cup_model_xy=%s"
        % (tag, in_hand, probe is not None,
           "n/a" if near_tcp is None else "%.3f" % near_tcp,
           "n/a" if at_place is None else "%.3f" % at_place))
    if at_place is not None and at_place < 0.08:
        return False, ("the cup is still at its previous place (%.3f m from the "
                       "grasp model)" % at_place)
    if near_tcp is not None and near_tcp < 0.10:
        return True, "label probe at the gripper (%.3f m)" % near_tcp
    if in_hand is True:
        return True, "retention bookkeeping reports a hold"
    return False, "no confirmation of the re-grasp"


def payload_recovery(cup, support_z, tag):
    """After payload contact loss: measure, re-grasp from a fresh observation and
    confirm the new hold before anything is driven.

    -> (held, cup_model, candidate, why)
    """
    call(tag + ":save", save_current_observation, "payload_lost")
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    here, _q = tcp_now(0)
    fresh = refresh_cup(cup, tag + ":cup", support_z, max_move=1.20)
    dist_tcp = None
    if fresh is not None and here is not None:
        dist_tcp = float(np.linalg.norm(fresh["centre"] - here))
    log("%s: in_hand=%s fresh_cup=%s distance_to_tcp=%s"
        % (tag, in_hand, fresh is not None,
           "n/a" if dist_tcp is None else "%.3f" % dist_tcp))
    if fresh is None:
        if in_hand is True:
            return True, cup, None, "tool reports a hold and the cup is not separately visible"
        return False, cup, None, "no public cup evidence after payload loss"
    if dist_tcp is not None and dist_tcp < 0.10 and in_hand is not False:
        return True, cup, None, "cup still at the gripper (contact loss not reproduced)"
    call(tag + ":retract", goto_home_joint_position, 0)
    seat_lift(0.35)
    target = refresh_cup(fresh, tag + ":regrasp-view", support_z, max_move=0.60)
    if target is None:
        target = fresh
    held, cup2, cand, why = grasp_phase(target, support_z, tag + ":regrasp")
    log("%s: re-grasp held=%s (%s)" % (tag, held, why))
    if not held:
        return held, cup2, cand, why
    ok, why2 = confirm_hold(cup2, support_z, tag + ":confirm")
    log("%s: re-grasp confirmation=%s (%s)" % (tag, ok, why2))
    if not ok:
        return False, cup2, cand, "re-grasp not confirmed: " + why2
    return True, cup2, cand, why + "; confirmed (" + why2 + ")"


# ---------------------------------------------------------------------------
# per-program strategy overrides (single factor per submitted program)
# ---------------------------------------------------------------------------

# ---- program_01 ----
# Repaired integration, main strategy: mask-only cup poses must agree with the prior model, refused arm steps are retried with joint4 locked, a blocked insertion is re-planned at another crossing height and then hands its measured forward shortfall to the base, the release is gated on measured values, and a re-grasp only drives after two independent public hold signals. Lift re-seat before the first grasp view and at view 1, base-led transport, candidate ranking requested.

MODE = "reseat_first"
USE_TOOL = True
RESEAT_BEFORE_FIRST_VIEW = True
RESEAT_AT_VIEW_ONE = True
ARM_FIRST_TRANSPORT = False

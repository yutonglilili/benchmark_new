"""Lift2 task_15 policy (program_05): put the orange cup into the open cabinet.

Derived from the supplied incumbent pipeline.  Every public call goes through
`call`, which turns a tool error into evidence.  Frozen candidate
capability tools are consumed inside the real control flow through
tools.latest_observation()/tools.effect(scope).call(alias); both effect tools of
one grasp share the single captured grasp_object context:
  trial_w01_p01 screens the recorded sample_grasp_pose observation and the pose
    it selects is the only sampler pose that gets executed;
  trial_w01_p02 triages every recorded grasp_object result and its next_action
    drives resample / relocalize / carry / review;
  trial_w02_p01 audits the recorded navigate_to_pose docking result and, when the
    residual is fine and inside the per-call limits, its robot-local correction
    is the only base adjustment issued after that navigation;
  trial_w02_p02 audits the recorded solve_ik joint target before it can be
    forwarded to move_to_joint_positions: an inadmissible target is never
    forwarded (and never clipped), one lift-preserving re-solve is tried
    instead, and a target that saturates the shared lift marks the lift as
    having no further upward travel;
  trial_w03_p01 decides post-lift retention from the recorded contact evidence of
    that same grasp_object call: continue_to_goal keeps the cup and carries it,
    recover_regrasp spends the next grasp cycle on a re-grasp instead of carrying
    an empty gripper, and reobserve_before_decision forces a fresh in-hand read
    before anything is committed.  A rejection (unusable_grasp_result) yields no
    decision, and when recorded_retained_consistent is false or null the
    recorded object_retained flag is never used as the retention decision.
  trial_w05_p01 audits every recorded navigate_relative base move: a recorded
    PAYLOAD_CONTACT_LOST latches a payload-loss state that withholds further
    base translation, an audited residual inside the recorded tolerances ends
    the move, and (when enabled) one audited robot-local correction is issued
    only on the frozen issue_local_correction branch; its rejection branch is
    used unchanged and never repaired.
Strategy: retention-audited carry. The incumbent pipeline is unchanged except that the frozen retention audit owns the carry / re-grasp / re-observe decision after every grasp attempt, so an empty gripper is not carried to the cabinet and a lost payload is re-grasped while the grasp budget lasts.
  Added A4 integration (program_05): combined audited base control: both docking switches and the audited local correction are active together with the payload-loss latch.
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
def _dock_redock(goal, label, depth):
    """Re-plan the dock once from a freshly measured base pose.

    The frozen docking contract says a recorded navigation result that cannot be
    audited, or whose residual is outside the per-call limits, must be re-planned
    with navigate_to_pose and never split into several correction commands."""
    if depth <= 0 or HALT[0]:
        log("%s: no further docking re-plan is allowed" % label)
        return None
    cur = call(label + "-base", get_robot_position)
    log("%s: measured base pose %r before the docking re-plan" % (label, cur))
    g = flat(goal, 3)
    if g is None:
        return None
    res = call(label + "-replan", navigate_to_pose,
               (float(g[0]), float(g[1]), float(g[2])))
    audit = _effect_tool("trial_w02_p01")
    _CAND["dock"] = audit
    if isinstance(res, dict):
        log("%s: re-plan success=%s alt=%s failure=%s final=%s shortfall=%s"
            % (label, res.get("success"), res.get("alternative_candidate_reached"),
               res.get("failure_code"), res.get("final_pose"),
               res.get("distance_from_requested_goal_m")))
        reached = bool(res.get("success")) or bool(res.get("alternative_candidate_reached"))
    else:
        reached = bool(res)
    fixed = _consume_dock_audit(audit, g, label + "-replan", depth - 1)
    return bool(reached or fixed)


def _consume_dock_audit(audit, goal, label, depth):
    """Consume one frozen docking audit: at most one bounded base correction.

    Returns True when the audited docking state is resolved, False when the
    correction itself reported failure, and None when no decision could be
    derived from the audit."""
    if not isinstance(audit, dict):
        log("%s: no docking audit is available for this navigation result" % label)
        return None
    if "error" in audit:
        log("%s: the docking audit rejected the recorded navigation result; no "
            "correction is derived from the missing values" % label)
        if DOCK_REDOCK_ON_UNUSABLE:
            return _dock_redock(goal, label, depth)
        return None
    log("%s: docking residual %.4f m / %.4f rad, recorded-distance error %.4f m"
        % (label, float(audit.get("residual_xy_m") or 0.0),
           float(audit.get("residual_yaw_rad") or 0.0),
           float(audit.get("reported_distance_error_m") or 0.0)))
    if not bool(audit.get("fine_docking_required")):
        log("%s: the audited residual is inside the 0.01 m / 3 deg tolerance; "
            "docking stops here" % label)
        return True
    if not bool(audit.get("single_call_admissible")):
        log("%s: the audited residual is outside the 1 m / 45 deg one-call limits; "
            "re-planning instead of splitting it" % label)
        if DOCK_REDOCK_ON_OVERSIZE:
            return _dock_redock(goal, label, depth)
        return None
    fwd = float(audit.get("correction_forward_m") or 0.0)
    lat = float(audit.get("correction_lateral_m") or 0.0)
    dyaw = float(audit.get("correction_delta_yaw_rad") or 0.0)
    log("%s: issuing the single audited correction (forward %.4f m, lateral %+.4f m, "
        "delta_yaw %+.4f rad, |t| %.4f m)"
        % (label, fwd, lat, dyaw, float(audit.get("correction_translation_m") or 0.0)))
    res = nav_relative(label + "-dock-fix", forward_m=fwd, lateral_m=lat,
                      delta_yaw=dyaw)
    if isinstance(res, dict):
        log("%s: correction success=%s failure=%s"
            % (label, res.get("success"), res.get("failure_code")))
        if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
            return False
        return bool(res.get("success"))
    return bool(res)


def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    g = flat(goal, 3)
    if g is None:
        log("%s: unreadable goal" % label)
        return False
    res = call(label, navigate_to_pose, (float(g[0]), float(g[1]), float(g[2])))
    # the docking audit is defined on exactly this recorded navigate_to_pose
    # context, so it is consumed before any other public call replaces it
    _CAND["dock"] = _effect_tool("trial_w02_p01")
    audit = _CAND["dock"]
    if not isinstance(res, dict):
        base = bool(res)
        log("%s: navigation returned %r" % (label, res))
    else:
        base = bool(res.get("success")) or bool(res.get("alternative_candidate_reached"))
        log("%s: success=%s alt=%s candidate=%s failure=%s final=%s shortfall=%s"
            % (label, res.get("success"), res.get("alternative_candidate_reached"),
               res.get("candidate_number"), res.get("failure_code"),
               res.get("final_pose"), res.get("distance_from_requested_goal_m")))
    docked = _consume_dock_audit(audit, g, label, 1)
    if DOCK_RESCUE and docked:
        return True
    return base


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


def grasp_verdict(res, use_recorded=True):
    """Positive tool verdict from the recorded post-lift contact evidence.

    `object_retained` only participates when the frozen retention audit reports
    that it agrees with that contact evidence; with use_recorded False the
    recorded contact flags alone decide.
    """
    res = res if isinstance(res, dict) else {}
    mode = str(res.get("contact_mode_after_lift"))
    if not bool(res.get("success")):
        return False
    if not (bool(res.get("contact_after_lift")) and mode != "none"):
        return False
    if use_recorded and not bool(res.get("object_retained")):
        return False
    return True


def verify_hold(res, cup_pts, tag):
    """Only a positive tool verdict or a measured cup rise counts as a hold."""
    res = res if isinstance(res, dict) else {}
    ok_tool = grasp_verdict(res, _recorded_retention_usable())
    in_hand = call(tag + ":in-hand", check_object_in_hand, 0)
    _LAST_IN_HAND[0] = in_hand
    _LAST_ROSE[0] = None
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
    _LAST_ROSE[0] = bool(dz > 0.03)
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


def _joint_audit_verdict(audit, label):
    """Interpret one frozen joint-target audit; returns (forwardable, audit)."""
    if not isinstance(audit, dict):
        return True, audit
    if "error" in audit:
        log("%s: the joint-target audit rejected the recorded solve_ik result"
            % label)
        return False, audit
    if not bool(audit.get("execution_admissible")):
        log("%s: the audited target is not executable as recorded (lift %.4f m, "
            "in range=%s, length=%s, quaternion norm error %.2e)"
            % (label, float(audit.get("lift_joint_position_m") or 0.0),
               audit.get("lift_within_limits"), audit.get("target_length"),
               float(audit.get("quaternion_norm_error") or 0.0)))
        return False, audit
    log("%s: audited target admissible (lift %.4f m, headroom %+.4f m, length %s, "
        "quaternion norm error %.2e)"
        % (label, float(audit.get("lift_joint_position_m") or 0.0),
           float(audit.get("lift_upper_headroom_m") or 0.0),
           audit.get("target_length"),
           float(audit.get("quaternion_norm_error") or 0.0)))
    if bool(audit.get("lift_at_upper_limit")):
        _LIFT_SATURATED[0] = True
        log("%s: the audited target puts the shared lift at its upper limit; no "
            "further lift travel is assumed from here on" % label)
    return True, audit


def _joint_target_gate(target, audit, goal, qw, label):
    """Forward only a joint target the frozen audit admits; never clip it."""
    tgt = flat(target, 20)
    if tgt is None:
        log("%s: the solve_ik result is not a 20-entry joint target; not forwarding it"
            % label)
        return None, audit
    ok, audit = _joint_audit_verdict(audit, label)
    if ok:
        return tgt, audit
    log("%s: one lift-preserving re-solve is tried instead of forwarding the "
        "audited target" % label)
    target2 = call(label + "-ik-nolift", solve_ik, goal, qw, 0, include_lift=False)
    audit2 = _effect_tool("trial_w02_p02")
    tgt2 = flat(target2, 20)
    ok2, audit2 = _joint_audit_verdict(audit2, label + "-nolift")
    if ok2 and tgt2 is not None:
        return tgt2, audit2
    log("%s: no audited joint target may be forwarded; the Cartesian fallback is used"
        % label)
    return None, audit2


def joint_rung(goal, q, label, before, expected_m, max_joint_delta=None):
    """Execute the solve_ik target for `goal` directly; judge it by measured advance.

    The recorded solve_ik result is audited by the frozen joint-target tool
    before any joint command: an inadmissible target is never forwarded and
    never clipped, one lift-preserving re-solve is tried instead, and a target
    that saturates the shared lift marks the lift as having no further upward
    travel."""
    qw = xyzw_to_wxyz(q)
    if qw is None:
        return None
    target = call(label + "-ik", solve_ik, goal, qw, 0, include_lift=True)
    _CAND["lift"] = _effect_tool("trial_w02_p02")
    tgt, audit = _joint_target_gate(target, _CAND["lift"], goal, qw, label)
    _CAND["lift"] = audit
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
        moved = nav_relative("align%d" % (step + 1),
                            allow_correction=NAV_CORRECT_ON_RESIDUAL,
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
    if _LIFT_SATURATED[0] and j4 >= LIFT_MAX_M - 1e-3:
        log("recovery: the audited solve_ik target already put joint4 at the "
            "%.2f m upper limit; no further lift travel is assumed" % LIFT_MAX_M)
        return 0.0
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
        res = nav_relative("recovery-align%d" % (k + 1),
                          allow_correction=NAV_CORRECT_ON_RESIDUAL,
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


# ===========================================================================
# public API surface (bound per run_task call; they are not module globals)
# ===========================================================================
def check_object_in_hand(*args, **kwargs):
    return _api("check_object_in_hand", *args, **kwargs)

def close_gripper(*args, **kwargs):
    return _api("close_gripper", *args, **kwargs)

def find_object_base_rotate(*args, **kwargs):
    return _api("find_object_base_rotate", *args, **kwargs)

def get_current_eef_pose(*args, **kwargs):
    return _api("get_current_eef_pose", *args, **kwargs)

def get_current_joint_positions(*args, **kwargs):
    return _api("get_current_joint_positions", *args, **kwargs)

def get_env_observation(*args, **kwargs):
    return _api("get_env_observation", *args, **kwargs)

def get_navigation_pose(*args, **kwargs):
    return _api("get_navigation_pose", *args, **kwargs)

def get_object_pose(*args, **kwargs):
    return _api("get_object_pose", *args, **kwargs)

def get_robot_position(*args, **kwargs):
    return _api("get_robot_position", *args, **kwargs)

def get_robot_relative_eef_pose(*args, **kwargs):
    return _api("get_robot_relative_eef_pose", *args, **kwargs)

def get_room_context(*args, **kwargs):
    return _api("get_room_context", *args, **kwargs)

def get_room_navigation_route(*args, **kwargs):
    return _api("get_room_navigation_route", *args, **kwargs)

def get_sam3_mask(*args, **kwargs):
    return _api("get_sam3_mask", *args, **kwargs)

def goto_home_joint_position(*args, **kwargs):
    return _api("goto_home_joint_position", *args, **kwargs)

def lift_arm(*args, **kwargs):
    return _api("lift_arm", *args, **kwargs)

def measure_surface_clearance(*args, **kwargs):
    return _api("measure_surface_clearance", *args, **kwargs)

def move_hand(*args, **kwargs):
    return _api("move_hand", *args, **kwargs)

def move_lift(*args, **kwargs):
    return _api("move_lift", *args, **kwargs)

def move_to_joint_positions(*args, **kwargs):
    return _api("move_to_joint_positions", *args, **kwargs)

def navigate_relative(*args, **kwargs):
    return _api("navigate_relative", *args, **kwargs)

def navigate_to_pose(*args, **kwargs):
    return _api("navigate_to_pose", *args, **kwargs)

def open_gripper(*args, **kwargs):
    return _api("open_gripper", *args, **kwargs)

def point_prompt_molmo(*args, **kwargs):
    return _api("point_prompt_molmo", *args, **kwargs)

def save_current_observation(*args, **kwargs):
    return _api("save_current_observation", *args, **kwargs)

def segment_sam3_point_prompt(*args, **kwargs):
    return _api("segment_sam3_point_prompt", *args, **kwargs)

def segment_sam3_text_prompt(*args, **kwargs):
    return _api("segment_sam3_text_prompt", *args, **kwargs)

def solve_ik(*args, **kwargs):
    return _api("solve_ik", *args, **kwargs)

def write_video(*args, **kwargs):
    return _api("write_video", *args, **kwargs)


# ===========================================================================
# A4 candidate-tool integration layer
# ===========================================================================
# The two frozen candidate capability tools are consumed inside the real
# control flow: `trial_w01_p01` screens the recorded `sample_grasp_pose`
# observation and picks the pose that is actually executed, `trial_w01_p02`
# triages every recorded `grasp_object` result and drives the retry/carry
# decision.  Both are pure-math tools: they never move the robot and never
# replace a public observation.
_TOOLS = [None]
_RAW_API = {}
_CAND = {"plan": None, "triage": None, "dock": None, "lift": None,
        "retention": None}

VARIANT = 'program_05'
RETENTION_GATE = True
STRICT_HOLD = False
ACCEPT_TRIAGE_RETENTION = True
PAYLOAD_SAFE_ALIGN = False
REACH_RELIEF = False
LIFT_SEAT_FIRST = False
LIFT_HEADROOM_ON_HOLD = 0.0
CLOSER_DOCK_GAP_M = 0.14
_HOLD_RESERVED = [False]
_LIFT_SATURATED = [False]
# last direct hold measurements of verify_hold, reused by the retention decision
_LAST_IN_HAND = [None]
_LAST_ROSE = [None]

# docking-audit consumption switches (the difference between the delivered
# delivered programs; both follow the frozen output_handling):
DOCK_REDOCK_ON_UNUSABLE = True
DOCK_REDOCK_ON_OVERSIZE = True
DOCK_RESCUE = True

_API_NAMES = ('check_object_in_hand', 'close_gripper', 'find_object_base_rotate', 'get_current_eef_pose', 'get_current_joint_positions', 'get_env_observation', 'get_navigation_pose', 'get_object_pose', 'get_robot_position', 'get_robot_relative_eef_pose', 'get_room_context', 'get_room_navigation_route', 'get_sam3_mask', 'goto_home_joint_position', 'grasp_object', 'lift_arm', 'measure_surface_clearance', 'move_hand', 'move_lift', 'move_to_joint_positions', 'navigate_relative', 'navigate_to_pose', 'open_gripper', 'point_prompt_molmo', 'sample_grasp_pose', 'save_current_observation', 'segment_sam3_point_prompt', 'segment_sam3_text_prompt', 'solve_ik', 'write_video')


def _api(name, *args, **kwargs):
    fn = _RAW_API.get(name)
    if fn is None:
        raise RuntimeError("public api %s is unavailable" % name)
    return fn(*args, **kwargs)


def _bind_public(public, tools):
    """Bind the public API methods this module calls by their public names."""
    _TOOLS[0] = tools
    _RAW_API.clear()
    for name in _API_NAMES:
        try:
            fn = getattr(public, name)
        except Exception:
            continue
        if callable(fn):
            _RAW_API[name] = fn
    try:
        for name in dir(public):
            if name.startswith("_"):
                continue
            try:
                fn = getattr(public, name)
            except Exception:
                continue
            if callable(fn) and name not in _RAW_API:
                _RAW_API[name] = fn
    except Exception as exc:
        log("public api listing failed: %r" % (exc,))
    log("bound %d public api methods" % len(_RAW_API))


def _capture_context():
    """The recorded public observation the effect scope is opened on."""
    tools = _TOOLS[0]
    if tools is None:
        return None
    try:
        return tools.latest_observation()
    except Exception as exc:
        log("no recorded public observation for the effect scope: %r" % (exc,))
        return None


def _effect_on(context, alias):
    """Call one declared candidate alias inside its effect scope on `context`."""
    tools = _TOOLS[0]
    if tools is None or context is None:
        return None
    try:
        with tools.effect(context) as scope:
            value = scope.call(alias)
    except Exception as exc:
        log("candidate %s unavailable: %r" % (alias, exc))
        return None
    return value if isinstance(value, dict) else None


# ===========================================================================
# A4 candidate-tool integration: navigate_relative recovery audit
# ===========================================================================
# `trial_w05_p01` is the frozen phasor audit of one recorded navigate_relative
# result.  It is consumed on exactly the captured context of every base
# translation this policy issues; its normal branch reports the local residual
# and the ordered recovery action and its documented rejection branch is used
# unchanged (a recording outside the navigate_relative domain yields no derived
# correction and is never repaired).  A recorded PAYLOAD_CONTACT_LOST latches a
# payload-loss state that withholds any further base translation, so the policy
# never drives the base around with an unsupported payload.
NAV_AUDIT_ENABLED = True
NAV_CORRECT_ON_RESIDUAL = True
NAV_CORRECTION_BUDGET = 1
NAV_CORRECTION_MIN_M = 0.02
_PAYLOAD_LOST = [False]
_NAV_CORRECTIONS = [0]
_NAV_AUDIT = {"last": None}


def _nav_audit(action_label):
    """Consume the frozen recovery audit of the latest navigate_relative call."""
    if not NAV_AUDIT_ENABLED:
        return None
    audit = _effect_tool("trial_w05_p01")
    _NAV_AUDIT["last"] = audit
    if not isinstance(audit, dict):
        log("%s: no navigate_relative recovery audit is available" % action_label)
        return None
    if "error" in audit:
        log("%s: the recovery audit rejected the recorded navigation result (%s); "
            "no correction is derived from the missing values"
            % (action_label, audit.get("error")))
        return audit
    log("%s: audited residual %.4f m / %.4f rad, action=%s, payload_lost=%s"
        % (action_label, float(audit.get("residual_xy_m") or 0.0),
           float(audit.get("residual_yaw_rad") or 0.0),
           audit.get("recovery_action"), audit.get("payload_contact_lost")))
    if bool(audit.get("payload_contact_lost")):
        _PAYLOAD_LOST[0] = True
        log("%s: recorded payload contact is lost; no further base translation "
            "is issued while the payload is unsupported" % action_label)
    return audit


def _nav_correction(action_label, audit):
    """At most one audited robot-local correction, only on the frozen action."""
    if not isinstance(audit, dict) or "error" in audit:
        return None
    if _PAYLOAD_LOST[0]:
        return None
    if audit.get("recovery_action") != "issue_local_correction":
        return None
    if not bool(audit.get("single_call_admissible")):
        return None
    if _NAV_CORRECTIONS[0] >= NAV_CORRECTION_BUDGET:
        return None
    fwd = float(audit.get("correction_forward_m") or 0.0)
    lat = float(audit.get("correction_lateral_m") or 0.0)
    dyaw = float(audit.get("correction_delta_yaw_rad") or 0.0)
    span = float(audit.get("correction_translation_m") or 0.0)
    if span < NAV_CORRECTION_MIN_M and abs(dyaw) < 0.01:
        return None
    _NAV_CORRECTIONS[0] += 1
    log("%s: issuing the single audited local correction (forward %.4f m, "
        "lateral %+.4f m, delta_yaw %+.4f rad, |t| %.4f m)"
        % (action_label, fwd, lat, dyaw, span))
    kwargs = {"forward_m": fwd, "lateral_m": lat}
    if abs(dyaw) > 1e-6:
        kwargs["delta_yaw"] = dyaw
    return call(action_label + "-nav-fix", navigate_relative, **kwargs)


def nav_relative(label, allow_correction=False, **kwargs):
    """One navigate_relative base move plus its frozen recovery audit."""
    if _PAYLOAD_LOST[0]:
        log("%s withheld: recorded payload contact was lost" % label)
        return None
    res = call(label, navigate_relative, **kwargs)
    audit = _nav_audit(label)
    if allow_correction:
        fixed = _nav_correction(label, audit)
        if fixed is not None:
            _nav_audit(label + "-nav-fix")
    return res


def _effect_tool(alias):
    """Call one declared candidate alias on the latest recorded observation."""
    return _effect_on(_capture_context(), alias)


def sample_grasp_pose(object_name, pregrasp_distance_m=0.06, graspnet_top_k=3,
                      grasp_depth_adjustment_m=0.0):
    """Public observation, then the frozen pose-screen on that observation."""
    _CAND["plan"] = None
    out = _api("sample_grasp_pose", object_name, pregrasp_distance_m,
               graspnet_top_k, grasp_depth_adjustment_m)
    _CAND["plan"] = _effect_tool("trial_w01_p01")
    plan = _CAND["plan"]
    if isinstance(plan, dict):
        log("grasp plan: status=%s selected=%s count=%s reason=%s"
            % (plan.get("status"), plan.get("selected_index"),
               plan.get("candidate_count"), plan.get("reason")))
    return out


def grasp_object(pregrasp_pose, grasp_pose, object_name, arm=0):
    """Public grasp action, then both frozen audits of that one observation."""
    _CAND["triage"] = None
    _CAND["retention"] = None
    try:
        out = _api("grasp_object", pregrasp_pose, grasp_pose, object_name, arm)
    finally:
        # one captured context: both effect scopes audit the same recorded call
        context = _capture_context()
        _CAND["triage"] = _effect_on(context, "trial_w01_p02")
        tri = _CAND["triage"]
        if isinstance(tri, dict):
            log("grasp triage: status=%s outcome=%s next=%s blocking=%s relocalize=%s"
                % (tri.get("status"), tri.get("outcome"), tri.get("next_action"),
                   tri.get("blocking_phase"), tri.get("requires_relocalization")))
        _CAND["retention"] = _effect_on(context, "trial_w03_p01")
        ret = _CAND["retention"]
        if isinstance(ret, dict):
            if "error" in ret:
                log("retention audit: rejected (%s); no retention decision is taken "
                    "from the recorded flag" % (ret.get("error"),))
            else:
                log("retention audit: contact=%s failure=%s next=%s consistent=%s"
                    % (ret.get("contact_class"), ret.get("failure_class"),
                       ret.get("next_action"),
                       ret.get("recorded_retained_consistent")))
    return out


def _triage_action(tri):
    if not isinstance(tri, dict):
        return None
    if str(tri.get("status")) != "triaged":
        return "unavailable"
    return str(tri.get("next_action") or "")


def _retention_action(audit):
    """The frozen retention audit's declared next action, or 'unavailable'."""
    if not isinstance(audit, dict):
        return "unavailable"
    if "error" in audit:
        return "unavailable"
    return str(audit.get("next_action") or "unavailable")


def _retention_note(audit):
    if not isinstance(audit, dict):
        return "absent"
    if "error" in audit:
        return "rejected:%s" % (audit.get("error"),)
    return "%s/%s" % (audit.get("contact_class"), audit.get("failure_class"))


def _recorded_retention_usable():
    """Whether the recorded object_retained flag may be used as the decision.

    Only when the frozen retention audit succeeded and reports that the recorded
    flag agrees with the recorded post-lift contact evidence.
    """
    audit = _CAND.get("retention")
    if not isinstance(audit, dict) or "error" in audit:
        return False
    return audit.get("recorded_retained_consistent") is True


def _hold_decision(measured, in_hand, rose, tag, k):
    """Carry / re-grasp / re-observe for one recorded grasp_object result."""
    audit = _CAND.get("retention")
    action = _retention_action(audit)
    triage = _triage_action(_CAND.get("triage"))
    strong = bool(in_hand is True or rose is True)
    if action == "continue_to_goal":
        if measured or in_hand is True:
            return True, "retention audit retained (%s)" % _retention_note(audit)
        if triage == "carry_to_target":
            return True, "retention audit retained and the grasp triage agrees"
        return False, ("retention audit retained but no measured hold "
                       "(%s); re-observing" % _retention_note(audit))
    if action == "recover_regrasp":
        if strong:
            return True, "a measured hold overrides a lost post-lift contact flag"
        return False, ("retention audit: post-lift contact lost (%s)"
                       % _retention_note(audit))
    if action == "reobserve_before_decision":
        again = call("%s:%d:retention-in-hand" % (tag, k), check_object_in_hand, 0)
        if again is True or strong:
            return True, "retention audit asked for a re-observation; a hold is measured"
        return False, "retention audit asked for a re-observation; no hold is measured"
    if measured:
        return True, "measured hold (retention audit unavailable)"
    if ACCEPT_TRIAGE_RETENTION and triage == "carry_to_target":
        return True, "candidate triage reports a retained grasp"
    return False, "no positive evidence of a hold"


def _safe_item(seq, i):
    try:
        return seq[i]
    except Exception:
        return None


def _plan_preferred(preg, gras, ranked, pts):
    """Reorder/curate the sampler candidates from the recorded pose screen."""
    plan = _CAND.get("plan")
    if not isinstance(plan, dict):
        return ranked, "no-plan"
    status = str(plan.get("status"))
    if status == "no_candidates":
        log("grasp plan: the frozen screen found no pose (%s)" % (plan.get("reason"),))
        return [], "no-candidates"
    if status != "planned":
        return ranked, "plan-" + status
    sel = plan.get("selected_index")
    chosen = None
    for entry in plan.get("candidates") or []:
        if isinstance(entry, dict) and entry.get("index") == sel:
            chosen = entry
            break
    if chosen is None or not bool(chosen.get("admissible")):
        log("grasp plan: no admissible candidate (selected=%s); not executing a "
            "shallow approach" % (sel,))
        return [], "no-admissible"
    try:
        idx = int(sel)
    except Exception:
        return ranked, "plan-bad-index"
    pair = _safe_item(gras, idx)
    g_pos = arr3(_safe_item(pair, 0)) if pair is not None else None
    g_q = flat(_safe_item(pair, 1), 4) if pair is not None else None
    pre_pos = arr3(chosen.get("recomputed_pregrasp_position_world"))
    pre_q = flat(chosen.get("pregrasp_quaternion_xyzw"), 4)
    if g_pos is None or g_q is None or pre_pos is None or pre_q is None:
        log("grasp plan: selected candidate %d is unreadable; keeping the ranked list"
            % idx)
        return ranked, "plan-unreadable"
    cloud = finite_points(pts)
    centre = np.median(cloud, axis=0) if cloud is not None else g_pos
    down = float(chosen.get("downward_cosine") or 0.0)
    cand = {"idx": idx, "g_pos": g_pos, "g_q": g_q,
            "pregrasp": (pre_pos, pre_q), "down": -abs(down),
            "dxy": float(np.linalg.norm(g_pos[:2] - centre[:2]))}
    rest = [c for c in ranked if c.get("idx") != idx]
    log("grasp plan: executing candidate %d (downward cosine %.2f, pregrasp residual "
        "%.3f m, norm error %.2e)"
        % (idx, down, float(chosen.get("pregrasp_residual_m") or 0.0),
           float(chosen.get("quaternion_norm_error") or 0.0)))
    return [cand] + rest, "planned"


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample from the current view, execute only the pose the frozen screen
    admits, then let the frozen grasp triage decide whether to retry."""
    for round_index in range(2):
        if HALT[0]:
            break
        pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, 5)
        preg = gras = None
        if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
            preg, gras = pairs[0], pairs[1]
        ranked = rank_grasps(preg, gras, cup["pts"]) if preg and gras else []
        pre_ranked = list(ranked)
        ranked, note = _plan_preferred(preg, gras, ranked, cup["pts"])
        if not ranked:
            fb = fallback_grasp(cup["pts"])
            if fb is not None:
                ranked = [fb] + pre_ranked[:1]
                log("%s: the frozen screen admitted no sampler pose (%s); trying the "
                    "geometric top-down pose, then the best ranked sampler pose"
                    % (tag, note))
        if not ranked:
            return None, None, False, "no grasp candidate"
        resample = False
        for k, cand in enumerate(ranked[:max_candidates]):
            if HALT[0]:
                break
            if elapsed() > T_GRASP_END_S:
                log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
                break
            res = call("%s:grasp%d" % (tag, k), grasp_object, cand["pregrasp"],
                       (cand["g_pos"], cand["g_q"]), cup["prompt"], 0)
            measured, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
            in_hand = _LAST_IN_HAND[0]
            rose = _LAST_ROSE[0]
            action = _triage_action(_CAND.get("triage"))
            held, why = _hold_decision(measured, in_hand, rose, tag, k)
            if held and STRICT_HOLD and "rose" not in str(why):
                again = call("%s:%d:in-hand" % (tag, k), check_object_in_hand, 0)
                if again is False:
                    log("%s attempt %d: strict hold gate - the measured hold is absent"
                        % (tag, k + 1))
                    held, why = False, "strict gate: no measured hold"
            log("%s attempt %d: idx %s z %.3f dxy %.3f down %+.2f triage=%s "
                "retention=%s -> held=%s (%s)"
                % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]), cand["dxy"],
                   float(cand["down"]), action,
                   _retention_note(_CAND.get("retention")), held, why))
            if held:
                if LIFT_HEADROOM_ON_HOLD > 0.0 and not _HOLD_RESERVED[0]:
                    _HOLD_RESERVED[0] = True
                    try:
                        lift_headroom(float(LIFT_HEADROOM_ON_HOLD))
                    except Exception as exc:
                        log("%s: lift headroom skipped (%r)" % (tag, exc))
                return res, cand, True, why
            if action == "operator_review":
                return None, None, False, "candidate triage asks for operator review"
            if action == "relocalize_object":
                return None, None, False, "candidate triage asks to relocalize the cup"
            if action == "resample_grasp_pose":
                resample = True
                break
        if resample and not HALT[0] and elapsed() < T_RETRY_LATEST_S:
            log("%s: the candidate triage asked for a fresh sampling" % tag)
            continue
        break
    return None, None, False, "no verified hold"

# ===========================================================================
# incumbent pipeline body (phases 0-4 plus the recovery block)
# ===========================================================================
def _pipeline():
    global RESULT, T_GRASP_END_S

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
        nav_relative("dock:nudge",
                    allow_correction=NAV_CORRECT_ON_RESIDUAL,
                    forward_m=0.15)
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
    """Entry point: bind the public API for this episode, run the pipeline."""
    HALT[0] = False
    _HOLD_RESERVED[0] = False
    _LIFT_SATURATED[0] = False
    _CAND["plan"] = None
    _CAND["triage"] = None
    _CAND["dock"] = None
    _CAND["lift"] = None
    _CAND["retention"] = None
    _LAST_IN_HAND[0] = None
    _LAST_ROSE[0] = None
    _PAYLOAD_LOST[0] = False
    _NAV_CORRECTIONS[0] = 0
    _NAV_AUDIT["last"] = None
    try:
        _bind_public(public, tools)
    except Exception as exc:
        log("binding the public api failed: %r" % (exc,))
        return None
    try:
        _pipeline()
    except Exception as exc:
        log("pipeline raised: %r" % (exc,))
    return None

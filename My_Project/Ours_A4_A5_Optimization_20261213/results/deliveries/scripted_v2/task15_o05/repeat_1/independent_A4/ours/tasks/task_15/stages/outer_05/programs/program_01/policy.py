"""Lift2 task policy core: put the orange cup into the open cabinet.

Phases: locate (support / cup / cabinet prompt ladders with geometric acceptance
gates) -> dock beside the cup with the runtime planner and re-localize from the
docked view -> sample and rank grasp candidates, gate them, drive the attempts ->
re-derive the cabinet front opening from its world cloud and the current base
pose, translate the base until the opening sits in front of the held cup, insert
horizontally, lower onto the observed interior floor, release, withdraw ->
best-effort re-observation and one RESULT log line.

Pre-grasp feasibility gate (trial_w05_p01).  Before any grasp_object call the
program hands the tool the exact pregrasp/grasp pair each candidate would be
driven with, the measured 20-D joint state, the measured TCP and the segmented
cup cloud, and consumes its frozen output through the published enums:

  approach_status 'realizable'         -> tier 0, driven first;
  approach_status 'unknown'            -> tier 1, never promoted to realizable;
                                          when every verdict is unknown the
                                          measured state is re-read and the gate
                                          re-queried exactly once;
  unrealizable/joint4_travel_exceeded  -> tier 2, driven last within the tier;
  unrealizable/closing_span_exceeded   -> not driven for this attempt, because
                                          re-issuing the identical pair cannot
                                          change the closing span.

An unusable, rejected or absent answer keeps the inherited sampled order.  A
second gate (trial_w01_p02) screens executability and predicted contact
geometry; its not_executable candidates are not driven and its bilateral
predictions are ranked first.  trial_w03_p01 may supply a corrected aim after a
classified failure, and a hold is only ever claimed from public post-lift
evidence.

Every tool call goes through `call`, which turns a tool error into evidence and
latches on "motion is disabled after termination".  Gate answers are consumed
through their frozen schemas - status enums and per-quantity nulls - never
through reason text: a null is unavailable, never zero and never a pass, and
'unknown' is never read as 'realizable'.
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
TOOLS = [None]
ACTIVE_SCOPE = [None]
MEASURED_RISE = [None]
DIAG_CALL = [0]
DIAG_FAILED_AIMS = []
JOINT_GUARD = [1.0]

CONFIG = {
    "screen_grasp": True,        # trial_w01_p02 geometry / contact screen
    "gate_w05": True,            # trial_w05_p01 pre-execution feasibility gate
    "gate_drive": True,          # False: consume the gate, keep the inherited order
    "diag_grasp": True,          # trial_w03_p01 post-mortem after a failure
    "insert_raised_retry": True, # retry a stuck insert higher in the opening
    "insert_retreat": True,      # back off along the approach before re-aiming
}


def set_config(overrides):
    """Per-program configuration; unknown keys are ignored."""
    try:
        items = dict(overrides or {})
    except Exception:
        return dict(CONFIG)
    for key, value in items.items():
        if key in CONFIG:
            CONFIG[key] = value
    return dict(CONFIG)


W05_ALIAS = "trial_w05_p01"
SCREEN_ALIAS = "trial_w01_p02"
DIAG_ALIAS = "trial_w03_p01"

# ---- wall-clock budget (seconds since program start) ----------------------
T_RETRY_LATEST_S = 112.0
T_GRASP_END_S = 170.0
T_CARRY_END_S = 250.0
T_RECOVERY_GRASP_LATEST_S = 135.0
T_RECOVERY_PLACE_LATEST_S = 205.0
T_RECOVERY_DROP_LATEST_S = 232.0
T_RECOVERY_END_S = 246.0
LIFT_MAX_M = 0.46

# ---- attempt post-mortem (trial_w03_p01) ---------------------------------
DIAG_RETRY_LATEST_S = 115.0
DIAG_J4_BOUNDS = (0.0, 0.46)
DIAG_LIFT_M = 0.10
DIAG_HOLD_THRESHOLD_M = 0.030

# ---- pre-grasp feasibility gate constants (published by trial_w05_p01) ---
J4_INDEX = 3
J4_BOUNDS = [0.0, 0.46]
POSTGRASP_LIFT_M = 0.10
MOVE_STEP_BUDGET = 30
ORIENT_TOL_RAD = 0.017453292519943295
TRANSVERSE_TOL_M = 0.001
J4_MARGIN_TOL_M = 1e-6
GRASP_PLANE_SLAB_M = 0.010
FINGER_SPAN_MAX_M = None   # no public measurement of a usable finger span
RAISED_RETRY_DZ_M = 0.015
STUCK_RETREAT_M = 0.050

# ---- prompt ladders ------------------------------------------------------
CUP_PROMPTS = ("orange cup", "the orange cup", "small orange cup", "cup", "mug", "red cup")
CABINET_PROMPTS = ("open cabinet", "the open cabinet", "cabinet", "open box",
                   "wooden cabinet", "box")
SUPPORT_PROMPTS = ("kitchen counter", "counter", "countertop",
                   "white marble counter", "table")
RECHECK_PROMPTS = ("orange cup", "cup", "mug")

# ---- gate sizes (class-scale hypotheses, re-derived per instance) --------
CUP_MAX_DIM_M = 0.16
CABINET_MAX_DIM_M = 0.95
MIN_CUP_POINTS = 18
MIN_CABINET_POINTS = 60
MIN_SUPPORT_POINTS = 150
SUPPORT_MIN_SPREAD_M = 0.05
SELF_REJECT_M = 0.24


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


def _brief(value):
    try:
        text = repr(value)
    except Exception:
        return "?"
    return text if len(text) <= 160 else text[:157] + "..."


def _finite_float(value):
    try:
        out = float(value)
    except Exception:
        return None
    return out if math.isfinite(out) else None


def _json_vec(value, n):
    vec = flat(value, n)
    if vec is None:
        return None
    return [float(v) for v in vec]


def _json_points(points):
    pts = finite_points(points)
    if pts is None or len(pts) == 0:
        return None
    return [[float(v) for v in row] for row in pts]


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
        nrm = float(np.linalg.norm(q))
        q = q / nrm if nrm > 1e-6 else None
    return pos, q


def joints_now():
    out = call("joints", get_current_joint_positions)
    return flat(out, 20)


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


# ==========================================================================
# perception
# ==========================================================================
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
    try:
        best = max(results, key=lambda r: float(r.get("score", 0.0) or 0.0))
    except Exception:
        return None
    mask = best.get("mask") if isinstance(best, dict) else None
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


# ==========================================================================
# navigation
# ==========================================================================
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


# ==========================================================================
# grasping
# ==========================================================================
def face_down_quat():
    """TCP orientation with the approach axis (+X) pointing down (xyzw)."""
    if Rot is None:
        return None
    rot = np.array([[0.0, 0.0, 1.0],
                    [0.0, 1.0, 0.0],
                    [-1.0, 0.0, 0.0]])
    q = Rot.from_matrix(rot).as_quat()
    nrm = float(np.linalg.norm(q))
    return q / nrm if nrm > 1e-6 else None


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
    MEASURED_RISE[0] = None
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
    obs = call(tag + ":observe", get_env_observation)
    got = None
    if isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None:
        got = locate(RECHECK_PROMPTS, tag + ":recheck", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                     self_m=0.06)
    base_pts = finite_points(cup_pts)
    z0 = None if base_pts is None else float(np.median(base_pts[:, 2]))
    if got is None or z0 is None:
        log("%s: no displacement measurement available; treating the grasp as a miss"
            % tag)
        return False, "no positive evidence of a hold"
    dz = float(got["centre"][2]) - z0
    MEASURED_RISE[0] = float(dz)
    if dz > 0.03:
        return True, "cup rose %.3f m" % dz
    return False, "cup still in place (dz %+.3f m)" % dz


# ==========================================================================
# attempt post-mortem (trial_w03_p01)
#
# A failed grasp_object return does not separate four mechanically different
# outcomes: the pregrasp was never reached, the pregrasp was reached and the
# grasp segment failed, the fingers closed on nothing, or contact existed at the
# close and was lost during the commanded lift.  This consumer hands the tool one
# recorded attempt, the screened pair that produced it, the measured TCP, the
# measured joint4 travel and the cup cloud, and branches only on its published
# fields: 'applied' plus joint4 'within' plus a corrective pair may be driven as
# the next attempt inside the same effect scope; 'refused' as
# failed_class_repeated_unchanged / grip_width_exceeds_aperture demotes that aim;
# joint4 'exceeded' blocks a blind retry; a measured retention margin below the
# published 0.030 m hold threshold blocks the corrected retry.  A null margin
# keeps its own per-quantity reason and is never read as zero or as a pass, and
# no branch here claims a hold: the corrected attempt is judged by the same
# public post-lift evidence as any other attempt.
# ==========================================================================
def _contact_mode(value):
    """Recorded contact mode -> the frozen enum, else null (never false)."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("none", "unilateral", "bilateral", "unknown"):
        return text
    return None


def _opt_bool(value):
    return value if isinstance(value, bool) else None


def _pose_json(position, quaternion):
    pos = arr3(position)
    quat = flat(quaternion, 4)
    if pos is None or quat is None:
        return None
    return {"position_m": [float(v) for v in pos],
            "quaternion_xyzw": [float(v) for v in quat]}


def diag_payload(res, cand, cup, calib):
    """p01 input: one recorded attempt, its candidate and the measured state."""
    res = res if isinstance(res, dict) else {}
    pre = cand.get("pregrasp")
    pre_pose = None
    if isinstance(pre, (tuple, list)) and len(pre) >= 2:
        pre_pose = _pose_json(pre[0], pre[1])
    pos, quat = tcp_now(0)
    joints = joints_now()
    remaining = None
    if joints is not None and len(joints) >= 4:
        j4 = _finite_float(joints[3])
        if j4 is not None:
            remaining = float(min(max(float(DIAG_J4_BOUNDS[1]) - j4,
                                      float(DIAG_J4_BOUNDS[0])),
                                  float(DIAG_J4_BOUNDS[1])))
    index = cand.get("idx")
    phase = res.get("failure_phase")
    return {
        "attempt": {
            "pregrasp_reached": _opt_bool(res.get("pregrasp_reached")),
            "grasp_reached": _opt_bool(res.get("grasp_reached")),
            "contact_mode_at_grasp": _contact_mode(res.get("contact_mode_at_grasp")),
            "contact_mode_after_lift": _contact_mode(
                res.get("contact_mode_after_lift")),
            "object_retained": _opt_bool(res.get("object_retained")),
            "failure_phase": None if phase is None else str(phase),
        },
        "candidate": {"pregrasp_pose": pre_pose,
                      "grasp_pose": _pose_json(cand.get("g_pos"), cand.get("g_q")),
                      "grip_width_m": None},
        "candidate_index": int(index) if isinstance(index, int) and index >= 0 else None,
        "commanded_lift_m": float(DIAG_LIFT_M),
        "current_tcp": _pose_json(pos, quat),
        "joint4_travel_remaining_m": remaining,
        "joint4_bounds_m": [float(DIAG_J4_BOUNDS[0]), float(DIAG_J4_BOUNDS[1])],
        "object_points_m": _json_points(cup.get("pts")) or [],
        "calibration": list(calib),
    }


def corrected_pair(out):
    """The returned corrected (pregrasp, grasp) pair, or (None, None)."""
    if not isinstance(out, dict):
        return None, None
    pre = out.get("corrected_pregrasp")
    grasp = out.get("corrected_grasp")
    if not isinstance(pre, dict) or not isinstance(grasp, dict):
        return None, None
    p_pos = arr3(pre.get("position_m"))
    p_quat = flat(pre.get("quaternion_xyzw"), 4)
    g_pos = arr3(grasp.get("position_m"))
    g_quat = flat(grasp.get("quaternion_xyzw"), 4)
    if p_pos is None or p_quat is None or g_pos is None or g_quat is None:
        return None, None
    if float(np.linalg.norm(p_pos - g_pos)) < 1e-6:
        return None, None
    return (p_pos, p_quat), (g_pos, g_quat)


def read_diag(out, tag):
    """Frozen p01 output -> the next grasp action; reason text is never parsed."""
    if not isinstance(out, dict):
        log("%s: attempt diagnosis returned %s; keeping the sampled retry"
            % (tag, _brief(out)))
        return {"failure_class": None, "action": "keep", "note": "no verdict"}
    cls = out.get("failure_class")
    status = out.get("correction_status")
    reason = out.get("rejection_reason")
    joint4 = out.get("joint4") if isinstance(out.get("joint4"), dict) else {}
    j4_status = joint4.get("status")
    margin = out.get("retention_margin_m")
    reasons = out.get("unavailable_reason")
    margin_reason = reasons.get("retention_margin_m") if isinstance(reasons, dict) else None
    log("%s: attempt diagnosis class=%s (%s) correction=%s refused=%s joint4=%s "
        "rise=%s margin=%s +-%s n=%s modes=%s margin_reason=%s"
        % (tag, cls, out.get("classification_reason"), status, reason, j4_status,
           joint4.get("required_joint4_rise_m"), margin,
           out.get("retention_margin_sigma_m"), out.get("calibration_n"),
           out.get("calibration_failure_modes"), margin_reason))
    note = "class %s" % (cls,)
    if status != "applied":
        if reason in ("failed_class_repeated_unchanged", "grip_width_exceeds_aperture"):
            return {"failure_class": cls, "action": "demote",
                    "note": note + " / refused: " + str(reason)}
        return {"failure_class": cls, "action": "keep",
                "note": note + " / refused: " + str(reason)}
    if j4_status == "exceeded":
        return {"failure_class": cls, "action": "joint4_blocked",
                "note": note + " / joint4 travel exceeded"}
    measured = _finite_float(margin)
    if margin_reason is None and measured is not None \
            and float(measured) < float(DIAG_HOLD_THRESHOLD_M):
        return {"failure_class": cls, "action": "low_margin",
                "note": note + " / measured margin %.4f m below %.3f m"
                        % (float(measured), float(DIAG_HOLD_THRESHOLD_M))}
    if not isinstance(out.get("corrected_grasp"), dict) \
            or not isinstance(out.get("corrected_pregrasp"), dict):
        return {"failure_class": cls, "action": "keep",
                "note": note + " / no corrected pair"}
    return {"failure_class": cls, "action": "retry", "note": note}


def diag_aim_seen(position):
    """Was this exact aim already refused unchanged in an earlier attempt call?"""
    pos = arr3(position)
    if pos is None:
        return False
    here = int(DIAG_CALL[0])
    for call_id, aim in DIAG_FAILED_AIMS:
        if call_id >= here:
            continue
        if float(np.linalg.norm(pos - aim)) <= 0.008:
            return True
    return False


class _SharedScope(object):
    """Join the caller's open effect scope, else open one for this decision."""

    def __init__(self, tools, context):
        self.tools = tools
        self.context = context
        self.outer = ACTIVE_SCOPE[0]
        self.cm = None
        self.scope = None

    def __enter__(self):
        if self.outer is not None:
            self.scope = self.outer
            return self.scope
        self.cm = self.tools.effect(self.context)
        self.scope = self.cm.__enter__()
        return self.scope

    def __exit__(self, exc_type, exc, tb):
        if self.cm is None:
            return False
        return self.cm.__exit__(exc_type, exc, tb)


def diagnose_attempt(res, cand, cup, tag, calib, allow_retry=True):
    """Ask the post-mortem about one failed attempt and act on its verdict."""
    out = {"failure_class": None, "action": "keep", "held": False, "res": None,
           "cand": None, "why": "", "used_retry": False}
    tools = TOOLS[0]
    if tools is None:
        return out
    payload = diag_payload(res, cand, cup, calib)
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("%s: no public observation for the attempt diagnosis (%r)" % (tag, exc))
        return out
    raw = None
    try:
        with _SharedScope(tools, context) as scope:
            raw = scope.call(DIAG_ALIAS, inputs=payload)
            decision = read_diag(raw, tag)
            out["failure_class"] = decision.get("failure_class")
            out["action"] = decision.get("action")
            out["why"] = decision.get("note")
            if out["action"] != "retry":
                return out
            if (not allow_retry) or HALT[0] or elapsed() > DIAG_RETRY_LATEST_S:
                log("%s: the corrected %s aim is not driven here (retry budget %s, "
                    "elapsed %.1f s); keeping the inherited ordering"
                    % (tag, out["failure_class"],
                       "already used" if not allow_retry else "closed", elapsed()))
                out["action"] = "keep"
                return out
            pre, grasp = corrected_pair(raw)
            if pre is None or grasp is None:
                log("%s: the diagnosis carried no usable corrected pair; keeping "
                    "the inherited ordering" % tag)
                out["action"] = "keep"
                return out
            out["used_retry"] = True
            log("%s: driving the corrected %s aim at world z %.3f (dz %s, standoff "
                "%s, closing-axis %s deg) instead of resampling"
                % (tag, out["failure_class"], float(grasp[0][2]),
                   _brief(raw.get("offset_world_z_m")),
                   _brief(raw.get("pregrasp_standoff_increase_m")),
                   _brief(raw.get("closing_axis_rotation_deg"))))
            res2 = call("%s:corrected-grasp" % tag, grasp_object, pre,
                        (grasp[0], grasp[1]), cup["prompt"], 0)
            held2, why2 = verify_hold(res2, cup["pts"], "%s:corrected" % tag)
            out["held"] = bool(held2)
            out["res"] = res2
            out["cand"] = {"idx": cand.get("idx"), "g_pos": grasp[0],
                           "g_q": grasp[1], "pregrasp": pre,
                           "down": cand.get("down", 0.0),
                           "dxy": cand.get("dxy", 0.0)}
            out["why"] = "corrected %s: %s" % (out["failure_class"], why2)
            return out
    except Exception as exc:
        if raw is None:
            log("%s: attempt diagnosis failed (%r); keeping the sampled retry"
                % (tag, exc))
            return out
        if out.get("held"):
            log("%s: the corrected attempt was measured as held; ignoring the "
                "later error %r" % (tag, exc))
            return out
        log("%s: the corrected attempt raised (%r); keeping what was measured"
            % (tag, exc))
        return out


# ==========================================================================
# pre-grasp gates
# ==========================================================================
def screen_payload(ranked, cup, tag, max_candidates):
    """Screen input from the ranked candidates, the cup cloud and a real IK probe."""
    budget = int(min(len(ranked), max(3, int(max_candidates) + 2)))
    cands = []
    for i in range(budget):
        cand = ranked[i]
        probe = None
        try:
            target = call("%s:probe%d" % (tag, i), solve_ik,
                          np.asarray(cand["g_pos"], dtype=float),
                          xyzw_to_wxyz(cand["g_q"]), 0, include_lift=True)
            probe = "found" if flat(target, 20) is not None else "not_found"
        except Exception:
            probe = None
        cands.append({"pregrasp_position": _json_vec(cand["pregrasp"][0], 3),
                      "pregrasp_quaternion_xyzw": _json_vec(cand["pregrasp"][1], 4),
                      "grasp_position": _json_vec(cand["g_pos"], 3),
                      "grasp_quaternion_xyzw": _json_vec(cand["g_q"], 4),
                      "ik_probe": probe})
    gaps = []
    for item in cands:
        if item["pregrasp_position"] is not None and item["grasp_position"] is not None:
            gaps.append(float(np.linalg.norm(
                np.asarray(item["pregrasp_position"], dtype=float)
                - np.asarray(item["grasp_position"], dtype=float))))
    if not gaps:
        return None
    return {"candidates": cands,
            "object_points": _json_points(cup.get("pts")),
            "object_extent_m": _json_vec(cup.get("extent"), 3),
            "joint_positions": _json_vec(joints_now(), 20),
            "approach_offset_m": float(np.median(np.asarray(gaps, dtype=float)))}


def consume_screen(out, payload, ranked, tag):
    """Order attempts from the screen decisions; demoted candidates are not driven."""
    sent = len(payload.get("candidates") or [])
    records = out.get("candidates") if isinstance(out, dict) else None
    if not isinstance(records, list):
        log("%s: grasp screen returned no per-candidate records (%s); keeping the "
            "sampled ranking" % (tag, _brief(out)))
        return list(range(len(ranked)))
    keys = {}
    why = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        index = rec.get("index")
        if not isinstance(index, int) or index < 0 or index >= sent:
            continue
        status = rec.get("status")
        contact = rec.get("predicted_contact")
        if status == "not_executable":
            key = 4
        elif contact == "bilateral":
            key = 0
        elif status == "executable":
            key = 1
        else:
            key = 2
        keys[index] = key
        why[index] = (status, contact, rec.get("reason"))
    if not keys:
        log("%s: grasp screen records matched no candidate; keeping the sampled ranking"
            % tag)
        return list(range(len(ranked)))
    order = sorted([i for i in range(sent) if i in keys], key=lambda i: (keys[i], i))
    order += [i for i in range(sent) if i not in keys]
    order += list(range(sent, len(ranked)))
    headroom = out.get("lift_headroom_m") if isinstance(out, dict) else None
    log("%s: grasp screen order %s status/contact/reason %s lift_headroom %s"
        % (tag, order, [why.get(i) for i in order if i in why], _brief(headroom)))
    keep = [i for i in order if keys.get(i, 0) < 4]
    dropped = [i for i in order if keys.get(i, 0) == 4]
    if dropped:
        log("%s: grasp screen demoted candidates %s as not_executable; not driving them"
            % (tag, dropped))
    if not keep:
        log("%s: grasp screen rejected every screened candidate; falling back to the "
            "sampled ranking" % tag)
        return list(range(len(ranked)))
    return keep


def w05_payload(ranked, cup, budget):
    """Feasibility-gate input: the exact pairs, the measured state and the cloud."""
    cands = []
    for i in range(min(len(ranked), max(1, int(budget)))):
        cand = ranked[i]
        pre = cand.get("pregrasp")
        pre_pos = pre_quat = None
        if isinstance(pre, (tuple, list)) and len(pre) >= 2:
            pre_pos = _json_vec(pre[0], 3)
            pre_quat = _json_vec(pre[1], 4)
        cands.append({"candidate_index": int(i),
                      "pregrasp_position_m": pre_pos,
                      "pregrasp_quaternion_xyzw": pre_quat,
                      "grasp_position_m": _json_vec(cand.get("g_pos"), 3),
                      "grasp_quaternion_xyzw": _json_vec(cand.get("g_q"), 4)})
    if not cands:
        return None
    pos, _q = tcp_now(0)
    return {"candidates": cands,
            "joints_20d": _json_vec(joints_now(), 20),
            "current_tcp_position_m": _json_vec(pos, 3),
            "object_points": _json_points(cup.get("pts")),
            "joint4_index": int(J4_INDEX),
            "joint4_bounds_m": [float(J4_BOUNDS[0]), float(J4_BOUNDS[1])],
            "postgrasp_lift_m": float(POSTGRASP_LIFT_M),
            "finger_span_max_m": FINGER_SPAN_MAX_M,
            "orientation_tolerance_rad": float(ORIENT_TOL_RAD),
            "transverse_tolerance_m": float(TRANSVERSE_TOL_M),
            "joint4_margin_tolerance_m": float(J4_MARGIN_TOL_M),
            "grasp_plane_slab_m": float(GRASP_PLANE_SLAB_M),
            "step_budget_steps": int(MOVE_STEP_BUDGET)}


def read_w05(out, tag):
    """Frozen feasibility-gate output -> tier per candidate; text is not parsed."""
    state = {"usable": False, "keys": {}, "drop": [], "unknown": [],
             "travel": None, "upper": None}
    if not isinstance(out, dict):
        log("%s: pre-grasp gate returned %s; keeping the inherited order"
            % (tag, _brief(out)))
        return state
    recs = out.get("candidates")
    if not isinstance(recs, list) or not recs:
        log("%s: pre-grasp gate returned no per-candidate records; keeping the "
            "inherited order" % tag)
        return state
    state["travel"] = _finite_float(out.get("joint4_travel_remaining_m"))
    upper = out.get("joint4_at_upper_bound")
    state["upper"] = upper if isinstance(upper, bool) else None
    for rec in recs:
        if not isinstance(rec, dict):
            continue
        idx = rec.get("candidate_index")
        if not isinstance(idx, int) or idx < 0:
            continue
        status = rec.get("approach_status")
        limit = rec.get("binding_limitation")
        short = _finite_float(rec.get("joint4_shortfall_m"))
        span = _finite_float(rec.get("closing_span_shortfall_m"))
        drop = False
        if status == "realizable":
            tier = 0
        elif status == "unknown":
            tier = 1
            state["unknown"].append(idx)
        elif limit == "closing_span_exceeded":
            tier = 3
            drop = True
        else:
            tier = 2
        state["keys"][idx] = {"tier": tier,
                             "short": short if short is not None else 1.0e9,
                             "span": span if span is not None else 0.0,
                             "limit": limit}
        if drop:
            state["drop"].append(idx)
    state["usable"] = bool(state["keys"])
    log("%s: pre-grasp gate joint4 travel %s at_upper_bound %s verdicts %s"
        % (tag, _brief(state["travel"]), _brief(state["upper"]),
           [(i, state["keys"][i]["tier"], state["keys"][i]["limit"])
            for i in sorted(state["keys"])]))
    return state


def apply_w05(state, order, tag):
    """Merge the feasibility tiers into the attempt order; unknown keeps its slot."""
    order = list(order)
    if not state.get("usable"):
        return order
    if not CONFIG.get("gate_drive"):
        log("%s: the pre-grasp gate is advisory in this program; keeping order %s"
            % (tag, order))
        return order
    position = {}
    for slot, idx in enumerate(order):
        position[idx] = slot
    keep = [i for i in order if i in state["keys"] and i not in state["drop"]]
    unpriced = [i for i in order if i not in state["keys"]]
    dropped = [i for i in order if i in state["drop"]]
    if not keep:
        log("%s: the gate removed every reported candidate; keeping the inherited "
            "order %s" % (tag, order))
        return order
    keep.sort(key=lambda i: (state["keys"][i]["tier"], position.get(i, 0)))
    new = keep + unpriced + dropped
    if new != order:
        log("%s: gate order %s -> %s (not driven: %s)" % (tag, order, new, dropped))
    else:
        log("%s: the gate kept the order %s" % (tag, new))
    return new


# ===========================================================================
# A4 composition: strategy switches and name reconciliation
#
# The sections above are the round-best pipeline.  The block below only makes
# sure that every name this tail uses exists exactly once, and that each
# strategy switch is read from CONFIG at call time, so a variant is one CONFIG
# line rather than a fork of the pipeline.  `cfg` answers with the declared
# default for a missing or null key; no switch is ever inferred from a reason
# string and a missing number is never read as zero.
# ===========================================================================
def _mod(name, default):
    return globals()[name] if name in globals() else default


CONFIG = _mod("CONFIG", {})
if not isinstance(CONFIG, dict):
    CONFIG = {}


def cfg(name, default):
    table = globals().get("CONFIG")
    if not isinstance(table, dict):
        return default
    value = table.get(name, default)
    return default if value is None else value


HALT = _mod("HALT", [False])
TOOLS = _mod("TOOLS", [None])
ACTIVE_SCOPE = _mod("ACTIVE_SCOPE", [None])
MEASURED_RISE = _mod("MEASURED_RISE", [None])
DIAG_CALL = _mod("DIAG_CALL", [0])
DIAG_FAILED_AIMS = _mod("DIAG_FAILED_AIMS", [])
JOINT_GUARD = _mod("JOINT_GUARD", [1.0])

W05_ALIAS = _mod("W05_ALIAS", "trial_w05_p01")
SCREEN_ALIAS = _mod("SCREEN_ALIAS", "trial_w01_p02")
DIAG_ALIAS = _mod("DIAG_ALIAS", "trial_w03_p01")
P02_ALIAS = globals().get("P02_ALIAS", SCREEN_ALIAS)
P03_ALIAS = globals().get("P03_ALIAS", DIAG_ALIAS)

T_RETRY_LATEST_S = _mod("T_RETRY_LATEST_S", 115.0)
T_GRASP_END_S = _mod("T_GRASP_END_S", 175.0)
T_CARRY_END_S = _mod("T_CARRY_END_S", 250.0)
T_RECOVERY_GRASP_LATEST_S = _mod("T_RECOVERY_GRASP_LATEST_S", 135.0)
T_RECOVERY_PLACE_LATEST_S = _mod("T_RECOVERY_PLACE_LATEST_S", 205.0)
T_RECOVERY_DROP_LATEST_S = _mod("T_RECOVERY_DROP_LATEST_S", 232.0)
T_RECOVERY_END_S = _mod("T_RECOVERY_END_S", 246.0)
LIFT_MAX_M = _mod("LIFT_MAX_M", 0.46)
DIAG_LIFT_M = _mod("DIAG_LIFT_M", 0.10)
DIAG_J4_BOUNDS = _mod("DIAG_J4_BOUNDS", [0.0, 0.46])
DIAG_HOLD_THRESHOLD_M = _mod("DIAG_HOLD_THRESHOLD_M", 0.030)
DIAG_RETRY_LATEST_S = _mod("DIAG_RETRY_LATEST_S", 150.0)
RAISED_RETRY_DZ_M = _mod("RAISED_RETRY_DZ_M", 0.015)
STUCK_RETREAT_M = _mod("STUCK_RETREAT_M", 0.050)

# the joint4 regime in which every recorded hold occurred (metres of prismatic
# travel, not a TCP height); used only by the pre-grasp re-seat switch
PRESEAT_J4_M = 0.35


# ===========================================================================
# motion primitives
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


# ===========================================================================
# destination geometry and the insert step
# ===========================================================================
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


def insert_expect(goal, base, yaw):
    """Expected forward travel of one insert step, measured in the robot frame."""
    here, _q = tcp_now(0)
    if here is None or base is None or yaw is None:
        return None
    f_goal, _l_goal = base_frame_xy(goal, base, yaw)
    f_now, _l_now = base_frame_xy(here, base, yaw)
    return float(f_goal - f_now)


def fixed_insert_step(goal, quat, label, allow_retry=True):
    """The inherited insert step: joint rung then move_hand, judged by advance.

    A refused aim is not re-issued identically.  With `insert_retreat` on, the
    TCP is first backed off along the approach axis and the aim is then driven
    once from that retreated pose; if that also makes no measured progress the
    step reports failure so the place phase can change the approach instead of
    repeating the same motion.
    """
    base, yaw = base_pose()
    expect = insert_expect(goal, base, yaw)
    if tcp_move(goal, quat, label, expected_m=expect):
        return True
    if HALT[0] or not allow_retry:
        log("%s: no forward progress at this aim (%s m expected)"
            % (label, "n/a" if expect is None else "%.3f" % expect))
        return False
    if cfg("insert_retreat", True):
        here, _q = tcp_now(0)
        nb, ny = base_pose()
        if here is not None and nb is not None and ny is not None:
            f_here, l_here = base_frame_xy(here, nb, ny)
            back_xy = from_base(nb, ny, f_here - float(STUCK_RETREAT_M), l_here)
            back = np.array([back_xy[0], back_xy[1], float(here[2])], dtype=float)
            moved = tcp_move(back, orientation_now(quat), label + "-retreat",
                             expected_m=float(STUCK_RETREAT_M))
            log("%s: retreat %.3f m for a fresh approach: moved=%s"
                % (label, float(STUCK_RETREAT_M), moved))
            if not HALT[0]:
                base, yaw = base_pose()
                expect = insert_expect(goal, base, yaw)
                if tcp_move(goal, orientation_now(quat), label + "-retry",
                            expected_m=expect):
                    return True
                log("%s: the same aim still makes no progress from the retreated "
                    "pose" % label)
                return False
            return False
    log("%s: retrying the same aim once" % label)
    return bool(tcp_move(goal, orientation_now(quat), label + "-retry",
                         expected_m=expect))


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

    for j, inset_off in enumerate((0.02, inset)):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        # re-measure: a base adjustment moves the base, so the observed opening
        # is a different forward/lateral offset in the new robot frame
        nb, ny = base_pose()
        if nb is not None:
            base, yaw = nb, ny
        else:
            log("insert%d: base pose unreadable here; judging in the last measured frame"
                % (j + 1))
        fresh = cabinet_geometry(cloud_pts)
        if fresh is not None:
            for key in ("f_front", "l_c", "l_open_lo", "l_open_hi"):
                geom[key] = fresh[key]
        here, _q = tcp_now(0)
        if base is None or here is None:
            break
        f_goal = geom["f_front"] + inset_off
        f_now, _l_now = base_frame_xy(here, base, yaw)
        expect = f_goal - f_now
        if expect <= 0.006:
            continue
        xy = from_base(base, yaw, f_goal, geom["l_c"])
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        qq = orientation_now(q)
        reached = fixed_insert_step(goal, qq, "insert%d" % (j + 1))
        if reached:
            continue
        if HALT[0]:
            break
        if cfg("raised_retry", True) and elapsed() <= T_CARRY_END_S:
            head = op_hi - (cross_bottom + float(RAISED_RETRY_DZ_M)) - cup_h
            if head >= 0.010:
                goal_up = np.array([xy[0], xy[1], z_cross + float(RAISED_RETRY_DZ_M)],
                                   dtype=float)
                log("insert%d: no progress at the sill height; retrying %.3f m "
                    "higher (opening headroom left %.3f m)"
                    % (j + 1, float(RAISED_RETRY_DZ_M), head))
                reached = fixed_insert_step(goal_up, orientation_now(q),
                                            "insert%d-lift" % (j + 1))
                if reached:
                    continue
            else:
                log("insert%d: no opening headroom for a raised retry (%.3f m)"
                    % (j + 1, head))
        log("insert%d: the insertion could not be completed" % (j + 1))
        break

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable before the final descent; keeping hold")
        return False
    if not lower_to(z_rest, orientation_now(q), "lower"):
        log("place: could not lower onto the observed interior floor; releasing from here")

    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable at the release check; keeping hold")
        return False
    # a base adjustment may have moved the base: judge the release point in the
    # current robot frame and against the current opening estimate
    nb, ny = base_pose()
    if nb is not None:
        base, yaw = nb, ny
    else:
        log("place: base pose unreadable at the release check; judging in the last "
            "measured robot frame")
    fresh = cabinet_geometry(cloud_pts)
    if fresh is not None:
        for key in ("f_front", "l_c", "l_open_lo", "l_open_hi"):
            geom[key] = fresh[key]
    if base is None:
        log("place: no measured base frame at all; keeping hold")
        return False
    l_c = geom["l_c"]
    half_w = 0.5 * max(0.0, geom["l_open_hi"] - geom["l_open_lo"])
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
    want = float(min(float(LIFT_MAX_M), j4 + max(0.0, float(need_m))))
    if want <= j4 + 0.004:
        log("recovery: joint4 %.3f m is already at the lift limit %.2f m"
            % (j4, float(LIFT_MAX_M)))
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
        nb, ny = base_pose()
        if nb is not None:
            base, yaw = nb, ny
        here, _q = tcp_now(0)
        if base is None or here is None:
            return False
        f_now, _l = base_frame_xy(here, base, yaw)
        expect = float(f_goal - f_now)
        if expect <= 0.008:
            continue
        xy = from_base(base, yaw, f_goal, g["l_c"])
        goal = np.array([xy[0], xy[1], z_cross], dtype=float)
        reached = fixed_insert_step(goal, orientation_now(q),
                                    "recovery-insert%d" % (j + 1),
                                    allow_retry=False)
        if not reached:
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


def _bind_public_api(public):
    """Expose the frozen public business methods to this module body."""
    bound = 0
    try:
        names = dir(public)
    except Exception:
        return bound
    for name in names:
        if name.startswith("_"):
            continue
        try:
            value = getattr(public, name)
        except Exception:
            continue
        globals()[name] = value
        bound += 1
    return bound


# ===========================================================================
# pre-grasp decisions: screen order and the realizability gate order
#
# Two independent queries decide, in this order, which sampled aim is driven:
#
#   the realizability gate (p01 of this round) answers per candidate whether the
#       exact pregrasp/grasp pair and closing fit the measured joint4/TCP/cloud
#       state, with a binding limitation and per-field unavailability.  Only its
#       published enums and numbers move a candidate: `realizable` first,
#       `unknown` kept distinct and never promoted, an unrealizable candidate
#       whose binding limitation is the closing span demoted to the back, and a
#       candidate carrying a measured joint4 shortfall sorted by that shortfall;
#   the grasp screen then re-orders the surviving candidates by executability.
#
# Both consumers are consulted inside one effect scope, and the grasp attempts
# they order are driven inside that same scope.  An unusable, partial or
# non-permutation answer never removes a candidate and never becomes a pass: the
# inherited order is kept and the note says why.
# ===========================================================================
def screen_order(consume, out, payload, ranked, tag):
    """The screened verdict -> a complete candidate order, else the inherited one."""
    try:
        res = consume(out, payload, ranked, tag)
    except Exception as exc:
        log("%s: the screened verdict was unusable (%r); keeping the inherited "
            "order" % (tag, exc))
        return list(range(len(ranked))), "unusable"
    if isinstance(res, tuple) and res:
        res = res[0]
    if isinstance(res, (list, tuple)) and res and all(
            isinstance(x, int) and not isinstance(x, bool) for x in res):
        order = [int(x) for x in res]
        if sorted(order) == list(range(len(ranked))):
            return order, "screened"
    log("%s: the screened verdict did not yield a complete order; keeping the "
        "inherited order" % tag)
    return list(range(len(ranked))), "no order"


def gate_order(scope, ranked, cup, tag, limit):
    """Ask the realizability gate which sampled aim to try first.

    Returns the re-ordered candidate list (never shorter or longer than the
    input) and a note for the log.  The order comes from the published enum and
    number fields; reason text is never parsed, a null field keeps its own
    reason and is never read as zero, and a gate whose answer is missing, partial
    or not a permutation leaves the inherited order in place.
    """
    if not cfg("w05_gate", True):
        return list(ranked), "gate off"
    build = globals().get("w05_payload")
    read = globals().get("read_w05")
    reorder = globals().get("apply_w05")
    if scope is None or not (callable(build) and callable(read) and callable(reorder)):
        log("%s: the realizability gate has no usable consumer; keeping the "
            "inherited order" % tag)
        return list(ranked), "gate unavailable"
    try:
        payload = build(list(ranked), cup, tag, limit)
    except Exception as exc:
        log("%s: the realizability payload could not be built (%r)" % (tag, exc))
        return list(ranked), "payload unavailable"
    if not isinstance(payload, dict):
        log("%s: no realizability payload; keeping the inherited order" % tag)
        return list(ranked), "no payload"
    try:
        raw = scope.call(W05_ALIAS, inputs=payload)
    except Exception as exc:
        log("%s: the realizability gate failed (%r); keeping the inherited order"
            % (tag, exc))
        return list(ranked), "gate call failed"
    try:
        decision = read(raw, tag)
    except Exception as exc:
        log("%s: the realizability verdict was unreadable (%r); keeping the "
            "inherited order" % (tag, exc))
        return list(ranked), "verdict unreadable"
    if not isinstance(decision, dict):
        log("%s: no realizability verdict; keeping the inherited order" % tag)
        return list(ranked), "no verdict"
    if not bool(cfg("gate_drive", True)):
        log("%s: the realizability verdict is advisory here (%s); the inherited "
            "order is driven" % (tag, _brief(decision.get("note"))))
        return list(ranked), "advisory"
    try:
        ans = reorder(decision, list(ranked), tag)
    except Exception as exc:
        log("%s: the gate order could not be applied (%r); keeping the inherited "
            "order" % (tag, exc))
        return list(ranked), "order unavailable"
    if isinstance(ans, tuple) and ans:
        ans = ans[0]
    note = "gated: %s" % _brief(decision.get("note"))
    if isinstance(ans, (list, tuple)) and len(ans) == len(ranked):
        if all(isinstance(x, int) and not isinstance(x, bool) for x in ans):
            order = [int(x) for x in ans]
            if sorted(order) == list(range(len(ranked))):
                return [ranked[i] for i in order], note
        if all(isinstance(x, dict) for x in ans):
            by_id = {}
            for c in ranked:
                by_id[id(c)] = c
            if all(id(x) in by_id for x in ans):
                return [by_id[id(x)] for x in ans], note
    log("%s: the gate order was not a permutation of the sampled candidates; "
        "keeping the inherited order" % tag)
    return list(ranked), "order unusable"


def _attempt_loop(ranked, cup, tag, max_candidates):
    """Try up to max_candidates in the given order; only a verified hold counts.

    After a failed attempt the diagnosis classifies that failure and either
    supplies the corrected pair to drive, demotes the aim, or defers to the next
    ranked candidate; every branch keeps the inherited ordering as the fallback,
    and no branch treats a missing number as a pass.
    """
    calib = []
    corrected_used = False
    skipped = []
    diag_on = bool(cfg("diag", True))
    for k, cand in enumerate(ranked[:max_candidates]):
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, k + 1))
            break
        if diag_on and diag_aim_seen(cand.get("g_pos")):
            log("%s attempt %d: idx %s repeats an aim the diagnosis already refused "
                "unchanged; not driving it" % (tag, k + 1, cand.get("idx")))
            skipped.append(cand.get("idx"))
            continue
        res = call("%s:grasp%d" % (tag, k),
                   grasp_object, cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                   cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, k))
        rise = MEASURED_RISE[0]
        log("%s attempt %d: idx %s z %.3f dxy %.3f down %+.2f -> held=%s (%s)"
            % (tag, k + 1, cand["idx"], float(cand["g_pos"][2]), cand["dxy"],
               float(cand["down"]), held, why))
        if held:
            return res, cand, True, why
        if (not diag_on) or HALT[0]:
            continue
        outcome = diagnose_attempt(res, cand, cup, "%s:%d" % (tag, k), calib,
                                   allow_retry=not corrected_used)
        cls = outcome.get("failure_class")
        if rise is not None and cls is not None:
            # the measured rise of this attempt is the calibration sample the
            # next diagnosis of the same class rescales onto the commanded lift
            calib.append({"failure_class": cls, "lift_rise_m": float(rise),
                          "lift_rise_sigma_m": None,
                          "lift_distance_m": float(DIAG_LIFT_M)})
        if outcome.get("used_retry"):
            corrected_used = True
        if outcome.get("held"):
            log("%s attempt %d: the corrected %s aim held (%s)"
                % (tag, k + 1, cls, _brief(outcome.get("why"))))
            return outcome["res"], outcome["cand"], True, outcome["why"]
        action = outcome.get("action")
        if action == "demote":
            aim = arr3(cand.get("g_pos"))
            if aim is not None:
                DIAG_FAILED_AIMS.append((int(DIAG_CALL[0]), aim))
                del DIAG_FAILED_AIMS[:-16]
            log("%s attempt %d: the diagnosis demoted that aim (%s)"
                % (tag, k + 1, _brief(outcome.get("why"))))
        elif action in ("joint4_blocked", "low_margin"):
            log("%s attempt %d: the diagnosis blocks a blind retry of that aim (%s)"
                % (tag, k + 1, _brief(outcome.get("why"))))
    if skipped:
        log("%s: skipped %s previously refused aim(s)" % (tag, skipped))
    return None, None, False, "no verified hold"


def attempt_grasp(cup, tag, max_candidates=3):
    """Sample from the current view, rank, gate, screen, then try."""
    DIAG_CALL[0] = int(DIAG_CALL[0]) + 1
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
    tools = TOOLS[0]
    want_gate = bool(cfg("w05_gate", True))
    want_screen = bool(cfg("screen", True))
    if tools is None or not (want_gate or want_screen):
        log("%s: no generated pre-grasp query is switched on" % tag)
        return _attempt_loop(ranked, cup, tag, max_candidates)
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("%s: no public observation for the pre-grasp checks (%r)" % (tag, exc))
        return _attempt_loop(ranked, cup, tag, max_candidates)
    build = globals().get("screen_payload")
    consume = globals().get("consume_screen")
    drove = False
    try:
        with tools.effect(context) as scope:
            # (1) the realizability gate decides which sampled aim is tried first
            try:
                ranked, gate_note = gate_order(scope, ranked, cup, tag, max_candidates)
            except Exception as exc:
                gate_note = "dropped (%r)" % (exc,)
            log("%s: realizability gate -> %s" % (tag, gate_note))
            # (2) the screen re-orders the surviving candidates by executability
            order = list(range(len(ranked)))
            payload = None
            if want_screen and callable(build) and callable(consume):
                try:
                    payload = build(ranked, cup, tag, max_candidates)
                except Exception as exc:
                    log("%s: no grasp screen payload (%r)" % (tag, exc))
                    payload = None
            if isinstance(payload, dict):
                try:
                    out = scope.call(P02_ALIAS, inputs=payload)
                    order, screen_note = screen_order(consume, out, payload, ranked, tag)
                except Exception as exc:
                    log("%s: the grasp screen failed (%r)" % (tag, exc))
                    order, screen_note = list(range(len(ranked))), "unavailable"
                log("%s: grasp screen -> %s" % (tag, screen_note))
            else:
                log("%s: no grasp screen query; keeping the current order" % tag)
            # (3) the real grasp attempts are the actions these decisions are about,
            # so they stay inside the same effect scope
            ACTIVE_SCOPE[0] = scope
            drove = True
            try:
                return _attempt_loop([ranked[i] for i in order], cup, tag,
                                     max_candidates)
            finally:
                ACTIVE_SCOPE[0] = None
    except Exception as exc:
        if not drove:
            log("%s: no effect scope for the pre-grasp checks (%r); keeping the "
                "sampled ranking" % (tag, exc))
            return _attempt_loop(ranked, cup, tag, max_candidates)
        log("%s: the grasp loop raised %r after motion started" % (tag, exc))
        in_hand = call(tag + ":in-hand-error", check_object_in_hand, 0)
        return None, None, bool(in_hand), "grasp loop raised"


def run_task(public, tools):
    """Put the orange cup into the open cabinet."""
    globals()["T0"] = time.time()
    HALT[0] = False
    JOINT_GUARD[0] = 1.0
    TOOLS[0] = tools
    ACTIVE_SCOPE[0] = None
    MEASURED_RISE[0] = None
    DIAG_CALL[0] = 0
    del DIAG_FAILED_AIMS[:]
    log("public API bound: %d names" % _bind_public_api(public))
    log("strategy: screen %s, realizability gate %s (drive %s), attempt diagnosis "
        "%s / corrected retry by %.0f s, insert retreat %s, raised insert retry "
        "%s, pre-grasp lift re-seat %s"
        % ("on" if cfg("screen", True) else "off",
           "on" if cfg("w05_gate", True) else "off",
           "on" if cfg("gate_drive", True) else "advisory",
           "on" if cfg("diag", True) else "off", float(DIAG_RETRY_LATEST_S),
           "on" if cfg("insert_retreat", True) else "off",
           "on" if cfg("raised_retry", True) else "off",
           "on" if cfg("preseat_lift", False) else "off"))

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
    # phase 1b - optional pre-grasp lift re-seat (strategy switch `preseat_lift`)
    # ===========================================================================
    if cup is not None and bool(cfg("preseat_lift", False)) and not HALT[0]:
        call("preseat:retract", goto_home_joint_position, 0)
        cur_j = joints_now()
        if cur_j is None:
            log("preseat: joint state unreadable; keeping the current lift")
        elif float(cur_j[3]) > float(PRESEAT_J4_M) + 0.02:
            call("preseat:lift", move_lift, float(PRESEAT_J4_M), 240)
            after_j = joints_now()
            log("preseat: joint4 %.3f -> %s m (the recorded holds occurred at "
                "%.3f-0.40 m)"
                % (float(cur_j[3]),
                   "n/a" if after_j is None else "%.3f" % float(after_j[3]),
                   float(PRESEAT_J4_M)))
            obs_p = call("preseat:observe", get_env_observation)
            cup_p = None
            if isinstance(obs_p, (tuple, list)) and len(obs_p) >= 2 and obs_p[0] is not None:
                cup_p = locate(CUP_PROMPTS, "cup@preseat", CUP_MAX_DIM_M,
                               MIN_CUP_POINTS, above_z=support_z, self_m=0.06)
            if cup_p is not None and float(np.linalg.norm(
                    cup_p["centre"][:2] - cup["centre"][:2])) <= 0.25:
                cup = cup_p
                log("preseat: cup re-detected at the same place; using the fresh model")
            else:
                log("preseat: keeping the earlier cup model (its world position is "
                    "unchanged and no conflicting detection was accepted)")
        else:
            log("preseat: joint4 %.3f m is already inside the recorded hold regime"
                % float(cur_j[3]))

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
    # recovery - only if the episode is still alive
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
                globals()["T_GRASP_END_S"] = max(
                    float(globals()["T_GRASP_END_S"]), 190.0)
                call("recovery:retract", goto_home_joint_position, 0)
                try:
                    cur_j = joints_now()
                    if cur_j is not None and float(cur_j[3]) > 0.40:
                        call("recovery:lift-seat", move_lift, 0.35, 240)
                        again_j = joints_now()
                        log("recovery: joint4 re-seated %.3f -> %s m for the extra grasp"
                            % (float(cur_j[3]),
                               "n/a" if again_j is None else "%.3f" % float(again_j[3])))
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
                    log("recovery grasp: the detected cup moved %.3f m from the start "
                        "model; skipped"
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
                            log("recovery cup model: bottom %.3f top %.3f height %.3f "
                                "grip %.3f" % (zb, zt, cup_h, grip_offset))
                        call("save:recovery-grasped", save_current_observation,
                             "recovery_grasped")

            # (b) hold the cup, raise the lift and insert it once more, deeper
            if moving and cab is not None and not terminated() \
                    and elapsed() < T_RECOVERY_PLACE_LATEST_S:
                lift_headroom(0.10)
                small_base_align(cab["pts"], gap=0.10, max_steps=4)
                if not (HALT[0] or elapsed() > T_RECOVERY_END_S):
                    if recovery_place(cab["pts"], grip_offset, cup_h):
                        placed = True
                        verified = verify_place(cab["pts"])
                        log("recovery place: released and checked (verified=%s)"
                            % verified)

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

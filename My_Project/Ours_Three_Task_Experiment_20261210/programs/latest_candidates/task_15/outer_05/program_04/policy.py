"""Lift2 policy - put the orange cup into the open cabinet.

Program 04 - program 02 with the placement decision moved to the other frozen
member of this task's tool pool.  The frozen problem for this task is the grasp
stage, and the placement version the incumbent declares was recorded with a
capability defect against it: the Pool's balanced-placement member (declared
here under its Pool alias pool_tool_01) returns a balanced maximin placement
inside the same declared gates where the incumbent's version saturates at its
0.060 m clearance top rung with 0.0 centering, which in 5 of 40 decoded calls
left less than the declared 0.020 m of observed material behind the fingertip
plane.  This folder therefore declares pool_tool_01 for the first decided grasp
(same five input fields, same normal / no_geometry branches, same consumer call
site - only the decision rule differs) and keeps program 02's new frozen trial_w05_p01
corrective retry: when the decided grasp is not retained, one corrective
TCP pair separated from that failed attempt by the declared margins (>= 10 deg or
>= 0.010 m), inside the declared 60 deg downward cone and 0.03..0.18 m standoff
band and directed by its recorded failure class, is executed before the
unchanged sampler/fallback ladder.  Both tool answers are re-validated here
(declared axes against the returned quaternion, downward cone, standoff band,
self-consistency, separation from the failed pose) before any motion and both
tools' rejections / missing observations leave the sampler ladder in charge.
The carry/insert chain, the disabled grasp-regime seating switch, the
joint-range / vertical-lift guards and the recovery pass are unchanged, so this
folder isolates the placement-decision revision (plus the retry it shares with
program 02) against the same physical pipeline.  A hold is still only ever this
policy's own verdict.

The physical pipeline is:

  0. observe, then localize the support / cup / cabinet with a prompt ladder plus
     geometric acceptance gates,
  1. planner-validated dock on the counter beside the cup, then re-observe and
     re-localize from the docked view (keep the pre-dock model when a fresh
     segmentation disagrees),
  2. obtain one admissible grasp and verify the hold from public feedback before
     anything is moved,
  3. re-derive the cabinet's front-opening geometry from its world cloud and the
     current base pose, raise the held cup to the insertion height while the base
     is still clear, translate the base so the opening sits in front of the cup,
     carry / insert through the front opening, lower onto the observed interior
     floor, release and withdraw,
  4. best-effort re-observation plus a single RESULT / SUMMARY log line,
  5. a bounded recovery pass only while the episode is still alive.

Every tool call goes through `call`, which turns a tool error into evidence and
latches on "motion is disabled after termination".  All motion phases are bounded
in wall clock.  Nothing here assumes a seed-specific coordinate: every pose is
derived from a segmented world cloud plus the freshly read base pose.
"""
API_NAMES = ('check_object_in_hand', 'get_current_eef_pose', 'get_current_joint_positions', 'get_env_observation', 'get_navigation_pose', 'get_object_pose', 'get_robot_position', 'get_room_context', 'goto_home_joint_position', 'grasp_object', 'move_hand', 'move_lift', 'move_to_joint_positions', 'navigate_relative', 'navigate_to_pose', 'open_gripper', 'point_prompt_molmo', 'sample_grasp_pose', 'save_current_observation', 'segment_sam3_point_prompt', 'segment_sam3_text_prompt', 'solve_ik')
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

# ---- program variant switches (this program folder) -------------------------
# USE_DECISION_TOOL: call this program's declared generated decision tool (the
#   decided-grasp capability) instead of ranking sampled proposals; the incumbent
#   sampler / fallback path stays available whenever the decision is refused or
#   its grasp is not retained.  A program that declares no generated tool keeps
#   this switch false and uses the sampler/fallback path only.
# SEAT_LIFT_BEFORE_GRASP: put the shared prismatic lift in the joint4 regime
#   (0.333..0.40 m) in which every recorded hold happened, instead of starting
#   the first attempt at the pose the episode opens in.
USE_DECISION_TOOL = True
SEAT_LIFT_BEFORE_GRASP = False
# RETRY_MAX_CORRECTIONS: how many failure-directed corrective retries one
#   grasp_attempt call may execute (0 disables the retry tool entirely).
# CORRECT_AFTER_SAMPLER: also replace the sampler ladder's fresh re-plans with
#   those corrections instead of only correcting the decided grasp.
RETRY_MAX_CORRECTIONS = 1
CORRECT_AFTER_SAMPLER = False

# ---- carried-cup transport (this program folder) ---------------------------
# TRANSPORT_MODE selects how the held cup is carried to and through the observed
# opening.  "base_lift" keeps the grasp configuration and moves the cup with the
# base and the shared prismatic lift, so the carried phase asks for no Cartesian
# arm plan at all; "arm" keeps the incumbent arm-based carry/insert chain.
# Recorded carried-cup failures were arm-side (solve_ik infeasible, or a CuRobo
# start state outside the hard joint range) while both recorded task successes
# ended the episode with the base still translating toward the opening.
TRANSPORT_MODE = "arm"
BASE_APPROACH_GAP_M = 0.12
BASE_CREEP_M = 0.035
BASE_CREEP_MAX = 6
CARRY_HOP_M = 0.14
CARRY_HOPS = 6
LIFT_MIN_M = 0.0
LIFT_ARM_LIMIT_RAD = 3.00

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


def joint_state_sane(cur, margin=0.0):
    """Is the measured joint vector inside the hard range hypothesis?

    Joint 3 is the shared prismatic lift, joints 4..9 the left arm.  A start
    state outside that range is what makes CuRobo refuse every later plan
    ("start state exceeds hard joint hard limits"), so it is checked before each
    IK call instead of being discovered from a failed plan.
    """
    if cur is None:
        return False
    j4 = float(cur[3])
    if not np.isfinite(j4) or j4 < LIFT_MIN_M - margin or j4 > LIFT_MAX_M + margin:
        return False
    arm = np.asarray(cur[4:10], dtype=float)
    if not np.all(np.isfinite(arm)):
        return False
    return bool(float(np.max(np.abs(arm))) <= LIFT_ARM_LIMIT_RAD + margin)


def restore_joint_range(label):
    """Command the measured joint vector clipped back into the hard range.

    Only invoked when the *measured* state is already outside the range: every
    later IK / planner call fails from such a start state, so clipping it back is
    a recovery, and it is judged by the measured joint vector afterwards.
    """
    cur = joints_now()
    if cur is None:
        log("%s: joint state unreadable; hard range cannot be checked" % label)
        return False
    if joint_state_sane(cur):
        return True
    fixed = np.array(cur, dtype=float)
    fixed[3] = float(np.clip(fixed[3], LIFT_MIN_M + 0.002, LIFT_MAX_M))
    fixed[4:10] = np.clip(fixed[4:10], -LIFT_ARM_LIMIT_RAD, LIFT_ARM_LIMIT_RAD)
    log("%s: measured joints are outside the hard range (joint4 %.3f m, arm max "
        "%.2f rad); commanding them back inside"
        % (label, float(cur[3]), float(np.max(np.abs(np.asarray(cur[4:10], dtype=float))))))
    call(label + ":restore", move_to_joint_positions, fixed, 30, 12)
    after = joints_now()
    ok = joint_state_sane(after)
    log("%s: hard-range restore -> inside=%s (joint4 %s)"
        % (label, ok, "n/a" if after is None else "%.3f" % float(after[3])))
    return ok


def lift_tcp_to(goal_z, label, fallback_quat=None):
    """Vertical TCP change driven by the shared prismatic lift (no arm plan).

    The lift leaves the grasp configuration untouched, so it cannot produce the
    infeasible arm solutions that ended the recorded carried-cup phases.
    Acceptance is the measured TCP height change, never the commanded value.
    """
    here, _q = tcp_now(0)
    if here is None:
        log("%s: TCP unreadable; no lift change" % label)
        return False
    dz = float(here[2] - float(goal_z))
    if abs(dz) <= 0.006:
        return True
    cur = joints_now()
    if cur is not None:
        j4 = float(cur[3])
        want = float(np.clip(j4 - dz, LIFT_MIN_M + 0.005, LIFT_MAX_M))
        applied = float(j4 - want)
        if abs(applied) >= 0.005:
            call(label + ":lift", move_lift, want, 240)
            after, _aq = tcp_now(0)
            moved = 0.0 if after is None else float(here[2] - after[2])
            log("%s: lift rung joint4 %.3f -> %.3f m, TCP moved %+.3f m (asked %+.3f)"
                % (label, j4, want, -moved, dz))
            if moved * (1.0 if dz > 0 else -1.0) >= max(0.006, 0.5 * abs(dz)):
                return True
    q = orientation_now(fallback_quat)
    if q is None:
        log("%s: no readable orientation for the Cartesian fallback" % label)
        return False
    return tcp_move(np.array([float(here[0]), float(here[1]), float(goal_z)]), q,
                    label + ":cart", expected_m=abs(dz), allow_lift=False)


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
            "pos": arr3(out[0]), "quat_wxyz": flat(out[1], 4),
            "extent": extent, "n": len(pts)}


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
            "pos": arr3(out[0]), "quat_wxyz": flat(out[1], 4),
            "extent": extent, "n": len(pts)}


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
    """Execute the solve_ik target for `goal` directly; judge it by measured advance.

    Both ends of the plan are range-checked: a start state outside the hard joint
    range makes every CuRobo call fail, and a solution outside it would create
    such a state for the next step.
    """
    qw = xyzw_to_wxyz(q)
    if qw is None:
        return None
    cur = joints_now()
    if cur is not None and not joint_state_sane(cur):
        if not restore_joint_range(label):
            log("%s: the measured joint state is outside the hard range; "
                "not planning from it" % label)
            return None
    target = call(label + "-ik", solve_ik, goal, qw, 0, include_lift=True)
    tgt = flat(target, 20)
    if tgt is None:
        return None
    if not joint_state_sane(tgt, margin=0.02):
        log("%s: the IK solution leaves the hard joint range; refused" % label)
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
    cur_after = joints_now()
    if cur_after is not None and not joint_state_sane(cur_after):
        restore_joint_range(label + "-after")
    after, _aq = tcp_now(0)
    ok = step_ok(before, after, goal, expected_m)
    adv = 0.0 if (before is None or after is None) else float(np.linalg.norm(after - before))
    log("%s: joint rung advanced=%.3f accept=%s" % (label, adv, ok))
    return bool(ok)


def tcp_move(goal, quat, label, expected_m=None, allow_lift=True):
    """One Cartesian step: joint-space execution of the IK target first (a planner
    rejection is about the trajectory, not the goal), `move_hand` as the fallback.
    Neither return value decides the step; the measured TCP advance does.

    A step dominated by its vertical component is attempted with the shared
    prismatic lift first, because that needs no arm plan at all; the Cartesian
    rungs stay available whenever the lift cannot make the change."""
    goal = np.asarray(goal, dtype=float).reshape(3)
    q = orientation_now(quat)
    if q is None:
        log("%s: no readable orientation; not moving" % label)
        return False
    before, _bq = tcp_now(0)
    if allow_lift and before is not None and not HALT[0]:
        step = goal - np.asarray(before, dtype=float).reshape(3)
        dz = abs(float(step[2]))
        if dz >= 0.015 and dz >= 0.70 * float(np.linalg.norm(step[:2])):
            if lift_tcp_to(float(goal[2]), label + ":v", q):
                return True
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


def carry_to(goal, quat, label, hop=CARRY_HOP_M, max_hops=CARRY_HOPS):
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
    """Translate the base until the opening sits `gap` m in front of the held cup.

    The payload state is re-read after every base step: a reported loss of the
    held object stops the translation instead of driving on with a stale hold
    flag, because a base move that lost the payload cannot be undone."""
    moved_total = 0.0
    held_before = call("align:in-hand0", check_object_in_hand, 0)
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
        if held_before is True:
            held_after = call("align%d:in-hand" % (step + 1), check_object_in_hand, 0)
            if held_after is False:
                log("align %d: the payload is no longer reported in hand; "
                    "stopping base motion" % (step + 1))
                return False
        if gain < 0.008:
            log("align: base did not translate (asked forward %.3f, lateral %.3f)" % (fwd, lat))
            return False
    return False


def insert_plan(cloud_pts, grip_offset, cup_h):
    """One explicit insertion plan derived from the observed opening geometry.

    The cross height is half of the observed headroom above the release height
    (bounded), so the forward push happens where the arm still reaches and the
    remaining descent is left to joint4 instead of to a fully extended arm."""
    geom = cabinet_geometry(cloud_pts)
    if geom is None:
        return None
    lip = geom["op_lo"]
    floor = geom["floor_z"]
    if lip is None:
        lip = floor if floor is not None else geom["z_lo"] + 0.05
    if floor is None or floor > lip + 0.04 or floor < lip - 0.05:
        floor = lip
    op_hi = geom["op_hi"] if geom["op_hi"] is not None else geom["z_hi"]
    rest_bottom = max(floor, lip) + 0.004
    headroom = float(op_hi - rest_bottom - cup_h)
    clear = float(np.clip(0.5 * headroom, 0.004, 0.030))
    cross_bottom = max(floor, lip) + clear
    return {"geom": geom, "lip": float(lip), "floor": float(floor),
            "op_hi": float(op_hi), "rest_bottom": float(rest_bottom),
            "headroom": headroom, "clear": clear,
            "cross_bottom": float(cross_bottom),
            "z_cross": float(cross_bottom + float(grip_offset)),
            "z_rest": float(rest_bottom + float(grip_offset)),
            "cup_h": float(cup_h), "grip_offset": float(grip_offset)}


def prealign_height(cloud_pts, grip_offset, cup_h):
    """Move the held cup to the insertion height while the base is still clear.

    The recorded runs drove the base toward the cabinet with the payload still at
    the post-grasp height and then reported PAYLOAD_CONTACT_LOST, so the height
    change is made here, before the furniture is approached."""
    plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        return None
    here, _q = tcp_now(0)
    q = orientation_now(None)
    if here is None or q is None:
        log("prealign: TCP or orientation unreadable; staying at the current height")
        return plan
    dz = float(here[2] - plan["z_cross"])
    if abs(dz) <= 0.008:
        return plan
    goal = np.array([here[0], here[1], plan["z_cross"]], dtype=float)
    ok = tcp_move(goal, q, "prealign-z", expected_m=abs(dz))
    after, _aq = tcp_now(0)
    log("prealign: TCP z %.3f -> %s (asked %.3f, accepted=%s)"
        % (float(here[2]), "n/a" if after is None else "%.3f" % float(after[2]),
           plan["z_cross"], ok))
    return plan


def base_lift_place(cloud_pts, grip_offset, cup_h):
    """Carry the held cup with the base and the lift only, then release it inside.

    The recorded carried-cup failures are arm-side (an infeasible solve_ik, or a
    CuRobo start state outside the hard joint range), while both recorded task
    successes ended the episode with the base still translating toward the
    opening.  This rung therefore keeps the grasp configuration fixed and moves
    the cup with the actuators that need no arm plan:

      1. insertion height with the shared prismatic lift, while the base is clear,
      2. the opening centre in front of the held cup by payload-checked base
         translation,
      3. insertion by a short forward base creep through the observed front face,
      4. descent onto the observed interior height with the lift, then release.

    Every step is judged by measured TCP / base feedback and the re-read payload
    state; the arm-based insertion stays available as the caller's fallback.
    """
    plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        log("place: base+lift transport has no usable cabinet geometry")
        return False
    geom = plan["geom"]
    z_cross = float(plan["z_cross"])
    z_rest = float(plan["z_rest"])
    inset = float(np.clip(0.5 * geom["depth"], 0.045, 0.090))
    l_c = float(geom["l_c"])
    half_w = 0.5 * max(0.0, geom["l_open_hi"] - geom["l_open_lo"])
    here, _q = tcp_now(0)
    q = orientation_now(None)
    if here is None or q is None:
        log("place: base+lift transport has no readable TCP pose")
        return False
    log("place plan (base+lift): cross %.3f rest %.3f inset %.3f half-width %.3f"
        % (z_cross, z_rest, inset, half_w))
    if not lift_tcp_to(z_cross, "place:height", q):
        here2, _q2 = tcp_now(0)
        log("place: the lift rung did not reach the insertion height (TCP z %s); "
            "continuing from the reached height"
            % ("n/a" if here2 is None else "%.3f" % float(here2[2])))
    if not align_for_insert(cloud_pts, gap=BASE_APPROACH_GAP_M, max_steps=4):
        log("place: the base could not be aligned with the observed opening")
        return False
    target_f = float(geom["f_front"]) + 0.5 * inset
    for k in range(BASE_CREEP_MAX):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        here, _q = tcp_now(0)
        base, yaw = base_pose()
        if here is None or base is None:
            break
        f_here, l_here = base_frame_xy(here, base, yaw)
        resid_f = float(target_f - f_here)
        resid_l = float(l_c - l_here)
        log("place creep %d: held (%.3f, %+.3f) -> (%.3f, %+.3f), residual %.3f m"
            % (k + 1, f_here, l_here, target_f, l_c,
               math.hypot(resid_f, resid_l)))
        if resid_f <= 0.010 and abs(resid_l) <= 0.020:
            break
        fwd = float(np.clip(resid_f, -BASE_CREEP_M, BASE_CREEP_M))
        lat = float(np.clip(resid_l, -0.030, 0.030))
        if abs(fwd) < 0.004 and abs(lat) < 0.004:
            break
        before_tcp = np.asarray(here, dtype=float)
        res_b = call("place-creep%d" % (k + 1), navigate_relative,
                     forward_m=fwd, lateral_m=lat)
        if isinstance(res_b, dict):
            log("place creep %d: success=%s failure=%s"
                % (k + 1, res_b.get("success"), res_b.get("failure_code")))
            if res_b.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("place creep: payload contact lost; stopping base motion")
                return False
        held = call("place-creep%d:in-hand" % (k + 1), check_object_in_hand, 0)
        after_tcp, _aq = tcp_now(0)
        step = 0.0 if after_tcp is None else float(
            np.linalg.norm(np.asarray(after_tcp, dtype=float)[:2] - before_tcp[:2]))
        log("place creep %d: TCP moved %.3f m (asked %.3f), in_hand=%s"
            % (k + 1, step, math.hypot(fwd, lat), held))
        if held is False:
            log("place creep: the cup is no longer reported in hand; stopping")
            return False
        if step < 0.006:
            log("place creep: the base did not translate; stopping")
            break
    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable before the descent; keeping hold")
        return False
    if not lift_tcp_to(z_rest, "place:down", orientation_now(q)):
        log("place: the descent onto the observed interior height did not complete")
    here, _q = tcp_now(0)
    if here is None:
        log("place: TCP unreadable at the release check; keeping hold")
        return False
    base, yaw = base_pose()
    if base is None:
        log("place: no readable base pose at the release check")
        return False
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom_here = float(here[2]) - float(grip_offset)
    inside_f = f_here >= geom["f_front"] - 0.005
    inside_l = abs(l_here - l_c) <= max(0.030, half_w - 0.015)
    supported = bottom_here >= max(float(plan["floor"]), float(plan["lip"])) - 0.020
    log("release guard (base+lift): forward %.3f (face %.3f) lateral %.3f "
        "(centre %+.3f +- %.3f) cup bottom %.3f -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here,
           inside_f and inside_l and supported))
    if not (inside_f and inside_l and supported):
        log("place: holding the cup because the release point is not inside the "
            "observed opening")
        return False
    call("release", open_gripper, 0)
    call("place:withdraw", navigate_relative, forward_m=-0.10)
    return True


def carry_insert(cloud_pts, grip_offset, cup_h, plan=None):
    """Carry the held cup through the observed front opening and release it."""
    if TRANSPORT_MODE == "base_lift":
        try:
            if base_lift_place(cloud_pts, grip_offset, cup_h):
                return True
            log("place: the base+lift transport did not release the cup; "
                "using the arm-based insertion for the same aim")
        except Exception as exc:
            log("place: the base+lift transport raised %r; using the arm-based insertion"
                % (exc,))
    if plan is None:
        plan = insert_plan(cloud_pts, grip_offset, cup_h)
    if plan is None:
        log("place: no usable cabinet geometry")
        return False
    geom = plan["geom"]
    base, yaw = base_pose()
    if base is None:
        log("place: no readable base pose")
        return False
    lip = plan["lip"]
    floor = plan["floor"]
    op_hi = plan["op_hi"]
    rest_bottom = plan["rest_bottom"]
    cross_bottom = plan["cross_bottom"]
    z_cross = plan["z_cross"]
    z_rest = plan["z_rest"]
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
    if not carry_to(pre, q, "pre-place", hop=CARRY_HOP_M, max_hops=CARRY_HOPS):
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
    inside = bool(inside_f and inside_l and supported)
    log("release guard: forward %.3f (face %.3f) lateral %.3f (centre %+.3f +- %.3f) "
        "cup bottom %.3f (rest %.3f) -> inside=%s"
        % (f_here, geom["f_front"], l_here, l_c, half_w, bottom_here, rest_bottom,
           inside))
    if not inside and not HALT[0] and elapsed() < T_CARRY_END_S:
        # One payload-checked base nudge toward the observed opening.  This runs
        # only where the guard would otherwise refuse, so it cannot take a
        # release away; the payload state is re-read before and after it.
        resid_f = float(np.clip(geom["f_front"] + 0.5 * inset - f_here, -0.10, 0.10))
        resid_l = float(np.clip(l_c - l_here, -0.06, 0.06))
        if abs(resid_f) >= 0.006 or abs(resid_l) >= 0.006:
            held_now = call("place:nudge-in-hand0", check_object_in_hand, 0)
            res_b = call("place:nudge", navigate_relative,
                         forward_m=resid_f, lateral_m=resid_l)
            lost = (isinstance(res_b, dict)
                    and res_b.get("failure_code") == "PAYLOAD_CONTACT_LOST")
            held_after = call("place:nudge-in-hand", check_object_in_hand, 0)
            log("place nudge: forward %+.3f lateral %+.3f -> lost=%s held %s -> %s"
                % (resid_f, resid_l, lost, held_now, held_after))
            if not lost and held_after is not False:
                here2, _q2 = tcp_now(0)
                if here2 is not None:
                    here = here2
                    f_here, l_here = base_frame_xy(here, base, yaw)
                    bottom_here = float(here[2]) - float(grip_offset)
                    inside = bool(
                        f_here >= geom["f_front"] - 0.005
                        and abs(l_here - l_c) <= max(0.030, half_w - 0.015)
                        and bottom_here >= max(floor, lip) - 0.020)
                    log("release guard (after nudge): forward %.3f lateral %+.3f "
                        "bottom %.3f -> inside=%s"
                        % (f_here, l_here, bottom_here, inside))
    if not inside:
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
    if not carry_to(pre, q, "recovery-pre", hop=0.12, max_hops=5):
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
        if carry_to(goal, q, "recovery-drop", hop=0.12, max_hops=4):
            call("recovery-drop-release", open_gripper, 0)
            log("recovery drop: released the cup at forward %.3f m (face %.3f) "
                "with the bottom about %.3f m"
                % (g["f_front"] + f_off, g["f_front"], z_drop - grip_offset))
            return True
    log("recovery drop: the drop point could not be reached")
    return False


# ===========================================================================
# decided grasp (frozen generated tool) and the grasp-regime helpers
# ===========================================================================
DECIDE_ALIAS = "pool_tool_01"
DECIDE_STANDOFF_M = 0.08


def quat_xyzw_to_matrix(q):
    """Rotation matrix of an XYZW quaternion: its columns are the TCP +X/+Y/+Z."""
    quat = flat(q, 4)
    if quat is None:
        return None
    norm = float(np.linalg.norm(quat))
    if not np.isfinite(norm) or norm < 1e-9:
        return None
    x, y, z, w = (quat / norm).tolist()
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)],
        [2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)],
        [2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)],
    ], dtype=float)


def read_decision(out):
    """Decode one frozen output branch -> (candidate dict, note) or (None, note).

    The branch is chosen by the declared output schema (the presence of the
    declared pose fields versus the explicit status value), never by the wording
    of the rejection reason.  A normal branch whose declared +X/+Y axes disagree
    with its own TCP quaternion, or whose approach is not downward, is not an
    admissible decision for this task and is reported as unusable.
    """
    if not isinstance(out, dict):
        return None, "output is not an object"
    if str(out.get("status")) == "no_geometry":
        return None, ("rejection branch: %s" % (str(out.get("reason"))[:200],))
    g_pos = flat(out.get("grasp_position"), 3)
    g_q = flat(out.get("grasp_quaternion_xyzw"), 4)
    pre = flat(out.get("pregrasp_position"), 3)
    app = flat(out.get("approach_axis"), 3)
    clo = flat(out.get("closing_axis"), 3)
    if g_pos is None or g_q is None or pre is None or app is None or clo is None:
        return None, "normal branch is missing one of its declared pose fields"
    if not (np.all(np.isfinite(g_pos)) and np.all(np.isfinite(g_q))
            and np.all(np.isfinite(pre))):
        return None, "normal branch reports non-finite pose values"
    rot = quat_xyzw_to_matrix(g_q)
    if rot is None:
        return None, "normal branch quaternion is degenerate"
    na = float(np.linalg.norm(app))
    nc = float(np.linalg.norm(clo))
    if na < 1e-9 or nc < 1e-9:
        return None, "declared approach/closing axis is degenerate"
    app = app / na
    clo = clo / nc
    dx = float(np.dot(rot[:, 0], app))
    dy = float(np.dot(rot[:, 1], clo))
    if dx < 0.98 or dy < 0.98:
        return None, ("declared +X/+Y axes disagree with the returned TCP quaternion "
                      "(dot %.3f / %.3f)" % (dx, dy))
    if float(rot[2, 0]) > -0.2:
        return None, ("the returned TCP +X approach is not downward (z %+.3f)"
                      % float(rot[2, 0]))
    return ({"g_pos": g_pos, "g_q": g_q, "pre": pre, "app": app, "clo": clo,
             "standoff": out.get("pregrasp_standoff_m")},
            "normal branch (grasp z %.3f, approach z %+.3f, pregrasp z %.3f)"
            % (float(g_pos[2]), float(rot[2, 0]), float(pre[2])))


def candidate_grasp(tools, cup, tag, standoff=DECIDE_STANDOFF_M):
    """One decided grasp from the frozen tool, executed inside its effect scope.

    The tool inputs are the fields of a fresh public get_object_pose observation
    of the target (world cloud, visible OBB centre, published WXYZ orientation),
    the target label and the requested pregrasp standoff.  The effect context is
    captured right after that public read, and the scope stays open across the
    tool output, the schema-branch decision, the grasp_object execution and its
    hold checkpoint, so the effect window covers the action it decided.
    """
    if tools is None or not hasattr(tools, "effect") or not hasattr(tools, "latest_observation"):
        log("%s: no effect-scope runtime for the decided grasp; keeping the sampler path" % tag)
        return None, None, False, "no effect-scope runtime"
    if HALT[0] or elapsed() > T_GRASP_END_S:
        log("%s: decided grasp skipped (halted or past the grasp budget)" % tag)
        return None, None, False, "grasp budget"
    label = "orange cup"
    obs = call(tag + ":decide-observe", get_object_pose, label, True)
    if not isinstance(obs, (tuple, list)) or len(obs) < 4 or obs[0] is None:
        log("%s: no decision-point get_object_pose observation of %r; "
            "keeping the sampler path" % (tag, label))
        return None, None, False, "no decision-point observation"
    pts = finite_points(obs[3])
    centre = flat(obs[0], 3)
    quat_wxyz = flat(obs[1], 4)
    if pts is None or len(pts) < 8:
        log("%s: the decision-point segmentation has %s finite points, below the "
            "declared eight-point minimum; keeping the sampler path"
            % (tag, None if pts is None else len(pts)))
        return None, None, False, "decision cloud below the declared point minimum"
    if centre is None or quat_wxyz is None:
        log("%s: the decision-point OBB centre/orientation is unreadable; "
            "keeping the sampler path" % tag)
        return None, None, False, "unreadable decision OBB"
    qnorm = float(np.linalg.norm(quat_wxyz))
    if not np.isfinite(qnorm) or qnorm < 1e-9:
        log("%s: the decision-point WXYZ orientation is degenerate; "
            "keeping the sampler path" % tag)
        return None, None, False, "degenerate decision orientation"
    span = float(np.max(np.ptp(pts, axis=0)))
    if not np.isfinite(span) or span < 1e-6:
        log("%s: the decision-point cloud is numerically degenerate (span %.2e m); "
            "keeping the sampler path" % (tag, span))
        return None, None, False, "degenerate decision cloud"
    inputs = {"object_points": np.ascontiguousarray(pts, dtype=np.float64),
              "object_center_world": np.ascontiguousarray(centre, dtype=np.float64),
              "object_orientation_wxyz": np.ascontiguousarray(quat_wxyz, dtype=np.float64),
              "target_label": label,
              "pregrasp_standoff_m": float(standoff)}
    log("%s: decided-grasp inputs from %d measured points (span %.3f m), OBB centre %s, "
        "WXYZ %s, standoff %.3f m"
        % (tag, len(pts), span, np.round(centre, 3).tolist(),
           np.round(quat_wxyz, 3).tolist(), float(standoff)))
    context = tools.latest_observation()
    cand = None
    held = False
    why = "no decision output"
    res = None
    try:
        with tools.effect(context) as scope:
            out = scope.call(DECIDE_ALIAS, inputs=inputs)
            cand, note = read_decision(out)
            log("%s: decided grasp -> %s" % (tag, note))
            if cand is None:
                why = note
            else:
                ref_pts = finite_points(cup["pts"]) if cup is not None else None
                res = call(tag + ":grasp", grasp_object,
                           (cand["pre"], cand["g_q"]), (cand["g_pos"], cand["g_q"]),
                           label, 0)
                held, why = verify_hold(res, ref_pts if ref_pts is not None else pts, tag)
                log("%s: decided grasp executed at %.1f s -> held=%s (%s)"
                    % (tag, elapsed(), held, why))
    except Exception as exc:
        log("%s: the decided-grasp path raised %r; keeping the sampler path" % (tag, exc))
        return None, None, False, "decided grasp error"
    if held:
        return res, cand, True, "decided grasp: " + why
    return res, cand, False, "decided grasp not retained (%s)" % why


def seat_lift_for_grasp(target=0.35, above=0.40):
    """Put the shared prismatic lift in the regime that produced every held cup.

    Recorded evidence: every recorded first attempt started at joint4 ~0.451 m
    and failed to reach the grasp pose, while every verified hold happened with
    joint4 in 0.333..0.40 m.  The arm is retracted first so that the descent
    cannot drag an open gripper through the cup.
    """
    call("seat:retract", goto_home_joint_position, 0)
    cur = joints_now()
    if cur is None:
        log("seat: joint state unreadable; keeping the current lift height")
        return False
    j4 = float(cur[3])
    if j4 <= float(above):
        log("seat: joint4 %.3f m is already in the recorded hold regime" % j4)
        return True
    accepted = call("seat:lift", move_lift, float(target), 240)
    after = joints_now()
    j4b = None if after is None else float(after[3])
    log("seat: joint4 %.3f -> %s m (asked %.3f, accepted=%s)"
        % (j4, "n/a" if j4b is None else "%.3f" % j4b, float(target), accepted))
    if j4b is None:
        return bool(accepted)
    return abs(j4b - float(target)) <= 0.02


# ===========================================================================
# failure-directed corrective retry (frozen generated tool) and the grasp ladder
# ===========================================================================
# Recorded evidence for this task: over the 36 sampled executions the policy
# issues 141 distinct lift2.grasp_object attempts and only 18 of them succeed
# (PREGRASP_PLANNING_FAILED 56, GRASP_EXECUTION_FAILED 35,
# OBJECT_NOT_RETAINED_AFTER_LIFT 28); consecutive attempts on the same target
# differ by a median 17 deg of approach tilt and 0.014 m of grasp point, and
# near-identical retry pairs repeat the same failure code in 5 of 10 inspected
# pairs.  A retry that is a fresh full re-plan can therefore re-enter the failure
# mode it has just observed.  The declared retry decision tool is asked here for
# one corrective TCP pair that is separated from the attempt that just failed by
# the declared margins, stays inside the declared downward cone and standoff
# band, and is directed by that attempt's own recorded failure class and phase
# flags.  It is a pure geometric decision, so the verdict on the executed retry
# is still this policy's own hold check and nothing is claimed from the tool.
RETRY_ALIAS = "trial_w05_p01"
RETRY_LABEL = "orange cup"
RETRY_LABELS = ("orange cup", "cup")
RETRY_MIN_ORIENT_DEG = 10.0
RETRY_MIN_POS_M = 0.010
RETRY_CONE_DEG = 60.0
RETRY_STANDOFF_MIN_M = 0.03
RETRY_STANDOFF_MAX_M = 0.18
RETRY_LATEST_S = 140.0
RETRY_KINDS = ("tilt_shift", "roll_about_approach", "standoff_retreat",
               "lateral_shift", "approach_deepen")
# corrective retries already executed by the current grasp_attempt call
CORRECTION_BUDGET = [0]


def correction_available():
    return CORRECTION_BUDGET[0] < max(0, int(RETRY_MAX_CORRECTIONS))


def take_correction():
    CORRECTION_BUDGET[0] += 1
    return CORRECTION_BUDGET[0]


def phase_flag(res, name):
    """One returned phase flag as a strict bool, or None when it is not reported."""
    value = res.get(name) if isinstance(res, dict) else None
    return value if isinstance(value, bool) else None


def retry_label(cup):
    """The recorded object label of the localized cup, inside the declared set."""
    label = cup.get("prompt") if isinstance(cup, dict) else None
    if isinstance(label, str) and label.strip().lower() in RETRY_LABELS:
        return label.strip().lower()
    return RETRY_LABEL


def pregrasp_position_of(cand):
    """The pregrasp position of a candidate, whichever pair layout it uses."""
    if not isinstance(cand, dict):
        return None
    pre = cand.get("pregrasp")
    if pre is None:
        pre = cand.get("pre")
    pos = arr3(pre)
    if pos is None and isinstance(pre, (tuple, list)) and len(pre) >= 1:
        pos = arr3(pre[0])
    return pos


def retry_inputs(res, cand, label=RETRY_LABEL):
    """The public record of one failed grasp_object attempt -> retry-tool inputs.

    Every field is copied from that one attempt: the pose pair it was given, the
    failure class it returned and the four phase flags it returned.  A field the
    attempt did not report makes the record unusable - nothing is substituted -
    so a missing failure class refuses the retry instead of inventing an
    attribution for it.
    """
    if not isinstance(res, dict):
        return None, "the failed attempt returned no result object"
    code = res.get("failure_code")
    phase = res.get("failure_phase")
    if not isinstance(code, str) or not code.strip():
        return None, "the failed attempt reported no failure_code"
    if not isinstance(phase, str) or not phase.strip():
        return None, "the failed attempt reported no failure_phase"
    if not isinstance(cand, dict):
        return None, "the failed attempt's own pose pair is not available"
    g_pos = arr3(cand.get("g_pos"))
    g_q = flat(cand.get("g_q"), 4)
    pre_pos = pregrasp_position_of(cand)
    if g_pos is None or g_q is None or pre_pos is None:
        return None, "the failed attempt's pose pair is not readable"
    span = float(np.linalg.norm(g_pos - pre_pos))
    if not np.isfinite(span) or span <= 1e-6:
        return None, "the failed attempt's pregrasp/grasp pair is degenerate"
    flags = {}
    for name in ("pregrasp_reached", "grasp_reached",
                 "contact_at_grasp", "object_retained"):
        value = phase_flag(res, name)
        if value is None:
            return None, "the failed attempt did not report %s as a bool" % name
        flags[name] = value
    inputs = {"failed_grasp_position": [float(v) for v in g_pos],
              "failed_grasp_quaternion_xyzw": [float(v) for v in g_q],
              "failed_pregrasp_position": [float(v) for v in pre_pos],
              "failure_code": str(code),
              "failure_phase": str(phase),
              "target_label": str(label),
              "min_orientation_change_deg": float(RETRY_MIN_ORIENT_DEG),
              "min_position_change_m": float(RETRY_MIN_POS_M),
              "max_cone_angle_deg": float(RETRY_CONE_DEG),
              "standoff_min_m": float(RETRY_STANDOFF_MIN_M),
              "standoff_max_m": float(RETRY_STANDOFF_MAX_M)}
    inputs.update(flags)
    return inputs, ("recorded %s at %s (flags %s)" % (str(code), str(phase), flags))


def read_retry(out, failed_pos, failed_q):
    """Decode the frozen normal branch -> (retry candidate, note) or (None, note).

    The contract has no rejection branch, so only a complete normal answer is
    usable.  A pair whose declared approach axis disagrees with its own TCP
    quaternion, whose approach leaves the declared downward cone, whose standoff
    leaves the declared band, whose pregrasp pose is not its own grasp pose minus
    that standoff along the approach, or which is not separated from the attempt
    that failed by one of the declared margins is reported as unusable and is NOT
    executed.  The branch is chosen by the declared fields, never by wording.
    """
    if not isinstance(out, dict):
        return None, "the retry output is not an object"
    g_pos = flat(out.get("grasp_position"), 3)
    g_q = flat(out.get("grasp_quaternion_xyzw"), 4)
    pre = flat(out.get("pregrasp_position"), 3)
    app = flat(out.get("approach_axis"), 3)
    kind = out.get("correction_kind")
    reason = out.get("reason")
    try:
        standoff = float(out.get("pregrasp_standoff_m"))
    except Exception:
        standoff = None
    if g_pos is None or g_q is None or pre is None or app is None:
        return None, "the retry branch is missing one of its declared pose fields"
    if not isinstance(kind, str) or kind not in RETRY_KINDS:
        return None, "the retry branch reports no declared correction_kind"
    if not isinstance(reason, str) or not reason.strip():
        return None, "the retry branch reports no reason"
    if standoff is None or not np.isfinite(standoff) or standoff <= 0.0:
        return None, "the retry standoff is not a positive number"
    if standoff < RETRY_STANDOFF_MIN_M - 1e-6 or standoff > RETRY_STANDOFF_MAX_M + 1e-6:
        return None, ("the retry standoff %.4f m leaves the declared [%.2f, %.2f] m band"
                      % (standoff, RETRY_STANDOFF_MIN_M, RETRY_STANDOFF_MAX_M))
    rot = quat_xyzw_to_matrix(g_q)
    if rot is None:
        return None, "the retry quaternion is degenerate"
    na = float(np.linalg.norm(app))
    if not np.isfinite(na) or na < 1e-9:
        return None, "the retry approach axis is degenerate"
    app = app / na
    if float(np.dot(rot[:, 0], app)) < 0.98:
        return None, "the retry approach axis disagrees with its own TCP quaternion"
    cone = math.degrees(math.acos(float(np.clip(-rot[2, 0], -1.0, 1.0))))
    if cone > RETRY_CONE_DEG + 1e-6:
        return None, ("the retry approach is %.1f deg from vertical, outside the declared "
                      "%.0f deg downward cone" % (cone, RETRY_CONE_DEG))
    gap = float(np.linalg.norm(pre - (g_pos - standoff * app)))
    if gap > 1e-4:
        return None, ("the retry pregrasp pose is not its own grasp pose minus the standoff "
                      "along the approach (%.1e m apart)" % gap)
    sep_m = None if failed_pos is None else float(np.linalg.norm(g_pos - failed_pos))
    sep_deg = None
    base = quat_xyzw_to_matrix(failed_q) if failed_q is not None else None
    if base is not None:
        rel = np.dot(base.T, rot)
        tr = float(np.clip((np.trace(rel) - 1.0) / 2.0, -1.0, 1.0))
        sep_deg = math.degrees(math.acos(tr))
    apart = ((sep_deg is not None and sep_deg >= RETRY_MIN_ORIENT_DEG - 0.5)
             or (sep_m is not None and sep_m >= RETRY_MIN_POS_M - 1e-4))
    if not apart:
        return None, ("the retry is not separated from the attempt that failed "
                      "(%.1f deg, %s m)"
                      % (-1.0 if sep_deg is None else sep_deg,
                         "n/a" if sep_m is None else "%.4f" % sep_m))
    cand = {"idx": -2, "g_pos": g_pos, "g_q": g_q, "pregrasp": (pre, g_q),
            "app": app, "cone_deg": cone, "standoff": standoff, "kind": kind,
            "reason": reason, "sep_deg": sep_deg, "sep_m": sep_m}
    return cand, ("%s correction (cone %.1f deg, standoff %.3f m, separation %s deg / %s m)"
                  % (kind, cone, standoff,
                     "n/a" if sep_deg is None else "%.1f" % sep_deg,
                     "n/a" if sep_m is None else "%.4f" % sep_m))


def corrective_retry(tools, cup, failed, tag):
    """Execute one failure-directed corrective retry -> (res, cand, held, why).

    `failed` is the (result, candidate) pair of the attempt that just failed; its
    public record is the tool input.  The effect context is the latest public
    observation, and the scope stays open across the tool output, its
    schema/geometry consumption decision and the retry grasp_object call with its
    own hold checkpoint, so the effect window covers the action the decision
    produced.  A refusal, an unusable branch or a lost hold is reported as such
    and leaves the caller's own fallback in charge.
    """
    if tools is None or not hasattr(tools, "effect") or not hasattr(tools, "latest_observation"):
        log("%s: no effect-scope runtime for the corrective retry" % tag)
        return None, None, False, "no effect-scope runtime"
    if HALT[0]:
        return None, None, False, "episode terminated"
    if elapsed() > RETRY_LATEST_S:
        log("%s: corrective retry skipped (past its %.0f s budget)" % (tag, RETRY_LATEST_S))
        return None, None, False, "retry budget"
    if not isinstance(failed, (tuple, list)) or len(failed) < 2:
        return None, None, False, "no failed attempt to correct"
    label = retry_label(cup)
    inputs, note = retry_inputs(failed[0], failed[1], label)
    if inputs is None:
        log("%s: no corrective retry requested (%s)" % (tag, note))
        return None, None, False, note
    log("%s: corrective retry from %s" % (tag, note))
    context = tools.latest_observation()
    if context is None:
        log("%s: no public observation anchors the corrective retry" % tag)
        return None, None, False, "no observation context"
    ref_pts = finite_points(cup["pts"]) if isinstance(cup, dict) else None
    failed_pos = flat(inputs["failed_grasp_position"], 3)
    failed_q = flat(inputs["failed_grasp_quaternion_xyzw"], 4)
    res = None
    cand = None
    held = False
    why = "no retry output"
    try:
        with tools.effect(context) as scope:
            out = scope.call(RETRY_ALIAS, inputs=inputs)
            cand, branch = read_retry(out, failed_pos, failed_q)
            log("%s: corrective retry decision -> %s" % (tag, branch))
            if cand is None:
                why = branch
            else:
                log("%s: correction %s: %s" % (tag, cand["kind"], cand["reason"]))
                res = call(tag + ":grasp", grasp_object,
                           cand["pregrasp"], (cand["g_pos"], cand["g_q"]),
                           label, 0)
                held, why = verify_hold(res, ref_pts, tag)
                log("%s: corrective retry executed at %.1f s -> held=%s (%s)"
                    % (tag, elapsed(), held, why))
    except Exception as exc:
        log("%s: the corrective-retry path raised %r" % (tag, exc))
        return None, None, False, "corrective retry error"
    if held:
        return res, cand, True, "corrective retry: " + why
    return res, cand, False, "corrective retry not retained (%s)" % why


def sampler_grasp(tools, cup, tag, max_candidates=3):
    """The incumbent sample/rank ladder with optional failure-directed retries.

    With CORRECT_AFTER_SAMPLER false this is the incumbent ladder unchanged: each
    iteration is an independent proposal from sample_grasp_pose, with the same
    top-down fallback when the sampler returns nothing usable.  With it true, the
    retry that follows a failed candidate is the corrective decision of that same
    candidate instead of another fresh re-plan, still bounded by the call's
    correction budget and by RETRY_LATEST_S.
    """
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
        last_failed = (res, cand)
        while (CORRECT_AFTER_SAMPLER and correction_available() and not HALT[0]
               and elapsed() < RETRY_LATEST_S):
            take_correction()
            try:
                r_res, r_cand, r_held, r_why = corrective_retry(
                    tools, cup, last_failed, "%s:retry%d" % (tag, CORRECTION_BUDGET[0]))
            except Exception as exc:
                log("%s: the corrective-retry stage raised %r" % (tag, exc))
                break
            if r_held:
                return r_res, r_cand, True, r_why
            log("%s: corrective retry %d did not hold (%s)"
                % (tag, CORRECTION_BUDGET[0], r_why))
            if r_res is None or r_cand is None:
                break
            last_failed = (r_res, r_cand)
    return None, None, False, "no verified hold"


def grasp_attempt(tools, cup, tag, max_candidates=3, standoff=DECIDE_STANDOFF_M):
    """Decided grasp, failure-directed corrective retries, then the sampler ladder.

    Module switches: USE_DECISION_TOOL asks the frozen placement tool for the
    first pose; RETRY_MAX_CORRECTIONS bounds the corrective retries of one call,
    each keyed to the attempt that failed immediately before it; and
    CORRECT_AFTER_SAMPLER decides whether the sampler ladder's fresh re-plans are
    replaced by those corrections too.  Whatever the retry stage produces, the
    hold verdict stays this policy's own (grasp_verdict / verify_hold), so an
    accepted decision never counts as a hold by itself.
    """
    if cup is None:
        return None, None, False, "no localized cup"
    CORRECTION_BUDGET[0] = 0
    failed = None
    if USE_DECISION_TOOL:
        try:
            res, cand, held, why = candidate_grasp(tools, cup, tag + ":decide", standoff)
            if held:
                return res, cand, True, why
            log("%s: the decided grasp did not produce a verified hold (%s)" % (tag, why))
            if res is not None and cand is not None:
                failed = (res, cand)
        except Exception as exc:
            log("%s: the decided-grasp stage raised %r; keeping the sampler path"
                % (tag, exc))
    while (failed is not None and correction_available() and not HALT[0]
           and elapsed() < RETRY_LATEST_S):
        take_correction()
        try:
            res, cand, held, why = corrective_retry(tools, cup, failed,
                                                    "%s:retry%d" % (tag, CORRECTION_BUDGET[0]))
        except Exception as exc:
            log("%s: the corrective-retry stage raised %r" % (tag, exc))
            break
        if held:
            return res, cand, True, why
        log("%s: corrective retry %d did not hold (%s)"
            % (tag, CORRECTION_BUDGET[0], why))
        if res is None or cand is None:
            break
        failed = (res, cand)
    try:
        res, cand, held, why = sampler_grasp(tools, cup, tag + ":sample", max_candidates)
    except Exception as exc:
        log("%s: the sampler grasp path raised %r" % (tag, exc))
        return None, None, False, "sampler path failed"
    return res, cand, held, why




# ===========================================================================
# public API binding and the task entry point
# ===========================================================================
def _bind_public(public):
    """Bind the declared public API onto this module before any helper runs.

    The helpers above are ordinary module-level functions, so they resolve tool
    names through this module's globals; the runtime does not inject them into
    module globals by itself.
    """
    bound, missing = 0, []
    for name in API_NAMES:
        fn = getattr(public, name, None)
        if callable(fn):
            globals()[name] = fn
            bound += 1
        else:
            missing.append(name)
    if missing:
        log("public API: %d/%d methods available; missing %s"
            % (bound, len(API_NAMES), ", ".join(missing)))
    return bound


def run_task(public, tools):
    """Run the complete task; every declared tool is reached through `public`."""
    _bind_public(public)
    try:
        return _run_body(tools)
    except Exception as exc:
        log("policy raised %r" % (exc,))
        return {"result": False, "error": repr(exc)}


def _run_body(tools):
    """The complete task pipeline: observe, dock, grasp, insert, verify, recover."""
    global T_GRASP_END_S, RESULT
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
    why = "not attempted"
    if cup is not None and not HALT[0]:
        try:
            if SEAT_LIFT_BEFORE_GRASP:
                seat_lift_for_grasp()
            _res, cand, moving, why = grasp_attempt(tools, cup, "grasp", 3)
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
                    _res, cand, moving, why = grasp_attempt(tools, cup, "grasp-retry", 2)
                    log("grasp retry: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
                else:
                    log("grasp: retry skipped, the cup was not re-detected at its place")
        except Exception as exc:
            log("grasp phase raised: %r" % (exc,))
    elif cup is None:
        log("grasp: no localized cup")
    else:
        log("grasp: the episode is already terminated")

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
            plan = prealign_height(cab["pts"], grip_offset, cup_h)
            align_for_insert(cab["pts"])
            placed = carry_insert(cab["pts"], grip_offset, cup_h, plan=plan)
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
                    _r3, cand3, moving3, why3 = grasp_attempt(tools, cup3, "recovery-grasp", 2)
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
                if TRANSPORT_MODE == "base_lift" and not (
                        HALT[0] or elapsed() > T_RECOVERY_PLACE_LATEST_S):
                    try:
                        if base_lift_place(cab["pts"], grip_offset, cup_h):
                            placed = True
                            verified = verify_place(cab["pts"])
                            log("recovery place (base+lift): released and checked "
                                "(verified=%s)" % verified)
                    except Exception as exc:
                        log("recovery place (base+lift) raised: %r" % (exc,))
                if not placed and not (HALT[0] or elapsed() > T_RECOVERY_END_S):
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

    SUMMARY = {"result": bool(RESULT), "released": bool(placed),
               "verified": None if verified is None else bool(verified),
               "held": bool(moving), "docked": bool(docked),
               "grasp": str(why), "elapsed_s": round(float(elapsed()), 1)}
    log("SUMMARY %s" % (SUMMARY,))
    return SUMMARY

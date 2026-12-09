"""Lift2 policy: put the orange cup into the open cabinet.

program_04 - wide grasp budget, base-translation (carry) insertion

Every phase of the attempt is the incumbent's validated orchestration:

  0. observe, then localize the support / cup / cabinet with a prompt ladder
     plus geometric acceptance gates (a mask fallback covers a missed prompt),
  1. planner-validated dock beside the cup, then re-observe and re-localize
     from the docked view (a fresh segmentation that disagrees with the start
     model is rejected and the start model is kept),
  2. seat the shared prismatic lift, then sample / gate / order / grasp with the
     near-vertical approach gate and the frozen candidate ranker,
  3. align, insert through the observed opening, lower onto the observed floor
     and release, with a single bounded recovery while the episode is alive,
  4. one RESULT log line plus the returned mapping.

This program changes the insertion mode.  It keeps the wide, standoff-swept
grasp budget of program_01 but inserts with the base-translation path
(`align_for_insert` then `carry_insert`: translate the base until the observed
opening sits in front of the held cup, carry horizontally through it, lower onto
the observed interior floor and release) instead of the reach-checked Cartesian
crossing.  The destination gate is applied in its relaxed form -- a resolved
opening band and at least 0.06 m of depth -- and the ungated recovery drop is
refused.

The uncertainty this program resolves is placement, not grasping: the incumbent
program lineage is a reach-insertion policy, so the recorded failures do not
separate a broken carry insertion from a broken hold.  A reach crossing can be
refused by the arm's own reach limit at a stance where the base could still
translate, and this is the one axis the incumbent's `place` switch exposes."

The recorded evidence behind these numbers is kept separate from the judgment
built on it.

Observed in the supplied execution records: of 103 deduplicated `grasp_object`
results, GRASP_EXECUTION_FAILED 30, PREGRASP_PLANNING_FAILED 22,
OBJECT_NOT_RETAINED_AFTER_LIFT 22, POSTGRASP_LIFT_FAILED 3 and 21 with no
failure code.  All 21 reported successes carry bilateral contact, yet 13
bilateral grasps still failed, and a unilateral or `none` contact mode was never
followed by a success.  A planning failure therefore costs the same attempt
budget as a retention failure, which is why this program spends its budget on
different candidates instead of replaying one set.

Judgment, not established fact: the contact label is only produced *after*
execution, so it cannot order candidates beforehand; the near-vertical approach
gate and the locally validated order are used for that, and the frozen candidate
ranker only sequences the candidates that already passed the gate.


Every tool call goes through `call`, which turns a tool error into evidence.
`public` methods are bound into module globals by `run_task`; nothing here runs
at import time and no tool is called outside `run_task`.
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

# ---- strategy selection ----------------------------------------------------
MODE = "reach"

MODES = {
    "merge": {
        "label": "near-vertical order validated locally, frozen ranker sequences "
                 "that subset, lift seated before sampling",
        "rounds": 2,
        "max_attempts": 4,
        "vertical_only": False,
        "hint_scope": "vertical",
        "seat_lift": True,
        "place": "carry",
    },
    "strict": {
        "label": "near-vertical candidates only, repeated re-seat/re-sample "
                 "rounds, face-down grasp as the last resort",
        "rounds": 3,
        "max_attempts": 3,
        "vertical_only": True,
        "hint_scope": "vertical",
        "seat_lift": True,
        "place": "carry",
    },
    "deep": {
        "label": "full down-descending order over every candidate, frozen ranker "
                 "used as a down-bucket tie-break, lift untouched",
        "rounds": 2,
        "max_attempts": 5,
        "vertical_only": False,
        "hint_scope": "tiebreak",
        "seat_lift": False,
        "place": "carry",
    },
    "reach": {
        "label": "near-vertical order validated locally, frozen ranker sequences "
                 "that subset, lift seated before sampling; the held cup is raised, "
                 "centred with small single-axis base moves, and carried through the "
                 "observed opening by a reach-checked Cartesian step (a small base "
                 "push is used only when the arm cannot advance)",
        "rounds": 3,
        "max_attempts": 3,
        "vertical_only": False,
        "hint_scope": "vertical",
        "seat_lift": True,
        "place": "reach",
        "top_k": 5,
        "depth_adjust": 0.000,
    },
}

CAND_ALIAS = "trial_w01_p01"

# ---- wall-clock budget (seconds since program start) ------------------------
T_RETRY_LATEST_S = 115.0
T_GRASP_END_S = 175.0
T_CARRY_END_S = 250.0

# ---- recovery --------------------------------------------------------------
T_RECOVERY_GRASP_LATEST_S = 135.0
T_RECOVERY_PLACE_LATEST_S = 205.0
T_RECOVERY_DROP_LATEST_S = 232.0
T_RECOVERY_END_S = 246.0
LIFT_MAX_M = 0.46
LIFT_SEAT_M = 0.35
LIFT_SEAT_TRIGGER_M = 0.40
JOINT_GUARD = [1.0]

# ---- approach-direction gate ----------------------------------------------
# down = -(R[:,0])_z for the Lift2 TCP +X approach axis; the recorded executions
# separate at 0.95 (no success below the band, the successful holds above it).
DOWN_VERTICAL = 0.95

# ---- candidate-to-cup proximity gate ---------------------------------------
# The recorded holds closed 0.000-0.050 m from the most recent public cup
# centre (median about 0.009 m); the retention failures concentrated at
# 0.030-0.067 m (median about 0.050 m).  Every comparison uses a *fresh*
# get_object_pose measurement of the cup, never the stale pre-dock model.
PROX_ORDER_M = 0.030
PROX_REJECT_M = 0.075
PROX_SAMPLE_FAIL_M = 0.045
MAX_SAMPLE_ROUNDS = 4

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
# public API binding
# ===========================================================================
_PUBLIC_NAMES = (
    "check_object_in_hand", "close_gripper", "get_current_eef_pose",
    "get_current_joint_positions", "get_env_observation", "get_navigation_pose",
    "get_object_pose", "get_robot_position", "get_room_context",
    "goto_home_joint_position", "grasp_object", "lift_arm", "move_hand",
    "move_lift", "move_to_joint_positions", "navigate_relative",
    "navigate_to_pose", "open_gripper", "point_prompt_molmo", "sample_grasp_pose",
    "save_current_observation", "segment_sam3_point_prompt",
    "segment_sam3_text_prompt", "solve_ik",
)


def _missing_api(*_args, **_kwargs):
    raise RuntimeError("public API method is not available")


for _name in _PUBLIC_NAMES:
    globals().setdefault(_name, _missing_api)


def _lookup_public(public, name):
    """One public method by attribute, then by item lookup; None when absent."""
    try:
        fn = getattr(public, name)
    except Exception:
        fn = None
    if fn is None:
        try:
            fn = public[name]
        except Exception:
            try:
                fn = public.get(name)
            except Exception:
                fn = None
    return fn if callable(fn) else None


def bind_public(public):
    """Bind the public API methods this policy calls into module globals."""
    if public is None:
        log("no public API object was supplied; every API call will be skipped")
        return 0
    bound = 0
    for name in _PUBLIC_NAMES:
        fn = _lookup_public(public, name)
        if fn is not None:
            globals()[name] = fn
            bound += 1
    log("bound %d/%d public API methods" % (bound, len(_PUBLIC_NAMES)))
    return bound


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
# grasp geometry: measured approach direction and execution order
# ===========================================================================
def face_down_quat():
    """TCP orientation with the approach axis (+X) pointing down (xyzw)."""
    if Rot is not None:
        rot = np.array([[0.0, 0.0, 1.0],
                        [0.0, 1.0, 0.0],
                        [-1.0, 0.0, 0.0]])
        q = Rot.from_matrix(rot).as_quat()
    else:
        s = math.sqrt(0.5)
        q = np.array([0.0, s, 0.0, s], dtype=float)
    n = float(np.linalg.norm(q))
    return q / n if n > 1e-6 else None


def approach_axis(q):
    """World-frame Lift2 TCP +X axis for an xyzw quaternion (interface convention)."""
    q = flat(q, 4)
    if q is None:
        return None
    n = float(np.linalg.norm(q))
    if n < 1e-6:
        return None
    x, y, z, w = (float(v) for v in (q / n))
    return np.array([1.0 - 2.0 * (y * y + z * z),
                     2.0 * (x * y + w * z),
                     2.0 * (x * z - w * y)], dtype=float)


def down_component(q):
    """World -Z component of the TCP +X approach axis (xyzw, interface frame)."""
    q = flat(q, 4)
    if q is None:
        return None
    n = float(np.linalg.norm(q))
    if n < 1e-6:
        return None
    x, y, z, w = (float(v) for v in (q / n))
    return float(2.0 * (w * y - x * z))


def down_component_transposed(q):
    """Same axis read through the transposed rotation (diagnostic only)."""
    q = flat(q, 4)
    if q is None:
        return None
    n = float(np.linalg.norm(q))
    if n < 1e-6:
        return None
    x, y, z, w = (float(v) for v in (q / n))
    return float(-2.0 * (x * z + w * y))


def tier_of(item):
    """Execution tier by the measured down component only.

    0 is a straight top grasp, 1 the near-vertical band that holds the recorded
    successes (down >= 0.95), 2-4 progressively tilted approaches that were
    never observed to hold.  The recorded failure band sits at 0.69-0.89, so the
    gate is the only strong ordering signal available.
    """
    down = float(item.get("down") or 0.0)
    if down >= 0.995:
        return 0
    if down >= DOWN_VERTICAL:
        return 1
    if down >= 0.90:
        return 2
    if down >= 0.80:
        return 3
    return 4


def depth_key(item):
    """Within a down band: prefer a closing pose inside the cup, never above it."""
    dz = item.get("dz")
    if dz is None:
        return 1
    dz = float(dz)
    if dz < -0.010:
        return 0
    if dz > 0.006:
        return 2
    return 1


def local_rank(gras, preg, pts):
    """Read the aligned sampler pairs and measure each candidate's approach."""
    pts = finite_points(pts)
    items = []
    if not isinstance(gras, (list, tuple)) or not isinstance(preg, (list, tuple)):
        return items
    n = min(len(gras), len(preg))
    centre = None if pts is None else np.median(pts, axis=0)
    top = None if pts is None else float(np.percentile(pts[:, 2], 98.0))
    for i in range(n):
        try:
            g_pos = arr3(gras[i][0])
            g_q = flat(gras[i][1], 4)
            p_pos = arr3(preg[i][0])
            p_q = flat(preg[i][1], 4)
        except Exception:
            continue
        if g_pos is None or g_q is None or p_pos is None:
            continue
        nq = float(np.linalg.norm(g_q))
        if not np.isfinite(nq) or nq < 1e-6:
            continue
        g_q = g_q / nq
        down = down_component(g_q)
        if down is None or not np.isfinite(down):
            continue
        axis = approach_axis(g_q)
        dxy = 0.0 if centre is None else float(np.linalg.norm(g_pos[:2] - centre[:2]))
        cup_d = 0.0 if centre is None else float(np.linalg.norm(g_pos - centre))
        dz = None if top is None else float(g_pos[2] - top)
        standoff = 0.0
        if axis is not None:
            standoff = float(np.dot(g_pos - p_pos, axis))
        items.append({"idx": i, "g_pos": g_pos, "g_q": g_q,
                      "pregrasp": (p_pos, p_q), "down": down,
                      "down_alt": down_component_transposed(g_q),
                      "dxy": dxy, "dz": dz, "standoff": standoff,
                      "cup_d": cup_d})
    return items


def execution_order(items, hint, scope):
    """Order the candidates for execution.

    Primary key is the measured distance from the closing pose to the *fresh*
    public cup centre: the recorded holds closed 0.000-0.050 m from the most
    recent cup measurement (median about 0.009 m), while the retention failures
    concentrated at 0.030-0.067 m (median about 0.050 m).  The near-vertical
    approach gate is still applied first, so no tilted candidate can move ahead
    of a near-vertical one; inside that gate the closest closing pose runs first,
    the depth key keeps a pose inside the cup ahead of one above it, and the
    frozen ranker sequences candidates inside the same proximity bucket.

    `scope` decides how much of the frozen ranker's order is used:
      "vertical" - the ranker sequences the near-vertical subset,
      "tiebreak" - the ranker only re-orders inside a down-component bucket.
    """
    if not items:
        return []

    def hint_pos(c):
        if not hint:
            return (1, 0)
        try:
            return (0, int(hint.index(int(c["idx"]))))
        except ValueError:
            return (1, 0)

    def prox(c):
        return round(float(c.get("cup_d", 0.0)) / 0.010)

    def base_key(c):
        return (prox(c), tier_of(c), depth_key(c),
                round(float(c["dxy"]) / 0.02), -float(c["down"]), int(c["idx"]))

    if scope == "vertical" and hint:
        vertical = sorted([c for c in items if float(c["down"]) >= DOWN_VERTICAL],
                          key=lambda c: (prox(c), tier_of(c), hint_pos(c),
                                         depth_key(c),
                                         round(float(c["dxy"]) / 0.02),
                                         -float(c["down"]), int(c["idx"])))
        rest = sorted([c for c in items if float(c["down"]) < DOWN_VERTICAL],
                      key=base_key)
        return vertical + rest
    if scope == "tiebreak" and hint:
        return sorted(items, key=lambda c: (tier_of(c), prox(c), depth_key(c),
                                            -round(float(c["down"]) / 0.01),
                                            hint_pos(c),
                                            round(float(c["dxy"]) / 0.02),
                                            int(c["idx"])))
    return sorted(items, key=base_key)


def fallback_grasp(pts):
    """Top-down grasp at the observed cup's own axis when no candidate is usable."""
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
    log("fallback grasp: face-down at %s (cup top %.3f)" % (np.round(g_pos, 3).tolist(), top))
    return {"idx": -1, "g_pos": g_pos, "g_q": q, "pregrasp": (pre_pos, q),
            "down": 1.0, "down_alt": 1.0, "dxy": 0.0, "dz": gz - top, "standoff": 0.07}


def grasp_verdict(res):
    res = res if isinstance(res, dict) else {}
    mode = str(res.get("contact_mode_after_lift"))
    return bool(res.get("success") and res.get("object_retained")
                and res.get("contact_after_lift") and mode != "none")


RETENTION_CODES = ("OBJECT_NOT_RETAINED_AFTER_LIFT", "POSTGRASP_LIFT_FAILED",
                   "PAYLOAD_CONTACT_LOST", "OBJECT_LOST", "OBJECT_DROPPED")


def retention_failed(res):
    """Did this grasp end in a retention/contact failure?

    Such a failure says the closing pose did not keep the cup, so it is not a
    reason to replay neighbouring poses sampled from the same stale detection.
    """
    if not isinstance(res, dict):
        return False
    code = str(res.get("failure_code") or "")
    if code in RETENTION_CODES:
        return True
    return bool(res.get("object_retained") is False
                and res.get("postgrasp_lift_reached"))


def verify_hold(res, cup_pts, tag, measure=True):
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
    if not measure:
        return False, "no positive tool evidence (displacement check on the last try)"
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


# ===========================================================================
# candidate ranker plumbing
# ===========================================================================
def latest_observation(tools):
    """Observation context of the public read that produced the sampled pairs."""
    if tools is None:
        return None
    try:
        return tools.latest_observation()
    except Exception as exc:
        log("latest_observation unavailable (%r); candidate call without context" % (exc,))
        return None


def pose_rows(gras, preg):
    """Aligned 7-value world rows [x,y,z,qx,qy,qz,qw] for the frozen ranker."""
    if not isinstance(gras, (list, tuple)) or not isinstance(preg, (list, tuple)):
        return None
    n = min(len(gras), len(preg), 64)
    if n <= 0:
        return None
    g_rows = []
    p_rows = []
    for i in range(n):
        try:
            g_pos = arr3(gras[i][0])
            g_q = flat(gras[i][1], 4)
            p_pos = arr3(preg[i][0])
            p_q = flat(preg[i][1], 4)
        except Exception:
            return None
        if g_pos is None or g_q is None or p_pos is None or p_q is None:
            return None
        if float(np.linalg.norm(g_q)) < 1e-6 or float(np.linalg.norm(p_q)) < 1e-6:
            return None
        g_rows.append([float(g_pos[0]), float(g_pos[1]), float(g_pos[2]),
                       float(g_q[0]), float(g_q[1]), float(g_q[2]), float(g_q[3])])
        p_rows.append([float(p_pos[0]), float(p_pos[1]), float(p_pos[2]),
                       float(p_q[0]), float(p_q[1]), float(p_q[2]), float(p_q[3])])
    return {"pregrasp_poses": p_rows, "grasp_poses": g_rows}


def consume_ranked_indices(value, limit, tag):
    """Read `ranked_indices` from the frozen normal schema; drop unusable entries."""
    out = None
    if isinstance(value, dict):
        out = value.get("ranked_indices")
        if out is None and isinstance(value.get("output"), dict):
            out = value["output"].get("ranked_indices")
    if not isinstance(out, (list, tuple)) or not out:
        log("%s: candidate ranker returned no ranked_indices (%r)" % (tag, value))
        return None
    clean = []
    for v in out:
        if isinstance(v, bool):
            continue
        try:
            i = int(v)
        except Exception:
            continue
        if float(i) != float(v):
            continue
        if 0 <= i < int(limit) and i not in clean:
            clean.append(i)
    if not clean:
        log("%s: candidate ranked_indices unusable %r (limit %d)" % (tag, out, limit))
        return None
    log("%s: frozen ranker order %s over %d aligned pair(s)" % (tag, clean, limit))
    return clean


def try_candidates(cup, order, tag, cfg):
    """Execute the ordered candidates, stopping the set on a retention failure.

    Only a positive tool verdict, `check_object_in_hand`, or a measured cup rise
    counts as a hold.  A retention/contact failure ends this candidate set after
    one re-measured `check_object_in_hand`, so the caller re-localizes the cup
    and samples again instead of replaying neighbouring stale poses.
    """
    limit = max(1, int(cfg["max_attempts"]))
    plan = list(order)[:limit]
    if not plan:
        return None, None, False, "no grasp candidate", "missed"
    tried = 0
    for cand in plan:
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, tried + 1))
            break
        tried += 1
        last = (tried == len(plan))
        res = call("%s:grasp%d" % (tag, tried), grasp_object, cand["pregrasp"],
                   (cand["g_pos"], cand["g_q"]), cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, tried), measure=last)
        mode = "%s/%s" % (res.get("failure_phase"), res.get("failure_code")) \
            if isinstance(res, dict) else "no result"
        log("%s attempt %d: idx %s cup_d %.3f down %+.3f z %.3f dxy %.3f "
            "tier %d -> held=%s (%s) [%s]"
            % (tag, tried, cand["idx"], float(cand.get("cup_d") or 0.0),
               float(cand["down"]), float(cand["g_pos"][2]), float(cand["dxy"]),
               tier_of(cand), held, why, mode))
        if held:
            return res, cand, True, why, "held"
        if HALT[0]:
            break
        if retention_failed(res):
            in_hand = held_now(tag + ":retention%d" % tried)
            log("%s: retention failure %s on idx %s, re-measured in_hand=%s; "
                "ending this candidate set" % (tag, mode, cand["idx"], in_hand))
            return None, None, False, "retention failure %s" % mode, "lost"
    return None, None, False, "no verified hold", "missed"


def attempt_grasp(cup, tag, tools, cfg, allow_fallback=True, strict=True):
    """Sample from the current view, gate on the measured cup, order, execute.

    Returns (res, cand, held, why, status).  `status` is "held", "lost" (a
    retention/contact failure ended this candidate set), "missed", or
    "resample": the sampled closing poses do not close around the *fresh*
    measured cup, so the caller must re-localize and sample again instead of
    executing one of them.
    """
    top_k = int(cfg.get("top_k", 5))
    depth_adj = float(cfg.get("depth_adjust", 0.0))
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], 0.06, top_k,
                 depth_adj)
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    items = local_rank(gras, preg, cup["pts"])
    if not items:
        if not allow_fallback:
            log("%s: sampler produced no usable candidate" % tag)
            return None, None, False, "no grasp candidate", "missed"
        fb = fallback_grasp(cup["pts"])
        if fb is None:
            return None, None, False, "no grasp candidate", "missed"
        fb["cup_d"] = 0.0
        return try_candidates(cup, [fb], tag, cfg)

    best = min(float(c.get("cup_d", 9.9)) for c in items)
    log("%s: %d sampled pair(s), closest closing pose %.3f m from the measured "
        "cup centre %s" % (tag, len(items), best,
                           np.round(cup["centre"], 3).tolist()))
    if strict and best > PROX_SAMPLE_FAIL_M:
        log("%s: no sampled closing pose is within %.3f m of the measured cup "
            "(best %.3f m) -> sampling failure, re-localize and re-sample"
            % (tag, PROX_SAMPLE_FAIL_M, best))
        return None, None, False, "sampled set missed the measured cup", "resample"
    near = [c for c in items if float(c.get("cup_d", 9.9)) <= PROX_REJECT_M]
    if not near:
        log("%s: every sampled closing pose is further than %.3f m from the "
            "measured cup -> sampling failure" % (tag, PROX_REJECT_M))
        return None, None, False, "sampled set missed the measured cup", "resample"
    if len(near) < len(items):
        log("%s: dropped %d/%d pair(s) further than %.3f m from the measured cup"
            % (tag, len(items) - len(near), len(items), PROX_REJECT_M))

    vertical = [c for c in near if float(c["down"]) >= DOWN_VERTICAL]
    allowed = vertical if cfg["vertical_only"] else near
    if cfg["vertical_only"]:
        log("%s: %d/%d gate-accepted pairs are near-vertical (down >= %.2f)"
            % (tag, len(vertical), len(near), DOWN_VERTICAL))
    fallbacks = []
    if not allowed:
        if allow_fallback:
            fb = fallback_grasp(cup["pts"])
            if fb is not None:
                fb["cup_d"] = 0.0
                fallbacks = [fb]
        if not fallbacks:
            log("%s: no candidate passes the near-vertical gate and no fallback is allowed"
                % tag)
            return None, None, False, "no near-vertical candidate", "missed"

    local_order = execution_order(allowed, None, cfg["hint_scope"]) + fallbacks
    payload = pose_rows(gras, preg)
    started = [False]

    def execute(order):
        started[0] = True
        return try_candidates(cup, order, tag, cfg)

    if tools is not None and payload is not None:
        try:
            # The effect scope covers the frozen ranker output, the decision it
            # feeds and the grasp actions taken on that decision.
            with tools.effect(latest_observation(tools)) as scope:
                value = scope.call(CAND_ALIAS, inputs=payload)
                hint = consume_ranked_indices(value, min(len(gras), len(preg)), tag)
                order = execution_order(allowed, hint, cfg["hint_scope"]) + fallbacks
                log("%s: execution order %s over %d gate-accepted pair(s) "
                    "(frozen hint %s)"
                    % (tag, [c["idx"] for c in order], len(allowed), hint))
                return execute(order)
        except Exception as exc:
            log("%s: frozen ranker unusable here (%r)" % (tag, exc))
            if started[0]:
                # Motion already began on the ranker's order; never replay it.
                log("%s: keeping the measured outcome of the started attempts" % tag)
                return None, None, False, "grasp execution raised", "missed"
    else:
        log("%s: no frozen-ranker call (payload=%s tools=%s)"
            % (tag, payload is not None, tools is not None))
    return execute(local_order)


def seat_lift(target=LIFT_SEAT_M, trigger=LIFT_SEAT_TRIGGER_M):
    """Put the shared prismatic lift back into the regime of the recorded holds."""
    cur = joints_now()
    if cur is None:
        log("lift seat: joint state unreadable; keeping the current lift")
        return 0.0
    j4 = float(cur[3])
    if j4 <= float(trigger):
        log("lift seat: joint4 %.3f m is already in the grasp regime" % j4)
        return 0.0
    call("lift-seat", move_lift, float(target), 240)
    after = joints_now()
    j4b = float(after[3]) if after is not None else j4
    log("lift seat: joint4 %.3f -> %.3f m (target %.3f, measured)"
        % (j4, j4b, float(target)))
    return j4 - j4b


def refresh_cup(cup, tag, above_z=None, self_m=0.08):
    """Fresh public get_object_pose measurement of the cup before re-sampling.

    The older model is kept only when nothing usable is detected, and the log
    says so; a stale pose is never presented as a current measurement.
    """
    obs = call(tag + ":observe", get_env_observation)
    if not (isinstance(obs, (tuple, list)) and len(obs) >= 2 and obs[0] is not None):
        log("%s: no observation for a fresh cup measurement; keeping the model" % tag)
        return cup
    fresh = locate(CUP_PROMPTS, tag + ":cup", CUP_MAX_DIM_M, MIN_CUP_POINTS,
                   above_z=above_z, self_m=self_m)
    if fresh is None:
        log("%s: the cup is not segmentable from this view; keeping the earlier model"
            % tag)
        return cup
    if cup is not None:
        moved = float(np.linalg.norm(fresh["centre"][:2] - cup["centre"][:2]))
        log("%s: fresh cup centre %s, %.3f m from the earlier model"
            % (tag, np.round(fresh["centre"], 3).tolist(), moved))
    return fresh


def grasp_rounds(cup, tag, tools, cfg, above_z=None):
    """Sample/grasp rounds, each from a freshly measured cup.

    A retention failure ends the candidate set and is re-measured with
    check_object_in_hand before anything moves again; a set whose closing poses
    miss the measured cup is a sampling failure, so the cup is re-localized and
    sampled again instead of executing a stale pose.
    """
    rounds = max(1, int(cfg["rounds"]))
    last_why = "no attempt"
    for r in range(rounds):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            break
        if r > 0:
            if elapsed() > T_RETRY_LATEST_S:
                log("%s: no wall clock left for sampling round %d" % (tag, r + 1))
                break
            call("%s:retract%d" % (tag, r), goto_home_joint_position, 0)
            if cfg["seat_lift"]:
                seat_lift()
            cup = refresh_cup(cup, "%s:re%d" % (tag, r), above_z)
        res, cand, held, why, status = attempt_grasp(
            cup, "%s-r%d" % (tag, r + 1), tools, cfg,
            allow_fallback=(r == rounds - 1), strict=(r < rounds - 1))
        last_why = why
        log("%s round %d: held=%s (%s, %s) at %.1f s"
            % (tag, r + 1, held, why, status, elapsed()))
        if held:
            return cup, cand, True, why
        if status == "lost":
            in_hand = held_now(tag + ":post-loss")
            log("%s: re-measured in_hand=%s after the retention failure" % (tag, in_hand))
            cup = refresh_cup(cup, "%s:lost%d" % (tag, r), above_z)
    return cup, None, False, last_why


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


# ---------------------------------------------------------------------------
# stance-preserving placement
#
# The recorded placement failures share one cause: the base retreated 0.22 m
# after the hold was verified (plus 0.25 m sideways in the same move), which put
# the opening 0.55-0.65 m in front of the chassis.  The arm then needed 0.67-0.74
# m of forward reach and the IK reported ~0.038 m of remaining position error,
# and the two seeds that lost the payload lost it during that same combined
# retreat.  This path keeps the stance the grasp was made from, raises the
# payload first, centres it with small single-axis base steps, and lets the arm
# cross the observed front face; a short base push is the fallback when the
# Cartesian step cannot advance.
# ---------------------------------------------------------------------------
def place_plan(geom, grip_offset, cup_h):
    """Crossing height, rest height and lateral target for one cabinet geometry."""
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
    return {"lip": float(lip), "floor": float(floor), "op_hi": float(op_hi),
            "rest_bottom": float(rest_bottom),
            "cross_bottom": float(cross_bottom),
            "z_cross": float(cross_bottom + grip_offset),
            "z_rest": float(rest_bottom + grip_offset),
            "inset": float(np.clip(0.5 * geom["depth"], 0.045, 0.090)),
            "l_c": float(geom["l_c"]),
            "half_w": 0.5 * max(0.0, float(geom["l_open_hi"])
                                - float(geom["l_open_lo"]))}


def held_now(tag):
    """Measured hold state from public feedback; None when it is unavailable."""
    return call(tag, check_object_in_hand, 0)


def align_reach(cloud_pts, max_steps=6, step_m=0.09, back_limit=0.10, tol=0.030):
    """Centre the held cup in front of the opening with small single-axis moves."""
    back_used = 0.0
    for step in range(max_steps):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        geom = cabinet_geometry(cloud_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_tcp, l_tcp = base_frame_xy(here, base, yaw)
        resid_l = float(geom["l_c"]) - l_tcp
        resid_f = float(geom["f_front"]) - 0.10 - f_tcp
        log("reach align %d: held (%.3f, %+.3f), face %.3f, residual f %+.3f l %+.3f"
            % (step + 1, f_tcp, l_tcp, float(geom["f_front"]), resid_f, resid_l))
        if abs(resid_l) <= tol and resid_f >= -0.010:
            return True
        if abs(resid_l) > tol:
            fwd, lat = 0.0, float(np.clip(resid_l, -step_m, step_m))
        else:
            room = max(0.0, float(back_limit) - back_used)
            fwd = float(np.clip(resid_f, -min(float(step_m), room), 0.05))
            lat = 0.0
            if abs(fwd) < 1e-3:
                return True
        before, _b = base_pose()
        res = call("reach-align%d" % (step + 1), navigate_relative,
                   forward_m=fwd, lateral_m=lat)
        if isinstance(res, dict):
            log("reach align %d: success=%s failure=%s"
                % (step + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("reach align: payload contact lost; stopping base motion")
                return False
        in_hand = held_now("reach-align%d:in-hand" % (step + 1))
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        log("reach align %d: base moved %.3f, in_hand=%s" % (step + 1, gain, in_hand))
        if in_hand is False:
            log("reach align: the gripper is empty after the base step")
            return False
        if gain < 0.008:
            log("reach align: the base did not move (asked fwd %.3f lat %.3f)"
                % (fwd, lat))
            return False
        if fwd < 0.0:
            back_used += -fwd
    return False


def push_cross(cloud_pts, target_margin=0.030, max_steps=5, cap=0.05):
    """Carry the held cup past the observed front face with the base only."""
    for i in range(max_steps):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            return False
        geom = cabinet_geometry(cloud_pts)
        base, yaw = base_pose()
        here, _q = tcp_now(0)
        if geom is None or base is None or here is None:
            return False
        f_now, l_now = base_frame_xy(here, base, yaw)
        need = float(geom["f_front"]) + float(target_margin) - f_now
        log("reach push %d: cup at %.3f of face %.3f (need %.3f), lateral %+.3f"
            % (i + 1, f_now, float(geom["f_front"]), need, l_now))
        if need <= 0.010:
            return True
        before, _b = base_pose()
        res = call("reach-push%d" % (i + 1), navigate_relative,
                   forward_m=float(min(float(cap), need)))
        if isinstance(res, dict):
            log("reach push %d: success=%s failure=%s"
                % (i + 1, res.get("success"), res.get("failure_code")))
            if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
                log("reach push: payload contact lost; stopping base motion")
                return False
        in_hand = held_now("reach-push%d:in-hand" % (i + 1))
        after, _a = base_pose()
        gain = 0.0
        if before is not None and after is not None:
            gain = float(np.linalg.norm(after[:2] - before[:2]))
        log("reach push %d: base moved %.3f, in_hand=%s" % (i + 1, gain, in_hand))
        if in_hand is False:
            log("reach push: the gripper is empty after the base step")
            return False
        if gain < 0.008:
            return False
    return False


def place_reach(cloud_pts, grip_offset, cup_h):
    """Raise, centre, cross, lower onto the observed floor and release."""
    geom = cabinet_geometry(cloud_pts)
    base, yaw = base_pose()
    if geom is None or base is None:
        log("reach place: no usable cabinet geometry")
        return False
    pp = place_plan(geom, grip_offset, cup_h)
    log("reach plan: lip %.3f floor %.3f top %.3f cross bottom %.3f (TCP %.3f) "
        "rest bottom %.3f (TCP %.3f) inset %.3f face %.3f centre %+.3f half-width %.3f"
        % (pp["lip"], pp["floor"], pp["op_hi"], pp["cross_bottom"], pp["z_cross"],
           pp["rest_bottom"], pp["z_rest"], pp["inset"], float(geom["f_front"]),
           pp["l_c"], pp["half_w"]))
    q0 = orientation_now(None)
    if q0 is None:
        log("reach place: no readable TCP orientation")
        return False

    # raise the payload before any sideways base motion so it clears the counter
    lift_headroom(0.08)
    if not align_reach(cloud_pts):
        log("reach place: the held cup could not be centred in front of the opening")
        return False

    here, _q = tcp_now(0)
    if here is None:
        log("reach place: TCP unreadable before the crossing height")
        return False
    up = np.array([here[0], here[1], pp["z_cross"]], dtype=float)
    carry_to(up, orientation_now(q0), "reach-set", hop=0.05, max_hops=3)

    crossed = False
    for j, target_f in enumerate((float(geom["f_front"]) + 0.02,
                                  float(geom["f_front"]) + pp["inset"])):
        if HALT[0] or elapsed() > T_CARRY_END_S:
            break
        b2, y2 = base_pose()
        h2, _h = tcp_now(0)
        if b2 is None or h2 is None:
            break
        f_now, _l = base_frame_xy(h2, b2, y2)
        expect = float(target_f) - f_now
        if expect <= 0.006:
            crossed = True
            continue
        xy = from_base(b2, y2, float(target_f), pp["l_c"])
        goal = np.array([xy[0], xy[1], pp["z_cross"]], dtype=float)
        if tcp_move(goal, orientation_now(q0), "reach-cross%d" % (j + 1),
                    expected_m=expect):
            crossed = True
            continue
        if j == 0 and not HALT[0] and elapsed() <= T_CARRY_END_S:
            log("reach-cross1: the arm cannot advance %.3f m; pushing with the base"
                % expect)
            crossed = push_cross(cloud_pts)
        break
    if not crossed:
        log("reach place: the cup was not carried past the observed front face")

    q = orientation_now(q0)
    here, _q = tcp_now(0)
    if here is None:
        log("reach place: TCP unreadable before the final descent; keeping hold")
        return False
    if not lower_to(pp["z_rest"], q, "reach-lower"):
        log("reach place: could not lower onto the observed interior floor; "
            "releasing from here")

    base, yaw = base_pose()
    here, _q = tcp_now(0)
    if base is None or here is None:
        log("reach place: state unreadable at the release check; keeping hold")
        return False
    g2 = cabinet_geometry(cloud_pts)
    if g2 is None:
        g2 = geom
    f_here, l_here = base_frame_xy(here, base, yaw)
    bottom_here = float(here[2]) - float(grip_offset)
    inside_f = f_here >= float(g2["f_front"]) - 0.005
    inside_l = abs(l_here - pp["l_c"]) <= max(0.030, pp["half_w"] - 0.015)
    supported = bottom_here >= max(pp["floor"], pp["lip"]) - 0.020
    log("reach release guard: forward %.3f (face %.3f) lateral %.3f (centre %+.3f "
        "+- %.3f) cup bottom %.3f (rest %.3f) -> inside=%s"
        % (f_here, float(g2["f_front"]), l_here, pp["l_c"], pp["half_w"],
           bottom_here, pp["rest_bottom"], inside_f and inside_l and supported))
    if not (inside_f and inside_l and supported):
        log("reach place: holding the cup because the release point is not inside "
            "the observed opening")
        return False

    call("reach:release", open_gripper, 0)
    q2 = orientation_now(q)
    if q2 is not None:
        tcp_move(np.array([here[0], here[1], float(here[2]) + 0.045]), q2,
                 "reach-release-up", expected_m=0.045)
        back_xy = from_base(base, yaw, f_here - 0.13, l_here)
        tcp_move(np.array([back_xy[0], back_xy[1], float(here[2]) + 0.045]), q2,
                 "reach-withdraw", expected_m=0.13)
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
# recovery helpers
# ===========================================================================
def lift_headroom(need_m=0.10):
    """Raise the shared prismatic lift (joint4, 0..0.46 m)."""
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
# entry point
# ===========================================================================
def run_task(public, tools=None):
    """Run the complete pick-and-place policy for one episode."""
    global T0, RESULT, T_GRASP_END_S
    T0 = time.time()
    HALT[0] = False
    RESULT = False
    JOINT_GUARD[0] = 1.0
    bind_public(public)
    cfg = MODES[MODE]
    log("=== policy mode %s: %s ===" % (MODE, cfg["label"]))

    # ---- phase 0 - observe and localize -----------------------------------
    log("=== observe ===")
    obs = call("observe:start", get_env_observation)
    rgb, depth = (obs[0], obs[1]) if isinstance(obs, (tuple, list)) and len(obs) >= 2 else (None, None)
    room = call("room", get_room_context)
    if isinstance(room, dict):
        log("room: current=%r destinations=%s"
            % (room.get("current_room"),
               sorted((room.get("destinations_world_xyyaw") or {}).keys())))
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

    # ---- phase 1 - dock beside the cup, then re-localize -------------------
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

    # ---- phase 2 - seat the lift, then grasp ------------------------------
    log("=== grasp ===")
    if cfg["seat_lift"]:
        seat_lift()
    moving = False
    cand = None
    if cup is not None:
        try:
            cup, cand, moving, why = grasp_rounds(cup, "grasp", tools, cfg,
                                                  above_z=support_z)
            log("grasp result: held=%s (%s) at %.1f s" % (moving, why, elapsed()))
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

    # ---- phase 3 - align, insert, release ---------------------------------
    log("=== place ===")
    placed = False
    if moving and cab is not None:
        try:
            if cfg.get("place") == "reach":
                placed = place_reach(cab["pts"], grip_offset, cup_h)
            else:
                align_for_insert(cab["pts"])
                placed = carry_insert(cab["pts"], grip_offset, cup_h)
        except Exception as exc:
            log("place phase raised: %r" % (exc,))
    elif moving:
        log("place: no localized cabinet, keeping the cup in hand")
    else:
        log("place: nothing held, no placement attempted")
    log("place finished: released=%s at %.1f s" % (placed, elapsed()))

    # ---- phase 4 - final evidence -----------------------------------------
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

    # ---- phase 5 - one bounded recovery while the episode is alive --------
    if not terminated() and elapsed() < T_RECOVERY_PLACE_LATEST_S:
        log("=== recovery ===")
        JOINT_GUARD[0] = 1.25
        try:
            # `moving` is the main pipeline's hold flag; after a release it is
            # stale, so re-measure it once before any recovery motion.
            if moving:
                in_hand_now = call("recovery:in-hand", check_object_in_hand, 0)
                if in_hand_now is False:
                    log("recovery: the gripper is empty (previous release); "
                        "treating the cup as free")
                    moving = False
            # (a) nothing held: one more grasp from the current view
            if not moving and elapsed() < T_RECOVERY_GRASP_LATEST_S:
                T_GRASP_END_S = max(T_GRASP_END_S, 190.0)
                call("recovery:retract", goto_home_joint_position, 0)
                if cfg["seat_lift"]:
                    seat_lift()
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
                    _r3, cand3, moving3, why3, _st3 = attempt_grasp(
                        cup3, "recovery-grasp", tools, cfg, strict=False)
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

    return {"mode": MODE, "released": bool(placed), "verified": verified,
            "held": bool(moving), "docked": bool(docked), "elapsed_s": elapsed()}



# ===========================================================================
# A4 overrides: candidate diversity and view change inside a fixed budget
#
# The recorded grasp calls separate into three failure classes (pregrasp
# planning, grasp execution and post-lift retention), and only about a quarter
# of them end with the cup in the gripper.  A planning failure still costs the
# same wall clock as a retention failure, so spending the same budget on
# *different* candidates is the cheapest way to raise the hold rate: every round
# asks the sampler with a different pregrasp standoff and closing-pose depth
# nudge, a closing pose that was already attempted is not replayed, and a round
# whose whole set failed in planning/execution changes the view before it
# re-samples.  The read-only `solve_ik` probe only demotes a candidate whose
# closing pose has no arm solution; it never drops one, so the local proximity
# and near-vertical evidence still decides the final order and the frozen
# ranker only sequences candidates that already passed those gates.
# ===========================================================================
STANDOFFS = (0.06, 0.10, 0.13)
DEPTH_ADJUSTS = (0.0, 0.008, 0.0)
SEEN = set()
SEEN_CENTRE = [None]
VIEW_STEP_M = 0.05
IK_PROBE_TOP = 2
IK_ARM_LIMIT = 1.45


def cand_key(cand):
    """Identity of one attempted (pregrasp, closing pose) pair.

    The pregrasp entry is part of the identity on purpose: the sampler derives
    its closing poses from the cup geometry, so two rounds that only differ in
    the pregrasp standoff produce the same closing pose and a different approach
    standoff.  Keying on the closing pose alone would therefore mark every
    candidate of the second round as already attempted and silently collapse the
    budget to one round.  Resolution: 3 mm of translation, 0.01 of quaternion.
    """
    try:
        p = np.round(np.asarray(cand["g_pos"], dtype=float).reshape(3), 3)
        q = np.round(np.abs(np.asarray(cand["g_q"], dtype=float).reshape(4)), 2)
        pre = cand.get("pregrasp")
        p2 = np.round(np.asarray(pre[0], dtype=float).reshape(3), 3) \
            if isinstance(pre, (tuple, list)) and len(pre) >= 1 else None
    except Exception:
        return None
    if p2 is None:
        return None
    return (float(p[0]), float(p[1]), float(p[2]),
            float(p2[0]), float(p2[1]), float(p2[2]),
            float(q[0]), float(q[1]), float(q[2]), float(q[3]))


def note_centre(cup):
    """Clear the attempted-pose memory when the measured cup has moved."""
    if cup is None:
        return
    try:
        centre = np.asarray(cup["centre"], dtype=float).reshape(3)
    except Exception:
        return
    ref = SEEN_CENTRE[0]
    if ref is not None and float(np.linalg.norm(centre[:2] - ref[:2])) > 0.03:
        log("candidate memory cleared: the measured cup moved %.3f m"
            % float(np.linalg.norm(centre[:2] - ref[:2])))
        SEEN.clear()
    SEEN_CENTRE[0] = centre


def ik_feasible(cand, tag, cur):
    """Read-only probe: does `solve_ik` return a small-change arm target?"""
    qw = xyzw_to_wxyz(cand.get("g_q"))
    goal = arr3(cand.get("g_pos"))
    if qw is None or goal is None:
        return False
    tgt = flat(call(tag + ":ik", solve_ik, goal, qw, 0, include_lift=True), 20)
    if tgt is None:
        # An unreachable target is reported as a solver exception; the candidate
        # is demoted, not dropped, and the raise stays recorded evidence.
        return False
    if cur is None:
        return True
    change = float(np.max(np.abs(tgt[4:10] - cur[4:10])))
    return change <= IK_ARM_LIMIT


def view_shift(r):
    """One small single-axis base step so the next sample comes from a new view."""
    lat = VIEW_STEP_M if (int(r) % 2) else -VIEW_STEP_M
    res = call("view-shift%d" % (int(r) + 1), navigate_relative, lateral_m=lat)
    ok = False
    if isinstance(res, dict):
        ok = bool(res.get("success"))
        log("view shift %d: lateral %+.3f success=%s failure=%s"
            % (int(r) + 1, lat, ok, res.get("failure_code")))
        if res.get("failure_code") == "PAYLOAD_CONTACT_LOST":
            ok = False
    else:
        log("view shift %d: navigation returned %r" % (int(r) + 1, res))
    return ok


def try_candidates(cup, order, tag, cfg):
    """Execute unseen candidates in order; a retention failure ends the set.

    A closing pose that was already attempted from an equivalent detection is
    skipped, so a round is spent on new evidence instead of a replay.  A
    retention/contact failure is re-measured once with `check_object_in_hand`
    and then ends the set, because neighbouring poses from the same stale
    detection were already shown not to keep the cup.
    """
    limit = max(1, int(cfg["max_attempts"]))
    plan = []
    for cand in order:
        k = cand_key(cand)
        if k is not None and k in SEEN:
            continue
        plan.append(cand)
        if len(plan) >= limit:
            break
    if not plan:
        log("%s: every ordered candidate was already attempted" % tag)
        return None, None, False, "no unattempted candidate", "exhausted"
    tried = 0
    for cand in plan:
        if HALT[0]:
            break
        if elapsed() > T_GRASP_END_S:
            log("%s: grasp budget reached before attempt %d" % (tag, tried + 1))
            break
        tried += 1
        key = cand_key(cand)
        if key is not None:
            SEEN.add(key)
        last = (tried == len(plan))
        res = call("%s:grasp%d" % (tag, tried), grasp_object, cand["pregrasp"],
                   (cand["g_pos"], cand["g_q"]), cup["prompt"], 0)
        held, why = verify_hold(res, cup["pts"], "%s:%d" % (tag, tried), measure=last)
        mode = "%s/%s" % (res.get("failure_phase"), res.get("failure_code")) \
            if isinstance(res, dict) else "no result"
        log("%s attempt %d: idx %s cup_d %.3f down %+.3f z %.3f dxy %.3f "
            "tier %d -> held=%s (%s) [%s]"
            % (tag, tried, cand["idx"], float(cand.get("cup_d") or 0.0),
               float(cand["down"]), float(cand["g_pos"][2]), float(cand["dxy"]),
               tier_of(cand), held, why, mode))
        if held:
            return res, cand, True, why, "held"
        if HALT[0]:
            break
        if retention_failed(res):
            in_hand = held_now(tag + ":retention%d" % tried)
            log("%s: retention failure %s on idx %s, re-measured in_hand=%s; "
                "ending this candidate set" % (tag, mode, cand["idx"], in_hand))
            return None, None, False, "retention failure %s" % mode, "lost"
    return None, None, False, "no verified hold", "missed"


def attempt_grasp(cup, tag, tools, cfg, allow_fallback=True, strict=True,
                  round_index=0):
    """Sample from the current view with this round's standoff, gate, order, execute."""
    standoffs = tuple(cfg.get("standoffs") or STANDOFFS)
    depths = tuple(cfg.get("depth_adjusts") or DEPTH_ADJUSTS)
    standoff = float(standoffs[int(round_index) % len(standoffs)])
    depth_adj = float(depths[int(round_index) % len(depths)])
    top_k = int(cfg.get("top_k", 5))
    note_centre(cup)
    log("%s: sampling with pregrasp standoff %.3f m, top_k %d, depth adjust %+.3f m"
        % (tag, standoff, top_k, depth_adj))
    pairs = call(tag + ":sample", sample_grasp_pose, cup["prompt"], standoff, top_k,
                 depth_adj)
    # The observation context of *this* read is captured before anything else is
    # read, so the frozen ranker is always called on the observation that
    # produced the pairs it is asked to order.
    ctx = latest_observation(tools) if tools is not None else None
    preg = gras = None
    if isinstance(pairs, (tuple, list)) and len(pairs) >= 2:
        preg, gras = pairs[0], pairs[1]
    items = local_rank(gras, preg, cup["pts"])
    if not items:
        if not allow_fallback:
            log("%s: sampler produced no usable candidate" % tag)
            return None, None, False, "no grasp candidate", "missed"
        fb = fallback_grasp(cup["pts"])
        if fb is None:
            return None, None, False, "no grasp candidate", "missed"
        fb["cup_d"] = 0.0
        return try_candidates(cup, [fb], tag, cfg)

    best = min(float(c.get("cup_d", 9.9)) for c in items)
    log("%s: %d sampled pair(s), closest closing pose %.3f m from the measured "
        "cup centre %s" % (tag, len(items), best,
                           np.round(cup["centre"], 3).tolist()))
    if strict and best > PROX_SAMPLE_FAIL_M:
        log("%s: no sampled closing pose is within %.3f m of the measured cup "
            "(best %.3f m) -> sampling failure, re-localize and re-sample"
            % (tag, PROX_SAMPLE_FAIL_M, best))
        return None, None, False, "sampled set missed the measured cup", "resample"
    near = [c for c in items if float(c.get("cup_d", 9.9)) <= PROX_REJECT_M]
    if not near:
        log("%s: every sampled closing pose is further than %.3f m from the "
            "measured cup -> sampling failure" % (tag, PROX_REJECT_M))
        return None, None, False, "sampled set missed the measured cup", "resample"
    if len(near) < len(items):
        log("%s: dropped %d/%d pair(s) further than %.3f m from the measured cup"
            % (tag, len(items) - len(near), len(items), PROX_REJECT_M))

    vertical = [c for c in near if float(c["down"]) >= DOWN_VERTICAL]
    allowed = vertical if cfg["vertical_only"] else near
    if cfg["vertical_only"]:
        log("%s: %d/%d gate-accepted pairs are near-vertical (down >= %.2f)"
            % (tag, len(vertical), len(near), DOWN_VERTICAL))
    fallbacks = []
    if not allowed:
        if allow_fallback:
            fb = fallback_grasp(cup["pts"])
            if fb is not None:
                fb["cup_d"] = 0.0
                fallbacks = [fb]
        if not fallbacks:
            log("%s: no candidate passes the near-vertical gate and no fallback is allowed"
                % tag)
            return None, None, False, "no near-vertical candidate", "missed"

    payload = pose_rows(gras, preg)
    started = [False]

    def execute(order):
        started[0] = True
        return try_candidates(cup, order, tag, cfg)

    def probe_order(base_order):
        """Demote (never drop) closing poses without an arm solution."""
        cur = joints_now()
        feasible = []
        demoted = []
        for i, c in enumerate(base_order):
            if i >= IK_PROBE_TOP or cur is None:
                feasible.append(c)
                continue
            if ik_feasible(c, "%s:probe%d" % (tag, int(c["idx"])), cur):
                feasible.append(c)
            else:
                demoted.append(c)
        if demoted:
            log("%s: %d candidate(s) demoted after the read-only IK probe: %s"
                % (tag, len(demoted), [int(c["idx"]) for c in demoted]))
        return feasible + demoted

    if tools is not None and payload is not None:
        try:
            # The effect scope covers the frozen ranker output, the decision it
            # feeds and the grasp actions taken on that decision.
            with tools.effect(ctx) as scope:
                value = scope.call(CAND_ALIAS, inputs=payload)
                hint = consume_ranked_indices(value, min(len(gras), len(preg)), tag)
                ranked = execution_order(allowed, hint, cfg["hint_scope"])
                order = probe_order(ranked) + fallbacks
                log("%s: execution order %s over %d gate-accepted pair(s) "
                    "(frozen hint %s)" % (tag, [c["idx"] for c in order],
                                          len(allowed), hint))
                return execute(order)
        except Exception as exc:
            log("%s: frozen ranker unusable here (%r)" % (tag, exc))
            if started[0]:
                log("%s: keeping the measured outcome of the started attempts" % tag)
                return None, None, False, "grasp execution raised", "missed"
    else:
        log("%s: no frozen-ranker call (payload=%s tools=%s)"
            % (tag, payload is not None, tools is not None))
    return execute(probe_order(execution_order(allowed, None, cfg["hint_scope"]))
                   + fallbacks)


def grasp_rounds(cup, tag, tools, cfg, above_z=None):
    """Sample/grasp rounds, each with a new standoff, view and candidate set.

    A set that only produced planning/execution failures is a view or
    feasibility problem, so the next round also takes a small base step; a
    retention failure is re-measured with `check_object_in_hand` and the cup is
    re-localized without moving the stance.
    """
    rounds = max(1, int(cfg["rounds"]))
    last_why = "no attempt"
    last_status = "none"
    for r in range(rounds):
        if HALT[0] or elapsed() > T_GRASP_END_S:
            break
        if r > 0:
            if elapsed() > T_RETRY_LATEST_S:
                log("%s: no wall clock left for sampling round %d" % (tag, r + 1))
                break
            call("%s:retract%d" % (tag, r), goto_home_joint_position, 0)
            if cfg["seat_lift"]:
                seat_lift()
            if last_status in ("missed", "exhausted", "resample"):
                log("%s: the last set produced no held candidate (%s); changing "
                    "the view before re-sampling" % (tag, last_status))
                view_shift(r)
            cup = refresh_cup(cup, "%s:re%d" % (tag, r), above_z)
        res, cand, held, why, status = attempt_grasp(
            cup, "%s-r%d" % (tag, r + 1), tools, cfg,
            allow_fallback=(r == rounds - 1), strict=(r < rounds - 1),
            round_index=r)
        last_why = why
        last_status = status
        log("%s round %d: held=%s (%s, %s) at %.1f s"
            % (tag, r + 1, held, why, status, elapsed()))
        if held:
            return cup, cand, True, why
        if status == "lost":
            in_hand = held_now(tag + ":post-loss")
            log("%s: re-measured in_hand=%s after the retention failure"
                % (tag, in_hand))
            cup = refresh_cup(cup, "%s:lost%d" % (tag, r), above_z)
    return cup, None, False, last_why

# ===========================================================================
# This program's selection, release discipline and destination gate
#
# The incumbent orchestration above is kept verbatim; a program only chooses
# its grasp budget / approach gate through its own MODES entry, and may tighten
# (never loosen) the conditions under which a release is commanded.  The plan is
# data, so the programs differ in exactly one documented axis each.
# ===========================================================================
PLAN = {'mode': 'a4_carry_insert',
 'label': 'four standoff-swept sampling rounds, base-translation insertion '
          'through the observed opening',
 'gate_place': True,
 'gate': 'relaxed',
 'allow_recovery_drop': False,
 'cfg': {'rounds': 4,
         'max_attempts': 3,
         'vertical_only': False,
         'hint_scope': 'vertical',
         'seat_lift': True,
         'place': 'carry',
         'top_k': 5,
         'standoffs': [0.06, 0.09, 0.12, 0.1],
         'depth_adjusts': [0.0, 0.008, 0.0, 0.004]}}

MODE = PLAN["mode"]
MODES[MODE] = dict(PLAN["cfg"])
MODES[MODE]["label"] = PLAN["label"]

# The incumbent originals, captured before any override below, so that an
# override always delegates to the code it guards.
_place_reach_core = place_reach
_carry_insert_core = carry_insert
_recovery_place_core = recovery_place
_recovery_drop_core = recovery_drop
_bind_public_core = bind_public


def bind_public(public):
    """Bind the public API for one episode and clear the per-episode memory.

    The attempted-closing-pose memory must not survive into another episode:
    the Host may run several episodes in one process, and a stale set would
    silently suppress every candidate of the new episode.
    """
    SEEN.clear()
    SEEN_CENTRE[0] = None
    return _bind_public_core(public)


def insertion_gate(cloud_pts, strict=True):
    """Resolve the destination well enough to aim a release at it.

    Measured, not assumed: the opening band and the interior floor both come
    out of `cabinet_geometry` on the current cabinet cloud and the current base
    pose.  When they do not resolve, the caller keeps the cup in the gripper and
    reports that measured state instead of dropping it somewhere unmeasured.
    """
    geom = None
    try:
        geom = cabinet_geometry(cloud_pts)
    except Exception as exc:
        log("insertion gate: cabinet geometry raised %r" % (exc,))
    if geom is None:
        log("insertion gate: no usable front-opening geometry -> keep the cup")
        return None
    opening = geom.get("op_lo") is not None and geom.get("op_hi") is not None
    floor = geom.get("floor_z") is not None
    depth = float(geom.get("depth") or 0.0)
    need = 0.09 if strict else 0.06
    ok = opening and depth >= need and (floor or not strict)
    log("insertion gate (%s): opening=%s floor=%s depth=%.3f (need %.3f) "
        "-> release_prepared=%s"
        % ("strict" if strict else "relaxed", opening, floor, depth, need, ok))
    return geom if ok else None


if PLAN.get("gate_place"):

    def place_reach(cloud_pts, grip_offset, cup_h):
        """Reach insertion, but only from a resolved opening and floor."""
        if insertion_gate(cloud_pts, strict=(PLAN["gate"] == "strict")) is None:
            log("reach place: the destination is not resolved; keeping the cup "
                "in the gripper instead of releasing it")
            return False
        return _place_reach_core(cloud_pts, grip_offset, cup_h)

    def carry_insert(cloud_pts, grip_offset, cup_h):
        """Carry insertion under the same destination gate."""
        if insertion_gate(cloud_pts, strict=(PLAN["gate"] == "strict")) is None:
            log("carry place: the destination is not resolved; keeping the cup "
                "in the gripper instead of releasing it")
            return False
        return _carry_insert_core(cloud_pts, grip_offset, cup_h)

    def recovery_place(cloud_pts, grip_offset, cup_h, deep_extra=0.05):
        """The deeper second attempt obeys the same gate, relaxed form."""
        if insertion_gate(cloud_pts, strict=False) is None:
            log("recovery place: the destination is not resolved; keeping the cup")
            return False
        return _recovery_place_core(cloud_pts, grip_offset, cup_h, deep_extra)


if not PLAN.get("allow_recovery_drop", True):

    def recovery_drop(cloud_pts, grip_offset):
        """Refuse the ungated drop, which releases without a measured floor.

        In the recorded executions every run that commanded a gripper release
        ended in failure, while the runs that ended successfully never did.
        That is an observation about outcomes, not proof that a release is
        harmful, so this program only removes the one release in this file that
        is prepared without an observed interior floor; the guarded releases in
        the insertion paths stay available.
        """
        log("recovery drop: refused by this program (no release without a "
            "resolved opening and interior floor); the cup stays in the gripper")
        return False

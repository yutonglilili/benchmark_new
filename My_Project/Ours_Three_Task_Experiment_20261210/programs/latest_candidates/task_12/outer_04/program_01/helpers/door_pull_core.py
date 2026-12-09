"""Pull open the door of the brown bedside table (Lift2, single stage).

Plan (all coordinates from public observations only):
  1. localize the support (white table) and the brown cabinet with a prompt
     ladder plus point-count / span / height / base-distance gates;
  2. dock to a planner pose built from the two world clouds (index 3), with a
     support-anchored lane stand-off as the fallback;
  3. from the docked view re-observe, build the door's own front frame
     (outward normal n, lateral axis t, front-face projection), measure the
     thin handle's front face in that SAME frame, and seat a horizontal pinch
     behind the handle's front face at the handle's own height.  The seat is
     closed-loop: the measured Cartesian residual is pushed out once, and the
     pinch is deepened once if the TCP ended up in front of the handle face;
  4. verify the pinch from the FINGER joints (both near their closed limit =
     nothing between the fingers -> release and re-seat; a finger left at its
     open limit = off-centre pinch, pull anyway and re-seat afterwards);
  5. drag the door open along the circle its own handle must follow.  The
     circle's RADIUS is the measured distance from the handle to the door's
     FAR front-face edge (the hinge edge, ~0.34 m on a bedside-table door) and
     its hinge side is the far edge from the handle, corrected once by the
     measured lateral travel of the handle.  Each goal is an ABSOLUTE point on
     that circle one bite further open than the MEASURED opening, so the hand
     keeps being pulled back onto the arc instead of accumulating an off-arc
     drag from wherever the TCP drifted, and the commanded angle can never run
     far ahead of the real door.  (The first version of this policy used the
     handle-to-panel-centre distance, 0.16 m, as the radius; that made every
     commanded angle ~2.3x too steep, the pull turned toward the hinge, and
     the pinch was dragged off the 25 mm handle bar after 15-21 deg.)  Stop
     when the measured opening is large, when the door stops turning under a
     still-moving hand, when the fingers report an empty pinch, or when the
     phase budget is spent; a retained pinch is kept to the end so a released
     door cannot swing shut first.
  6. keep the pinch able to survive the swing: the commanded wrist yaw follows
     the measured opening (the bar rotates inside the fingers otherwise), and
     because the door face swings back toward the robot and reaches the Lift2
     body (0.30 m tucked / 0.41 m with the arm out) at about 20 deg, the base
     is stepped back ALONG THE DOOR'S OWN NORMAL - the direction the handle
     itself travels - whenever the measured door plane gets closer than a
     stand-off floor.  That is where the previous version stopped: it pulled a
     21 deg opening into its own chassis and the bar left the pads.

Round-3 seating notes: the seating move is executed as a JOINT path with a
fixed number of control steps (max_steps), and a seating target that only the
arm's FAR IK branch can reach (~2.3-2.7 rad of shoulder travel) ran out of
steps mid-swing: the TCP then stopped 0.06-0.10 m to one SIDE of the bar and
the jaws closed on air, on every recorded short seat.  The seat is now given
enough control steps and, while the measured residual is still large, re-solved
from the configuration the arm actually reached (each fresh solve_ik only needs
the remainder) BEFORE the first close; the retry after an empty close moves by
the FULL measured offset instead of a 24 mm nudge; and a re-observed handle
that jumps - or cannot be segmented at all - while the door is still shut is
replaced by the twice-confirmed first estimate, because with the arm parked on
the bar the second view returns the forearm/upper panel instead (the old code
then fell through to an edge pinch whose pose was IK-infeasible).

Quaternion conventions: get_object_pose/solve_ik take WXYZ; TCP getters,
move_hand and sampled poses take XYZW.
"""

import math
import time

import numpy as np

T0 = time.time()
HALT = [False]                 # set once the episode context is expired
BASE = [None, None]            # last measured (world xyz, yaw)
SCENE = {"support": None, "body": None, "door": None, "handle": None}
HANDLE_MEM = [None]            # last accepted handle point (world)
AIM_MEM = [None]               # last accepted aim/pregrasp/band of THIS door
MEM_GUARD = [False]            # armed while the door has never been opened
ORIGIN = {"t": None, "n": None}  # first front frame: keeps the opening
                                 # angle absolute across re-plans

TASK_TEXT = "Pull open the door of the brown bedside table."

# ---- time budget (seconds from policy start) -------------------------------
HARD_END_S = 286.0
DOCK_END_S = 110.0
GRASP_END_S = 150.0
PULL_END_S = 258.0

# ---- prompts ---------------------------------------------------------------
SUPPORT_PROMPTS = ("white table", "tabletop", "table", "white desk", "desk")
BODY_PROMPTS = ("brown bedside table", "bedside table", "nightstand",
                "brown cabinet", "wooden cabinet", "cabinet", "wooden box")
DOOR_PROMPTS = ("cabinet door", "door panel", "brown door",
                "bedside table door", "door")
HANDLE_PROMPTS = ("door handle", "handle", "cabinet handle", "drawer handle",
                  "door knob", "knob")

# ---- perception gates ------------------------------------------------------
MIN_SUPPORT_POINTS = 150
MIN_BODY_POINTS = 60
MIN_DOOR_POINTS = 25
MIN_HANDLE_POINTS = 6
MAX_BODY_SPAN_M = 1.10
MAX_DOOR_SPAN_M = 0.90
MAX_HANDLE_SPAN_M = 0.28
SUPPORT_Z_BAND = (0.15, 1.40)
BODY_Z_BAND = (0.20, 1.75)
MAX_BASE_DIST_M = 6.0
MIN_BASE_DIST_M = 0.18

# ---- manipulation constants ------------------------------------------------
ARM = 0
STEP_RAD = 0.175                # angular bite of one drag segment (~10 deg)
STEP_MIN_M = 0.026              # smallest chord we command
STEP_MAX_M = 0.045              # largest chord a held part can still follow
MAX_VDZ_M = 0.015              # one height correction
SEAT_DEEP_M = 0.018            # pinch centre behind the part's front face
SEAT_SHALLOW_M = 0.011
PREGRASP_M = 0.060
PHI_TARGET_DEG = 85.0
MAX_PULL_STEPS = 10
MAX_ATTEMPTS = 2
RESEAT_END_S = 150.0           # only start a second grasp before this
SEAT_TOL_M = 0.015             # accepted seat residual
SEAT_ACCEPT_M = 0.040          # a seat this short is worth closing anyway
SEAT_BUDGET_S = 62.0           # wall clock for ONE grasp attempt
SEAT_STEPS = 45                # control steps of ONE seating move.  The
                               # executor advances the joint path by ~0.18 rad
                               # per control step, so the 14 used before could
                               # not finish the 2.3-2.7 rad shoulder swing that
                               # every short seat needed; 45 leaves it room.
SEAT_LEGS = 3                  # seat moves allowed before the FIRST close
DEEPEN_M = 0.010               # fallback depth increment between closes
SEAT_TARGET_M = 0.011           # wanted pinch depth behind the handle front
LATERAL_FIX_M = 0.012          # sideways fix when one pad never touched
RETRY_LAT_MAX_M = 0.100        # a short seat lands up to this far beside the bar
RETRY_DEPTH_MAX_M = 0.100      # ... and up to this far in front of it
RETRY_BACK_MAX_M = 0.030       # only a little correction back out of the door
Z_SWEEP_M = 0.014              # vertical re-seat search after an AIR close (both
                               # pads met each other: nothing was between them)
HANDLE_MEM_TOL_M = 0.055       # re-observed handle this far from memory = junk
STEP_CAP_M = 0.050             # largest commanded pull step (grip shock)
BLOCKED_ADV_M = 0.010          # an arm step this small = door resisted
HINGE_FLIP_LAT_M = 0.020       # measured lateral travel that flips the side
GRIP_MIN_RAD = 0.0060          # both fingers below this = closed on nothing
GRIP_OPEN_RAD = 0.0435         # a finger here never left its open limit
MAX_NUDGES = 1
MAX_RETREATS = 8               # base steps back while the door is held
RETREAT_M = 0.120              # largest base step along the door normal
RETREAT_MIN_M = 0.060
DOOR_CLEAR_KEEP_M = 0.40       # door face -> base centre stand-off floor
DOOR_CLEAR_TARGET_M = 0.48     # stand-off a retreat restores
REACH_MIN_M = 0.26
DEFAULT_RADIUS_M = 0.30         # fallback hinge radius (handle->far edge)
MIN_RADIUS_M = 0.12
MAX_RADIUS_M = 0.48
NUDGE_M = 0.12
LANE_STANDOFF_M = 0.46

RESULT = {}

# ---- runtime binding -------------------------------------------------------
# This module is imported as an ordinary Python module: the public API methods
# are NOT injected into its globals.  run_task() therefore binds the exact
# public methods it is given (and the tool runtime) before execute() runs, so
# every bare API name used below is a bound public method, never a guess.
TOOLS = [None]                  # tool runtime handed to run_task(public, tools)
API_NAMES = ("check_object_in_hand", "close_gripper", "find_object_base_rotate",
             "get_current_eef_pose", "get_current_joint_positions",
             "get_env_observation", "get_navigation_pose", "get_object_pose",
             "get_robot_position", "get_robot_relative_eef_pose",
             "get_room_context", "get_room_navigation_route", "get_sam3_mask",
             "goto_home_joint_position", "grasp_object", "lift_arm",
             "measure_surface_clearance", "move_hand", "move_lift",
             "move_to_joint_positions", "navigate_relative", "navigate_to_pose",
             "open_gripper", "point_prompt_molmo", "sample_grasp_pose",
             "save_current_observation", "segment_sam3_point_prompt",
             "segment_sam3_text_prompt", "solve_ik", "write_video")


def bind(public, tools):
    g = globals()
    bound = 0
    for name in API_NAMES:
        fn = getattr(public, name, None)
        if callable(fn):
            g[name] = fn
            bound += 1
    TOOLS[0] = tools
    log("runtime bound: %d public operations, tool runtime %s"
        % (bound, "present" if tools is not None else "absent"))
    return bound


# ---------------------------------------------------------------------------
# bookkeeping
# ---------------------------------------------------------------------------
def elapsed():
    return time.time() - T0


def log(msg):
    print("[%6.1f s] %s" % (elapsed(), msg))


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


def save(name):
    call("save:" + name, save_current_observation, name)


# ---------------------------------------------------------------------------
# small geometry helpers
# ---------------------------------------------------------------------------
def unit(v, fallback=None):
    v = np.asarray(v, float).reshape(3)
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return None if fallback is None else np.asarray(fallback, float).reshape(3)
    return v / n


def horiz(v):
    v = np.asarray(v, float).reshape(3).copy()
    v[2] = 0.0
    return unit(v)


def perp(v):
    return np.array([-float(v[1]), float(v[0]), 0.0])


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def quat_from_R(R):
    """Rotation matrix -> unit quaternion in XYZW order."""
    m = np.asarray(R, float)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
             (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s,
             (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s,
             (m[1, 2] + m[2, 1]) / s]
    else:
        s = 2.0 * math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s,
             (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    # every branch above is written straight out of the matrix trace formulas,
    # which yield (w, x, y, z); reorder to the documented XYZW output.
    out = np.asarray([q[1], q[2], q[3], q[0]], float)      # (x, y, z, w)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def to_wxyz(q_xyzw):
    q = np.asarray(q_xyzw, float).reshape(4)
    return np.array([q[3], q[0], q[1], q[2]])


def point_at(frame, proj, tang, z):
    """World point from the door-frame projections (xy only) plus a height."""
    p = frame["n"] * float(proj) + frame["t"] * float(tang)
    p[2] = float(z)
    return p


def plane_frame(pts, toward, min_pts=20):
    """Lateral axis / outward normal of a mostly-planar horizontal cloud face."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < min_pts:
        return None
    C = np.cov(P[:, :2].T)
    if C.shape != (2, 2) or not np.all(np.isfinite(C)):
        return None
    w, V = np.linalg.eigh(C)
    order = np.argsort(w)
    t = horiz(np.array([V[0, order[-1]], V[1, order[-1]], 0.0]))
    if t is None:
        return None
    n = perp(t)
    tw = horiz(toward) if toward is not None else None
    if tw is not None and float(n @ tw) < 0.0:
        n = -n
    return {"t": t, "n": n,
            "linearity": float(w[order[-1]] / max(float(w[order[0]]), 1e-12)),
            "count": int(len(P))}


def dominant_z(pts, bin_m=0.02):
    """Height of the dominant horizontal plane of a cloud (support top)."""
    z = np.asarray(pts, float).reshape(-1, 3)[:, 2]
    z = z[np.isfinite(z)]
    if len(z) < 20:
        return None if len(z) == 0 else float(np.median(z))
    lo, hi = float(np.min(z)), float(np.max(z))
    if hi - lo < bin_m:
        return float(np.median(z))
    nb = max(1, int(math.ceil((hi - lo) / bin_m)))
    hist, edges = np.histogram(z, bins=nb, range=(lo, hi + 1e-6))
    i = int(np.argmax(hist))
    sel = z[(z >= edges[i]) & (z <= edges[i + 1])]
    return float(np.median(sel)) if len(sel) else float(np.median(z))


def band_face(pts, frame, face_proj):
    """Front face, tangential centre and height of a thin band in ONE frame."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < 4:
        return None
    n, t = frame["n"], frame["t"]
    proj = P[:, :2] @ n[:2]
    tang = P[:, :2] @ t[:2]
    top = proj >= float(np.percentile(proj, 90)) - 0.010
    h_tang = float(np.median(tang[top])) if int(np.sum(top)) >= 6 else float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(np.sum(near)) < 8:
        near = np.ones(len(P), dtype=bool)
    h_proj = float(np.percentile(proj[near], 90))
    band = near & (proj >= h_proj - 0.008)
    out = {"proj": h_proj, "tang": float(np.median(tang[band])),
           "z": float(np.median(P[band, 2])), "count": int(len(P))}
    if face_proj is not None and not (-0.045 <= h_proj - float(face_proj) <= 0.075):
        out["reject"] = "protrusion %+0.3f m from the parent face" % (h_proj - float(face_proj))
    return out


# ---------------------------------------------------------------------------
# robot state
# ---------------------------------------------------------------------------
def fresh_base():
    out = call("base", get_robot_position)
    if out is None:
        return BASE[0], BASE[1]
    try:
        BASE[0] = np.asarray(out[0], float).reshape(3)
        BASE[1] = float(out[2])
    except Exception as exc:
        log("base pose unreadable: %r" % (exc,))
    j = call("joints", get_current_joint_positions)
    if j is not None:
        try:
            j = np.asarray(j, float).reshape(-1)
            log("base=%s yaw=%+0.2f joint4=%.3f" %
                (np.round(BASE[0], 3).tolist(), BASE[1] if BASE[1] else 0.0, float(j[3])))
        except Exception:
            pass
    return BASE[0], BASE[1]


def tcp_now():
    out = call("tcp", get_current_eef_pose, ARM)
    if out is None:
        return None
    try:
        return np.asarray(out[0], float).reshape(3)
    except Exception:
        return None


def step_ok(before, after, goal, expected_m=None, tol_m=0.045):
    """Accept a Cartesian step on measured displacement."""
    if after is None:
        return False
    after = np.asarray(after, float).reshape(3)
    if expected_m is None:
        return float(np.linalg.norm(after - np.asarray(goal, float).reshape(3))) <= tol_m
    if before is None:
        return False
    advanced = float(np.linalg.norm(after - np.asarray(before, float).reshape(3)))
    return advanced >= max(0.008, 0.45 * float(expected_m))


def tcp_move(goal, quat_xyzw, label, expected_m=None, tol_m=0.045,
             max_steps=30, settle_steps=8):
    """Joint-space execution of the solve_ik target first, move_hand second."""
    goal = np.asarray(goal, float).reshape(3)
    quat_xyzw = np.asarray(quat_xyzw, float).reshape(4)
    before = tcp_now()
    target = call(label + "-ik", solve_ik, goal, to_wxyz(quat_xyzw),
                  arm=ARM, include_lift=True)
    ok = False
    how = "none"
    if target is not None:
        call(label + "-joint", move_to_joint_positions, target,
             max_steps=max_steps, settle_steps=settle_steps)
        ok = step_ok(before, tcp_now(), goal, expected_m, tol_m)
        how = "joint"
    if not ok:
        call(label + "-cart", move_hand, (goal, quat_xyzw),
             arm=ARM, allow_lift=True)
        ok = step_ok(before, tcp_now(), goal, expected_m, tol_m)
        how = "cart"
    after = tcp_now()
    adv = None if (before is None or after is None) else float(np.linalg.norm(after - before))
    log("%s: ok=%s via %s advanced=%s" %
        (label, ok, how, "n/a" if adv is None else "%.3f m" % adv))
    return ok, how


def servo_to(goal, quat_xyzw, label, tol_m=0.020, tries=2,
             max_steps=30, settle_steps=8):
    """Command a Cartesian goal, then push out the measured residual.

    The joint executor truncates long contact moves, so a command that reports
    success can still leave the TCP a couple of centimetres short. Re-command
    the difference once instead of trusting the acknowledgement.
    """
    goal = np.asarray(goal, float).reshape(3)
    best = None
    for k in range(max(1, int(tries))):
        tgt = goal if best is None else goal + (goal - best)
        tcp_move(tgt, quat_xyzw, "%s-t%d" % (label, k + 1),
                 expected_m=None, tol_m=tol_m,
                 max_steps=max_steps, settle_steps=settle_steps)
        best = tcp_now()
        if best is None:
            return False, None
        d = float(np.linalg.norm(np.asarray(best, float) - goal))
        log("%s: residual %.3f m after try %d" % (label, d, k + 1))
        if d <= tol_m:
            return True, np.asarray(best, float)
    return False, None if best is None else np.asarray(best, float)


def finger_state():
    """Left-gripper finger joints (rad); open limit is ~0.044, closed is 0."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None
    try:
        a = np.asarray(j, float).reshape(-1)
        return float(a[16]), float(a[17])
    except Exception:
        return None


def grip_class(fingers, inhand=None):
    """Classify the pinch from finger telemetry (the reliable public signal).

    open limit ~0.044 rad, fully closed on nothing = 0.0 rad. A held part stops
    both fingers between those; one finger left at the open limit, or one that
    closed to zero while the other stopped, means the part was off-centre.
    """
    if fingers is None:
        return "unknown"
    lo, hi = float(min(fingers)), float(max(fingers))
    if hi >= GRIP_OPEN_RAD:
        return "marginal"
    if hi < GRIP_MIN_RAD:
        return "empty"
    if lo < 0.003:
        return "marginal"
    return "held"


def ik_ok(pos, quat_xyzw):
    tgt = call("ik-probe", solve_ik, np.asarray(pos, float).reshape(3),
               to_wxyz(quat_xyzw), arm=ARM, include_lift=True)
    if tgt is None:
        return False
    try:
        q = np.asarray(tgt, float).reshape(-1)
        if q.size < 20 or not np.all(np.isfinite(q)):
            return False
        return 0.0 <= float(q[3]) <= 0.46
    except Exception:
        return False


# ---------------------------------------------------------------------------
# perception
# ---------------------------------------------------------------------------
def as_cloud(out):
    if out is None or len(out) < 5 or out[0] is None:
        return None
    pts = out[3]
    if pts is None:
        return None
    pts = np.asarray(pts, float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 4:
        return None
    try:
        pos = np.asarray(out[0], float).reshape(3)
    except Exception:
        pos = np.median(pts, axis=0)
    return {"points": pts, "centre": np.median(pts, axis=0), "pos": pos,
            "extent": None if out[2] is None else np.asarray(out[2], float).reshape(-1),
            "prompt": None}


def pose_of(prompt, min_score=None):
    kw = {} if min_score is None else {"min_score": float(min_score)}
    cloud = as_cloud(call("pose:%r" % prompt, get_object_pose, prompt, **kw))
    if cloud is not None:
        cloud["prompt"] = prompt
        cloud["score_floor"] = min_score
    return cloud


def near_gate(ref, max_xy, z_band, min_points, max_span, label):
    """Reject skies, planes, slivers, the robot's own body and far furniture."""
    def gate(cloud):
        pts = np.asarray(cloud["points"], float).reshape(-1, 3)
        c = cloud["centre"]
        if len(pts) < min_points:
            return "only %d points" % len(pts)
        span = float(np.max(np.ptp(pts, axis=0)))
        if span > max_span:
            return "span %.2f m" % span
        if z_band is not None and not (z_band[0] <= float(c[2]) <= z_band[1]):
            return "height %.2f m" % c[2]
        if BASE[0] is not None:
            db = float(np.linalg.norm(c[:2] - BASE[0][:2]))
            if not (MIN_BASE_DIST_M <= db <= MAX_BASE_DIST_M):
                return "%.2f m from base" % db
        if ref is not None:
            d = float(np.linalg.norm(c[:2] - ref["centre"][:2]))
            if d > max_xy:
                return "%.2f m from %s" % (d, label)
        return None
    return gate


def segment(prompts, label, gate, min_score=None):
    for prompt in prompts:
        cloud = pose_of(prompt, min_score=min_score)
        if cloud is None:
            log("%s: no confident detection for %r" % (label, prompt))
            continue
        reason = None if gate is None else gate(cloud)
        if reason:
            log("%s: rejected %r (%s)" % (label, prompt, reason))
            continue
        log("%s: accepted %r, %d pts, centre %s" %
            (label, prompt, len(cloud["points"]),
             np.round(cloud["centre"], 3).tolist()))
        return cloud
    return None


def best_mask(results):
    """Highest-score boolean mask from a SAM3 result list (best effort)."""
    best, best_score = None, -1.0
    if not isinstance(results, (list, tuple)):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("score", item.get("confidence", 0.0)) or 0.0)
        except Exception:
            score = 0.0
        raw = item.get("mask", item.get("segmentation", item.get("bool_mask")))
        if raw is None:
            continue
        mask = np.asarray(raw)
        if mask.ndim == 3:
            mask = mask[..., 0] if mask.shape[-1] <= 4 else mask[0]
        mask = mask > 0.5 if mask.dtype != bool else mask
        if score > best_score:
            best, best_score = mask, score
    return best


def handle_via_point(label="handle"):
    """Molmo point -> SAM3 point mask -> the same depth projection path."""
    obs = call("obs", get_env_observation)
    if obs is None:
        return None
    rgb = np.asarray(obs[0])
    for text in ("door handle", "cabinet handle", "handle"):
        hits = call("molmo", point_prompt_molmo, rgb, text)
        xy = None
        if isinstance(hits, dict):
            for _key, val in hits.items():
                try:
                    if val is not None and val[0] is not None and val[1] is not None:
                        xy = (float(val[0]), float(val[1]))
                        break
                except Exception:
                    continue
        if xy is None:
            log("%s: molmo gave no point for %r" % (label, text))
            continue
        masks = call("ptseg", segment_sam3_point_prompt, rgb, xy)
        mask = best_mask(masks)
        if mask is None:
            log("%s: no usable point-prompt mask for %r" % (label, text))
            continue
        cloud = as_cloud(call("pose:mask", get_object_pose, "door handle", mask=mask))
        if cloud is None:
            log("%s: mask projection gave no cloud" % label)
            continue
        cloud["prompt"] = "molmo:%s" % text
        log("%s: molmo mask cloud at %s (%d pts)" %
            (label, np.round(cloud["centre"], 3).tolist(), len(cloud["points"])))
        return cloud
    return None


def observe_scene(tag):
    """Fresh gated localization of support, body, door and handle."""
    out = {"support": None, "body": None, "door": None, "handle": None}
    out["support"] = segment(SUPPORT_PROMPTS, tag + ":support",
                             near_gate(None, 0.0, SUPPORT_Z_BAND,
                                       MIN_SUPPORT_POINTS, 3.0, "support"))
    support = out["support"] if out["support"] is not None else SCENE["support"]
    sup_top = dominant_z(support["points"]) if support is not None else None
    if sup_top is not None:
        log("%s: support dominant plane z=%.3f" % (tag, sup_top))

    body_band = BODY_Z_BAND
    if sup_top is not None:
        body_band = (max(BODY_Z_BAND[0], sup_top - 0.02), BODY_Z_BAND[1])
    out["body"] = segment(BODY_PROMPTS, tag + ":body",
                          near_gate(support, 1.50, body_band,
                                    MIN_BODY_POINTS, MAX_BODY_SPAN_M, "support"))
    if out["body"] is not None and sup_top is not None:
        zlo = float(np.percentile(out["body"]["points"][:, 2], 10))
        if not (-0.06 <= zlo - sup_top <= 0.16):
            log("%s: body rejected, its low edge (%.3f) does not sit on the "
                "support plane (%.3f)" % (tag, zlo, sup_top))
            out["body"] = None

    body = out["body"] if out["body"] is not None else SCENE["body"]
    ref = body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        z_band = (zlo - 0.05, zhi + 0.05)
    else:
        z_band = (0.25, 1.40)
    out["door"] = segment(DOOR_PROMPTS, tag + ":door",
                          near_gate(ref, 0.45, z_band, MIN_DOOR_POINTS,
                                    MAX_DOOR_SPAN_M, "body"))
    out["handle"] = segment(HANDLE_PROMPTS, tag + ":handle",
                            near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                      MAX_HANDLE_SPAN_M, "body"))
    if out["handle"] is None:
        relaxed = segment(HANDLE_PROMPTS, tag + ":handle-relaxed",
                          near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                                    MAX_HANDLE_SPAN_M, "body"), min_score=0.05)
        out["handle"] = relaxed
    if out["handle"] is None:
        got = handle_via_point(tag + ":handle-molmo")
        if got is not None:
            reason = near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS,
                               MAX_HANDLE_SPAN_M, "body")(got)
            if reason:
                log("%s: molmo handle cloud rejected (%s)" % (tag, reason))
            else:
                out["handle"] = got
    return out


def merge(old, new):
    out = dict(old or {})
    for key, val in (new or {}).items():
        if val is not None:
            out[key] = val
    return out


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------
def pinch_quat(frame):
    """Approach into the door face, close horizontally, binormal up."""
    x = -frame["n"]
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    return quat_from_R(np.column_stack([x, y, z]))


def edge_quat(frame, sign):
    """Approach along +/-t, close across the door thickness, binormal up."""
    x = sign * frame["t"]
    y = sign * frame["n"]
    z = np.cross(x, y)
    if float(z[2]) < 0.0:
        y = -y
        z = np.cross(x, y)
    return quat_from_R(np.column_stack([x, y, z]))


def make_plan(scene, seat=SEAT_DEEP_M):
    """Front frame + pinch geometry for the current scene estimate."""
    if BASE[0] is None:
        return None
    body, door, handle = scene.get("body"), scene.get("door"), scene.get("handle")
    ref = door if door is not None else body
    if ref is None:
        log("no plan: no body or door cloud")
        return None
    away = horiz(BASE[0] - ref["centre"])
    if away is None:
        return None
    frame = None
    if door is not None:
        frame = plane_frame(door["points"], away, min_pts=20)
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        if body is not None:
            pts = body["points"]
            zmax = float(np.max(pts[:, 2]))
            lower = pts[pts[:, 2] <= zmax - 0.04]
            if len(lower) < 20:
                lower = pts
            cand = plane_frame(lower, away, min_pts=20)
            if cand is not None and abs(float(cand["n"] @ away)) >= math.cos(math.radians(55)):
                frame = cand
    if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
        frame = {"t": perp(away), "n": away, "linearity": 0.0, "count": 0}
        log("front frame taken from the base heading only")
    else:
        log("front frame: n=%s t=%s linearity=%.0f pts=%d" %
            (np.round(frame["n"], 2).tolist(), np.round(frame["t"], 2).tolist(),
             frame["linearity"], frame["count"]))
    if ORIGIN["t"] is not None and float(np.asarray(ORIGIN["t"]) @ frame["t"]) < 0.0:
        # PCA gives the lateral axis up to sign; keep ONE sign for the whole
        # episode so the measured opening keeps accumulating instead of being
        # re-zeroed at every re-plan.
        frame["t"] = -np.asarray(frame["t"], float)
    if ORIGIN["t"] is None:
        ORIGIN["t"] = np.asarray(frame["t"], float).copy()
        ORIGIN["n"] = np.asarray(frame["n"], float).copy()
    face_proj = float(np.percentile(ref["points"][:, :2] @ frame["n"][:2], 90))
    plan = {"frame": frame, "n_out": frame["n"], "t_axis": frame["t"],
            "t_init": np.asarray(ORIGIN["t"], float), "away": away,
            "face_proj": face_proj,
            "seat": float(seat), "mode": None, "h0": None,
            "aim": None, "pre": None, "quat": None,
            "hinge0": None, "radius0": None}
    log("front face proj=%.3f (parent depth)" % face_proj)

    hf = band_face(handle["points"], frame, face_proj) if handle is not None else None
    if hf is not None and hf.get("reject"):
        log("handle band rejected: %s" % hf["reject"])
        hf = None
    if hf is not None:
        plan["mode"] = "handle"
        plan["h0"] = point_at(frame, hf["proj"], hf["tang"], hf["z"])
        plan["aim"] = point_at(frame, hf["proj"] - float(seat), hf["tang"], hf["z"])
        plan["pre"] = point_at(frame, hf["proj"] + PREGRASP_M, hf["tang"], hf["z"])
        plan["quat"] = pinch_quat(frame)
        plan["handle_band"] = hf
        prev = AIM_MEM[0]
        if prev is not None and MEM_GUARD[0]:
            jumped = float(np.linalg.norm(np.asarray(plan["aim"], float)
                                          - np.asarray(prev["aim"], float)))
            if jumped > HANDLE_MEM_TOL_M:
                # The door has never been measured open, so its handle cannot
                # have moved.  The arm parked at the bar occludes it, and a
                # re-observation taken there segments the forearm or the upper
                # panel instead: on recorded seeds that moved the "handle"
                # 0.06-0.16 m and 0.13 m in height.  The first estimate was
                # confirmed twice from two viewpoints within 2 mm.
                log("handle estimate jumped %.3f m while the door is still "
                    "shut: keeping the remembered aim %s"
                    % (jumped, np.round(np.asarray(prev["aim"], float), 3).tolist()))
                plan["aim"] = np.asarray(prev["aim"], float).copy()
                plan["pre"] = np.asarray(prev["pre"], float).copy()
                plan["h0"] = np.asarray(prev["h0"], float).copy()
                plan["handle_band"] = dict(prev["band"])
                hf = plan["handle_band"]
        AIM_MEM[0] = {"aim": np.asarray(plan["aim"], float).copy(),
                      "pre": np.asarray(plan["pre"], float).copy(),
                      "h0": np.asarray(plan["h0"], float).copy(),
                      "band": dict(hf)}
        HANDLE_MEM[0] = plan["h0"]
        # A handle is mounted near a door's FREE vertical edge, so the hinge is
        # the far edge of the front face and the handle moves toward it as the
        # door swings. Estimate that edge from the widest front-face cloud
        # available (door first, then the whole body) instead of from a panel
        # centre, which is unreliable when the door prompt returns a sliver.
        hinge0 = None
        cand = []
        for panel in (door, body):
            if panel is None:
                continue
            pt = np.asarray(panel["points"], float)
            pt = pt[np.all(np.isfinite(pt), axis=1)]
            if len(pt) < 30:
                continue
            proj = pt[:, :2] @ frame["n"][:2]
            tang = pt[:, :2] @ frame["t"][:2]
            near_face = proj >= float(np.percentile(proj, 65))
            tv = tang[near_face] if int(np.sum(near_face)) >= 20 else tang
            lo = float(np.percentile(tv, 3))
            hi = float(np.percentile(tv, 97))
            if (hi - lo) < 0.12:
                continue
            cand.append((hi - lo, lo, hi))
        if cand:
            # take the WIDEST front-face span: a partial "cabinet door"
            # segmentation can be a 2 cm sliver whose span endpoints say
            # nothing about the door's edges.
            span, lo, hi = max(cand)
            d_lo = abs(float(hf["tang"]) - lo)
            d_hi = abs(hi - float(hf["tang"]))
            hinge0 = 1.0 if d_lo < d_hi else -1.0
            far_edge = hi if d_lo < d_hi else lo
            r0 = abs(float(hf["tang"]) - far_edge)
            plan["radius0"] = float(min(max(r0, MIN_RADIUS_M), MAX_RADIUS_M))
            log("hinge prior %+0.0f: front face t-span [%.3f, %.3f], handle at "
                "%.3f (%.3f m from its near edge, %.2f m from the far edge, "
                "span %.2f m)" % (hinge0, lo, hi, float(hf["tang"]),
                                  min(d_lo, d_hi), r0, span))
        if hinge0 is None:
            hinge0 = -1.0
            log("hinge prior %+0.0f: no usable front-face span, default side"
                % hinge0)
        plan["hinge0"] = hinge0
        if plan.get("radius0") is None:
            # a single-leaf bedside door is ~0.3-0.4 m wide; the old 0.16 m
            # guess was the handle-to-panel-CENTRE distance, which made the
            # commanded angle advance ~2x faster than the real door.
            plan["radius0"] = float(DEFAULT_RADIUS_M)
            log("hinge radius prior %.2f m (no front-face span; default)"
                % plan["radius0"])
        if AIM_MEM[0] is not None:
            # keep the hinge/radius priors with the aim so a later re-plan can
            # be rebuilt from memory alone (see the fallback below)
            AIM_MEM[0]["hinge0"] = float(plan["hinge0"])
            AIM_MEM[0]["radius0"] = float(plan["radius0"])
        log("handle pinch: front %.3f tang %.3f z %.3f -> aim %s (seat %.3f)" %
            (hf["proj"], hf["tang"], hf["z"], np.round(plan["aim"], 3).tolist(),
             plan["seat"]))
        return plan

    # Nothing usable as a handle in THIS view, but the door has never been
    # measured open, so its handle cannot have moved: rebuild the pinch from the
    # remembered aim instead of dropping to the edge fallback.  On recorded
    # seeds the fallback's cross-thickness pose was IK-infeasible (0.05-0.06 m
    # position error), so that route ends with no grip and zero pull steps,
    # whereas the remembered aim was confirmed from two viewpoints.
    if MEM_GUARD[0] and AIM_MEM[0] is not None:
        prev = AIM_MEM[0]
        log("no usable handle band, but the door has never been opened: "
            "reusing the remembered handle aim %s"
            % np.round(np.asarray(prev["aim"], float), 3).tolist())
        plan["mode"] = "handle"
        plan["aim"] = np.asarray(prev["aim"], float).copy()
        plan["pre"] = np.asarray(prev["pre"], float).copy()
        plan["h0"] = np.asarray(prev["h0"], float).copy()
        plan["handle_band"] = dict(prev["band"])
        plan["quat"] = pinch_quat(frame)
        plan["hinge0"] = float(prev.get("hinge0") or -1.0)
        plan["radius0"] = float(prev.get("radius0") or DEFAULT_RADIUS_M)
        HANDLE_MEM[0] = plan["h0"]
        log("handle pinch (remembered): z %.3f -> aim %s (seat %.3f)"
            % (float(plan["h0"][2]), np.round(plan["aim"], 3).tolist(),
               plan["seat"]))
        return plan

    # fallback: pinch the door's free vertical edge across its thickness
    panel = door if door is not None else body
    pts = np.asarray(panel["points"], float)
    proj = pts[:, :2] @ frame["n"][:2]
    tang = pts[:, :2] @ frame["t"][:2]
    front = proj >= float(np.percentile(proj, 80))
    tvals = tang[front] if int(np.sum(front)) >= 10 else tang
    t_lo = float(np.percentile(tvals, 3))
    t_hi = float(np.percentile(tvals, 97))
    side = 1.0
    if HANDLE_MEM[0] is not None:
        mem_t = float(HANDLE_MEM[0][:2] @ frame["t"][:2])
        side = 1.0 if abs(mem_t - t_lo) <= abs(mem_t - t_hi) else -1.0
    t_edge = t_lo if side > 0 else t_hi
    approach = 1.0 if side > 0 else -1.0
    z_mid = float(np.median(pts[front, 2])) if int(np.sum(front)) >= 10 else float(np.median(pts[:, 2]))
    plan["mode"] = "edge"
    plan["h0"] = point_at(frame, face_proj, t_edge, z_mid)
    plan["aim"] = point_at(frame, face_proj - 0.010, t_edge - approach * 0.020, z_mid)
    plan["pre"] = point_at(frame, face_proj - 0.010, t_edge - approach * PREGRASP_M, z_mid)
    plan["quat"] = edge_quat(frame, approach)
    # the gripped free edge is one end of the panel, the hinge the other, so
    # "toward the hinge" is the approach direction.
    plan["hinge0"] = float(approach)
    plan["radius0"] = float(min(max(abs(t_hi - t_lo), MIN_RADIUS_M),
                                MAX_RADIUS_M))
    log("no handle; edge-pinch fallback on the %s edge (t=%.3f), hinge prior %+0.0f, "
        "radius prior %.2f m" % ("low" if side > 0 else "high", t_edge,
                                 float(plan["hinge0"]), plan["radius0"]))
    return plan


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------
def go_to_pose(goal, label):
    if goal is None:
        log("%s: no goal" % label)
        return False
    try:
        result = navigate_to_pose((float(goal[0]), float(goal[1]), float(goal[2])))
    except Exception as exc:
        call("nav:" + label, lambda: (_ for _ in ()).throw(exc))
        log("%s: navigate_to_pose raised %r" % (label, exc))
        return False
    if not isinstance(result, dict):
        return bool(result)
    ok = bool(result.get("success"))
    alt = bool(result.get("alternative_candidate_reached"))
    log("%s: success=%s alt=%s candidate=%s failure=%s final=%s" %
        (label, ok, alt, result.get("candidate_number"),
         result.get("failure_code"), result.get("final_pose")))
    return ok or alt


def dock_sane(goal, body):
    if goal is None:
        return False
    g = np.asarray(goal, float).reshape(-1)[:2]
    if BASE[0] is not None and float(np.linalg.norm(g - BASE[0][:2])) > 3.0:
        log("planner goal %.2f m away: not a local dock" %
            float(np.linalg.norm(g - BASE[0][:2])))
        return False
    if body is not None:
        d = float(np.linalg.norm(g - body["centre"][:2]))
        if not (0.25 <= d <= 1.40):
            log("planner goal %.2f m from the body cloud: rejected" % d)
            return False
    return True


def lane_goal(support):
    """One stand-off outside the support's edge on the base's own side."""
    if support is None or BASE[0] is None:
        return None
    pts = np.asarray(support["points"], float)
    top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
    if len(top) < 20:
        top = pts
    anchor = np.array([0.5 * (float(np.min(top[:, 0])) + float(np.max(top[:, 0]))),
                       0.5 * (float(np.min(top[:, 1])) + float(np.max(top[:, 1])))])
    d = horiz(np.array([anchor[0] - BASE[0][0], anchor[1] - BASE[0][1], 0.0]))
    if d is None:
        return None
    proj = (pts[:, :2] - anchor) @ d[:2]
    near = float(np.max(proj))
    g = anchor + d[:2] * (near + LANE_STANDOFF_M)
    yaw = math.atan2(anchor[1] - float(g[1]), anchor[0] - float(g[0]))
    log("lane dock (%.2f, %.2f, %+.2f) anchor=%s near=%.2f" %
        (g[0], g[1], wrap(yaw), np.round(anchor, 2).tolist(), near))
    return (float(g[0]), float(g[1]), wrap(yaw))


def dock(scene):
    support, body = scene.get("support"), scene.get("body")
    goal = None
    if support is not None and body is not None:
        pose = call("navpose", get_navigation_pose, support["points"], body["points"])
        if pose is not None:
            try:
                cand = tuple(float(v) for v in np.asarray(pose, float).reshape(-1)[:3])
            except Exception:
                cand = None
            if cand is not None and dock_sane(cand, body):
                goal = cand
                log("planner dock (%s) %.2f m from the body cloud" %
                    (np.round(cand, 2).tolist(),
                     float(np.linalg.norm(np.asarray(cand[:2]) - body["centre"][:2]))))
    if goal is None:
        goal = lane_goal(support)
    if goal is None:
        return False
    if BASE[0] is not None and float(np.linalg.norm(np.asarray(goal[:2]) - BASE[0][:2])) < 0.12:
        log("already within 0.12 m of the dock pose; not driving")
        return True
    return go_to_pose(goal, "dock")


# ---------------------------------------------------------------------------
# grasp + pull
# ---------------------------------------------------------------------------
# ---- frozen generated decision tools ---------------------------------------
# Exact aliases used by this program.  The close decision and the per-arc-step
# decision are separate declared slots, so the program can keep the proven
# close contract and add the signed pad-pair contract on the arc, or use the
# signed contract for both.
CLOSE_ALIAS = "trial_w03_p01"
ARC_ALIAS = "trial_w04_p01"
CLOSE_SIGNED = False    # True: signed pad-pair contract; False: action/attribution contract
LOCAL_RECLOSE = False  # True: one bounded local re-pinch before a lost drag is given up
PINCH_STATES = ("seated_bilateral", "off_centre", "single_pad", "closed_empty",
                "pads_not_seated_wide")
PINCH_CORRECTIONS = ("hold", "shift_lateral", "deepen")
PINCH_SIDES = ("left", "right", "centre", "unknown")
# The signed contract reports bar_side in the gripper's own pad order ('left'
# is the left pad).  The plan's pinch pose is built with gripper +X into the
# door and gripper +Y along the measured lateral axis t, so the left pad is the
# +t pad and 'left' means "shift toward +t".  This is a declared engineering
# mapping of the pad order, not a world-frame direction.
BAR_SIDE_AXIS_SIGN = 1.0
PINCH_ATTRIBUTIONS = ("none", "wide_pair", "asymmetric_pair", "unilateral_miss",
                      "slipped_past", "unattributed_contact", "no_object")
FINGER_FLOOR_RAD = 0.002        # declared Lift2 finger-model contact floor
FINGER_OPEN_LIMIT_RAD = 0.0435  # declared Lift2 fully-open pad aperture
TIGHT_PAD_LIMIT_RAD = 0.010875  # widest pad aperture still pinching the thin bar
PAD_SPAN_TOLERANCE_RAD = 0.0025 # largest accepted |left - right| of two stopped pads
LATERAL_SIDE_STEP_M = 0.010     # shift toward the reported bar side when the measured offset is ~0
RECLOSE_BACK_M = 0.020          # local re-pinch: come back out of the door by this much
RECLOSE_MAX = 1                 # local re-pinches per pull phase


def joint_state20():
    """One 20D joint read: (left finger apertures rad, full state) or (None, None)."""
    j = call("joints", get_current_joint_positions)
    if j is None:
        return None, None
    try:
        a = np.asarray(j, float).reshape(-1)
    except Exception:
        return None, None
    if a.size != 20 or not np.all(np.isfinite(a)):
        return None, None
    return (float(a[16]), float(a[17])), a


def local_pinch(joints20):
    """The policy's own strict measured fallback for a tool-runtime failure.

    Used ONLY when the generated decision tool could not be invoked at all (a
    runtime/transport error, never a contract rejection).  It applies exactly
    the declared finger model - a pad counts when its aperture is strictly
    above the contact floor and strictly below the open limit - and it admits a
    pull only for two measured pads that are ALSO inside the declared usability
    limits of the frozen contract (widest pad at or below TIGHT_PAD_LIMIT_RAD,
    |left - right| at or below PAD_SPAN_TOLERANCE_RAD).  The fallback therefore
    keeps the frozen constraint instead of widening it: an air close, a wide
    pad pair and an asymmetric pair all forbid the pull.
    """
    rec = {"state": None, "sides": None, "pads": None, "report_trustworthy": None}
    if joints20 is None:
        return "no-decision", rec
    try:
        a = [float(joints20[16]), float(joints20[17])]
    except Exception:
        return "no-decision", rec
    if not all(np.isfinite(a) for _ in a):
        return "no-decision", rec
    sides = 0
    for v in a:
        if v > FINGER_FLOOR_RAD and v < FINGER_OPEN_LIMIT_RAD:
            sides += 1
    if sides == 2:
        state = "bilateral"
    elif sides == 1:
        state = "unilateral"
    else:
        state = "open" if min(a) >= FINGER_OPEN_LIMIT_RAD else "empty"
    rec.update({"state": state, "sides": sides,
                "pads": [round(a[0], 4), round(a[1], 4)]})
    tight = max(a) <= TIGHT_PAD_LIMIT_RAD
    symmetric = abs(a[0] - a[1]) <= PAD_SPAN_TOLERANCE_RAD
    rec["usable"] = bool(sides == 2 and tight and symmetric)
    return ("commit" if rec["usable"] else
            ("reseat" if sides >= 1 else "abandon")), rec


def _joint_inputs(joints20):
    """Exactly the five declared public fields of the signed pad-pair contract."""
    return {"joint_positions_20": (None if joints20 is None else
                                   [float(x) for x in joints20]),
            "finger_contact_epsilon_rad": FINGER_FLOOR_RAD,
            "finger_open_limit_rad": FINGER_OPEN_LIMIT_RAD,
            "tight_pad_limit_rad": TIGHT_PAD_LIMIT_RAD,
            "pad_span_tolerance_rad": PAD_SPAN_TOLERANCE_RAD}


def _consume_signed(out, rec):
    """Consume the signed pad-pair contract: True retained, False not, None no decision.

    The declared answer is one of five ordered pad-pair states plus `retain`,
    the signed `bar_side` and the `correction` to apply.  A contract rejection
    is not a decision; a null/missing measurement is never repaired with
    defaults; an incomplete answer is no decision; and a `retain` that its own
    echoed apertures do not support under the same declared limits (both pads
    strictly above the contact floor, widest at or below the tight limit, span
    at or below the tolerance) is no decision rather than a pull.
    """
    if not isinstance(out, dict):
        rec["branch"] = "no-output"
        return None
    if out.get("rejected") is True:
        rec["branch"] = "rejected"
        rec["reason"] = out.get("reason")
        return None
    state = out.get("pinch_state")
    if state not in PINCH_STATES:
        rec["branch"] = "unusable-state"
        return None
    try:
        pads = [float(out["pad_apertures_rad"][0]),
                float(out["pad_apertures_rad"][1])]
    except Exception:
        pads = None
    ret = out.get("retain")
    rec["state"] = state
    rec["retain"] = ret if isinstance(ret, bool) else None
    rec["bar_side"] = (out.get("bar_side") if out.get("bar_side") in PINCH_SIDES
                       else "unknown")
    rec["correction"] = (out.get("correction")
                         if out.get("correction") in PINCH_CORRECTIONS else None)
    rec["pads"] = None if pads is None else [round(pads[0], 4), round(pads[1], 4)]
    try:
        rec["span"] = round(float(out.get("pad_span_rad")), 5)
    except Exception:
        rec["span"] = None
    if (pads is None or not all(np.isfinite(p) for p in pads)
            or rec["retain"] is None or rec["correction"] is None):
        rec["branch"] = "incomplete"
        return None
    consistent = (min(pads) > FINGER_FLOOR_RAD
                  and max(pads) <= TIGHT_PAD_LIMIT_RAD
                  and abs(pads[0] - pads[1]) <= PAD_SPAN_TOLERANCE_RAD)
    rec["consistent"] = bool(consistent)
    rec["branch"] = state
    if rec["retain"] is True or state == "seated_bilateral":
        if rec["retain"] is True and state == "seated_bilateral" and consistent:
            return True
        rec["branch"] = "inconsistent-retain"
        return None
    return False


def _consume_legacy(out, rec):
    """Consume the action/attribution contract of the pool's previous revision."""
    if not isinstance(out, dict):
        rec["branch"] = "no-output"
        return None
    if out.get("rejected") is True:
        rec["branch"] = "rejected"
        rec["reason"] = out.get("reason")
        return None
    action = out.get("action")
    if action not in ("commit", "reseat", "abandon"):
        rec["branch"] = "no-action"
        return None
    rec["branch"] = action
    rec["state"] = out.get("grip_state")
    rec["sides"] = out.get("pinch_sides")
    rec["pads"] = out.get("pad_apertures_rad")
    rec["report_trustworthy"] = out.get("hand_report_trustworthy")
    raw_attr = out.get("failure_attribution")
    rec["attribution"] = raw_attr if raw_attr in PINCH_ATTRIBUTIONS else None
    if action == "commit" and rec["state"] == "bilateral" and rec["sides"] == 2:
        return True
    return False


def pinch_gate(closed, inhand, joints20, fingers, tag):
    """Consume the measured close decision inside its own effect scope.

    The frozen decision tool turns the measured 20D joint read (entries 16/17
    are the two pad apertures) plus the caller's declared finger model into a
    pinch decision.  The captured public context is taken AFTER that joint read
    and the returned branch, its consumption and the real recovery action all
    stay inside the same effect scope.

    A pull is admitted only for a retained bilateral pinch; a definite
    non-retained pair opens the pads and forbids the pull; a contract
    rejection, an incomplete answer and missing telemetry are no decision (the
    pads are opened and the state is re-read, never defaulted).  Only a runtime
    failure to invoke the tool at all (never a contract rejection) falls back to
    the policy's OWN strict measured decision over the same public joint read,
    which applies the same tight and symmetric limits.

    Returns (label, record) with label in commit / reseat / abandon /
    no-decision.
    """
    rec = {"close": None if closed is None else bool(closed),
           "inhand": None if inhand is None else bool(inhand),
           "fingers": None if fingers is None else
           [round(float(fingers[0]), 4), round(float(fingers[1]), 4)],
           "branch": None, "state": None, "sides": None, "pads": None,
           "retain": None, "bar_side": None, "correction": None, "span": None,
           "consistent": None, "reason": None,
           "report_trustworthy": None, "attribution": None}
    if joints20 is None:
        # Declared missing-evidence case: no measured pad pair exists, so the
        # consumer re-reads state instead of pulling.  Nothing is defaulted.
        log("%s: no 20D joint read after the close - no decision, opening" % tag)
        call("open", open_gripper, ARM)
        rec["branch"] = "no-telemetry"
        return "no-decision", rec
    inputs = _joint_inputs(joints20)
    tools = TOOLS[0]
    if tools is None:
        log("%s: pinch gate has no tool runtime - opening, no pull" % tag)
        call("open", open_gripper, ARM)
        rec["branch"] = "no-runtime"
        return "no-decision", rec
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("%s: pinch gate context unavailable (%r)" % (tag, exc))
        context = None
    decision = None
    call_error = False
    scope_error = False
    try:
        with tools.effect(context) as scope:
            out = None
            try:
                out = scope.call(CLOSE_ALIAS, inputs=inputs)
            except Exception as exc:
                call_error = True
                log("%s: pinch gate call raised %r - no decision from the tool"
                    % (tag, exc))
            if CLOSE_SIGNED:
                decision = _consume_signed(out, rec)
            else:
                decision = _consume_legacy(out, rec)
            log("%s: pinch gate %s -> %s (state=%s retain=%s pads=%s side=%s "
                "correction=%s attribution=%s close=%s inhand=%s)"
                % (tag, CLOSE_ALIAS, rec["branch"], rec["state"], rec["retain"],
                   rec["pads"], rec["bar_side"], rec["correction"],
                   rec["attribution"], rec["close"], rec["inhand"]))
            if decision is True:
                save("t12_" + tag + "_pinch")
            else:
                # Frozen handling: without a retained bilateral pinch this
                # pinch is never pulled; open the pads and keep the budget.
                call("open", open_gripper, ARM)
                save("t12_" + tag + "_nogrip")
    except Exception as exc:
        scope_error = True
        log("%s: pinch gate scope failed (%r) - no decision from the tool"
            % (tag, exc))
    if call_error or scope_error:
        # A runtime failure is not a contract rejection: the tool returned no
        # branch, so the policy falls back to its OWN strict measured decision
        # over the same public joint read instead of pulling unmeasured.
        label, local = local_pinch(joints20)
        rec["branch"] = "local-fallback-" + label
        rec["state"] = local.get("state")
        rec["sides"] = local.get("sides")
        rec["pads"] = local.get("pads")
        log("%s: pinch gate unavailable -> own strict measured fallback %s "
            "(state %s, pads %s)" % (tag, label, rec["state"], rec["pads"]))
        if label != "commit":
            call("open", open_gripper, ARM)
        return label, rec
    if decision is True:
        return "commit", rec
    if not CLOSE_SIGNED and rec["branch"] == "abandon":
        return "abandon", rec
    if decision is False:
        return "reseat", rec
    return "no-decision", rec


def retention_gate(joints20, tag):
    """Re-judge ONE arc step with the same frozen signed decision tool.

    The capability is declared reusable at the close attempt and on every step
    of the pull arc, and the measured 20D joint state is its whole input, so the
    pads are re-judged from the same public read the close was judged from.  A
    retained pair lets the drag continue; a definite non-retained pair stops it
    and the pads are opened INSIDE the same effect scope, because that release
    is the real recovery action the decision authorises.

    Returns (keep, record): True retained, False definitely not retained,
    None no decision (a rejection, an incomplete answer or missing telemetry,
    which is never treated as a pass).
    """
    rec = {"state": None, "retain": None, "bar_side": None, "correction": None,
           "pads": None, "span": None, "consistent": None, "branch": None,
           "reason": None}
    if joints20 is None:
        rec["branch"] = "no-telemetry"
        return None, rec
    tools = TOOLS[0]
    if tools is None:
        rec["branch"] = "no-runtime"
        return None, rec
    try:
        context = tools.latest_observation()
    except Exception as exc:
        log("%s: arc retention context unavailable (%r)" % (tag, exc))
        context = None
    keep = None
    failed = False
    try:
        with tools.effect(context) as scope:
            out = None
            try:
                out = scope.call(ARC_ALIAS, inputs=_joint_inputs(joints20))
            except Exception as exc:
                failed = True
                log("%s: arc retention call raised %r - no decision" % (tag, exc))
            keep = _consume_signed(out, rec)
            if keep is True:
                # retained: nothing has to be actuated from this decision
                pass
            else:
                log("%s: arc retention %s (state %s, pads %s, side %s, "
                    "correction %s) - opening the pads and stopping the drag"
                    % (tag, rec["branch"], rec["state"], rec["pads"],
                       rec["bar_side"], rec["correction"]))
                call("open", open_gripper, ARM)
                save("t12_" + tag + "_arclost")
    except Exception as exc:
        failed = True
        log("%s: arc retention scope failed (%r) - no decision" % (tag, exc))
    if failed:
        label, local = local_pinch(joints20)
        rec["branch"] = "local-fallback-" + label
        rec["state"] = local.get("state")
        rec["pads"] = local.get("pads")
        log("%s: arc retention unavailable -> own strict measured rule %s "
            "(state %s, pads %s)" % (tag, label, rec["state"], rec["pads"]))
        return (True if label == "commit" else False), rec
    return keep, rec

def R_from_quat(q_xyzw):
    """Rotation matrix of an XYZW quaternion (world <- gripper axes)."""
    x, y, z, w = (float(v) for v in np.asarray(q_xyzw, float).reshape(4))
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if not np.isfinite(n) or n <= 1e-9:
        return None
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)]],
        float)


def sampler_seat(plan, tag):
    """A grasp-model seat for the SAME public handle detection.

    The geometric seat is built from the measured handle BAND (front-most 8 mm
    of the cloud, its tangential median and its height median).  When that band
    is mis-segmented the seat is confidently wrong, every measured correction
    repeats it, and the pads close on air.  sample_grasp_pose proposes poses
    from the same handle detection through the grasp model instead, i.e. an
    independent estimate of where a parallel jaw can actually close on the part.

    Only candidates whose approach axis (gripper +X) points into the door within
    55 deg of the measured door normal are kept: the pull that follows rotates
    the wrist about the door's vertical axis, which assumes a pinch that enters
    the door face rather than a top-down or side pinch.  The best-aligned
    candidate is returned; None means "keep the measured band seat".
    """
    out = call("grasp-sample", sample_grasp_pose, "door handle", 0.06, 3, 0.0)
    if not isinstance(out, (list, tuple)) or len(out) != 2:
        log("%s: grasp sampler gave no aligned candidate lists" % tag)
        return None
    pres, grasps = out
    if not isinstance(pres, (list, tuple)) or not isinstance(grasps, (list, tuple)):
        log("%s: grasp sampler lists are not sequences" % tag)
        return None
    if len(pres) == 0 or len(pres) != len(grasps):
        log("%s: grasp sampler gave %d pregrasp / %d grasp candidates"
            % (tag, len(pres), len(grasps)))
        return None
    n_out = unit(plan.get("n_out"))
    if n_out is None:
        return None
    best = None
    for idx in range(min(3, len(pres), len(grasps))):
        try:
            ppos = np.asarray(pres[idx][0], float).reshape(3)
            pquat = np.asarray(pres[idx][1], float).reshape(4)
            gpos = np.asarray(grasps[idx][0], float).reshape(3)
            gquat = np.asarray(grasps[idx][1], float).reshape(4)
        except Exception:
            log("%s: sampled grasp %d is not a (position, quaternion) pair"
                % (tag, idx))
            continue
        R = R_from_quat(gquat)
        if R is None:
            continue
        align = float(R[:, 0] @ (-n_out))
        log("%s: sampled grasp %d grasp=%s approach·(-n)=%+.2f"
            % (tag, idx, np.round(gpos, 3).tolist(), align))
        if align < math.cos(math.radians(55.0)):
            continue
        if best is None or align > best[0]:
            best = (align, ppos, pquat, gpos, gquat)
    if best is None:
        log("%s: no sampled grasp enters the door face - keeping the measured "
            "band seat" % tag)
        return None
    log("%s: sampled seat selected (alignment %+.2f): pregrasp %s grasp %s"
        % (tag, best[0], np.round(best[1], 3).tolist(),
           np.round(best[3], 3).tolist()))
    return {"pre": best[1], "pre_quat": best[2], "grasp": best[3], "quat": best[4]}


def reach_and_grasp(scene, plan, tag):
    """Pregrasp, seat the pinch, close, and verify the grip from the FINGERS.

    Close-first.  The previous version treated the seat as a servo problem: every
    correction was bought with a full-length contact move (20-35 s each), a miss
    over 0.035 m threw the seat away and restarted the whole ladder, and the
    empty-pinch branch walked all the way back to the pregrasp before retrying.
    On the recorded seeds that spent 100-240 s and five to seven long moves on a
    0.06 m approach, so seven seeds never closed the jaws at all (0 pull steps)
    or closed with 240 s gone - while a 3 cm short seat had in fact produced a
    held pinch.  Finger telemetry is nearly free, so it, not the Cartesian
    residual, now decides: seat once, close, and only spend another move if the
    fingers say nothing (or only one pad) is on the bar.

    Returns (ok, plan, scene, grip).
    """
    seat_deadline = elapsed() + SEAT_BUDGET_S
    nudges = 0
    plan = make_plan(scene, seat=SEAT_DEEP_M)
    if plan is None:
        return False, plan, scene, "noplan"
    for _ in range(2):
        if ik_ok(plan["pre"], plan["quat"]) and ik_ok(plan["aim"], plan["quat"]):
            break
        if nudges >= MAX_NUDGES:
            log("%s: grasp pose still unreachable after %d nudges" % (tag, nudges))
            return False, plan, scene, "unreachable"
        nudges += 1
        res = call("nudge", navigate_relative, NUDGE_M, 0.0, 0.0)
        good = isinstance(res, dict) and bool(res.get("success"))
        log("%s: grasp pose not IK-reachable; forward nudge %d success=%s"
            % (tag, nudges, good))
        if not good:
            return False, plan, scene, "unreachable"
        fresh_base()
        scene = merge(scene, observe_scene(tag + "-nudge"))
        plan = make_plan(scene, seat=SEAT_DEEP_M)
        if plan is None:
            return False, plan, scene, "noplan"
    quat = plan["quat"]
    fr = plan["frame"]
    hb = plan.get("handle_band") or {}
    log("%s: pregrasp %s aim %s seat %.3f"
        % (tag, np.round(plan["pre"], 3).tolist(),
           np.round(plan["aim"], 3).tolist(), plan["seat"]))
    ok1, _ = servo_to(plan["pre"], quat, tag + "-pre", tol_m=0.030, tries=1,
                      max_steps=SEAT_STEPS)
    if not ok1:
        log("%s: pregrasp not reached; closing from where the hand is" % tag)
    cls = "unknown"
    fingers = None
    gate0 = None            # gate record of the PREVIOUS close attempt
    # Try the independent grasp-model seat first; every later step stays gated
    # by the same measured pinch decision, so a sampled seat that does not hold
    # the bar costs one close and nothing else.
    sampled = sampler_seat(plan, tag) if not HALT[0] else None
    if sampled is not None and not HALT[0] and elapsed() < GRASP_END_S:
        okp, _ = servo_to(sampled["pre"], sampled["pre_quat"], tag + "-sp-pre",
                          tol_m=0.030, tries=1, max_steps=SEAT_STEPS)
        okg, _ = servo_to(sampled["grasp"], sampled["quat"], tag + "-sp-grasp",
                          tol_m=SEAT_TOL_M, tries=1, max_steps=SEAT_STEPS)
        gcur = tcp_now()
        gresid = (None if gcur is None else
                  float(np.linalg.norm(np.asarray(gcur, float)
                                       - np.asarray(sampled["grasp"], float))))
        log("%s: sampled seat reached pre=%s grasp=%s residual %s"
            % (tag, okp, okg, "n/a" if gresid is None else "%.3f m" % gresid))
        if gresid is not None and gresid <= SEAT_ACCEPT_M:
            save("t12_" + tag + "_sseat")
            closed = call("close", close_gripper, ARM)
            inhand = call("inhand", check_object_in_hand, ARM)
            fingers, joints20 = joint_state20()
            cls, gate = pinch_gate(closed, inhand, joints20, fingers, tag)
            gate0 = dict(gate or {})
            RESULT.setdefault("grips", []).append(
                {"tag": tag + "-sampled", "close": closed, "inhand": inhand,
                 "fingers": None if fingers is None else
                 [round(fingers[0], 4), round(fingers[1], 4)],
                 "class": cls, "seat": "sampled", "gate": gate, "depth": None})
            log("%s: sampled seat close_gripper=%s check_object_in_hand=%s "
                "fingers=%s -> %s"
                % (tag, closed, inhand,
                   "n/a" if fingers is None else
                   "[%.4f, %.4f]" % (fingers[0], fingers[1]), cls))
            if cls == "commit":
                # The pull must follow the wrist that really seated the pads on
                # the bar, and hold its measured height, not the band pose this
                # grasp never reached.
                plan["quat"] = sampled["quat"]
                plan["aim"] = np.asarray(sampled["grasp"], float).reshape(3)
                return True, plan, scene, "held"
            log("%s: sampled seat rejected by the measured gate (%s) - the band "
                "seat follows" % (tag, cls))
    for k in range(3):
        if HALT[0]:
            return False, plan, scene, "halt"
        if elapsed() > GRASP_END_S:
            log("%s: grasp phase budget spent" % tag)
            break
        goal = np.asarray(plan["aim"], float).reshape(3)
        if k > 0:
            cur0 = tcp_now()
            # The retry is MEASURED, not a fixed ladder.  What the fingers said
            # says whether anything is between the pads; the measured pinch depth
            # says which way to move.  A pinch a long way IN FRONT of the bar
            # (depth < target) has to go deeper, one that overshot past it
            # (depth > target) has to come back out - on a recorded seed the
            # hand ended 0.036 m behind the handle front, i.e. through the bar
            # and into the door, so the jaws closed on nothing and a fixed
            # "always deepen" ladder would have made it worse.  Sideways, the
            # measured handle centre moves the pinch onto the bar.
            off = 0.0
            if cur0 is not None and "tang" in hb:
                t_cur = float(np.asarray(cur0, float)[:2] @ fr["t"][:2])
                off = float(hb["tang"]) - t_cur
                # The measured offsets after a short seat are 0.06-0.10 m, so
                # the old 24 mm cap could never recover one; move by what the
                # measurement says (bounded by the door's own half width).
                off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, off))
            corr = -DEEPEN_M
            if cur0 is not None and hb:
                d_now = float(hb.get("proj", 0.0)) - float(np.asarray(cur0, float)[:2] @ fr["n"][:2])
                corr = max(-RETRY_DEPTH_MAX_M,
                           min(RETRY_BACK_MAX_M, d_now - SEAT_TARGET_M))
            # An AIR close (both pads below GRIP_MIN_RAD, so the jaws met each
            # other) is the dominant recorded failure class of this round.  In
            # exactly those cases the measured depth and lateral corrections
            # can be ~0 - the hand WAS on the handle's normal/lateral position -
            # so repeating the same seat repeats the same air close.  Height is
            # the one degree of freedom this measured ladder never corrects, so
            # alternate a bounded vertical offset around the measured band and
            # let the next close search either side of it once each.
            air_close = (fingers is not None
                         and float(max(fingers)) < GRIP_MIN_RAD)
            # The frozen tool also reports WHY the pads did not form a usable
            # pinch, one discrete label per close attempt.  The label selects
            # the direction and size of the next seat: it is the only evidence
            # about WHERE the bar was relative to the pads, so the measured
            # corrections below are steered by it instead of being repeated
            # unchanged (an air close used to be re-seated along the same line
            # until the retry budget ran out).
            z_off = 0.0
            attrib = (gate0 or {}).get("attribution")
            if CLOSE_SIGNED:
                # The signed pad-pair contract says WHERE the pair failed:
                # shift_lateral (off_centre / single_pad) means the pads are off
                # the bar sideways and bar_side names the side the bar was
                # pressed against; deepen (closed_empty / pads_not_seated_wide)
                # means the pads never closed on the object, so the seat has to
                # go further in.  The measured offset from the handle band is
                # preferred whenever it is large enough to be real; the signed
                # side is only used to break the ~0 tie the band cannot.
                corr_kind = (gate0 or {}).get("correction")
                corr_state = (gate0 or {}).get("state")
                side = (gate0 or {}).get("bar_side")
                if corr_kind == "shift_lateral":
                    if abs(off) >= 0.006:
                        off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, 1.5 * off))
                    elif side in ("left", "right"):
                        sign = 1.0 if side == "left" else -1.0
                        off = BAR_SIDE_AXIS_SIGN * sign * LATERAL_SIDE_STEP_M
                    if corr_state == "single_pad":
                        # only one pad ever touched: the hand is still beside
                        # the bar, so take a little more depth as well
                        corr = max(corr, 0.0) - 0.5 * DEEPEN_M
                        z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M
                    else:
                        # both pads touched but off centre: keep the depth and
                        # spend the correction sideways
                        corr = min(max(corr, 0.0), 0.5 * DEEPEN_M)
                else:
                    # "deepen": the pads ran past the object or never met it
                    corr = min(corr, 0.0) - DEEPEN_M
                    z_off = -Z_SWEEP_M if (k % 2 == 1) else Z_SWEEP_M
            else:
                if attrib == "slipped_past":
                    # The pads ran to their closed stop WITH a contact report: the
                    # bar went through the gap, so the pinch sat too deep.  Come
                    # back out by a bounded step instead of deepening again.
                    corr = max(corr, DEEPEN_M)
                    z_off = -Z_SWEEP_M if (k % 2 == 1) else Z_SWEEP_M
                elif attrib == "wide_pair":
                    # Two pads stopped, but wider apart than the thin bar: something
                    # thicker (or two features) is in the gap.  Deepen a little and
                    # search the height the other way.
                    corr = min(corr, 0.0) - DEEPEN_M
                    z_off = -Z_SWEEP_M if (k % 2 == 1) else Z_SWEEP_M
                elif attrib == "asymmetric_pair":
                    # One pad stopped early: the pinch met the bar edge-on.  Take a
                    # larger share of the measured lateral offset, come back OUT a
                    # little, and sweep the height instead of pushing deeper.
                    off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, 1.5 * off))
                    corr = min(max(corr, 0.0), 0.5 * DEEPEN_M)
                    z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M
                elif attrib == "unilateral_miss":
                    # Only one pad ever touched: the hand is still beside the bar.
                    # Spend the full measured lateral offset and a small extra
                    # depth, and move the height off the line that just failed.
                    off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, 1.5 * off))
                    corr = max(corr, 0.0) - 0.5 * DEEPEN_M
                    z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M
                elif attrib == "unattributed_contact":
                    # A contact was reported yet no pad stopped: the bar was in the
                    # gap and slipped out of it.  Close again a little shallower.
                    corr = max(corr, 0.5 * DEEPEN_M)
                    z_off = -Z_SWEEP_M if (k % 2 == 1) else Z_SWEEP_M
                elif attrib == "no_object":
                    # Nothing at all was between the pads.  When the measured depth
                    # and lateral corrections are already ~0 the hand sat where the
                    # band says the bar is, and height is the freedom this ladder
                    # never corrected: sweep it either side of the measured band and
                    # dither the depth, so the search is a small box, not one line.
                    if abs(corr) < 0.005 and abs(off) < 0.005:
                        z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M
                        corr = 0.008 if (k % 2 == 1) else -0.008
                    else:
                        z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M
                elif air_close:
                    z_off = Z_SWEEP_M if (k % 2 == 1) else -Z_SWEEP_M

            goal = (np.asarray(plan["aim"], float) + fr["n"] * corr
                    + fr["t"] * off + np.array([0.0, 0.0, z_off]))
            log("%s: close %d was %s (fingers %s, air close=%s, attribution=%s,"
                " signed %s/%s/%s) -> re-seat %+.3f m along the door normal,"
                " %+.3f m sideways, %+.3f m in height"
                % (tag, k, cls,
                   "n/a" if fingers is None else "[%.4f, %.4f]" % (fingers[0], fingers[1]),
                   air_close, attrib, (gate0 or {}).get("state"),
                   (gate0 or {}).get("bar_side"), (gate0 or {}).get("correction"),
                   corr, off, z_off))
        else:
            goal = np.asarray(plan["aim"], float)
        if elapsed() > seat_deadline:
            log("%s: seat budget spent (%.1f s) - closing where the hand is"
                % (tag, elapsed()))
        # Seat legs.  A seating target that only the arm's far IK branch can
        # reach is executed as one long joint path at a fixed step budget, and
        # on the recorded seeds it ended 0.06-0.10 m sideways of the bar with
        # the jaws then closing on air.  Rather than closing there and paying a
        # 9 s open + 9 s close to try again, walk the SAME Cartesian goal again:
        # each fresh solve_ik starts from the configuration the arm actually
        # reached, so every leg only has to cover the remainder.
        ok2 = False
        tcp = None
        for leg in range(SEAT_LEGS):
            lab = ("%s-seat%d" % (tag, k + 1) if leg == 0 else
                   "%s-seat%d.%d" % (tag, k + 1, leg + 1))
            ok2, tcp = servo_to(goal, quat, lab, tol_m=SEAT_TOL_M, tries=1,
                                max_steps=SEAT_STEPS, settle_steps=4)
            cur = tcp_now()
            if cur is not None:
                resid = float(np.linalg.norm(np.asarray(cur, float) - goal))
            else:
                resid = None
            if ok2 or resid is None or resid <= SEAT_ACCEPT_M:
                break
            if HALT[0] or elapsed() > seat_deadline:
                break
            log("%s: seat%d still %.3f m short after leg %d - re-solving from "
                "the arm it reached" % (tag, k + 1, resid, leg + 1))
        cur = tcp_now()
        depth = None
        if cur is not None and hb:
            depth = float(hb.get("proj", 0.0)) - float(np.asarray(cur, float)[:2] @ fr["n"][:2])
        if ok2:
            log("%s: seat%d reached at %s (pinch %.3f m behind the handle front)"
                % (tag, k + 1, np.round(np.asarray(cur, float), 3).tolist(),
                   -1.0 if depth is None else depth))
        else:
            miss = None if cur is None else float(
                np.linalg.norm(np.asarray(cur, float) - goal))
            log("%s: seat%d short (miss %s, pinch %.3f m) - closing anyway"
                % (tag, k + 1, "n/a" if miss is None else "%.3f m" % miss,
                   -1.0 if depth is None else depth))
        save("t12_" + tag + "_seat")
        closed = call("close", close_gripper, ARM)
        inhand = call("inhand", check_object_in_hand, ARM)
        fingers, joints20 = joint_state20()
        cls, gate = pinch_gate(closed, inhand, joints20, fingers, tag)
        gate0 = dict(gate or {})
        RESULT.setdefault("grips", []).append(
            {"tag": tag, "close": closed, "inhand": inhand,
             "fingers": None if fingers is None else
             [round(fingers[0], 4), round(fingers[1], 4)],
             "class": cls, "seat": plan["seat"], "gate": gate,
             "depth": None if depth is None else round(float(depth), 3)})
        log("%s: close_gripper=%s check_object_in_hand=%s fingers=%s -> %s"
            % (tag, closed, inhand,
               "n/a" if fingers is None else
               "[%.4f, %.4f]" % (fingers[0], fingers[1]), cls))
        if cls == "commit":
            # Only a bilateral measured pinch (two pads stopped on the bar)
            # admits the pull; the pads were left closed by the gate.  The pull
            # has to follow the wrist that ACTUALLY holds the bar (a re-seat may
            # have been executed on the arm's other branch), so the executed
            # grasp orientation is carried into the plan the pull reads.
            plan["quat"] = quat
            return True, plan, scene, "held"
        # reseat / abandon / no decision: the pads are already open and this
        # pinch must not be pulled.  A reseat is re-solved from the measured
        # depth/lateral shortfall at the top of the next iteration; an empty
        # or unilateral close never spends the pull phase.
        log("%s: close %d rejected by the measured gate (%s, state %s) - "
            "no pull; re-seating on the measured shortfall"
            % (tag, k + 1, cls, RESULT["grips"][-1]["gate"].get("state")))
        if elapsed() > seat_deadline or k >= 2:
            break
    # Every path that reaches here failed the measured gate: nothing is
    # between the pads (or the telemetry/contract gave no usable decision), so
    # no pull is allowed.  The caller decides whether another grasp is
    # affordable; an unmeasured pinch only pushes the door.
    log("%s: no measured bilateral pinch after the close ladder (%s); "
        "keeping the pull budget" % (tag, cls))
    return False, plan, scene, cls


def opening_measure(scene, plan, want_handle):
    """Best available opening estimate in degrees, plus hinge/radius evidence."""
    out = {"deg": None, "source": None, "handle_pt": None}
    body = scene.get("body")
    door = scene.get("door")
    ref = door if door is not None else body
    if ref is not None:
        zlo = float(np.percentile(ref["points"][:, 2], 5))
        zhi = float(np.percentile(ref["points"][:, 2], 95))
        gate = near_gate(ref, 0.50, (zlo - 0.05, zhi + 0.05), MIN_DOOR_POINTS,
                         1.20, "door")
        got = segment(DOOR_PROMPTS[:2], "measure:door", gate)
        if got is None:
            got = segment(DOOR_PROMPTS[:2], "measure:door-relaxed", gate,
                          min_score=0.05)
        if got is not None:
            fr = plane_frame(got["points"], plan["away"], min_pts=MIN_DOOR_POINTS)
            if fr is not None and abs(float(fr["n"] @ plan["away"])) > math.cos(math.radians(75)):
                t0, t1 = plan["t_init"], fr["t"]
                cr = float(t0[0] * t1[1] - t0[1] * t1[0])
                dt = float(t0[0] * t1[0] + t0[1] * t1[1])
                out["deg"] = math.degrees(math.atan2(abs(cr), abs(dt) + 1e-9))
                out["source"] = "door"
    if want_handle or out["deg"] is None:
        got = segment(HANDLE_PROMPTS[:3], "measure:handle",
                      near_gate(ref, 0.45, None, MIN_HANDLE_POINTS,
                                MAX_HANDLE_SPAN_M, "body"))
        if got is not None:
            hf = band_face(got["points"], plan["frame"], plan["face_proj"])
            if hf is not None and not hf.get("reject"):
                p = point_at(plan["frame"], hf["proj"], hf["tang"], hf["z"])
                out["handle_pt"] = p
                g = np.asarray(p, float) - np.asarray(plan["h0"], float)
                g_out = float(g @ plan["n_out"])
                g_lat = float(g @ plan["t_axis"])
                out["g_out"] = g_out
                out["g_lat"] = g_lat
                if g_out > 0.004:
                    phi = 2.0 * math.atan2(abs(g_lat), g_out)
                    out["handle_deg"] = math.degrees(phi)
                    out["radius"] = g_out / max(math.sin(phi), 1e-3)
                    if abs(g_lat) > 0.005:
                        out["hinge_sign"] = 1.0 if g_lat > 0.0 else -1.0
                    if out["deg"] is None or out["handle_deg"] > out["deg"]:
                        out["deg"] = out["handle_deg"]
                        out["source"] = "handle"
    log("measure: deg=%s src=%s g_out=%s g_lat=%s r=%s" %
        ("n/a" if out["deg"] is None else "%.1f" % out["deg"], out["source"],
         "n/a" if out.get("g_out") is None else "%+0.3f" % out["g_out"],
         "n/a" if out.get("g_lat") is None else "%+0.3f" % out["g_lat"],
         "n/a" if out.get("radius") is None else "%.2f" % out["radius"]))
    return out


def qmul(a, b):
    """Hamilton product of two XYZW quaternions."""
    ax, ay, az, aw = (float(v) for v in np.asarray(a, float).reshape(4))
    bx, by, bz, bw = (float(v) for v in np.asarray(b, float).reshape(4))
    out = np.array([aw * bx + ax * bw + ay * bz - az * by,
                    aw * by - ax * bz + ay * bw + az * bx,
                    aw * bz + ax * by - ay * bx + az * bw,
                    aw * bw - ax * bx - ay * by - az * bz], float)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def rot_z(q_xyzw, ang):
    """Rotate an XYZW quaternion by `ang` about the WORLD z axis."""
    q = np.asarray(q_xyzw, float).reshape(4)
    half = 0.5 * float(ang)
    return qmul(np.array([0.0, 0.0, math.sin(half), math.cos(half)]), q)


def base_step(dir_world, dist, label):
    """Translate the base `dist` metres along a WORLD horizontal direction.

    Returns the distance actually travelled along that direction (0.0 when the
    planner refused or the base did not move).  Used to keep the stand-off from
    a door that is swinging toward the robot: the direction is the door's own
    normal at the current opening, i.e. exactly the direction the handle
    travels, so the hand is dragged along the door's arc and not across it.
    """
    d = np.asarray(dir_world, float).reshape(3).copy()
    d[2] = 0.0
    n = float(np.linalg.norm(d))
    if not np.isfinite(n) or n < 1e-6 or dist <= 0.0:
        return 0.0
    d = d / n
    fresh_base()
    if BASE[0] is None or BASE[1] is None:
        return 0.0
    yaw = float(BASE[1])
    fwd = np.array([math.cos(yaw), math.sin(yaw)], float)
    lft = np.array([-math.sin(yaw), math.cos(yaw)], float)
    dxy = d[:2] * float(dist)
    before = np.asarray(BASE[0], float)[:2].copy()
    got = call(label + "-nav", navigate_relative,
               forward_m=float(dxy @ fwd), lateral_m=float(dxy @ lft),
               delta_yaw=0.0)
    fresh_base()
    if BASE[0] is None:
        return 0.0
    moved = np.asarray(BASE[0], float)[:2] - before
    along = float(moved @ d[:2])
    log("%s: navigate_relative ok=%s asked %.3f m along %s -> moved %.3f m"
        % (label, None if not isinstance(got, dict) else got.get("success"),
           float(dist), np.round(d[:2], 2).tolist(), along))
    return along


def pull_door(plan, banked, tag):
    """Drag the door open along the circle its own handle must follow.

    The handle of a hinged door moves on a circle about the hinge, in the door
    plane.  Once the pinch is seated the pinch centre IS the handle, so the
    next goal is placed ON that circle at a slightly larger opening instead of
    "one chord from wherever the TCP happens to be": a relative step re-uses
    the drifted, off-arc TCP every time, while an absolute arc point pulls the
    hand back onto the circle.  Because the circle is built through the TCP
    itself, an error in the radius only scales the commanded step, it never
    biases the hand off the arc.

    Two things a pinched door needs besides a correct arc:

    * the pinch has to TURN with the door - the handle bar rotates about the
      vertical axis inside the fingers, and a fixed wrist scrapes the bar out
      of the pads, so the commanded wrist yaw follows the measured opening;
    * the door face swings back toward the robot, and a bedside cabinet door
      on a 0.40 m stand-off reaches the Lift2 body (0.30 m tucked / 0.41 m
      with the arm out) at about 20 deg of opening.  Once the measured door
      plane gets that close the base is stepped back ALONG THE DOOR'S OWN
      NORMAL - the direction the handle itself travels - which keeps the
      stand-off, drags the door a little further open, and lets the pull go on
      with the arm in the same pose.

    Every step is also re-judged from the SAME measured 20D joint read that the
    close was judged from: the frozen decision tool's signed pad-pair answer
    must still be a retained bilateral pinch, or the drag stops there (the pads
    are opened) instead of dragging a bar that is already leaving the pads.
    """
    n_out = unit(plan["n_out"])
    t_axis = unit(plan["t_axis"])
    if n_out is None or t_axis is None:
        return banked
    z_hold = float(np.asarray(plan["aim"], float)[2])
    # Radius of the circle the HANDLE has to follow.  It was the handle-to-
    # panel-centre distance (0.16 m) before, but the hinge sits at the far
    # panel edge, ~0.34-0.40 m from a bedside-table door handle; using 0.16
    # made every commanded angle a fixed multiple too steep, so the pull
    # rotated toward the hinge long before the door had really moved.
    r = float(plan.get("radius0") or DEFAULT_RADIUS_M)
    r = min(max(r, MIN_RADIUS_M), MAX_RADIUS_M)
    hinge = plan.get("hinge0")
    if hinge is None:
        hinge = -1.0
    hinge = 1.0 if hinge > 0 else -1.0
    quat0 = plan.get("quat")
    quat0 = None if quat0 is None else np.asarray(quat0, float).reshape(4)
    lat_hist = []
    flips = 0
    best = float(banked.get("deg") or 0.0)
    steps = 0
    dry = 0
    stall = 0
    misses = 0
    recloses = 0
    retreats = 0
    prev_best = float(banked.get("deg") or 0.0)
    grip = "unknown"
    last_adv = None            # last measured arm advance
    p_h = None                 # hinge point (world), fixed once the pull starts
    tgt_deg = None
    for step in range(MAX_PULL_STEPS):
        if HALT[0]:
            break
        if elapsed() > PULL_END_S:
            log("%s: pull phase budget spent" % tag)
            break
        cur = tcp_now()
        if cur is None:
            break
        if p_h is None:
            # The pinch centre is the handle and the hinge is r away along t.
            # Anchor the circle so the CURRENT tcp lies at the CURRENT
            # measured opening: a second attempt starts with the door
            # already partly open, and anchoring at angle 0 would put the
            # next goal a whole arc-length away (0.24 m on a recorded seed,
            # which failed IK and yanked the bar).
            phi0 = math.radians(max(best, 0.0))
            u0 = (-hinge * math.cos(phi0) * t_axis
                  + math.sin(phi0) * n_out)
            p_h = np.asarray(cur, float) - r * u0
            log("%s: arc origin %s hinge point %s (hinge %+0.0f, r %.2f m)"
                % (tag, np.round(cur, 3).tolist(), np.round(p_h, 3).tolist(),
                   hinge, r))
        phi_now = math.radians(max(best, 0.0))
        # ---- wrist follows the door ----------------------------------------
        quat_cmd = quat0
        if quat0 is not None and abs(best) > 2.0:
            quat_cmd = rot_z(quat0, -hinge * phi_now)
        # ---- keep the door's own swing clear of the robot body --------------
        if (retreats < MAX_RETREATS and steps >= 1
                and grip in ("held", "marginal")
                and elapsed() < PULL_END_S - 18.0):
            fresh_base()
            if BASE[0] is not None:
                base_xy = np.asarray(BASE[0], float)[:2]
                n_phi = math.cos(phi_now) * n_out + hinge * math.sin(phi_now) * t_axis
                clear = float(n_phi[:2] @ (base_xy - np.asarray(p_h, float)[:2]))
                reach = float(np.linalg.norm(np.asarray(cur, float)[:2] - base_xy))
                blocked = (last_adv is not None and last_adv < BLOCKED_ADV_M)
                if clear > 0.05 and (clear < DOOR_CLEAR_KEEP_M
                                     or reach < REACH_MIN_M or blocked):
                    if blocked and clear >= DOOR_CLEAR_KEEP_M and reach >= REACH_MIN_M:
                        log("%s: the arm pushed but the door did not move "
                            "(%.3f m) - stepping back along the door's "
                            "normal instead of grinding the bar"
                            % (tag, last_adv))
                    # step back far enough that one more arm bite cannot put
                    # the door face inside the chassis before the next check
                    want = min(RETREAT_M, max(RETREAT_MIN_M,
                                              DOOR_CLEAR_TARGET_M - clear))
                    log("%s: door face %.2f m from the base, hand %.2f m out "
                        "-> stepping back %.2f m along the door's own normal"
                        % (tag, clear, reach, want))
                    moved = base_step(n_phi, want, "%s-ret%d"
                                      % (tag, retreats + 1))
                    retreats += 1
                    if moved > 0.004:
                        # the base step has just opened the door, so the next
                        # iteration owes the arm a turn before another retreat
                        last_adv = None
                        dphi = moved / max(r, 0.06)
                        # the hand is carried with the base, so the door (and
                        # this arc) advance by the same angle
                        p_h = np.asarray(p_h, float)   # hinge point is fixed
                        best = max(best, math.degrees(phi_now + dphi))
                        prev_best = best
                        tgt_deg = None
                        tc = tcp_now()
                        if tc is not None:
                            cur = tc
                        log("%s: base moved %.3f m -> +%.1f deg (banked %.1f)"
                            % (tag, moved, math.degrees(dphi), best))
                    else:
                        log("%s: base step did not move; continuing the pull"
                            % tag)
        theta = math.radians(max(best, 0.0))
        bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
        # the target may advance one bite past its own last value, but never
        # more than two bites past the MEASURED opening: a dropped measurement
        # then costs a little dead reckoning instead of letting the commanded
        # direction run away from the real door.
        prev = math.radians(tgt_deg) if tgt_deg is not None else theta
        nxt = min(prev + bite, theta + 1.25 * bite,
                  math.radians(PHI_TARGET_DEG))
        tgt_deg = math.degrees(nxt)
        u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
        goal = np.asarray(p_h, float) + r * u_r
        goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)   # downward-only cap
        expected = float(np.linalg.norm(goal - cur))
        if expected > STEP_CAP_M:
            # never jump to the arc point: walk toward it.  A long command
            # tears the bar out of the pads and can fail IK outright.
            d = (np.asarray(goal, float) - np.asarray(cur, float))
            goal = np.asarray(cur, float) + d * (STEP_CAP_M / expected)
            log("%s-pull%d: arc point %.3f m away, capped to %.3f m"
                % (tag, step + 1, expected, STEP_CAP_M))
            expected = STEP_CAP_M
        log("%s-pull%d: measured %.1f deg -> arc goal %.1f deg, step %.3f m"
            % (tag, step + 1, best, math.degrees(nxt), expected))
        tcp_move(goal, plan["quat"] if quat_cmd is None else quat_cmd,
                 "%s-pull%d" % (tag, step + 1),
                 expected_m=expected, tol_m=0.020, max_steps=30, settle_steps=6)
        after = tcp_now()
        if after is None:
            break
        adv = float(np.linalg.norm(np.asarray(after, float)
                                   - np.asarray(cur, float)))
        steps += 1
        last_adv = adv
        dry = 0 if adv >= 0.006 else dry + 1
        prev_best = best
        m = opening_measure(SCENE, plan,
                            want_handle=(best < 12.0))
        if m["deg"] is not None:
            best = max(best, float(m["deg"]))
        if m.get("g_lat") is not None and abs(float(m["g_lat"])) > 0.004:
            lat_hist.append(float(m["g_lat"]))
            # The hinge prior is a geometric fact (the handle sits near the
            # door's free edge), so only overturn it while the door is still
            # nearly closed - that is when the handle band is still measured
            # in the frame it was built from - and only on repeated evidence.
            if len(lat_hist) >= 3 and flips < 1 and best < 15.0:
                mean_lat = float(np.mean(lat_hist[-3:]))
                if abs(mean_lat) > HINGE_FLIP_LAT_M and (mean_lat > 0) != (hinge > 0):
                    # the handle swung the other way: rebuild the hinge point
                    flips += 1
                    hinge = 1.0 if mean_lat > 0.0 else -1.0
                    p_h = np.asarray(cur, float) + hinge * r * t_axis
                    tgt_deg = None
                    log("%s: handle travelled %+.3f m laterally -> hinge side "
                        "%+0.0f, arc re-anchored" % (tag, mean_lat, hinge))
        if m.get("radius") is not None and float(m.get("g_out") or 0.0) > 0.010:
            # g_out/sin(phi) is exact when the handle cloud is trustworthy, but
            # a mis-segmented handle makes phi small and r explode, so only
            # accept a bounded correction of the front-face estimate.
            new_r = min(max(float(m["radius"]), MIN_RADIUS_M), MAX_RADIUS_M)
            if abs(new_r - r) > 0.02 and abs(new_r - r) < 0.16:
                log("%s: hinge radius %.2f -> %.2f m (handle geometry)"
                    % (tag, r, new_r))
                r = new_r
                p_h = np.asarray(after, float) + hinge * r * t_axis
        if best >= PHI_TARGET_DEG:
            # The door is already measured open.  Keep the pinch on the
            # handle exactly as the base chain did: releasing it here to
            # re-judge a pair whose remaining job would only be to hold a
            # door that must not swing shut again would cost real progress.
            log("%s: door measured open (%.1f deg) - keeping the grip"
                % (tag, best))
            break
        # One measured joint read now serves both the policy's own grip class
        # and the frozen decision tool, so an arc step is judged from exactly
        # the same public measurement the close was judged from.
        fingers, joints_arc = joint_state20()
        g = grip_class(fingers)
        if g != "unknown":
            grip = g
        keep, arc_rec = retention_gate(joints_arc, "%s-pull%d" % (tag, step + 1))
        RESULT.setdefault("arc", []).append(
            {"tag": tag, "step": step + 1, "deg": round(float(best), 1),
             "adv": round(float(adv), 3),
             "fingers": None if fingers is None else
             [round(fingers[0], 4), round(fingers[1], 4)],
             "grip": grip, "retain": keep, "gate": dict(arc_rec)})
        log("%s-pull%d: banked=%.1f deg adv=%.3f hinge=%+0.0f r=%.2f grip=%s "
            "fingers=%s retain=%s state=%s side=%s corr=%s"
            % (tag, step + 1, best, adv, hinge, r, grip,
               "n/a" if fingers is None else "[%.4f, %.4f]" % fingers,
               keep, arc_rec.get("state"), arc_rec.get("bar_side"),
               arc_rec.get("correction")))
        if keep is not True:
            if keep is None and arc_rec.get("branch") == "no-telemetry":
                # A dropped read is not a decision either way: it does not
                # authorise a pull, but it must not throw away a drag that was
                # measured as retained one step earlier.  Two in a row stop it.
                misses += 1
                log("%s: arc step %d has no joint telemetry (%d in a row) - no "
                    "decision, keeping the arc" % (tag, step + 1, misses))
                if misses < 2:
                    continue
                break
            log("%s: the measured pair is not a retained bilateral pinch "
                "(state %s, pads %s, branch %s) - stopping the drag instead of "
                "pulling the bar out of the pads"
                % (tag, arc_rec.get("state"), arc_rec.get("pads"),
                   arc_rec.get("branch")))
            grip = "lost"
            if LOCAL_RECLOSE and recloses < RECLOSE_MAX and not HALT[0] \
                    and elapsed() < PULL_END_S - 45.0:
                recloses += 1
                cur_r = tcp_now()
                if cur_r is not None:
                    # One bounded local re-pinch.  The same signed decision
                    # names the most plausible small correction: shift toward
                    # the reported bar side, or come back out of the door when
                    # the pads ran past the bar.  That is one short move plus
                    # one close instead of a whole re-observe / re-plan.
                    delta = np.zeros(3)
                    if (arc_rec.get("correction") == "shift_lateral"
                            and arc_rec.get("bar_side") in ("left", "right")):
                        sign = 1.0 if arc_rec.get("bar_side") == "left" else -1.0
                        delta = t_axis * (BAR_SIDE_AXIS_SIGN * sign
                                          * LATERAL_SIDE_STEP_M)
                    elif arc_rec.get("correction") == "deepen":
                        delta = n_out * RECLOSE_BACK_M
                    goal_r = np.asarray(cur_r, float) + delta
                    step_r = float(np.linalg.norm(goal_r - np.asarray(cur_r, float)))
                    if step_r > 0.001:
                        tcp_move(goal_r, plan["quat"],
                                 "%s-repinch%d" % (tag, recloses),
                                 expected_m=step_r, tol_m=0.015, max_steps=12)
                    closed_r = call("close", close_gripper, ARM)
                    inhand_r = call("inhand", check_object_in_hand, ARM)
                    fingers_r, joints_r = joint_state20()
                    keep_r, rec_r = retention_gate(
                        joints_r, "%s-repinch%d" % (tag, recloses))
                    RESULT.setdefault("repinch", []).append(
                        {"tag": tag, "n": recloses, "deg": round(float(best), 1),
                         "close": closed_r, "inhand": inhand_r,
                         "fingers": None if fingers_r is None else
                         [round(fingers_r[0], 4), round(fingers_r[1], 4)],
                         "retain": keep_r, "gate": dict(rec_r)})
                    log("%s: local re-pinch %d close=%s inhand=%s fingers=%s -> "
                        "retain=%s state=%s"
                        % (tag, recloses, closed_r, inhand_r,
                           "n/a" if fingers_r is None else
                           "[%.4f, %.4f]" % fingers_r,
                           keep_r, rec_r.get("state")))
                    if keep_r is True:
                        gr = grip_class(fingers_r)
                        grip = gr if gr != "unknown" else "held"
                        tgt_deg = None
                        misses = 0
                        continue
            break
        misses = 0
        if grip == "empty":
            log("%s: both fingers ran to their closed limit - the pinch is "
                "empty" % tag)
            break
        gain = max(best - prev_best, 0.0)
        stall = stall + 1 if gain < 0.35 * math.degrees(bite) else 0
        if stall >= 3:
            log("%s: door stopped turning (%.1f deg) while the hand was still "
                "asked to move - keeping the opening instead of dragging the "
                "pinch off the handle" % (tag, best))
            break
        if best >= PHI_TARGET_DEG:
            log("%s: door measured open (%.1f deg)" % (tag, best))
            break
        if dry >= 2:
            log("%s: TCP stopped advancing (blocked or slipping)" % tag)
            break
    banked["deg"] = max(float(banked.get("deg") or 0.0), best)
    banked["steps"] = int(banked.get("steps") or 0) + steps
    banked["grip"] = grip
    banked["hinge"] = float(hinge)
    banked["radius"] = float(r)
    banked["retreats"] = int(retreats)
    cur = tcp_now()
    banked["tcp"] = None if cur is None else np.round(cur, 3).tolist()
    return banked


def withdraw(plan, tag):
    call("open", open_gripper, ARM)
    if plan is None or HALT[0]:
        return
    cur = tcp_now()
    if cur is None:
        return
    back = np.asarray(cur, float) + np.asarray(plan["n_out"], float) * 0.06
    tcp_move(back, plan["quat"], tag + "-withdraw", expected_m=0.06, tol_m=0.05)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def execute():
    log("task: %s" % TASK_TEXT)
    fresh_base()
    save("t12_initial")
    scene = observe_scene("pre")
    SCENE.update(scene)
    plan = make_plan(SCENE)
    RESULT["start_base"] = None if BASE[0] is None else np.round(BASE[0], 3).tolist()

    if elapsed() < DOCK_END_S:
        drove = dock(SCENE)
        log("dock executed=%s at %.1f s" % (drove, elapsed()))
        if drove:
            fresh_base()
            scene = merge(SCENE, observe_scene("post"))
            SCENE.update(scene)
            save("t12_docked")
            plan = make_plan(SCENE)
            if plan is not None:
                log("post-dock handle distance from base: %s" %
                    ("n/a" if BASE[0] is None else
                     "%.2f m" % float(np.linalg.norm(np.asarray(plan["aim"], float)[:2]
                                                    - np.asarray(BASE[0], float)[:2]))))
    else:
        log("dock phase budget spent before docking")

    banked = {"deg": 0.0, "steps": 0}
    for attempt in range(MAX_ATTEMPTS):
        if HALT[0]:
            break
        tag = "a%d" % (attempt + 1)
        if attempt > 0:
            if elapsed() > RESEAT_END_S:
                log("skipping re-seat: %.1f s elapsed after %.1f deg banked "
                    "(grip %s)" % (elapsed(), float(banked.get("deg") or 0.0),
                                   banked.get("grip")))
                break
            # Nothing has been pulled yet, so the handle cannot have moved:
            # distrust a re-observed handle that jumps (the arm is parked on it).
            MEM_GUARD[0] = float(banked.get("deg") or 0.0) < 5.0
            scene = merge(SCENE, observe_scene("re" + tag))
            SCENE.update(scene)
            plan = make_plan(SCENE)
            if plan is None:
                break
            log("re-seat at %.1f s after %.1f deg banked (grip %s)"
                % (elapsed(), float(banked.get("deg") or 0.0),
                   banked.get("grip")))
        ok, plan, scene, grip = reach_and_grasp(SCENE, plan, tag)
        SCENE.update(scene)
        if not ok:
            log("%s: no grip (%s); keeping the remaining budget" % (tag, grip))
            continue
        banked = pull_door(plan, banked, tag)
        RESULT["banked_deg"] = float(banked["deg"])
        log("%s: banked opening %.1f deg over %d steps (grip after pull %s)"
            % (tag, float(banked["deg"]), int(banked.get("steps") or 0),
               banked.get("grip")))
        if float(banked["deg"]) >= 0.85 * PHI_TARGET_DEG:
            break

    held = banked.get("grip") in ("held", "marginal")
    if held:
        log("door still pinched (grip %s): keeping the grip so a released "
            "door cannot swing shut before the episode ends"
            % banked.get("grip"))
    elif not HALT[0] and elapsed() < HARD_END_S - 12:
        withdraw(plan, "end")
    if not HALT[0]:
        m = opening_measure(SCENE, plan, True) if plan is not None else {"deg": None}
        banked["deg"] = max(float(banked.get("deg") or 0.0),
                            float(m.get("deg") or 0.0))
        save("t12_final")
    RESULT["final_open_deg"] = float(banked.get("deg") or 0.0)
    RESULT["steps"] = int(banked.get("steps") or 0)
    RESULT["mode"] = None if plan is None else plan.get("mode")
    RESULT["hinge"] = banked.get("hinge")
    RESULT["radius"] = banked.get("radius")
    RESULT["halted"] = bool(HALT[0])
    RESULT["elapsed_s"] = round(elapsed(), 1)
    log("RESULT %s" % RESULT)



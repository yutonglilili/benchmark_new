"""Cartesian-servo-first seat with a small bounded base budget

Pull open the brown bedside table door (Lift2, task_12).

Entry point: ``run_task(public, tools)``; the public robot API is bound once per episode from the ``public`` argument.  This program declares no candidate alias, so the frozen candidate path is inert and the handle patch is chosen by the geometric gates only.

The seat is the dominant unmet condition: the joint executor's own boolean
is an honest signal (True ends 0.6-21 mm from the solved target, False a
median 50 mm and up to 302 mm off), and a False leg leaves the arm in a
different IK branch.  This program therefore (1) branches on the returned
boolean, (2) re-solves every leg from the arm the previous leg actually
reached, and (3) when the leftover is mostly lateral (>= 0.13 m) moves the
BASE with navigate_relative along the door plane instead of buying more arm
legs.  It declares no candidate alias.

Pipeline (all geometry from public observations only):
  1. localize the support (white table) and the brown cabinet with a prompt
     ladder plus point-count / span / height / base-distance gates;
  2. dock to a planner pose built from the two world clouds, with a
     support-anchored lane stand-off as the fallback;
  3. choose the handle patch with the geometric gates only - this program declares no candidate alias;
  4. seat a horizontal pinch on that part and verify the pinch from the FINGER
     joints (both near their closed limit = nothing between the pads; one pad
     still at its open limit = off-centre pinch) instead of trusting
     close_gripper / check_object_in_hand;
  5. drag the door open along the circle its own handle must follow: radius =
     handle-to-hinge-edge distance, hinge side = the far front-face edge, each
     goal an absolute point one bite further open than the MEASURED opening,
     wrist yaw following the measured opening, and the base stepped back along
     the door's own normal whenever the measured door plane gets closer than a
     stand-off floor.

Quaternion conventions: get_object_pose/solve_ik take WXYZ; TCP getters,
move_hand and sampled poses take XYZW.
"""

# PROGRAM NOTE: Seat tolerance trades against pull throughput: a held grip immediately opens the door by bounded BASE steps along the door normal (cheap, ~17 deg per call on a 0.30 m hinge) with the arm arc only as a continuation, fewer seat legs and no Cartesian seat fallback. Tests whether the binding constraint is pull throughput rather than seat precision.

import math
import time

import numpy as np

T0 = [time.time()]
HALT = [False]                 # set once the episode context is expired
BASE = [None, None]            # last measured (world xyz, yaw)
SCENE = {"support": None, "body": None, "door": None, "handle": None}
HANDLE_MEM = [None]            # last accepted handle point (world)
AIM_MEM = [None]               # last accepted aim/pregrasp/band of THIS door
MEM_GUARD = [False]            # armed while the door has never been opened
NAV_FAILS = [0]                # consecutive base-motion planner refusals
BASE_FROZEN = [False]          # no more base motion after repeated refusals
RESEAT_SIGN = [1.0]            # alternates the lateral re-seat direction
ORIGIN = {"t": None, "n": None}  # first front frame: keeps the opening
                                 # angle absolute across re-plans

TASK_TEXT = "Pull open the door of the brown bedside table."

# ---------------------------------------------------------------------------
# program shell: bind the public API handed to run_task, per-episode state
# ---------------------------------------------------------------------------
# The public API methods arrive through the ``public`` argument of run_task;
# they are bound into this module's namespace once per episode.  The geometry
# and manipulation helpers below keep using the plain tool names, so run_task
# stays the only entry point and no bare name is left undefined.
PUBLIC_METHODS = (
    "get_object_pose", "get_env_observation", "get_robot_position",
    "get_current_joint_positions", "get_current_eef_pose", "get_navigation_pose",
    "solve_ik", "move_to_joint_positions", "move_hand", "move_lift",
    "close_gripper", "open_gripper", "check_object_in_hand",
    "point_prompt_molmo", "segment_sam3_point_prompt",
    "save_current_observation", "navigate_relative", "navigate_to_pose",
)

TOOLS = [None]                 # tools argument of run_task (effect scopes)
CANDIDATE_ALIAS = "trial_w01_p01"
CANDIDATE_SEQ = [0]            # public-read counter, reported as input_frame

# Program-specific strategy switches and budgets (data only).  The geometry
# code below is shared; these values are what differs between the programs.
CONFIG = {'relaxed_prompts': True, 'min_quality': 0.3, 'max_width_m': 0.04, 'cart_seat': False, 'cart_pull': True, 'hard_seat': True, 'drag_measure': True, 'pull_open_pads': 2, 'redock_attempt': False, 'fallback_legacy': True, 'name': 'program_03', 'strategy': 'Seat tolerance trades against pull throughput: a held grip immediately opens the door by bounded BASE steps along the door normal (cheap, ~17 deg per call on a 0.30 m hinge) with the arm arc only as a continuation, fewer seat legs and no Cartesian seat fallback. Tests whether the binding constraint is pull throughput rather than seat precision.', 'use_candidate': False, 'hard_seat_m': 0.02, 'seat_legs': 2, 'cart_recover': 1, 'redock_lat_m': 0.05, 'redock_step_m': 0.09, 'backoff_step_m': 0.08, 'redock_limit_m': 0.14, 'redock_nrm_m': 0.05, 'tight_grip': False, 'tight_hi_rad': 0.022, 'tight_span_rad': 0.014, 'reseat_lat_m': 0.024, 'drag_first': True, 'drag_steps': 5, 'open_target_deg': 80.0, 'pull_stall_steps': 4, 'consts': {'MAX_PULL_STEPS': 5, 'SEAT_STEPS': 45, 'SEAT_LEGS': 2, 'GRASP_END_S': 165.0, 'PULL_END_S': 275.0, 'PHI_TARGET_DEG': 85.0, 'MAX_ATTEMPTS': 2, 'SEAT_BUDGET_S': 50.0, 'RESEAT_END_S': 195.0, 'MAX_RETREATS': 10}, 'drag_step_m': 0.1, 'drag_measure_every': 2}


def _missing_method(name):
    def _missing(*_args, **_kwargs):
        raise RuntimeError("public API method %r is unavailable" % name)
    return _missing


def bind_public(public):
    """Bind this episode's public API methods into the module namespace."""
    g = globals()
    for name in PUBLIC_METHODS:
        try:
            g[name] = getattr(public, name)
        except Exception:
            g[name] = _missing_method(name)


def reset_state():
    """Clear every episode-scoped module global (run_task may be reused)."""
    T0[0] = time.time()
    HALT[0] = False
    BASE[0] = None
    BASE[1] = None
    for _key in list(SCENE):
        SCENE[_key] = None
    HANDLE_MEM[0] = None
    AIM_MEM[0] = None
    MEM_GUARD[0] = False
    NAV_FAILS[0] = 0
    BASE_FROZEN[0] = False
    RESEAT_SIGN[0] = 1.0
    ORIGIN["t"] = None
    ORIGIN["n"] = None
    CANDIDATE_SEQ[0] = 0
    TOOLS[0] = None
    RESULT.clear()


# ---- time budget (seconds from policy start) -------------------------------
HARD_END_S = 286.0
DOCK_END_S = 110.0
GRASP_END_S = 150.0
PULL_END_S = 258.0

# ---- prompts ---------------------------------------------------------------
# Prompt ladder restricted to the prompts that actually resolve in the
# recorded public observations: 'cabinet door' (95/239 all-None), 'door handle'
# (57/171) and 'white table' (0/101) resolve, while the invented aliases 'door
# panel' (100/102 all-None), 'brown door' (46/47), 'cabinet handle' (42/43) and
# 'door' (38/43) almost always spend a lookup and return nothing.  Dropping
# them costs no detection and leaves more of the fixed budget for the seat.
SUPPORT_PROMPTS = ("white table", "tabletop", "table")
BODY_PROMPTS = ("brown bedside table", "bedside table", "nightstand",
                "brown cabinet", "wooden cabinet", "cabinet")
DOOR_PROMPTS = ("cabinet door", "bedside table door")
HANDLE_PROMPTS = ("door handle", "handle", "drawer handle", "door knob", "knob")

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

# per-program budget overrides (data only; the geometry is shared)
for _override_name, _override_value in (CONFIG.get("consts") or {}).items():
    globals()[_override_name] = _override_value


# ---------------------------------------------------------------------------
# bookkeeping
# ---------------------------------------------------------------------------
def elapsed():
    return time.time() - T0[0]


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
        low = text.lower()
        if ("toolcontextexpired" in low or "termination" in low
                or "disabled after" in low):
            # Every recorded successful trace still issued two motion calls
            # after the episode had ended (one move_hand, one navigate_relative).
            # Once the context is expired no further call can help: latch HALT
            # so every remaining public action is skipped instead of raising.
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
             max_steps=30, settle_steps=8, allow_cart=None):
    """Joint-space execution of the solve_ik target first, move_hand second.

    ``allow_cart`` decides whether a failed joint leg may fall back to the
    Cartesian ``move_hand`` call.  Every recorded pre-grip ``move_hand`` came
    back False and left the measured TCP 0.03-0.17 m away from the commanded
    goal, i.e. the fallback itself destroyed the seat it was meant to fix, so a
    program may disable it for seating (``CONFIG["cart_seat"]``) and keep it
    only for the pull, where it is the last resort after a blocked joint leg.
    """
    if allow_cart is None:
        allow_cart = bool(CONFIG.get("cart_pull", True))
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
    if not ok and bool(allow_cart):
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
        # Re-command the ABSOLUTE goal.  The old retry aimed at
        # goal + (goal - best), i.e. it projected the residual back out of the
        # door from a pose the hand had not actually reached, which compounds
        # a short seat into an overshoot through the bar.
        tgt = goal
        tcp_move(tgt, quat_xyzw, "%s-t%d" % (label, k + 1),
                 expected_m=None, tol_m=tol_m,
                 max_steps=max_steps, settle_steps=settle_steps,
                 allow_cart=CONFIG.get("cart_seat", True))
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
# frozen candidate tool: pinch frame from ONE public handle patch
# ---------------------------------------------------------------------------
def _candidate_points(cloud):
    """The public patch exactly as it was returned (only a finite check)."""
    raw = cloud.get("raw")
    if raw is not None:
        try:
            arr = np.asarray(raw, float).reshape(-1, 3)
        except Exception:
            arr = None
        if arr is not None and len(arr) and bool(np.all(np.isfinite(arr))):
            return arr
    return np.asarray(cloud.get("points"), float).reshape(-1, 3)


def _candidate_inputs(pts, prompt):
    CANDIDATE_SEQ[0] += 1
    return {"points_world": [[float(p[0]), float(p[1]), float(p[2])] for p in pts],
            "target_entity": str(prompt or "door handle"),
            "input_frame": int(CANDIDATE_SEQ[0])}


def _candidate_record(tag, prompt, status, detail=None, quality=None):
    rows = RESULT.get("candidate")
    if not isinstance(rows, list):
        rows = []
        RESULT["candidate"] = rows
    row = {"tag": str(tag)[:40], "prompt": str(prompt)[:40], "status": str(status)}
    if detail is not None:
        row["detail"] = str(detail)[:140]
    if quality is not None:
        row["quality"] = round(float(quality), 3)
    rows.append(row)


def _consume_pinch(out, tag, prompt):
    """Consume one candidate answer by its frozen schema (inside its scope)."""
    if not isinstance(out, dict):
        _candidate_record(tag, prompt, "malformed", type(out).__name__)
        log("%s: pinch_frame returned %s, not an answer object"
            % (tag, type(out).__name__))
        return None
    if not bool(out.get("accepted")):
        # rejection branch: no geometry at all, so this patch does not seed a
        # pinch and control moves on to the next patch / prompt.
        _candidate_record(tag, prompt, "rejected", out.get("reason"))
        log("%s: pinch_frame rejected the %r patch: %s"
            % (tag, prompt, str(out.get("reason"))[:100]))
        return None
    try:
        axis = unit(np.asarray(out["bar_axis_world"], float))
        seat = np.asarray(out["seat_point_world"], float).reshape(3)
        width = float(out["pinch_width_m"])
        quality = float(out["frame_quality"])
    except Exception as exc:
        _candidate_record(tag, prompt, "malformed", repr(exc))
        return None
    if axis is None:
        _candidate_record(tag, prompt, "malformed", "degenerate bar axis")
        return None
    if not (bool(np.all(np.isfinite(seat))) and np.isfinite(width)
            and np.isfinite(quality)):
        _candidate_record(tag, prompt, "malformed", "non-finite geometry")
        return None
    if quality < float(CONFIG["min_quality"]):
        _candidate_record(tag, prompt, "low-quality",
                          "quality %.3f < %.2f" % (quality, CONFIG["min_quality"]),
                          quality)
        log("%s: pinch_frame quality %.2f < %.2f for %r"
            % (tag, quality, float(CONFIG["min_quality"]), prompt))
        return None
    if not (0.004 <= width <= float(CONFIG["max_width_m"])):
        _candidate_record(tag, prompt, "aperture",
                          "cross-section %.4f m" % width, quality)
        log("%s: pinch_frame cross-section %.4f m outside the jaw range" % (tag, width))
        return None
    return {"quality": float(quality), "width": float(width), "axis": axis,
            "seat": seat, "prompt": str(prompt),
            "reason": str(out.get("reason"))[:140]}


def candidate_pinch(pts, prompt, tag):
    """Ask the frozen pinch_frame candidate to judge ONE public handle patch.

    Called with explicit declared inputs, inside the effect scope of the public
    ``get_object_pose`` read that produced the patch and immediately after it.
    The normal/rejection branch is consumed as a boolean decision (never by
    parsing ``reason``); a raised call is recorded as unavailable evidence and
    handled the same way, i.e. no pinch is seated from that patch.
    """
    if TOOLS[0] is None:
        _candidate_record(tag, prompt, "unavailable", "no tools handle")
        return None
    pts = np.asarray(pts, float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 12:
        _candidate_record(tag, prompt, "unavailable", "%d samples < 12" % len(pts))
        return None
    if float(np.max(np.ptp(pts, axis=0))) < 1e-6:
        _candidate_record(tag, prompt, "unavailable", "zero spread")
        return None
    inputs = _candidate_inputs(pts, prompt)
    try:
        context = TOOLS[0].latest_observation()
    except Exception as exc:
        _candidate_record(tag, prompt, "no-context", repr(exc))
        return None
    if context is None:
        _candidate_record(tag, prompt, "no-context", "latest_observation() is None")
        return None
    try:
        with TOOLS[0].effect(context) as scope:
            out = scope.call(CANDIDATE_ALIAS, inputs=inputs)
            frame = _consume_pinch(out, tag, prompt)
    except Exception as exc:
        _candidate_record(tag, prompt, "raised", repr(exc))
        log("%s: pinch_frame candidate raised %r" % (tag, exc))
        return None
    if frame is None:
        return None
    off = float(np.min(np.linalg.norm(pts - frame["seat"].reshape(1, 3), axis=1)))
    if off > 0.035:
        # the reported seat is not on the patch it was computed from
        _candidate_record(tag, prompt, "seat-off-patch", "%.3f m" % off,
                          frame["quality"])
        log("%s: pinch_frame seat %.3f m off its own patch - discarded"
            % (tag, off))
        return None
    _candidate_record(tag, prompt, "accepted", frame["reason"], frame["quality"])
    log("%s: pinch_frame accepted %r (quality %.2f, cross-section %.3f m, seat %s)"
        % (tag, prompt, frame["quality"], frame["width"],
           np.round(frame["seat"], 3).tolist()))
    return frame


def candidate_quat(cf, frame):
    """TCP rotation for one accepted pinch frame: +X approach, +Y closing.

    A near-vertical bar keeps the proven upright pinch of this door face (the
    closing axis is then horizontal and across the bar); the candidate's own
    bar axis is used to build the frame only when the bar is not upright, where
    the door-frame pinch would close along the bar instead of across it.
    """
    b = unit(np.asarray(cf["axis"], float))
    n_out = unit(np.asarray(frame["n"], float))
    if b is None or n_out is None:
        return None
    if abs(float(b[2])) >= 0.5:
        # upright bar: the candidate's approach for such a patch is the patch
        # normal, so the proven door-normal pinch (fingers closing sideways
        # across the upright bar) already satisfies the frozen frame.
        return pinch_quat(frame)
    # A bar that is NOT upright must be closed on across its own axis, which a
    # door-frame pinch would not do.  Keep the approach into the door face and
    # put the closing axis (+Y) across the reported bar axis.
    x = -n_out
    y = unit(np.cross(b, x))
    if y is None:
        return None
    z = unit(np.cross(x, y))
    if z is None:
        return None
    if float(z[2]) < 0.0:
        y = -y
        z = -z
    return quat_from_R(np.column_stack([x, y, z]))

# ---------------------------------------------------------------------------
# perception
# ---------------------------------------------------------------------------
def as_cloud(out):
    if out is None or len(out) < 5 or out[0] is None:
        return None
    pts = out[3]
    if pts is None:
        return None
    raw = np.asarray(pts, float).reshape(-1, 3)
    pts = raw[np.all(np.isfinite(raw), axis=1)]
    if len(pts) < 4:
        return None
    try:
        pos = np.asarray(out[0], float).reshape(3)
    except Exception:
        pos = np.median(pts, axis=0)
    return {"points": pts, "raw": raw, "centre": np.median(pts, axis=0), "pos": pos,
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
    out["handle"] = find_handle(ref, z_band, tag)
    return out

def find_handle(ref, z_band, tag):
    """Handle candidates, judged by the frozen pinch_frame candidate.

    Every public patch that passes the original point-count / span / height /
    base-distance gates is a candidate.  With the candidate enabled each patch
    is handed over right after its own read; only an accepted, well-conditioned
    frame may seed a pinch, and a rejection moves control on to the next prompt,
    the molmo point mask, and finally (when this program allows it) the
    original geometric route with the first gated patch - never a plane frame
    invented from a rejected one.
    """
    gate = near_gate(ref, 0.42, z_band, MIN_HANDLE_POINTS, MAX_HANDLE_SPAN_M, "body")
    gated = []

    def consider(cloud):
        if cloud is None:
            return None
        reason = gate(cloud)
        if reason:
            log("%s: handle patch %r rejected by the geometric gate (%s)"
                % (tag, cloud.get("prompt"), reason))
            return None
        gated.append(cloud)
        if not CONFIG["use_candidate"]:
            return cloud
        cand = candidate_pinch(_candidate_points(cloud),
                               cloud.get("prompt") or "door handle", tag)
        if cand is None:
            return None
        cloud["candidate"] = cand
        return cloud

    tiers = (None,) if not CONFIG["relaxed_prompts"] else (None, 0.05)
    for min_score in tiers:
        for prompt in HANDLE_PROMPTS:
            cloud = pose_of(prompt, min_score=min_score)
            if cloud is None:
                log("%s: no handle detection for %r (score floor %s)"
                    % (tag, prompt, "default" if min_score is None
                       else "%.2f" % min_score))
                continue
            got = consider(cloud)
            if got is not None:
                return got
    got = handle_via_point(tag + ":handle-molmo")
    if got is not None:
        ok = consider(got)
        if ok is not None:
            return ok
    if gated and (not CONFIG["use_candidate"] or CONFIG["fallback_legacy"]):
        log("%s: no pinch frame accepted among %d gated handle patch(es); "
            "falling back to the original geometric handle band of the first "
            "patch" % (tag, len(gated)))
        RESULT["legacy_handle_fallbacks"] = int(
            RESULT.get("legacy_handle_fallbacks") or 0) + 1
        return gated[0]
    return None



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

    cf = None if handle is None else handle.get("candidate")
    hf = None
    if cf is not None:
        # An accepted pinch frame names the seat ON the bar.  Its depth below
        # the door face is the SAME proven seat used by the geometric band
        # (the frozen seat point sits on the observed bar surface, which is
        # what band_face's front-face percentile measures), so only the choice
        # of where to pinch - and the rotation that closes across the reported
        # bar axis - comes from the candidate.
        seat_p = np.asarray(cf["seat"], float).reshape(3)
        proj_c = float(seat_p[:2] @ frame["n"][:2])
        tang_c = float(seat_p[:2] @ frame["t"][:2])
        q_c = candidate_quat(cf, frame)
        aim_c = point_at(frame, proj_c - float(seat), tang_c, float(seat_p[2]))
        pre_c = point_at(frame, proj_c + PREGRASP_M, tang_c, float(seat_p[2]))
        if q_c is None or not ik_ok(pre_c, q_c) or not ik_ok(aim_c, q_c):
            log("pinch_frame candidate frame unusable (%s); deferring to the "
                "geometric handle band"
                % ("no rotation" if q_c is None else "IK-infeasible"))
            cf = None
        else:
            plan["cand_quat"] = q_c
            hf = {"proj": proj_c, "tang": tang_c, "z": float(seat_p[2]),
                  "count": int(cf.get("count") or 0)}
            log("handle pinch from the pinch_frame candidate: quality %.2f, "
                "cross-section %.3f m, bar axis %s"
                % (float(cf["quality"]), float(cf["width"]),
                   np.round(np.asarray(cf["axis"], float), 2).tolist()))
    if hf is None:
        hf = band_face(handle["points"], frame, face_proj) if handle is not None else None
        if hf is not None and hf.get("reject"):
            log("handle band rejected: %s" % hf["reject"])
            hf = None
    if hf is not None:
        plan["mode"] = "handle"
        plan["h0"] = point_at(frame, hf["proj"], hf["tang"], hf["z"])
        plan["aim"] = point_at(frame, hf["proj"] - float(seat), hf["tang"], hf["z"])
        plan["pre"] = point_at(frame, hf["proj"] + PREGRASP_M, hf["tang"], hf["z"])
        plan["quat"] = (pinch_quat(frame) if cf is None
                        else np.asarray(plan.get("cand_quat"), float).reshape(4))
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


# ---------------------------------------------------------------------------
# executor-gated seating
# ---------------------------------------------------------------------------
def joint_leg(goal, quat_xyzw, label, max_steps=None, settle_steps=4):
    """One solve_ik + move_to_joint_positions leg.

    The EXECUTOR'S OWN boolean comes back unchanged (None when the call raised
    or the episode was already terminated), so the caller can branch on it
    instead of inferring the seat from a Cartesian residual alone.
    """
    goal = np.asarray(goal, float).reshape(3)
    quat_xyzw = np.asarray(quat_xyzw, float).reshape(4)
    target = call(label + "-ik", solve_ik, goal, to_wxyz(quat_xyzw),
                  arm=ARM, include_lift=True)
    if target is None:
        return None, tcp_now()
    ret = call(label + "-joint", move_to_joint_positions, target,
               max_steps=int(SEAT_STEPS if max_steps is None else max_steps),
               settle_steps=int(settle_steps))
    return ret, tcp_now()


def seat_with_gate(goal, quat, label, plan, deadline):
    """Seat one absolute pinch goal with a MEASURED recovery ladder.

    Recorded evidence this controller is built on (36 traces of task_12):
      * a False move_to_joint_positions return leaves the TCP a median 50 mm
        (max 302 mm) off the solved target and the arm in a DIFFERENT IK
        branch, so replaying the same joint path cannot fix it;
      * every successful trace re-docked the BASE with navigate_relative
        (3-5 calls) after such a return, and 9/10 successes also used the
        Cartesian move_hand servo;
      * failing traces re-ran solve_ik -> move_to_joint_positions up to 16
        times with a slowly growing residual and never re-docked.

    Every rung is bounded, MEASURED, and only counted when the base/TCP really
    moved; a rung that did nothing falls through to the next one instead of
    pretending the seat was retried differently:
      1. lateral base step toward the measured sideways remainder (inside the
         door plane, so the door itself is not pushed);
      2. a step BACK along the door's own normal when the hand overshot the bar
         or the residual repeats (the recorded T01 pattern: forward -0.098 m,
         after which the same absolute goal was seated);
      3. a Cartesian move_hand servo to the ABSOLUTE goal - on a raised
         solve_ik, on repeated identical residuals, or (servo-first program)
         on any failed joint leg - re-measured afterwards.

    Returns (ok, reached_tcp, base_moved_m).
    """
    goal = np.asarray(goal, float).reshape(3)
    fr = None if plan is None else plan.get("frame")
    legs = max(1, int(CONFIG.get("seat_legs", SEAT_LEGS)))
    redock_limit = float(CONFIG.get("redock_limit_m", 0.26))
    backoff = float(CONFIG.get("backoff_step_m", 0.10))
    lat_gate = float(CONFIG.get("redock_lat_m", 0.020))
    lat_step = float(CONFIG.get("redock_step_m", 0.18))
    cart_mode = int(CONFIG.get("cart_recover", 1))
    redock_m = 0.0
    cart_used = 0
    cur_goal = np.asarray(goal, float).reshape(3).copy()
    reached = tcp_now()
    last_resid = None
    same = 0
    for leg in range(legs):
        if HALT[0]:
            break
        lab = label if leg == 0 else "%s.%d" % (label, leg + 1)
        ret, now = joint_leg(cur_goal, quat, lab)
        if now is not None:
            reached = now
        resid = None if reached is None else float(
            np.linalg.norm(np.asarray(reached, float) - goal))
        RESULT.setdefault("seat_legs", []).append(
            {"tag": lab, "returned": None if ret is None else bool(ret),
             "resid_m": None if resid is None else round(resid, 4)})
        log("%s: executor returned %s, measured %s from the goal"
            % (lab, "n/a" if ret is None else ret,
               "n/a" if resid is None else "%.3f m" % resid))
        if resid is not None and resid <= SEAT_ACCEPT_M:
            return True, reached, redock_m
        if HALT[0] or elapsed() > deadline:
            break
        if resid is not None and last_resid is not None \
                and abs(resid - last_resid) < 0.004:
            same += 1
        else:
            same = 0
        last_resid = resid
        if ret is False and reached is not None:
            # The executor's own False leaves the arm in a DIFFERENT IK branch
            # (median 0.05 m, up to 0.30 m from the solved target), so
            # re-issuing the same absolute goal reproduces the same miss - the
            # replay the failing traces show.  Walk a MEASURED stepping stone
            # instead: 55% of the way from where the hand actually is toward
            # the final pinch, so the next solve_ik starts from a nearer
            # configuration.
            delta = np.asarray(goal, float) - np.asarray(reached, float)
            cur_goal = np.asarray(reached, float) + 0.55 * delta
            log("%s: executor False -> next leg aims at a measured stepping "
                "stone (%.3f m still to go)"
                % (lab, float(np.linalg.norm(np.asarray(goal, float) - cur_goal))))
        else:
            cur_goal = np.asarray(goal, float).reshape(3).copy()
        want_cart = ((ret is None and cart_mode >= 1)
                     or (cart_mode >= 2 and same >= 1)
                     or cart_mode >= 3)
        if want_cart and cart_used < 2 and reached is not None \
                and elapsed() < deadline - 8.0:
            cart_used += 1
            log("%s: joint seat left %s (returned %s) - Cartesian servo to the "
                "ABSOLUTE goal, try %d"
                % (lab, "n/a" if resid is None else "%.3f m" % resid,
                   "n/a" if ret is None else ret, cart_used))
            call(lab + "-cart", move_hand,
                 (goal, np.asarray(quat, float).reshape(4)),
                 arm=ARM, allow_lift=True)
            got = tcp_now()
            if got is not None:
                reached = got
                resid = float(np.linalg.norm(np.asarray(got, float) - goal))
            RESULT.setdefault("seat_cart", []).append(
                {"tag": lab,
                 "resid_m": None if resid is None else round(resid, 4)})
            log("%s: Cartesian servo ended %s from the goal"
                % (lab, "n/a" if resid is None else "%.3f m" % resid))
            if resid is not None and resid <= SEAT_ACCEPT_M:
                return True, reached, redock_m
            if HALT[0] or elapsed() > deadline:
                break
        if fr is None or reached is None or resid is None:
            continue
        d = goal - np.asarray(reached, float)
        lat = float(d[:2] @ fr["t"][:2])
        nrm = float(d[:2] @ fr["n"][:2])
        room = redock_limit - redock_m
        if abs(lat) >= lat_gate and room > 0.02 and elapsed() < deadline - 6.0:
            want = min(abs(lat), lat_step, room)
            if want >= 0.015:
                direction = fr["t"] * (1.0 if lat > 0.0 else -1.0)
                log("%s: %.3f m left, %.3f m of it sideways - stepping the "
                    "BASE %.3f m along the door plane"
                    % (lab, resid, lat, want))
                moved = float(base_step(direction, want, lab + "-lat"))
                if moved > 0.004:
                    redock_m += moved
                    RESULT.setdefault("seat_redocks", []).append(
                        {"tag": lab, "axis": "lateral",
                         "asked_m": round(want, 3), "moved_m": round(moved, 3),
                         "lat_m": round(lat, 4), "resid_m": round(resid, 4)})
                    continue
        nrm_gate = float(CONFIG.get("redock_nrm_m", 0.05))
        if room > 0.02 and (abs(nrm) >= nrm_gate or same >= 1) \
                and elapsed() < deadline - 6.0:
            want = min(backoff, room)
            if want >= 0.02:
                # The base step is taken along the SIGN of the measured depth
                # remainder: a pinch short of the bar has to move outward, one
                # that overshot past it has to come back, so only a step in the
                # direction the measurement names can reduce the residual.
                step_sign = 1.0 if nrm > 0.0 else -1.0
                direction = np.asarray(fr["n"], float) * step_sign
                log("%s: %.3f m left (%.3f m in depth, repeated=%d) - stepping "
                    "the BASE %.3f m along the door normal (sign %+.0f) and "
                    "re-solving" % (lab, resid, nrm, same, want, step_sign))
                moved = float(base_step(direction, want, lab + "-back"))
                if moved > 0.004:
                    redock_m += moved
                    RESULT.setdefault("seat_redocks", []).append(
                        {"tag": lab, "axis": "back",
                         "asked_m": round(want, 3), "moved_m": round(moved, 3),
                         "nrm_m": round(nrm, 4), "resid_m": round(resid, 4)})
                    continue
        log("%s: %.3f m left and no base rung moved; re-solving from the arm "
            "this leg reached" % (lab, resid))
    return False, reached, redock_m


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
    f0 = finger_state()
    if f0 is not None and max(f0) < 0.020:
        log("%s: fingers %s were closed before the approach - opening"
            % (tag, "[%.4f, %.4f]" % (f0[0], f0[1])))
        call("open", open_gripper, ARM)
        f0 = finger_state()
        log("%s: fingers now %s"
            % (tag, "n/a" if f0 is None else "[%.4f, %.4f]" % (f0[0], f0[1])))
    ok1, _ = servo_to(plan["pre"], quat, tag + "-pre", tol_m=0.030, tries=1,
                      max_steps=SEAT_STEPS)
    if not ok1:
        log("%s: pregrasp not reached; closing from where the hand is" % tag)
    cls = "unknown"
    fingers = None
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
                if k >= 2:
                    # The measured handle centre has not moved between two
                    # failed closes of a SHUT door, so repeating the same
                    # correction lands the same pinch beside the bar.  On the
                    # third close alternate a small lateral offset on top of
                    # the measured one.
                    extra = RESEAT_SIGN[0] * float(CONFIG.get("reseat_lat_m", 0.020))
                    RESEAT_SIGN[0] = -RESEAT_SIGN[0]
                    off = max(-RETRY_LAT_MAX_M, min(RETRY_LAT_MAX_M, off + extra))
                    log("%s: alternating re-seat offset %+.3f m on top of the "
                        "measured correction" % (tag, extra))
            corr = -DEEPEN_M
            if cur0 is not None and hb:
                d_now = float(hb.get("proj", 0.0)) - float(np.asarray(cur0, float)[:2] @ fr["n"][:2])
                corr = max(-RETRY_DEPTH_MAX_M,
                           min(RETRY_BACK_MAX_M, d_now - SEAT_TARGET_M))
            goal = np.asarray(plan["aim"], float) + fr["n"] * corr + fr["t"] * off
            log("%s: close %d was %s (fingers %s) -> re-seat %+.3f m along the "
                "door normal, %+.3f m sideways"
                % (tag, k, cls,
                   "n/a" if fingers is None else "[%.4f, %.4f]" % (fingers[0], fingers[1]),
                   corr, off))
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
        ok2, tcp, redock_m = seat_with_gate(goal, quat, "%s-seat%d" % (tag, k + 1),
                                    plan, seat_deadline)
        if redock_m > 0.0:
            log("%s: seat%d used %.3f m of base re-dock"
                % (tag, k + 1, redock_m))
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
            log("%s: seat%d short (miss %s, pinch %.3f m) - checking the seat "
                "gate"
                % (tag, k + 1, "n/a" if miss is None else "%.3f m" % miss,
                   -1.0 if depth is None else depth))
        miss_now = None if cur is None else float(
            np.linalg.norm(np.asarray(cur, float) - np.asarray(goal, float)))
        seat_lim = float(CONFIG.get("hard_seat_m", SEAT_ACCEPT_M))
        if (CONFIG.get("hard_seat") and k < 2
                and (miss_now is None or miss_now > seat_lim)):
            # A seat that did not arrive is a HARD failure, not something to
            # close on: both recorded successes closed within 0.001-0.002 m of
            # their handle target, while every recorded 0.03-0.17 m miss came
            # from a Cartesian fallback that had dragged the hand off the bar.
            log("%s: seat%d is %s from its goal (> %.3f m) - re-seating "
                "instead of closing on a bad pinch"
                % (tag, k + 1, "n/a" if miss_now is None else "%.3f m" % miss_now,
                   seat_lim))
            RESULT.setdefault("seat_rejects", []).append(
                None if miss_now is None else round(miss_now, 3))
            continue
        if (CONFIG.get("hard_seat") and miss_now is not None
                and miss_now > seat_lim):
            # Last attempt: no re-seat is affordable any more, so close here
            # rather than giving up the grasp, and record that it was short.
            log("%s: seat%d is %.3f m from its goal on the last attempt - "
                "closing here as a last-chance grip" % (tag, k + 1, miss_now))
            RESULT.setdefault("seat_last_chance", []).append(round(miss_now, 3))
        save("t12_" + tag + "_seat")
        closed = call("close", close_gripper, ARM)
        inhand = call("inhand", check_object_in_hand, ARM)
        fingers = finger_state()
        cls = grip_class(fingers, inhand)
        RESULT.setdefault("grips", []).append(
            {"tag": tag, "close": closed, "inhand": inhand,
             "fingers": None if fingers is None else
             [round(fingers[0], 4), round(fingers[1], 4)],
             "class": cls, "seat": plan["seat"],
             "depth": None if depth is None else round(float(depth), 3)})
        log("%s: close_gripper=%s check_object_in_hand=%s fingers=%s -> %s"
            % (tag, closed, inhand,
               "n/a" if fingers is None else
               "[%.4f, %.4f]" % (fingers[0], fingers[1]), cls))
        if inhand is False:
            # check_object_in_hand is False in 12 recorded failing closes and
            # never False in a successful one, so it is an honest no-grip
            # signal.  Reopen and re-seat instead of spending the pull phase
            # dragging an empty gripper against the cabinet.
            log("%s: check_object_in_hand is False - reopening and re-seating "
                "instead of pulling" % tag)
            RESULT["grips"][-1]["class"] = "inhand-false"
            call("open", open_gripper, ARM)
            continue
        if cls in ("held", "marginal"):
            lo = None if fingers is None else float(min(fingers))
            hi = None if fingers is None else float(max(fingers))
            one_pad = (cls == "marginal" and lo is not None
                       and (hi >= GRIP_OPEN_RAD or lo < 0.003))
            if one_pad and k < 2 and elapsed() < seat_deadline - 12.0:
                # A real pinch stops BOTH pads on the bar.  One pad still at its
                # open limit means it never touched anything, and one pad closed
                # to zero means it met no resistance there either - the bar is
                # beside the hand.  All three recorded one-pad closes (fingers
                # [0.0001, 0.0440], [0.0000, 0.0285], [0.0001, 0.0140]) went
                # empty on the very next pull step, so re-seat on the measured
                # offset instead of spending the pull phase on them.
                log("%s: one-pad pinch [%.4f, %.4f] - re-seating instead of "
                    "pulling" % (tag, lo, hi))
                call("open", open_gripper, ARM)
                RESULT["grips"][-1]["class"] = "one-pad"
                continue
            if (CONFIG.get("tight_grip") and lo is not None and k < 2
                    and elapsed() < seat_deadline - 12.0):
                t_hi = float(CONFIG.get("tight_hi_rad", 0.020))
                t_span = float(CONFIG.get("tight_span_rad", 0.012))
                tight = (lo >= 0.003 and hi <= t_hi
                         and (hi - lo) <= t_span)
                if not tight:
                    # Both recorded successes stopped BOTH pads in a narrow,
                    # symmetric band ([0.0063, 0.0062] and [0.0051, 0.0068],
                    # i.e. the bar's own cross-section), while the near-miss
                    # failures closed wide or asymmetric ([0.0159, 0.0383],
                    # [0.0434, 0.0393], [0.0147, 0.0290]) and then pulled the
                    # bar out of the pads.  A loose pinch is not a grip: open
                    # and re-seat on the measured offsets instead of spending
                    # the pull on it.
                    log("%s: pinch [%.4f, %.4f] (span %.4f rad) is too wide or "
                        "asymmetric for the bar - opening and re-seating "
                        "instead of pulling" % (tag, lo, hi, hi - lo))
                    call("open", open_gripper, ARM)
                    RESULT["grips"][-1]["class"] = "loose-pinch"
                    continue
            return True, plan, scene, cls
        if elapsed() > seat_deadline or k >= 2:
            break
        call("open", open_gripper, ARM)
    if cls == "empty" or cls == "unknown":
        # Nothing between the pads.  Do NOT spend the pull phase dragging a
        # closed empty hand: the caller decides whether a second grasp is
        # affordable, and an empty pinch only pushes the door.
        log("%s: no pinch after 3 close attempts (%s); keeping the budget"
            % (tag, cls))
        return False, plan, scene, cls
    # Reaching this point means no close produced a two-pad pinch (a hard seat
    # gate skip, a one-pad pinch, or an exhausted budget): report that
    # honestly instead of returning the previous attempt's class.
    return False, plan, scene, "no-grip"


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


def _nav_along(d, dist, label):
    """One navigate_relative call; returns the measured travel along ``d``."""
    fresh_base()
    if BASE[0] is None or BASE[1] is None:
        return 0.0
    yaw = float(BASE[1])
    fwd = np.array([math.cos(yaw), math.sin(yaw)], float)
    lft = np.array([-math.sin(yaw), math.cos(yaw)], float)
    dxy = np.asarray(d, float)[:2] * float(dist)
    before = np.asarray(BASE[0], float)[:2].copy()
    got = call(label + "-nav", navigate_relative,
               forward_m=float(dxy @ fwd), lateral_m=float(dxy @ lft),
               delta_yaw=0.0)
    ok = isinstance(got, dict) and bool(got.get("success"))
    code = None if not isinstance(got, dict) else got.get("failure_code")
    fresh_base()
    if BASE[0] is None:
        return 0.0
    moved = np.asarray(BASE[0], float)[:2] - before
    along = float(moved @ np.asarray(d, float)[:2])
    log("%s: navigate_relative ok=%s code=%s asked %.3f m along %s -> moved "
        "%.3f m" % (label, ok, code, float(dist),
                    np.round(np.asarray(d, float)[:2], 2).tolist(), along))
    if not ok and along <= 0.004:
        return 0.0
    return along


def base_step(dir_world, dist, label):
    """Translate the base `dist` metres along a WORLD horizontal direction.

    Returns the distance actually travelled along that direction (0.0 when the
    planner refused or the base did not move).

    Retry accounting (measured on the recorded traces): the previous version
    re-issued the SAME goal after a refusal, so four failing seeds logged
    5-14 identical navigate_relative calls on one line and never moved again,
    while no successful trace exceeded one refusal.  This version counts
    refusals, answers the SECOND one with a CHANGED heading (a lateral offset
    rather than the same line) and freezes base motion after a third refusal so
    the remaining budget is not spent replaying a goal the planner rejects.
    """
    d = np.asarray(dir_world, float).reshape(3).copy()
    d[2] = 0.0
    n = float(np.linalg.norm(d))
    if not np.isfinite(n) or n < 1e-6 or dist <= 0.0:
        return 0.0
    d = d / n
    if BASE_FROZEN[0]:
        log("%s: base motion frozen after repeated planner refusals" % label)
        return 0.0
    along = _nav_along(d, dist, label)
    if along > 0.004:
        NAV_FAILS[0] = 0
        return along
    NAV_FAILS[0] += 1
    if NAV_FAILS[0] >= 2:
        side = perp(np.array([d[0], d[1], 0.0], float))
        alt = None
        if side is not None:
            alt = unit(np.asarray(d, float) + 0.55 * np.asarray(side, float))
        if alt is None:
            alt = d
        log("%s: planner refused the same line twice - one retry on a changed "
            "heading (lateral offset %.2f m)" % (label, 0.55 * float(dist)))
        along = _nav_along(alt, dist, label + "-alt")
        if along > 0.004:
            NAV_FAILS[0] = 0
            return along
        NAV_FAILS[0] += 1
    if NAV_FAILS[0] >= 3:
        BASE_FROZEN[0] = True
        log("%s: %d base-motion refusals - no further base motion this episode"
            % (label, NAV_FAILS[0]))
    return 0.0


def base_drag(plan, banked, tag):
    """Open the door by stepping the BASE back along the door's own normal.

    The jaws are closed on the handle and the arm pose is held, so a base
    translation along the door normal carries the handle with it and swings the
    door on its hinge.  This is what actually opened the door on the recorded
    seeds: every successful trace stepped the base while the pinch was held,
    and one 0.09 m step on a 0.30 m hinge radius is ~17 deg of opening for a
    single call, whereas the arm arc needed several legs for the same angle.

    Each step is MEASURED (base displacement plus, at the configured cadence,
    the door angle) and the sequence stops on the first step that does not
    move the base or on pads that have closed empty.  The banked opening is the
    larger of the measured angle and the arc-length estimate moved/radius.
    """
    n_out = unit(np.asarray(plan["n_out"], float))
    if n_out is None:
        return banked
    steps = int(CONFIG.get("drag_steps", 3))
    step_m = float(CONFIG.get("drag_step_m", 0.09))
    every = max(1, int(CONFIG.get("drag_measure_every", 1)))
    r = float(plan.get("radius0") or DEFAULT_RADIUS_M)
    r = min(max(r, MIN_RADIUS_M), MAX_RADIUS_M)
    best0 = float(banked.get("deg") or 0.0)
    best = best0
    total = 0.0
    done = 0
    for i in range(max(1, steps)):
        if HALT[0] or elapsed() > PULL_END_S - 8.0:
            break
        moved = float(base_step(n_out, step_m, "%s-drag%d" % (tag, i + 1)))
        if moved <= 0.004:
            log("%s: base drag step %d moved %.3f m - ending the drag"
                % (tag, i + 1, moved))
            break
        done += 1
        total += moved
        fingers = finger_state()
        if fingers is not None and grip_class(fingers) == "empty":
            log("%s: pads closed empty after drag step %d (fingers [%.4f, "
                "%.4f]) - ending the drag" % (tag, i + 1, fingers[0], fingers[1]))
            break
        if CONFIG.get("drag_measure", True) and ((i + 1) % every == 0):
            m = opening_measure(SCENE, plan, want_handle=True)
            if m.get("deg") is not None:
                best = max(best, float(m["deg"]))
        log("%s: drag step %d moved %.3f m (armed %.3f m, measured %.1f deg)"
            % (tag, i + 1, moved, total, best))
    est = best0 + math.degrees(total / max(r, 0.06))
    # The banked opening is the MEASURED angle only: the arc estimate is
    # recorded as evidence but never gates a stop decision.
    banked["deg"] = max(best0, best)
    banked["drag_steps"] = int(banked.get("drag_steps") or 0) + done
    banked["drag_m"] = round(float(banked.get("drag_m") or 0.0) + total, 3)
    banked["drag_est_deg"] = round(est, 1)
    log("%s: base drag %d steps / %.3f m -> banked %.1f deg (measured %.1f, "
        "arc estimate %.1f)" % (tag, done, total, banked["deg"], best, est))
    return banked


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
    stale = 0                  # consecutive pull legs with NO door-angle read
    retreats = 0
    prev_best = float(banked.get("deg") or 0.0)
    grip = "unknown"
    last_adv = None            # last measured arm advance
    p_h = None                 # hinge point (world), fixed once the pull starts
    tgt_deg = None
    no_gain = 0                # consecutive pull legs with no absolute gain
    open_pads = 0              # consecutive legs with both pads at open limit
    if CONFIG.get("drag_first") and not HALT[0]:
        banked = base_drag(plan, banked, tag)
        best = max(best, float(banked.get("deg") or 0.0))
        prev_best = best
        if HALT[0] or float(banked.get("deg") or 0.0) >= float(
                CONFIG.get("open_target_deg", 70.0)):
            log("%s: door banked at %.1f deg after the base drag - keeping the "
                "grip and stopping all motion" % (tag, float(banked.get("deg") or 0.0)))
            cur = tcp_now()
            banked["tcp"] = None if cur is None else np.round(cur, 3).tolist()
            fingers = finger_state()
            g_now = grip_class(fingers)
            # The pull only starts from a two-pad pinch, so an unreadable
            # finger state keeps the grip (a released door can swing shut).
            banked["grip_measured"] = g_now
            banked["grip"] = grip if grip in ("held", "marginal") else (
                g_now if g_now in ("held", "marginal", "empty") else "held")
            banked["hinge"] = float(hinge)
            banked["radius"] = float(r)
            return banked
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
        if m["deg"] is None:
            # Absolute-opening gate: a leg whose door angle could not be
            # measured is not evidence that the door moved.  It banks nothing
            # and three of them in a row end the pull instead of dragging a
            # pinch blindly against the cabinet.
            stale += 1
        else:
            stale = 0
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
        fingers = finger_state()
        g = grip_class(fingers)
        if g != "unknown":
            grip = g
        log("%s-pull%d: banked=%.1f deg adv=%.3f hinge=%+0.0f r=%.2f grip=%s "
            "fingers=%s" % (tag, step + 1, best, adv, hinge, r, grip,
                            "n/a" if fingers is None else
                            "[%.4f, %.4f]" % fingers))
        if grip == "empty":
            log("%s: both fingers ran to their closed limit - the pinch is "
                "empty" % tag)
            break
        gain = max(best - prev_best, 0.0)
        # Absolute-progress gates.  A pinch that stays in the pads while the
        # measured door angle does not advance is not opening the door; and two
        # consecutive readings with BOTH pads at their open limit mean the bar
        # has left the jaws.  In both cases the pull stops with the measured
        # opening banked instead of dragging an open hand against the cabinet.
        if gain < 0.15:
            no_gain += 1
        else:
            no_gain = 0
        if (fingers is not None and grip == "marginal"
                and float(max(fingers)) >= GRIP_OPEN_RAD):
            open_pads += 1
        else:
            open_pads = 0
        if open_pads >= int(CONFIG.get("pull_open_pads", 2)):
            log("%s: both pads sat at their open limit for %d pull legs - the "
                "bar has left the jaws; stopping the pull" % (tag, open_pads))
            break
        if no_gain >= int(CONFIG.get("pull_stall_steps", 4)) and best < PHI_TARGET_DEG:
            log("%s: no absolute opening gain for %d pull legs (banked %.1f "
                "deg) - stopping the pull and keeping the measured opening"
                % (tag, no_gain, best))
            break
        stall = stall + 1 if gain < 0.35 * math.degrees(bite) else 0
        if stall >= 3:
            log("%s: door stopped turning (%.1f deg) while the hand was still "
                "asked to move - keeping the opening instead of dragging the "
                "pinch off the handle" % (tag, best))
            break
        if best >= PHI_TARGET_DEG:
            log("%s: door measured open (%.1f deg)" % (tag, best))
            break
        if stale >= 3:
            log("%s: no absolute door-angle measurement for %d pull legs - "
                "keeping the measured opening instead of pulling blind"
                % (tag, stale))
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
def run_episode():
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
            if (CONFIG.get("redock_attempt")
                    and float(banked.get("deg") or 0.0) < 8.0):
                # A second grasp from the SAME dock pose replays the same
                # handle patch and the same IK branch - the recorded failure
                # pattern.  Re-take the stand-off on the support's edge first,
                # then observe and plan again from that new viewpoint.
                goal = lane_goal(SCENE.get("support"))
                if goal is not None:
                    drove = go_to_pose(goal, "redock-" + tag)
                    log("attempt %d: fresh lane dock executed=%s (%.1f deg "
                        "banked)" % (attempt + 1, drove,
                                     float(banked.get("deg") or 0.0)))
                    if drove:
                        fresh_base()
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
        if float(banked["deg"]) >= float(CONFIG.get("open_target_deg", 70.0)):
            log("%s: measured opening %.1f deg >= %.0f deg - stopping all "
                "motion and keeping the grip"
                % (tag, float(banked["deg"]),
                   float(CONFIG.get("open_target_deg", 70.0))))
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


# ---------------------------------------------------------------------------
# entry point
# ---------------------------------------------------------------------------
def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        v = float(value)
        return v if np.isfinite(v) else None
    if isinstance(value, (int, np.integer)) and not isinstance(value, bool):
        return int(value)
    if isinstance(value, (bool, str)) or value is None:
        return value
    return str(value)


def run_task(public, tools):
    """Episode entry point: bind the public API, then run the door policy."""
    reset_state()
    bind_public(public)
    TOOLS[0] = tools
    try:
        run_episode()
    except Exception as exc:
        HALT[0] = True
        log("policy aborted: %r" % (exc,))
    RESULT["program"] = CONFIG["name"]
    RESULT["use_candidate"] = bool(CONFIG["use_candidate"])
    RESULT["candidate_calls"] = int(CANDIDATE_SEQ[0])
    return _jsonable(dict(RESULT))

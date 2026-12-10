"""Lift2 policy - pull open the drawer of the white bedside table.

Revision 8 (this program) adds a GEOMETRIC HANDLE CANDIDATE on top of
revision 7.  Both revision 5-7 handle ladders depend on a segmentation model
naming the knob, and the sampled traces show that name is unreliable: the same
picture yields 'drawer' as a stable panel but 'knob'/'drawer knob' as 4-13 point
slivers, and when no knob is localized at all the aim falls back to the middle of
the drawer front, where a pinch can only close on air and the measured travel
stays 0 for the whole episode.  The knob is also simply a BUMP on the front
plane, which the panel cloud already measures, so:

  1. the panel cloud is kept with the frame and searched for a compact,
     knob-sized cluster that protrudes BUMP_MIN_M (4 mm) above the ROBUST median
     front plane (median, not the 90th percentile the handle band uses, so a
     small knob cannot define its own reference plane);
  2. that cluster is offered as an ordinary candidate to the SAME acceptance
     test as the model candidates (inside the drawer band, plausible
     protrusion, valid band measurement), and only when the model ladders
     produced nothing usable, so it never overrides a well-populated handle
     mask;
  3. a re-localized panel must have at least PANEL_MIN_PTS points and a
     PANEL_MIN_SPAN_M tangential span to replace the running front frame, so a
     sliver label at the new standoff cannot redefine the drawer plane.

Nothing about the pull, the aperture test or the budgets changes here.

Revision 7 (kept) adds MEASURED-APERTURE ENGAGEMENT on top of
revision 6.  The sampled failures that never opened the drawer at all are
retention failures, not reach failures: close_gripper is commanded at a
geometrically plausible seat and the measured pads then read 2.5e-6..5.7e-3 rad
(both pads on air) or at most 1.2e-2 rad (one pad only), and the measured
drawer-front travel stays 0 while every successful episode reads
0.008..0.030 rad.  The seat depth is a MODEL value (half the measured knob
protrusion plus a margin), so it can be a few millimetres in front of the part.
This revision therefore closes the loop on the MEASURED aperture:

  1. If both pads read on air after the close, the gripper is re-opened, the
     pads are advanced DEPTH_STEP_M (4 mm) further behind the face along the
     measured front normal, and the close is repeated, up to DEPTH_TRIES (2)
     times.  Only the measured aperture decides; a rejected depth is never
     presented as a grip.
  2. If a grip reads as touching but a whole pull segment produces no measured
     drawer-front travel, the depth is refined AT THE CURRENT PAD POSITION and
     the grip is closed and pulled once more, instead of only abandoning the
     geometry and re-seating somewhere else.
  3. Both refinements draw on one small shared budget (DEEPEN_BUDGET = 4), so a
     single stubborn seat cannot consume the pull window, and every refinement
     is gated on the measured TCP residual of the deeper move: if the pads
     cannot physically get there, the measured seat stands and the gripper is
     re-opened rather than dragged closed into the drawer front.

Revision 6 (kept) keeps revision 5 and changes only the SEAT
EXECUTION path - the failure class the sampled traces leave open: the seat point
solves, but move_to_joint_positions does not arrive, and the failed plan is then
retried at the SAME approach orientation from a new depth until the grip window
closes.  Four bounded changes:

  1. A seat target is probed BEFORE the gripper is opened or any joint motion is
     commanded, so an unreachable seat costs one read-only query instead of an
     open plus a pregrasp plus an IK query plus a move.
  2. A rejected seat target is remembered for the current base pose (_IKFAIL).
     The previous revision re-asked the same geometry and burned its IK budget
     on identical failures; now each query probes a DIFFERENT geometry.
  3. A joint target that the measured arm state shows did not execute is
     remembered too (_STUCK), with the residual read back from
     get_current_joint_positions, so a later plan try cannot re-adopt it.
  4. After a seat plan fails to EXECUTE, the next try changes the approach
     ORIENTATION (straight -> +18 deg -> -18 deg -> other arm) instead of only
     sliding the aim along the drawer tangent at the orientation that just
     failed.
Both memories are cleared whenever the base moves, because reachability is a
function of the base pose.  Commanded and measured values stay separate: a
solution is evidence of reachability, never of arrival; only the measured joint
residual and TCP residual decide.

Revision 5 (kept).  The twelve sampled episodes of revision 4 (6 success
/ 6 failure, mean progress 1/2) split the residual failures into two measured
local defects, and this revision changes exactly those:

  1. DOCKING GAVE UP TOO EARLY (the seed-2 trace).  The base crept in 0.05 m
     steps only while a fixed pool of three seat probes lasted, and once it
     stood 0.47 m from the aim - 0.011 m above the 0.46 m floor - the
     "need > NAV_STOP_GAP_M" test suppressed the base call entirely, so the seat
     point was never re-probed from a new pose although 3 of the 6 permitted base
     calls and most of the IK budget were unused.  The creep now continues with a
     0.030 m minimum step down to a 0.42 m floor over up to nine base calls, and
     every one of those creep steps is gated by the read-only seat probe.
  2. THE PADS CLOSED ON AIR OR ONLY HALF-CLAMPED THE PART (the seed-1 trace).
     The seat was reached and close_gripper returned True, but the measured
     apertures were 2.5e-6..5.7e-3 rad (both pads on air) or <= 1.2e-2 rad (one
     pad only) and the measured drawer-front travel stayed 0, while every
     successful episode read 0.008..0.030 rad.  So: the seat depth now carries
     the measured half protrusion PLUS a 5 mm straddle margin with a 9..22 mm
     floor/ceiling, the re-seat offsets come from the MEASURED knob tangential
     span instead of a fixed +/-13 mm grid, a two-sided aperture above the empty
     threshold is REQUIRED before any drag segment is commanded, and a grip whose
     pads read shallow while the measured front does not move is abandoned inside
     the pull loop instead of burning the remaining grip budget on it.
  3. A RE-SEGMENTED KNOB CLOUD MAY MOVE THE AIM ONLY BY A BOUNDED STEP (60 mm,
     and 100 mm only with a well-populated cloud), so one bad SAM3 mask at the
     new standoff cannot throw away a good running estimate.

Commanded, measured and historical values stay separate: the drawer-front travel
is only ever the measured front-plane offset minus its baseline, and a commanded
drag segment is never credited as measured motion.  close_gripper's True is a
command/contact signal only; the measured pads and the measured front plane
decide.

Revision 4 (kept; revision 5 builds on it).  The twelve sampled episodes of the
previous program
(2 success / 10 failure, mean progress 1/6) put the earliest unmet condition at
the SEAT reachability of the standoff the policy committed to: 9 of the 10
failures never closed the gripper and each recorded a dozen rejected seat IK
probes (best position error 0.025-0.062 m).  The two successes solved the seat
from a 0.574-0.581 m planar base->aim radius with an ESSENTIALLY HORIZONTAL
approach quaternion, while the failures probed from 0.62 m and beyond, and one
failure only solved after a pitched 0.049-normal probe at a closer standoff.

So this revision changes four things, each tied to a measured failure:

  1. The drawer-front frame is forced HORIZONTAL.  The previous SVD accepted a
     front normal with up to 26 deg of pitch; the seat quaternion inherited that
     pitch and the wrist could not solve it.  The plane normal is projected onto
     the world XY plane before any plan is built (a pitched approach survives
     only as a bounded explicit fallback).
  2. The base drives to a 0.55 m planar base->aim radius and may creep to 0.46 m
     in 0.05 m steps, asking the read-only seat probe before every extra base
     call (previous: commit to 0.62 m, floor 0.52 m, 4 calls, then burn the IK
     budget re-probing the same geometry from the same standoff).
  3. The seat depth comes from the MEASURED knob protrusion instead of a fixed
     6 mm, and a knob candidate is only used when its front-band geometry lands
     inside the drawer's tangential and height band.
  4. The grip is accepted or rejected by the MEASURED finger aperture, not by
     the close command's return value: a pinch reads 0.008-0.011 rad while a
     miss reads 0.001-0.003 rad, and the drag loop keeps pulling while the pads
     still straddle something even when the front-plane re-segmentation fails
     (that is exactly how the successful episode reached the open target).

Commanded, measured and historical values stay separate: the drawer-front travel
is only ever the measured front-plane offset minus its baseline, and a commanded
drag segment is never credited as measured motion.

Every project tool is reached through the ``public`` argument of ``run_task``;
nothing is read from module globals.  A tool error is evidence, never a crash,
and a task termination latches a halt so no further command is issued.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

# ------------------------------------------------------------------ module state
_T0 = [time.time()]
_HALT = [False]
_API = {}
_SOLVED = {}
_IKFAIL = {}
_STUCK = {}
_IK = [0]
_MOVE = [0]
_PROBE = [0]
_IKERR = [0]
_DEEPEN = [0]
_RES = {}


def _blank_result():
    return {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
            "attempts": 0, "measurements": 0, "handle_source": None,
            "nav_calls": 0, "radius_m": None, "reach_ok": False,
            "tilt_deg": None, "pads": None, "span_t": None,
            "reseat_off_m": None, "grips_rejected": 0, "slack": 0,
            "ik_errors": 0, "stuck": 0, "orientation_retries": 0,
            "depth_refinements": 0, "regrips": 0, "notes": []}


# ------------------------------------------------------------------ budgets
T_NAV_END = 100.0          # do not start a base move after this
T_SEAT_END = 168.0         # do not start a new grip after this
T_PULL_END = 208.0         # stop commanding drag segments after this
T_HARD_END = 232.0         # absolute stop for any new command
IK_BUDGET = [18]           # non-cached solve_ik queries per episode
MOVE_BUDGET = [30]         # joint-space executions per episode

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
TARGET_RADIAL_M = 0.55     # base->aim planar radius to work from
NAV_MIN_RADIUS_M = 0.42    # never drive closer than this to the aim
NAV_REACH_STEP_M = 0.05    # creep this much closer when the seat is unsolvable
NAV_STOP_GAP_M = 0.025     # this close to the wanted radius counts as arrived
NAV_LATERAL_TOL_M = 0.05   # aim this close to the base centreline
NAV_FORWARD_MIN = 0.05
NAV_FORWARD_MAX = 0.26
NAV_LATERAL_MAX = 0.20
NAV_YAW_MAX = 0.30
NAV_YAW_DONE_RAD = 0.10
NAV_MIN_STEP_M = 0.020
NAV_MAX_CALLS = 9          # a creep step is cheap; the seat probe gates it
NAV_PROBE_BUDGET = [8]     # seat probes spent while docking (time/IK bound)
NAV_FINE_GAP_M = 0.006     # a creep this small still earns a base call
NAV_CREEP_MIN_M = 0.030    # ... but never command less than this forward step

TILT_STRAIGHT = 0.0
TILT_DEGS = (18.0, -18.0)
PREGRASP_TOL_M = 0.035
SEAT_TOL_M = 0.030
MAX_SEAT_TOL_M = 0.050
PULL_TOL_M = 0.020

# ------------------------------------------------------------------- the pull
MAX_ATTEMPTS = 3           # seats whose pads measured a real two-sided grip
MAX_PLAN_TRIES = 7         # seat plans tried at all
# Fallback re-seat grid only: the offsets actually used are derived at run time
# from the MEASURED knob tangential span (see RESEAT_OFF_*).
GRIP_TRIES = ((0.000, 0.000), (0.013, 0.000), (-0.013, 0.000),
              (0.000, 0.006), (0.000, -0.006))
RESEAT_OFF_MIN_M = 0.008   # floor on the measured half-span re-seat offset
RESEAT_OFF_MAX_M = 0.020   # ceiling on the measured half-span re-seat offset
FIRST_STEP_M = 0.030       # shorter first segment: test the grip before pulling
STEP_LEN_M = 0.032
RETRY_STEP_M = 0.024
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015          # cap on one commanded height correction
DEPTH_STEP_M = 0.004       # one measured-aperture depth refinement step
DEPTH_TRIES = 2            # depth refinements inside one seat
DEEPEN_BUDGET = 4          # depth refinements + deeper re-grips per episode
DEPTH_TOL_M = 0.002        # a depth step must be COMMANDED, not skipped as done
PULL_JOINT_GUARD_RAD = 0.60
OPEN_TARGET_M = 0.130      # measured drawer-front travel that counts as open
MIN_ANY_GAIN_M = 0.005
EMPTY_GRIP_RAD = 0.005     # both pads met on air
OPEN_FINGER_RAD = 0.040    # a pad still at (or near) its open stop
SHALLOW_GRIP_RAD = 0.012   # one pad touching the part, the other on air

# ------------------------------------------------------------------ the aim
AIM_JUMP_ACCEPT_M = 0.060  # bounded step a re-segmented cloud may move the aim
AIM_JUMP_HARD_M = 0.100    # beyond this the cloud must be well populated
AIM_JUMP_MIN_PTS = 12
BUMP_MIN_M = 0.004         # protrusion above the median front plane for a bump
BUMP_MIN_PTS = 8           # a bump cluster must have at least this many points
BUMP_SPAN_T_M = 0.12       # ... and be knob-sized along the drawer tangent
BUMP_SPAN_Z_M = 0.10       # ... and in height
PANEL_MIN_PTS = 60         # a re-localized panel may not be a sliver
PANEL_MIN_SPAN_M = 0.10    # ... nor narrower than this along the tangent
SEAT_MARGIN_M = 0.005      # seat this far past the measured half protrusion
SEAT_DEPTH_MIN_M = 0.009
SEAT_DEPTH_MAX_M = 0.022

# the seat EXECUTION ladder: a failed seat is retried at the next orientation
# instead of at the same orientation from another depth (arm 1 is the right arm)
RECOVER_VARIANTS = ((0, TILT_STRAIGHT), (0, TILT_DEGS[0]), (0, TILT_DEGS[1]),
                    (1, TILT_STRAIGHT))

PANEL_PROMPTS = ("drawer", "nightstand drawer", "white drawer",
                 "white bedside table", "bedside table", "nightstand", "table")
HANDLE_PROMPTS = ("drawer knob", "white drawer knob", "drawer handle",
                  "drawer pull", "knob", "handle")
MOLMO_PROMPTS = ("the drawer knob of the white bedside table",
                 "the small handle on the front of the white drawer",
                 "the knob on the drawer")

PUBLIC_OPERATIONS = (
    "get_env_observation", "get_object_pose", "get_sam3_mask",
    "get_current_joint_positions", "get_current_eef_pose",
    "get_robot_relative_eef_pose", "get_robot_position", "get_room_context",
    "check_object_in_hand", "close_gripper", "open_gripper", "solve_ik",
    "move_hand", "move_lift", "move_to_joint_positions", "lift_arm",
    "goto_home_joint_position", "grasp_object", "navigate_relative",
    "navigate_to_pose", "get_navigation_pose", "get_room_navigation_route",
    "measure_surface_clearance", "find_object_base_rotate",
    "point_prompt_molmo", "segment_sam3_point_prompt",
)


# ------------------------------------------------------------------ plumbing
def log(message):
    print("[%7.2f] %s" % (time.time() - _T0[0], message), flush=True)


def elapsed():
    return time.time() - _T0[0]


def reset(public):
    _T0[0] = time.time()
    _HALT[0] = False
    _SOLVED.clear()
    _IKFAIL.clear()
    _STUCK.clear()
    _IK[0] = int(IK_BUDGET[0])
    _IKERR[0] = 0
    _DEEPEN[0] = int(DEEPEN_BUDGET)
    _MOVE[0] = int(MOVE_BUDGET[0])
    _PROBE[0] = int(NAV_PROBE_BUDGET[0])
    _RES.clear()
    _RES.update(_blank_result())
    bind(public)


def bind(public):
    """Collect the authorized public operations from the ``public`` argument."""
    api = {}
    for name in PUBLIC_OPERATIONS:
        fn = None
        try:
            fn = getattr(public, name, None)
        except Exception:  # noqa: BLE001 - an absent operation is not a crash
            fn = None
        if fn is None:
            for attr in ("tools", "api", "ops", "methods"):
                try:
                    holder = getattr(public, attr, None)
                except Exception:  # noqa: BLE001
                    holder = None
                if holder is None:
                    continue
                try:
                    candidate = getattr(holder, name, None)
                except Exception:  # noqa: BLE001
                    candidate = None
                if candidate is not None:
                    fn = candidate
                    break
        if fn is not None:
            api[name] = fn
    _API.clear()
    _API.update(api)
    log("bound %d public operation(s)" % len(api))
    return api


def call(label, name, *args, **kwargs):
    """Invoke one project tool; a tool error becomes evidence, never a crash."""
    if _HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    fn = _API.get(name)
    if fn is None:
        log("%s skipped: public operation %s is unavailable" % (label, name))
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - tool errors are evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            _HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def vec(value, size=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).reshape(-1)
    except Exception:  # noqa: BLE001
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if size is not None and out.size != size:
        return None
    return out


def as_point3(value, fill_z=0.0):
    out = vec(value)
    if out is None:
        return None
    if out.size >= 3:
        return np.array([out[0], out[1], out[2]], dtype=float)
    if out.size == 2:
        return np.array([out[0], out[1], float(fill_z)], dtype=float)
    return None


# ------------------------------------------------------------- robot frames
def base_frame():
    out = call("robot_position", "get_robot_position")
    if not isinstance(out, (tuple, list)) or len(out) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    try:
        rotation = Rot.from_quat(quat).as_matrix()
    except Exception:  # noqa: BLE001
        return None
    yaw_vec = vec(out[2])
    yaw = None if yaw_vec is None or yaw_vec.size < 1 else float(yaw_vec[0])
    return {"pos": pos, "rotation": rotation, "yaw": yaw}


def base_xyz():
    frame = base_frame()
    return None if frame is None else as_point3(frame["pos"])


def tcp_now(arm):
    out = call("eef:arm%d" % arm, "get_current_eef_pose", arm)
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def fingers(arm):
    out = call("joints", "get_current_joint_positions")
    if out is None:
        return None
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    idx = (16, 17) if int(arm) == 0 else (18, 19)
    return np.array([float(joints[idx[0]]), float(joints[idx[1]])], dtype=float)


def arm_joints(arm):
    out = call("joints", "get_current_joint_positions")
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    lo = 4 if int(arm) == 0 else 10
    return np.array([float(joints[lo + i]) for i in range(6)], dtype=float)


# --------------------------------------------------------------- perception
def cloud_of(result, label, min_pts=4, max_span=None):
    if not isinstance(result, (tuple, list)) or len(result) < 5 or result[0] is None:
        log("%s: no confident detection" % label)
        return None
    if result[3] is None:
        log("%s: no point cloud" % label)
        return None
    pts = np.asarray(result[3], dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < min_pts:
        log("%s: cloud too small (%d pts)" % (label, len(pts)))
        return None
    span = float(np.max(np.ptp(pts, axis=0)))
    if max_span is not None and span > float(max_span):
        log("%s: span %.3f m above the %.2f m gate" % (label, span, max_span))
        return None
    pos = vec(result[0], 3)
    if pos is None:
        pos = np.median(pts, axis=0)
    return {"pts": pts, "pos": pos, "span": span}


def pose_cloud(prompt, label=None, min_pts=4, max_span=None):
    tag = label or prompt
    out = call("pose:%s" % tag, "get_object_pose", prompt, True)
    return cloud_of(out, tag, min_pts=min_pts, max_span=max_span)


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, "get_object_pose", label, True, None, mask)
    return cloud_of(out, label, min_pts=min_pts, max_span=max_span)


def front_frame(points, bxy):
    """Front-face frame with a HORIZONTAL outward normal.

    The outward normal points from the part toward the robot.  The plane fit is
    used only for its horizontal bearing: a normal with any pitch is projected
    onto world XY, because a pitched seat quaternion is exactly what the wrist
    failed to solve in nine of the ten sampled failures.
    """
    if points is None:
        return None
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 3:
        return None
    base_pt = as_point3(bxy)
    if base_pt is None:
        return None
    centre = np.median(pts, axis=0)
    direction = np.array([base_pt[0] - centre[0], base_pt[1] - centre[1], 0.0])
    norm = float(np.linalg.norm(direction))
    if norm < 1e-3:
        return None
    n_out = direction / norm
    if len(pts) >= 20:
        projection = pts @ n_out
        top = float(np.percentile(projection, 80.0))
        band = pts[projection >= top]
        if len(band) >= 15:
            try:
                _u, _s, vt = np.linalg.svd(band - band.mean(axis=0))
                normal = np.asarray(vt[2], dtype=float).reshape(3)
                if float(normal @ n_out) < 0.0:
                    normal = -normal
                flat = np.array([float(normal[0]), float(normal[1]), 0.0])
                flat_norm = float(np.linalg.norm(flat))
                if flat_norm > 1e-6:
                    flat = flat / flat_norm
                    if float(flat @ n_out) > 0.70:
                        n_out = flat
            except Exception:  # noqa: BLE001 - a bad fit must not end the run
                pass
    t_axis = np.cross(np.array([0.0, 0.0, 1.0]), n_out)
    t_norm = float(np.linalg.norm(t_axis))
    if t_norm < 1e-6:
        return None
    t_axis = t_axis / t_norm
    projection = pts @ n_out
    front_proj = float(np.percentile(projection, 90.0))
    band = pts[projection >= front_proj - 0.030]
    if len(band) < 6:
        band = pts
    tang = band @ t_axis
    return {"n": n_out, "t": t_axis, "front_proj": front_proj, "centre": centre,
            "span_t": float(np.max(tang) - np.min(tang)),
            "t_lo": float(np.min(tang)), "t_hi": float(np.max(tang)),
            "z_lo": float(np.min(band[:, 2])), "z_hi": float(np.max(band[:, 2]))}


def locate_panel(prompts=None, bxy=None, min_pts=25):
    if bxy is None:
        bxy = base_xyz()
    base_pt = as_point3(bxy)
    if base_pt is None:
        log("panel: no base frame")
        return None
    for prompt in (prompts or PANEL_PROMPTS):
        got = pose_cloud(prompt, min_pts=min_pts, max_span=1.60)
        if got is None:
            continue
        try:
            frame = front_frame(got["pts"], base_pt)
            if frame is None:
                continue
            distance = float(float(base_pt @ frame["n"]) - frame["front_proj"])
        except Exception as exc:  # noqa: BLE001
            log("panel %r: frame geometry failed (%r)" % (prompt, exc))
            continue
        if not (0.15 <= distance <= 2.60):
            log("panel %r rejected: base distance %.2f m" % (prompt, distance))
            continue
        frame["prompt"] = prompt
        frame["distance"] = distance
        frame["n_points"] = len(got["pts"])
        frame["pts"] = got["pts"]  # kept so the handle can be found geometrically
        frame["n"][2] = 0.0
        log("panel %r: %d pts, base distance %.3f m, front z %.3f..%.3f, "
            "tangential span %.3f m, horizontal normal %s"
            % (prompt, len(got["pts"]), distance, frame["z_lo"],
               frame["z_hi"], frame["span_t"], np.round(frame["n"], 3)))
        return frame
    return None


def band_face(points, n_out, t_axis):
    """Front face, tangential centre and height of a thin band, in ONE frame."""
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    projection = pts @ n_out
    tang = pts @ t_axis
    top = projection >= float(np.percentile(projection, 90.0)) - 0.010
    if int(top.sum()) >= 3:
        h_tang = float(np.median(tang[top]))
    else:
        h_tang = float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(near.sum()) < 4:
        near = np.ones(len(pts), dtype=bool)
    h_proj = float(np.percentile(projection[near], 90.0))
    band = near & (projection >= h_proj - 0.008)
    if int(band.sum()) < 1:
        band = near
    return h_proj, float(np.median(tang[band])), float(np.median(pts[band, 2]))


def inside_panel(frame, points, pad_t=0.03, pad_z=0.06):
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    tang = float(np.median(pts @ frame["t"]))
    z = float(np.median(pts[:, 2]))
    ok = (frame["t_lo"] - pad_t <= tang <= frame["t_hi"] + pad_t
          and frame["z_lo"] - pad_z <= z <= frame["z_hi"] + pad_z)
    if not ok:
        log("knob candidate outside the drawer band: tang %+0.3f z %.3f" % (tang, z))
    return ok


def measured_face(frame, points, label):
    if frame is None or points is None or len(points) < 3:
        return None
    try:
        h_proj, h_tang, h_z = band_face(points, frame["n"], frame["t"])
    except Exception as exc:  # noqa: BLE001
        log("%s: band measurement failed (%r)" % (label, exc))
        return None
    protrusion = float(h_proj - frame["front_proj"])
    log("%s: %d pts, protrusion %+0.3f m, tangential %+0.3f, z %.3f"
        % (label, len(points), protrusion, h_tang, h_z))
    if not (-0.035 <= protrusion <= 0.070):
        log("%s rejected: part depth is not near the drawer front plane" % label)
        return None
    if not (frame["t_lo"] - 0.03 <= h_tang <= frame["t_hi"] + 0.03):
        log("%s rejected: outside the drawer width" % label)
        return None
    if not (frame["z_lo"] - 0.06 <= h_z <= frame["z_hi"] + 0.06):
        log("%s rejected: outside the drawer height band" % label)
        return None
    aim = np.array([frame["n"][0] * h_proj + frame["t"][0] * h_tang,
                    frame["n"][1] * h_proj + frame["t"][1] * h_tang,
                    h_z], dtype=float)
    tang_all = np.asarray(points, dtype=float).reshape(-1, 3) @ frame["t"]
    return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z,
            "protrusion": protrusion,
            "span_t": float(np.max(tang_all) - np.min(tang_all))}


def molmo_point(rgb, text):
    out = call("molmo:%s" % text, "point_prompt_molmo", rgb, text)
    if not isinstance(out, dict):
        return None
    height, width = rgb.shape[:2]
    for value in out.values():
        if value is None:
            continue
        try:
            u, v = value[0], value[1]
        except Exception:  # noqa: BLE001
            continue
        if u is None or v is None:
            continue
        u, v = int(u), int(v)
        if 0 <= u < width and 0 <= v < height:
            return (u, v)
    return None


def box_mask(shape, u, v, radius):
    height, width = int(shape[0]), int(shape[1])
    mask = np.zeros((height, width), dtype=bool)
    u = int(np.clip(u, 0, width - 1))
    v = int(np.clip(v, 0, height - 1))
    r = int(max(0, radius))
    mask[max(0, v - r):min(height, v + r + 1),
         max(0, u - r):min(width, u + r + 1)] = True
    return mask


def point_masks(rgb, point):
    out = call("sam3-point:%s" % (point,), "segment_sam3_point_prompt", rgb, point)
    if not out:
        return []
    try:
        ranked = sorted(out, key=lambda item: float(item.get("score", 0.0)),
                        reverse=True)
    except Exception:  # noqa: BLE001
        return []
    masks = []
    for item in ranked[:3]:
        try:
            mask = item.get("mask")
        except Exception:  # noqa: BLE001
            continue
        if mask is None:
            continue
        mask = np.asarray(mask)
        if mask.shape != rgb.shape[:2]:
            continue
        binary = mask.astype(bool)
        if int(binary.sum()) < 1:
            continue
        masks.append((float(item.get("score", 0.0)), binary))
    return masks


def _accept_candidate(frame, got, source, store):
    if got is None:
        return False
    if not inside_panel(frame, got["pts"]):
        return False
    found = measured_face(frame, got["pts"], "knob[%s]" % source)
    if found is None:
        return False
    found["source"] = source
    found["n_points"] = int(len(got["pts"]))
    store.append(found)
    return int(len(got["pts"])) >= 8


def knob_candidates(frame, rgb):
    """Text-prompt ladder first: a knob-sized cloud inside the drawer band."""
    store = []
    for prompt in HANDLE_PROMPTS:
        got = pose_cloud(prompt, min_pts=4, max_span=0.11)
        if got is None:
            continue
        if _accept_candidate(frame, got, prompt, store):
            break
    return store


def molmo_candidates(frame, rgb):
    """Molmo point -> small box / point mask, same frame, knob-sized only."""
    store = []
    if rgb is None:
        return store
    height, width = rgb.shape[:2]
    for text in MOLMO_PROMPTS:
        point = molmo_point(rgb, text)
        if point is None:
            continue
        if not (0 <= point[0] < width and 0 <= point[1] < height):
            continue
        log("molmo %r -> pixel %s" % (text, (point,)))
        for radius in (2, 3, 1):
            mask = box_mask(rgb.shape[:2], point[0], point[1], radius)
            got = masked_cloud(mask, "knob-box%d" % radius, min_pts=4,
                               max_span=0.13)
            if _accept_candidate(frame, got, "molmo-box%d" % radius, store):
                return store
        for _score, mask in point_masks(rgb, point):
            if int(mask.sum()) > 400:
                continue
            got = masked_cloud(mask, "knob-pt", min_pts=4, max_span=0.13)
            if _accept_candidate(frame, got, "molmo-point-mask", store):
                return store
    return store


def bump_candidates(frame):
    """A knob found purely from the drawer-front cloud geometry.

    The text and point-prompt ladders depend on a segmentation model naming the
    handle.  When they return nothing the previous revisions aimed at the middle
    of the drawer front, where a pinch can only close on air.  The knob is also a
    measurable bump on the front plane, so the panel cloud itself is searched for
    a compact, knob-sized cluster above a robust (median) front plane.
    """
    if not isinstance(frame, dict):
        return []
    pts = frame.get("pts")
    if pts is None:
        log("bump: the panel frame kept no cloud")
        return []
    pts = np.asarray(pts, dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 40:
        log("bump: panel cloud too small for a geometric handle search (%d pts)"
            % len(pts))
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    projection = pts @ n_out
    plane = float(np.percentile(projection, 50.0))
    above = pts[projection >= plane + BUMP_MIN_M]
    if len(above) < BUMP_MIN_PTS:
        log("bump: only %d point(s) rise %.3f m above the median front plane"
            % (len(above), BUMP_MIN_M))
        return []
    tang = above @ t_axis
    height = above[:, 2]
    span_t = float(np.max(tang) - np.min(tang))
    span_z = float(np.max(height) - np.min(height))
    if span_t > BUMP_SPAN_T_M or span_z > BUMP_SPAN_Z_M:
        log("bump: the protruding cluster spans %.3f m x %.3f m, which is not a "
            "knob" % (span_t, span_z))
        return []
    got = {"pts": above, "pos": np.median(above, axis=0),
           "span": float(np.max(np.ptp(above, axis=0)))}
    store = []
    if _accept_candidate(frame, got, "bump", store):
        log("bump: %d protruding point(s) form a knob-sized cluster (%.3f m x "
            "%.3f m) at %s" % (len(above), span_t, span_z,
                               np.round(np.median(above, axis=0), 3)))
    return store


def locate_knob(frame, rgb):
    """Best measured knob candidate in the panel frame, or None."""
    if frame is None:
        return None
    store = []
    try:
        store = knob_candidates(frame, rgb)
    except Exception as exc:  # noqa: BLE001
        log("knob prompt ladder failed (%r)" % (exc,))
        store = []
    if not store:
        try:
            store = molmo_candidates(frame, rgb)
        except Exception as exc:  # noqa: BLE001
            log("knob molmo ladder failed (%r)" % (exc,))
            store = []
    # the geometric bump is consulted only when the model ladders produced
    # nothing usable (empty, or a sliver below the populated-mask threshold): it
    # costs no tool call, but it must not override a handle the model did find
    try:
        populated = max([int(c["n_points"]) for c in store] or [0])
    except Exception:  # noqa: BLE001
        populated = 0
    if populated < AIM_JUMP_MIN_PTS:
        log("panel bump search: best model candidate has %d point(s)"
            % populated)
        try:
            store = list(store) + bump_candidates(frame)
        except Exception as exc:  # noqa: BLE001
            log("panel bump search failed (%r)" % (exc,))
    if not store:
        return None
    best = max(store, key=lambda c: (int(c["n_points"]),
                                     float(c["protrusion"])))
    log("knob chosen from %d candidate(s): source %r, %d pts, protrusion "
        "%+0.3f m, aim %s"
        % (len(store), best.get("source"), int(best["n_points"]),
           float(best["protrusion"]), np.round(best["aim"], 3)))
    return best


# ------------------------------------------------------------------ motion
def quat_wxyz_from_axes(approach, closing):
    a = np.asarray(approach, dtype=float).reshape(3)
    a = a / max(float(np.linalg.norm(a)), 1e-9)
    c = np.asarray(closing, dtype=float).reshape(3)
    c = c - a * float(c @ a)
    c = c / max(float(np.linalg.norm(c)), 1e-9)
    b = np.cross(a, c)
    rotation = np.column_stack([a, c, b])
    q_xyzw = Rot.from_matrix(rotation).as_quat()
    return np.array([q_xyzw[3], q_xyzw[0], q_xyzw[1], q_xyzw[2]], dtype=float)


def other_arm(arm):
    return 1 if int(arm) == 0 else 0


def wrap_angle(value):
    return float((float(value) + np.pi) % (2.0 * np.pi) - np.pi)


def horizontal_radius(base, point):
    if base is None or point is None:
        return None
    delta = (np.asarray(point, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
    return float(np.hypot(float(delta[0]), float(delta[1])))


def planar_geometry(base, anchor):
    """Base-local forward/lateral offset, planar radius and bearing to `anchor`."""
    if base is None or anchor is None:
        return None
    delta = (np.asarray(anchor, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
    rotation = np.asarray(base["rotation"], dtype=float)
    forward = float(delta @ rotation[:, 0])
    lateral = float(delta @ rotation[:, 1])
    return {"forward": forward, "lateral": lateral,
            "radius": float(np.hypot(float(delta[0]), float(delta[1]))),
            "bearing": float(np.arctan2(lateral, forward)),
            "height": float(delta[2])}


def face_point(frame):
    if frame is None:
        return None
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    t_mid = 0.5 * (float(frame["t_lo"]) + float(frame["t_hi"]))
    z_mid = 0.5 * (float(frame["z_hi"]) + float(frame["z_lo"]))
    return np.array([n_out[0] * frame["front_proj"] + t_axis[0] * t_mid,
                     n_out[1] * frame["front_proj"] + t_axis[1] * t_mid,
                     z_mid], dtype=float)


def clock_out():
    return elapsed() >= T_HARD_END


def motion_ok():
    return (not _HALT[0]) and (not clock_out())


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
    """Pinch plan: seat `depth` behind the aim, pregrasp PREGRASP_GAP_M in front."""
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    point_dir = (-n_out * float(np.cos(tilt))
                 + np.array([0.0, 0.0, float(np.sin(tilt))]))
    point_dir = point_dir / max(float(np.linalg.norm(point_dir)), 1e-9)
    quat_wxyz = quat_wxyz_from_axes(point_dir, t_axis)
    target = aim - n_out * float(depth)
    pregrasp = target - point_dir * PREGRASP_GAP_M
    return {"arm": int(arm), "aim": aim, "n": n_out, "t": t_axis,
            "tilt_deg": float(tilt_deg), "depth": float(depth),
            "target": target, "pregrasp": pregrasp,
            "q_wxyz": quat_wxyz, "kind": kind, "source": source}


def tcp_residual(arm, target):
    """Measured |TCP - target| in metres: the only evidence a pose was reached."""
    here = tcp_now(arm)
    if here is None:
        return None, None
    return float(np.linalg.norm(np.asarray(here["pos"], dtype=float)
                                - np.asarray(target, dtype=float).reshape(3))), here


def ik_key(plan, target):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), float(point[0]), float(point[1]), float(point[2]),
            float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def ik_solve(plan, target, label):
    """Read-only solve_ik with a cache, so a reach probe is reused by the move.

    A REJECTED target is cached as well: at one base pose the same geometry is
    rejected again, and re-asking it only spends the IK budget that a different
    orientation could have used.
    """
    key = ik_key(plan, target)
    if key in _SOLVED:
        log("%s: reusing the IK solution from the reach probe" % label)
        return _SOLVED[key]
    if key in _IKFAIL:
        log("%s: this seat geometry already failed to solve at this base pose; "
            "not asking again" % label)
        return None
    if _IK[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    _IK[0] -= 1
    joints = call(label + "-ik", "solve_ik",
                  np.asarray(target, dtype=float).reshape(3),
                  np.asarray(plan["q_wxyz"], dtype=float).reshape(4),
                  int(plan["arm"]), include_lift=True)
    out = vec(joints, 20)
    if out is None:
        _IKFAIL[key] = True
        _IKERR[0] += 1
        _RES["ik_errors"] = int(_IKERR[0])
        log("%s: IK rejected (arm %d, seat %s, tilt %+.0f deg); remembered for "
            "this base pose" % (label, int(plan["arm"]),
                                np.round(np.asarray(target, dtype=float).reshape(3), 3),
                                float(plan["tilt_deg"])))
        return None
    _SOLVED[key] = out
    return out


def joint_step(plan, target, label, guard=None):
    """solve_ik on `target` + move_to_joint_positions: the working primitive.

    Every command is followed by a read of the measured joint state, so the
    residual is measured evidence rather than the command's own echo.  A target
    the arm demonstrably could not execute is not offered to a later plan.
    """
    if not motion_ok():
        return False
    if _MOVE[0] <= 0:
        log("%s: no joint-move budget left" % label)
        return False
    lo = 4 if int(plan["arm"]) == 0 else 10
    key = ik_key(plan, target)
    if key in _STUCK:
        log("%s: this joint target already failed to execute at this base pose; "
            "not commanding it again" % label)
        return False
    before = arm_joints(plan["arm"])
    target_joints = ik_solve(plan, target, label)
    if target_joints is None:
        return False
    if guard is not None and before is not None:
        delta = float(np.max(np.abs(target_joints[lo:lo + 6] - before)))
        if delta > float(guard):
            log("%s: IK solution jumps the arm by %.2f rad; rejected"
                % (label, delta))
            return False
    log("%s: IK ok (arm %d, joint4 %.3f m, tilt %+.0f deg)"
        % (label, int(plan["arm"]), float(target_joints[3]),
           float(plan["tilt_deg"])))
    _MOVE[0] -= 1
    moved = bool(call(label + "-move", "move_to_joint_positions",
                      target_joints, 40, 10))
    after = arm_joints(plan["arm"])
    residual = None
    if after is not None:
        residual = float(np.max(np.abs(after - target_joints[lo:lo + 6])))
        log("%s: joint move=%s, measured joint residual %.3f rad (arm %d)"
            % (label, moved, residual, int(plan["arm"])))
    else:
        log("%s: joint move=%s, joint state unreadable after the move"
            % (label, moved))
    if not moved and (residual is None or residual > 0.20):
        # a target the measured arm state did not execute must not be re-adopted
        _STUCK[key] = True
        _RES["stuck"] = int(_RES.get("stuck", 0)) + 1
        log("%s: remembering this joint target as unexecutable at this base pose"
            % label)
    return moved


def go_to(plan, target, label, tol, guard=None):
    """Reach `target` in joint space; return the measured TCP residual."""
    if target is None:
        return None
    error, here = tcp_residual(plan["arm"], target)
    if error is not None and error <= tol:
        log("%s: already within %.3f m of the target (%.3f m)"
            % (label, tol, error))
        return error
    if _IK[0] <= 0 or _MOVE[0] <= 0:
        return error
    joint_step(plan, target, label, guard=guard)
    error, here = tcp_residual(plan["arm"], target)
    log("%s: tcp %s, residual %s m"
        % (label, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def advance_deeper(plan, target, label):
    """Command one depth step and report the MEASURED inward advance.

    go_to's early-exit tolerance is deliberately smaller than one depth step, so
    the step is actually commanded, and the result is the measured TCP advance
    along the inward normal: a commanded step that did not move the pads is not
    a deeper grip.
    """
    arm = plan["arm"]
    n_in = -np.asarray(plan["n"], dtype=float)
    before = tcp_now(arm)
    error = go_to(plan, target, label, DEPTH_TOL_M)
    after = tcp_now(arm)
    advance = None
    if before is not None and after is not None:
        advance = float((np.asarray(after["pos"], dtype=float)
                         - np.asarray(before["pos"], dtype=float)) @ n_in)
    log("%s: measured inward advance %s m (TCP residual %s m)"
        % (label, "n/a" if advance is None else "%+.4f" % advance,
           "n/a" if error is None else "%.3f" % error))
    return advance, error


def probe_seat(plan, budget=None):
    """Can the SEAT point be solved for this plan, at the current base pose?"""
    if plan is None or not motion_ok():
        return False
    if budget is not None:
        if budget[0] <= 0:
            return False
        budget[0] -= 1
    elif _IK[0] <= 0:
        return False
    solved = ik_solve(plan, plan["target"], "probe") is not None
    log("seat probe (arm %d, tilt %+.0f deg, seat %s): %s"
        % (int(plan["arm"]), float(plan["tilt_deg"]),
           np.round(plan["target"], 3), "solvable" if solved else "rejected"))
    return solved


def approach(base, anchor, probe=None, tag="nav"):
    """Turn the base onto the aim bearing, drive in, and creep until the seat solves."""
    calls = 0
    stagnant = 0
    reached = False
    while (not _HALT[0] and calls < NAV_MAX_CALLS
           and elapsed() <= T_NAV_END and not clock_out()):
        geo = planar_geometry(base, anchor)
        if geo is None:
            break
        aligned = (abs(float(geo["lateral"])) <= NAV_LATERAL_TOL_M
                   and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD)
        if (float(geo["forward"]) < 0.15
                and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD):
            log("%s: the aim sits %.3f m forward and %+.2f rad off the heading; "
                "no base move can improve that"
                % (tag, float(geo["forward"]), float(geo["bearing"])))
            break
        if aligned and float(geo["radius"]) <= TARGET_RADIAL_M + NAV_STOP_GAP_M:
            if probe is None:
                reached = True
                log("%s: aim at a %.3f m radius, lateral %+.3f m, bearing "
                    "%+.2f rad" % (tag, float(geo["radius"]),
                                   float(geo["lateral"]),
                                   float(geo["bearing"])))
                break
            if probe():
                reached = True
                log("%s: SEAT point reachable at a %.3f m radius, lateral "
                    "%+.3f m, bearing %+.2f rad after %d base call(s)"
                    % (tag, float(geo["radius"]), float(geo["lateral"]),
                       float(geo["bearing"]), calls))
                break
            if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                log("%s: at the closest allowed standoff (%.3f m) and the seat "
                    "point is still unsolvable" % (tag, float(geo["radius"])))
                break
            want = max(float(geo["radius"]) - NAV_REACH_STEP_M, NAV_MIN_RADIUS_M)
            log("%s: standoff reached but the seat point is unsolvable; creeping "
                "to a %.3f m radius" % (tag, want))
        else:
            want = max(TARGET_RADIAL_M, NAV_MIN_RADIUS_M)
        need = float(geo["radius"]) - want
        forward = 0.0
        # Never drive at an aim that is beside or behind the base: turn first.
        # A creep of a few millimetres is still worth a base call: the seat probe
        # is re-run from the new pose and the stale IK cache is cleared, which is
        # exactly what the fixed three-probe budget used to prevent.
        if need > NAV_FINE_GAP_M and float(geo["forward"]) >= 0.15:
            forward = float(np.clip(need, NAV_CREEP_MIN_M, NAV_FORWARD_MAX))
        dyaw = 0.0
        if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
            dyaw = float(np.clip(float(geo["bearing"]), -NAV_YAW_MAX, NAV_YAW_MAX))
        lateral = 0.0
        # A turn and a sideways step both cancel the same bearing error, so while
        # the heading is off only the turn is commanded.
        if (abs(dyaw) < 1e-9
                and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M):
            lateral = float(np.clip(float(geo["lateral"]),
                                    -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        if abs(forward) + abs(lateral) + abs(dyaw) < 1e-3:
            log("%s: no base correction is warranted from this geometry" % tag)
            break
        label = "%s-call%d" % (tag, calls + 1)
        result = call(label, "navigate_relative", forward_m=forward,
                      lateral_m=lateral, delta_yaw=dyaw)
        before = np.asarray(base["pos"], dtype=float)
        after = base_frame()
        calls += 1
        _RES["nav_calls"] = int(calls)
        if after is None:
            log("%s: no base reading after the move; stopping the approach"
                % label)
            break
        # a base move invalidates every joint target solved at the old pose, and
        # every rejection recorded there: reachability is a base-pose property
        _SOLVED.clear()
        _IKFAIL.clear()
        _STUCK.clear()
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = 0.0
        if base.get("yaw") is not None and after.get("yaw") is not None:
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
            "success=%s, base moved %.3f m, turned %.2f rad"
            % (label, forward, lateral, dyaw, ok, step, turned))
        if not ok:
            log("%s: the planner rejected that delta; working from this standoff"
                % label)
        base = after
        if step >= NAV_MIN_STEP_M or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            log("%s: the base did not advance (%d)" % (label, stagnant))
        if stagnant >= 2:
            log("%s: the base will not advance; working from this standoff" % tag)
            break
    _RES["reach_ok"] = bool(reached)
    return base


def seat(plan, tag):
    """Probe, open, pregrasp, seat behind the aim, close; verify by measurement.

    The read-only seat probe runs FIRST.  The failure class that the sampled
    traces leave open is a seat point that does not solve or does not execute;
    paying an open plus a pregrasp move before learning that only spends the
    grip window the drawer needs.
    """
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    if not probe_seat(plan):
        log("%s: the seat point does not solve at this base pose; no open, no "
            "approach" % tag)
        return None
    call(tag + "-open", "open_gripper", arm)
    pre_err = go_to(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
    if pre_err is None or pre_err > MAX_SEAT_TOL_M:
        log("%s: arm %d pregrasp not reached (%s m); no close"
            % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    seat_err = go_to(plan, target, tag + "-seat", SEAT_TOL_M)
    if seat_err is None or seat_err > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if seat_err is None
               else "%.3f m" % seat_err))
        return None
    def close_and_measure(depth_now):
        """Close, then read the MEASURED aperture; the command is not evidence."""
        stamp = "%dmm" % int(round(float(depth_now) * 1000.0))
        closed_now = call("%s-close-%s" % (tag, stamp), "close_gripper", arm)
        held_now = call("%s-held-%s" % (tag, stamp), "check_object_in_hand", arm)
        pads_now = fingers(arm)
        empty_now = bool(pads_now is not None
                         and float(np.max(pads_now)) <= EMPTY_GRIP_RAD)
        two_now = (pads_now is not None
                   and float(np.max(pads_now)) < OPEN_FINGER_RAD
                   and float(np.min(pads_now)) > EMPTY_GRIP_RAD)
        shallow_now = bool(two_now
                           and float(np.max(pads_now)) <= SHALLOW_GRIP_RAD)
        return {"closed": bool(closed_now), "held": bool(held_now),
                "pads": pads_now, "two_sided": bool(two_now),
                "empty": empty_now, "shallow": shallow_now}

    grip = close_and_measure(float(plan["depth"]))
    seat_err = float(seat_err)
    refine = 0
    # the seat depth is a MODEL value; the measured aperture is the evidence, so
    # a seat that closes on air is advanced deeper and closed again
    while (grip["empty"] and refine < DEPTH_TRIES and _DEEPEN[0] > 0
           and motion_ok() and elapsed() <= T_SEAT_END):
        n_out = np.asarray(plan["n"], dtype=float)
        deeper = np.asarray(plan["target"], dtype=float) - n_out * DEPTH_STEP_M
        log("%s: both pads measured on air %.3f m behind the face; advancing "
            "%.3f m deeper and closing again (%d refinement(s) left)"
            % (tag, float(plan["depth"]), DEPTH_STEP_M, _DEEPEN[0]))
        call("%s-reopen%d" % (tag, refine + 1), "open_gripper", arm)
        _DEEPEN[0] -= 1
        advance, deep_err = advance_deeper(plan, deeper,
                                           "%s-deep%d" % (tag, refine + 1))
        if advance is None or advance < 0.5 * DEPTH_STEP_M:
            log("%s: the pads did not measurably move deeper (advance %s m, "
                "residual %s m); the measured %.3f m seat stands and is not "
                "dragged closed"
                % (tag, "n/a" if advance is None else "%+.4f" % advance,
                   "n/a" if deep_err is None else "%.3f" % deep_err,
                   float(plan["depth"])))
            call("%s-reopen-final" % tag, "open_gripper", arm)
            break
        seat_err = float(deep_err) if deep_err is not None else float(seat_err)
        plan["target"] = deeper
        plan["depth"] = float(plan["depth"]) + DEPTH_STEP_M
        _RES["depth_refinements"] = int(_RES["depth_refinements"]) + 1
        grip = close_and_measure(float(plan["depth"]))
        refine += 1
    closed = grip["closed"]
    held = grip["held"]
    pads = grip["pads"]
    empty = grip["empty"]
    two_sided = grip["two_sided"]
    shallow = grip["shallow"]
    _RES["pads"] = None if pads is None else np.round(pads, 4).tolist()
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, shallow=%s, "
        "seat residual %.3f m, seat point %s, tilt %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, shallow, seat_err,
           np.round(np.asarray(plan["target"], dtype=float), 3),
           float(plan["tilt_deg"])))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty, "shallow": shallow,
            "seat_error": float(seat_err),
            "target": np.asarray(plan["target"], dtype=float)}


def same_surface(fresh, reference, span_frac=1.50, z_frac=0.60, angle_deg=35.0):
    """Is a fresh cloud still the same drawer front?  Its span grows as it slides."""
    if fresh is None:
        return False
    if reference is None:
        return True
    ref_span = max(float(reference["span_t"]), 1e-3)
    ref_height = max(float(reference["z_hi"] - reference["z_lo"]), 1e-3)
    d_span = abs(float(fresh["span_t"]) - ref_span) / ref_span
    d_z = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
              - 0.5 * (reference["z_hi"] + reference["z_lo"])) / ref_height
    angle = float(np.degrees(np.arccos(
        np.clip(float(fresh["n"] @ reference["n"]), -1.0, 1.0))))
    ok = d_span <= span_frac and d_z <= z_frac and angle <= angle_deg
    log("re-segmentation check: d_span %.0f%% d_z %.0f%% d_normal %.0f deg -> %s"
        % (100.0 * d_span, 100.0 * d_z, angle,
           "accept" if ok else "keep the pre-move model"))
    return ok


def measure_front(reference, prompt, bxy):
    """Drawer-front plane projection in the reference frame, or None."""
    got = pose_cloud(prompt, label="measure:%s" % prompt, min_pts=25,
                     max_span=1.60)
    if got is None:
        return None
    fresh = front_frame(got["pts"], bxy)
    if not same_surface(fresh, reference):
        return None
    return float(np.percentile(got["pts"] @ reference["n"], 90.0))


def pull(plan, reference, prompt, baseline, tag, bxy):
    """Drag in short joint-space segments along the normal; measured travel only."""
    step_len = FIRST_STEP_M
    stalled = 0
    advance_total = 0.0
    holding = False
    slack = False
    z_part = float(plan["aim"][2])
    for index in range(MAX_PULL_STEPS):
        if not motion_ok() or _MOVE[0] <= 1 or elapsed() > T_PULL_END:
            break
        travel_at_start = float(_RES["measured_m"])
        pads = fingers(plan["arm"])
        holding = bool(pads is not None and float(np.max(pads)) > EMPTY_GRIP_RAD)
        held = call("%s-held%d" % (tag, index + 1), "check_object_in_hand",
                    plan["arm"])
        here = tcp_now(plan["arm"])
        if here is None:
            break
        target = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
        target[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
        go_to(plan, target, "%s-pull%d" % (tag, index + 1), PULL_TOL_M,
              guard=PULL_JOINT_GUARD_RAD)
        after = tcp_now(plan["arm"])
        advance = 0.0
        if after is not None:
            advance = float((np.asarray(after["pos"], dtype=float)
                             - np.asarray(here["pos"], dtype=float)) @ plan["n"])
        advance_total = float(advance_total + advance)
        _RES["commanded_m"] = float(_RES["commanded_m"] + step_len)
        front_now = None
        if elapsed() < T_PULL_END and _MOVE[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        if front_now is not None and baseline is not None:
            travel = float(front_now - baseline)
            _RES["measurements"] = int(_RES["measurements"]) + 1
            if travel > float(_RES["measured_m"]):
                _RES["measured_m"] = travel
            log("%s-pull%d: advance %.3f m, held=%s, pads=%s, measured travel "
                "%.3f m (front %.3f, baseline %.3f)"
                % (tag, index + 1, advance, held,
                   None if pads is None else np.round(pads, 4),
                   float(_RES["measured_m"]), front_now, baseline))
        else:
            log("%s-pull%d: advance %.3f m, held=%s, pads=%s, no usable fresh "
                "front mask; the %.3f m command is NOT credited"
                % (tag, index + 1, advance, held,
                   None if pads is None else np.round(pads, 4), step_len))
        if float(_RES["measured_m"]) >= OPEN_TARGET_M:
            log("%s: measured travel %.3f m reached the open target"
                % (tag, float(_RES["measured_m"])))
            break
        # a one-sided shallow aperture plus a front plane that did not move is a
        # RETENTION failure, not a pull that needs more segments
        if (float(_RES["measured_m"]) - travel_at_start < MIN_ANY_GAIN_M
                and pads is not None
                and float(np.max(pads)) <= SHALLOW_GRIP_RAD):
            log("%s-pull%d: pads %s are shallow (one-sided) and the measured "
                "front did not move (%.3f -> %.3f m); abandoning this grip"
                % (tag, index + 1, np.round(pads, 4), travel_at_start,
                   float(_RES["measured_m"])))
            slack = True
            break
        if advance < 0.4 * step_len:
            stalled += 1
            step_len = RETRY_STEP_M
            if stalled >= 2:
                log("%s: the pads stopped following the segments" % tag)
                break
        else:
            stalled = 0
            if index >= 0:
                step_len = STEP_LEN_M
        if (not holding) and (not held) and advance_total < MIN_ANY_GAIN_M:
            log("%s: no reported contact, no pad pinch and no TCP advance; "
                "stop dragging" % tag)
            break
    return {"travel": float(_RES["measured_m"]), "advance": advance_total,
            "holding": holding, "slack": slack}


# -------------------------------------------------------------------- main
def observe():
    out = call("observe", "get_env_observation")
    if not isinstance(out, (tuple, list)) or len(out) < 2:
        return None, None
    try:
        rgb = np.asarray(out[0])
        depth = np.asarray(out[1])
    except Exception:  # noqa: BLE001
        return None, None
    if rgb.ndim != 3 or rgb.shape[2] < 3:
        return None, None
    log("observation: rgb %s depth %s" % (rgb.shape, depth.shape))
    return rgb[..., :3].copy(), depth.copy()


def relocalize(frame, bxy):
    """Re-measure the drawer front from the new standoff; keep a sane frame."""
    fresh = locate_panel(prompts=PANEL_PROMPTS, bxy=bxy)
    if fresh is None:
        log("drawer front not re-localized from the new standoff; keeping the "
            "first frame")
        return frame
    if frame is not None:
        # a sliver label at the new standoff must not redefine the drawer plane
        fresh_pts = int(fresh.get("n_points") or 0)
        fresh_span = float(fresh["span_t"])
        if fresh_pts < PANEL_MIN_PTS or fresh_span < PANEL_MIN_SPAN_M:
            log("re-localized panel has %d point(s) and a %.3f m tangential "
                "span; that is not the drawer front, keeping the first frame"
                % (fresh_pts, fresh_span))
            return frame
        angle = float(np.degrees(np.arccos(
            np.clip(float(fresh["n"] @ frame["n"]), -1.0, 1.0))))
        dz = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
                 - 0.5 * (frame["z_hi"] + frame["z_lo"]))
        if angle > 25.0 or dz > 0.20:
            log("re-localized front normal differs by %.0f deg / %.3f m in "
                "height; keeping the first frame" % (angle, dz))
            return frame
    log("drawer front re-localized from the new standoff: %r, distance %.3f m"
        % (fresh["prompt"], float(fresh["distance"])))
    return fresh


def seat_depth(protrusion):
    """Seat depth from the MEASURED protrusion plus an explicit straddle margin.

    A knob cloud is a thin visible patch, so half its protrusion lands the pads
    in front of the widest part of the handle: the sampled seats that closed on
    air (pads 2.5e-6..5.7e-3 rad) were seated 5..6 mm behind the front plane,
    while the successful ones pinched 0.008..0.030 rad.  The margin pushes the
    pads past the measured half depth, bounded by a floor and a ceiling.
    """
    return float(np.clip(0.5 * float(protrusion) + SEAT_MARGIN_M,
                         SEAT_DEPTH_MIN_M, SEAT_DEPTH_MAX_M))


def _run():
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        _RES["notes"].append("no observation")
        return

    base = base_frame()
    log("base world %s" % (None if base is None else np.round(base["pos"], 3)))
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        _RES["notes"].append("no drawer front")
        return
    prompt = frame["prompt"]

    knob = locate_knob(frame, rgb)
    depth = SEAT_DEPTH_MIN_M
    if knob is not None:
        aim = np.asarray(knob["aim"], dtype=float).reshape(3)
        depth = seat_depth(knob["protrusion"])
        _RES["handle_source"] = knob.get("source")
        log("knob aim %s (source %s, seat depth %.3f m, %s m base radius)"
            % (np.round(aim, 3), knob.get("source"), depth,
               "n/a" if horizontal_radius(base, aim) is None
               else "%.3f" % horizontal_radius(base, aim)))
    else:
        aim = face_point(frame)
        log("no knob localized in the initial view; the drawer front is the aim")
    if aim is None:
        log("no aim available; ending without motion")
        _RES["notes"].append("no aim")
        return

    arm = 0
    probe_plan = contact_plan(aim, frame["n"], frame["t"], arm, depth,
                              TILT_STRAIGHT, "handle", "aim")
    base = approach(base, aim, probe=lambda: probe_seat(probe_plan, _PROBE), tag="nav")
    _RES["radius_m"] = horizontal_radius(base, aim)
    log("approach done after %d base call(s); reach_ok=%s, aim at a %s m radius"
        % (int(_RES["nav_calls"]), _RES["reach_ok"],
           None if _RES["radius_m"] is None else "%.3f" % float(_RES["radius_m"])))

    rgb, _depth = observe()
    bxy = base_xyz()
    fresh = relocalize(frame, bxy)
    if fresh is not frame:
        frame = fresh
        prompt = frame["prompt"]
    knob = locate_knob(frame, rgb) if rgb is not None else None
    if knob is not None:
        measured = np.asarray(knob["aim"], dtype=float).reshape(3)
        delta = float(np.linalg.norm(measured - aim))
        n_pts = int(knob.get("n_points") or 0)
        if delta <= AIM_JUMP_ACCEPT_M:
            aim = 0.5 * (aim + measured)
            depth = seat_depth(knob["protrusion"])
            log("knob re-measured %s (%.3f m from the parked estimate); using "
                "the midpoint %s" % (np.round(measured, 3), delta,
                                     np.round(aim, 3)))
            _RES["handle_source"] = knob.get("source")
        elif delta > AIM_JUMP_HARD_M and n_pts < AIM_JUMP_MIN_PTS:
            log("knob re-measured %s but that is %.3f m from the parked estimate "
                "with only %d point(s); keeping the running estimate %s"
                % (np.round(measured, 3), delta, n_pts, np.round(aim, 3)))
        else:
            step = float(np.clip(delta, AIM_JUMP_ACCEPT_M, AIM_JUMP_HARD_M))
            aim = np.asarray(aim, dtype=float) + (measured - aim) * (step / delta)
            depth = seat_depth(knob["protrusion"])
            log("knob re-measured %s, %.3f m from the parked estimate with %d "
                "point(s); moving the aim by a bounded %.3f m step to %s"
                % (np.round(measured, 3), delta, n_pts, step, np.round(aim, 3)))
            _RES["handle_source"] = knob.get("source")
    else:
        log("knob not re-measured from the new standoff; keeping %s"
            % np.round(aim, 3))

    # variant ladder: straight left arm first, then bounded pitched / other-arm
    variants = list(RECOVER_VARIANTS)
    tilt = TILT_STRAIGHT
    recover_idx = 0
    for v_index, (want_arm, want_tilt) in enumerate(variants):
        if _IK[0] <= 2 or elapsed() > T_SEAT_END:
            log("probe budget spent; stopping the variant search")
            break
        candidate = contact_plan(aim, frame["n"], frame["t"], want_arm, depth,
                                 want_tilt, "handle", _RES["handle_source"] or "aim")
        if probe_seat(candidate):
            arm = want_arm
            tilt = want_tilt
            recover_idx = v_index
            log("reachable grip variant: arm %d, tilt %+.0f deg"
                % (arm, tilt))
            break
        log("grip variant arm %d tilt %+.0f deg: the seat point does not solve"
            % (want_arm, want_tilt))
    _RES["tilt_deg"] = float(tilt)

    baseline = measure_front(frame, prompt, bxy)
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    attempts = 0
    tries = 0
    # re-seat offsets from the MEASURED knob tangential span; the fixed
    # millimetre grid survives only as the fallback when no span was measured
    span_t = 0.0 if knob is None else float(knob.get("span_t") or 0.0)
    off_a = float(np.clip(0.5 * span_t, RESEAT_OFF_MIN_M, RESEAT_OFF_MAX_M))
    _RES["span_t"] = float(span_t)
    _RES["reseat_off_m"] = float(off_a)
    if span_t > 0.0:
        ladder = ((0.000, 0.000), (off_a, 0.000), (-off_a, 0.000),
                  (0.000, 0.006), (0.000, -0.006))
        log("re-seat ladder from the measured knob span %.3f m: tangential "
            "offsets %+.3f / %+.3f m" % (span_t, off_a, -off_a))
    else:
        ladder = GRIP_TRIES
        log("no knob span measured; the fixed re-seat grid is the fallback")
    for offset, extra_depth in ladder:
        if attempts >= MAX_ATTEMPTS or tries >= MAX_PLAN_TRIES:
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            log("seat window closed after %d plan(s)" % tries)
            break
        tries += 1
        plan = contact_plan(np.asarray(aim, dtype=float) + frame["t"] * float(offset),
                            frame["n"], frame["t"], arm,
                            max(0.003, float(depth) + float(extra_depth)),
                            tilt, "handle", _RES["handle_source"] or "aim")
        tag = "grip%d[%+0.3f/%+0.3f]" % (tries, float(offset), float(extra_depth))
        log("%s: arm %d, aim %s, %.3f m behind the measured face, tilt %+.0f "
            "deg, pregrasp %s"
            % (tag, int(arm), np.round(plan["aim"], 3), float(plan["depth"]),
               float(plan["tilt_deg"]), np.round(plan["pregrasp"], 3)))
        try:
            seated = seat(plan, tag)
        except Exception as exc:  # noqa: BLE001 - one grip must not end the run
            log("%s: seat raised %r" % (tag, exc))
            seated = None
        if seated is None:
            log("%s: plan rejected (%d of %d plan tries used)"
                % (tag, tries, MAX_PLAN_TRIES))
            # the seat did not EXECUTE here: change the approach ORIENTATION
            # (finally the arm) instead of sliding the aim along the tangent at
            # the orientation that just failed to execute
            if recover_idx < len(RECOVER_VARIANTS) - 1:
                recover_idx += 1
                arm, tilt = RECOVER_VARIANTS[recover_idx]
                _RES["orientation_retries"] = int(_RES["orientation_retries"]) + 1
                _RES["tilt_deg"] = float(tilt)
                log("%s: next try changes the approach orientation to arm %d, "
                    "tilt %+.0f deg" % (tag, int(arm), float(tilt)))
            continue
        # the aperture decides, not the close command's return value: a seat is
        # only given a drag budget when BOTH pads read above the empty threshold
        if seated["empty"] or not seated["two_sided"]:
            _RES["grips_rejected"] = int(_RES["grips_rejected"]) + 1
            log("%s: measured aperture %s is %s; no drag segment from this seat "
                "(%d of %d plan tries used)"
                % (tag, _RES["pads"],
                   "both pads on air" if seated["empty"] else "not two-sided",
                   tries, MAX_PLAN_TRIES))
            call(tag + "-reopen", "open_gripper", arm)
            continue
        attempts += 1
        _RES["attempts"] = int(attempts)
        if seated.get("shallow"):
            log("%s: aperture %s is two-sided but shallow (<= %.3f rad); the pull "
                "loop must show measured travel at the first segment"
                % (tag, _RES["pads"], SHALLOW_GRIP_RAD))
        outcome = pull(plan, frame, prompt, baseline, tag, bxy)
        if float(outcome["travel"]) >= OPEN_TARGET_M:
            break
        if float(outcome["advance"]) >= 0.050 and outcome["holding"]:
            log("%s: the pads still straddle the part after %.3f m of TCP "
                "travel; keeping this grip" % (tag, float(outcome["advance"])))
            break
        if (float(_RES["measured_m"]) < MIN_ANY_GAIN_M
                and not seated["empty"] and _DEEPEN[0] > 0
                and _MOVE[0] > 2 and motion_ok()):
            # the pads read as touching something but the front did not move: a
            # shallow/one-sided pinch is a DEPTH problem at this position, so the
            # depth is refined here and the grip is pulled once more
            here = tcp_now(arm)
            if here is not None:
                n_out = np.asarray(frame["n"], dtype=float)
                deeper = (np.asarray(here["pos"], dtype=float)
                          - n_out * DEPTH_STEP_M)
                call(tag + "-regrip-open", "open_gripper", arm)
                _DEEPEN[0] -= 1
                advance, deep_err = advance_deeper(plan, deeper,
                                                   tag + "-regrip")
                if advance is not None and advance >= 0.5 * DEPTH_STEP_M:
                    plan["target"] = deeper
                    call(tag + "-regrip-close", "close_gripper", arm)
                    pads_now = fingers(arm)
                    two_now = (pads_now is not None
                               and float(np.max(pads_now)) < OPEN_FINGER_RAD
                               and float(np.min(pads_now)) > EMPTY_GRIP_RAD)
                    _RES["pads"] = (None if pads_now is None
                                    else np.round(pads_now, 4).tolist())
                    _RES["regrips"] = int(_RES["regrips"]) + 1
                    log("%s: deeper re-grip at %s: pads %s, two_sided=%s"
                        % (tag, np.round(deeper, 3), _RES["pads"], two_now))
                    if two_now:
                        again = pull(plan, frame, prompt, baseline,
                                     tag + "-rg", bxy)
                        log("%s: deeper re-grip pull: advance %.3f m, measured "
                            "travel %.3f m"
                            % (tag, float(again["advance"]),
                               float(again["travel"])))
                else:
                    log("%s: the pads did not measurably get deeper (advance %s "
                        "m, residual %s m); the grip is released"
                        % (tag, "n/a" if advance is None
                           else "%+.4f" % advance,
                           "n/a" if deep_err is None else "%.3f" % deep_err))
                    call(tag + "-regrip-reopen", "open_gripper", arm)
        if float(_RES["measured_m"]) >= OPEN_TARGET_M:
            log("%s: measured travel %.3f m reached the open target after the "
                "deeper re-grip" % (tag, float(_RES["measured_m"])))
            break
        if outcome.get("slack"):
            _RES["slack"] = int(_RES["slack"]) + 1
            log("%s: shallow one-sided aperture with no measured travel; "
                "re-seating instead of dragging on" % tag)
        else:
            log("%s: the drawer front did not follow this grip (advance %.3f m, "
                "pads %s)" % (tag, float(outcome["advance"]),
                              _RES["pads"]))
        call(tag + "-reopen", "open_gripper", arm)

    _RES["opened_m"] = float(_RES["measured_m"])
    log("RESULT %s" % _RES)


def run_task(public, tools):
    """Entry point: public carries the authorized Lift2 operations."""
    reset(public)
    try:
        _run()
    except Exception:  # noqa: BLE001 - never let a policy error fail the episode
        log("policy raised:\n%s" % traceback.format_exc())
        _RES["notes"].append("exception")
    finally:
        _RES["seconds"] = round(elapsed(), 2)
        log("END %s" % _RES)
    return dict(_RES)

"""Lift2 program - pull open the drawer of the white bedside table (rev 4).

Pipeline (every number comes from public observations; nothing is seed specific):

  observe -> localize the drawer front frame (prompt ladder + geometry gates)
          -> localize the knob (text prompt -> Molmo point -> small mask)
          -> FACE AND CLOSE ON THE AIM: the base turns its own +X onto the aim
             bearing (not onto the panel normal) and drives in until the
             measured base->aim radius is small, then the standoff is walked
             closer one step at a time until a read-only solve_ik probe accepts
             the SEAT point itself
          -> re-localize the drawer front and the knob from the new standoff
          -> joint-space arm ladder: solve_ik on the pregrasp point, execute it
             with move_to_joint_positions, then the shallow seat point; tilted
             approaches and the other arm are bounded fallbacks
          -> close, read the finger widths, and only drag when the pads are not
             both on air
          -> drag in short joint-space segments along the drawer normal, keeping
             a running maximum of the drawer front's MEASURED travel
          -> best-effort report; commanded and measured travel are kept apart.

Revision 4 keeps that revision-3 pipeline and adds the two consumer decisions
that were impossible with the frozen API alone.  Both are optional and both
degrade to the revision-3 behaviour when disabled or when the tool rejects:

  * ``trial_w01_p02`` (reach-model base placement).  When the standoff is
    reached and the read-only solve_ik probe still rejects the SEAT point, the
    model is asked where the base should stand for that pinch pose; its ranked
    placements carry a predicted seat residual, a predicted joint4 and a
    separate chassis clearance.  One navigate_relative-shaped delta is executed
    only from a placement that reports reach_ok AND clearance_ok true (a
    clearance success with reach_ok false is exactly the recorded failure
    mode).  Otherwise the measured creep decides.  The model commands no motion
    and is never read as a grip or as a reached pose.

  * ``trial_w01_p01`` (pinch-pose refinement).  After a seat that the IK cannot
    solve, the measured TCP pose is compared with the requested seat pose and
    the returned residuals are data: a feasible verdict closes the pads where
    they actually are; an infeasible verdict buys one bounded base reposition
    instead of walking more tilt/arm variants at a standoff that cannot reach.

Revision 5 keeps that pipeline and closes the one decision earlier revisions
left open: a MEASURED post-docking seat shortfall is turned into a bounded
base step and RE-MEASURED before any pads close.  ``pool_tool_03`` compares
the measured TCP pose with the requested seat pose and returns signed world
residuals, the seat-depth offset, per-axis angular residuals, the joint4
delta and a seated / not_seated / indeterminate verdict with a named
unavailable reason.  Revision 5 reads the measured world delta, rotates it
into the measured base axes, clips each axis once to a per-call cap,
executes exactly that bounded base step, lets the arm re-solve the seat from
the new standoff and asks the same measurement again: the pads close only on
a measured seat.  A base heading command is deliberately NOT derived from the
angular residual, because rotating the base swings the TCP about the base
origin instead of carrying the pads toward the seat; a measured angular
residual that binds alone is reported and never "corrected" by a turn.  A
null measurement is unknown, never a zero residual, and the bounded wheel
creep of ``approach`` remains the fallback when no measurement is available.

Every tool call goes through ``call`` so a task termination (ToolContextExpired /
"motion is disabled after termination") latches HALT and no further command is
issued; the drag loop re-checks the clock and the latch between segments.

Revision 6-C (this program) keeps both A4 wiring changes so their interaction is
visible in one program: the heading-aware bounded correction of revision 6-A
(``trial_w04_p01``, one frame-corrected base step plus an optional joint4 target,
re-measured by the seat verifier) and the measured lift datum of revision 6-B
(``trial_w05_p01``, at most one absolute ``move_lift``, re-read before the seat
is re-probed).  Both are gated by their own published fields, both fall back to
the unchanged measured closure step and base creep, and neither is read as a
seat, as contact or as an opened drawer.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

# ------------------------------------------------------- candidate decisions
USE_P01 = True
USE_P02 = True
P01_ALIAS = "trial_w01_p01"
P02_ALIAS = "trial_w01_p02"
# the six published pinch limits, passed through unchanged
P01_LIMITS = {"position_m": 0.020, "orientation_rad": 0.20944,
              "roll_rad": 0.34907, "pitch_rad": 0.55851, "yaw_rad": 0.08727,
              "seat_depth_m": 0.020}
# a model placement outside these is not attempted (one bounded docking call)
P02_FORWARD_CAP_M = 0.35
P02_LATERAL_CAP_M = 0.32
P02_YAW_CAP_RAD = 0.40
MAX_REPOSITIONS = 1

T0 = time.time()
HALT = [False]
DEFAULT_RESULT = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
                  "attempts": 0, "measurements": 0, "handle_source": None,
                  "nav_calls": 0, "radius_m": None, "reach_ok": False,
                  "tilt_deg": None, "seat_status": None, "nav_model": None,
                  "placement_used": False, "seat_verify": None,
                  "closure_status": None, "closures": 0, "seat_source": None,
                  "notes": [], "closure_source": None, "plan_verdict": None,
                  "lift_datum": None, "lift_joint4": None}
RESULT = dict(DEFAULT_RESULT)

# --------------------------------------------------------------- public API
API = {}
TOOLS = [None]
PANEL_POINTS = [None]   # latest accepted drawer-front cloud (public segmentation)
_API_NAMES = ("get_env_observation", "get_object_pose",
              "get_current_joint_positions", "get_current_eef_pose",
              "get_robot_position", "solve_ik", "move_to_joint_positions",
              "navigate_relative", "open_gripper", "close_gripper",
              "check_object_in_hand", "point_prompt_molmo",
              "segment_sam3_point_prompt", "move_lift")


def api(name):
    fn = API.get(name)
    if fn is None:
        raise RuntimeError("public API is unavailable: %s" % name)
    return fn


def get_env_observation(*args, **kwargs):
    return api("get_env_observation")(*args, **kwargs)


def get_object_pose(*args, **kwargs):
    return api("get_object_pose")(*args, **kwargs)


def get_current_joint_positions(*args, **kwargs):
    return api("get_current_joint_positions")(*args, **kwargs)


def get_current_eef_pose(*args, **kwargs):
    return api("get_current_eef_pose")(*args, **kwargs)


def get_robot_position(*args, **kwargs):
    return api("get_robot_position")(*args, **kwargs)


def solve_ik(*args, **kwargs):
    return api("solve_ik")(*args, **kwargs)


def move_to_joint_positions(*args, **kwargs):
    return api("move_to_joint_positions")(*args, **kwargs)


def navigate_relative(*args, **kwargs):
    return api("navigate_relative")(*args, **kwargs)


def open_gripper(*args, **kwargs):
    return api("open_gripper")(*args, **kwargs)


def close_gripper(*args, **kwargs):
    return api("close_gripper")(*args, **kwargs)


def check_object_in_hand(*args, **kwargs):
    return api("check_object_in_hand")(*args, **kwargs)


def point_prompt_molmo(*args, **kwargs):
    return api("point_prompt_molmo")(*args, **kwargs)


def segment_sam3_point_prompt(*args, **kwargs):
    return api("segment_sam3_point_prompt")(*args, **kwargs)


def lift_to(target, label):
    """One absolute move_lift on the shared joint4 platform; reported, not assumed.

    ``move_lift`` is resolved through the bound public API only.  A missing
    method or a raised error leaves the lift where it is and never fabricates a
    reached height; the caller re-reads joint4 before trusting any target.
    """
    fn = API.get("move_lift")
    if fn is None:
        log("%s: move_lift is not available; the lift target is not executed"
            % label)
        return None
    try:
        ok = fn(float(target))
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
        log("%s: move_lift raised %r" % (label, text))
        return None
    log("%s: move_lift(%.3f m) -> %s (a commanded target, not a reached height)"
        % (label, float(target), ok))
    # a lift change invalidates every joint target solved at the old lift
    SOLVED.clear()
    return ok

# ------------------------------------------------------------------ budgets
T_NAV_END = 95.0           # do not start a base move after this
T_SEAT_END = 165.0         # do not start a new grip after this
T_PULL_END = 205.0         # stop commanding drag segments after this
T_HARD_END = 232.0         # absolute stop for any new command
IK_BUDGET = [13]           # solve_ik queries per episode (~4-13 s each)
MOVE_BUDGET = [26]         # joint-space executions per episode

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
KNOB_SEATS = ((0.000, 0.006), (0.018, 0.006), (-0.018, 0.006),
              (0.000, 0.016), (0.018, 0.016), (-0.018, 0.016))
FACE_SEAT_DEPTHS_M = (0.004,)
TARGET_RADIAL_M = 0.62     # base->aim planar radius to work from
NAV_MIN_RADIUS_M = 0.52    # never drive closer than this to the aim
NAV_REACH_STEP_M = 0.07    # creep this much closer when the seat is unreachable
NAV_STOP_GAP_M = 0.03      # this close to the wanted radius counts as arrived
NAV_LATERAL_TOL_M = 0.07   # aim this close to the base centreline
NAV_FORWARD_MIN = 0.05     # smallest forward step worth one call
NAV_FORWARD_MAX = 0.28     # largest forward step in one call
NAV_LATERAL_MAX = 0.24     # largest lateral correction in one call
NAV_YAW_MAX = 0.30         # largest heading correction in one call (rad)
NAV_YAW_DONE_RAD = 0.12    # heading error that still needs a turn
NAV_MIN_STEP_M = 0.020     # a call that moves less than this is stagnant
NAV_MAX_CALLS = 4          # bounded base adjustments in the approach
TILT_DEGS = (20.0, -20.0, 32.0, -32.0)   # fallback approach pitches
PREGRASP_TOL_M = 0.035     # pregrasp counts as reached within this TCP error
SEAT_TOL_M = 0.030         # seat counts as reached within this TCP error
MAX_SEAT_TOL_M = 0.050     # beyond this the pads are not at the seat point
PULL_TOL_M = 0.020         # one drag segment counts as reached within this

# ------------------------------------------------------------------- the pull
MAX_ATTEMPTS = 2           # seats actually given a grip
MAX_PLAN_TRIES = 4         # seat plans tried at all (a failed plan must not eat the pull)
STEP_LEN_M = 0.040         # drag segment
FIRST_STEP_M = 0.030       # shorter first segment: test the grip before pulling
RETRY_STEP_M = 0.025       # shorter segment after a lagging step
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015          # cap on one commanded height correction
PULL_JOINT_GUARD_RAD = 0.60  # reject a drag solution that jumps branch
OPEN_TARGET_M = 0.135      # measured drawer-front travel that counts as open
MIN_ANY_GAIN_M = 0.005     # this seat was right: the part followed
EMPTY_GRIP_RAD = 0.004     # both pads met on air
OPEN_FINGER_RAD = 0.040    # a pad still at (or near) its open stop
MAX_NAV_REPOSITIONS = MAX_REPOSITIONS

# ---------------------- measured seat verification + closure (revision 5)
# The frozen public API alone cannot turn a measured post-docking seat shortfall
# into a corrective base step, so earlier revisions measured the miss (the
# sampled not_seated calls sit 0.0707-0.0807 m short along the approach) and then
# dropped it.  ``pool_tool_03`` makes that miss a number the consumer can act on;
# the wiring below spends it on at most CLOSE_MAX_STEPS bounded base steps per
# seat plan and re-measures after every one of them.
USE_VERIFY = True             # consult the measured seat verifier
STRICT_VERDICT = True     # verify even a seat the joint path already reached
VERIFY_ALIAS = "pool_tool_03"
# pool_tool_03's own four limits, passed through unchanged
VERIFY_LIMITS = {"position_m": 0.020, "seat_depth_m": 0.020,
                 "orientation_rad": 0.08727, "joint4_range_m": [0.0, 0.46]}
# one measured-residual base step: at most these, one clip per axis
CLOSE_FORWARD_MAX_M = 0.1   # a correction, not a docking call
CLOSE_LATERAL_MAX_M = 0.060
CLOSE_MIN_RADIUS_M = 0.45     # never drive the base closer than this to the aim
CLOSE_MIN_STEP_M = 0.010      # a smaller shortfall needs no base motion
CLOSE_MAX_STEPS = 1     # steps per seat plan
MAX_CLOSURES = 2     # steps per episode
CLOSE_DEADLINE_S = T_NAV_END + 45.0
CLOSURES = [0]

# ------------------- heading-aware bounded correction (trial_w04_p01)
# The measured not_seated verdicts sit 0.13-0.26 rad outside the 0.08727 rad yaw
# gate while the position norm closes to ~0.02 m, and the hand-rolled closure
# step below is position-only (it derives no heading component).  This candidate
# plans ONE bounded, frame-corrected base step from the same measured pair - the
# step carries a clamped heading term and the forward/lateral demand the frozen
# arm then needs - plus an optional absolute joint4 target.  It commands no
# motion: the consumer issues the step and re-measures with the seat verifier.
USE_W04 = True
W04_ALIAS = "trial_w04_p01"
W04_LIMITS = {"position_m": 0.020, "seat_depth_m": 0.020,
              "roll_rad": 0.34907, "pitch_rad": 0.55851,
              "yaw_rad": 0.08727, "joint4_range_m": [0.0, 0.46]}
# the declared per-call bounds of the one step this consumer will execute
W04_CAPS = {"forward_m": 0.10, "lateral_m": 0.10, "delta_yaw_rad": 0.26}
W04_MIN_STANDOFF_M = 0.05     # chassis-to-surface floor passed to the planner
W04_LIFT_MIN_M = 0.010        # smaller lift demands are not worth a call

W05_MAX = 1                  # at most one lift target per episode

# ------------------------ measured lift datum (trial_w05_p01)
# The frozen reach model carries a fixed TCP-height datum, so its predicted
# joint4 is unusable; this candidate derives the datum from the CURRENT measured
# triple (tcp_z, base_z, joint4) and returns the absolute joint4 that brings the
# requested seat height into the measured lift travel.  It never moves anything:
# the consumer issues at most one move_lift, only when the datum says the demand
# is in range and names no binding constraint, then re-reads joint4.
USE_W05 = True
W05_ALIAS = "trial_w05_p01"
W05_RANGE_M = [0.0, 0.46]
W05_MIN_DEMAND_M = 0.015      # smaller lift changes are not worth one call
W05_DEADLINE_S = T_NAV_END + 30.0
W05_BUDGET = [1]              # at most one lift target per episode

PANEL_PROMPTS = ("drawer", "nightstand drawer", "white drawer",
                 "white bedside table", "bedside table", "nightstand", "table")
HANDLE_PROMPTS = ("drawer knob", "drawer handle", "white drawer knob",
                  "drawer pull", "knob", "handle")
MOLMO_PROMPTS = ("the drawer knob of the white bedside table",
                 "the small handle on the front of the white drawer",
                 "the knob on the drawer")
# ------------------------------------------------------------------ plumbing
def log(message):
    print("[%7.2f] %s" % (time.time() - T0, message), flush=True)


def elapsed():
    return time.time() - T0


def call(label, fn, *args, **kwargs):
    """Invoke one project tool; a tool error becomes evidence, never a crash."""
    if HALT[0]:
        log("%s skipped: episode already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - tool errors are evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: episode already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text))
        return None


def vec(value, size=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if size is not None and out.size != size:
        return None
    return out


# ------------------------------------------------------------- robot frames
def base_frame():
    out = call("robot_position", get_robot_position)
    if not out or len(out) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    try:
        rotation = Rot.from_quat(quat).as_matrix()
    except Exception:
        return None
    yaw_vec = vec(out[2])
    yaw = None if yaw_vec is None or yaw_vec.size < 1 else float(yaw_vec[0])
    return {"pos": pos, "rotation": rotation, "yaw": yaw}


def as_point3(value, fill_z=0.0):
    """Coerce a 2- or 3-vector into ONE finite 3-vector.

    The initial program passed ``base["pos"][:2]`` into helpers that dotted it
    with a 3-component plane normal, which raised ValueError before any motion.
    Every frame helper now receives the same 3-vector shape.
    """
    out = vec(value)
    if out is None:
        return None
    if out.size >= 3:
        return np.array([out[0], out[1], out[2]], dtype=float)
    if out.size == 2:
        return np.array([out[0], out[1], float(fill_z)], dtype=float)
    return None


def base_xyz():
    """World base position as a 3-vector: the shape every helper is given."""
    frame = base_frame()
    return None if frame is None else as_point3(frame["pos"])


def tcp_now(arm):
    out = call("eef:arm%d" % arm, get_current_eef_pose, arm)
    if not out or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def fingers(arm):
    out = call("joints", get_current_joint_positions)
    if out is None:
        return None
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    idx = (16, 17) if arm == 0 else (18, 19)
    return np.array([float(joints[idx[0]]), float(joints[idx[1]])], dtype=float)


# --------------------------------------------------------------- perception
def cloud_of(result, label, min_pts=4, max_span=None):
    if not result or len(result) < 5 or result[0] is None:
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
    if max_span is not None and span > max_span:
        log("%s: span %.3f m above the %.2f m gate" % (label, span, max_span))
        return None
    pos = vec(result[0], 3)
    if pos is None:
        pos = np.median(pts, axis=0)
    return {"pts": pts, "pos": pos, "span": span}


def pose_cloud(prompt, label=None, min_pts=4, max_span=None):
    tag = label or prompt
    out = call("pose:%s" % tag, get_object_pose, prompt, True)
    return cloud_of(out, tag, min_pts=min_pts, max_span=max_span)


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, get_object_pose, label, True, None, mask)
    return cloud_of(out, label, min_pts=min_pts, max_span=max_span)


def front_frame(points, bxy):
    """Front-face frame (n outward toward the robot, t tangential) and extents."""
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
        band = pts[projection >= float(np.percentile(projection, 80.0))]
        if len(band) >= 15:
            try:
                _u, _s, vt = np.linalg.svd(band - band.mean(axis=0))
                normal = np.asarray(vt[2], dtype=float).reshape(3)
                if float(normal @ n_out) < 0.0:
                    normal = -normal
                # only accept a near-vertical front plane close to the base ray
                if abs(float(normal[2])) < 0.45 and float(normal @ n_out) > 0.80:
                    normal[2] = 0.0
                    normal = normal / max(float(np.linalg.norm(normal)), 1e-9)
                    n_out = normal
            except Exception:
                pass
    t_axis = np.cross(np.array([0.0, 0.0, 1.0]), n_out)
    t_axis = t_axis / max(float(np.linalg.norm(t_axis)), 1e-9)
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
            # outward normal points from the part toward the base, so the base
            # sits at projection base_pt @ n > front_proj: distance is that gap.
            distance = float(float(base_pt @ frame["n"]) - frame["front_proj"])
        except Exception as exc:  # noqa: BLE001 - one bad cloud must not end the run
            log("panel %r: frame geometry failed (%r)" % (prompt, exc))
            continue
        if not (0.15 <= distance <= 2.60):
            log("panel %r rejected: base distance %.2f m" % (prompt, distance))
            continue
        PANEL_POINTS[0] = got["pts"]
        frame["prompt"] = prompt
        frame["distance"] = distance
        frame["n_points"] = len(got["pts"])
        log("panel %r: %d pts, base distance %.3f m, front z %.3f..%.3f, "
            "tangential span %.3f m"
            % (prompt, len(got["pts"]), distance, frame["z_lo"],
               frame["z_hi"], frame["span_t"]))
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
        log("handle candidate outside the drawer band: tang %+0.3f z %.3f" % (tang, z))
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
    if not (-0.040 <= protrusion <= 0.080):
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
    return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z,
            "protrusion": protrusion}


def molmo_point(rgb, text):
    out = call("molmo:%s" % text, point_prompt_molmo, rgb, text)
    if not isinstance(out, dict):
        return None
    height, width = rgb.shape[:2]
    for value in out.values():
        if value is None:
            continue
        try:
            u, v = value[0], value[1]
        except Exception:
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
    out = call("sam3-point:%s" % (point,), segment_sam3_point_prompt, rgb, point)
    if not out:
        return []
    ranked = sorted(out, key=lambda item: float(item.get("score", 0.0)), reverse=True)
    masks = []
    for item in ranked[:3]:
        mask = item.get("mask")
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


def locate_handle(frame, rgb):
    """Knob/handle aim in the panel frame: prompts, then Molmo + mask fallback."""
    if frame is None:
        return None
    try:
        return handle_ladder(frame, rgb)
    except Exception as exc:  # noqa: BLE001 - perception errors are evidence
        log("handle ladder failed (%r); using the drawer front face" % (exc,))
        return None


def handle_ladder(frame, rgb):
    # 1) text prompts (a knob-sized region; a panel-sized mask fails the span gate)
    for prompt in HANDLE_PROMPTS:
        got = pose_cloud(prompt, min_pts=4, max_span=0.12)
        if got is None:
            continue
        if not inside_panel(frame, got["pts"]):
            continue
        found = measured_face(frame, got["pts"], "handle[%s]" % prompt)
        if found is not None:
            found["source"] = prompt
            return found
    # 2) Molmo point -> small box mask (a few-pixel target), same frame
    if rgb is not None:
        for text in MOLMO_PROMPTS:
            point = molmo_point(rgb, text)
            if point is None:
                continue
            log("molmo %r -> pixel %s" % (text, (point,)))
            for radius in (2, 1, 3):
                mask = box_mask(rgb.shape[:2], point[0], point[1], radius)
                got = masked_cloud(mask, "handle-box%d" % radius, min_pts=4)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"], "handle[box%d@molmo]" % radius)
                if found is not None:
                    found["source"] = "molmo-box%d" % radius
                    return found
            # 3) SAM3 point prompt at the same pixel (only knob-sized masks)
            for score, mask in point_masks(rgb, point):
                if int(mask.sum()) > 400:
                    continue
                got = masked_cloud(mask, "handle-pt", min_pts=4)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"], "handle[pt@molmo]")
                if found is not None:
                    found["source"] = "molmo-point-mask"
                    return found
    return None
# ------------------------------------------------------------------ motion
SOLVED = {}     # absolute joint targets already solved for the CURRENT base pose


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


def preferred_arm(base, aim):
    """The LEFT arm always gets the first attempt.

    Round-2 evidence: the left arm solved the pregrasp on 8/12 seeds (TCP
    residual 0.006-0.019 m); the right arm failed 12/12 with a 19-35 deg
    orientation error, including the aims that sat on its own side.  Choosing by
    side (what round 2 did) therefore burned the first, time-expensive attempt on
    an arm that has never solved this drawer.  The right arm survives only as the
    bounded fallback in ``run``.
    """
    return 0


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
    """Base-local forward/lateral offset, planar radius and bearing to `anchor`.

    ``bearing`` is the angle of the aim in the base frame: the turn that puts the
    aim on the base +X axis.  It is measured from the aim itself, so it cannot be
    flipped by the sign of a segmented surface normal - which is exactly how
    round 2 drove the base 0.24-0.30 m off the drawer on every seed.
    """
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


def radial_geometry(base, anchor, n_out=None):
    return planar_geometry(base, anchor)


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
    return (not HALT[0]) and (not clock_out())


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
    """Pinch plan: seat `depth` behind the aim, pregrasp PREGRASP_GAP_M in front.

    A tilt rotates the approach away from the drawer normal (positive = the wrist
    comes from above), which is the bounded fallback for a seat point that the
    straight-on wrist cannot reach.
    """
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    point_dir = (-n_out * float(np.cos(tilt))
                 + np.array([0.0, 0.0, np.sin(tilt)]))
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
    return float(np.linalg.norm(here["pos"]
                                - np.asarray(target, dtype=float).reshape(3))), here


def arm_joints(arm):
    out = call("joints", get_current_joint_positions)
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    lo = 4 if int(arm) == 0 else 10
    return np.array([float(joints[lo + i]) for i in range(6)], dtype=float)


def ik_key(plan, target):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), float(point[0]), float(point[1]), float(point[2]),
            float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def ik_solve(plan, target, label):
    """Read-only solve_ik with a cache, so a reach probe is reused by the move."""
    key = ik_key(plan, target)
    if key in SOLVED:
        log("%s: reusing the IK solution from the reach probe" % label)
        return SOLVED[key]
    if IK_BUDGET[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    IK_BUDGET[0] -= 1
    joints = call(label + "-ik", solve_ik,
                  np.asarray(target, dtype=float).reshape(3), plan["q_wxyz"],
                  plan["arm"], include_lift=True)
    out = vec(joints, 20)
    if out is None:
        return None
    SOLVED[key] = out
    return out


def joint_step(plan, target, label, guard=None):
    """solve_ik on `target` + move_to_joint_positions: the working primitive.

    ``guard`` rejects an IK solution whose arm joints differ from the current
    ones by more than that many radians (a branch jump would yank a grasped
    drawer sideways).
    """
    if not motion_ok():
        return False
    if MOVE_BUDGET[0] <= 0:
        log("%s: no joint-move budget left" % label)
        return False
    before = arm_joints(plan["arm"]) if guard is not None else None
    target_joints = ik_solve(plan, target, label)
    if target_joints is None:
        return False
    if guard is not None and before is not None:
        lo = 4 if plan["arm"] == 0 else 10
        delta = float(np.max(np.abs(target_joints[lo:lo + 6] - before)))
        if delta > float(guard):
            log("%s: IK solution jumps the arm by %.2f rad; rejected"
                % (label, delta))
            return False
    log("%s: IK ok (arm %d, joint4 %.3f m, tilt %+.0f deg)"
        % (label, plan["arm"], float(target_joints[3]), plan["tilt_deg"]))
    MOVE_BUDGET[0] -= 1
    moved = bool(call(label + "-move", move_to_joint_positions,
                      target_joints, 40, 10))
    log("%s: joint move=%s" % (label, moved))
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
    if IK_BUDGET[0] <= 0 or MOVE_BUDGET[0] <= 0:
        return error
    joint_step(plan, target, label, guard=guard)
    error, here = tcp_residual(plan["arm"], target)
    log("%s: tcp %s, residual %s m"
        % (label, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def probe_plan(plan):
    """Can the SEAT point be solved for this plan, at the current base pose?"""
    if plan is None or not motion_ok():
        return False
    return ik_solve(plan, plan["target"], "probe") is not None


def nav_step(base, cmd, label):
    """One bounded navigate_relative call; returns (new_base, step_m, turn_rad, ok)."""
    forward = float(cmd["forward"])
    lateral = float(cmd["lateral"])
    yaw = float(cmd["yaw"])
    result = call(label, navigate_relative, forward_m=forward,
                  lateral_m=lateral, delta_yaw=yaw)
    before = None if base is None else np.asarray(base["pos"], dtype=float)
    after = base_frame()
    # a base move invalidates every joint target solved at the old pose
    SOLVED.clear()
    step = 0.0
    if after is not None and before is not None:
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
    turned = 0.0
    if (after is not None and base is not None
            and base.get("yaw") is not None and after.get("yaw") is not None):
        turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
    ok = bool(isinstance(result, dict) and result.get("success"))
    # one choke point for every base command, so the count is never lost
    RESULT["nav_calls"] = int(RESULT["nav_calls"]) + 1
    log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
        "success=%s, base moved %.3f m, turned %.2f rad"
        % (label, forward, lateral, yaw, ok, step, turned))
    return after, step, turned, ok


def cloud_input(points, limit=2048):
    """World points as schema-valid triples, decimated to the declared limit."""
    try:
        pts = np.asarray(points, dtype=float).reshape(-1, 3)
    except Exception:
        return []
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 1:
        return []
    stride = int(np.ceil(len(pts) / float(limit)))
    return [[float(p[0]), float(p[1]), float(p[2])] for p in pts[::stride][:limit]]


def consume_placement(value, tag):
    """Read the reach model output by its schema fields; None when unusable."""
    if not isinstance(value, dict):
        log("%s: reach model returned %r" % (tag, type(value).__name__))
        return None
    verdict = value.get("verdict")
    RESULT["nav_model"] = verdict
    placements = value.get("placements")
    if not isinstance(placements, list):
        placements = []
    log("%s: reach model verdict %s (%d placement(s))" % (tag, verdict,
                                                          len(placements)))
    if verdict != "placement_found":
        return None
    for rank, item in enumerate(placements):
        if not isinstance(item, dict):
            continue
        # a clearance success with a reach failure must not be attempted
        if item.get("feasible") is not True:
            continue
        if item.get("reach_ok") is not True:
            log("%s: placement %d skipped: reach_ok is not true (clearance_ok "
                "%s)" % (tag, rank, item.get("clearance_ok")))
            continue
        if item.get("clearance_ok") is not True:
            log("%s: placement %d skipped: clearance_ok is %s"
                % (tag, rank, item.get("clearance_ok")))
            continue
        try:
            forward = float(item.get("forward_m"))
            lateral = float(item.get("lateral_m"))
            yaw = float(item.get("yaw_rad"))
        except Exception:
            continue
        if not np.all(np.isfinite([forward, lateral, yaw])):
            continue
        if (abs(forward) > P02_FORWARD_CAP_M or abs(lateral) > P02_LATERAL_CAP_M
                or abs(yaw) > P02_YAW_CAP_RAD):
            log("%s: placement %d (%.3f, %.3f, %.3f) is outside the one-call "
                "docking caps" % (tag, rank, forward, lateral, yaw))
            continue
        if abs(forward) + abs(lateral) + abs(yaw) < 1e-3:
            continue
        log("%s: placement %d forward=%+.3f lateral=%+.3f yaw=%+.3f, "
            "predicted seat residual %s m / %s rad, joint4 %s m (%s), "
            "clearance %s m (ok=%s), score %s"
            % (tag, rank, forward, lateral, yaw,
               item.get("seat_position_residual_m"),
               item.get("seat_orientation_residual_rad"),
               item.get("joint4_m"), item.get("joint4_in_range"),
               item.get("clearance_m"), item.get("clearance_ok"),
               item.get("score_m")))
        return {"forward": forward, "lateral": lateral, "yaw": yaw,
                "score": item.get("score_m"),
                "residual_m": item.get("seat_position_residual_m")}
    return None


def reach_placement(base, target, quat_wxyz, arm, tag="nav-model"):
    """Ask the reach model for one docking delta and execute it inside its scope.

    Returns ``{"base": <new base frame>, "forward", "lateral", "yaw"}`` when the
    model named a placement that was attempted, or ``None`` when the tool could
    not decide (or rejected) and the measured creep must stay in charge.
    """
    tools = TOOLS[0]
    if not USE_P02 or tools is None or base is None:
        return None
    if HALT[0] or not motion_ok() or base.get("yaw") is None:
        return None
    target = np.asarray(target, dtype=float).reshape(3)
    quat = np.asarray(quat_wxyz, dtype=float).reshape(4)
    if not (np.all(np.isfinite(target)) and np.all(np.isfinite(quat))):
        return None
    inputs = {"arm": int(arm),
              "base": {"x_m": float(base["pos"][0]),
                       "y_m": float(base["pos"][1]),
                       "z_m": float(base["pos"][2]),
                       "yaw_rad": float(base["yaw"])},
              "tcp_target": {"position_m": [float(v) for v in target],
                             "quaternion_wxyz": [float(v) for v in quat]},
              "furniture_points_m": cloud_input(PANEL_POINTS[0])}
    moved = None
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = scope.call(P02_ALIAS, inputs=inputs)
            chosen = consume_placement(value, tag)
            if chosen is not None:
                # the decision and the one docking call it justifies share this
                # effect scope: nothing is attempted after the scope closes
                RESULT["placement_used"] = True
                after, step, turned, _ok = nav_step(base, chosen, tag + "-call")
                if after is None:
                    log("%s: no base reading after the model docking call" % tag)
                elif step < NAV_MIN_STEP_M and turned < 0.04:
                    log("%s: the base did not advance on the model placement; "
                        "keeping this standoff" % tag)
                else:
                    moved = {"base": after, "forward": chosen["forward"],
                             "lateral": chosen["lateral"], "yaw": chosen["yaw"]}
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log("%s: reach model call failed (%r); falling back to the measured "
            "creep" % (tag, exc))
        return None
    return moved


def reposition(plan, tag, label="reposition"):
    """One bounded base move toward the aim after the seat proved unreachable."""
    base = base_frame()
    if base is None:
        log("%s: no base reading; cannot reposition" % tag)
        return None
    geo = planar_geometry(base, plan["aim"])
    if geo is None:
        return None
    step = min(NAV_REACH_STEP_M,
               max(float(geo["radius"]) - NAV_MIN_RADIUS_M, 0.0))
    yaw = 0.0
    if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
        yaw = float(np.clip(float(geo["bearing"]), -NAV_YAW_MAX, NAV_YAW_MAX))
        step = 0.0
    if step < NAV_FORWARD_MIN and abs(yaw) < 1e-3:
        log("%s: already at the closest allowed standoff (%.3f m); no "
            "reposition" % (tag, float(geo["radius"])))
        return None
    cmd = {"forward": float(step), "lateral": 0.0, "yaw": float(yaw)}
    after, moved, turned, ok = nav_step(base, cmd, "%s-%s" % (tag, label))
    if after is None:
        return None
    if moved < NAV_MIN_STEP_M and turned < 0.04:
        log("%s: the base did not advance; keeping this standoff" % tag)
        return None
    return after


def approach(base, anchor, probe=None, tag="nav", placement=None):
    """Turn the base onto the aim bearing and drive in until the seat is solvable.

    Revision 3 loop: turn +X onto the measured aim bearing, drive the planar
    radius down to TARGET_RADIAL_M, then creep closer while the read-only IK
    probe rejects the seat point.  The one addition is bounded: when the standoff
    is reached and the seat still does not solve, the reach model may name one
    docking delta scored by predicted seat residual; it is used only when it
    reports reach_ok and clearance_ok, otherwise the measured creep decides.
    """
    calls = 0
    stagnant = 0
    reached = False
    used_placement = False
    while (not HALT[0] and calls < NAV_MAX_CALLS
           and elapsed() <= T_NAV_END and not clock_out()):
        geo = planar_geometry(base, anchor)
        if geo is None:
            break
        aligned = (abs(float(geo["lateral"])) <= NAV_LATERAL_TOL_M
                   and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD)
        if (geo["forward"] < 0.15
                and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD):
            log("%s: the aim sits %.3f m forward and %+.2f rad off the heading; "
                "no base move can improve that" % (tag, geo["forward"],
                                                   geo["bearing"]))
            break
        if aligned and float(geo["radius"]) <= TARGET_RADIAL_M + NAV_STOP_GAP_M:
            if probe is None:
                reached = True
                log("%s: aim at a %.3f m radius, lateral %+.3f m, bearing "
                    "%+.2f rad" % (tag, geo["radius"], geo["lateral"],
                                   geo["bearing"]))
                break
            if probe():
                reached = True
                log("%s: SEAT point reachable at a %.3f m radius, lateral "
                    "%+.3f m, bearing %+.2f rad after %d base call(s)"
                    % (tag, geo["radius"], geo["lateral"], geo["bearing"], calls))
                break
            if placement is not None and not used_placement:
                # one bounded docking call from the reach model, executed inside
                # the tool's own effect scope; it reports the new base frame
                used_placement = True
                docked = placement(base)
                if docked is not None:
                    calls += 1
                    base = docked["base"]
                    stagnant = 0
                    log("%s: docked on the reach model placement #%d "
                        "(forward %+.3f, lateral %+.3f, yaw %+.3f)"
                        % (tag, calls, docked["forward"], docked["lateral"],
                           docked["yaw"]))
                    continue
                log("%s: the reach model gave no placement to dock on; the "
                    "measured creep decides" % tag)
            if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                log("%s: at the closest allowed standoff (%.3f m) and the "
                    "seat point is still unsolvable" % (tag, geo["radius"]))
                break
            want = max(float(geo["radius"]) - NAV_REACH_STEP_M,
                       NAV_MIN_RADIUS_M)
            log("%s: standoff reached but the seat point is unsolvable; "
                "creeping to a %.3f m radius" % (tag, want))
        else:
            want = max(TARGET_RADIAL_M, NAV_MIN_RADIUS_M)
        need = float(geo["radius"]) - want
        forward = 0.0
        # never drive at an aim that is beside or behind the base: turn first
        if need > NAV_STOP_GAP_M and float(geo["forward"]) >= 0.15:
            forward = float(np.clip(need, NAV_FORWARD_MIN, NAV_FORWARD_MAX))
        dyaw = 0.0
        if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
            dyaw = float(np.clip(float(geo["bearing"]),
                                 -NAV_YAW_MAX, NAV_YAW_MAX))
        lateral = 0.0
        # A turn and a sideways step both cancel the same bearing error, so
        # doing them in one call overshoots to the other side and the next
        # call cancels the first (round-2 traces and the offline pre-flight both
        # show this limit cycle).  While the heading is still off, only turn.
        if (abs(dyaw) < 1e-9
                and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M):
            lateral = float(np.clip(float(geo["lateral"]),
                                    -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        if abs(forward) + abs(lateral) + abs(dyaw) < 1e-3:
            log("%s: no base correction is warranted from this geometry" % tag)
            break
        cmd = {"forward": forward, "lateral": lateral, "yaw": dyaw}
        label = "%s-call%d" % (tag, calls + 1)
        calls += 1
        after, step, turned, ok = nav_step(base, cmd, label)
        if after is None:
            log("%s: no base reading after the move; stopping the approach"
                % label)
            break
        base = after
        if step >= NAV_MIN_STEP_M or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            log("%s: the base did not advance (%d)" % (label, stagnant))
        if stagnant >= 2:
            log("%s: the base will not advance; working from this standoff" % tag)
            break
    RESULT["reach_ok"] = bool(reached)
    return base


def finish_grip(plan, tag, seat_err, target_used):
    """Close, verify by measurement and report: no grip is ever assumed."""
    arm = plan["arm"]
    closed = call(tag + "-close", close_gripper, arm)
    held = call(tag + "-held", check_object_in_hand, arm)
    pads = fingers(arm)
    empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
    two_sided = (pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
                 and float(np.min(pads)) > EMPTY_GRIP_RAD)
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, "
        "seat residual %.3f m, seat point %s, tilt %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, float(seat_err),
           np.round(np.asarray(target_used, dtype=float), 3), plan["tilt_deg"]))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty,
            "seat_error": float(seat_err),
            "target": np.asarray(target_used, dtype=float)}


# ------------------------------------- measured seat decision (revision 5)
def joints20():
    """The complete 20D Lift2 articulation state, or None (never zeros)."""
    joints = vec(call("joints", get_current_joint_positions))
    if joints is None or joints.size < 20:
        return None
    return joints


def plan_pose_fields(plan):
    """(position_m, quaternion_wxyz, arm) of the requested seat pose, or None."""
    try:
        position = [float(v) for v in
                    np.asarray(plan["target"], dtype=float).reshape(3)]
        quat = [float(v) for v in
                np.asarray(plan["q_wxyz"], dtype=float).reshape(4)]
        arm = int(plan["arm"])
    except Exception:
        return None
    if not np.all(np.isfinite(position)) or not np.all(np.isfinite(quat)):
        return None
    if max(abs(v) for v in quat) <= 0.0:
        return None
    return position, quat, arm


def requested_joint4(plan):
    """joint4 (element 3) of the IK target solved for this seat, or None."""
    try:
        solved = SOLVED.get(ik_key(plan, np.asarray(plan["target"], dtype=float)))
    except Exception:
        solved = None
    if solved is None:
        return None
    dense = vec(solved, 20)
    return None if dense is None else float(dense[3])


def measured_seat_inputs(plan):
    """Exact pool_tool_03 input from fresh public reads, or None if unavailable."""
    fields = plan_pose_fields(plan)
    if fields is None:
        log("seat verify: the requested seat pose is not a finite pose; the "
            "verifier is not called")
        return None
    position, quat, arm = fields
    measured = tcp_now(arm)
    if measured is None:
        log("seat verify: no measured TCP pose; the verifier is not called")
        return None
    mq = np.asarray(measured["quat"], dtype=float).reshape(4)
    joints = joints20()
    return {
        "requested_seat_pose": {"position_m": position,
                                "quaternion_wxyz": quat,
                                "arm": arm},
        "measured_tcp_pose": {"position_m": [float(v) for v in measured["pos"]],
                              "quaternion_wxyz": [float(mq[3]), float(mq[0]),
                                                  float(mq[1]), float(mq[2])],
                              "arm": arm},
        "joint4_m": None if joints is None else float(joints[3]),
        "requested_joint4_m": requested_joint4(plan),
        "limits": {"position_m": VERIFY_LIMITS["position_m"],
                   "seat_depth_m": VERIFY_LIMITS["seat_depth_m"],
                   "orientation_rad": VERIFY_LIMITS["orientation_rad"],
                   "joint4_range_m": [VERIFY_LIMITS["joint4_range_m"][0],
                                      VERIFY_LIMITS["joint4_range_m"][1]]},
    }


def verify_seat(scope, plan, tag):
    """One measured seat-verification call inside the caller's effect scope."""
    inputs = measured_seat_inputs(plan)
    if inputs is None:
        return None
    value = scope.call(VERIFY_ALIAS, inputs=inputs)
    if not isinstance(value, dict):
        log("%s: the seat verifier returned %r" % (tag, value))
        return None
    delta = value.get("orientation_delta_rad") or {}
    binding = value.get("binding") or {}
    world = value.get("position_delta_world_m") or {}
    log("%s: verdict %s, position residual %s m, world delta (%s, %s, %s) m, "
        "seat depth %s m, angular (roll %s, pitch %s, yaw %s, total %s) rad, "
        "joint4 %s vs %s m (in range %s), binding %s, unavailable %s"
        % (tag, value.get("verdict"), value.get("position_residual_m"),
           world.get("x_m"), world.get("y_m"), world.get("z_m"),
           value.get("seat_depth_delta_m"), delta.get("roll_rad"),
           delta.get("pitch_rad"), delta.get("yaw_rad"), delta.get("total_rad"),
           value.get("joint4_m"), value.get("requested_joint4_m"),
           value.get("joint4_limit_ok"),
           None if not binding else (binding.get("axis"),
                                     binding.get("residual"),
                                     binding.get("limit"),
                                     binding.get("unit"),
                                     binding.get("signed_margin")),
           value.get("unavailable_reason")))
    return value


def position_side_binding(value):
    """Does the measured verdict name a POSITION gate as the binding one?

    A base step translates the pads; it cannot reduce a pure wrist-angle
    residual.  So the binding gate decides whether a step is even meaningful.
    """
    if not isinstance(value, dict):
        return False
    binding = value.get("binding") or {}
    return str(binding.get("axis")) in ("position_norm", "seat_depth")


def base_axes():
    """Measured base +X / +Y as horizontal world unit vectors, or (None, None)."""
    base = base_frame()
    if base is None:
        return None, None
    rotation = np.asarray(base["rotation"], dtype=float)
    if rotation.shape != (3, 3) or not np.all(np.isfinite(rotation)):
        return None, None
    out = []
    for column in (0, 1):
        axis = np.array([rotation[0, column], rotation[1, column], 0.0],
                        dtype=float)
        norm = float(np.hypot(axis[0], axis[1]))
        if norm < 1e-6:
            return None, None
        out.append(axis / norm)
    return out[0], out[1]


def measured_closure_step(value, plan):
    """One base step taken straight from the measured world residual.

    With dp = p_meas - p_req, transporting the base by a world displacement D
    transports the TCP by the same D, so the step that removes the measured
    shortfall is -dp, expressed in the measured base axes and clipped once per
    axis to the published one-call caps.  No heading component is derived:
    rotating the base swings the TCP about the base origin instead of carrying
    the pads toward the seat, so a measured yaw residual is reported and never
    executed as a turn.
    """
    if not isinstance(value, dict):
        return None
    world = value.get("position_delta_world_m") or {}
    dx = world.get("x_m")
    dy = world.get("y_m")
    if dx is None or dy is None:
        log("closure: the measured world delta is unavailable; no base step")
        return None
    bx, by = base_axes()
    if bx is None:
        log("closure: no measured base axes; no base step")
        return None
    delta = np.array([float(dx), float(dy), 0.0])
    forward = float(delta @ bx)     # base-frame components of the measured miss
    lateral = float(delta @ by)
    step_forward = float(np.clip(-forward, -CLOSE_FORWARD_MAX_M,
                                 CLOSE_FORWARD_MAX_M))
    step_lateral = float(np.clip(-lateral, -CLOSE_LATERAL_MAX_M,
                                 CLOSE_LATERAL_MAX_M))
    if step_forward > 0.0 and plan.get("aim") is not None:
        radius = horizontal_radius(base_frame(), plan["aim"])
        room = None if radius is None else float(radius) - CLOSE_MIN_RADIUS_M
        if room is not None and step_forward > room:
            log("closure: the %+.3f m forward step would leave a %.3f m radius; "
                "clipped to the %.3f m standoff floor" % (step_forward, radius,
                                                         CLOSE_MIN_RADIUS_M))
            step_forward = max(0.0, float(room))
    if abs(step_forward) + abs(step_lateral) < CLOSE_MIN_STEP_M:
        log("closure: the measured shortfall (%.3f m forward, %.3f m lateral in "
            "the base frame) needs no base step"
            % (step_forward, step_lateral))
        return None
    log("closure: measured residual (%.3f, %.3f) m in the base frame -> base "
        "step forward %+.3f m, lateral %+.3f m, no heading change"
        % (forward, lateral, step_forward, step_lateral))
    return {"forward": float(step_forward), "lateral": float(step_lateral),
            "yaw": 0.0}


def closure_budget(tag):
    """Is one more bounded correction affordable and still inside the clock?"""
    if CLOSURES[0] >= MAX_CLOSURES:
        log("%s: closure budget spent (%d of %d steps); no further step"
            % (tag, CLOSURES[0], MAX_CLOSURES))
        return False
    if elapsed() > CLOSE_DEADLINE_S:
        log("%s: past the closure deadline (%.1f s > %.1f s); no base step"
            % (tag, elapsed(), CLOSE_DEADLINE_S))
        return False
    if not motion_ok():
        log("%s: the episode no longer allows motion; no base step" % tag)
        return False
    return True


def execute_base_step(cmd, tag):
    """One bounded navigate_relative closure step; reported, never assumed."""
    base = base_frame()
    if base is None:
        log("%s: no base reading; the closure step is not attempted" % tag)
        return None
    after, moved, turned, ok = nav_step(base, cmd, tag)
    if not ok:
        log("%s: navigate_relative did not report success; the step is not a seat"
            % tag)
    elif moved < NAV_MIN_STEP_M and turned < 0.04:
        log("%s: the base did not advance (%.3f m); the step is not a seat"
            % (tag, moved))
    return after


def verified_seat(plan, tag, seat_err):
    """Verify the measured seat, take bounded steps, re-measure, then decide.

    Returns ("closed", grip, residual), ("reject", None, residual) when the
    measurement says the pads are not at the seat point and the bounded
    correction did not reach one, or ("unknown", None, residual) when no
    determinate measurement exists - the caller then keeps its measured
    tolerance gate.  The returned residual is the LAST measured one, never a
    model value and never a fabricated zero.
    """
    tools = TOOLS[0]
    if not USE_VERIFY or tools is None:
        return "unknown", None, None
    if not motion_ok():
        log("%s: no motion budget left for a measured seat decision" % tag)
        return "unknown", None, None
    # anchor the effect context on a real public read of the seat candidate
    tcp_now(plan["arm"])
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = verify_seat(scope, plan, tag + "-verify")
            verdict = value.get("verdict") if isinstance(value, dict) else None
            if verdict not in ("seated", "not_seated"):
                # indeterminate / unavailable: stop, re-measure once, and never
                # read a null residual or a reason as a zero
                log("%s: the seat verifier could not decide (%s); re-measuring "
                    "once" % (tag, verdict))
                value = verify_seat(scope, plan, tag + "-verify2")
                verdict = (value.get("verdict")
                           if isinstance(value, dict) else None)
            RESULT["seat_verify"] = verdict
            if verdict == "seated":
                measured = value.get("position_residual_m")
                residual = (float(seat_err) if measured is None
                            else float(measured))
                RESULT["seat_source"] = "verified"
                log("%s: the MEASURED pose is the seat (residual %.3f m); closing"
                    % (tag, residual))
                return ("closed", finish_grip(plan, tag, residual,
                                              plan["target"]), residual)
            if verdict != "not_seated":
                log("%s: no determinate measured seat (verdict %s); the measured "
                    "tolerance gate stays in charge" % (tag, verdict))
                return "unknown", None, None
            residual = value.get("position_residual_m")
            gate0 = None if residual is None else float(residual)
            pos_binding = position_side_binding(value)
            steps = 0
            while steps < CLOSE_MAX_STEPS:
                planned = None
                if USE_W04 and motion_ok():
                    planned = consume_correction(scope, plan,
                                                 "%s-plan%d" % (tag, steps + 1))
                if planned == "inside":
                    log("%s: the correction planner measures every gate inside; "
                        "no step is proposed and the measured tolerance gate "
                        "stays in charge" % tag)
                    break
                step = None
                if isinstance(planned, dict):
                    step = {"forward": planned["forward"],
                            "lateral": planned["lateral"],
                            "yaw": planned["yaw"]}
                    RESULT["closure_source"] = "planned"
                elif pos_binding:
                    step = measured_closure_step(value, plan)
                    if step is not None:
                        RESULT["closure_source"] = "measured"
                else:
                    log("%s: the binding gate is not a position gate and no "
                        "bounded step was planned; no base step is attempted for "
                        "an angular residual" % tag)
                if step is None:
                    break
                if not closure_budget(tag):
                    break
                CLOSURES[0] += 1
                RESULT["closures"] = int(CLOSURES[0])
                steps += 1
                after = execute_base_step(step, "%s-close%d" % (tag, steps))
                if after is None:
                    log("%s: the bounded closure step was not carried out; the "
                        "seat is not re-measured and the pads stay open" % tag)
                    break
                if isinstance(planned, dict) and planned.get("joint4") is not None:
                    # the planned joint4 target is executed inside this effect
                    # scope and joint4 is re-read before anything else is trusted
                    lift_to(planned["joint4"], "%s-lift%d" % (tag, steps))
                    lifted = joints20()
                    RESULT["lift_joint4"] = (None if lifted is None
                                             else float(lifted[3]))
                    log("%s: joint4 re-read %s m after the planned lift"
                        % (tag, RESULT["lift_joint4"]))
                if not motion_ok():
                    log("%s: the budget ended right after the closure step; the "
                        "seat is NOT re-measured and the pads stay open" % tag)
                    return "reject", None, residual
                # the pads travelled with the base: re-solve the seat from the
                # new standoff (a no-op when the IK budget is spent) and MEASURE
                go_to(plan, np.asarray(plan["target"], dtype=float),
                      "%s-reseat%d" % (tag, steps), SEAT_TOL_M)
                value = verify_seat(scope, plan, "%s-reverify%d" % (tag, steps))
                if not isinstance(value, dict):
                    log("%s: no re-measurement after the closure step; no close"
                        % tag)
                    return "reject", None, residual
                verdict = value.get("verdict")
                RESULT["closure_status"] = verdict
                residual = value.get("position_residual_m")
                if verdict == "seated":
                    measured = residual
                    residual = (float(seat_err) if measured is None
                                else float(measured))
                    RESULT["seat_source"] = "closure"
                    log("%s: the seat is MEASURED after %d bounded closure "
                        "step(s) (residual %.3f m); closing"
                        % (tag, steps, residual))
                    return ("closed", finish_grip(plan, tag, residual,
                                                 plan["target"]), residual)
            if (not pos_binding) and steps == 0:
                log("%s: the binding gate is not a position gate and no bounded "
                    "step was taken; the measured tolerance gate stays in "
                    "charge" % tag)
                return "unknown", None, gate0
            gate = None if residual is None else float(residual)
            if gate is not None and gate <= MAX_SEAT_TOL_M:
                log("%s: the measured seat is still outside the verifier gates "
                    "(%.3f m) but inside the %.3f m maximum tolerance; the "
                    "measured tolerance gate decides" % (tag, gate,
                                                         MAX_SEAT_TOL_M))
                return "unknown", None, gate
            log("%s: the pads are measured %s from the seat point after the "
                "bounded correction; no close and no further action for this plan"
                % (tag, "at an unknown distance" if gate is None
                   else "%.3f m" % gate))
            return "reject", None, gate
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log("%s: the measured seat decision failed (%r); keeping the measured "
            "tolerance gate" % (tag, exc))
        return "unknown", None, None


def seat_refinement(plan, tag, seat_err, target_joints):
    """trial_w01_p01 decision for a seat the joint-space path could not reach.

    Returns a grip dict when the measured TCP pose is an admissible pinch seat
    (the close happens inside the same effect scope), ``None`` when the pose is
    outside the permitted cone (skip this plan), or the string ``"fallback"``
    when the tool could not decide, in which case the measured tolerance gate
    below stays in charge.
    """
    tools = TOOLS[0]
    if not USE_P01 or tools is None or HALT[0] or not motion_ok():
        return "fallback"
    measured = tcp_now(plan["arm"])
    if measured is None:
        log("%s: no measured TCP pose; the refinement tool cannot decide" % tag)
        return "fallback"
    quat = np.asarray(measured["quat"], dtype=float).reshape(4)
    requested = np.asarray(plan["target"], dtype=float).reshape(3)
    target_list = None
    if target_joints is not None:
        try:
            dense = np.asarray(target_joints, dtype=float).reshape(-1)
            if dense.size > 0 and np.all(np.isfinite(dense)):
                target_list = [float(v) for v in dense]
        except Exception:
            target_list = None
    inputs = {
        "requested_pose": {"position_m": [float(v) for v in requested],
                           "quaternion_wxyz": [float(v) for v in
                                               np.asarray(plan["q_wxyz"],
                                                          dtype=float).reshape(4)],
                           "arm": int(plan["arm"])},
        "requested_joint_target": target_list,
        "measured_pose": {"position_m": [float(v) for v in measured["pos"]],
                          "quaternion_wxyz": [float(quat[3]), float(quat[0]),
                                              float(quat[1]), float(quat[2])],
                          "arm": int(plan["arm"])},
        "limits": dict(P01_LIMITS),
    }
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = scope.call(P01_ALIAS, inputs=inputs)
            status = value.get("status") if isinstance(value, dict) else None
            RESULT["seat_status"] = status
            if isinstance(value, dict):
                log("%s: refinement status %s, position residual %s m, "
                    "orientation residual %s rad, wrist offsets %s, seat depth "
                    "%s m, nominal_solved %s, unavailable %s"
                    % (tag, status, value.get("position_residual_m"),
                       value.get("orientation_residual_rad"),
                       value.get("wrist_offset_rad"),
                       value.get("seat_depth_m"), value.get("nominal_solved"),
                       value.get("unavailable_reason")))
            if status in ("nominal_feasible", "refined_feasible"):
                residual = value.get("position_residual_m")
                try:
                    residual = float(residual)
                except Exception:
                    residual = -1.0 if seat_err is None else float(seat_err)
                grip = finish_grip(plan, tag, residual, plan["target"])
                grip["seat_status"] = status
                grip["seat_source"] = ("nominal" if status == "nominal_feasible"
                                       else "refined")
                return grip
            if status == "infeasible_within_cone":
                return None
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log("%s: refinement call failed (%r); keeping the measured tolerance "
            "gate" % (tag, exc))
        return "fallback"
    return "fallback"


def seat(plan, tag, tools=None):
    """Open, pregrasp, seat behind the aim, close; verify by measurement."""
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    call(tag + "-open", open_gripper, arm)
    pre_err = go_to(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
    if pre_err is None or pre_err > MAX_SEAT_TOL_M:
        log("%s: arm %d pregrasp not reached (%s m); no close"
            % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    seat_err = go_to(plan, target, tag + "-seat", SEAT_TOL_M)
    solved = None
    try:
        solved = SOLVED.get(ik_key(plan, target))
    except Exception:
        solved = None
    strong = bool(seat_err is not None and 0.0 <= float(seat_err) <= SEAT_TOL_M)
    gate_err = seat_err
    if USE_VERIFY and (STRICT_VERDICT or not strong):
        # a seat the arm did not measure at the point: verify by MEASUREMENT,
        # spend at most CLOSE_MAX_STEPS bounded base steps, re-measure, and only
        # then let any pads close
        status, grip, measured_err = verified_seat(plan, tag, seat_err)
        if status == "closed":
            return grip
        if measured_err is not None:
            gate_err = float(measured_err)
        if status == "reject":
            log("%s: the measured seat decision rejects this pose; no close"
                % tag)
            return None
        log("%s: no determinate measured seat decision; keeping the measured "
            "tolerance gate" % tag)
    if gate_err is not None and 0.0 <= float(gate_err) <= SEAT_TOL_M:
        log("%s: the seat point was measured within %.3f m; closing"
            % (tag, SEAT_TOL_M))
        return finish_grip(plan, tag, gate_err, target)
    log("%s: seat residual %s m (solved=%s); asking the refinement tool whether "
        "the measured pose is an admissible pinch"
        % (tag, "n/a" if gate_err is None else "%.3f" % gate_err,
           solved is not None))
    verdict = seat_refinement(plan, tag, gate_err, solved)
    if isinstance(verdict, dict):
        return verdict
    if verdict is None:
        log("%s: the measured pose is outside the permitted pinch cone; this "
            "plan is rejected" % tag)
        return None
    if gate_err is None or float(gate_err) > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if gate_err is None
               else "%.3f m" % gate_err))
        return None
    log("%s: pads within the measured tolerance (%.3f m); closing"
        % (tag, gate_err))
    return finish_grip(plan, tag, gate_err, target)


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
    z_part = float(plan["aim"][2])
    for index in range(MAX_PULL_STEPS):
        if not motion_ok() or MOVE_BUDGET[0] <= 1 or elapsed() > T_PULL_END:
            break
        here = tcp_now(plan["arm"])
        if here is None:
            break
        previous = float(RESULT["measured_m"])
        target = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
        target[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
        done = go_to(plan, target, "%s-pull%d" % (tag, index + 1),
                     PULL_TOL_M, guard=PULL_JOINT_GUARD_RAD)
        if HALT[0]:
            log("%s-pull%d: the episode is terminated; no further drag "
                "segment" % (tag, index + 1))
            break
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand,
                    plan["arm"])
        front_now = None
        if elapsed() < T_PULL_END and MOVE_BUDGET[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        RESULT["commanded_m"] = float(RESULT["commanded_m"] + step_len)
        if front_now is None or baseline is None:
            log("%s-pull%d: move residual %s, held=%s, no usable fresh front "
                "mask; the %.3f m command is NOT credited"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, step_len))
        else:
            travel = float(front_now - baseline)
            RESULT["measurements"] += 1
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            log("%s-pull%d: move residual %s, held=%s, measured travel %.3f m "
                "(front %.3f, baseline %.3f)"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held,
                   float(RESULT["measured_m"]), front_now, baseline))
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            log("%s: measured travel %.3f m reached the open target"
                % (tag, float(RESULT["measured_m"])))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < (0.0 if index == 0 else 0.4 * step_len):
            stalled += 1
            if stalled >= 2:
                log("%s: the drawer front stopped following the segments" % tag)
                break
            step_len = RETRY_STEP_M
        else:
            stalled = 0
        if not held and gained < MIN_ANY_GAIN_M:
            log("%s: no reported contact and no measured travel; stop dragging"
                % tag)
            break
        if step_len < STEP_LEN_M:
            step_len = STEP_LEN_M
    return float(RESULT["measured_m"])


# --------------------------- planned bounded correction (trial_w04_p01)
def w04_inputs(plan):
    """(exact trial_w04_p01 input, the caps actually offered) or None.

    The forward cap offered to the planner is the room the MEASURED base->aim
    radius leaves against the standoff floor, so the one step the consumer will
    execute is inside both bounds by construction instead of being clipped
    afterwards.  Everything else is passed through unchanged and a missing
    public read stays null (the tool then answers undetermined itself).
    """
    fields = plan_pose_fields(plan)
    if fields is None:
        return None
    position, quat, arm = fields
    caps = dict(W04_CAPS)
    if plan.get("aim") is not None:
        radius = horizontal_radius(base_frame(), plan["aim"])
        if radius is not None:
            room = float(radius) - CLOSE_MIN_RADIUS_M
            caps["forward_m"] = float(min(float(W04_CAPS["forward_m"]),
                                          max(0.0, room)))
            if caps["forward_m"] < 5e-3:
                log("correction planner: the measured base->aim radius %.3f m "
                    "leaves %.3f m of forward room against the %.3f m standoff "
                    "floor; no bounded step is asked for"
                    % (radius, max(0.0, room), CLOSE_MIN_RADIUS_M))
                return None
    measured = tcp_now(arm)
    base = base_frame()
    joints = joints20()
    mpos = None
    mquat = None
    if measured is not None:
        mpos = [float(v) for v in measured["pos"]]
        mq = np.asarray(measured["quat"], dtype=float).reshape(4)
        mquat = [float(mq[3]), float(mq[0]), float(mq[1]), float(mq[2])]
    base_in = None
    if base is not None and base.get("yaw") is not None:
        base_in = {"x_m": float(base["pos"][0]),
                   "y_m": float(base["pos"][1]),
                   "z_m": float(base["pos"][2]),
                   "yaw_rad": float(base["yaw"])}
    return {"requested_seat_pose": {"position_m": position,
                                    "quaternion_wxyz": quat,
                                    "arm": arm},
            "measured_tcp_pose": {"position_m": mpos,
                                  "quaternion_wxyz": mquat,
                                  "arm": arm},
            "base": base_in,
            "joint4_m": None if joints is None else float(joints[3]),
            "limits": dict(W04_LIMITS),
            "caps": caps,
            "surface_clearance_m": None,
            "min_standoff_m": W04_MIN_STANDOFF_M}, caps


def consume_correction(scope, plan, tag):
    """Ask trial_w04_p01 for ONE bounded frame-corrected step.

    Returns a dict {"forward", "lateral", "yaw", "joint4"} to execute, the word
    "inside" when the planner measures every gate already inside (no motion is
    then proposed), or None when the planner could not name an admissible step
    (undetermined / infeasible / schema-rejected / tool error).  The incumbent
    measured step stays in charge for every None, so the frozen reach budgets
    and the measured tolerance gate are never bypassed.
    """
    if not USE_W04 or TOOLS[0] is None or not motion_ok():
        return None
    prepared = w04_inputs(plan)
    if prepared is None:
        log("%s: the requested seat pose is not a finite pose or the measured "
            "standoff leaves no forward room; the correction planner is not "
            "called" % tag)
        return None
    inputs, caps = prepared
    value = scope.call(W04_ALIAS, inputs=inputs)
    if not isinstance(value, dict):
        log("%s: the correction planner returned %r" % (tag, value))
        return None
    verdict = value.get("verdict")
    step = value.get("base_step") or {}
    binding = value.get("binding_constraint") or {}
    measured = value.get("measured_residual") or {}
    predicted = value.get("predicted_residual") or {}
    RESULT["plan_verdict"] = verdict
    meas_or = measured.get("orientation_rad") or {}
    pred_or = predicted.get("orientation_rad") or {}
    log("%s: correction planner verdict %s; measured norm %s m, seat depth %s "
        "m, yaw %s rad; step (forward %s, lateral %s, heading %s); joint4 "
        "target %s m (delta %s); predicted inside %s (norm %s m, yaw %s rad); "
        "actuator %s; binding %s"
        % (tag, verdict, measured.get("position_norm_m"),
           measured.get("seat_depth_m"), meas_or.get("yaw_rad"),
           step.get("forward_m"), step.get("lateral_m"),
           step.get("delta_yaw_rad"), value.get("joint4_target_m"),
           value.get("joint4_delta_m"), value.get("predicted_inside"),
           predicted.get("position_norm_m"), pred_or.get("yaw_rad"),
           value.get("actuator"),
           None if not binding else (binding.get("kind"), binding.get("axis"),
                                    binding.get("required"),
                                    binding.get("allowed"),
                                    binding.get("unit"))))
    if verdict == "already_inside":
        return "inside"
    if verdict != "corrective_step":
        log("%s: the planner named no admissible step; the measured step keeps "
            "its share of the episode" % tag)
        return None
    try:
        forward = float(step.get("forward_m"))
        lateral = float(step.get("lateral_m"))
        yaw = float(step.get("delta_yaw_rad"))
    except Exception:
        log("%s: the planned step is not a finite triple; no step" % tag)
        return None
    if not np.all(np.isfinite([forward, lateral, yaw])):
        log("%s: the planned step carries a non-finite value; no step" % tag)
        return None
    if (abs(forward) > float(caps["forward_m"]) + 1e-9
            or abs(lateral) > float(caps["lateral_m"]) + 1e-9
            or abs(yaw) > float(caps["delta_yaw_rad"]) + 1e-9):
        log("%s: the planned step (%.3f, %.3f, %.3f) exceeds the caps it was "
            "given; no step" % (tag, forward, lateral, yaw))
        return None
    if forward > 0.0 and plan.get("aim") is not None:
        radius = horizontal_radius(base_frame(), plan["aim"])
        room = None if radius is None else float(radius) - CLOSE_MIN_RADIUS_M
        if room is not None and forward > room + 1e-6:
            log("%s: the %+.3f m forward step would leave a %.3f m standoff; it "
                "is not executed" % (tag, forward, radius))
            return None
    lift = None
    target = value.get("joint4_target_m")
    delta = value.get("joint4_delta_m")
    if target is not None:
        try:
            demand = float(target)
        except Exception:
            demand = None
        try:
            moved = None if delta is None else abs(float(delta))
        except Exception:
            moved = None
        if demand is None or not np.isfinite(demand):
            lift = None
        elif not (W04_LIMITS["joint4_range_m"][0] <= demand
                  <= W04_LIMITS["joint4_range_m"][1]):
            log("%s: the planned joint4 target %.3f m is outside the move_lift "
                "travel; no lift is executed" % (tag, demand))
        elif moved is None or moved < W04_LIFT_MIN_M:
            log("%s: the planned lift change is %.3f m; below the call floor"
                % (tag, 0.0 if moved is None else moved))
        else:
            lift = demand
    if abs(forward) + abs(lateral) + abs(yaw) < CLOSE_MIN_STEP_M and lift is None:
        log("%s: the planned correction is below the step floor; no step" % tag)
        return None
    log("%s: executing the planned bounded correction: forward %+.3f m, "
        "lateral %+.3f m, heading %+.3f rad, lift %s"
        % (tag, forward, lateral, yaw,
           "none" if lift is None else "%.3f m" % lift))
    return {"forward": forward, "lateral": lateral, "yaw": yaw, "joint4": lift}


# ----------------------- measured lift datum recovery (trial_w05_p01)
def w05_sample(arm):
    """ONE calibration triple from fresh public reads, or None if incomplete."""
    measured = tcp_now(arm)
    base = base_frame()
    joints = joints20()
    if measured is None or base is None or joints is None:
        log("lift datum: a calibration read is missing (tcp %s, base %s, joints "
            "%s); no lift target" % (measured is not None, base is not None,
                                     joints is not None))
        return None
    lo = 4 if int(arm) == 0 else 10
    return {"arm": int(arm),
            "tcp_position_m": [float(v) for v in measured["pos"]],
            "base_position_m": [float(v) for v in base["pos"]],
            "joint4_m": float(joints[3]),
            "arm_joints_rad": [float(joints[lo + i]) for i in range(6)],
            "validity": "valid"}


def lift_recovery(plan, tag="lift"):
    """One measured-datum joint4 target, executed only when the datum supports it.

    The seat point did not solve at this standoff, so the height itself may be
    out of reach.  trial_w05_p01 derives the TCP-height datum from the CURRENT
    measured (tcp_z, base_z, joint4) triple and returns the absolute joint4 that
    puts the requested seat height inside the measured lift travel.  One
    move_lift is issued only when joint4_in_range is true and no constraint is
    binding; joint4 is then re-read and reported, never assumed.  Returns
    {"joint4", "change"} when a lift was executed, else None.
    """
    tools = TOOLS[0]
    if not USE_W05 or tools is None or HALT[0] or not motion_ok():
        return None
    if W05_BUDGET[0] <= 0:
        log("%s: the lift-target budget is spent; no lift" % tag)
        return None
    if elapsed() > W05_DEADLINE_S:
        log("%s: past the lift deadline (%.1f s > %.1f s); no lift"
            % (tag, elapsed(), W05_DEADLINE_S))
        return None
    arm = int(plan["arm"])
    try:
        seat = np.asarray(plan["target"], dtype=float).reshape(3)
    except Exception:
        return None
    if not np.all(np.isfinite(seat)):
        return None
    sample = w05_sample(arm)
    if sample is None:
        return None
    inputs = {"arm": arm,
              "requested_seat_position_m": [float(v) for v in seat],
              "calibration_samples": [sample],
              "joint4_travel_range_m": [float(W05_RANGE_M[0]),
                                        float(W05_RANGE_M[1])]}
    try:
        context = tools.latest_observation()
        with tools.effect(context) as scope:
            value = scope.call(W05_ALIAS, inputs=inputs)
            if not isinstance(value, dict):
                log("%s: the lift datum returned %r; no lift" % (tag, value))
                return None
            binding = value.get("binding_constraint") or {}
            required = value.get("required_joint4_m")
            in_range = value.get("joint4_in_range")
            RESULT["lift_datum"] = value.get("datum_offset_m")
            log("%s: measured datum offset %s m (spread %s, sigma %s, over %s "
                "used of %s sample(s)), requested seat height %s m, unclamped "
                "joint4 demand %s m, required joint4 %s m, in range %s, verdict "
                "%s, predicted vertical residual %s m, binding %s"
                % (tag, value.get("datum_offset_m"),
                   value.get("datum_offset_spread_m"),
                   value.get("required_joint4_sigma_m"),
                   value.get("datum_used_sample_count"),
                   value.get("datum_sample_count"),
                   value.get("requested_seat_height_m"),
                   value.get("unclamped_joint4_m"), required, in_range,
                   value.get("measured_vs_model_verdict"),
                   value.get("predicted_vertical_residual_m"),
                   None if not binding else (binding.get("name"),
                                             binding.get("required_value"),
                                             binding.get("allowed_range_m"))))
            if str(binding.get("name")) != "none":
                log("%s: the datum names %s as binding; no lift is issued"
                    % (tag, binding.get("name")))
                return None
            if in_range is not True:
                log("%s: the measured datum does not put the seat height inside "
                    "the joint4 travel; no lift is issued" % tag)
                return None
            if required is None:
                log("%s: no required joint4 was reported; no lift" % tag)
                return None
            try:
                demand = float(required)
            except Exception:
                log("%s: the required joint4 is not a number; no lift" % tag)
                return None
            if not (W05_RANGE_M[0] <= demand <= W05_RANGE_M[1]):
                log("%s: the required joint4 %.3f m is outside the travel; no "
                    "lift" % (tag, demand))
                return None
            change = demand - float(sample["joint4_m"])
            if abs(change) < W05_MIN_DEMAND_M:
                log("%s: the measured lift already sits %+.3f m from the demand; "
                    "no lift" % (tag, change))
                return None
            log("%s: issuing one move_lift to the measured datum target %+.3f m "
                "(demand %+.3f m from the current %.3f m)"
                % (tag, change, demand, float(sample["joint4_m"])))
            W05_BUDGET[0] -= 1
            ok = lift_to(demand, "%s-call" % tag)
            if ok is None:
                return None
            # re-read joint4, the TCP pose and the base: the command is a
            # commanded target and the move's own report is not a reached height
            after_sample = w05_sample(arm)
            if after_sample is None:
                log("%s: joint4/TCP/base were not re-read after the lift; the "
                    "reach probe is not trusted" % tag)
                return None
            after = float(after_sample["joint4_m"])
            RESULT["lift_joint4"] = after
            moved = after - float(sample["joint4_m"])
            log("%s: re-read joint4 %.3f m (moved %+.3f m of the commanded "
                "%+.3f m; move reported %s), TCP z %.3f m, base z %.3f m"
                % (tag, after, moved, change, ok,
                   float(after_sample["tcp_position_m"][2]),
                   float(after_sample["base_position_m"][2])))
            if abs(moved) < 0.5 * abs(change):
                log("%s: the measured lift did not follow the commanded change; "
                    "the datum target is NOT treated as reached" % tag)
            return {"joint4": after, "change": moved}
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence
        log("%s: the lift datum call failed (%r); the current lift is kept"
            % (tag, exc))
        return None


# -------------------------------------------------------------------- main
def observe():
    out = call("observe", get_env_observation)
    if out is None or len(out) < 2:
        return None, None
    rgb = np.asarray(out[0])
    depth = np.asarray(out[1])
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


def lattice(frame, aim, arm, tilt_deg, source):
    """Ordered grip plans for one arm and approach tilt: knob first, face last."""
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    plans = []
    for offset, depth in KNOB_SEATS:
        plans.append(contact_plan(base_aim + t_axis * float(offset), n_out,
                                  t_axis, arm, float(depth), tilt_deg,
                                  kind="handle",
                                  source="%s t%+0.3f" % (source or "aim",
                                                         float(offset))))
    face = face_point(frame)
    if face is not None:
        for depth in FACE_SEAT_DEPTHS_M:
            plans.append(contact_plan(face, n_out, t_axis, arm, float(depth),
                                      tilt_deg, kind="face", source="panel-face"))
    return plans


def search_reachable(frame, aim, source, want_arm=0):
    """First (arm, tilt) whose straight knob seat solves, or the straight plan.

    The straight left-arm plan is probed first; that probe normally already ran
    inside ``approach`` and is answered from the IK cache.  Tilted approaches and
    the other arm are bounded fallbacks for a seat point that the straight wrist
    cannot reach.
    """
    variants = [(want_arm, 0.0), (want_arm, TILT_DEGS[0]),
                (want_arm, TILT_DEGS[1]), (other_arm(want_arm), 0.0),
                (want_arm, TILT_DEGS[2]), (want_arm, TILT_DEGS[3])]
    straight = None
    for arm, tilt in variants:
        plans = lattice(frame, aim, arm, tilt, source)
        if not plans:
            continue
        if straight is None and float(tilt) == 0.0 and arm == want_arm:
            straight = plans
        if IK_BUDGET[0] <= 2 or elapsed() > T_SEAT_END:
            log("probe budget spent; stopping the variant search")
            break
        if probe_plan(plans[0]):
            log("reachable grip variant: arm %d, tilt %+.0f deg" % (arm, tilt))
            RESULT["tilt_deg"] = float(tilt)
            return plans
        log("grip variant arm %d tilt %+.0f deg: the seat point does not solve"
            % (arm, tilt))
    if straight is None:
        straight = lattice(frame, aim, want_arm, 0.0, source)
    log("no reachable variant: falling back to the straight arm-%d plan and "
        "letting the measured residual decide" % want_arm)
    return straight


def run():
    tools = TOOLS[0]
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        return

    base = base_frame()
    log("base world %s" % (None if base is None else np.round(base["pos"], 3)))
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        RESULT["notes"].append("no drawer front")
        return
    prompt = frame["prompt"]

    handle_aim = None
    handle_source = None
    found = locate_handle(frame, rgb)
    if found is not None:
        handle_aim = np.asarray(found["aim"], dtype=float).reshape(3)
        handle_source = found.get("source")
        RESULT["handle_source"] = handle_source
        log("knob aim %s (source %s, %s m base radius)"
            % (np.round(handle_aim, 3), handle_source,
               "n/a" if horizontal_radius(base, handle_aim) is None
               else "%.3f" % horizontal_radius(base, handle_aim)))
    else:
        log("no knob localized in the initial view; the drawer front is the aim")
    aim = handle_aim if handle_aim is not None else face_point(frame)
    if aim is None:
        log("no aim available; ending without motion")
        return

    arm = preferred_arm(base, aim)
    plans = lattice(frame, aim, arm, 0.0, handle_source)
    if not plans:
        log("no grip plan could be built; ending")
        RESULT["notes"].append("no plan")
        return
    placement_fn = None
    if USE_P02:
        placement_fn = lambda b: reach_placement(b, plans[0]["target"],
                                                 plans[0]["q_wxyz"],
                                                 plans[0]["arm"])
    base = approach(base, aim, probe=lambda: probe_plan(plans[0]), tag="nav",
                    placement=placement_fn)
    if (USE_P02 and placement_fn is not None
            and not bool(RESULT.get("placement_used"))
            and not bool(RESULT.get("reach_ok"))
            and motion_ok() and elapsed() <= T_NAV_END + 25.0):
        # the creep never reached a solve: spend one bounded docking call on the
        # reach model's best placement and re-probe the seat at the new pose
        docked = placement_fn(base)
        if docked is not None:
            base = docked["base"]
            if probe_plan(plans[0]):
                RESULT["reach_ok"] = True
                log("nav-model: the seat point solves from the model "
                    "placement")
            else:
                log("nav-model: the seat point still does not solve from the "
                    "model placement")
    RESULT["radius_m"] = horizontal_radius(base, aim)
    log("approach done after %d base call(s); reach_ok=%s, aim at a %s m radius"
        % (int(RESULT["nav_calls"]), RESULT["reach_ok"],
           None if RESULT["radius_m"] is None
           else "%.3f" % RESULT["radius_m"]))

    rgb, _depth = observe()
    bxy = base_xyz()
    fresh = relocalize(frame, bxy)
    if fresh is not frame:
        frame = fresh
        prompt = frame["prompt"]
    found = locate_handle(frame, rgb) if rgb is not None else None
    if found is not None:
        measured = np.asarray(found["aim"], dtype=float).reshape(3)
        delta = float(np.linalg.norm(measured - aim))
        if delta <= 0.060:
            aim = 0.5 * (aim + measured)
            log("knob re-measured %s (%.3f m from the parked estimate); using "
                "the midpoint %s" % (np.round(measured, 3), delta,
                                     np.round(aim, 3)))
        else:
            aim = measured
            log("knob re-measured %s (%.3f m from the parked estimate); using "
                "the closer estimate" % (np.round(measured, 3), delta))
        handle_source = found.get("source")
        RESULT["handle_source"] = handle_source
    else:
        log("knob not re-measured from the new standoff; keeping %s"
            % np.round(aim, 3))

    chosen = search_reachable(frame, aim, handle_source, want_arm=arm)
    if (USE_W05 and chosen and motion_ok() and IK_BUDGET[0] >= 3
            and elapsed() <= W05_DEADLINE_S and not probe_plan(chosen[0])):
        log("the seat point does not solve at this standoff; asking the measured "
            "lift datum whether the seat height is inside the joint4 travel")
        lifted = lift_recovery(chosen[0], "lift")
        if lifted is not None:
            if probe_plan(chosen[0]):
                log("the seat point solves from the datum lift target %.3f m"
                    % lifted["joint4"])
                RESULT["notes"].append("lift seat")
            else:
                log("the seat point still does not solve from the datum lift "
                    "target %.3f m" % lifted["joint4"])
    if not chosen:
        log("no grip plan could be built; ending")
        RESULT["notes"].append("no plan")
        return

    baseline = measure_front(frame, prompt, bxy)
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    attempts = 0
    tries = 0
    index = 0
    repositioned = 0
    while (index < len(chosen) and attempts < MAX_ATTEMPTS
           and tries < MAX_PLAN_TRIES and motion_ok()
           and elapsed() <= T_SEAT_END):
        plan = chosen[index]
        index += 1
        tries += 1
        tag = "grip%d[%s]" % (index, plan["source"])
        log("%s: arm %d, aim %s, %.3f m behind the measured face, tilt %+.0f "
            "deg, pregrasp %s"
            % (tag, plan["arm"], np.round(plan["aim"], 3), plan["depth"],
               plan["tilt_deg"], np.round(plan["pregrasp"], 3)))
        RESULT["seat_status"] = None
        try:
            seat_result = seat(plan, tag, tools)
        except Exception as exc:  # noqa: BLE001 - one grip must not end the run
            log("%s: seat raised %r" % (tag, exc))
            seat_result = None
        if (seat_result is None and USE_P01 and repositioned < MAX_REPOSITIONS
                and RESULT.get("seat_status") == "infeasible_within_cone"
                and motion_ok() and elapsed() <= T_NAV_END + 45.0):
            # the measured pose is outside the permitted pinch cone: buy one
            # bounded base reposition instead of another tilt/arm variant
            repositioned += 1
            moved_to = reposition(plan, tag, "reposition%d" % repositioned)
            if moved_to is not None:
                RESULT["seat_status"] = None
                try:
                    seat_result = seat(plan, tag + "-re", tools)
                except Exception as exc:  # noqa: BLE001
                    log("%s: seat after the reposition raised %r" % (tag, exc))
                    seat_result = None
        if seat_result is None:
            log("%s: plan rejected (%d of %d plan tries used); the pull keeps "
                "its share of the episode" % (tag, tries, MAX_PLAN_TRIES))
            continue
        attempts += 1
        RESULT["attempts"] = int(attempts)
        if seat_result["empty"]:
            log("%s: both pads closed on air; this aim is not on the knob" % tag)
            continue
        previous = float(RESULT["measured_m"])
        pull(plan, frame, prompt, baseline, tag, bxy)
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            break
        if HALT[0] or not motion_ok():
            log("%s: the episode is terminated after the drag; ending the loop"
                % tag)
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < MIN_ANY_GAIN_M:
            log("%s: the drawer front did not follow this grip" % tag)
            continue
        log("%s: measured travel %.3f m; re-aiming on the moved drawer"
            % (tag, float(RESULT["measured_m"])))
        call(tag + "-reopen", open_gripper, plan["arm"])
        fresh = relocalize(frame, base_xyz())
        if fresh is not frame:
            frame = fresh
            prompt = frame["prompt"]
        found = locate_handle(frame, rgb) if rgb is not None else None
        if found is not None:
            aim = np.asarray(found["aim"], dtype=float).reshape(3)
            handle_source = found.get("source")
            RESULT["handle_source"] = handle_source
            log("knob re-measured after %.3f m of travel at %s (source %s)"
                % (float(RESULT["measured_m"]), np.round(aim, 3),
                   handle_source))
        else:
            log("knob not re-measured after travel; keeping %s"
                % np.round(aim, 3))
        chosen = lattice(frame, aim, plan["arm"], plan["tilt_deg"],
                         handle_source)
        index = 0
        log("re-aimed from the new drawer position (%d candidate(s))"
            % len(chosen))

    RESULT["opened_m"] = float(RESULT["measured_m"])
    log("RESULT %s" % RESULT)


# -------------------------------------------------------------------- entry
def reset_state():
    """Fresh per-episode state: the module may be imported once, run many times."""
    global T0
    T0 = time.time()
    HALT[0] = False
    IK_BUDGET[0] = 13
    MOVE_BUDGET[0] = 26
    SOLVED.clear()
    PANEL_POINTS[0] = None
    TOOLS[0] = None
    RESULT.clear()
    RESULT.update(DEFAULT_RESULT)
    RESULT["notes"] = []
    CLOSURES[0] = 0
    W05_BUDGET[0] = W05_MAX


def bind_public(public):
    """Resolve the public API through the run_task argument, never module globals."""
    API.clear()
    for name in _API_NAMES:
        try:
            fn = getattr(public, name, None)
        except Exception:
            fn = None
        if callable(fn):
            API[name] = fn
    missing = [name for name in _API_NAMES if name not in API]
    if missing:
        log("public API unavailable: %s" % ", ".join(missing))


def run_task(public, tools):
    """Episode entry point: bind the public API, then run the pull pipeline once."""
    reset_state()
    TOOLS[0] = tools
    bind_public(public)
    try:
        run()
    except BaseException:  # never let a policy error fail the episode outright
        log("policy raised:\n%s" % traceback.format_exc())
        RESULT["notes"].append("exception")
    finally:
        RESULT["seconds"] = round(elapsed(), 2)
        log("END %s" % RESULT)
    return None

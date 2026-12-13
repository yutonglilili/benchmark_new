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

  * ``trial_w04_p01`` (measured-residual seat closure).  A measured seat
    shortfall of 5-10 cm cannot be absorbed by the wrist: the pads simply stop
    short of the seat point.  The planner turns that ONE measured
    (TCP - requested seat) residual into one bounded base-frame step plus an
    optional in-range lift target and the residual it predicts.  The consumer
    issues that step itself (and, when the plan names one, one absolute
    move_lift inside the documented travel), re-measures, and credits only the
    MEASURED change; the planner's prediction is never read as a seat and it
    commands no motion.  A plan the consumer cannot trust (no base step,
    infeasible with no per-call bound binding, no inside prediction) is not
    issued and the measured tolerance gate below stays in charge.

Every tool call goes through ``call`` so a task termination (ToolContextExpired /
"motion is disabled after termination") latches HALT and no further command is
issued; the drag loop re-checks the clock and the latch between segments.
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

# trial_w04_p01 (measured-residual seat closure).  The measured TCP-versus-seat
# shortfall is turned into at most one bounded, base-frame-corrected base step
# plus an in-range joint4 target, with the residual that step is predicted to
# leave.  The tool commands no motion; the consumer issues the one bounded
# navigate_relative call itself, then re-measures before any grip.
USE_P04 = False  # measured-residual seat closure (trial_w04_p01)
P04_ALIAS = "trial_w04_p01"
# "corrective": execute the reported step only on a corrective_step verdict.
# "iterative": also execute the reported (already clamped) step when a per-call
# step bound is the named binding constraint, then re-measure and re-call, so a
# shortfall larger than one call still closes over bounded, measured steps.
CLOSURE_MODE = "corrective"  # corrective only, or also a clamped per-call-bound step
MAX_CLOSURES = 3  # measured closure attempts per seat
# the consumer's own gates and one-call bounds, passed through unchanged
P04_LIMITS = {"position_m": 0.020, "seat_depth_m": 0.020, "roll_rad": 0.34907,
              "pitch_rad": 0.55851, "yaw_rad": 0.08727,
              "joint4_range_m": [0.0, 0.46]}
P04_CAPS = {"forward_m": 0.28, "lateral_m": 0.24, "delta_yaw_rad": 0.30}
P04_LIFT_MAX_M = 0.080     # largest absolute joint4 correction issued here
MIN_LIFT_M = 0.005         # a smaller lift correction is inside the vertical gate
JOINT4_RANGE = (0.0, 0.46)  # documented move_lift travel in m
MAX_CLOSURE_CALLS = 4      # bounded closure steps per episode, all attempts
T_CLOSE_END = 150.0        # do not start a closure step after this
HARD_MIN_RADIUS_M = 0.44   # hard chassis->aim distance a forward step may not
                           # go below (8 cm past the measured creep floor, so a
                           # 5-10 cm shortfall can close but not drive into the
                           # drawer; the planner clamps forward to 0 below it)

T0 = time.time()
HALT = [False]
DEFAULT_RESULT = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
                  "attempts": 0, "measurements": 0, "handle_source": None,
                  "nav_calls": 0, "radius_m": None, "reach_ok": False,
                  "tilt_deg": None, "seat_status": None, "nav_model": None,
                  "placement_used": False, "closure_calls": 0,
                  "closure_verdict": None, "closure_step_m": None,
                  "lift_moves": 0, "notes": []}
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


def move_lift(*args, **kwargs):
    return api("move_lift")(*args, **kwargs)

# ------------------------------------------------------------------ budgets
T_NAV_END = 95.0           # do not start a base move after this
T_SEAT_END = 165.0         # do not start a new grip after this
T_PULL_END = 205.0         # stop commanding drag segments after this
T_HARD_END = 232.0         # absolute stop for any new command
IK_BUDGET = [15]           # solve_ik queries per episode (~4-13 s each)
MOVE_BUDGET = [28]         # joint-space executions per episode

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


def num(value):
    """One finite float, or None: a missing reading never becomes 0.0."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if np.isfinite(out) else None


def fmt(value, spec="%.3f"):
    return "n/a" if value is None else spec % float(value)


def quat_wxyz(quat_xyzw):
    """get_current_eef_pose returns XYZW; the tool contract wants WXYZ."""
    q = vec(quat_xyzw, 4)
    if q is None:
        return None
    return [float(q[3]), float(q[0]), float(q[1]), float(q[2])]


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
    if not motion_ok():
        # the IK query can take seconds; re-gate the command itself, not just
        # the loop that requested it
        log("%s: no joint command issued: the episode is closed or late" % label)
        return False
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
    if not motion_ok():
        log("%s: no base command issued: the episode is closed or late" % label)
        return base, 0.0, 0.0, False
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


def consume_closure(value, tag):
    """Read the residual planner output by its schema fields, never by text."""
    if not isinstance(value, dict):
        log("%s: residual planner returned %r" % (tag, type(value).__name__))
        return None
    step = value.get("base_step")
    step = step if isinstance(step, dict) else {}
    binding = value.get("binding_constraint")
    binding = binding if isinstance(binding, dict) else {}
    predicted = value.get("predicted_residual")
    predicted = predicted if isinstance(predicted, dict) else {}
    chosen = {"verdict": value.get("verdict"),
              "actuator": value.get("actuator"),
              "forward": num(step.get("forward_m")),
              "lateral": num(step.get("lateral_m")),
              "yaw": num(step.get("delta_yaw_rad")),
              "joint4_target": num(value.get("joint4_target_m")),
              "predicted_m": num(predicted.get("position_norm_m")),
              "predicted_inside": value.get("predicted_inside"),
              "kind": binding.get("kind"),
              "axis": binding.get("axis")}
    RESULT["closure_verdict"] = chosen["verdict"]
    log("%s: residual planner verdict %s, actuator %s, base step (%s, %s, %s), "
        "joint4 target %s, predicted residual %s m (inside=%s), binding %s/%s, "
        "unavailable %s"
        % (tag, chosen["verdict"], chosen["actuator"],
           fmt(chosen["forward"], "%+.3f"), fmt(chosen["lateral"], "%+.3f"),
           fmt(chosen["yaw"], "%+.3f"), fmt(chosen["joint4_target"]),
           fmt(chosen["predicted_m"]), chosen["predicted_inside"],
           chosen["kind"], chosen["axis"], value.get("unavailable_reason")))
    return chosen


def closure_command(chosen, tag):
    """The ONE bounded base step this consumer will issue, or None.

    Only a plan whose own prediction is inside the seat gates is executed, with
    one exception in iterative mode: a plan the per-call bound alone prevented
    from closing is executed as the already clamped step because a per-call
    bound is exactly what another measured call can retire.  Everything else is
    recorded and not issued.
    """
    if chosen is None:
        return None
    verdict = chosen["verdict"]
    if verdict == "already_inside":
        log("%s: the measured residual is already inside the seat gates; no "
            "base step" % tag)
        return None
    if (chosen["forward"] is None or chosen["lateral"] is None
            or chosen["yaw"] is None):
        log("%s: the plan carries no base step (verdict %s, binding %s/%s); "
            "nothing is issued" % (tag, verdict, chosen["kind"], chosen["axis"]))
        return None
    if verdict == "corrective_step":
        if chosen["predicted_inside"] is not True:
            log("%s: a corrective step whose own prediction is not inside is "
                "not issued" % tag)
            return None
    elif verdict == "infeasible":
        if CLOSURE_MODE != "iterative" or chosen["kind"] != "per_call_step_bound":
            log("%s: infeasible plan (binding %s/%s); the clamped step is not "
                "issued and no grip follows it" % (tag, chosen["kind"],
                                                   chosen["axis"]))
            return None
        log("%s: infeasible only at the per-call bound; issuing the already "
            "clamped step and re-measuring" % tag)
    else:
        log("%s: verdict %s is not a plan this consumer can execute; "
            "re-measuring" % (tag, verdict))
        return None
    forward = float(chosen["forward"])
    lateral = float(chosen["lateral"])
    yaw = float(chosen["yaw"])
    if abs(forward) + abs(lateral) + abs(yaw) < 1e-3:
        log("%s: the plan asks for no measurable base motion" % tag)
        return None
    if (abs(forward) > NAV_FORWARD_MAX + 1e-9
            or abs(lateral) > NAV_LATERAL_MAX + 1e-9
            or abs(yaw) > NAV_YAW_MAX + 1e-9):
        forward = float(np.clip(forward, -NAV_FORWARD_MAX, NAV_FORWARD_MAX))
        lateral = float(np.clip(lateral, -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        yaw = float(np.clip(yaw, -NAV_YAW_MAX, NAV_YAW_MAX))
        log("%s: step clipped to this consumer's one-call bounds: "
            "(%+.3f, %+.3f, %+.3f)" % (tag, forward, lateral, yaw))
    return {"forward": forward, "lateral": lateral, "yaw": yaw}


def lift_to(target_j4, joint4, tag):
    """Issue ONE absolute move_lift when the plan names an in-range target."""
    goal = num(target_j4)
    if goal is None:
        return False
    if goal < JOINT4_RANGE[0] - 1e-9 or goal > JOINT4_RANGE[1] + 1e-9:
        log("%s: lift target %.3f m is outside the documented travel [%.2f, "
            "%.2f]; not issued" % (tag, goal, JOINT4_RANGE[0], JOINT4_RANGE[1]))
        return False
    if joint4 is None:
        log("%s: no measured joint4; the %.3f m lift target is not issued "
            "blind" % (tag, goal))
        return False
    delta = float(goal - joint4)
    if abs(delta) < MIN_LIFT_M:
        log("%s: lift correction %+.3f m is inside the vertical seat gate; no "
            "lift call" % (tag, delta))
        return False
    if abs(delta) > P04_LIFT_MAX_M:
        log("%s: lift correction %+.3f m exceeds the one-call lift bound "
            "%.3f m; not issued" % (tag, delta, P04_LIFT_MAX_M))
        return False
    if not motion_ok():
        log("%s: no lift command issued: the episode is closed or late" % tag)
        return False
    done = call(tag + "-lift", move_lift, float(goal))
    RESULT["lift_moves"] = int(RESULT["lift_moves"]) + 1
    log("%s: move_lift(%.3f) -> %s (measured joint4 was %.3f m)"
        % (tag, goal, done, joint4))
    return True


def close_seat(plan, tag, tools=None):
    """Turn a MEASURED seat shortfall into at most MAX_CLOSURES bounded steps.

    Every iteration measures the TCP pose, the base pose and joint4 once, asks
    the planner what one bounded step does to that measured shortfall, issues
    that step (plus an in-range lift target) inside the tool's own effect scope
    and then MEASURES again.  Status: ``inside`` (the fresh measurement is
    within the seat gate), ``moved`` (the base advanced but the pads are not at
    the seat point), ``blocked`` (the plan was not executable) or ``stale`` (a
    required reading was missing).
    """
    tools = TOOLS[0] if tools is None else tools
    if not USE_P04 or tools is None or HALT[0] or not motion_ok():
        return None
    arm = int(plan["arm"])
    target = np.asarray(plan["target"], dtype=float).reshape(3)
    quat = np.asarray(plan["q_wxyz"], dtype=float).reshape(4)
    if not (np.all(np.isfinite(target)) and np.all(np.isfinite(quat))):
        return None
    best = None
    steps = 0
    status = "blocked"
    for attempt in range(max(1, int(MAX_CLOSURES))):
        if HALT[0] or not motion_ok():
            break
        if elapsed() > T_CLOSE_END:
            log("%s: no closure step after %.0f s" % (tag, T_CLOSE_END))
            break
        if MOVE_BUDGET[0] <= 1:
            log("%s: no joint-move budget left for a closure" % tag)
            break
        if int(RESULT["closure_calls"]) >= MAX_CLOSURE_CALLS:
            log("%s: the episode's %d closure call(s) are spent"
                % (tag, MAX_CLOSURE_CALLS))
            break
        error, here = tcp_residual(arm, target)
        if error is None or here is None:
            log("%s: no measured TCP pose; the residual planner cannot decide"
                % tag)
            status = "stale"
            break
        if error <= SEAT_TOL_M:
            log("%s: measured seat residual %.3f m is inside the %.3f m gate; "
                "no further base step" % (tag, error, SEAT_TOL_M))
            best = error
            status = "inside"
            break
        if best is not None and error >= best - MIN_ANY_GAIN_M:
            log("%s: the measured seat residual is %.3f m against %.3f m before "
                "the last step; the closure is not following, stopping"
                % (tag, error, best))
            status = "moved"
            break
        base = base_frame()
        if base is None or base.get("yaw") is None:
            log("%s: no base pose/yaw; the residual planner cannot decide" % tag)
            status = "stale"
            break
        joints = call("joints-close", get_current_joint_positions)
        dense = vec(joints)
        joint4 = None
        if dense is not None and dense.size > 3:
            joint4 = float(dense[3])
        geo = None
        if plan.get("aim") is not None:
            geo = planar_geometry(base, plan["aim"])
        radius = None if geo is None else float(geo["radius"])
        inputs = {
            "requested_seat_pose": {"position_m": [float(v) for v in target],
                                    "quaternion_wxyz": [float(v) for v in quat],
                                    "arm": arm},
            "measured_tcp_pose": {
                "position_m": [float(v) for v in here["pos"]],
                "quaternion_wxyz": quat_wxyz(here["quat"]),
                "arm": arm},
            "base": {"x_m": float(base["pos"][0]),
                     "y_m": float(base["pos"][1]),
                     "z_m": float(base["pos"][2]),
                     "yaw_rad": float(base["yaw"])},
            "joint4_m": joint4,
            "limits": dict(P04_LIMITS),
            "caps": dict(P04_CAPS),
            # the measured planar base->aim distance bounds how far a forward
            # step may go before it is a chassis-into-furniture step
            "surface_clearance_m": radius,
            "min_standoff_m": (None if radius is None else HARD_MIN_RADIUS_M),
        }
        stepped = False
        try:
            context = tools.latest_observation()
            with tools.effect(context) as scope:
                value = scope.call(P04_ALIAS, inputs=inputs)
                RESULT["closure_calls"] = int(RESULT["closure_calls"]) + 1
                chosen = consume_closure(value, tag)
                cmd = closure_command(chosen, tag)
                if cmd is None:
                    status = "blocked"
                else:
                    after, moved, turned, ok = nav_step(
                        base, cmd, "%s-closure%d" % (tag, attempt + 1))
                    if after is None:
                        log("%s: no base reading after the closure step" % tag)
                        status = "stale"
                    elif moved < NAV_MIN_STEP_M and turned < 0.04:
                        log("%s: the base did not advance on the planner's step "
                            "(%.3f m, %.2f rad); keeping this standoff"
                            % (tag, moved, turned))
                        status = "blocked"
                    else:
                        stepped = True
                        steps += 1
                        RESULT["closure_step_m"] = float(moved)
                        lifted = lift_to(chosen.get("joint4_target"), joint4,
                                         tag)
                        fresh, _again = tcp_residual(arm, target)
                        if fresh is None:
                            log("%s: no measured TCP pose after the closure "
                                "step; the step is not credited" % tag)
                            status = "stale"
                        else:
                            best = error
                            log("%s: measured seat residual %.3f m -> %.3f m "
                                "after forward %+.3f m, lateral %+.3f m, yaw "
                                "%+.3f rad%s (predicted %s m)"
                                % (tag, error, fresh, cmd["forward"],
                                   cmd["lateral"], cmd["yaw"],
                                   ", lift issued" if lifted else "",
                                   fmt(chosen.get("predicted_m"))))
                            if fresh <= SEAT_TOL_M:
                                best = fresh
                                status = "inside"
                            else:
                                status = "moved"
        except Exception as exc:  # noqa: BLE001 - a tool error is evidence
            log("%s: residual planner call failed (%r); the measured tolerance "
                "gate stays in charge" % (tag, exc))
            return None
        if status in ("inside", "stale", "blocked") or not stepped:
            break
    log("%s: closure finished after %d measured step(s): status %s, measured "
        "seat residual %s m" % (tag, steps, status, fmt(best)))
    return {"status": status, "seat_err": best, "steps": steps}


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
    if not motion_ok():
        log("%s: no close issued: the episode is closed or late" % tag)
        return None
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
    if seat_err is not None and 0.0 <= seat_err <= SEAT_TOL_M:
        log("%s: the seat point was reached within %.3f m; closing"
            % (tag, SEAT_TOL_M))
        return finish_grip(plan, tag, seat_err, target)
    log("%s: seat residual %s m (solved=%s); the pads are not at the seat point"
        % (tag, "n/a" if seat_err is None else "%.3f" % seat_err,
           solved is not None))
    # a 5-10 cm shortfall is a reach shortfall: only the base can close it
    closure = close_seat(plan, tag, tools)
    if closure is not None:
        if closure.get("seat_err") is not None:
            seat_err = closure["seat_err"]
        if closure.get("status") == "moved":
            seat_err = go_to(plan, target, tag + "-reseat", SEAT_TOL_M)
            log("%s: measured seat residual %s m after the closure"
                % (tag, "n/a" if seat_err is None else "%.3f" % seat_err))
        if (closure.get("status") in ("inside", "moved")
                and seat_err is not None and seat_err <= SEAT_TOL_M):
            log("%s: the MEASURED seat residual is inside the %.3f m gate after "
                "the closure; closing" % (tag, SEAT_TOL_M))
            return finish_grip(plan, tag, seat_err, target)
        if closure.get("status") == "stale":
            log("%s: a seat reading was missing during the closure; the "
                "wrist-side decision stays in charge" % tag)
    try:
        solved = SOLVED.get(ik_key(plan, target))
    except Exception:
        solved = None
    log("%s: asking the refinement tool whether the measured pose is an "
        "admissible pinch" % tag)
    verdict = seat_refinement(plan, tag, seat_err, solved)
    if isinstance(verdict, dict):
        return verdict
    if verdict is None:
        log("%s: the measured pose is outside the permitted pinch cone; this "
            "plan is rejected" % tag)
        return None
    if seat_err is None or seat_err > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if seat_err is None
               else "%.3f m" % seat_err))
        return None
    log("%s: pads within the measured tolerance (%.3f m); closing" % (tag,
                                                                      seat_err))
    return finish_grip(plan, tag, seat_err, target)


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
    IK_BUDGET[0] = 15
    MOVE_BUDGET[0] = 28
    SOLVED.clear()
    PANEL_POINTS[0] = None
    TOOLS[0] = None
    RESULT.clear()
    RESULT.update(DEFAULT_RESULT)
    RESULT["notes"] = []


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

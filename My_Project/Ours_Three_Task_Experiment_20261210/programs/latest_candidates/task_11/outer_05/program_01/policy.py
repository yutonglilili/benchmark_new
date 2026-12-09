"""Lift2 program - pull open the drawer of the white bedside table.

A4 program_01 - the recorded p01 defect is a COMMITTED SEAT THAT IS NOT ON THE
PART.  In the failing traces close_gripper returned True while
check_object_in_hand returned False and both finger joints stayed at 0.0 rad (the
pads met on air) with 0.000 m of measured drawer-front travel, and every one of
those rounds had already been spent on a contact seat from the sparse knob-front
ladder that sat 50-90 mm below the measured knob front and carried at most three
measured points within 20 mm - while every seat of a successful pull carried at
least four.  The consumer took ladder order as given and had no decision step
between a proposed seat and a spent round.  This program adds exactly that step:

  1. the RANKED MEASURED-SEAT decision (trial_w05_p01) is asked FIRST on the same
     recorded knob capture and inside one effect scope: seats_world[0] is committed
     to in the current round, rows 1..2 are kept as the ordered retries of the same
     pull, and the caller supplies its own approach orientation from the measured
     panel frame (the contract returns positions only);
  2. every probe a generated ladder hands over is checked against the capture the
     caller actually holds - at least four measured points within 20 mm (the seat
     itself counts when it is a measured point) and a
     height inside the measured band - BEFORE a solve_ik query or a move is spent
     on it, so an off-part seat costs nothing;
  3. when the ranked-seat decision abstains, is refused or names no admissible
     seat, the declared ladder chain (trial_w04_p01 -> trial_w03_p01 ->
     trial_w02_p01 -> trial_w01_p01) and then the measured geometric ladder drive
     the round as before.

The rest of the measured pipeline is the inherited one: prompt/geometry panel
localization, knob localization through prompts, Molmo and SAM3, the bearing-based
base approach with its read-only IK probe, the distinct-probe rule, the Cartesian-
first reach with the joint-space fallback, the finger-width and measured-travel
checks and the drag.  Commanded and measured travel stay apart, and an abstention,
a refusal or an inadmissible seat is recorded honestly - never as success.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

API = [None]      # the public API object, bound by run_task on entry
TOOLS = [None]    # the tool runtime (observations + effect scopes)


def _tool(name):
    """Late-bound public-API method: ``public`` is only known inside run_task."""
    def invoke(*args, **kwargs):
        public = API[0]
        if public is None:
            raise RuntimeError("public API is not bound: %s" % name)
        return getattr(public, name)(*args, **kwargs)
    invoke.__name__ = "tool_" + name
    return invoke


get_robot_position = _tool("get_robot_position")
get_current_eef_pose = _tool("get_current_eef_pose")
get_current_joint_positions = _tool("get_current_joint_positions")
get_object_pose = _tool("get_object_pose")
point_prompt_molmo = _tool("point_prompt_molmo")
segment_sam3_point_prompt = _tool("segment_sam3_point_prompt")
navigate_relative = _tool("navigate_relative")
solve_ik = _tool("solve_ik")
move_to_joint_positions = _tool("move_to_joint_positions")
open_gripper = _tool("open_gripper")
close_gripper = _tool("close_gripper")
check_object_in_hand = _tool("check_object_in_hand")
get_env_observation = _tool("get_env_observation")
move_hand = _tool("move_hand")


def latest_context():
    """The recorded public context of the most recent read, or None."""
    tools = TOOLS[0]
    if tools is None:
        return None
    try:
        context = tools.latest_observation()
    except Exception as exc:  # noqa: BLE001 - a missing context is evidence
        log("latest_observation raised %r" % (exc,))
        return None
    return context if isinstance(context, dict) else None


T0 = time.time()
HALT = [False]
RESULT = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
          "attempts": 0, "measurements": 0, "handle_source": None,
          "nav_calls": 0, "radius_m": None, "reach_ok": False,
          "tilt_deg": None, "notes": []}

# ------------------------------------------------------------------ budgets
T_NAV_END = 95.0           # do not start a base move after this
T_SEAT_END = 172.0         # do not start a new grip after this
T_PULL_END = 212.0         # stop commanding drag segments after this
T_HARD_END = 235.0         # absolute stop for any new command
IK_BUDGET = [18]           # solve_ik queries per episode (~4-13 s each)
MOVE_BUDGET = [26]         # joint-space executions per episode
CART_BUDGET = [12]         # Cartesian (move_hand) planned moves per episode
CART_PER_ROUND = 4         # ...and per grip round, so no single round starves it
CART_ROUND = [0, 0]        # [grip round id, planned moves already spent in it]
ROUND_ID = [0]             # grip round id, set by the run loop
USE_CARTESIAN = True       # try the planned Cartesian move before the joint path

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
KNOB_SEATS = ((0.000, 0.006), (0.018, 0.006), (-0.018, 0.006),
              (0.000, 0.016), (0.018, 0.016), (-0.018, 0.016))
FACE_SEAT_DEPTHS_M = (0.004,)
TARGET_RADIAL_M = 0.58     # base->aim planar radius to work from
NAV_MIN_RADIUS_M = 0.46    # never drive closer than this to the aim
NAV_REACH_STEP_M = 0.08    # creep this much closer when the seat is unreachable
NAV_STOP_GAP_M = 0.03      # this close to the wanted radius counts as arrived
NAV_LATERAL_TOL_M = 0.07   # aim this close to the base centreline
NAV_FORWARD_MIN = 0.05     # smallest forward step worth one call
NAV_FORWARD_MAX = 0.28     # largest forward step in one call
NAV_LATERAL_MAX = 0.24     # largest lateral correction in one call
NAV_YAW_MAX = 0.30         # largest heading correction in one call (rad)
NAV_YAW_DONE_RAD = 0.12    # heading error that still needs a turn
NAV_MIN_STEP_M = 0.020     # a call that moves less than this is stagnant
NAV_MAX_CALLS = 6          # bounded base adjustments in the approach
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
    cloud = cloud_of(out, tag, min_pts=min_pts, max_span=max_span)
    if cloud is not None:
        cloud["raw"] = capture(out, prompt)
    return cloud


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, get_object_pose, label, True, None, mask)
    cloud = cloud_of(out, label, min_pts=min_pts, max_span=max_span)
    if cloud is not None:
        cloud["raw"] = capture(out, label)
    return cloud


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
        frame["prompt"] = prompt
        frame["distance"] = distance
        frame["n_points"] = len(got["pts"])
        frame["raw"] = got.get("raw")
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
            found["raw"] = got.get("raw")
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
                    found["raw"] = got.get("raw")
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
                    found["raw"] = got.get("raw")
                    return found
    return None
# ------------------------------------------------------------------ motion
SOLVED = {}     # absolute joint targets already solved for the CURRENT base pose
REJECTED = set()  # wrist problems solve_ik already refused at this base pose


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
    if key in REJECTED:
        log("%s: this wrist problem was already refused at this base pose; not "
            "asking solve_ik again" % label)
        return None
    if IK_BUDGET[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    IK_BUDGET[0] -= 1
    joints = call(label + "-ik", solve_ik,
                  np.asarray(target, dtype=float).reshape(3), plan["q_wxyz"],
                  plan["arm"], include_lift=True)
    out = vec(joints, 20)
    if out is None:
        REJECTED.add(key)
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


def quat_wxyz_to_xyzw(value):
    """The same rotation in the public interface quaternion order (XYZW)."""
    q = vec(value, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    q = q / norm
    return np.array([q[1], q[2], q[3], q[0]], dtype=float)


def cartesian_go(plan, target_p, label):
    """Reach one waypoint with the formal Cartesian planner; measured residual.

    The recorded bottleneck is a refused wrist: the public solve_ik returns ONE
    joint solution per query, and failing traces burn 12-14 of them without ever
    seating.  move_hand asks the planner for a motion that ENDS at the requested
    TCP pose, so the same contact plan is worth one planned attempt.  The
    returned flag is not evidence: only the measured TCP residual is.
    """
    if not motion_ok():
        return None
    if CART_BUDGET[0] <= 0:
        log("%s: no Cartesian move budget left" % label)
        return None
    if CART_ROUND[0] != ROUND_ID[0]:
        CART_ROUND[0] = ROUND_ID[0]
        CART_ROUND[1] = 0
    if CART_ROUND[1] >= CART_PER_ROUND:
        log("%s: this round already spent its %d planned Cartesian move(s); the "
            "joint-space path is used" % (label, CART_PER_ROUND))
        return None
    error, _here = tcp_residual(plan["arm"], target_p)
    if error is not None and error <= PREGRASP_TOL_M:
        log("%s: already within %.3f m of the waypoint (%.3f m)"
            % (label, PREGRASP_TOL_M, error))
        return error
    quat = quat_wxyz_to_xyzw(plan.get("q_wxyz"))
    if quat is None:
        log("%s: the plan has no usable wrist orientation; joint path is used"
            % label)
        return None
    CART_BUDGET[0] -= 1
    CART_ROUND[1] += 1
    pose = (np.asarray(target_p, dtype=float).reshape(3),
            np.asarray(quat, dtype=float).reshape(4))
    moved = bool(call(label + "-cart", move_hand, pose, int(plan["arm"])))
    error, here = tcp_residual(plan["arm"], target_p)
    log("%s: move_hand=%s, tcp %s, measured residual %s m"
        % (label, moved, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def reach(plan, target_p, label, tol):
    """One seat waypoint: planned Cartesian move first, joint space as fallback."""
    if target_p is None:
        return None
    if USE_CARTESIAN:
        error = cartesian_go(plan, target_p, label)
        if error is not None and error <= MAX_SEAT_TOL_M:
            return error
        if motion_ok():
            log("%s: the planned Cartesian move did not place the pads within "
                "%.3f m; the joint-space path is asked"
                % (label, MAX_SEAT_TOL_M))
    return go_to(plan, target_p, label, tol)


def probe_plan(plan):
    """Can the SEAT point be solved for this plan, at the current base pose?"""
    if plan is None or not motion_ok():
        return False
    return ik_solve(plan, plan["target"], "probe") is not None


def approach(base, anchor, probe=None, tag="nav"):
    """Turn the base onto the aim bearing and drive in until the seat is solvable.

    Round 2 drove the base onto the panel normal (a ~180 deg ambiguity) and
    stopped after a fixed two calls while the aim was still 0.24-0.30 m off the
    centreline.  Here the loop (a) turns +X onto the measured aim bearing, (b)
    drives the planar radius down to TARGET_RADIAL_M, and (c) once it is both
    aligned and close, asks the read-only IK probe whether the seat point is
    reachable and creeps NAV_REACH_STEP_M closer while it is not.
    """
    calls = 0
    stagnant = 0
    reached = False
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
            if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                log("%s: at the closest allowed standoff (%.3f m) and the seat "
                    "point is still unsolvable" % (tag, geo["radius"]))
                break
            want = max(float(geo["radius"]) - NAV_REACH_STEP_M, NAV_MIN_RADIUS_M)
            log("%s: standoff reached but the seat point is unsolvable; creeping "
                "to a %.3f m radius" % (tag, want))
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
        # doing them in one call overshoots to the other side and the next call
        # cancels the first (round-2 traces and the offline pre-flight both show
        # this limit cycle).  While the heading is still off, only turn.
        if (abs(dyaw) < 1e-9
                and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M):
            lateral = float(np.clip(float(geo["lateral"]),
                                    -NAV_LATERAL_MAX, NAV_LATERAL_MAX))
        if abs(forward) + abs(lateral) + abs(dyaw) < 1e-3:
            log("%s: no base correction is warranted from this geometry" % tag)
            break
        label = "%s-call%d" % (tag, calls + 1)
        result = call(label, navigate_relative, forward_m=forward,
                      lateral_m=lateral, delta_yaw=dyaw)
        before = np.asarray(base["pos"], dtype=float)
        after = base_frame()
        calls += 1
        RESULT["nav_calls"] = int(calls)
        if after is None:
            log("%s: no base reading after the move; stopping the approach"
                % label)
            break
        # a base move invalidates every joint target solved at the old pose
        SOLVED.clear()
        REJECTED.clear()
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = 0.0
        if base.get("yaw") is not None and after.get("yaw") is not None:
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
            "success=%s, base moved %.3f m, turned %.2f rad"
            % (label, forward, lateral, dyaw, ok, step, turned))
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
def seat(plan, tag):
    """Open, pregrasp, seat behind the aim, close; verify by measurement."""
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    call(tag + "-open", open_gripper, arm)
    pre_err = reach(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
    if pre_err is None or pre_err > MAX_SEAT_TOL_M:
        log("%s: arm %d pregrasp not reached (%s m); no close"
            % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    seat_err = reach(plan, target, tag + "-seat", SEAT_TOL_M)
    if seat_err is None or seat_err > MAX_SEAT_TOL_M:
        log("%s: pads measured %s from the seat point; not closing"
            % (tag, "at an unknown distance" if seat_err is None
               else "%.3f m" % seat_err))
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
           empty, two_sided, seat_err, np.round(target, 3), plan["tilt_deg"]))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty,
            "seat_error": float(seat_err), "target": target}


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
# The measured bottleneck is contact-probe selection, so the seat DECISION is the
# part of this policy that is really designed: the ranked measured-seat decision
# heads the round, every contact it and the declared ladder chain hand over must be
# supported by the capture the caller holds, the measured geometric offsets follow,
# and no probe whose wrist problem was already rejected is ever repeated.
USE_CANDIDATE = True       # the declared ladder chain answers when the seat head abstains
USE_SEAT_DECISION = True   # ask the ranked measured-seat decision first
USE_SEAT_AIM = False       # ... and re-anchor the geometric ladder on its seat
# The newly offered candidate (trial_w04_p01) targets the measured defect of every
# earlier ladder revision in this task: their front-band / slab-point / seat-
# separation gates abstained on 72 of 107 recorded real calls, because a measured
# drawer-knob front is a small sparse patch (about 0.02 m across).  The offered
# revision keeps the same seven input fields and the same two output branches,
# emits a normal plus 2-4 per-seat rolled contacts from as few as three measured
# points, and abstains when the points cannot define a front.  It is therefore
# asked FIRST on the recorded knob capture; the roll-diversified revision
# (trial_w03_p01), the previous revision (trial_w02_p01) and the inherited alias
# (trial_w01_p01) stay declared and answer only when the head abstains or its call
# is refused.
SPARSE_ALIAS = "trial_w04_p01"         # sparse-capture ladder, asked first
CANDIDATE_ALIAS = "trial_w03_p01"      # roll-diversified plane-locked ladder
SECOND_ALIAS = "trial_w02_p01"         # previous revision, second source
LEGACY_ALIAS = "trial_w01_p01"         # inherited alias, third source
LADDER_CHAIN = (SPARSE_ALIAS, CANDIDATE_ALIAS, SECOND_ALIAS)
SEAT_ALIAS = "trial_w05_p01"         # ranked measured-seat decision
MAX_ROUNDS = 3              # grip rounds, with a fresh public look in between
CANDIDATE_PROBES_PER_ROUND = 3   # ladder probes acted on per round
GEO_PROBES_PER_ROUND = 3         # measured geometric probes acted on per round
GEO_LATERAL_M = (0.000, 0.035, -0.035, 0.060, -0.060)
GEO_VERTICAL_M = (0.000, 0.030, -0.030)
PROBE_SAME_POS_M = 0.020    # below this the two probes share a coordinate
PROBE_SAME_ANGLE_DEG = 12.0  # ... and below this they share the wrist problem

# ---------------------------------------------- measured seat admissibility gate
# The recorded p01 defect: a generated-ladder seat sat 50-90 mm below the measured
# knob front and carried at most three measured points within 20 mm, while every
# seat of a successful pull carried at least four.  These two numbers ARE the gate.
SEAT_SUPPORT_RADIUS_M = 0.020   # published support radius of the seat decision
SEAT_MIN_SUPPORT = 4            # ... and its four-OTHER-points necessary condition
SEAT_Z_PAD_M = 0.035            # a contact may sit this far outside the measured band
SEAT_DEPTH_M = 0.006            # pads close this far behind the measured contact
SEAT_AIM_TOL_M = 0.150          # a ranked seat further than this is another part
SEAT_PROBES_PER_ROUND = 2       # ranked seats acted on per round, so the chain fits


def capture(out, entity):
    """Package one get_object_pose return as a reusable public capture."""
    if not out or len(out) < 5 or out[0] is None or out[3] is None:
        return None
    try:
        pts = np.asarray(out[3], dtype=float).reshape(-1, 3)
    except Exception:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 3:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    extent = vec(out[2], 3)
    if pos is None or quat is None or extent is None:
        return None
    return {"pts": pts, "pos": pos, "quat": quat, "extent": extent,
            "entity": entity if isinstance(entity, str) and entity else "unknown",
            "context": latest_context()}


def ladder_inputs(raw):
    """Frozen explicit inputs of ONE capture for the revised ladder tool.

    The revision (trial_w02_p01) names its fields points_world /
    obb_center_world / obb_quaternion_wxyz / obb_extent_m and additionally
    declares the capture metadata target_entity / input_camera / input_frame,
    which is exactly what the recorded public get_object_pose context carries.
    Missing or unusable metadata is NOT papered over: None means this capture
    cannot be presented as a case, and the caller falls back to the inherited
    alias and then to the measured geometric ladder.
    """
    if not isinstance(raw, dict):
        return None
    try:
        points = np.ascontiguousarray(np.asarray(raw.get("pts"), dtype=np.float64)
                                      .reshape(-1, 3))
    except Exception:
        return None
    points = points[np.all(np.isfinite(points), axis=1)]
    centre = vec(raw.get("pos"), 3)
    quat = vec(raw.get("quat"), 4)
    extent = vec(raw.get("extent"), 3)
    if centre is None or quat is None or extent is None or len(points) < 3:
        return None
    if not np.any(quat):
        return None
    context = raw.get("context")
    if not isinstance(context, dict):
        return None
    entity = context.get("target_entity")
    camera = context.get("input_camera")
    frame = context.get("input_frame")
    if not isinstance(entity, str) or not entity.strip():
        return None
    if not isinstance(camera, str) or not camera.strip():
        return None
    if isinstance(frame, bool) or not isinstance(frame, (int, np.integer)):
        return None
    return {"points_world": points,
            "obb_center_world": centre,
            "obb_quaternion_wxyz": quat,
            "obb_extent_m": extent,
            "target_entity": entity,
            "input_camera": camera,
            "input_frame": int(frame)}


def legacy_ladder_inputs(raw):
    """Frozen explicit inputs of the same capture for the inherited alias.

    The inherited contract keeps its own five field names and needs no capture
    metadata, so it still answers when the revised input cannot be built.
    """
    if not isinstance(raw, dict):
        return None
    try:
        points = np.ascontiguousarray(np.asarray(raw.get("pts"), dtype=np.float64)
                                      .reshape(-1, 3))
    except Exception:
        return None
    points = points[np.all(np.isfinite(points), axis=1)]
    centre = vec(raw.get("pos"), 3)
    quat = vec(raw.get("quat"), 4)
    extent = vec(raw.get("extent"), 3)
    if centre is None or quat is None or extent is None or len(points) < 3:
        return None
    if not np.any(quat):
        return None
    entity = raw.get("entity")
    if not isinstance(entity, str) or not entity:
        entity = "unknown"
    return {"surface_points_world": points,
            "observed_obb_center_world": centre,
            "observed_obb_quaternion_wxyz": quat,
            "observed_obb_extent_m": extent,
            "observed_target_entity": entity}


def quat_xyzw_to_wxyz(value):
    q = vec(value, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    q = q / norm
    return np.array([q[3], q[0], q[1], q[2]], dtype=float)


def probe_axes(q_wxyz):
    """(approach +X, finger +Y, binormal +Z) of a normalised WXYZ quaternion."""
    q = vec(q_wxyz, 4)
    if q is None:
        return None
    norm = float(np.linalg.norm(q))
    if not np.isfinite(norm) or norm < 1e-6:
        return None
    unit = q / norm
    try:
        rotation = Rot.from_quat([unit[1], unit[2], unit[3], unit[0]]).as_matrix()
    except Exception:
        return None
    if not np.all(np.isfinite(rotation)):
        return None
    return rotation[:, 0], rotation[:, 1], rotation[:, 2]


def reconcile_probe(q_wxyz, position, base):
    """Face the probe's approach axis toward the base that has to reach it.

    The declared outward sign of the generated normal is a convention, not a
    measurement.  A gripper cannot approach a drawer front from inside the
    cabinet, so a probe whose +X points away from the base is flipped; the finger
    axis and therefore the pinch line are kept.  None when unusable.
    """
    axes = probe_axes(q_wxyz)
    if axes is None:
        return None
    approach, closing = axes[0], axes[1]
    flipped = False
    base_pos = None if base is None else vec(base.get("pos"), 3)
    if base_pos is not None:
        ray = np.asarray(position, dtype=float).reshape(3) - base_pos
        flat = np.array([ray[0], ray[1], 0.0], dtype=float)
        if float(np.linalg.norm(flat)) >= 0.08:
            ray = flat
        norm = float(np.linalg.norm(ray))
        if norm >= 1e-3 and float(approach @ (ray / norm)) > 0.0:
            approach = -approach
            flipped = True
    quat = quat_wxyz_from_axes(approach, closing)
    if not np.all(np.isfinite(quat)):
        return None
    return quat, bool(flipped)


def probe_entry(position, q_wxyz, arm, source):
    """A seat plan that uses the declared contact point and wrist directly."""
    axes = probe_axes(q_wxyz)
    if axes is None:
        return None
    approach, closing = axes[0], axes[1]
    target = np.asarray(position, dtype=float).reshape(3)
    if not np.all(np.isfinite(target)):
        return None
    return {"arm": int(arm), "aim": target.copy(), "n": -approach, "t": closing,
            "tilt_deg": 0.0, "depth": 0.0, "target": target,
            "pregrasp": target - approach * PREGRASP_GAP_M,
            "q_wxyz": np.asarray(q_wxyz, dtype=float).reshape(4),
            "kind": "probe", "source": source}


def same_probe(first, second):
    """True when two seat plans ask for the same wrist problem.

    The sampled bottleneck was re-issuing solve_ik at coordinates its own IK had
    just rejected.  A repeat is a repeat only when BOTH the gripper-centre point
    and the wrist rotation match: the same point with a different orientation is a
    genuinely different arm configuration and is kept.
    """
    if first is None or second is None:
        return False
    pos_a = np.asarray(first["target"], dtype=float).reshape(3)
    pos_b = np.asarray(second["target"], dtype=float).reshape(3)
    if float(np.linalg.norm(pos_a - pos_b)) > PROBE_SAME_POS_M:
        return False
    quat_a = vec(first.get("q_wxyz"), 4)
    quat_b = vec(second.get("q_wxyz"), 4)
    if quat_a is None or quat_b is None:
        return True
    quat_a = quat_a / max(float(np.linalg.norm(quat_a)), 1e-9)
    quat_b = quat_b / max(float(np.linalg.norm(quat_b)), 1e-9)
    angle = float(np.degrees(2.0 * np.arccos(
        np.clip(abs(float(quat_a @ quat_b)), -1.0, 1.0))))
    return angle <= PROBE_SAME_ANGLE_DEG


def ladder_entries(frame, aim, handle_source, want_arm):
    """Measured geometric seat ladder in the order the sampled evidence supports.

    1. the 3-6 cm lateral offsets of the aim that both sampled successes advanced
       through before solve_ik accepted a pose,
    2. the two tilted approaches that shorten the wrist's horizontal reach when
       the straight seat sits at the documented 0.78-0.80 m limit,
    3. the vertical offsets of the aim,
    4. the wider tilted offsets, the other arm, and finally the knob/face lattice.

    Building this ladder costs no IK query: solve_ik is only spent on a real seat
    attempt, and a refused wrist problem is remembered instead of being re-asked.
    """
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    order = []
    for lateral in GEO_LATERAL_M:
        order.append((0.0, float(lateral), 0.0, int(want_arm)))
    for tilt in (TILT_DEGS[0], TILT_DEGS[1]):
        order.append((float(tilt), 0.0, 0.0, int(want_arm)))
    for vertical in GEO_VERTICAL_M[1:]:
        for lateral in GEO_LATERAL_M[:3]:
            order.append((0.0, float(lateral), float(vertical), int(want_arm)))
    for tilt in (TILT_DEGS[0], TILT_DEGS[1]):
        for lateral in (0.035, -0.035):
            order.append((float(tilt), float(lateral), 0.0, int(want_arm)))
    order.append((0.0, 0.0, 0.0, other_arm(want_arm)))
    plans = []
    for tilt, lateral, vertical, arm in order:
        point = (base_aim + t_axis * lateral
                 + np.array([0.0, 0.0, float(vertical)]))
        plans.append(contact_plan(point, n_out, t_axis, arm, 0.006, tilt,
                                  kind="handle",
                                  source="geo lat%+0.3f z%+0.3f tilt%+0.0f a%d"
                                         % (lateral, vertical, tilt, arm)))
    plans.extend(lattice(frame, aim, want_arm, 0.0, handle_source))
    return plans


def grip_round(entries, frame, prompt, baseline, bxy, tried, tag, budget):
    """Seat and pull through DISTINCT seat plans; returns probes acted on."""
    acted = 0
    for plan in entries:
        if acted >= int(budget):
            log("%s: this round's probe budget is spent" % tag)
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        if MOVE_BUDGET[0] <= 0:
            log("%s: no joint-move budget left" % tag)
            break
        if any(same_probe(plan, old) for old in tried):
            log("%s: seat at %s repeats an already rejected wrist problem; skipped"
                % (tag, np.round(np.asarray(plan["target"], dtype=float), 3)))
            continue
        tried.append(plan)
        acted += 1
        label = "%s-p%d[%s]" % (tag, len(tried), plan["source"])
        log("%s: arm %d, aim %s, %.3f m behind the measured face, seat target %s, "
            "tilt %+.0f deg"
            % (label, int(plan["arm"]),
               np.round(np.asarray(plan["aim"], dtype=float), 3),
               float(plan["depth"]),
               np.round(np.asarray(plan["target"], dtype=float), 3),
               float(plan["tilt_deg"])))
        try:
            seated = seat(plan, label)
        except Exception as exc:  # noqa: BLE001 - one probe must not end the run
            log("%s: seat raised %r" % (label, exc))
            seated = None
        if seated is None:
            log("%s: probe rejected by the measured residual; the next DISTINCT "
                "probe is tried" % label)
            continue
        RESULT["attempts"] = int(RESULT["attempts"]) + 1
        if seated["empty"]:
            log("%s: both pads closed on air; this aim is not on the part" % label)
            continue
        previous = float(RESULT["measured_m"])
        pull(plan, frame, prompt, baseline, label, bxy)
        call(label + "-reopen", open_gripper, plan["arm"])
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            return acted
        gained = float(RESULT["measured_m"]) - previous
        if gained >= MIN_ANY_GAIN_M:
            log("%s: measured travel %.3f m; the drawer will be re-aimed"
                % (label, float(RESULT["measured_m"])))
            return acted
        log("%s: the drawer front did not follow this grip (%.3f m)" % (label, gained))
    return acted


# ------------------------------------------------- measured seat admissibility
def seat_support(points, seat):
    """How many measured points sit within the published support radius.

    A seat that IS a measured point counts itself: the recorded comparison is "at
    most three measured points within 0.02 m" for the seats that sat 50-90 mm below
    the measured knob front against "at least four" for every seat of a successful
    pull, and on the recorded sparse captures one knob front is four points inside
    20 mm of each other while each off-part seat is alone.
    """
    if points is None:
        return None
    try:
        pts = np.asarray(points, dtype=float).reshape(-1, 3)
    except Exception:
        return None
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) == 0:
        return None
    probe = np.asarray(seat, dtype=float).reshape(3)
    delta = pts - probe
    distance = np.sqrt((delta * delta).sum(axis=1))
    return int(np.count_nonzero(distance <= SEAT_SUPPORT_RADIUS_M))


def admissible_seat(points, seat, label):
    """Is this contact on the part the capture actually measured?

    Two published quantities decide, and nothing else: the number of measured points
    within 20 mm (a supported contact needs at least four, counting the seat itself
    when it is a measured point, which is what the recorded "at most three" versus
    "at least four" comparison counts) and containment in the measured band along the
    drawer axis (the recorded off-part seats sat 50-90 mm below it).  A capture that
    cannot judge a seat is NOT a pass: without measured points the seat is not
    admissible and the caller falls back to its own geometry.
    """
    if seat is None:
        return False
    try:
        probe = np.asarray(seat, dtype=float).reshape(3)
    except Exception:
        return False
    if not np.all(np.isfinite(probe)):
        return False
    support = seat_support(points, probe)
    if support is None:
        log("%s: no measured capture to judge the seat; it is NOT admitted" % label)
        return False
    if support < SEAT_MIN_SUPPORT:
        log("%s: seat %s carries only %d measured point(s) within %.3f m; "
            "an off-part seat is rejected before any query or move"
            % (label, np.round(probe, 3), support, SEAT_SUPPORT_RADIUS_M))
        return False
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    z_lo = float(np.min(pts[:, 2]))
    z_hi = float(np.max(pts[:, 2]))
    if not (z_lo - SEAT_Z_PAD_M <= float(probe[2]) <= z_hi + SEAT_Z_PAD_M):
        log("%s: seat z %.3f lies outside the measured band %.3f..%.3f by more "
            "than %.3f m; rejected" % (label, float(probe[2]), z_lo, z_hi,
                                       SEAT_Z_PAD_M))
        return False
    log("%s: seat %s admitted with %d measured point(s) within %.3f m"
        % (label, np.round(probe, 3), support, SEAT_SUPPORT_RADIUS_M))
    return True


def candidate_entries(output, base, arm, index_offset=0, points=None):
    """Consume one probe-ladder output branch; [] is an explicit abstention."""
    if not isinstance(output, dict):
        log("probe ladder: normal branch is not an object; treated as abstention")
        return []
    probes = output.get("probes")
    normal = output.get("outward_normal_world")
    reason = output.get("reason")
    if not isinstance(probes, list) or not probes:
        log("probe ladder abstained (probes=%r, normal=%r, reason=%r)"
            % (probes, normal, reason))
        return []
    entries = []
    for index, item in enumerate(probes[:4]):
        if not isinstance(item, dict):
            log("probe ladder probe %d: not an object; skipped" % index)
            continue
        position = vec(item.get("position_world"), 3)
        quat_xyzw = vec(item.get("quaternion_xyzw"), 4)
        if position is None or quat_xyzw is None:
            log("probe ladder probe %d: non-finite point/rotation; skipped" % index)
            continue
        q_wxyz = quat_xyzw_to_wxyz(quat_xyzw)
        if q_wxyz is None:
            log("probe ladder probe %d: not a finite rotation; skipped" % index)
            continue
        reconciled = reconcile_probe(q_wxyz, position, base)
        if reconciled is None:
            log("probe ladder probe %d: rotation unusable; skipped" % index)
            continue
        q_wxyz, flipped = reconciled
        plan = probe_entry(position, q_wxyz, arm,
                           "ladder%d" % (index_offset + index + 1))
        if plan is None:
            continue
        if not admissible_seat(points, position,
                               "ladder%d" % (index_offset + index + 1)):
            log("probe ladder probe %d: the measured contact is not admissible; no "
                "IK query or move is spent on it" % index)
            continue
        entries.append(plan)
        log("probe ladder probe %d: world %s, approach %s%s"
            % (index, np.round(position, 3),
               np.round(-np.asarray(plan["n"], dtype=float), 3),
               ", declared sign flipped toward the base" if flipped else ""))
    log("probe ladder: %d usable probe(s) from %d, declared normal %s, reason %r"
        % (len(entries), len(probes), normal, reason))
    return entries


def candidate_grip_round(raw, frame, prompt, baseline, bxy, base, arm, tried, tag):
    """One grip round driven by the frozen probe-ladder tools.

    The sparse-capture ladder (trial_w04_p01) heads the round; the roll-
    diversified revision (trial_w03_p01) and the previous revision
    (trial_w02_p01) follow in that order, and the inherited alias (trial_w01_p01)
    answers after them.  Their contact probes are consumed inside ONE effect scope
    that also covers the real seat/pull actions they cause, so each output, the
    accept/reject decision and the resulting motion stay one effect interval.
    Each alias is asked only when the previous one returns no usable DISTINCT
    probe, and the measured geometric ladder keeps driving afterwards.

    A ladder is a contact proposal, never a success: the pads, the measured seat
    residual and the measured drawer-front travel decide, and a probe whose wrist
    problem was already rejected is never re-issued.
    """
    if not USE_CANDIDATE:
        return 0
    tools = TOOLS[0]
    if tools is None or not isinstance(raw, dict):
        log("%s: no generated-tool runtime or capture; the geometric ladder drives"
            % tag)
        return 0
    context = raw.get("context")
    if context is None:
        log("%s: the capture has no recorded public context; the geometric ladder "
            "drives" % tag)
        return 0
    inputs = ladder_inputs(raw)
    legacy_inputs = legacy_ladder_inputs(raw)
    cap_points = raw.get("pts") if isinstance(raw, dict) else None
    if inputs is None and legacy_inputs is None:
        log("%s: the captured get_object_pose fields are unusable; the geometric "
            "ladder drives" % tag)
        return 0
    try:
        with tools.effect(context) as scope:
            entries = []
            if inputs is not None:
                for alias in LADDER_CHAIN:
                    output = None
                    try:
                        output = scope.call(alias, inputs=inputs)
                    except Exception as exc:  # noqa: BLE001 - a refusal is evidence
                        log("%s: the %s ladder call was refused (%r)"
                            % (tag, alias, exc))
                    entries = candidate_entries(output, base, arm, len(tried),
                                                points=cap_points)
                    if entries:
                        break
                    log("%s: %s returned no usable DISTINCT probe; the next ladder "
                        "source is asked" % (tag, alias))
            else:
                log("%s: no usable capture metadata for the revised ladder input; "
                    "the inherited ladder is asked" % tag)
            if not entries and legacy_inputs is not None:
                legacy = None
                try:
                    legacy = scope.call(LEGACY_ALIAS, inputs=legacy_inputs)
                except Exception as exc:  # noqa: BLE001
                    log("%s: the inherited ladder call was refused (%r)"
                        % (tag, exc))
                if legacy is not None:
                    entries = candidate_entries(legacy, base, arm, len(tried),
                                                points=cap_points)
            if not entries:
                log("%s: neither ladder tool returned a usable DISTINCT probe; the "
                    "geometric ladder drives this round" % tag)
                return 0
            return grip_round(entries, frame, prompt, baseline, bxy, tried,
                              tag + "-ladder", CANDIDATE_PROBES_PER_ROUND)
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence, not a crash
        log("%s: probe-ladder round raised %r; the geometric ladder continues"
            % (tag, exc))
        return 0


# ------------------------------- ranked measured-seat decision (trial_w05_p01)
RANKED_SEAT = [None]   # the admitted ranked seat of the current round, if any


def seat_inputs(raw):
    """Frozen explicit input of ONE capture for the ranked-seat decision.

    The offered contract names exactly three fields and declares its own
    applicability: 5..400 finite measured points spanning at most 0.30 m on every
    world axis, with the partial-view OBB centre and WXYZ quaternion of the same
    public get_object_pose return.  A capture outside that is not presented at all -
    no field is invented and no default replaces a missing one.
    """
    if not isinstance(raw, dict):
        return None
    try:
        points = np.ascontiguousarray(
            np.asarray(raw.get("pts"), dtype=np.float64).reshape(-1, 3))
    except Exception:
        return None
    points = points[np.all(np.isfinite(points), axis=1)]
    centre = vec(raw.get("pos"), 3)
    quat = vec(raw.get("quat"), 4)
    if centre is None or quat is None or not np.any(quat):
        return None
    if not (5 <= len(points) <= 400):
        log("seat decision: %d measured point(s) is outside the declared 5..400 "
            "applicability" % len(points))
        return None
    spread = float(np.max(np.ptp(points, axis=0)))
    if spread > 0.30:
        log("seat decision: the capture spans %.3f m, above the declared 0.30 m "
            "applicability" % spread)
        return None
    return {"points_world": points,
            "obb_center_world": np.ascontiguousarray(centre, dtype=np.float64),
            "obb_quaternion_wxyz": np.ascontiguousarray(quat, dtype=np.float64)}


def seat_entries(output, raw, frame, arm, aim, offset=0):
    """Consume the ranked-seat branch; [] is an explicit abstention.

    The offered contract declares no rejection branch, so a missing, null or
    unusable payload means "no ranked seat in this view" and hands the round to the
    declared ladder chain and to the measured geometric ladder.  Row 0 is the seat to
    commit to now and rows 1..2 are the ordered retries of the same pull; every row is
    re-checked against the capture this caller holds, and the approach orientation is
    the caller's own measured panel frame because the contract returns positions
    only.
    """
    if not isinstance(output, dict):
        log("seat decision: the branch is not an object; treated as no ranked seat")
        return []
    rows_raw = output.get("seats_world")
    reason = output.get("reason")
    if rows_raw is None:
        log("seat decision: seats_world is missing; treated as no ranked seat")
        return []
    try:
        rows = np.asarray(rows_raw, dtype=float).reshape(-1, 3)
    except Exception:
        log("seat decision: seats_world is not a (K,3) array; treated as no ranked "
            "seat")
        return []
    if len(rows) == 0 or not np.all(np.isfinite(rows)):
        log("seat decision: seats_world holds no finite row; treated as no ranked "
            "seat")
        return []
    if frame is None:
        log("seat decision: no measured panel frame for the approach orientation")
        return []
    log("seat decision: %d ranked seat(s); reason %r" % (len(rows), reason))
    points = None if not isinstance(raw, dict) else raw.get("pts")
    aim_vec = None if aim is None else np.asarray(aim, dtype=float).reshape(3)
    entries = []
    for index in range(min(len(rows), 3)):
        row = rows[index]
        label = "ranked%d" % (offset + index + 1)
        if aim_vec is not None:
            gap = float(np.linalg.norm(np.asarray(row, dtype=float).reshape(3) - aim_vec))
            if gap > SEAT_AIM_TOL_M:
                log("%s: seat %s is %.3f m from the aim; it is another part and is "
                    "not committed to" % (label, np.round(row, 3), gap))
                continue
        if not admissible_seat(points, row, label):
            continue
        plan = contact_plan(row, frame["n"], frame["t"], arm, SEAT_DEPTH_M, 0.0,
                            kind="seat", source="ranked%d" % (index + 1))
        entries.append(plan)
        if RANKED_SEAT[0] is None:
            RANKED_SEAT[0] = np.asarray(row, dtype=float).reshape(3).copy()
        log("%s: committed contact %s, %.3f m behind the measured surface, wrist "
            "from the measured panel frame, tilt %+.0f deg"
            % (label, np.round(np.asarray(plan["aim"], dtype=float), 3),
               float(plan["depth"]), float(plan["tilt_deg"])))
    log("seat decision: %d admissible ranked seat(s) from %d row(s)"
        % (len(entries), len(rows)))
    return entries

# --------------------------- end ranked measured-seat decision (trial_w05_p01)


def seat_round(raw, frame, prompt, baseline, bxy, arm, aim, tried, tag):
    """One grip round driven by the frozen ranked measured-seat decision.

    The decision, its output and the real seat/pull actions it causes stay inside
    ONE effect scope.  A refusal, an unusable payload or an inadmissible seat is
    evidence, not success: the round then hands over to the declared ladder chain
    and to the measured geometric ladder.
    """
    if not USE_SEAT_DECISION:
        return 0
    tools = TOOLS[0]
    if tools is None or not isinstance(raw, dict):
        log("%s: no generated-tool runtime or capture; the measured geometric "
            "ladder drives" % tag)
        return 0
    context = raw.get("context")
    if context is None:
        log("%s: the capture has no recorded public context; the measured "
            "geometric ladder drives" % tag)
        return 0
    inputs = seat_inputs(raw)
    if inputs is None:
        log("%s: the capture is outside the seat decision's declared applicability; "
            "the declared ladder chain drives this round" % tag)
        return 0
    try:
        with tools.effect(context) as scope:
            output = None
            try:
                output = scope.call(SEAT_ALIAS, inputs=inputs)
            except Exception as exc:  # noqa: BLE001 - a refusal is evidence
                log("%s: the %s seat call was refused (%r); the declared ladder "
                    "chain drives this round" % (tag, SEAT_ALIAS, exc))
            entries = seat_entries(output, raw, frame, arm, aim, len(tried))
            if not entries:
                log("%s: the ranked-seat decision named no admissible measured "
                    "seat; the declared ladder chain drives this round" % tag)
                return 0
            return grip_round(entries, frame, prompt, baseline, bxy, tried,
                              tag + "-seat", SEAT_PROBES_PER_ROUND)
    except Exception as exc:  # noqa: BLE001 - a tool error is evidence, not a crash
        log("%s: the ranked-seat round raised %r; the declared ladder chain "
            "continues" % (tag, exc))
        return 0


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


def run():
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

    handle_raw = None
    handle_source = None
    found = locate_handle(frame, rgb)
    if found is not None:
        aim = np.asarray(found["aim"], dtype=float).reshape(3)
        handle_source = found.get("source")
        handle_raw = found.get("raw")
        RESULT["handle_source"] = handle_source
        log("knob aim %s (source %s, %s m base radius)"
            % (np.round(aim, 3), handle_source,
               "n/a" if horizontal_radius(base, aim) is None
               else "%.3f" % horizontal_radius(base, aim)))
    else:
        log("no knob localized in the initial view; the drawer front is the aim")
        aim = face_point(frame)
    if aim is None:
        log("no aim available; ending without motion")
        return

    arm = preferred_arm(base, aim)
    plans = lattice(frame, aim, arm, 0.0, handle_source)
    base = approach(base, aim, probe=lambda: probe_plan(plans[0]), tag="nav")
    RESULT["radius_m"] = horizontal_radius(base, aim)
    log("approach done after %d base call(s); reach_ok=%s, aim at a %s m radius"
        % (int(RESULT["nav_calls"]), RESULT["reach_ok"],
           None if RESULT["radius_m"] is None else "%.3f" % RESULT["radius_m"]))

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
            log("knob re-measured %s (%.3f m from the parked estimate); using the "
                "midpoint %s" % (np.round(measured, 3), delta, np.round(aim, 3)))
        else:
            aim = measured
            log("knob re-measured %s (%.3f m from the parked estimate); using the "
                "closer estimate" % (np.round(measured, 3), delta))
        handle_source = found.get("source")
        RESULT["handle_source"] = handle_source
        if found.get("raw") is not None:
            handle_raw = found["raw"]
    else:
        log("knob not re-measured from the new standoff; keeping %s"
            % np.round(aim, 3))

    ladder = ladder_entries(frame, aim, handle_source, arm)
    if not ladder:
        log("no grip plan could be built; ending")
        RESULT["notes"].append("no plan")
        return
    log("seat ladder: %d measured plans, the first %d are distinct lateral "
        "offsets of the aim" % (len(ladder), len(GEO_LATERAL_M)))

    baseline = measure_front(frame, prompt, bxy)
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    tried = []
    for round_index in range(MAX_ROUNDS):
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        tag = "round%d" % (round_index + 1)
        ROUND_ID[0] = int(round_index + 1)
        raw_now = handle_raw
        if raw_now is None and frame.get("raw") is not None:
            # no knob capture: a compact drawer-front patch is the same kind of
            # contact surface, a wide panel cloud is not worth a face probe
            panel_raw = frame["raw"]
            try:
                span = float(np.max(np.ptp(np.asarray(panel_raw.get("pts"),
                                                      dtype=float), axis=0)))
            except Exception:
                span = float("inf")
            if span <= 0.15:
                raw_now = panel_raw
                log("%s: no knob capture; the compact %.3f m drawer-front patch "
                    "is the ladder surface" % (tag, span))
        RANKED_SEAT[0] = None
        acted = 0
        if USE_SEAT_DECISION and raw_now is not None:
            acted += seat_round(raw_now, frame, prompt, baseline, bxy, arm, aim,
                                tried, tag)
        if raw_now is None:
            log("%s: no recorded get_object_pose capture for a generated tool; "
                "the measured geometric ladder drives this round" % tag)
        elif acted == 0 and USE_CANDIDATE:
            acted += candidate_grip_round(raw_now, frame, prompt, baseline, bxy,
                                          base, arm, tried, tag)
        elif acted > 0:
            log("%s: the ranked-seat decision already produced this round's seat; "
                "the measured geometric ladder follows" % tag)
        elif not USE_CANDIDATE:
            log("%s: no declared ladder source is enabled; the measured geometric "
                "ladder drives this round" % tag)
        log("%s: %d ranked/ladder probe(s) acted on; the measured geometric ladder "
            "continues" % (tag, int(acted)))
        geo_anchor = aim
        if USE_SEAT_AIM and RANKED_SEAT[0] is not None:
            ranked = np.asarray(RANKED_SEAT[0], dtype=float).reshape(3)
            shift = float(np.linalg.norm(ranked
                                         - np.asarray(aim, dtype=float).reshape(3)))
            geo_anchor = ranked
            log("%s: the geometric ladder is anchored on the ranked measured "
                "contact %s (%.3f m from the masked aim %s)"
                % (tag, np.round(ranked, 3), shift,
                   np.round(np.asarray(aim, dtype=float), 3)))
        remaining = int(GEO_PROBES_PER_ROUND)
        if motion_ok() and elapsed() <= T_SEAT_END:
            entries = ladder_entries(frame, geo_anchor, handle_source, arm)
            grip_round(entries, frame, prompt, baseline, bxy, tried,
                       tag + "-geo", remaining)
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            log("measured travel %.3f m reached the open target"
                % float(RESULT["measured_m"]))
            break
        if not motion_ok() or elapsed() > T_SEAT_END:
            break
        call(tag + "-reopen", open_gripper, arm)
        rgb, _depth = observe()
        fresh = relocalize(frame, base_xyz())
        if fresh is not frame:
            frame = fresh
            prompt = frame["prompt"]
        found = locate_handle(frame, rgb) if rgb is not None else None
        if found is not None:
            aim = np.asarray(found["aim"], dtype=float).reshape(3)
            handle_source = found.get("source")
            RESULT["handle_source"] = handle_source
            if found.get("raw") is not None:
                handle_raw = found["raw"]
            log("knob re-measured at %s (source %s) after %d round(s)"
                % (np.round(aim, 3), handle_source, round_index + 1))
        base = base_frame()

    RESULT["opened_m"] = float(RESULT["measured_m"])
    log("RESULT %s" % RESULT)


def run_task(public, tools):
    """Entry point: bind the episode interfaces and run the drawer policy."""
    global T0
    API[0] = public
    TOOLS[0] = tools
    T0 = time.time()
    HALT[0] = False
    SOLVED.clear()
    REJECTED.clear()
    IK_BUDGET[0] = 18
    MOVE_BUDGET[0] = 26
    CART_BUDGET[0] = 12
    CART_ROUND[0] = 0
    CART_ROUND[1] = 0
    ROUND_ID[0] = 0
    RESULT.update({"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
                   "attempts": 0, "measurements": 0, "handle_source": None,
                   "nav_calls": 0, "radius_m": None, "reach_ok": False,
                   "tilt_deg": None})
    RESULT["notes"] = []
    try:
        run()
    except Exception:  # never let a policy error fail the episode outright
        log("policy raised:\n%s" % traceback.format_exc())
        RESULT["notes"].append("exception")
    finally:
        RESULT["seconds"] = round(elapsed(), 2)
        log("END %s" % RESULT)
    return dict(RESULT)

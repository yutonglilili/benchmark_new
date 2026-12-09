"""Lift2 policy: pull open the drawer of the white bedside table.

Strategy variant: band-centre bias 20 deg, +5 deg per rejected round.
Docking ladder: +20 deg at 0.520 m, then +25 deg at 0.470 m, then +30 deg at 0.470 m (3 docking rounds, 7 probes).

Evidence base (round-3 traces of the incumbent program dfd34a02, 3/12 success):

  * Perception was never the blocker: the drawer front localised and a
    knob-sized aim was found on every recorded seed.  The pull machinery was
    never the blocker either: whenever a grip was seated, short joint-space
    drag segments moved the drawer front and the measured travel accumulated
    (move_to_joint_positions returning False does not mean the drawer stalled).
  * The single blocking step was the arm-side solve_ik for the SEAT point.
    Every solve_ik request in those traces was re-expressed in the base frame
    (requested position minus the measured base position, and the requested
    hand x axis -- the approach axis -- dotted with the measured base axes).
    Two quantities separate the outcomes:
      - the requested hand yaw in the base frame: the three successful seeds
        solved at +12.5, +15.6 and +22.4 deg; every rejected request was at
        +11.6 deg or less (values from -5.8 to +11.6 deg, nine seeds).  The
        requested approach direction itself is always the drawer outward
        normal, so this angle is nothing but the base heading offset from the
        drawer normal: the failures are the seeds whose base happened to stand
        square to the drawer.
      - the planar base->target radius matters much less: the same seed swept
        the radius from 0.63 m down to 0.47 m while the hand yaw stayed at
        -1.8 deg and EVERY request was still rejected, while the successful
        seeds solved at 0.51-0.56 m.  Creeping closer alone does not help.
  * The incumbent's docking loop aimed the base +X straight at the drawer
    normal (heading offset 0), so the hand yaw it produced was whatever the
    seed's initial yaw left over, and the reach search could only answer a
    rejected probe with a shorter radius.  Both successful geometries were
    therefore luck of the seed.

This policy fixes exactly that: the base is docked to an explicit
(radius, heading-offset) goal measured in the drawer frame, so that the hand
yaw in the base frame lands inside the observed solved band; the read-only IK
probe decides, and a rejected probe changes the heading offset first (and the
standoff second) instead of ending the reach search.  A probe whose predicted
hand yaw is still below the observed solved band is not spent -- the base is
re-docked with more offset instead.  The grip and drag machinery is the
incumbent's, including measured-travel-only credit and the pad-contact gates.

Nothing here is seed specific: every number comes from public observations and
every command is the result of a read-only probe or a measured residual.
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

# ------------------------------------------------------------------ variant
CONFIG = {
    "name": "band-centre bias 20 deg, +5 deg per rejected round",
    # docking goal: base->aim planar radius (m) and base heading offset from
    # the drawer normal (deg).  A positive offset turns the base about the aim
    # so that the aim sits on the base +Y side, which makes the hand x axis
    # (the approach axis, always the drawer outward normal) point +bias_deg off
    # the base +X axis -- i.e. it sets the hand yaw in the base frame that the
    # recorded solve_ik requests solved with (+12.5 to +22.4 deg).
    "target_radius": 0.52,
    "bias_deg": 20.0,
    "min_radius": 0.47,
    "creep_step": 0.05,
    "bias_step_deg": 5.0,
    "max_bias_deg": 30.0,
    "rounds": 3,
    "probe_cap": 7,
    # a probe is only spent when the achieved hand yaw reaches this band; a
    # dock that fell short is re-aimed with more offset instead.
    "yaw_floor_deg": 12.0,
    # extra plans tried at the last standoff once the straight plan is rejected
    "last_round_tangential_m": 0.018,
    "last_round_tilt_deg": 20.0,
}

T0 = time.time()
HALT = [False]
API = {}
RESULT = {"variant": CONFIG["name"], "opened_m": 0.0, "measured_m": 0.0,
          "commanded_m": 0.0, "attempts": 0, "plan_tries": 0,
          "measurements": 0, "handle_source": None, "nav_calls": 0,
          "probes": 0, "radius_m": None, "bias_deg": None,
          "hand_yaw_deg": None, "reach_ok": False,
          "tilt_deg": None, "notes": []}

# ------------------------------------------------------------------ budgets
T_NAV_END = 92.0
T_SEAT_END = 168.0
T_PULL_END = 206.0
T_HARD_END = 232.0
IK_BUDGET = [18]
MOVE_BUDGET = [30]
NAV_BUDGET = [10]

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060
KNOB_SEATS = ((0.000, 0.006), (0.018, 0.006), (-0.018, 0.006),
              (0.000, 0.016), (0.018, 0.016), (-0.018, 0.016))
FACE_SEAT_DEPTHS_M = (0.004,)
TILT_DEGS = (20.0, -20.0, 32.0, -32.0)
PREGRASP_TOL_M = 0.035
SEAT_TOL_M = 0.030
MAX_SEAT_TOL_M = 0.050
PULL_TOL_M = 0.020
NAV_STEP_MAX = 0.28
NAV_LAT_MAX = 0.24
NAV_YAW_MAX = 0.30
NAV_POS_DONE = 0.012
NAV_YAW_DONE = 0.035
NAV_STAGNANT_M = 0.015
MAX_CALLS_PER_DOCK = 4

# ------------------------------------------------------------------- the pull
MAX_ATTEMPTS = 2
MAX_PLAN_TRIES = 4
STEP_LEN_M = 0.040
FIRST_STEP_M = 0.030
RETRY_STEP_M = 0.025
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015
PULL_JOINT_GUARD_RAD = 0.60
OPEN_TARGET_M = 0.135
MIN_ANY_GAIN_M = 0.005
EMPTY_GRIP_RAD = 0.004
OPEN_FINGER_RAD = 0.040

PANEL_PROMPTS = ("drawer", "nightstand drawer", "white drawer",
                 "white bedside table", "bedside table", "nightstand", "table")
HANDLE_PROMPTS = ("drawer knob", "drawer handle", "white drawer knob",
                  "drawer pull", "knob", "handle")
MOLMO_PROMPTS = ("the drawer knob of the white bedside table",
                 "the small handle on the front of the white drawer",
                 "the knob on the drawer")

NEEDED = ("get_env_observation", "get_robot_position", "get_object_pose",
          "point_prompt_molmo", "segment_sam3_point_prompt", "solve_ik",
          "move_to_joint_positions", "open_gripper", "close_gripper",
          "check_object_in_hand", "get_current_joint_positions",
          "get_current_eef_pose", "navigate_relative")
# Without these there is no way to see the drawer or move the base/arm; the
# vision-prompt helpers are only a fallback path, so they are bound when they
# exist and skipped when they do not.
REQUIRED = ("get_env_observation", "get_robot_position", "get_object_pose",
            "solve_ik", "move_to_joint_positions", "open_gripper",
            "close_gripper", "check_object_in_hand",
            "get_current_joint_positions", "get_current_eef_pose",
            "navigate_relative")

# ------------------------------------------------------------------ plumbing
def log(message):
    print("[%7.2f] %s" % (time.time() - T0, message), flush=True)


def elapsed():
    return time.time() - T0


def bind_api(public):
    """Bind the exact public API methods this policy calls.

    The public methods arrive through the ``public`` argument of run_task; they
    are never injected into module globals, so every helper below reaches them
    through this table.  A missing vision-prompt helper only closes that one
    fallback; a missing motion/observation method ends the run without motion.
    """
    missing = []
    for name in NEEDED:
        fn = getattr(public, name, None)
        if fn is None:
            missing.append(name)
        else:
            API[name] = fn
    absent = [name for name in REQUIRED if name not in API]
    if missing:
        log("public API does not provide %s" % (missing,))
    if absent:
        log("public API is missing %s; ending without motion" % (absent,))
        return False
    return True


def call(label, name, *args, **kwargs):
    """Invoke one public tool; a tool error becomes evidence, never a crash."""
    fn = API.get(name)
    if fn is None:
        log("%s: %s is not available" % (label, name))
        return None
    if HALT[0]:
        log("%s: skipped, the episode has already terminated" % label)
        return None
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001 - tool errors are evidence
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            HALT[0] = True
            log("%s: the episode is already terminated (%s)" % (label, text))
        else:
            log("%s raised %s" % (label, text[:240]))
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
    if not out or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    try:
        rotation = Rot.from_quat(quat).as_matrix()
    except Exception:  # noqa: BLE001
        return None
    yaw_vec = vec(out[2]) if len(out) > 2 else None
    yaw = None
    if yaw_vec is not None and yaw_vec.size >= 1:
        yaw = float(yaw_vec[0])
    else:
        yaw = float(np.arctan2(rotation[1, 0], rotation[0, 0]))
    return {"pos": pos, "rotation": rotation, "yaw": yaw}


def base_xyz():
    frame = base_frame()
    return None if frame is None else as_point3(frame["pos"])


def tcp_now(arm):
    out = call("eef:arm%d" % arm, "get_current_eef_pose", arm)
    if not out or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def fingers(arm):
    out = call("joints", "get_current_joint_positions")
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
    if not result or len(result) < 5 or result[0] is None:
        log("%s: no confident detection" % label)
        return None
    if result[3] is None:
        log("%s: no point cloud" % label)
        return None
    try:
        pts = np.asarray(result[3], dtype=float).reshape(-1, 3)
    except Exception:  # noqa: BLE001
        log("%s: cloud is not a point array" % label)
        return None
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
    out = call("pose:%s" % tag, "get_object_pose", prompt, True)
    return cloud_of(out, tag, min_pts=min_pts, max_span=max_span)


def masked_cloud(mask, label, min_pts=4, max_span=None):
    out = call("pose:%s" % label, "get_object_pose", label, True, None, mask)
    return cloud_of(out, label, min_pts=min_pts, max_span=max_span)


def front_frame(points, bxy):
    """Front-face frame: n outward toward the robot, t tangential, plus extents."""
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
                if abs(float(normal[2])) < 0.45 and float(normal @ n_out) > 0.80:
                    normal[2] = 0.0
                    normal = normal / max(float(np.linalg.norm(normal)), 1e-9)
                    n_out = normal
            except Exception:  # noqa: BLE001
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
        log("panel %r: %d pts, base distance %.3f m, front z %.3f..%.3f, "
            "tangential span %.3f m"
            % (prompt, len(got["pts"]), distance, frame["z_lo"],
               frame["z_hi"], frame["span_t"]))
        return frame
    return None


def band_face(points, n_out, t_axis):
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
        log("handle candidate outside the drawer band: tang %+0.3f z %.3f"
            % (tang, z))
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
    out = call("sam3-point:%s" % (point,), "segment_sam3_point_prompt", rgb,
               point)
    if not out:
        return []
    ranked = sorted(out, key=lambda item: float(item.get("score", 0.0)),
                    reverse=True)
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


def handle_ladder(frame, rgb):
    if frame is None:
        return None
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
                found = measured_face(frame, got["pts"],
                                      "handle[box%d@molmo]" % radius)
                if found is not None:
                    found["source"] = "molmo-box%d" % radius
                    return found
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


def locate_handle(frame, rgb):
    if frame is None:
        return None
    try:
        return handle_ladder(frame, rgb)
    except Exception as exc:  # noqa: BLE001 - perception errors are evidence
        log("handle ladder failed (%r); using the drawer front face" % (exc,))
        return None


# -------------------------------------------------------------------- frames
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


def planar_geometry(base, anchor):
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


def hand_yaw_deg(plan, base):
    """Yaw of the requested hand x axis (approach axis) in the base frame.

    The recorded solve_ik requests that solved sat at +12.5..+22.4 deg here and
    every rejected request sat at +11.6 deg or below, so this is the quantity
    the docking loop steers.  Both base x and base y are taken from the measured
    base rotation matrix, which keeps the angle independent of the small base
    roll that the reported yaw scalar does not contain.
    """
    if plan is None or base is None:
        return None
    axis = Rot.from_quat(np.asarray(plan["q_wxyz"], dtype=float)[[1, 2, 3, 0]]
                         ).as_matrix()[:, 0]
    rotation = np.asarray(base["rotation"], dtype=float)
    return float(np.degrees(np.arctan2(float(axis @ rotation[:, 1]),
                                       float(axis @ rotation[:, 0]))))


def clock_out():
    return elapsed() >= T_HARD_END


def motion_ok():
    return (not HALT[0]) and (not clock_out())


# -------------------------------------------------------------------- motion
SOLVED = {}


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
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


def ik_key(plan, target):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), float(point[0]), float(point[1]), float(point[2]),
            float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3]))


def ik_solve(plan, target, label):
    key = ik_key(plan, target)
    if key in SOLVED:
        log("%s: reusing the IK target solved at this standoff" % label)
        return SOLVED[key]
    if IK_BUDGET[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    IK_BUDGET[0] -= 1
    joints = call(label + "-ik", "solve_ik",
                  np.asarray(target, dtype=float).reshape(3), plan["q_wxyz"],
                  plan["arm"], include_lift=True)
    out = vec(joints, 20)
    if out is None:
        return None
    SOLVED[key] = out
    return out


def probe_seat(plan):
    """Read-only: does solve_ik accept the SEAT point at this standoff?"""
    if plan is None or not motion_ok():
        return False
    RESULT["probes"] = int(RESULT["probes"]) + 1
    return ik_solve(plan, plan["target"], "probe") is not None


def joint_step(plan, target, label, guard=None):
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
    moved = bool(call(label + "-move", "move_to_joint_positions",
                      target_joints, 40, 10))
    log("%s: joint move=%s" % (label, moved))
    return moved


def tcp_residual(arm, target):
    here = tcp_now(arm)
    if here is None:
        return None, None
    return float(np.linalg.norm(here["pos"]
                                - np.asarray(target, dtype=float).reshape(3))), here


def go_to(plan, target, label, tol, guard=None):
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


# ------------------------------------------------------------------ docking
def dock_goal(frame, aim, bias_deg, radius):
    """Base position + heading that put `aim` at +bias_deg on radius `radius`."""
    n_out = np.asarray(frame["n"], dtype=float)
    approach = np.array([-n_out[0], -n_out[1], 0.0], dtype=float)
    approach = approach / max(float(np.linalg.norm(approach)), 1e-9)
    phi = float(np.arctan2(approach[1], approach[0]))
    bias = np.deg2rad(float(bias_deg))
    yaw_goal = wrap_angle(phi - bias)
    world_angle = yaw_goal + bias
    direction = np.array([np.cos(world_angle), np.sin(world_angle), 0.0])
    goal_xy = np.array([aim[0] - radius * direction[0],
                        aim[1] - radius * direction[1]], dtype=float)
    return {"xy": goal_xy, "yaw": float(yaw_goal)}


def dock(base, frame, aim, bias_deg, radius, tag):
    """Drive the base to the requested (radius, heading offset) standoff."""
    calls = 0
    stagnant = 0
    while (calls < MAX_CALLS_PER_DOCK and NAV_BUDGET[0] > 0
           and elapsed() <= T_NAV_END and motion_ok()):
        if base is None:
            base = base_frame()
            if base is None:
                log("%s: no base pose; cannot dock" % tag)
                break
        goal = dock_goal(frame, aim, bias_deg, radius)
        delta = np.array([goal["xy"][0] - float(base["pos"][0]),
                          goal["xy"][1] - float(base["pos"][1])], dtype=float)
        local = np.asarray(base["rotation"], dtype=float)[:2, :2].T @ delta
        forward = float(local[0])
        lateral = float(local[1])
        dyaw = wrap_angle(goal["yaw"] - float(base["yaw"]))
        log("%s: standing off at %s m, heading offset %+.1f deg -> base error "
            "fwd %+.3f lat %+.3f yaw %+.3f"
            % (tag, None if planar_geometry(base, aim) is None
               else "%.3f" % planar_geometry(base, aim)["radius"],
               bias_deg, forward, lateral, dyaw))
        if (abs(forward) <= NAV_POS_DONE and abs(lateral) <= NAV_POS_DONE
                and abs(dyaw) <= NAV_YAW_DONE):
            log("%s: docked" % tag)
            break
        fwd_cmd = float(np.clip(forward, -NAV_STEP_MAX, NAV_STEP_MAX))
        lat_cmd = float(np.clip(lateral, -NAV_LAT_MAX, NAV_LAT_MAX))
        yaw_cmd = float(np.clip(dyaw, -NAV_YAW_MAX, NAV_YAW_MAX))
        label = "%s-nav%d" % (tag, calls + 1)
        before = np.asarray(base["pos"], dtype=float)
        result = call(label, "navigate_relative", forward_m=fwd_cmd,
                      lateral_m=lat_cmd, delta_yaw=yaw_cmd)
        calls += 1
        NAV_BUDGET[0] -= 1
        RESULT["nav_calls"] = int(RESULT["nav_calls"]) + 1
        after = base_frame()
        if after is None:
            log("%s: no base reading after the move; keeping the last pose"
                % label)
            break
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(f=%+.3f l=%+.3f y=%+.3f) -> success=%s, "
            "base moved %.3f m, turned %.2f rad"
            % (label, fwd_cmd, lat_cmd, yaw_cmd, ok, step, turned))
        base = after
        SOLVED.clear()
        if step >= NAV_STAGNANT_M or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            if stagnant >= 2:
                log("%s: the base will not move further; working from this "
                    "standoff" % tag)
                break
        if not ok and stagnant >= 1:
            break
    return base


# ------------------------------------------------------------------- plans
def lattice(frame, aim, arm, tilt_deg, source):
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    aim = np.asarray(aim, dtype=float).reshape(3)
    plans = []
    for offset, depth in KNOB_SEATS:
        plans.append(contact_plan(aim + t_axis * float(offset), n_out, t_axis,
                                  arm, float(depth), tilt_deg, kind="handle",
                                  source="%s t%+0.3f" % (source or "aim",
                                                         float(offset))))
    face = face_point(frame)
    if face is not None:
        for depth in FACE_SEAT_DEPTHS_M:
            plans.append(contact_plan(face, n_out, t_axis, arm, float(depth),
                                      tilt_deg, kind="face", source="panel-face"))
    return plans


def round_variants(frame, aim, arm, last_round):
    """Bounded (aim, arm, tilt) probe order for one docking round.

    The straight, perpendicular approach is always first: the recorded traces
    show its rejection was decided by the base heading, not by the pitch, so
    every extra probe is spent only at the final standoff.
    """
    variants = [(np.asarray(aim, dtype=float).reshape(3), int(arm), 0.0)]
    if not last_round or frame is None:
        return variants
    t_axis = np.asarray(frame["t"], dtype=float)
    offset = float(CONFIG["last_round_tangential_m"])
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    variants.append((base_aim + t_axis * offset, int(arm), 0.0))
    variants.append((base_aim - t_axis * offset, int(arm), 0.0))
    variants.append((base_aim, int(arm), float(CONFIG["last_round_tilt_deg"])))
    return variants


# -------------------------------------------------------------------- grip
def seat(plan, tag):
    arm = plan["arm"]
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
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
    closed = call(tag + "-close", "close_gripper", arm)
    held = call(tag + "-held", "check_object_in_hand", arm)
    pads = fingers(arm)
    empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
    two_sided = (pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
                 and float(np.min(pads)) > EMPTY_GRIP_RAD)
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, seat "
        "residual %.3f m, seat point %s, tilt %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, seat_err, np.round(target, 3), plan["tilt_deg"]))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "empty": empty,
            "seat_error": float(seat_err), "target": target}


def same_surface(fresh, reference, span_frac=1.50, z_frac=0.60, angle_deg=35.0):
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
    log("re-segmentation check: d_span %.0f%% d_z %.0f%% d_normal %.0f deg -> "
        "%s" % (100.0 * d_span, 100.0 * d_z, angle,
                "accept" if ok else "keep the pre-move model"))
    return ok


def measure_front(reference, prompt, bxy):
    got = pose_cloud(prompt, label="measure:%s" % prompt, min_pts=25,
                     max_span=1.60)
    if got is None:
        return None
    fresh = front_frame(got["pts"], bxy)
    if not same_surface(fresh, reference):
        return None
    return float(np.percentile(got["pts"] @ reference["n"], 90.0))


def pull(plan, reference, prompt, baseline, tag, bxy):
    """Short joint-space drag segments along the normal; measured travel only."""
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
        held = call("%s-held%d" % (tag, index + 1), "check_object_in_hand",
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
            RESULT["measurements"] = int(RESULT["measurements"]) + 1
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


# --------------------------------------------------------------------- main
def observe():
    out = call("observe", "get_env_observation")
    if out is None or len(out) < 2:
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
    fresh = locate_panel(prompts=PANEL_PROMPTS, bxy=bxy)
    if fresh is None:
        log("drawer front not re-localized; keeping the first frame")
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
    log("drawer front re-localized: %r, base distance %.3f m"
        % (fresh["prompt"], float(fresh["distance"])))
    return fresh


def round_goal(rnd):
    """(heading offset deg, standoff radius m) wanted at docking round `rnd`."""
    bias = min(float(CONFIG["max_bias_deg"]),
               float(CONFIG["bias_deg"]) + rnd * float(CONFIG["bias_step_deg"]))
    radius = max(float(CONFIG["min_radius"]),
                 float(CONFIG["target_radius"]) - rnd * float(CONFIG["creep_step"]))
    return bias, radius


def search_reach(base, frame, aims, arm, tag):
    """Dock to the configured (radius, heading offset), probe, adjust on reject.

    The recorded solve_ik requests solved only above ~+12 deg of hand yaw in
    the base frame, so the heading offset is the first knob and the standoff
    radius the second.  A dock that landed below the band does not spend a
    probe while a later round can still raise the offset; the last round always
    probes whatever was achieved, so a policy whose heading theory is wrong
    still gets a grip attempt.
    """
    rounds = max(1, int(CONFIG["rounds"]))
    chosen = None
    fallback = None
    for rnd in range(rounds):
        bias, radius = round_goal(rnd)
        next_bias, _next_radius = round_goal(min(rnd + 1, rounds - 1))
        last = rnd + 1 >= rounds
        base = dock(base, frame, aims[0], bias, radius, "%s-r%d" % (tag, rnd))
        if base is None:
            log("%s-r%d: no base pose; cannot dock" % (tag, rnd))
            break
        geo = planar_geometry(base, aims[0])
        RESULT["radius_m"] = None if geo is None else geo["radius"]
        RESULT["bias_deg"] = bias
        plans = lattice(frame, aims[0], arm, 0.0, RESULT["handle_source"])
        if not plans:
            log("%s-r%d: no seat plan; the drawer frame is unusable" % (tag, rnd))
            return base, None
        straight = plans[0]
        yaw = hand_yaw_deg(straight, base)
        RESULT["hand_yaw_deg"] = yaw
        log("%s-r%d: standoff radius %s m, wanted heading offset %+.1f deg, "
            "achieved hand yaw %s deg"
            % (tag, rnd, "n/a" if geo is None else "%.3f" % geo["radius"],
               bias, "n/a" if yaw is None else "%+.1f" % yaw))
        previous = fallback["yaw"] if fallback is not None else None
        if yaw is not None and (previous is None or float(previous) < yaw):
            fallback = {"plans": plans, "aim": aims[0], "arm": int(arm),
                        "tilt": 0.0, "yaw": yaw}
        elif fallback is None:
            fallback = {"plans": plans, "aim": aims[0], "arm": int(arm),
                        "tilt": 0.0, "yaw": yaw}
        can_raise = (not last) and (next_bias > bias + 1e-6)
        if (yaw is not None and yaw < float(CONFIG["yaw_floor_deg"])
                and can_raise):
            log("%s-r%d: hand yaw %.1f deg is below the %.1f deg band the "
                "recorded seats solved in; re-docking at %+.1f deg instead of "
                "buying a probe that this geometry predicts will be rejected"
                % (tag, rnd, yaw, float(CONFIG["yaw_floor_deg"]), next_bias))
            continue
        variants = round_variants(frame, aims[0], arm, last)
        for aim, probe_arm, tilt in variants:
            if int(RESULT["probes"]) >= int(CONFIG["probe_cap"]):
                log("%s: probe cap reached" % tag)
                break
            if elapsed() > T_SEAT_END or not motion_ok():
                break
            trial = lattice(frame, aim, probe_arm, tilt, RESULT["handle_source"])
            if not trial:
                continue
            plan = trial[0]
            if probe_seat(plan):
                log("%s: seat point accepted for arm %d tilt %+.0f deg, hand "
                    "yaw %s deg" % (tag, probe_arm, tilt,
                                    "n/a" if yaw is None else "%+.1f" % yaw))
                RESULT["reach_ok"] = True
                RESULT["tilt_deg"] = float(tilt)
                chosen = {"plans": trial, "aim": aim, "arm": probe_arm,
                          "tilt": float(tilt), "yaw": yaw}
                return base, chosen
            log("%s: seat point rejected for arm %d tilt %+.0f deg at hand "
                "yaw %s deg" % (tag, probe_arm, tilt,
                                "n/a" if yaw is None else "%+.1f" % yaw))
    log("%s: no probe accepted a seat at the tried (radius, heading) "
        "combinations; attempting the best measured geometry anyway" % tag)
    return base, fallback


def run(public):
    if not bind_api(public):
        log("cannot bind the public API; ending without motion")
        RESULT["notes"].append("api")
        return
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        RESULT["notes"].append("no observation")
        return
    base = base_frame()
    log("base pose %s" % (None if base is None
                          else np.round(base["pos"], 3)))
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        RESULT["notes"].append("no drawer front")
        return
    prompt = frame["prompt"]

    found = locate_handle(frame, rgb)
    aim0 = None
    if found is not None:
        aim0 = np.asarray(found["aim"], dtype=float).reshape(3)
        RESULT["handle_source"] = found.get("source")
        log("knob aim %s (source %s)"
            % (np.round(aim0, 3), RESULT["handle_source"]))
    else:
        log("no knob localized; the drawer front centre is the aim")
    if aim0 is None:
        aim0 = face_point(frame)
    if aim0 is None:
        log("no aim available; ending without motion")
        RESULT["notes"].append("no aim")
        return

    aim = np.asarray(aim0, dtype=float)
    arm = 0
    base, chosen = search_reach(base, frame, [aim], arm, "reach")
    if chosen is None:
        log("reach search failed; ending without a grip")
        RESULT["notes"].append("unreachable")
        return

    # refresh perception from the final standoff; keep the verified plan if the
    # fresh aim does not solve at this standoff
    rgb, _depth = observe()
    bxy = None if base is None else as_point3(base["pos"])
    fresh = relocalize(frame, bxy if bxy is not None else base_xyz())
    if fresh is not frame:
        frame = fresh
        prompt = frame["prompt"]
    found = locate_handle(frame, rgb) if rgb is not None else None
    if found is not None:
        measured = np.asarray(found["aim"], dtype=float).reshape(3)
        log("knob re-measured %s (%.3f m from the docked estimate)"
            % (np.round(measured, 3), float(np.linalg.norm(measured - aim))))
        RESULT["handle_source"] = found.get("source")
        if float(np.linalg.norm(measured - aim)) > 0.015 and \
                int(RESULT["probes"]) < int(CONFIG["probe_cap"]):
            fresh_plan = lattice(frame, measured, chosen["arm"], chosen["tilt"],
                                 RESULT["handle_source"])[0]
            if probe_seat(fresh_plan):
                log("the fresh aim also solves at this standoff; using it")
                chosen = {"plans": lattice(frame, measured, chosen["arm"],
                                           chosen["tilt"],
                                           RESULT["handle_source"]),
                          "aim": measured, "arm": chosen["arm"],
                          "tilt": chosen["tilt"]}
                aim = measured
            else:
                log("the fresh aim does not solve at this standoff; keeping "
                    "the probe-verified plan on %s" % np.round(aim, 3))
    else:
        log("knob not re-measured; keeping %s" % np.round(aim, 3))

    plan_frame = frame
    baseline = measure_front(plan_frame, prompt,
                             bxy if bxy is not None else base_xyz())
    if baseline is None:
        log("front-plane baseline unavailable; measured travel will stay 0")
    else:
        log("front-plane baseline %.3f m" % baseline)

    attempts = 0
    tries = 0
    index = 0
    plans = chosen["plans"]
    plan = chosen["plans"][0]
    while (index < len(plans) and attempts < MAX_ATTEMPTS
           and tries < MAX_PLAN_TRIES and motion_ok()
           and elapsed() <= T_SEAT_END):
        plan = plans[index]
        index += 1
        tries += 1
        RESULT["plan_tries"] = int(tries)
        tag = "grip%d[%s]" % (index, plan["source"])
        log("%s: arm %d, aim %s, %.3f m behind the measured face, tilt %+.0f "
            "deg, pregrasp %s"
            % (tag, plan["arm"], np.round(plan["aim"], 3), plan["depth"],
               plan["tilt_deg"], np.round(plan["pregrasp"], 3)))
        try:
            seat_result = seat(plan, tag)
        except Exception as exc:  # noqa: BLE001 - one grip must not end the run
            log("%s: seat raised %r" % (tag, exc))
            seat_result = None
        if seat_result is None:
            continue
        attempts += 1
        RESULT["attempts"] = int(attempts)
        if seat_result["empty"] and not seat_result["held"]:
            log("%s: both pads closed on air and no contact was reported; this "
                "aim is not on the knob" % tag)
            continue
        if seat_result["empty"]:
            log("%s: pads are closed on air but contact was reported; a short "
                "drag will show whether the part follows" % tag)
        previous = float(RESULT["measured_m"])
        pull(plan, plan_frame, prompt, baseline, tag, bxy)
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < MIN_ANY_GAIN_M:
            log("%s: the drawer front did not follow this grip" % tag)
            continue
        log("%s: measured travel %.3f m; re-aiming on the moved drawer"
            % (tag, float(RESULT["measured_m"])))
        call(tag + "-reopen", "open_gripper", plan["arm"])
        fresh = relocalize(plan_frame, base_xyz())
        if fresh is not plan_frame:
            plan_frame = fresh
            prompt = plan_frame["prompt"]
        found = locate_handle(plan_frame, rgb) if rgb is not None else None
        if found is not None:
            aim = np.asarray(found["aim"], dtype=float).reshape(3)
            RESULT["handle_source"] = found.get("source")
            log("knob re-measured after %.3f m of travel at %s (source %s)"
                % (float(RESULT["measured_m"]), np.round(aim, 3),
                   RESULT["handle_source"]))
        else:
            log("knob not re-measured after travel; keeping %s"
                % np.round(aim, 3))
        plans = lattice(plan_frame, aim, plan["arm"], plan["tilt_deg"],
                        RESULT["handle_source"])
        index = 0
        log("re-aimed from the new drawer position (%d candidate(s))"
            % len(plans))
    RESULT["opened_m"] = float(RESULT["measured_m"])
    log("RESULT %s" % RESULT)


def run_task(public, tools):
    """Entry point: everything is derived from public observations.

    This program needs no generated candidate tool (its tool_requirements alias
    list is empty), so ``tools`` is accepted for the stage signature and left
    unused rather than wrapped around a call that does not exist.
    """
    try:
        run(public)
    except Exception:  # noqa: BLE001 - never let a policy error end the episode
        log("policy raised:\n%s" % traceback.format_exc())
        RESULT["notes"].append("exception")
    finally:
        RESULT["seconds"] = round(elapsed(), 2)
        log("END %s" % RESULT)
    return None

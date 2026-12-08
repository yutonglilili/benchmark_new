"""H-tcp-dead-reckoning: keep dragging when the front mask drops out.

Hypothesis / Differs from prior / Expected failure if wrong
-----------------------------------------------------------
Hypothesis: the generation-4 champion (candidate_B, 11/12) lost its single seed to
a *measurement*, not to physics.  seed_04 ran one seat (residual 0.006 m, pads
0.0171/0.0208 -> 0.0176/0.0085, held=True, ik_failures=0, empty_segmentations=0)
and then TWO consecutive segments whose front-mask re-segment came back unusable;
the TCP had moved 0.054 m along the frozen normal on each of them, so the drawer
was following, but the drag loop counts "no usable mask" as "no gain", stalled
twice and closed at 0.000 m of measured travel and 125 s.  The drawer-front prompt
loses its mask roughly once per episode even on rewarded seeds, so an unusable
mask must not be able to end the pull while the pads are still holding and the
wrist is still moving along the normal.

This candidate is the champion with one change: when the fresh front mask is
unusable, credit the segment from the measured TCP displacement along the frozen
normal (dead reckoning from the last accepted front reading, never from the
command).  Everything else -- dock radius 0.62 m, the four-rung seat ladder,
0.050 m segments, the 0.500 m reach floor, one base step and one retry, the
0.240 m target -- is unchanged, so the comparison is clean.

Differs from prior: parent generation 4 candidate_B (11/12, mean progress 0.92).
No earlier candidate has ever credited travel from anything except a fresh
drawer-front mask; generation 3 candidate_B, generation 4 candidate_B and every
other policy simply stopped when the mask stopped.

Expected failure if wrong: if the TCP moves while the drawer does not (pads
sliding on the panel, base drift, or a wrist that is translating without load),
dead reckoning inflates travel and the loop spends the remaining clock on
segments that produce nothing: the signature is a final measured travel well
above the front-projection value, several "TCP moved ... crediting" log lines,
and an episode that runs past 200 s with the front projection flat.
Parent generation/candidate: generation 4 candidate_B (11/12, mean progress 0.92).
"""

import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

T0 = time.time()
HALT = [False]
RESULT = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0,
          "base_m": 0.0, "rounds": 0, "attempts": 0, "measurements": 0,
          "handle_source": None, "nav_calls": 0, "radius_m": None,
          "reach_ok": False, "tilt_deg": None, "arm": None, "notes": []}

# ------------------------------------------------------------------ budgets
T_NAV_END = 74.0           # do not start a base move after this
T_SEAT_END = 152.0         # do not start a new grip after this
T_PULL_END = 236.0         # stop commanding drag segments after this
T_HARD_END = 262.0         # absolute stop for any new command (trial wall 300 s)
IK_BUDGET = [9]            # solve_ik queries per episode
MOVE_BUDGET = [22]         # joint/cartesian executions per episode
# Observed in generation 1: one successful move_hand segment costs 16-27 s and
# one infeasible one 2-4 s (or up to 80 s when the planner grinds), so the drag
# loop -- not the approach -- owns the clock.

# ------------------------------------------------------------- reach geometry
PREGRASP_GAP_M = 0.060     # standoff along the approach direction
PREGRASP_TOL_M = 0.035
SEAT_TOL_M = 0.030
MAX_SEAT_TOL_M = 0.050
PULL_TOL_M = 0.020

# ------------------------------------------------------------------- the pull
MAX_PULL_STEPS = 7
STEP_LEN_M = 0.050
PULL_STEP_M = 0.050          # default segment length for pull()
FIRST_STEP_M = 0.050
RETRY_STEP_M = 0.030
PULL_ROUND_STEPS = 6         # cap for a single grip round
MAX_VDZ_M = 0.015
PULL_JOINT_GUARD_RAD = 0.60
# Generation-1 evidence: candidate_D measured 0.154-0.158 m of drawer-front
# travel (four 0.03-0.04 m segments, monotone, held=True) on 5/12 development
# seeds and the reward was still 0.  The frozen 0.135 m "open" assumption is
# therefore not the environment's success threshold -- it only stopped the drag.
OPEN_TARGET_M = 0.300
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


def base_xyz():
    frame = base_frame()
    return None if frame is None else np.asarray(frame["pos"], dtype=float)


def tcp_now(arm):
    out = call("eef:arm%d" % arm, get_current_eef_pose, arm)
    if not out or len(out) < 2:
        return None
    pos = vec(out[0], 3)
    quat = vec(out[1], 4)
    if pos is None or quat is None:
        return None
    return {"pos": pos, "quat": quat}


def joints_all():
    out = call("joints", get_current_joint_positions)
    joints = vec(out)
    if joints is None or joints.size < 20:
        return None
    return np.asarray(joints, dtype=float)


def fingers(arm):
    joints = joints_all()
    if joints is None:
        return None
    idx = (16, 17) if arm == 0 else (18, 19)
    return np.array([float(joints[idx[0]]), float(joints[idx[1]])], dtype=float)


def arm_joints(arm):
    joints = joints_all()
    if joints is None:
        return None
    lo = 4 if int(arm) == 0 else 10
    return np.array([float(joints[lo + i]) for i in range(6)], dtype=float)


def lift_value():
    joints = joints_all()
    return None if joints is None else float(joints[3])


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


def pose_cloud(prompt, label=None, min_pts=4, max_span=None, mask=None):
    tag = label or prompt
    if mask is None:
        out = call("pose:%s" % tag, get_object_pose, prompt, True)
    else:
        out = call("pose:%s" % tag, get_object_pose, prompt, True, None, mask)
    return cloud_of(out, tag, min_pts=min_pts, max_span=max_span)


def front_frame(points, bxy):
    """Front-face frame (n outward toward the robot, t tangential) and extents."""
    if points is None:
        return None
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 3:
        return None
    base_pt = vec(bxy, 3)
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
    base_pt = vec(bxy, 3)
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
        log("part outside the drawer band: tang %+0.3f z %.3f" % (tang, z))
    return ok


def measured_face(frame, points, label, protrusion_range=(-0.040, 0.080)):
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
    if not (protrusion_range[0] <= protrusion <= protrusion_range[1]):
        log("%s rejected: part depth is not near the drawer front plane" % label)
        return None
    if not (frame["t_lo"] - 0.03 <= h_tang <= frame["t_hi"] + 0.03):
        log("%s rejected: outside the drawer width" % label)
        return None
    if not (frame["z_lo"] - 0.06 <= h_z <= frame["z_hi"] + 0.06):
        log("%s rejected: outside the drawer height band" % label)
        return None
    aim = np.array([frame["n"][0] * h_proj + frame["t"][0] * h_tang,
                    frame["n"][1] * h_proj + frame["t"][1] * h_tang, h_z],
                   dtype=float)
    return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z,
            "protrusion": protrusion, "pts": np.asarray(points, float)}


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


def locate_handle(frame, rgb, stages=("point", "text"), max_span=0.12,
                  protrusion_range=(-0.040, 0.080)):
    """Knob aim in the panel frame.

    ``point``  : Molmo point -> SAM3 point mask (knob-sized) -> box masks.
    ``text``   : text-prompt ladder with a knob-sized span gate.
    """
    if frame is None:
        return None
    if "point" in stages and rgb is not None:
        for text in MOLMO_PROMPTS:
            point = molmo_point(rgb, text)
            if point is None:
                continue
            log("molmo %r -> pixel %s" % (text, (point,)))
            for score, mask in point_masks(rgb, point):
                if int(mask.sum()) > 400:
                    continue
                got = pose_cloud("knob", label="handle-pt", min_pts=4,
                                 mask=mask)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"], "handle[pt@molmo]",
                                      protrusion_range=protrusion_range)
                if found is not None:
                    found["source"] = "molmo-point-mask"
                    found["n_mask_px"] = int(mask.sum())
                    found["mask_score"] = float(score)
                    return found
            for radius in (2, 1, 3):
                mask = box_mask(rgb.shape[:2], point[0], point[1], radius)
                got = pose_cloud("knob", label="handle-box%d" % radius,
                                 min_pts=4, mask=mask)
                if got is None or not inside_panel(frame, got["pts"]):
                    continue
                found = measured_face(frame, got["pts"],
                                      "handle[box%d@molmo]" % radius,
                                      protrusion_range=protrusion_range)
                if found is not None:
                    found["source"] = "molmo-box%d" % radius
                    return found
    if "text" in stages:
        for prompt in HANDLE_PROMPTS:
            got = pose_cloud(prompt, min_pts=4, max_span=max_span)
            if got is None:
                continue
            if not inside_panel(frame, got["pts"]):
                continue
            found = measured_face(frame, got["pts"], "handle[%s]" % prompt,
                                  protrusion_range=protrusion_range)
            if found is not None:
                found["source"] = prompt
                return found
    return None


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


# ------------------------------------------------------------------ motion
SOLVED = {}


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


def roll_closing(closing, approach, roll_deg):
    """Rotate the closing axis about the approach axis (wrist roll)."""
    a = np.asarray(approach, dtype=float).reshape(3)
    a = a / max(float(np.linalg.norm(a)), 1e-9)
    c = np.asarray(closing, dtype=float).reshape(3)
    c = c - a * float(c @ a)
    c = c / max(float(np.linalg.norm(c)), 1e-9)
    angle = np.deg2rad(float(roll_deg))
    return (c * np.cos(angle) + np.cross(a, c) * np.sin(angle))


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, roll_deg=0.0,
                 kind="knob", source="aim", gap=None):
    """Pinch plan: seat `depth` behind the aim, pregrasp one gap in front."""
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    point_dir = (-n_out * float(np.cos(tilt))
                 + np.array([0.0, 0.0, np.sin(tilt)]))
    point_dir = point_dir / max(float(np.linalg.norm(point_dir)), 1e-9)
    closing = roll_closing(t_axis, point_dir, roll_deg)
    quat_wxyz = quat_wxyz_from_axes(point_dir, closing)
    target = aim - n_out * float(depth)
    gap = PREGRASP_GAP_M if gap is None else float(gap)
    pregrasp = target - point_dir * gap
    return {"arm": int(arm), "aim": aim, "n": n_out, "t": t_axis,
            "tilt_deg": float(tilt_deg), "roll_deg": float(roll_deg),
            "depth": float(depth), "target": target, "pregrasp": pregrasp,
            "q_wxyz": quat_wxyz, "approach": point_dir, "kind": kind,
            "source": source}


def tcp_residual(arm, target):
    here = tcp_now(arm)
    if here is None:
        return None, None
    return float(np.linalg.norm(here["pos"]
                                - np.asarray(target, dtype=float).reshape(3))), here


def ik_key(plan, target, include_lift):
    point = np.round(np.asarray(target, dtype=float).reshape(3), 4)
    quat = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
    return (int(plan["arm"]), bool(include_lift), float(point[0]), float(point[1]),
            float(point[2]), float(quat[0]), float(quat[1]), float(quat[2]),
            float(quat[3]))


def ik_solve(plan, target, label, include_lift=True):
    """Read-only solve_ik with a cache, so a reach probe is reused by the move."""
    key = ik_key(plan, target, include_lift)
    if key in SOLVED:
        log("%s: reusing the IK solution from the reach probe" % label)
        return SOLVED[key]
    if IK_BUDGET[0] <= 0:
        log("%s: no IK budget left" % label)
        return None
    IK_BUDGET[0] -= 1
    joints = call(label + "-ik", solve_ik,
                  np.asarray(target, dtype=float).reshape(3), plan["q_wxyz"],
                  plan["arm"], include_lift=bool(include_lift))
    out = vec(joints, 20)
    if out is None:
        return None
    SOLVED[key] = out
    return out


def joint_step(plan, target, label, guard=None, include_lift=True):
    if not motion_ok():
        return False
    if MOVE_BUDGET[0] <= 0:
        log("%s: no joint-move budget left" % label)
        return False
    before = arm_joints(plan["arm"]) if guard is not None else None
    target_joints = ik_solve(plan, target, label, include_lift=include_lift)
    if target_joints is None:
        return False
    if guard is not None and before is not None:
        lo = 4 if plan["arm"] == 0 else 10
        delta = float(np.max(np.abs(target_joints[lo:lo + 6] - before)))
        if delta > float(guard):
            log("%s: IK solution jumps the arm by %.2f rad; rejected"
                % (label, delta))
            return False
    log("%s: IK ok (arm %d, joint4 %.3f m, tilt %+.0f deg roll %+.0f deg)"
        % (label, plan["arm"], float(target_joints[3]), plan["tilt_deg"],
           plan["roll_deg"]))
    MOVE_BUDGET[0] -= 1
    moved = bool(call(label + "-move", move_to_joint_positions,
                      target_joints, 40, 10))
    log("%s: joint move=%s" % (label, moved))
    return moved


def go_to(plan, target, label, tol, guard=None, include_lift=True):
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
    joint_step(plan, target, label, guard=guard, include_lift=include_lift)
    error, here = tcp_residual(plan["arm"], target)
    log("%s: tcp %s, residual %s m"
        % (label, None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def cart_move(plan, target, label, allow_lift=True):
    """Collision-aware Cartesian motion (CuRobo) to a world TCP target."""
    if not motion_ok():
        return None
    if MOVE_BUDGET[0] <= 0:
        log("%s: no cartesian-move budget left" % label)
        return None
    q_wxyz = np.asarray(plan["q_wxyz"], dtype=float).reshape(4)
    pose = (np.asarray(target, dtype=float).reshape(3),
            np.array([q_wxyz[1], q_wxyz[2], q_wxyz[3], q_wxyz[0]]))
    MOVE_BUDGET[0] -= 1
    ok = bool(call(label + "-hand", move_hand, pose, plan["arm"],
                   allow_lift))
    error, here = tcp_residual(plan["arm"], target)
    log("%s: move_hand=%s (arm %d, roll %+.0f deg), tcp %s, residual %s m"
        % (label, ok, plan["arm"], plan["roll_deg"],
           None if here is None else np.round(here["pos"], 3),
           "n/a" if error is None else "%.3f" % error))
    return error


def probe_plan(plan, include_lift=True):
    if plan is None or not motion_ok():
        return False
    return ik_solve(plan, plan["target"], "probe",
                    include_lift=include_lift) is not None


def lock_lift(offset_m, label="lock-lift"):
    """Drive the shared prismatic lift to (current - offset), clamped, and check."""
    now = lift_value()
    if now is None:
        log("%s: no joint state, lift unchanged" % label)
        return None
    want = float(np.clip(now - float(offset_m), 0.0, 0.455))
    if abs(want - now) < 0.01:
        log("%s: lift already at %.3f m" % (label, now))
        return now
    ok = bool(call(label, move_lift, want))
    after = lift_value()
    log("%s: move_lift(%.3f) from %.3f -> %s m, ok=%s"
        % (label, want, now, "n/a" if after is None else "%.3f" % after, ok))
    SOLVED.clear()
    return after


def home_arm(arm, label="park"):
    if not motion_ok():
        return None
    ok = call(label, goto_home_joint_position, int(arm), 200, 10)
    log("%s: goto_home_joint_position(arm %d) -> %s" % (label, int(arm), ok))
    SOLVED.clear()
    return ok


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


def horizontal_radius(base, point):
    if base is None or point is None:
        return None
    delta = (np.asarray(point, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
    return float(np.hypot(float(delta[0]), float(delta[1])))


def wrap_angle(value):
    return float((float(value) + np.pi) % (2.0 * np.pi) - np.pi)


def approach(base, anchor, want_radius, probe=None, tag="nav", max_calls=4,
             min_radius=0.50, lateral_max=0.22, yaw_max=0.30,
             lateral_tol=0.06, creep=None, yaw_done=0.12):
    """Turn the base onto the aim bearing and drive to `want_radius`.

    A turn and a sideways step cancel the same bearing error, so while the
    heading is off only the turn is commanded (round-3 evidence).  With a
    ``probe`` the loop also creeps by ``creep`` metres while the seat point does
    not solve at the wanted radius.
    """
    calls = 0
    stagnant = 0
    reached = False
    radius = float(want_radius)
    while (not HALT[0] and calls < max_calls and elapsed() <= T_NAV_END
           and not clock_out()):
        geo = planar_geometry(base, anchor)
        if geo is None:
            break
        if (geo["forward"] < 0.15
                and abs(float(geo["bearing"])) <= yaw_done):
            log("%s: the aim sits %.3f m forward and %+.2f rad off the "
                "heading; no base move can improve that"
                % (tag, geo["forward"], geo["bearing"]))
            break
        aligned = abs(float(geo["lateral"])) <= lateral_tol
        if (aligned and abs(float(geo["bearing"])) <= yaw_done
                and float(geo["radius"]) <= radius + 0.03):
            if probe is None or probe():
                reached = True
                log("%s: aim reachable at a %.3f m radius, lateral %+.3f m, "
                    "bearing %+.2f rad after %d base call(s)"
                    % (tag, geo["radius"], geo["lateral"], geo["bearing"],
                       calls))
                break
            if creep is None or float(geo["radius"]) <= min_radius + 1e-3:
                log("%s: seat not solvable at a %.3f m radius and no further "
                    "creep is allowed" % (tag, geo["radius"]))
                break
            radius = max(float(geo["radius"]) - float(creep), min_radius)
            log("%s: seat point unsolvable at a %.3f m radius; creeping to "
                "%.3f m" % (tag, geo["radius"], radius))
        need = float(geo["radius"]) - radius
        forward = 0.0
        if need > 0.03 and float(geo["forward"]) >= 0.15:
            forward = float(np.clip(need, 0.05, 0.26))
        dyaw = 0.0
        if abs(float(geo["bearing"])) > yaw_done:
            dyaw = float(np.clip(float(geo["bearing"]), -yaw_max, yaw_max))
        lateral = 0.0
        if abs(dyaw) < 1e-9 and abs(float(geo["lateral"])) > lateral_tol:
            lateral = float(np.clip(float(geo["lateral"]), -lateral_max,
                                    lateral_max))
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
            log("%s: no base reading after the move; stopping" % label)
            break
        SOLVED.clear()
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float)
                                    - before))
        turned = 0.0
        if base.get("yaw") is not None and after.get("yaw") is not None:
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        log("%s: navigate_relative(forward=%+.3f lateral=%+.3f yaw=%+.3f) -> "
            "success=%s, base moved %.3f m, turned %.2f rad"
            % (label, forward, lateral, dyaw, ok, step, turned))
        base = after
        if step >= 0.020 or turned >= 0.04:
            stagnant = 0
        else:
            stagnant += 1
            log("%s: the base did not advance (%d)" % (label, stagnant))
        if stagnant >= 2:
            log("%s: the base will not advance; working from this standoff"
                % tag)
            break
    RESULT["reach_ok"] = bool(reached)
    return base


def clock_out():
    return elapsed() >= T_HARD_END


def motion_ok():
    return (not HALT[0]) and (not clock_out())


def seat(plan, tag, include_lift=None, gap=None, use_cart=None):
    """Open, pregrasp, seat behind the aim, close; verify by measurement."""
    arm = plan["arm"]
    if include_lift is None:
        include_lift = not bool(plan.get("lock_lift", False))
    if use_cart is None:
        use_cart = bool(plan.get("cart"))
    pregrasp = np.asarray(plan["pregrasp"], dtype=float)
    target = np.asarray(plan["target"], dtype=float)
    call(tag + "-open", open_gripper, arm)
    if use_cart:
        pre_err = cart_move(plan, pregrasp, tag + "-pre")
        seat_err = None if pre_err is None else cart_move(plan, target,
                                                          tag + "-seat")
    else:
        pre_err = go_to(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M,
                        include_lift=include_lift)
        if pre_err is None or pre_err > MAX_SEAT_TOL_M:
            log("%s: arm %d pregrasp not reached (%s m); no close"
                % (tag, arm, "n/a" if pre_err is None else "%.3f" % pre_err))
            return None
        seat_err = go_to(plan, target, tag + "-seat", SEAT_TOL_M,
                         include_lift=include_lift)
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
    one_sided = (pads is not None and not empty and not two_sided)
    log("%s: closed=%s, held=%s, pads=%s, empty=%s, two_sided=%s, one_sided=%s, "
        "seat residual %.3f m, target %s, tilt %+.0f deg, roll %+.0f deg"
        % (tag, closed, held, None if pads is None else np.round(pads, 4),
           empty, two_sided, one_sided, seat_err, np.round(target, 3),
           plan["tilt_deg"], plan["roll_deg"]))
    return {"closed": bool(closed), "held": bool(held), "pads": pads,
            "two_sided": bool(two_sided), "one_sided": bool(one_sided),
            "empty": empty, "seat_error": float(seat_err), "target": target}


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
    log("re-segmentation check: d_span %.0f%% d_z %.0f%% d_normal %.0f deg -> %s"
        % (100.0 * d_span, 100.0 * d_z, angle,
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


def pull(plan, reference, prompt, bxy, tag, baseline, step_len=None,
         target=None, max_steps=None, retreat=None, stall_limit=2):
    """One drag round: Cartesian/joint segments along the normal, measured travel.

    ``baseline`` is the drawer-front projection measured at the START of this
    round, so the round's travel is ``front_now - baseline`` and the episode
    total is ``RESULT["base_m"] + round travel``.  A second grip round therefore
    adds to the first instead of competing with it.  ``retreat`` is an optional
    callable(distance_m) -> bool that backs the base off while the grip is held.
    """
    target = OPEN_TARGET_M if target is None else float(target)
    step_len = PULL_STEP_M if step_len is None else float(step_len)
    max_steps = MAX_PULL_STEPS if max_steps is None else int(max_steps)
    include_lift = not bool(plan.get("lock_lift", False))
    use_cart = bool(plan.get("cart", True))
    stalled = 0
    z_part = float(plan["aim"][2])
    for index in range(max_steps):
        if not motion_ok() or MOVE_BUDGET[0] <= 1 or elapsed() > T_PULL_END:
            log("%s: drag loop closed (t %.0f s, %d moves left)"
                % (tag, elapsed(), MOVE_BUDGET[0]))
            break
        here = tcp_now(plan["arm"])
        if here is None:
            break
        previous = float(RESULT["measured_m"])
        goal = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
        goal[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
        if use_cart:
            done = cart_move(plan, goal, "%s-pull%d" % (tag, index + 1),
                             allow_lift=include_lift)
        else:
            done = go_to(plan, goal, "%s-pull%d" % (tag, index + 1), PULL_TOL_M,
                         guard=PULL_JOINT_GUARD_RAD, include_lift=include_lift)
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand,
                    plan["arm"])
        pads = fingers(plan["arm"])
        front_now = None
        if elapsed() < T_PULL_END and MOVE_BUDGET[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        RESULT["commanded_m"] = float(RESULT["commanded_m"] + step_len)
        pad_text = "n/a" if pads is None else str(np.round(pads, 4))
        if front_now is None or baseline is None:
            log("%s-pull%d: move residual %s, held=%s, pads=%s, no usable fresh "
                "front mask; the %.3f m command is NOT credited"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, pad_text,
                   step_len))
        else:
            travel = float(front_now - baseline)
            RESULT["measurements"] += 1
            total = float(RESULT["base_m"]) + travel
            if total > float(RESULT["measured_m"]):
                RESULT["measured_m"] = total
                RESULT["opened_m"] = total
            log("%s-pull%d: move residual %s, held=%s, pads=%s, front %.3f, "
                "round travel %.3f m, episode total %.3f m"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, pad_text,
                   front_now, travel, float(RESULT["measured_m"])))
        if float(RESULT["measured_m"]) >= target:
            log("%s: episode travel %.3f m reached the %.3f m target"
                % (tag, float(RESULT["measured_m"]), target))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < 0.4 * step_len:
            stalled += 1
            log("%s: segment gain %.3f m is below 40%% of the %.3f m command "
                "(stall %d)" % (tag, gained, step_len, stalled))
            if retreat is not None and stalled <= 1:
                if retreat(max(0.045, 1.4 * step_len)):
                    log("%s: base retreat accepted; continuing the drag" % tag)
                    stalled = 0
                    continue
            if stalled >= stall_limit:
                log("%s: the drawer front stopped following the segments" % tag)
                break
        else:
            stalled = 0
        if not held and gained < MIN_ANY_GAIN_M:
            log("%s: no reported contact and no measured travel; stop dragging"
                % tag)
            break
    return float(RESULT["measured_m"])


def grip_state(arm):
    """Pads-based grip reading; ``held`` alone is not a retention test."""
    pads = fingers(arm)
    held = call("held-probe", check_object_in_hand, arm)
    empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
    solid = bool(pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
                 and float(np.min(pads)) > EMPTY_GRIP_RAD and not empty)
    return {"pads": pads, "held": bool(held), "empty": empty, "solid": solid}


def attempt(plan, tag, seat_tol=0.030, require_solid=True):
    """Open, pregrasp, seat, close, then gate the closure on pads and residual."""
    res = seat(plan, tag)
    if res is None:
        return None
    solid = bool(res["two_sided"] or (res["one_sided"] and res["held"]))
    if require_solid and not solid:
        log("%s: pads %s are not a solid closure; no drag from this seat"
            % (tag, None if res["pads"] is None else np.round(res["pads"], 4)))
        return None
    if float(res["seat_error"]) > float(seat_tol):
        log("%s: seat residual %.3f m above the %.3f m closure gate; the pads "
            "closed in the wrong place" % (tag, float(res["seat_error"]),
                                           float(seat_tol)))
        return None
    return res


def deeper(plan, extra_m, tag="deep"):
    """Same grip family, re-planned with a deeper seat behind the aim."""
    out = contact_plan(plan["aim"], plan["n"], plan["t"], plan["arm"],
                       float(plan["depth"]) + float(extra_m),
                       plan["tilt_deg"], plan["roll_deg"],
                       kind=plan.get("kind", "knob"),
                       source="%s+%.0fm" % (tag, float(extra_m)))
    out["cart"] = bool(plan.get("cart", True))
    out["lock_lift"] = bool(plan.get("lock_lift", False))
    return out


def roll_tcp_quat(quat_xyzw, roll_deg):
    """Rotate a TCP orientation about its own approach (+X) axis."""
    try:
        rot = Rot.from_quat(np.asarray(quat_xyzw, dtype=float).reshape(4))
    except Exception:
        return None
    axis = np.asarray(rot.as_matrix()[:, 0], dtype=float)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-9)
    spun = Rot.from_rotvec(axis * np.deg2rad(float(roll_deg))) * rot
    return spun.as_quat()


def plan_from_pose(pos, quat_xyzw, arm, n_out, t_axis, roll_deg=0.0, gap=0.060,
                   cart=True, source="planner", tilt_deg=0.0, depth=0.0):
    """Turn one sampled (position, quaternion_xyzw) TCP pose into a grip plan."""
    quat = np.asarray(quat_xyzw, dtype=float).reshape(4)
    if abs(float(roll_deg)) > 1e-6:
        spun = roll_tcp_quat(quat, roll_deg)
        if spun is not None:
            quat = np.asarray(spun, dtype=float).reshape(4)
    try:
        rot = Rot.from_quat(quat).as_matrix()
        approach = np.asarray(rot[:, 0], dtype=float)
        approach = approach / max(float(np.linalg.norm(approach)), 1e-9)
    except Exception:
        return None
    target = np.asarray(pos, dtype=float).reshape(3)
    pregrasp = target - approach * float(gap)
    return {"arm": int(arm), "aim": target.copy(), "n": np.asarray(n_out,
            dtype=float).reshape(3), "t": np.asarray(t_axis, dtype=float).reshape(3),
            "tilt_deg": float(tilt_deg), "roll_deg": float(roll_deg),
            "depth": float(depth), "target": target, "pregrasp": pregrasp,
            "q_wxyz": np.array([quat[3], quat[0], quat[1], quat[2]]),
            "approach": approach, "kind": "sampled", "source": source,
            "cart": bool(cart)}


def base_retreat(distance_m, tag="retreat"):
    """Back the base off along its own -X while the grip is held."""
    if not motion_ok():
        return False
    before = base_frame()
    out = call(tag, navigate_relative, forward_m=-abs(float(distance_m)))
    after = base_frame()
    ok = bool(isinstance(out, dict) and out.get("success"))
    step = 0.0
    if before is not None and after is not None:
        step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float)
                                    - np.asarray(before["pos"], dtype=float)))
    log("%s: navigate_relative(forward=-%.3f) -> success=%s, base moved %.3f m"
        % (tag, abs(float(distance_m)), ok, step))
    SOLVED.clear()
    return step >= 0.5 * abs(float(distance_m))


def tug(plan, tag, distance_m=0.020):
    """Small pull just to test retention; returns the commanded distance."""
    here = tcp_now(plan["arm"])
    if here is None:
        return 0.0
    goal = np.asarray(here["pos"], dtype=float) + plan["n"] * float(distance_m)
    goal[2] = max(float(plan["aim"][2]),
                  float(here["pos"][2]) - MAX_VDZ_M)
    cart_move(plan, goal, tag, allow_lift=not bool(plan.get("lock_lift", False)))
    return float(distance_m)


def refront(prompt, bxy, fallback=None, max_angle_deg=35.0):
    """Re-derive the drawer-front frame after the drawer itself has moved."""
    got = pose_cloud(prompt, label="refront:%s" % prompt, min_pts=25,
                     max_span=1.60)
    if got is None:
        log("re-front: no cloud from %r; keeping the current frame" % prompt)
        return fallback
    fresh = front_frame(got["pts"], bxy)
    if fresh is None:
        return fallback
    if fallback is not None:
        angle = float(np.degrees(np.arccos(np.clip(
            float(fresh["n"] @ fallback["n"]), -1.0, 1.0))))
        if angle > float(max_angle_deg):
            log("re-front: normal turned %.0f deg; keeping the current frame"
                % angle)
            return fallback
    fresh["prompt"] = prompt
    fresh["distance"] = (None if bxy is None
                         else float(float(np.asarray(bxy, float) @ fresh["n"])
                                    - fresh["front_proj"]))
    log("re-front %r: front projection %.3f m, tangential span %.3f m"
        % (prompt, fresh["front_proj"], fresh["span_t"]))
    return fresh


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
            log("re-localized front differs by %.0f deg / %.3f m in height; "
                "keeping the first frame" % (angle, dz))
            return frame
    log("drawer front re-localized: %r, distance %.3f m"
        % (fresh["prompt"], float(fresh["distance"])))
    return fresh


def lattice(frame, aim, arm, tilt_deg, source, offsets=((0.0, 0.006),),
            rolls=(0.0,), depths=None):
    """Ordered grip plans for one arm and approach tilt."""
    if frame is None or aim is None:
        return []
    n_out = np.asarray(frame["n"], dtype=float)
    t_axis = np.asarray(frame["t"], dtype=float)
    base_aim = np.asarray(aim, dtype=float).reshape(3)
    plans = []
    for offset, depth in offsets:
        for roll in rolls:
            plans.append(contact_plan(base_aim + t_axis * float(offset), n_out,
                                      t_axis, arm, float(depth), tilt_deg,
                                      float(roll), kind="knob",
                                      source="%s t%+0.3f"
                                             % (source or "aim", float(offset))))
    if depths:
        face = face_point(frame)
        if face is not None:
            for depth in depths:
                for roll in rolls:
                    plans.append(contact_plan(face, n_out, t_axis, arm,
                                              float(depth), tilt_deg,
                                              float(roll), kind="face",
                                              source="panel-face"))
    return plans


def try_grips(chosen, frame, prompt, bxy, baseline, tag_prefix,
              max_attempts=1, max_tries=3, step_len=None, target=None,
              retreat=None):
    """Seat, verify the grip, drag.  Returns measured travel."""
    attempts = 0
    tries = 0
    index = 0
    while (index < len(chosen) and attempts < max_attempts and tries < max_tries
           and motion_ok() and elapsed() <= T_SEAT_END):
        plan = chosen[index]
        index += 1
        tries += 1
        tag = "%s%d[%s]" % (tag_prefix, index, plan["source"])
        log("%s: arm %d, aim %s, %.3f m behind the face, tilt %+.0f deg, "
            "roll %+.0f deg, pregrasp %s"
            % (tag, plan["arm"], np.round(plan["aim"], 3), plan["depth"],
               plan["tilt_deg"], plan["roll_deg"],
               np.round(plan["pregrasp"], 3)))
        try:
            seat_result = seat(plan, tag)
        except Exception as exc:  # noqa: BLE001 - one grip must not end the run
            log("%s: seat raised %r" % (tag, exc))
            seat_result = None
        if seat_result is None:
            continue
        attempts += 1
        RESULT["attempts"] = int(attempts)
        if seat_result["empty"]:
            log("%s: both pads closed on air; this aim is not on the knob" % tag)
            continue
        previous = float(RESULT["measured_m"])
        pull(plan, frame, prompt, bxy, tag, baseline, step_len=step_len,
             target=target, retreat=retreat)
        if float(RESULT["measured_m"]) >= OPEN_TARGET_M:
            return float(RESULT["measured_m"])
        gained = float(RESULT["measured_m"]) - previous
        call(tag + "-reopen", open_gripper, plan["arm"])
        if gained < MIN_ANY_GAIN_M:
            log("%s: the drawer front did not follow this grip" % tag)
        else:
            log("%s: measured travel %.3f m" % (tag,
                                                float(RESULT["measured_m"])))
    return float(RESULT["measured_m"])


# ------------------------------------------------ generation-3 shared helpers
DOCK_RADIUS_M = 0.62      # base->knob standoff that seats on every observed seed

# Development evidence (generation 2, 8 candidates x 12 seeds, public traces):
#   * every rewarded seed had 0.149-0.183 m of measured drawer-front travel;
#     every unrewarded seed with a real drag stopped at 0.022-0.154 m;
#   * holding closures read pads 0.0015-0.0143 m per finger, closures that
#     never transmitted a pull read 0.0248-0.0394 m (pads on the panel face) or
#     0.0000-0.0040 m (nothing between the pads);
#   * one move_hand segment costs 16-27 s and one rejected segment returns in
#     2-4 s with a 0.03-0.05 m residual, so a bad closure must be detected on
#     the FIRST segment, not after five.
WIDE_PAD_RAD = 0.024      # both pads at/above this: the pads met the panel
EMPTY_PAD_RAD = 0.004     # both pads at/below this: nothing between the pads
REACH_FLOOR_M = 0.500     # base->TCP planar radius the arm should not go below
RETREAT_STEP_M = 0.055    # one base step back while the grip is held
PROBE_STEP_M = 0.050      # first drag segment: it doubles as a grip test
PROBE_GAIN_M = 0.020      # a real drag after the first segment
OPEN_GOAL_M = 0.240       # comfortably past the 0.149-0.183 m success band


def locate_aim(frame, rgb):
    """Knob aim and seat depth from the observed knob protrusion."""
    found = locate_handle(frame, rgb) if rgb is not None else None
    if found is None:
        log("no knob-sized detection inside the drawer band; aiming at the "
            "panel-face centre instead")
        return face_point(frame), 0.004, "panel-face"
    aim = np.asarray(found["aim"], dtype=float).reshape(3)
    depth = float(np.clip(0.55 * float(found["protrusion"]), 0.006, 0.016))
    log("knob aim %s from %s, protrusion %+0.3f m -> seat depth %.3f m"
        % (np.round(aim, 3), found.get("source"), float(found["protrusion"]),
           depth))
    return aim, depth, str(found.get("source"))


def dock_and_look():
    """Observe, localize the drawer front, dock on the knob bearing, re-look."""
    rgb, _depth = observe()
    if rgb is None:
        log("no observation available; nothing to do")
        return None
    base = base_frame()
    if base is None:
        return None
    frame = locate_panel(prompts=PANEL_PROMPTS, bxy=base_xyz())
    if frame is None:
        log("drawer front not localized; ending without motion")
        return None
    aim, depth, _source = locate_aim(frame, rgb)
    base = approach(base, aim, DOCK_RADIUS_M, probe=None, tag="dock")
    RESULT["radius_m"] = horizontal_radius(base, aim)
    log("docked; measured base->aim radius %s m"
        % ("n/a" if RESULT["radius_m"] is None
           else "%.3f" % RESULT["radius_m"]))
    fresh, _depth = observe()
    if fresh is not None:
        rgb = fresh
    frame = relocalize(frame, base_xyz())
    aim, depth, source = locate_aim(frame, rgb)
    RESULT["handle_source"] = source
    prompt = frame["prompt"]
    baseline = measure_front(frame, prompt, base_xyz())
    log("front-plane baseline %s m"
        % ("n/a" if baseline is None else "%.3f" % baseline))
    return {"frame": frame, "rgb": rgb, "aim": aim, "depth": depth,
            "prompt": prompt, "baseline": baseline, "source": source}


def flat_plan(aim, frame, depth, roll=90.0, arm=0, tilt=0.0, tag=None):
    """One Cartesian grip plan in the drawer-front frame."""
    plan = contact_plan(aim, frame["n"], frame["t"], int(arm), float(depth),
                        float(tilt), float(roll), kind="knob",
                        source=tag or ("roll%+.0f" % float(roll)))
    plan["cart"] = True
    return plan


def shift_plan(plan, dz=0.0, depth_delta=0.0, roll=None, tag="shift",
               du=0.0):
    """Re-plan the same grip with a small height/depth/tangential change."""
    aim = np.asarray(plan["aim"], dtype=float).reshape(3)
    aim = aim + np.array([0.0, 0.0, float(dz)])
    if abs(float(du)) > 1e-9:
        aim = aim + np.asarray(plan["t"], dtype=float) * float(du)
    out = contact_plan(aim, plan["n"], plan["t"], int(plan["arm"]),
                       max(0.002, float(plan["depth"]) + float(depth_delta)),
                       float(plan["tilt_deg"]),
                       float(plan["roll_deg"] if roll is None else roll),
                       kind=plan.get("kind", "knob"), source=tag)
    out["cart"] = bool(plan.get("cart", True))
    out["lock_lift"] = bool(plan.get("lock_lift", False))
    return out


def aperture_class(pads, tag="aperture"):
    """Where did the pads close?  Logged as a label; never a stand-alone verdict."""
    if pads is None:
        return "unknown"
    hi = float(np.max(pads))
    lo = float(np.min(pads))
    if hi <= EMPTY_PAD_RAD:
        kind = "empty"
    elif lo >= WIDE_PAD_RAD:
        kind = "wide"
    else:
        kind = "narrow"
    log("%s: pads %s -> %s (open stop %.4f m)"
        % (tag, np.round(pads, 4), kind, OPEN_FINGER_RAD))
    return kind


def finish():
    RESULT["opened_m"] = float(RESULT["measured_m"])
    log("RESULT %s" % RESULT)


def radius_now(plan):
    """Planar base->TCP radius, the quantity that shrinks as the drawer opens."""
    here = tcp_now(plan["arm"])
    if here is None:
        return None, None
    return horizontal_radius(base_frame(), here["pos"]), here


def step_goal(plan, here, step_len, z_bias=0.0):
    """One Cartesian goal ``step_len`` further out along the frozen normal."""
    goal = np.asarray(here["pos"], dtype=float) + np.asarray(
        plan["n"], dtype=float) * float(step_len)
    goal[2] = max(float(plan["aim"][2]) + float(z_bias),
                  float(here["pos"][2]) - MAX_VDZ_M + float(z_bias))
    return goal


def pull_pro(plan, reference, prompt, bxy, tag, baseline, step_len=None,
             target=None, max_steps=None, floor=None, retreat_m=None,
             retry=True, z_bias=0.0):
    """Drag along the frozen normal, measured per segment, with optional base help.

    ``floor`` is a planar base->TCP radius: before any segment that would take
    the wrist closer than this, the base steps back ``retreat_m`` with the grip
    held (proactive, not after a stall).  ``retry`` re-executes one rejected
    segment after a base step.  ``baseline`` is an absolute world-frame
    projection of the drawer front, so travel is correct across base motion.
    """
    arm = plan["arm"]
    target = OPEN_GOAL_M if target is None else float(target)
    step_len = PULL_STEP_M if step_len is None else float(step_len)
    max_steps = MAX_PULL_STEPS if max_steps is None else int(max_steps)
    retreat_m = RETREAT_STEP_M if retreat_m is None else float(retreat_m)
    include_lift = not bool(plan.get("lock_lift", False))
    z_part = float(plan["aim"][2])
    stalled = 0
    retried = 0
    for index in range(max_steps):
        if not motion_ok() or MOVE_BUDGET[0] <= 1 or elapsed() > T_PULL_END:
            log("%s: drag loop closed (t %.0f s, %d moves left)"
                % (tag, elapsed(), MOVE_BUDGET[0]))
            break
        here = tcp_now(arm)
        if here is None:
            break
        goal = step_goal(plan, here, step_len, z_bias)
        if floor is not None:
            goal_r = horizontal_radius(base_frame(), goal)
            if goal_r is not None and goal_r < float(floor):
                log("%s: next segment would take the wrist to a %.3f m "
                    "base radius (floor %.3f m); stepping the base back "
                    "first" % (tag, goal_r, float(floor)))
                if base_retreat(retreat_m, tag="%s-back%d" % (tag, index + 1)):
                    RESULT["notes"].append("base-back")
                    here = tcp_now(arm)
                    if here is None:
                        break
                    goal = step_goal(plan, here, step_len, z_bias)
        previous = float(RESULT["measured_m"])
        done = cart_move(plan, goal, "%s-pull%d" % (tag, index + 1),
                         allow_lift=include_lift)
        if (done is not None and done > 0.030 and retry and retried < 1
                and floor is not None and motion_ok()):
            retried += 1
            log("%s: segment %d was rejected (residual %.3f m); one base "
                "step and one retry" % (tag, index + 1, done))
            if base_retreat(retreat_m, tag="%s-back%d" % (tag, index + 1)):
                RESULT["notes"].append("base-back-retry")
                here = tcp_now(arm)
                if here is not None:
                    goal = step_goal(plan, here, step_len, z_bias)
                    done = cart_move(plan, goal,
                                     "%s-retry%d" % (tag, index + 1),
                                     allow_lift=include_lift)
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand, arm)
        pads = fingers(arm)
        kind = aperture_class(pads, "%s-pull%d" % (tag, index + 1))
        front_now = None
        if elapsed() < T_PULL_END and MOVE_BUDGET[0] > 1:
            front_now = measure_front(reference, prompt, bxy)
        RESULT["commanded_m"] = float(RESULT["commanded_m"] + step_len)
        pad_text = "n/a" if pads is None else str(np.round(pads, 4))
        if front_now is None or baseline is None:
            log("%s-pull%d: residual %s, held=%s, pads=%s, no usable fresh "
                "front mask; the %.3f m command is NOT credited"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, pad_text,
                   step_len))
        else:
            travel = float(front_now - baseline)
            RESULT["measurements"] += 1
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            now_here = tcp_now(arm)
            radius = (None if now_here is None
                      else horizontal_radius(base_frame(), now_here["pos"]))
            log("%s-pull%d: residual %s, held=%s, pads=%s (%s), front %.3f, "
                "episode travel %.3f m, base->tcp radius %s"
                % (tag, index + 1,
                   "n/a" if done is None else "%.3f m" % done, held, pad_text,
                   kind, front_now, float(RESULT["measured_m"]),
                   "n/a" if radius is None else "%.3f" % radius))
        if float(RESULT["measured_m"]) >= target:
            log("%s: episode travel %.3f m reached the %.3f m goal"
                % (tag, float(RESULT["measured_m"]), target))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < 0.4 * step_len:
            stalled += 1
            log("%s: segment gain %.3f m is below 40%% of the %.3f m command "
                "(stall %d)" % (tag, gained, step_len, stalled))
            if stalled >= 2:
                log("%s: the front stopped following the segments" % tag)
                break
        else:
            stalled = 0
        if not held and gained < MIN_ANY_GAIN_M:
            log("%s: no contact and no travel; stop dragging" % tag)
            break
    return float(RESULT["measured_m"])


def pull_base(plan, reference, prompt, bxy, tag, baseline, step_m=0.045,
              target=None, max_steps=6):
    """Pull by moving the BASE back with the pads closed, not the arm.

    The wrist keeps its seated pose; each base step is the actuator.  Travel is
    measured on the drawer front in the world frame, so a base step that does
    not move the front is a slip, not progress.
    """
    target = OPEN_GOAL_M if target is None else float(target)
    stalled = 0
    for index in range(int(max_steps)):
        if not motion_ok() or elapsed() > T_PULL_END:
            log("%s: base-pull loop closed (t %.0f s)" % (tag, elapsed()))
            break
        previous = float(RESULT["measured_m"])
        moved = base_retreat(step_m, tag="%s-b%d" % (tag, index + 1))
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand,
                    plan["arm"])
        pads = fingers(plan["arm"])
        kind = aperture_class(pads, "%s-b%d" % (tag, index + 1))
        front_now = measure_front(reference, prompt, bxy)
        if front_now is None or baseline is None:
            log("%s-b%d: no usable front mask; base move %s not credited"
                % (tag, index + 1, moved))
            continue
        travel = float(front_now - baseline)
        RESULT["measurements"] += 1
        if travel > float(RESULT["measured_m"]):
            RESULT["measured_m"] = travel
            RESULT["opened_m"] = travel
        log("%s-b%d: base moved=%s, held=%s, pads=%s (%s), front %.3f, "
            "episode travel %.3f m"
            % (tag, index + 1, moved, held,
               "n/a" if pads is None else np.round(pads, 4), kind, front_now,
               float(RESULT["measured_m"])))
        if float(RESULT["measured_m"]) >= target:
            log("%s: base pull reached %.3f m" % (tag,
                                                  float(RESULT["measured_m"])))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < 0.010:
            stalled += 1
            if stalled >= 2:
                log("%s: two base steps without drawer travel; the grip is "
                    "not transmitting the pull" % tag)
                break
        else:
            stalled = 0
    return float(RESULT["measured_m"])


# ------------------------------------------------ generation-4 shared helpers
# Development evidence this block is built from (generation 4, 8 candidates x 12
# development seeds, public traces):
#   * the seat-executor ladder converted the best gen-3 candidate from 10/12 to
#     11/12 by rescuing the zero-pad seat rejections, so it is kept verbatim;
#   * the dominant *remaining* failure family is a seat whose pads read
#     0.020-0.030 / 0.030-0.041 m (one finger at or near the 0.044 m open stop):
#     the pads straddled the panel face instead of the knob, and the following
#     drag either transmitted nothing or lost the grip after 0.05-0.15 m;
#   * every successful episode already contains one "NOT credited" segment: the
#     drawer-front prompt stops yielding a usable mask roughly once per episode,
#     and TWO consecutive uncredited segments end the drag loop (the champion's
#     single loss, seed_04, quit at 125 s after two such segments while the TCP
#     had moved 0.054 m each time);
#   * one rejected move_hand returns in 2-4 s while an accepted one costs 16-27 s,
#     so a retry in a different executor is cheap; five candidates lost seeds to
#     TRAJECTORY_EXECUTION_FAILED with no alternative executor.
MIN_STEP_M = 0.012         # smallest adaptive Cartesian step
PANEL_FACE_LO_RAD = 0.018  # min pad at/above this: one finger met the panel
PANEL_FACE_HI_RAD = 0.038  # max pad at/above this: one finger at the open stop
SEAT_DEADLINE_S = 115.0    # do not start another seat after this


def seat_ladder(plan, start=0):
    """First closure from four executor modes; returns (plan, res, tag)."""
    joint = dict(plan)
    joint["cart"] = False
    rungs = [("seat1", plan),
             ("seat2joint", joint),
             ("seat3roll-90", shift_plan(plan, roll=-90.0, tag="roll-90")),
             ("seat4lower", shift_plan(plan, dz=-0.010, depth_delta=-0.004,
                                       tag="lower"))]
    for tag, candidate in rungs[int(start):]:
        if candidate is None:
            continue
        if not motion_ok() or elapsed() > SEAT_DEADLINE_S:
            log("%s: seat ladder closed (t %.0f s)" % (tag, elapsed()))
            break
        res = attempt(candidate, tag, seat_tol=0.030)
        if res is not None:
            aperture_class(res["pads"], tag)
            return candidate, res, tag
        log("%s: no closure from this executor mode; next rung" % tag)
    return None, None, "none"


def panel_face_closure(pads):
    """True when a closure looks like the pads meeting the panel, not the knob."""
    if pads is None:
        return False
    hi = float(np.max(pads))
    lo = float(np.min(pads))
    return bool(hi >= PANEL_FACE_HI_RAD or lo >= PANEL_FACE_LO_RAD)


def reseat_tangential(plan, tag="seat", tries=2, shift_first=False):
    """Seat, and on a panel-face closure re-seat along the tangential axis.

    The aim comes from a point mask on a ~30 mm knob, so the most likely seat
    error is lateral along the drawer front: one finger then closes past the
    knob and reads the open stop while the other rests on the panel.  With
    ``shift_first`` the caller has already decided that this grip does not
    transmit, so the first thing spent is a lateral shift rather than another
    seat in the same place.
    """
    res = None
    if not shift_first:
        res = attempt(plan, tag + "1", seat_tol=0.030)
        if res is None:
            log("%s: the roll+90 seat was rejected with no pad reading; running "
                "the executor ladder" % tag)
            return seat_ladder(plan, start=1)
    for index in range(int(tries)):
        pads = None if res is None else res["pads"]
        if res is not None:
            aperture_class(pads, "%s%d" % (tag, index + 1))
        if res is not None and not shift_first and not panel_face_closure(pads):
            return plan, res, "clean"
        if not motion_ok() or elapsed() > SEAT_DEADLINE_S:
            log("%s: no clock left for a tangential re-seat" % tag)
            break
        sign = 1.0 if index % 2 == 0 else -1.0
        shift = sign * (0.010 + 0.004 * index)
        nxt = shift_plan(plan, du=shift, tag="du%+0.3f" % shift)
        log("%s: pads %s are the panel-face signature; re-seating %.3f m along "
            "the tangential axis" % (tag, np.round(pads, 4), shift))
        res2 = attempt(nxt, "%s-du%d" % (tag, index + 2), seat_tol=0.030)
        if res2 is None:
            log("%s: the tangential re-seat did not close; keeping the first"
                % tag)
            break
        plan, res = nxt, res2
        shift_first = False
    if res is not None:
        aperture_class(res["pads"], "%s-final" % tag)
    return plan, res, "shifted"


def knob_proj(reference, min_pts=4, max_span=0.12):
    """Front-face projection of the knob cloud along the frozen normal."""
    if reference is None:
        return None
    axis = np.asarray(reference["n"], dtype=float).reshape(3)
    for prompt in HANDLE_PROMPTS[:3]:
        got = pose_cloud(prompt, label="knob:%s" % prompt, min_pts=min_pts,
                         max_span=max_span)
        if got is None:
            continue
        log("knob sensor %r: %d pts, span %.3f m"
            % (prompt, len(got["pts"]), float(got["span"])))
        return float(np.percentile(got["pts"] @ axis, 90.0))
    return None


def pull_lab(plan, reference, prompt, bxy, tag, baseline, step_len=None,
             target=None, max_steps=None, floor=None, retreat_m=None,
             retry=True, z_bias=0.0, credit="front", knob_base=None,
             adapt=False, joint_fallback=False, blind_after=None,
             blind_max=3, preload_m=0.0):
    """Drag along the frozen normal; each generation-4 question is one argument.

    ``credit``  where travel comes from when the drawer-front mask is unusable:
                "front" (no credit, the gen-1..4 behaviour), "tcp" (dead-reckon
                the measured TCP displacement along the normal) or "knob" (the
                grasped knob cloud, with the front mask as the fallback).
    ``adapt``   shrink the step from the remaining distance and grow it back
                after a real gain (closed-loop servo).
    ``joint_fallback`` retry a rejected segment in joint space before stepping
                the base back.
    ``blind_after`` once this much travel is measured, issue up to ``blind_max``
                further segments without re-measuring the front.
    ``preload_m`` press this far into the front once, before the first segment.
    """
    arm = plan["arm"]
    target = OPEN_GOAL_M if target is None else float(target)
    step_len = PULL_STEP_M if step_len is None else float(step_len)
    cap_step = float(step_len)
    max_steps = MAX_PULL_STEPS if max_steps is None else int(max_steps)
    retreat_m = RETREAT_STEP_M if retreat_m is None else float(retreat_m)
    include_lift = not bool(plan.get("lock_lift", False))
    normal = np.asarray(plan["n"], dtype=float).reshape(3)
    stalled = 0
    retried = 0
    joint_used = 0
    blind_used = 0
    anchor = 0.0       # last accepted front-measured travel
    dr_since = 0.0     # TCP displacement along the normal since that reading
    if float(preload_m) > 1e-6:
        here = tcp_now(arm)
        if here is not None:
            goal = (np.asarray(here["pos"], dtype=float)
                    - normal * float(preload_m))
            cart_move(plan, goal, "%s-preload" % tag, allow_lift=include_lift)
            log("%s: pressed %.3f m into the front to square the pads"
                % (tag, float(preload_m)))
    for index in range(max_steps):
        if not motion_ok() or MOVE_BUDGET[0] <= 1 or elapsed() > T_PULL_END:
            log("%s: drag loop closed (t %.0f s, %d moves left)"
                % (tag, elapsed(), MOVE_BUDGET[0]))
            break
        here = tcp_now(arm)
        if here is None:
            break
        if adapt:
            remaining = max(0.0, target - float(RESULT["measured_m"]))
            step_len = float(np.clip(0.55 * remaining, MIN_STEP_M, cap_step))
        start = np.asarray(here["pos"], dtype=float)
        goal = step_goal(plan, here, step_len, z_bias)
        if floor is not None:
            goal_r = horizontal_radius(base_frame(), goal)
            if goal_r is not None and goal_r < float(floor):
                log("%s: next segment would take the wrist to a %.3f m base "
                    "radius (floor %.3f m); stepping the base back first"
                    % (tag, goal_r, float(floor)))
                if base_retreat(retreat_m, tag="%s-back%d" % (tag, index + 1)):
                    RESULT["notes"].append("base-back")
                    here = tcp_now(arm)
                    if here is None:
                        break
                    start = np.asarray(here["pos"], dtype=float)
                    goal = step_goal(plan, here, step_len, z_bias)
        previous = float(RESULT["measured_m"])
        done = cart_move(plan, goal, "%s-pull%d" % (tag, index + 1),
                         allow_lift=include_lift)
        if (done is not None and done > 0.030 and joint_fallback
                and joint_used < 2 and motion_ok()):
            joint_used += 1
            log("%s: segment %d was rejected with a %.3f m residual; retrying "
                "the same target in joint space" % (tag, index + 1, done))
            alt = go_to(plan, goal, "%s-joint%d" % (tag, index + 1),
                        SEAT_TOL_M, include_lift=include_lift)
            if alt is not None and alt <= MAX_SEAT_TOL_M:
                done = alt
        if (done is not None and done > 0.030 and retry and retried < 1
                and floor is not None and motion_ok()):
            retried += 1
            log("%s: segment %d was rejected (residual %.3f m); one base step "
                "and one retry" % (tag, index + 1, done))
            if base_retreat(retreat_m, tag="%s-back%d" % (tag, index + 1)):
                RESULT["notes"].append("base-back-retry")
                here = tcp_now(arm)
                if here is not None:
                    start = np.asarray(here["pos"], dtype=float)
                    goal = step_goal(plan, here, step_len, z_bias)
                    done = cart_move(plan, goal,
                                     "%s-retry%d" % (tag, index + 1),
                                     allow_lift=include_lift)
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand, arm)
        pads = fingers(arm)
        kind = aperture_class(pads, "%s-pull%d" % (tag, index + 1))
        RESULT["commanded_m"] = float(RESULT["commanded_m"] + step_len)
        end = tcp_now(arm)
        if end is not None:
            dr_since += float((np.asarray(end["pos"], dtype=float) - start)
                              @ normal)
        pad_text = "n/a" if pads is None else str(np.round(pads, 4))
        residual_text = "n/a" if done is None else "%.3f m" % done
        blind = (blind_after is not None
                 and float(RESULT["measured_m"]) >= float(blind_after)
                 and blind_used < int(blind_max))
        front_now = None
        knob_now = None
        if not blind and elapsed() < T_PULL_END and MOVE_BUDGET[0] > 1:
            if credit == "knob":
                knob_now = knob_proj(reference)
            if knob_now is None:
                front_now = measure_front(reference, prompt, bxy)
        if blind:
            blind_used += 1
            log("%s-pull%d: blind segment (travel already %.3f m), held=%s, "
                "pads=%s (%s), residual %s, no re-measurement"
                % (tag, index + 1, float(RESULT["measured_m"]), held, pad_text,
                   kind, residual_text))
            empty = bool(pads is not None
                         and float(np.max(pads)) <= EMPTY_PAD_RAD)
            if (not held) and empty:
                log("%s: the pads are empty and empty-handed; stop the blind "
                    "burst" % tag)
                break
            stalled = 0   # a blind segment carries no stall evidence
        elif knob_now is not None and knob_base is not None:
            travel = float(knob_now - float(knob_base))
            RESULT["measurements"] += 1
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            anchor = float(RESULT["measured_m"])
            dr_since = 0.0
            log("%s-pull%d: knob-mask travel %.3f m, residual %s, held=%s, "
                "pads=%s (%s), episode travel %.3f m"
                % (tag, index + 1, travel, residual_text, held, pad_text, kind,
                   float(RESULT["measured_m"])))
        elif front_now is not None and baseline is not None:
            travel = float(front_now - baseline)
            RESULT["measurements"] += 1
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            anchor = travel
            dr_since = 0.0
            now_here = tcp_now(arm)
            radius = (None if now_here is None
                      else horizontal_radius(base_frame(), now_here["pos"]))
            log("%s-pull%d: residual %s, held=%s, pads=%s (%s), front %.3f, "
                "episode travel %.3f m, base->tcp radius %s"
                % (tag, index + 1, residual_text, held, pad_text, kind,
                   front_now, float(RESULT["measured_m"]),
                   "n/a" if radius is None else "%.3f" % radius))
        elif credit == "tcp" and abs(dr_since) >= 0.5 * step_len:
            travel = float(anchor + dr_since)
            if travel > float(RESULT["measured_m"]):
                RESULT["measured_m"] = travel
                RESULT["opened_m"] = travel
            log("%s-pull%d: no usable front mask, but the TCP moved %+.3f m "
                "along the normal; crediting %.3f m of travel (dead reckoning)"
                % (tag, index + 1, dr_since, float(RESULT["measured_m"])))
        else:
            log("%s-pull%d: residual %s, held=%s, pads=%s (%s), no usable "
                "fresh front mask; the %.3f m command is NOT credited"
                % (tag, index + 1, residual_text, held, pad_text, kind,
                   step_len))
        if float(RESULT["measured_m"]) >= target:
            log("%s: episode travel %.3f m reached the %.3f m goal"
                % (tag, float(RESULT["measured_m"]), target))
            break
        gained = float(RESULT["measured_m"]) - previous
        if gained < 0.4 * step_len:
            stalled += 1
            log("%s: segment gain %.3f m is below 40%% of the %.3f m command "
                "(stall %d)" % (tag, gained, step_len, stalled))
            if adapt:
                step_len = float(max(MIN_STEP_M, 0.6 * step_len))
                log("%s: shrinking the next segment to %.3f m"
                    % (tag, step_len))
            if stalled >= 2:
                log("%s: the front stopped following the segments" % tag)
                break
        else:
            stalled = 0
            if adapt:
                step_len = float(min(cap_step, 1.25 * step_len))
        if not held and gained < MIN_ANY_GAIN_M:
            log("%s: no contact and no travel; stop dragging" % tag)
            break
    return float(RESULT["measured_m"])


def pull_base_gain(plan, reference, prompt, bxy, tag, baseline, step_m=0.040,
                   target=None, max_steps=3, handoff_gain_m=0.020):
    """Base steps with a frozen wrist; hand off when a step stops paying."""
    target = OPEN_GOAL_M if target is None else float(target)
    for index in range(int(max_steps)):
        if not motion_ok() or elapsed() > T_PULL_END:
            log("%s: base phase closed (t %.0f s)" % (tag, elapsed()))
            break
        previous = float(RESULT["measured_m"])
        moved = base_retreat(step_m, tag="%s-b%d" % (tag, index + 1))
        held = call("%s-held%d" % (tag, index + 1), check_object_in_hand,
                    plan["arm"])
        pads = fingers(plan["arm"])
        kind = aperture_class(pads, "%s-b%d" % (tag, index + 1))
        front_now = measure_front(reference, prompt, bxy)
        if front_now is None or baseline is None:
            log("%s-b%d: no usable front mask; base move %s not credited"
                % (tag, index + 1, moved))
            continue
        travel = float(front_now - baseline)
        RESULT["measurements"] += 1
        if travel > float(RESULT["measured_m"]):
            RESULT["measured_m"] = travel
            RESULT["opened_m"] = travel
        log("%s-b%d: base moved=%s, held=%s, pads=%s (%s), front %.3f, "
            "episode travel %.3f m"
            % (tag, index + 1, moved, held,
               "n/a" if pads is None else np.round(pads, 4), kind, front_now,
               float(RESULT["measured_m"])))
        if float(RESULT["measured_m"]) >= target:
            return float(RESULT["measured_m"])
        gained = float(RESULT["measured_m"]) - previous
        if gained < float(handoff_gain_m):
            log("%s: base step gained %.3f m (< %.3f m); handing the rest of "
                "the travel to the arm" % (tag, gained, float(handoff_gain_m)))
            break
    return float(RESULT["measured_m"])


# --- policy ---
PULL_TARGET = OPEN_GOAL_M


def policy():
    look = dock_and_look()
    if look is None:
        return
    frame, prompt, baseline = look["frame"], look["prompt"], look["baseline"]
    plan = flat_plan(look["aim"], frame, look["depth"], roll=90.0,
                     tag="roll+90")
    RESULT["tilt_deg"] = 0.0
    RESULT["arm"] = int(plan["arm"])
    plan, res, tag = seat_ladder(plan)
    if res is None:
        log("no executor mode closed the pads on the knob; nothing to drag")
        finish()
        return
    RESULT["rounds"] += 1
    RESULT["notes"].append("seat:%s" % tag)
    log("seated with %s (residual %.3f m); dragging with dead-reckoned credit "
        "from the TCP when the front mask is unusable" % (tag, res["seat_error"]))
    pull_lab(plan, frame, prompt, base_xyz(), "tcp", baseline,
             step_len=PULL_STEP_M, target=PULL_TARGET,
             max_steps=PULL_ROUND_STEPS, floor=REACH_FLOOR_M, retry=True,
             credit="tcp")
    call("final-open", open_gripper, plan["arm"])
    finish()


try:
    policy()
except Exception:  # never let a policy error fail the episode outright
    log("policy raised:\n%s" % traceback.format_exc())
    RESULT["notes"].append("exception")
finally:
    RESULT["seconds"] = round(elapsed(), 2)
    log("END %s" % RESULT)

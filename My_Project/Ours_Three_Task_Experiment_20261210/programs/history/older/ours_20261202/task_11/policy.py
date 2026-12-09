"""Pull open the drawer of the white bedside table - single-look, short program.

The lean variant of the drawer-pull pipeline.  It deliberately spends far fewer
public calls than the full ladder program:

  * one perception look only (the drawer front and the knob), taken from the
    start pose, and the aim is fixed from that look; the closer re-detection is
    skipped so the program keeps working when the standoff capture comes back as
    a background/table-top patch, which is a common text-prompt failure here;
  * the base drives straight to a close working standoff in one or two relative
    moves, because the recorded successful pulls all closed the pads at roughly
    0.41-0.50 m from the front and never needed a long approach;
  * the seat is a single straight-in plan at the knob height (with one height
    retry and one wake-up creep when the wrist cannot reach), and the opening
    stroke is a pure torso tractor: repeated short base retreats along the
    measured outward normal with a fresh front-face measurement after each one.

Few calls means less to go wrong and a much shorter wall-clock run; the price is
that a bad first detection is not repaired by a second look.
"""

import time

import numpy as np

T0 = time.time()

# ------------------------------------------------------------------ tunables
DEADLINE_S = 186.0        # stop issuing commands after this many seconds
T_GRASP_END = 112.0       # do not start a new grip plan after this
NAV_TARGET_R = 0.535      # base->aim planar radius to work from
NAV_MAX_CALLS = 2
NAV_CREEP = 0.085         # extra approach when the wrist cannot reach
CREEP_MIN_R = 0.355       # never drive closer than this to the aim
IK_BUDGET = 26
PREGRASP_GAP = 0.060      # stand-off of the pregrasp point along +n
AIM_Z = 0.598             # knob height prior for this bedside table
AIM_Z_BAND = (0.585, 0.620)
KNOB_Z_BAND = (0.545, 0.690)   # plausible knob centre height in a capture
NO_KNOB_FRONT_GAP = 0.017      # knob protrusion used when no knob is detected
OPEN_TARGET_M = 0.190     # measured front-face travel that counts as open
DRAG_STEP_M = 0.040
BASE_PULL_M = 0.130
PULL_ROUNDS = 5

DRAWER_PROMPTS = ("drawer",)
KNOB_PROMPTS = ("drawer knob", "knob")

# z band a drawer front of this furniture occupies; used to throw away the
# classic prompt failures (ceiling/background patch, floor, robot base)
PANEL_Z_MEDIAN_BAND = (0.18, 0.90)

log_lines = []


def log(msg):
    stamp = "%6.1fs" % (time.time() - T0)
    log_lines.append("%s %s" % (stamp, msg))
    print("[knobtractor %s] %s" % (stamp, msg), flush=True)


# ------------------------------------------------------------------- vectors
def vec(value, size=3):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).ravel()
    except Exception:
        return None
    if out.size < size or not np.all(np.isfinite(out[:size])):
        return None
    return out[:size].copy()


def unit(value):
    v = np.asarray(value, dtype=float).reshape(3)
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return np.array([1.0, 0.0, 0.0])
    return v / n


def flat(value):
    return unit([value[0], value[1], 0.0])


def horizontal_perp(n):
    return np.array([-n[1], n[0], 0.0])


def quat_wxyz(approach, closing):
    """Quaternion (w,x,y,z) whose x column is the approach, y column the closing."""
    a = unit(approach)
    c = np.asarray(closing, dtype=float).reshape(3)
    c = c - a * float(c @ a)
    if float(np.linalg.norm(c)) < 1e-6:
        c = np.cross(a, [0.0, 0.0, 1.0])
    c = unit(c)
    b = np.cross(a, c)
    m = np.column_stack([a, c, b])
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = np.sqrt(tr + 1.0) * 2.0
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
             (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s,
             (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s,
             (m[1, 2] + m[2, 1]) / s]
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s,
             (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    out = np.asarray(q, dtype=float)
    return out / max(float(np.linalg.norm(out)), 1e-9)


# ------------------------------------------------------------------ plumbing
class Robot(object):
    """Every public tool call funnels through here and never raises."""

    def __init__(self, public, deadline):
        self.p = public
        self.deadline = float(deadline)
        self.halt = None
        self.ik_calls = 0
        self.moves = 0
        self.last_error = None

    def left(self):
        return self.deadline - (time.time() - T0)

    def alive(self):
        return self.halt is None and self.left() > 0.0

    def tool(self, name, *args, **kwargs):
        if self.halt is not None:
            return None
        fn = getattr(self.p, name, None)
        if fn is None:
            log("%s: not published" % name)
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:                       # tool failures are data
            text = str(exc)
            low = text.lower()
            if ("terminat" in low or "expired" in low or "disabled" in low
                    or "episode is over" in low):
                self.halt = text
                log("HALT latched from %s: %s" % (name, text[:150]))
            else:
                self.last_error = text
                log("%s failed: %s" % (name, text.strip().splitlines()[0][:150]))
            return None

    def ik(self, position, quat, arm=0):
        """Read-only solve_ik with a budget; None when unreachable."""
        if self.ik_calls >= IK_BUDGET or not self.alive():
            return None
        self.ik_calls += 1
        out = self.tool("solve_ik", np.asarray(position, dtype=float).reshape(3),
                        np.asarray(quat, dtype=float).reshape(4), int(arm),
                        include_lift=True)
        return vec(out, 20)

    def move(self, joints, max_steps=60, label=""):
        if joints is None or not self.alive():
            return False
        self.moves += 1
        ok = self.tool("move_to_joint_positions", joints, int(max_steps), 10)
        log("move %-16s -> %s (moves %d)" % (label, bool(ok), self.moves))
        return bool(ok)

    def tcp(self, arm=0):
        out = self.tool("get_current_eef_pose", int(arm))
        if out is None:
            return None
        return vec(out[0], 3)

    def tcp_quat(self, arm=0):
        out = self.tool("get_current_eef_pose", int(arm))
        if out is None:
            return None
        q = vec(out[1], 4)
        if q is None:
            return None
        return np.array([q[3], q[0], q[1], q[2]])       # xyzw -> wxyz

    def base(self):
        out = self.tool("get_robot_position")
        if out is None:
            return None
        pos = vec(out[0], 3)
        yaw = None
        try:
            yaw = float(np.asarray(out[2], dtype=float).ravel()[0])
        except Exception:
            quat = vec(out[1], 4)
            if quat is not None:
                yaw = float(np.arctan2(2.0 * (quat[3] * quat[2] + quat[0] * quat[1]),
                                       1.0 - 2.0 * (quat[1] ** 2 + quat[2] ** 2)))
        if pos is None or yaw is None or not np.isfinite(yaw):
            return None
        return {"pos": pos, "yaw": yaw}


# --------------------------------------------------------------- perception
def pose_parts(out):
    """(centre, points) of a public get_object_pose result, or None."""
    if not isinstance(out, (tuple, list)) or len(out) < 4:
        return None
    pos = vec(out[0], 3)
    if pos is None or out[3] is None:
        return None
    try:
        pts = np.asarray(out[3], dtype=float).reshape(-1, 3)
    except Exception:
        return None
    keep = np.all(np.isfinite(pts), axis=1)
    pts = pts[keep]
    if pts.shape[0] < 3:
        return None
    extent = None
    try:
        if out[2] is not None:
            extent = np.asarray(out[2], dtype=float).ravel()
    except Exception:
        extent = None
    return {"cen": pos, "pts": pts, "extent": extent}


def horizontal_normal(pts, toward):
    """Outward horizontal normal of a vertical-ish patch (sign towards `toward`)."""
    centred = pts - pts.mean(axis=0)
    normal = None
    try:
        _w, v = np.linalg.eigh(np.cov(centred.T))
        normal = v[:, 0]
    except Exception:
        normal = None
    if normal is None or abs(float(normal[2])) > 0.75:
        normal = np.array([toward[0], toward[1], 0.0])
    n = flat(normal)
    if float(n @ flat(toward)) < 0.0:
        n = -n
    return n


def panel_from(got, base, prior):
    """Descriptor of one observed drawer-front patch, or (None, reason)."""
    pts = got["pts"]
    keep = (pts[:, 2] > -0.10) & (pts[:, 2] < 1.10)
    subs = pts[keep]
    if subs.shape[0] < 30:
        return None, "too few points (%d)" % subs.shape[0]
    cen = subs.mean(axis=0)
    z_med = float(np.median(subs[:, 2]))
    if not (PANEL_Z_MEDIAN_BAND[0] <= z_med <= PANEL_Z_MEDIAN_BAND[1]):
        return None, "height gate (z median %.2f)" % z_med
    span_y = float(np.ptp(subs[:, 1]))
    span_z = float(np.ptp(subs[:, 2]))
    if span_y < 0.12 or span_y > 0.95:
        return None, "lateral span %.2f" % span_y
    if span_z > 0.70:
        return None, "vertical span %.2f" % span_z
    if prior is not None:
        off = float(np.hypot(cen[0] - prior["cen"][0], cen[1] - prior["cen"][1]))
        if off > 0.32:
            return None, "%.2f m from the previous patch" % off
    toward = (base["pos"] - cen) if base is not None else np.array([1.0, 0.0, 0.0])
    n = horizontal_normal(subs, toward)
    proj = subs @ n
    hi = float(np.percentile(proj, 85.0))
    face = subs[proj >= hi - 0.035]
    if face.shape[0] < 10:
        face = subs
    t = horizontal_perp(n)
    z_lo = float(np.percentile(face[:, 2], 5.0))
    z_hi = float(np.percentile(face[:, 2], 95.0))
    front = float(np.percentile(face @ n, 80.0))
    t_mid = float(np.median(face @ t))
    return {"n": n, "t": t, "front": front, "t_mid": t_mid,
            "z_lo": z_lo, "z_hi": z_hi, "cen": cen,
            "z_med": z_med}, "ok"


def find_panel(robot, base, prior):
    """Best drawer-front patch over the prompt list (first plausible one wins)."""
    for prompt in DRAWER_PROMPTS:
        if not robot.alive():
            return None
        got = pose_parts(robot.tool("get_object_pose", prompt, return_bbox_extent=True))
        if got is None:
            continue
        info, why = panel_from(got, base, prior)
        if info is None:
            log("panel prompt %-18s n=%4d -> rejected (%s)"
                % (prompt, got["pts"].shape[0], why))
            continue
        log("panel prompt %-18s n=%4d n_hat=%s front=%.3f t_mid=%+.3f z=[%.2f,%.2f]"
            % (prompt, got["pts"].shape[0], np.round(info["n"], 3).tolist(),
               info["front"], info["t_mid"], info["z_lo"], info["z_hi"]))
        info["prompt"] = prompt
        return info
    return None


def find_knob(robot, panel):
    """Knob/pull capture that really sits on the observed front face, or None."""
    n, t = panel["n"], panel["t"]
    for prompt in KNOB_PROMPTS:
        if not robot.alive():
            return None
        got = pose_parts(robot.tool("get_object_pose", prompt, return_bbox_extent=True))
        if got is None:
            continue
        pts = got["pts"]
        cen = pts.mean(axis=0)
        span = float(np.ptp(pts, axis=0).max())
        d_front = float(cen @ n) - float(panel["front"])
        d_t = float(cen @ t) - float(panel["t_mid"])
        log("knob prompt %-16s n=%3d cen=%s span=%.3f d_front=%+.3f d_t=%+.3f"
            % (prompt, pts.shape[0], np.round(cen, 3).tolist(), span, d_front, d_t))
        if span > 0.13:
            log("  rejected (larger than a knob)")
            continue
        if not (-0.070 <= d_front <= 0.120):
            log("  rejected (not on the front face)")
            continue
        if abs(d_t) > 0.22:
            log("  rejected (off to the side of the panel centre)")
            continue
        if not (KNOB_Z_BAND[0] <= cen[2] <= KNOB_Z_BAND[1]):
            log("  rejected (height %.3f outside the knob band)" % cen[2])
            continue
        log("  accepted as the knob")
        return {"cen": cen, "span": span, "prompt": prompt}
    return None


def aim_from(panel, knob):
    """World grip point: knob centre when seen, else the front face at knob height."""
    n, t = panel["n"], panel["t"]
    if knob is not None:
        aim = knob["cen"].copy()
        aim = aim + n * 0.004                       # pad mid-thickness
        z = float(np.clip(knob["cen"][2], AIM_Z_BAND[0], AIM_Z_BAND[1]))
        src = "knob:" + str(knob["prompt"])
    else:
        aim = n * (float(panel["front"]) + NO_KNOB_FRONT_GAP) + t * float(panel["t_mid"])
        z = AIM_Z
        # only follow the measured panel when it clearly does not contain the
        # knob height (e.g. a patch of the lower half of the front)
        if panel["z_hi"] < AIM_Z - 0.03:
            z = float(min(AIM_Z, panel["z_hi"] - 0.015))
        if panel["z_lo"] > AIM_Z + 0.03:
            z = float(max(AIM_Z, panel["z_lo"] + 0.015))
        src = "panel(prior height)"
    aim[2] = z
    log("aim=%s (%s)" % (np.round(aim, 3).tolist(), src))
    return aim, src


# --------------------------------------------------------------- navigation
def planar(base, aim):
    d = np.asarray(aim, dtype=float).reshape(3) - np.asarray(base["pos"], dtype=float)
    cy, sy = np.cos(base["yaw"]), np.sin(base["yaw"])
    return {"forward": float(d[0] * cy + d[1] * sy),
            "lateral": float(-d[0] * sy + d[1] * cy),
            "radius": float(np.hypot(d[0], d[1])),
            "bearing": float(np.arctan2(-d[0] * sy + d[1] * cy, d[0] * cy + d[1] * sy))}


def navigate(robot, aim, tag="nav", target_r=NAV_TARGET_R, max_calls=NAV_MAX_CALLS):
    """Turn the base onto the aim bearing and drive to the working standoff."""
    for index in range(max_calls):
        if not robot.alive() or robot.left() < 75.0:
            log("%s: no time for base motion" % tag)
            break
        base = robot.base()
        if base is None:
            break
        geo = planar(base, aim)
        log("%s%d: r=%.3f bearing=%+.3f base=%s"
            % (tag, index + 1, geo["radius"], geo["bearing"],
               np.round(base["pos"][:2], 3).tolist()))
        if geo["radius"] <= target_r + 0.03 and abs(geo["bearing"]) <= 0.10:
            break
        dyaw = float(np.clip(geo["bearing"], -0.35, 0.35)) if abs(geo["bearing"]) > 0.08 else 0.0
        forward = 0.0
        if abs(geo["bearing"]) <= 0.70:
            forward = float(np.clip(geo["radius"] - target_r, -0.28, 0.28))
            if abs(forward) < 0.05:
                forward = 0.0
        if forward == 0.0 and dyaw == 0.0:
            break
        result = robot.tool("navigate_relative", forward_m=forward, lateral_m=0.0,
                            delta_yaw=dyaw)
        log("%s%d: navigate(forward=%+.3f yaw=%+.3f) -> %s"
            % (tag, index + 1, forward, dyaw,
               bool(isinstance(result, dict) and result.get("success"))))
    final = robot.base()
    if final is None:
        return False
    geo = planar(final, aim)
    ok = bool(geo["radius"] <= target_r + 0.12 and abs(geo["bearing"]) <= 0.25)
    log("%s: base=%s r=%.3f bearing=%+.3f usable=%s"
        % (tag, np.round(final["pos"], 3).tolist(), geo["radius"], geo["bearing"], ok))
    return ok


def creep(robot, aim, amount=NAV_CREEP, tag="creep"):
    base = robot.base()
    if base is None:
        return False
    geo = planar(base, aim)
    step = min(amount, max(0.0, geo["radius"] - CREEP_MIN_R))
    if step < 0.035:
        log("%s: already as close as allowed (r=%.3f)" % (tag, geo["radius"]))
        return False
    result = robot.tool("navigate_relative", forward_m=float(step), lateral_m=0.0,
                        delta_yaw=float(np.clip(geo["bearing"], -0.12, 0.12)))
    log("%s: forward %.3f yaw %+.3f -> %s"
        % (tag, step, geo["bearing"], bool(isinstance(result, dict) and result.get("success"))))
    return True


# -------------------------------------------------------------------- grasp
def seat_plans(n, t, aim):
    """Ordered seat ladder: height offset first, then depth, then wrist tilt.

    The first plan is the plain straight-in seat at the knob height; the next
    ones search a small height band (a knob capture can be a few millimetres
    high or low) and two seat depths before any wrist tilt is spent, because the
    recorded successes all closed the pads with a nearly straight wrist.
    """
    order = [(0.000, 0.0, 0.0, 0.004), (0.011, 0.0, 0.0, 0.004),
             (-0.011, 0.0, 0.0, 0.004), (0.000, 0.0, 0.0, 0.014)]
    plans = []
    for z_off, tilt, yaw, depth in order:
        approach = (-n * np.cos(np.deg2rad(tilt))
                    + np.array([0.0, 0.0, np.sin(np.deg2rad(tilt))]))
        ca, sa = np.cos(np.deg2rad(yaw)), np.sin(np.deg2rad(yaw))
        approach = np.array([ca * approach[0] - sa * approach[1],
                             sa * approach[0] + ca * approach[1],
                             approach[2]])
        approach = unit(approach)
        plans.append({"tilt": tilt, "yaw": yaw, "depth": depth, "z_off": z_off,
                      "approach": approach,
                      "quat": quat_wxyz(approach, t),
                      "target": aim - n * depth + np.array([0.0, 0.0, z_off])})
    return plans


def hand_move(robot, target, quat, arm):
    """Fallback Cartesian channel: the published move_hand tool."""
    q = np.asarray(quat, dtype=float).reshape(4)
    xyzw = np.array([q[1], q[2], q[3], q[0]])
    ok = robot.tool("move_hand", (np.asarray(target, dtype=float).reshape(3), xyzw),
                    int(arm), True)
    log("move_hand to %s -> %s" % (np.round(np.asarray(target).reshape(3), 3).tolist(), ok))
    return bool(ok)


def grasp(robot, plan, arm, tag="grasp"):
    """Pregrasp -> seat -> close -> verify.  Returns the achieved grip or None."""
    pregrasp = plan["target"] - plan["approach"] * PREGRASP_GAP
    robot.tool("open_gripper", int(arm))
    joints = robot.ik(pregrasp, plan["quat"], arm)
    if joints is None:
        log("%s: pregrasp IK unreachable (arm %d tilt %+.0f)" % (tag, arm, plan["tilt"]))
        return None
    robot.move(joints, 60, tag + "-pre")
    here = robot.tcp(arm)
    pre_err = None if here is None else float(np.linalg.norm(here - pregrasp))
    if pre_err is None or pre_err > 0.060:
        log("%s: pregrasp not reached (%s m)"
            % (tag, "n/a" if pre_err is None else "%.3f" % pre_err))
        return None
    joints = robot.ik(plan["target"], plan["quat"], arm)
    if joints is None:
        log("%s: seat IK unreachable" % tag)
        if not hand_move(robot, plan["target"], plan["quat"], arm):
            return None
    else:
        robot.move(joints, 60, tag + "-seat")
    here = robot.tcp(arm)
    seat_err = None if here is None else float(np.linalg.norm(here - plan["target"]))
    if seat_err is None or seat_err > 0.060:
        log("%s: seat not reached (%s m)"
            % (tag, "n/a" if seat_err is None else "%.3f" % seat_err))
        return None
    closed = robot.tool("close_gripper", int(arm))
    held = robot.tool("check_object_in_hand", int(arm))
    log("%s: closed=%s held=%s seat_err=%.3f tilt=%+.0f yaw=%+.0f depth=%.3f z=%.3f"
        % (tag, closed, held, seat_err, plan["tilt"], plan["yaw"], plan["depth"],
           float(plan["target"][2])))
    return {"arm": int(arm), "quat": plan["quat"], "held": bool(held),
            "seat_err": float(seat_err), "target": plan["target"].copy()}


def reachable(robot, plan, arm=0):
    return robot.ik(plan["target"], plan["quat"], arm) is not None


# ------------------------------------------------------------------ pulling
def measure_front(robot, n, ref, tags=("drawer", "nightstand drawer")):
    """Outward front offset of the drawer cloud near `ref`, or None."""
    for prompt in tags:
        got = pose_parts(robot.tool("get_object_pose", prompt, return_bbox_extent=True))
        if got is None:
            continue
        pts = got["pts"]
        keep = ((pts[:, 2] > 0.18) & (pts[:, 2] < 0.95)
                & (np.abs(pts[:, 1] - ref[1]) < 0.32)
                & (np.abs(pts[:, 0] - ref[0]) < 0.30))
        subs = pts[keep]
        if subs.shape[0] < 25:
            log("front measure %-16s n=%4d -> %d in gate, skipped"
                % (prompt, pts.shape[0], subs.shape[0]))
            continue
        return float(np.percentile(subs @ n, 80.0))
    return None


def drag_step(robot, grip, n, step_m):
    here = robot.tcp(grip["arm"])
    if here is None:
        return False
    target = here + n * float(step_m)
    quat = robot.tcp_quat(grip["arm"])
    if quat is None:
        quat = grip["quat"]
    joints = robot.ik(target, quat, grip["arm"])
    if joints is None:
        log("drag: IK unreachable at %s" % np.round(target, 3).tolist())
        return False
    now = vec(robot.tool("get_current_joint_positions"), 20)
    if now is not None:
        lo = 4 if grip["arm"] == 0 else 10
        jump = float(np.max(np.abs(joints[lo:lo + 6] - now[lo:lo + 6])))
        if jump > 0.80:
            log("drag: IK solution jumps the arm by %.2f rad; rejected" % jump)
            return False
    robot.move(joints, 45, "drag")
    return True


def base_pull(robot, n, dist_m):
    base = robot.base()
    if base is None:
        return False
    cy, sy = np.cos(base["yaw"]), np.sin(base["yaw"])
    fx = float(n[0] * cy + n[1] * sy)
    fy = float(-n[0] * sy + n[1] * cy)
    result = robot.tool("navigate_relative", forward_m=float(dist_m * fx),
                        lateral_m=float(dist_m * fy), delta_yaw=0.0)
    log("base-pull %.2f m (fwd %+.3f lat %+.3f) -> %s"
        % (dist_m, dist_m * fx, dist_m * fy,
           bool(isinstance(result, dict) and result.get("success"))))
    return True


# ------------------------------------------------------------------- driver
def run_task(public, tools):
    robot = Robot(public, DEADLINE_S)
    summary = {"opened_m": 0.0, "strategy": "single-look + pure base tractor",
               "grip": None, "notes": []}
    log("start")
    robot.tool("get_env_observation")
    base = robot.base()

    panel = find_panel(robot, base, None)
    if panel is None:
        log("no drawer front detected; ending")
        summary["notes"].append("no panel")
        return summary
    n, t = panel["n"], panel["t"]
    knob = find_knob(robot, panel)
    aim, src = aim_from(panel, knob)
    summary["aim_source"] = src
    ref = panel["cen"].copy()

    navigate(robot, aim, tag="nav")

    # ------------------------------------------------------------------
    # No second look: this program trusts the single start-pose capture, so a
    # mis-detection at the standoff cannot replace a good first measurement.
    # The aim keeps the height/depth of the first look and is only advanced by
    # the measured travel of the front face during the pull.
    # ------------------------------------------------------------------
    # read-only reach probe; creep closer while the wrist cannot seat
    for attempt in range(3):
        if not robot.alive() or robot.left() < 95.0:
            break
        plan = seat_plans(n, t, aim)[0]
        if reachable(robot, plan, 0):
            log("reach probe %d: seat reachable at r-standoff" % (attempt + 1))
            break
        log("reach probe %d at %s unreachable; creeping in"
            % (attempt + 1, np.round(plan["target"], 3).tolist()))
        if not creep(robot, aim):
            break

    grip = None
    sealed = None            # seated and closed but the sensor says nothing is in the pads
    for index, plan in enumerate(seat_plans(n, t, aim)):
        if not robot.alive() or robot.left() < 62.0 or robot.moves >= 12:
            break
        if (time.time() - T0) > T_GRASP_END:
            log("grasp window closed")
            break
        if index > 2:
            break                                  # ladder spent; nothing held
        arms = (0,)
        for arm in arms:
            got = grasp(robot, plan, arm, tag="grip%d" % (index + 1))
            if got is None:
                continue
            if got["held"]:
                grip = got
                break
            sealed = sealed or got
            # a closed hand on an empty pad is not a grip: move on to the next
            # point of the height/depth ladder instead of pulling with nothing
            robot.tool("open_gripper", int(arm))
        if grip is not None:
            break
    if grip is None and sealed is not None:
        log("no held grip after the ladder; the last seat was empty, ending")
    summary["grip"] = None if grip is None else {"arm": grip["arm"],
                                                "held": grip["held"],
                                                "seat_err": grip["seat_err"]}

    if grip is None:
        log("no grip was achieved; ending")
        summary["notes"].append("no grip")
        return summary

    # ------------------------------------------------------- open the drawer
    baseline = measure_front(robot, n, ref)
    if baseline is None:
        baseline = float(aim @ n) + 0.030
        log("no baseline cloud; using the aim projection %.3f" % baseline)
    else:
        log("front baseline %.3f" % baseline)

    best = 0.0
    pulls = 0
    idle = 0
    while (robot.alive() and robot.left() > 22.0 and best < OPEN_TARGET_M
           and pulls < PULL_ROUNDS):
        held = robot.tool("check_object_in_hand", grip["arm"])
        if held is None:
            held = grip.get("held")
        if held is False:
            log("grip lost at travel %.3f; the tractor cannot open the drawer alone" % best)
            break
        base_pull(robot, n, BASE_PULL_M)
        pulls += 1
        now = measure_front(robot, n, ref)
        if now is None:
            log("no fresh drawer cloud; keeping the last measurement")
            continue
        travel = float(now - baseline)
        gain = travel - best
        log("travel %.3f m (front %.3f, pulls=%d)" % (travel, now, pulls))
        if travel > best:
            best = travel
        if gain >= 0.008:
            idle = 0
        else:
            idle += 1
            if idle >= 2:
                log("the front stopped following the base; stopping at %.3f m" % best)
                break

    summary["opened_m"] = float(best)
    log("done: measured travel %.3f m after %.1f s (%d ik, %d moves)"
        % (best, time.time() - T0, robot.ik_calls, robot.moves))
    return summary

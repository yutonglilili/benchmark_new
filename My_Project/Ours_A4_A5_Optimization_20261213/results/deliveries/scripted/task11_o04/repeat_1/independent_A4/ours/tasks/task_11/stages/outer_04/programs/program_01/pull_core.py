"""Lift2 core rev5: drawer pull with a measured-residual seat closure.

The revision-4 pipeline is kept (panel/knob localization, aim-bearing base
approach with a read-only IK probe, joint-space seat ladder, measured drag) and
the missing consumer decision is added: a measured seat shortfall is turned into
ONE bounded, frame-corrected base step by the ``trial_w04_p01`` planner and then
re-measured.  Only verdict=corrective_step commands motion; already_inside
commands none and lets the measured gate close; infeasible/undetermined command
none at all.  A model prediction is never read as a seat, a grip or a contact.
"""
import time
import traceback

import numpy as np
from scipy.spatial.transform import Rotation as Rot

W04 = "trial_w04_p01"
P01 = "trial_w01_p01"
P01_LIM = {"position_m": 0.020, "orientation_rad": 0.20944, "roll_rad": 0.34907,
           "pitch_rad": 0.55851, "yaw_rad": 0.08727, "seat_depth_m": 0.020}
SEAT_LIM = {"position_m": 0.020, "seat_depth_m": 0.020, "roll_rad": 0.34907,
            "pitch_rad": 0.55851, "yaw_rad": 0.08727,
            "joint4_range_m": [0.0, 0.46]}
SEAT_CAPS = {"forward_m": 0.18, "lateral_m": 0.12, "delta_yaw_rad": 0.30}
CFG_MAIN = {"use_p01": True, "max_corrections": 1, "correction_budget": 2,
            "close_tol_m": 0.050}
CFG_LEAN = {"use_p01": False, "max_corrections": 2, "correction_budget": 4,
            "close_tol_m": 0.050}

T_NAV_END = 95.0
T_SEAT_END = 165.0
T_PULL_END = 205.0
T_HARD_END = 232.0
IK0 = 13
MV0 = 26

PREGRASP_GAP_M = 0.060
KNOB_SEATS = ((0.0, 0.006), (0.018, 0.006), (-0.018, 0.006),
              (0.0, 0.016), (0.018, 0.016), (-0.018, 0.016))
FACE_SEATS = (0.004,)
TARGET_RADIAL_M = 0.62
NAV_MIN_RADIUS_M = 0.52
NAV_REACH_STEP_M = 0.07
NAV_STOP_GAP_M = 0.03
NAV_LATERAL_TOL_M = 0.07
NAV_FORWARD_MIN = 0.05
NAV_FORWARD_MAX = 0.28
NAV_LATERAL_MAX = 0.24
NAV_YAW_MAX = 0.30
NAV_YAW_DONE_RAD = 0.12
NAV_MIN_STEP_M = 0.020
NAV_MAX_CALLS = 4
TILT_DEGS = (20.0, -20.0, 32.0, -32.0)
PREGRASP_TOL_M = 0.035
SEAT_TOL_M = 0.030
MAX_SEAT_TOL_M = 0.050
PULL_TOL_M = 0.020
MAX_ATTEMPTS = 2
MAX_PLAN_TRIES = 4
STEP_LEN_M = 0.040
FIRST_STEP_M = 0.030
RETRY_STEP_M = 0.025
MAX_PULL_STEPS = 6
MAX_VDZ_M = 0.015
PULL_GUARD = 0.60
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
API_NAMES = ("get_env_observation", "get_object_pose",
             "get_current_joint_positions", "get_current_eef_pose",
             "get_robot_position", "solve_ik", "move_to_joint_positions",
             "navigate_relative", "move_lift", "open_gripper", "close_gripper",
             "check_object_in_hand", "point_prompt_molmo",
             "segment_sam3_point_prompt")
DEF = {"opened_m": 0.0, "measured_m": 0.0, "commanded_m": 0.0, "attempts": 0,
       "measurements": 0, "handle_source": None, "nav_calls": 0,
       "radius_m": None, "reach_ok": False, "tilt_deg": None,
       "seat_status": None, "notes": [], "seat_measured_m": None,
       "corrections": 0, "closure_verdict": None, "correction_step_m": 0.0,
       "correction_yaw_rad": 0.0, "closed_from_m": None}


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
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except Exception:
        return None
    if not np.isfinite(out):
        return None
    return out


def show(value, fmt="%.3f"):
    return "n/a" if value is None else fmt % float(value)


def as_point3(value, fill_z=0.0):
    out = vec(value)
    if out is None:
        return None
    if out.size >= 3:
        return np.array([out[0], out[1], out[2]], dtype=float)
    if out.size == 2:
        return np.array([out[0], out[1], float(fill_z)], dtype=float)
    return None


def wrap_angle(value):
    return float((float(value) + np.pi) % (2.0 * np.pi) - np.pi)


def quat_wxyz_from_axes(approach, closing):
    a = np.asarray(approach, dtype=float).reshape(3)
    a = a / max(float(np.linalg.norm(a)), 1e-9)
    c = np.asarray(closing, dtype=float).reshape(3)
    c = c - a * float(c @ a)
    c = c / max(float(np.linalg.norm(c)), 1e-9)
    b = np.cross(a, c)
    q = Rot.from_matrix(np.column_stack([a, c, b])).as_quat()
    return np.array([q[3], q[0], q[1], q[2]], dtype=float)


def front_frame(points, bxy):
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
    d = np.array([base_pt[0] - centre[0], base_pt[1] - centre[1], 0.0])
    nrm = float(np.linalg.norm(d))
    if nrm < 1e-3:
        return None
    n_out = d / nrm
    if len(pts) >= 20:
        proj = pts @ n_out
        band = pts[proj >= float(np.percentile(proj, 80.0))]
        if len(band) >= 15:
            try:
                _u, _s, vt = np.linalg.svd(band - band.mean(axis=0))
                normal = np.asarray(vt[2], dtype=float).reshape(3)
                if float(normal @ n_out) < 0.0:
                    normal = -normal
                if abs(float(normal[2])) < 0.45 and float(normal @ n_out) > 0.80:
                    normal[2] = 0.0
                    n_out = normal / max(float(np.linalg.norm(normal)), 1e-9)
            except Exception:
                pass
    t_axis = np.cross(np.array([0.0, 0.0, 1.0]), n_out)
    t_axis = t_axis / max(float(np.linalg.norm(t_axis)), 1e-9)
    proj = pts @ n_out
    front_proj = float(np.percentile(proj, 90.0))
    band = pts[proj >= front_proj - 0.030]
    if len(band) < 6:
        band = pts
    tang = band @ t_axis
    return {"n": n_out, "t": t_axis, "front_proj": front_proj, "centre": centre,
            "span_t": float(np.max(tang) - np.min(tang)),
            "t_lo": float(np.min(tang)), "t_hi": float(np.max(tang)),
            "z_lo": float(np.min(band[:, 2])), "z_hi": float(np.max(band[:, 2]))}


def band_face(points, n_out, t_axis):
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    proj = pts @ n_out
    tang = pts @ t_axis
    top = proj >= float(np.percentile(proj, 90.0)) - 0.010
    h_tang = float(np.median(tang[top])) if int(top.sum()) >= 3 else float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(near.sum()) < 4:
        near = np.ones(len(pts), dtype=bool)
    h_proj = float(np.percentile(proj[near], 90.0))
    band = near & (proj >= h_proj - 0.008)
    if int(band.sum()) < 1:
        band = near
    return h_proj, float(np.median(tang[band])), float(np.median(pts[band, 2]))


def contact_plan(aim, n_out, t_axis, arm, depth, tilt_deg=0.0, kind="handle",
                 source="aim"):
    aim = np.asarray(aim, dtype=float).reshape(3)
    n_out = np.asarray(n_out, dtype=float).reshape(3)
    n_out = n_out / max(float(np.linalg.norm(n_out)), 1e-9)
    t_axis = np.asarray(t_axis, dtype=float).reshape(3)
    tilt = np.deg2rad(float(tilt_deg))
    pdir = -n_out * float(np.cos(tilt)) + np.array([0.0, 0.0, np.sin(tilt)])
    pdir = pdir / max(float(np.linalg.norm(pdir)), 1e-9)
    target = aim - n_out * float(depth)
    return {"arm": int(arm), "aim": aim, "n": n_out, "t": t_axis,
            "tilt_deg": float(tilt_deg), "depth": float(depth),
            "target": target, "pregrasp": target - pdir * PREGRASP_GAP_M,
            "q_wxyz": quat_wxyz_from_axes(pdir, t_axis), "kind": kind,
            "source": source}


class Policy(object):
    def __init__(self, cfg):
        self.cfg = dict(cfg)
        self.HALT = [False]
        self.RESULT = dict(DEF)
        self.IK = [IK0]
        self.MV = [MV0]
        self.SOLVED = {}
        self.PANEL = [None]
        self.API = {}
        self.TOOLS = [None]
        self.CORR = [0]
        self.reset_state()

    def log(self, msg):
        print("[%7.2f] %s" % (time.time() - self.T0, msg), flush=True)

    def elapsed(self):
        return time.time() - self.T0

    def api(self, name):
        fn = self.API.get(name)
        if fn is None:
            raise RuntimeError("public API is unavailable: %s" % name)
        return fn

    def call(self, label, fn, *args, **kwargs):
        if self.HALT[0]:
            self.log("%s skipped: episode terminated" % label)
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            text = repr(exc)
            if "ToolContextExpired" in text or "disabled after termination" in text:
                self.HALT[0] = True
                self.log("%s: episode already terminated" % label)
            else:
                self.log("%s raised %s" % (label, text))
            return None

    def motion_ok(self):
        return (not self.HALT[0]) and self.elapsed() < T_HARD_END

    def base_frame(self):
        out = self.call("base", self.api("get_robot_position"))
        if not out or len(out) < 3:
            return None
        pos = vec(out[0], 3)
        quat = vec(out[1], 4)
        if pos is None or quat is None:
            return None
        try:
            rot = Rot.from_quat(quat).as_matrix()
        except Exception:
            return None
        yaw_vec = vec(out[2])
        yaw = None if yaw_vec is None or yaw_vec.size < 1 else float(yaw_vec[0])
        return {"pos": pos, "rotation": rot, "yaw": yaw}

    def base_xyz(self):
        fr = self.base_frame()
        return None if fr is None else as_point3(fr["pos"])

    def tcp_now(self, arm):
        out = self.call("eef", self.api("get_current_eef_pose"), arm)
        if not out or len(out) < 2:
            return None
        pos = vec(out[0], 3)
        quat = vec(out[1], 4)
        if pos is None or quat is None:
            return None
        return {"pos": pos, "quat": quat}

    def joints(self):
        out = vec(self.call("joints", self.api("get_current_joint_positions")))
        if out is None or out.size < 20:
            return None
        return out

    def fingers(self, arm):
        j = self.joints()
        if j is None:
            return None
        idx = (16, 17) if arm == 0 else (18, 19)
        return np.array([float(j[idx[0]]), float(j[idx[1]])], dtype=float)

    def arm_joints(self, arm):
        j = self.joints()
        if j is None:
            return None
        lo = 4 if int(arm) == 0 else 10
        return np.array([float(j[lo + i]) for i in range(6)], dtype=float)

    def cloud_of(self, result, label, min_pts=4, max_span=None):
        if not result or len(result) < 5 or result[0] is None:
            self.log("%s: no detection" % label)
            return None
        if result[3] is None:
            self.log("%s: no cloud" % label)
            return None
        pts = np.asarray(result[3], dtype=float).reshape(-1, 3)
        pts = pts[np.all(np.isfinite(pts), axis=1)]
        if len(pts) < min_pts:
            self.log("%s: cloud too small (%d)" % (label, len(pts)))
            return None
        span = float(np.max(np.ptp(pts, axis=0)))
        if max_span is not None and span > max_span:
            self.log("%s: span %.3f above gate %.2f" % (label, span, max_span))
            return None
        pos = vec(result[0], 3)
        if pos is None:
            pos = np.median(pts, axis=0)
        return {"pts": pts, "pos": pos, "span": span}

    def pose_cloud(self, prompt, label=None, min_pts=4, max_span=None):
        tag = label or prompt
        out = self.call("pose:%s" % tag, self.api("get_object_pose"), prompt, True)
        return self.cloud_of(out, tag, min_pts=min_pts, max_span=max_span)

    def masked_cloud(self, mask, label, min_pts=4, max_span=None):
        out = self.call("pose:%s" % label, self.api("get_object_pose"), label, True,
                        None, mask)
        return self.cloud_of(out, label, min_pts=min_pts, max_span=max_span)

    def locate_panel(self, prompts=None, bxy=None, min_pts=25):
        if bxy is None:
            bxy = self.base_xyz()
        base_pt = as_point3(bxy)
        if base_pt is None:
            self.log("panel: no base frame")
            return None
        for prompt in (prompts or PANEL_PROMPTS):
            got = self.pose_cloud(prompt, min_pts=min_pts, max_span=1.60)
            if got is None:
                continue
            try:
                frame = front_frame(got["pts"], base_pt)
                if frame is None:
                    continue
                distance = float(float(base_pt @ frame["n"]) - frame["front_proj"])
            except Exception as exc:
                self.log("panel %r: geometry failed (%r)" % (prompt, exc))
                continue
            if not (0.15 <= distance <= 2.60):
                self.log("panel %r rejected: base distance %.2f" % (prompt, distance))
                continue
            self.PANEL[0] = got["pts"]
            frame["prompt"] = prompt
            frame["distance"] = distance
            self.log("panel %r: %d pts, distance %.3f, z %.3f..%.3f, span_t %.3f"
                     % (prompt, len(got["pts"]), distance, frame["z_lo"],
                        frame["z_hi"], frame["span_t"]))
            return frame
        return None

    def inside_panel(self, frame, points, pad_t=0.03, pad_z=0.06):
        pts = np.asarray(points, dtype=float).reshape(-1, 3)
        tang = float(np.median(pts @ frame["t"]))
        z = float(np.median(pts[:, 2]))
        ok = (frame["t_lo"] - pad_t <= tang <= frame["t_hi"] + pad_t
              and frame["z_lo"] - pad_z <= z <= frame["z_hi"] + pad_z)
        if not ok:
            self.log("handle candidate outside the band: tang %+0.3f z %.3f" % (tang, z))
        return ok

    def measured_face(self, frame, points, label):
        if frame is None or points is None or len(points) < 3:
            return None
        try:
            h_proj, h_tang, h_z = band_face(points, frame["n"], frame["t"])
        except Exception as exc:
            self.log("%s: band failed (%r)" % (label, exc))
            return None
        prot = float(h_proj - frame["front_proj"])
        self.log("%s: %d pts, protrusion %+0.3f, tang %+0.3f, z %.3f"
                 % (label, len(points), prot, h_tang, h_z))
        if not (-0.040 <= prot <= 0.080):
            self.log("%s rejected: depth not near the front plane" % label)
            return None
        if not (frame["t_lo"] - 0.03 <= h_tang <= frame["t_hi"] + 0.03):
            self.log("%s rejected: outside the drawer width" % label)
            return None
        if not (frame["z_lo"] - 0.06 <= h_z <= frame["z_hi"] + 0.06):
            self.log("%s rejected: outside the drawer height" % label)
            return None
        aim = np.array([frame["n"][0] * h_proj + frame["t"][0] * h_tang,
                        frame["n"][1] * h_proj + frame["t"][1] * h_tang,
                        h_z], dtype=float)
        return {"aim": aim, "h_proj": h_proj, "h_tang": h_tang, "h_z": h_z}

    def molmo_point(self, rgb, text):
        out = self.call("molmo", self.api("point_prompt_molmo"), rgb, text)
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

    def box_mask(self, shape, u, v, radius):
        h, w = int(shape[0]), int(shape[1])
        mask = np.zeros((h, w), dtype=bool)
        u = int(np.clip(u, 0, w - 1))
        v = int(np.clip(v, 0, h - 1))
        r = int(max(0, radius))
        mask[max(0, v - r):min(h, v + r + 1), max(0, u - r):min(w, u + r + 1)] = True
        return mask

    def point_masks(self, rgb, point):
        out = self.call("sam3", self.api("segment_sam3_point_prompt"), rgb, point)
        if not out:
            return []
        ranked = sorted(out, key=lambda i: float(i.get("score", 0.0)), reverse=True)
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

    def locate_handle(self, frame, rgb):
        if frame is None:
            return None
        try:
            return self.handle_ladder(frame, rgb)
        except Exception as exc:
            self.log("handle ladder failed (%r)" % (exc,))
            return None

    def handle_ladder(self, frame, rgb):
        for prompt in HANDLE_PROMPTS:
            got = self.pose_cloud(prompt, min_pts=4, max_span=0.12)
            if got is None or not self.inside_panel(frame, got["pts"]):
                continue
            found = self.measured_face(frame, got["pts"], "handle[%s]" % prompt)
            if found is not None:
                found["source"] = prompt
                return found
        if rgb is not None:
            for text in MOLMO_PROMPTS:
                point = self.molmo_point(rgb, text)
                if point is None:
                    continue
                self.log("molmo %r -> %s" % (text, (point,)))
                for radius in (2, 1, 3):
                    mask = self.box_mask(rgb.shape[:2], point[0], point[1], radius)
                    got = self.masked_cloud(mask, "handle-box%d" % radius, min_pts=4)
                    if got is None or not self.inside_panel(frame, got["pts"]):
                        continue
                    found = self.measured_face(frame, got["pts"], "handle-box")
                    if found is not None:
                        found["source"] = "molmo-box%d" % radius
                        return found
                for score, mask in self.point_masks(rgb, point):
                    if int(mask.sum()) > 400:
                        continue
                    got = self.masked_cloud(mask, "handle-pt", min_pts=4)
                    if got is None or not self.inside_panel(frame, got["pts"]):
                        continue
                    found = self.measured_face(frame, got["pts"], "handle-pt")
                    if found is not None:
                        found["source"] = "molmo-point-mask"
                        return found
        return None

    def preferred_arm(self, base, aim):
        return 0

    def other_arm(self, arm):
        return 1 if int(arm) == 0 else 0

    def horizontal_radius(self, base, point):
        if base is None or point is None:
            return None
        d = np.asarray(point, dtype=float).reshape(3) - np.asarray(base["pos"], dtype=float)
        return float(np.hypot(float(d[0]), float(d[1])))

    def planar_geometry(self, base, anchor):
        if base is None or anchor is None:
            return None
        d = (np.asarray(anchor, dtype=float).reshape(3)
             - np.asarray(base["pos"], dtype=float))
        rot = np.asarray(base["rotation"], dtype=float)
        fwd = float(d @ rot[:, 0])
        lat = float(d @ rot[:, 1])
        return {"forward": fwd, "lateral": lat,
                "radius": float(np.hypot(float(d[0]), float(d[1]))),
                "bearing": float(np.arctan2(lat, fwd)), "height": float(d[2])}

    def face_point(self, frame):
        if frame is None:
            return None
        n = np.asarray(frame["n"], dtype=float)
        t = np.asarray(frame["t"], dtype=float)
        t_mid = 0.5 * (float(frame["t_lo"]) + float(frame["t_hi"]))
        z_mid = 0.5 * (float(frame["z_hi"]) + float(frame["z_lo"]))
        return np.array([n[0] * frame["front_proj"] + t[0] * t_mid,
                         n[1] * frame["front_proj"] + t[1] * t_mid, z_mid],
                        dtype=float)

    def ik_key(self, plan, target):
        p = np.round(np.asarray(target, dtype=float).reshape(3), 4)
        q = np.round(np.asarray(plan["q_wxyz"], dtype=float).reshape(4), 3)
        return (int(plan["arm"]), float(p[0]), float(p[1]), float(p[2]),
                float(q[0]), float(q[1]), float(q[2]), float(q[3]))

    def ik_solve(self, plan, target, label):
        key = self.ik_key(plan, target)
        if key in self.SOLVED:
            return self.SOLVED[key]
        if self.IK[0] <= 0:
            self.log("%s: no IK budget" % label)
            return None
        self.IK[0] -= 1
        out = vec(self.call(label + "-ik", self.api("solve_ik"),
                            np.asarray(target, dtype=float).reshape(3),
                            plan["q_wxyz"], plan["arm"], include_lift=True), 20)
        if out is None:
            return None
        self.SOLVED[key] = out
        return out

    def joint_step(self, plan, target, label, guard=None):
        if not self.motion_ok() or self.MV[0] <= 0:
            return False
        before = self.arm_joints(plan["arm"]) if guard is not None else None
        tj = self.ik_solve(plan, target, label)
        if tj is None:
            return False
        if guard is not None and before is not None:
            lo = 4 if plan["arm"] == 0 else 10
            delta = float(np.max(np.abs(tj[lo:lo + 6] - before)))
            if delta > float(guard):
                self.log("%s: IK jumps the arm %.2f rad; rejected" % (label, delta))
                return False
        self.log("%s: IK ok (arm %d, joint4 %.3f, tilt %+.0f)"
                 % (label, plan["arm"], float(tj[3]), plan["tilt_deg"]))
        self.MV[0] -= 1
        moved = bool(self.call(label + "-move", self.api("move_to_joint_positions"),
                               tj, 40, 10))
        self.log("%s: joint move=%s" % (label, moved))
        return moved

    def tcp_residual(self, arm, target):
        here = self.tcp_now(arm)
        if here is None:
            return None, None
        return float(np.linalg.norm(here["pos"]
                                    - np.asarray(target, dtype=float).reshape(3))), here

    def go_to(self, plan, target, label, tol, guard=None):
        if target is None:
            return None
        err, _here = self.tcp_residual(plan["arm"], target)
        if err is not None and err <= tol:
            self.log("%s: already within %.3f m (%.3f)" % (label, tol, err))
            return err
        if self.IK[0] <= 0 or self.MV[0] <= 0:
            return err
        self.joint_step(plan, target, label, guard=guard)
        err, here = self.tcp_residual(plan["arm"], target)
        self.log("%s: tcp %s, residual %s"
                 % (label, None if here is None else np.round(here["pos"], 3),
                    show(err)))
        return err

    def probe_plan(self, plan):
        if plan is None or not self.motion_ok():
            return False
        return self.ik_solve(plan, plan["target"], "probe") is not None

    def nav_step(self, base, cmd, label):
        result = self.call(label, self.api("navigate_relative"),
                           forward_m=float(cmd["forward"]),
                           lateral_m=float(cmd["lateral"]),
                           delta_yaw=float(cmd["yaw"]))
        before = None if base is None else np.asarray(base["pos"], dtype=float)
        after = self.base_frame()
        self.SOLVED.clear()
        step = 0.0
        if after is not None and before is not None:
            step = float(np.linalg.norm(np.asarray(after["pos"], dtype=float) - before))
        turned = 0.0
        if (after is not None and base is not None and base.get("yaw") is not None
                and after.get("yaw") is not None):
            turned = abs(wrap_angle(float(after["yaw"]) - float(base["yaw"])))
        ok = bool(isinstance(result, dict) and result.get("success"))
        self.RESULT["nav_calls"] = int(self.RESULT["nav_calls"]) + 1
        self.log("%s: nav(fwd %+.3f lat %+.3f yaw %+.3f) success=%s, moved %.3f, "
                 "turned %.2f"
                 % (label, float(cmd["forward"]), float(cmd["lateral"]),
                    float(cmd["yaw"]), ok, step, turned))
        return after, step, turned, ok

    def consume_closure(self, value, tag):
        if not isinstance(value, dict):
            self.log("%s: closure returned %r" % (tag, type(value).__name__))
            return None
        verdict = value.get("verdict")
        if verdict not in ("corrective_step", "already_inside", "infeasible",
                           "undetermined"):
            self.log("%s: closure verdict %r not published" % (tag, verdict))
            return None
        self.RESULT["closure_verdict"] = verdict
        measured = value.get("measured_residual")
        measured = measured if isinstance(measured, dict) else {}
        bf = measured.get("base_frame_m")
        bf = bf if isinstance(bf, dict) else {}
        ori = measured.get("orientation_rad")
        ori = ori if isinstance(ori, dict) else {}
        pred = value.get("predicted_residual")
        pred = pred if isinstance(pred, dict) else {}
        self.log("%s: verdict %s, |dp| %s m, base(fwd %s lat %s z %s), yaw %s, "
                 "predicted |dp| %s, inside %s, binding %s, actuator %s"
                 % (tag, verdict, show(num(measured.get("position_norm_m"))),
                    show(num(bf.get("forward_m"))), show(num(bf.get("lateral_m"))),
                    show(num(bf.get("vertical_m"))),
                    show(num(ori.get("yaw_rad")), "%+.4f"),
                    show(num(pred.get("position_norm_m"))),
                    value.get("predicted_inside"), value.get("binding_constraint"),
                    value.get("actuator")))
        out = {"verdict": verdict, "binding": value.get("binding_constraint"),
               "predicted_m": num(pred.get("position_norm_m"))}
        if verdict != "corrective_step":
            return out
        step = value.get("base_step")
        if not isinstance(step, dict):
            self.log("%s: corrective_step without base_step; no motion" % tag)
            return None
        f = num(step.get("forward_m"))
        l = num(step.get("lateral_m"))
        y = num(step.get("delta_yaw_rad"))
        if f is None or l is None or y is None:
            self.log("%s: base_step axis unavailable; no motion" % tag)
            return None
        if (abs(f) > SEAT_CAPS["forward_m"] + 1e-9
                or abs(l) > SEAT_CAPS["lateral_m"] + 1e-9
                or abs(y) > SEAT_CAPS["delta_yaw_rad"] + 1e-9):
            self.log("%s: base_step outside the supplied caps; rejected" % tag)
            return None
        if abs(f) + abs(l) + abs(y) <= 1e-9:
            self.log("%s: zero base step; nothing to execute" % tag)
            return None
        jt = num(value.get("joint4_target_m"))
        jd = num(value.get("joint4_delta_m"))
        if jt is not None and (jd is None or abs(jd) <= 1e-12):
            jt = None
        out.update({"forward": f, "lateral": l, "yaw": y, "joint4_target": jt,
                    "joint4_delta": jd, "actuator": value.get("actuator")})
        return out

    def execute_correction(self, decision, tag):
        if self.HALT[0] or not self.motion_ok():
            self.log("%s: no motion window" % tag)
            return None
        base = self.base_frame()
        if base is None:
            self.log("%s: no base reading; step not executed" % tag)
            return None
        self.CORR[0] = int(self.CORR[0]) + 1
        self.RESULT["corrections"] = int(self.RESULT["corrections"]) + 1
        after, step_m, turned, ok = self.nav_step(
            base, {"forward": float(decision["forward"]),
                   "lateral": float(decision["lateral"]),
                   "yaw": float(decision["yaw"])}, tag + "-dock")
        self.RESULT["correction_step_m"] += float(step_m)
        self.RESULT["correction_yaw_rad"] += float(turned)
        lifted = None
        target = decision.get("joint4_target")
        if target is not None and self.motion_ok():
            if -1e-9 <= float(target) <= 0.46 + 1e-9:
                lifted = bool(self.call(tag + "-lift", self.api("move_lift"),
                                        float(target), 240))
                self.SOLVED.clear()
                self.log("%s: move_lift(%.4f) -> %s" % (tag, float(target), lifted))
            else:
                self.log("%s: joint4 target %.4f outside [0, 0.46]; not commanded"
                         % (tag, float(target)))
        moved = (step_m >= 0.005) or (turned >= 0.02) or bool(lifted)
        if not moved:
            self.log("%s: base did not advance (%.4f m, %.3f rad); measured pose "
                     "stays authoritative" % (tag, step_m, turned))
            return None
        self.log("%s: closure step done: moved %.3f m, turned %.3f rad, lift %s, "
                 "nav success=%s" % (tag, step_m, turned, lifted, ok))
        return {"step_m": step_m, "turned": turned, "lifted": lifted}

    def residual_closure(self, plan, tag):
        if self.TOOLS[0] is None or self.HALT[0] or not self.motion_ok():
            return "fallback"
        if int(self.CORR[0]) >= int(self.cfg["correction_budget"]):
            self.log("%s: correction budget spent" % tag)
            return "fallback"
        target = np.asarray(plan["target"], dtype=float).reshape(3)
        q_req = np.asarray(plan["q_wxyz"], dtype=float).reshape(4)
        here = self.tcp_now(plan["arm"])
        if here is None:
            self.log("%s: no measured TCP pose; planner cannot run" % tag)
            return "fallback"
        j = self.joints()
        joint4 = None if j is None else float(j[3])
        base = self.base_frame()
        base_in = None
        if base is not None and base.get("yaw") is not None:
            base_in = {"x_m": float(base["pos"][0]), "y_m": float(base["pos"][1]),
                       "z_m": float(base["pos"][2]), "yaw_rad": float(base["yaw"])}
        q = np.asarray(here["quat"], dtype=float).reshape(4)
        inputs = {
            "requested_seat_pose": {"position_m": [float(v) for v in target],
                                    "quaternion_wxyz": [float(v) for v in q_req],
                                    "arm": int(plan["arm"])},
            "measured_tcp_pose": {"position_m": [float(v) for v in here["pos"]],
                                  "quaternion_wxyz": [float(q[3]), float(q[0]),
                                                      float(q[1]), float(q[2])],
                                  "arm": int(plan["arm"])},
            "base": base_in, "joint4_m": joint4,
            "limits": {"position_m": SEAT_LIM["position_m"],
                       "seat_depth_m": SEAT_LIM["seat_depth_m"],
                       "roll_rad": SEAT_LIM["roll_rad"],
                       "pitch_rad": SEAT_LIM["pitch_rad"],
                       "yaw_rad": SEAT_LIM["yaw_rad"],
                       "joint4_range_m": [0.0, 0.46]},
            "caps": {"forward_m": SEAT_CAPS["forward_m"],
                     "lateral_m": SEAT_CAPS["lateral_m"],
                     "delta_yaw_rad": SEAT_CAPS["delta_yaw_rad"]},
            "surface_clearance_m": None, "min_standoff_m": None}
        decision = None
        executed = None
        try:
            context = self.TOOLS[0].latest_observation()
            with self.TOOLS[0].effect(context) as scope:
                value = scope.call(W04, inputs=inputs)
                decision = self.consume_closure(value, tag)
                if decision is not None and decision.get("verdict") == "corrective_step":
                    executed = self.execute_correction(decision, tag)
        except Exception as exc:
            self.log("%s: closure call failed (%r); no base correction" % (tag, exc))
            return "fallback"
        if decision is None:
            return "fallback"
        verdict = decision.get("verdict")
        if verdict == "already_inside":
            self.log("%s: measured pose already inside every seat gate; no motion" % tag)
            return "inside"
        if verdict == "undetermined":
            self.log("%s: closure undetermined; re-measuring instead of stepping" % tag)
            return "fallback"
        if verdict == "infeasible":
            self.log("%s: closure infeasible (binding %s, predicted |dp| %s); the "
                     "partial step is not read as a seat"
                     % (tag, decision.get("binding"), show(decision.get("predicted_m"))))
            return "fallback"
        if executed is None:
            return "fallback"
        return executed

    def seat_refinement(self, plan, tag, seat_err, target_joints):
        if not self.cfg["use_p01"] or self.TOOLS[0] is None:
            return "fallback"
        if self.HALT[0] or not self.motion_ok():
            return "fallback"
        measured = self.tcp_now(plan["arm"])
        if measured is None:
            self.log("%s: no measured TCP pose; refinement cannot decide" % tag)
            return "fallback"
        q = np.asarray(measured["quat"], dtype=float).reshape(4)
        req = np.asarray(plan["target"], dtype=float).reshape(3)
        tlist = None
        if target_joints is not None:
            try:
                dense = np.asarray(target_joints, dtype=float).reshape(-1)
                if dense.size > 0 and np.all(np.isfinite(dense)):
                    tlist = [float(v) for v in dense]
            except Exception:
                tlist = None
        inputs = {"requested_pose": {"position_m": [float(v) for v in req],
                                    "quaternion_wxyz": [float(v) for v in
                                                        np.asarray(plan["q_wxyz"],
                                                                   dtype=float)],
                                    "arm": int(plan["arm"])},
                  "requested_joint_target": tlist,
                  "measured_pose": {"position_m": [float(v) for v in measured["pos"]],
                                    "quaternion_wxyz": [float(q[3]), float(q[0]),
                                                        float(q[1]), float(q[2])],
                                    "arm": int(plan["arm"])},
                  "limits": dict(P01_LIM)}
        try:
            context = self.TOOLS[0].latest_observation()
            with self.TOOLS[0].effect(context) as scope:
                value = scope.call(P01, inputs=inputs)
                status = value.get("status") if isinstance(value, dict) else None
                self.RESULT["seat_status"] = status
                self.log("%s: refinement %s (pos %s m, ori %s rad, seat depth %s, "
                         "nominal_solved %s, unavailable %s)"
                         % (tag, status,
                            show(num(value.get("position_residual_m")))
                            if isinstance(value, dict) else "n/a",
                            show(num(value.get("orientation_residual_rad")))
                            if isinstance(value, dict) else "n/a",
                            show(num(value.get("seat_depth_m")))
                            if isinstance(value, dict) else "n/a",
                            value.get("nominal_solved") if isinstance(value, dict) else None,
                            value.get("unavailable_reason")
                            if isinstance(value, dict) else None))
                if status in ("nominal_feasible", "refined_feasible"):
                    res = num(value.get("position_residual_m"))
                    if res is None:
                        res = -1.0 if seat_err is None else float(seat_err)
                    grip = self.finish_grip(plan, tag, res, plan["target"])
                    grip["seat_status"] = status
                    return grip
                if status == "infeasible_within_cone":
                    return None
        except Exception as exc:
            self.log("%s: refinement failed (%r); measured gate stays in charge"
                     % (tag, exc))
            return "fallback"
        return "fallback"

    def finish_grip(self, plan, tag, seat_err, target_used):
        arm = plan["arm"]
        closed = self.call(tag + "-close", self.api("close_gripper"), arm)
        held = self.call(tag + "-held", self.api("check_object_in_hand"), arm)
        pads = self.fingers(arm)
        empty = bool(pads is not None and float(np.max(pads)) <= EMPTY_GRIP_RAD)
        two = (pads is not None and float(np.max(pads)) < OPEN_FINGER_RAD
               and float(np.min(pads)) > EMPTY_GRIP_RAD)
        self.RESULT["closed_from_m"] = float(seat_err)
        self.log("%s: closed=%s held=%s pads=%s empty=%s two_sided=%s seat %.4f m "
                 "tilt %+.0f"
                 % (tag, closed, held, None if pads is None else np.round(pads, 4),
                    empty, two, float(seat_err), plan["tilt_deg"]))
        return {"closed": bool(closed), "held": bool(held), "pads": pads,
                "two_sided": bool(two), "empty": empty,
                "seat_error": float(seat_err),
                "target": np.asarray(target_used, dtype=float)}

    def seat(self, plan, tag):
        arm = plan["arm"]
        pregrasp = np.asarray(plan["pregrasp"], dtype=float)
        target = np.asarray(plan["target"], dtype=float)
        self.call(tag + "-open", self.api("open_gripper"), arm)
        pre = self.go_to(plan, pregrasp, tag + "-pre", PREGRASP_TOL_M)
        if pre is None or pre > MAX_SEAT_TOL_M:
            self.log("%s: pregrasp not reached (%s); no close" % (tag, show(pre)))
            return None
        err = self.go_to(plan, target, tag + "-seat", SEAT_TOL_M)
        self.RESULT["seat_measured_m"] = None if err is None else float(err)
        if err is not None and 0.0 <= err <= SEAT_TOL_M:
            self.log("%s: seat reached within %.3f m; closing" % (tag, SEAT_TOL_M))
            return self.finish_grip(plan, tag, err, target)
        self.log("%s: seat residual %s; handing the measured shortfall to the closure "
                 "planner" % (tag, show(err)))
        fixes = 0
        while (fixes < int(self.cfg["max_corrections"])
               and int(self.CORR[0]) < int(self.cfg["correction_budget"])
               and self.motion_ok()):
            outcome = self.residual_closure(plan, tag + "-fix%d" % (fixes + 1))
            if not isinstance(outcome, dict):
                break
            fixes += 1
            err = self.go_to(plan, target, "%s-reseat%d" % (tag, fixes), SEAT_TOL_M)
            self.RESULT["seat_measured_m"] = None if err is None else float(err)
            if err is not None and 0.0 <= err <= SEAT_TOL_M:
                self.log("%s: corrected pose reached the seat within %.3f m; closing"
                         % (tag, SEAT_TOL_M))
                return self.finish_grip(plan, tag, err, target)
            self.log("%s: seat residual after correction %s" % (tag, show(err)))
        solved = None
        try:
            solved = self.SOLVED.get(self.ik_key(plan, target))
        except Exception:
            solved = None
        if err is not None and err > SEAT_TOL_M:
            verdict = self.seat_refinement(plan, tag, err, solved)
            if isinstance(verdict, dict):
                return verdict
            if verdict is None:
                self.log("%s: measured pose outside the permitted pinch cone; plan "
                         "rejected" % tag)
                return None
        close_tol = float(self.cfg["close_tol_m"])
        if err is None or err > close_tol:
            self.log("%s: pads %s from the seat point; not closing" % (tag, show(err)))
            return None
        self.log("%s: pads within the measured tolerance (%.3f m); closing" % (tag, err))
        return self.finish_grip(plan, tag, err, target)

    def reposition(self, plan, tag, label):
        base = self.base_frame()
        if base is None:
            self.log("%s: no base reading; cannot reposition" % tag)
            return None
        geo = self.planar_geometry(base, plan["aim"])
        if geo is None:
            return None
        step = min(NAV_REACH_STEP_M, max(float(geo["radius"]) - NAV_MIN_RADIUS_M, 0.0))
        yaw = 0.0
        if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
            yaw = float(np.clip(float(geo["bearing"]), -NAV_YAW_MAX, NAV_YAW_MAX))
            step = 0.0
        if step < NAV_FORWARD_MIN and abs(yaw) < 1e-3:
            self.log("%s: already at the closest standoff (%.3f); no reposition"
                     % (tag, float(geo["radius"])))
            return None
        after, moved, turned, _ok = self.nav_step(
            base, {"forward": float(step), "lateral": 0.0, "yaw": float(yaw)},
            "%s-%s" % (tag, label))
        if after is None or (moved < NAV_MIN_STEP_M and turned < 0.04):
            self.log("%s: base did not advance; keeping the standoff" % tag)
            return None
        return after

    def approach(self, base, anchor, probe=None, tag="nav"):
        calls = 0
        stagnant = 0
        reached = False
        while (not self.HALT[0] and calls < NAV_MAX_CALLS
               and self.elapsed() <= T_NAV_END and self.motion_ok()):
            geo = self.planar_geometry(base, anchor)
            if geo is None:
                break
            aligned = (abs(float(geo["lateral"])) <= NAV_LATERAL_TOL_M
                       and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD)
            if (geo["forward"] < 0.15
                    and abs(float(geo["bearing"])) <= NAV_YAW_DONE_RAD):
                self.log("%s: aim %.3f m forward, bearing %+.2f rad; no base move "
                         "helps" % (tag, geo["forward"], geo["bearing"]))
                break
            if aligned and float(geo["radius"]) <= TARGET_RADIAL_M + NAV_STOP_GAP_M:
                if probe is None:
                    reached = True
                    break
                if probe():
                    reached = True
                    self.log("%s: SEAT reachable at %.3f m radius after %d call(s)"
                             % (tag, geo["radius"], calls))
                    break
                if float(geo["radius"]) <= NAV_MIN_RADIUS_M + 1e-3:
                    self.log("%s: closest standoff (%.3f) and the seat still does not "
                             "solve" % (tag, geo["radius"]))
                    break
                want = max(float(geo["radius"]) - NAV_REACH_STEP_M, NAV_MIN_RADIUS_M)
                self.log("%s: creeping to a %.3f m radius (seat unsolvable)"
                         % (tag, want))
            else:
                want = max(TARGET_RADIAL_M, NAV_MIN_RADIUS_M)
            need = float(geo["radius"]) - want
            fwd = 0.0
            if need > NAV_STOP_GAP_M and float(geo["forward"]) >= 0.15:
                fwd = float(np.clip(need, NAV_FORWARD_MIN, NAV_FORWARD_MAX))
            dyaw = 0.0
            if abs(float(geo["bearing"])) > NAV_YAW_DONE_RAD:
                dyaw = float(np.clip(float(geo["bearing"]), -NAV_YAW_MAX, NAV_YAW_MAX))
            lat = 0.0
            if abs(dyaw) < 1e-9 and abs(float(geo["lateral"])) > NAV_LATERAL_TOL_M:
                lat = float(np.clip(float(geo["lateral"]), -NAV_LATERAL_MAX,
                                    NAV_LATERAL_MAX))
            if abs(fwd) + abs(lat) + abs(dyaw) < 1e-3:
                self.log("%s: no base correction warranted" % tag)
                break
            calls += 1
            after, step, turned, _ok = self.nav_step(
                base, {"forward": fwd, "lateral": lat, "yaw": dyaw},
                "%s-call%d" % (tag, calls))
            if after is None:
                self.log("%s: no base reading after the move; stopping" % tag)
                break
            base = after
            if step >= NAV_MIN_STEP_M or turned >= 0.04:
                stagnant = 0
            else:
                stagnant += 1
                self.log("%s: base did not advance (%d)" % (tag, stagnant))
            if stagnant >= 2:
                self.log("%s: base will not advance; using this standoff" % tag)
                break
        self.RESULT["reach_ok"] = bool(reached)
        return base

    def same_surface(self, fresh, ref, span_frac=1.50, z_frac=0.60, angle_deg=35.0):
        if fresh is None:
            return False
        if ref is None:
            return True
        ref_span = max(float(ref["span_t"]), 1e-3)
        ref_h = max(float(ref["z_hi"] - ref["z_lo"]), 1e-3)
        d_span = abs(float(fresh["span_t"]) - ref_span) / ref_span
        d_z = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
                  - 0.5 * (ref["z_hi"] + ref["z_lo"])) / ref_h
        ang = float(np.degrees(np.arccos(
            np.clip(float(fresh["n"] @ ref["n"]), -1.0, 1.0))))
        ok = d_span <= span_frac and d_z <= z_frac and ang <= angle_deg
        self.log("reseg check: d_span %.0f%% d_z %.0f%% d_n %.0f deg -> %s"
                 % (100.0 * d_span, 100.0 * d_z, ang,
                    "accept" if ok else "keep the pre-move model"))
        return ok

    def measure_front(self, ref, prompt, bxy):
        got = self.pose_cloud(prompt, label="measure:%s" % prompt, min_pts=25,
                              max_span=1.60)
        if got is None:
            return None
        fresh = front_frame(got["pts"], bxy)
        if not self.same_surface(fresh, ref):
            return None
        return float(np.percentile(got["pts"] @ ref["n"], 90.0))

    def pull(self, plan, ref, prompt, baseline, tag, bxy):
        step_len = FIRST_STEP_M
        stalled = 0
        z_part = float(plan["aim"][2])
        for index in range(MAX_PULL_STEPS):
            if (not self.motion_ok() or self.MV[0] <= 1
                    or self.elapsed() > T_PULL_END):
                break
            here = self.tcp_now(plan["arm"])
            if here is None or not self.motion_ok() or self.elapsed() > T_PULL_END:
                break
            previous = float(self.RESULT["measured_m"])
            target = np.asarray(here["pos"], dtype=float) + plan["n"] * step_len
            target[2] = max(z_part, float(here["pos"][2]) - MAX_VDZ_M)
            done = self.go_to(plan, target, "%s-pull%d" % (tag, index + 1),
                              PULL_TOL_M, guard=PULL_GUARD)
            if self.HALT[0]:
                self.log("%s-pull%d: episode terminated; no further segment"
                         % (tag, index + 1))
                break
            held = self.call(tag + "-held%d" % (index + 1),
                             self.api("check_object_in_hand"), plan["arm"])
            front_now = None
            if self.elapsed() < T_PULL_END and self.MV[0] > 1:
                front_now = self.measure_front(ref, prompt, bxy)
            self.RESULT["commanded_m"] += float(step_len)
            if front_now is None or baseline is None:
                self.log("%s-pull%d: residual %s held=%s, no fresh front mask; the "
                         "%.3f m command is NOT credited"
                         % (tag, index + 1, show(done), held, step_len))
            else:
                travel = float(front_now - baseline)
                self.RESULT["measurements"] += 1
                if travel > float(self.RESULT["measured_m"]):
                    self.RESULT["measured_m"] = travel
                    self.RESULT["opened_m"] = travel
                self.log("%s-pull%d: residual %s held=%s, measured travel %.3f m "
                         "(front %.3f, baseline %.3f)"
                         % (tag, index + 1, show(done), held,
                            float(self.RESULT["measured_m"]), front_now, baseline))
            if float(self.RESULT["measured_m"]) >= OPEN_TARGET_M:
                self.log("%s: measured travel %.3f m reached the open target"
                         % (tag, float(self.RESULT["measured_m"])))
                break
            gained = float(self.RESULT["measured_m"]) - previous
            if gained < (0.0 if index == 0 else 0.4 * step_len):
                stalled += 1
                if stalled >= 2:
                    self.log("%s: drawer front stopped following the segments" % tag)
                    break
                step_len = RETRY_STEP_M
            else:
                stalled = 0
            if not held and gained < MIN_ANY_GAIN_M:
                self.log("%s: no contact and no measured travel; stop dragging" % tag)
                break
            if step_len < STEP_LEN_M:
                step_len = STEP_LEN_M
        return float(self.RESULT["measured_m"])

    def observe(self):
        out = self.call("observe", self.api("get_env_observation"))
        if out is None or len(out) < 2:
            return None, None
        rgb = np.asarray(out[0])
        depth = np.asarray(out[1])
        if rgb.ndim != 3 or rgb.shape[2] < 3:
            return None, None
        self.log("observation: rgb %s depth %s" % (rgb.shape, depth.shape))
        return rgb[..., :3].copy(), depth.copy()

    def relocalize(self, frame, bxy):
        fresh = self.locate_panel(prompts=PANEL_PROMPTS, bxy=bxy)
        if fresh is None:
            self.log("front not re-localized; keeping the first frame")
            return frame
        if frame is not None:
            ang = float(np.degrees(np.arccos(
                np.clip(float(fresh["n"] @ frame["n"]), -1.0, 1.0))))
            dz = abs(0.5 * (fresh["z_hi"] + fresh["z_lo"])
                     - 0.5 * (frame["z_hi"] + frame["z_lo"]))
            if ang > 25.0 or dz > 0.20:
                self.log("re-localized front differs by %.0f deg / %.3f m; keeping the "
                         "first frame" % (ang, dz))
                return frame
        self.log("front re-localized: %r, distance %.3f m"
                 % (fresh["prompt"], float(fresh["distance"])))
        return fresh

    def lattice(self, frame, aim, arm, tilt_deg, source):
        if frame is None or aim is None:
            return []
        n = np.asarray(frame["n"], dtype=float)
        t = np.asarray(frame["t"], dtype=float)
        base_aim = np.asarray(aim, dtype=float).reshape(3)
        plans = []
        for offset, depth in KNOB_SEATS:
            plans.append(contact_plan(base_aim + t * float(offset), n, t, arm,
                                      float(depth), tilt_deg, kind="handle",
                                      source="%s t%+0.3f" % (source or "aim",
                                                             float(offset))))
        face = self.face_point(frame)
        if face is not None:
            for depth in FACE_SEATS:
                plans.append(contact_plan(face, n, t, arm, float(depth), tilt_deg,
                                          kind="face", source="panel-face"))
        return plans

    def search_reachable(self, frame, aim, source, want_arm=0):
        variants = [(want_arm, 0.0), (want_arm, TILT_DEGS[0]),
                    (want_arm, TILT_DEGS[1]), (self.other_arm(want_arm), 0.0),
                    (want_arm, TILT_DEGS[2]), (want_arm, TILT_DEGS[3])]
        straight = None
        for arm, tilt in variants:
            plans = self.lattice(frame, aim, arm, tilt, source)
            if not plans:
                continue
            if straight is None and float(tilt) == 0.0 and arm == want_arm:
                straight = plans
            if self.IK[0] <= 2 or self.elapsed() > T_SEAT_END:
                self.log("probe budget spent; stopping the variant search")
                break
            if self.probe_plan(plans[0]):
                self.log("reachable variant: arm %d tilt %+.0f" % (arm, tilt))
                self.RESULT["tilt_deg"] = float(tilt)
                return plans
            self.log("variant arm %d tilt %+.0f: seat does not solve" % (arm, tilt))
        if straight is None:
            straight = self.lattice(frame, aim, want_arm, 0.0, source)
        self.log("no reachable variant: falling back to the straight arm-%d plan"
                 % want_arm)
        return straight

    def run(self):
        rgb, _depth = self.observe()
        if rgb is None:
            self.log("no observation; nothing to do")
            return
        base = self.base_frame()
        self.log("base world %s" % (None if base is None else np.round(base["pos"], 3)))
        frame = self.locate_panel(prompts=PANEL_PROMPTS, bxy=self.base_xyz())
        if frame is None:
            self.log("drawer front not localized; ending without motion")
            self.RESULT["notes"].append("no drawer front")
            return
        prompt = frame["prompt"]
        handle_aim = None
        handle_source = None
        found = self.locate_handle(frame, rgb)
        if found is not None:
            handle_aim = np.asarray(found["aim"], dtype=float).reshape(3)
            handle_source = found.get("source")
            self.RESULT["handle_source"] = handle_source
            self.log("knob aim %s (source %s, %s m radius)"
                     % (np.round(handle_aim, 3), handle_source,
                        show(self.horizontal_radius(base, handle_aim))))
        else:
            self.log("no knob localized; the drawer front is the aim")
        aim = handle_aim if handle_aim is not None else self.face_point(frame)
        if aim is None:
            self.log("no aim available; ending")
            return
        arm = self.preferred_arm(base, aim)
        plans = self.lattice(frame, aim, arm, 0.0, handle_source)
        if not plans:
            self.log("no grip plan; ending")
            self.RESULT["notes"].append("no plan")
            return
        base = self.approach(base, aim, probe=lambda: self.probe_plan(plans[0]),
                             tag="nav")
        self.RESULT["radius_m"] = self.horizontal_radius(base, aim)
        self.log("approach done after %d base call(s); reach_ok=%s, radius %s m"
                 % (int(self.RESULT["nav_calls"]), self.RESULT["reach_ok"],
                    show(self.RESULT["radius_m"])))
        rgb, _depth = self.observe()
        bxy = self.base_xyz()
        fresh = self.relocalize(frame, bxy)
        if fresh is not frame:
            frame = fresh
            prompt = frame["prompt"]
        found = self.locate_handle(frame, rgb) if rgb is not None else None
        if found is not None:
            measured = np.asarray(found["aim"], dtype=float).reshape(3)
            delta = float(np.linalg.norm(measured - aim))
            if delta <= 0.060:
                aim = 0.5 * (aim + measured)
                self.log("knob re-measured %s (%.3f m away); midpoint %s"
                         % (np.round(measured, 3), delta, np.round(aim, 3)))
            else:
                aim = measured
                self.log("knob re-measured %s (%.3f m away); using the closer estimate"
                         % (np.round(measured, 3), delta))
            handle_source = found.get("source")
            self.RESULT["handle_source"] = handle_source
        else:
            self.log("knob not re-measured; keeping %s" % np.round(aim, 3))
        chosen = self.search_reachable(frame, aim, handle_source, want_arm=arm)
        if not chosen:
            self.log("no grip plan; ending")
            self.RESULT["notes"].append("no plan")
            return
        baseline = self.measure_front(frame, prompt, bxy)
        if baseline is None:
            self.log("front-plane baseline unavailable; measured travel stays 0")
        else:
            self.log("front-plane baseline %.3f m" % baseline)
        attempts = 0
        tries = 0
        index = 0
        repositioned = 0
        while (index < len(chosen) and attempts < MAX_ATTEMPTS
               and tries < MAX_PLAN_TRIES and self.motion_ok()
               and self.elapsed() <= T_SEAT_END):
            plan = chosen[index]
            index += 1
            tries += 1
            tag = "grip%d[%s]" % (index, plan["source"])
            self.log("%s: arm %d, aim %s, %.3f m behind the face, tilt %+.0f, "
                     "pregrasp %s"
                     % (tag, plan["arm"], np.round(plan["aim"], 3), plan["depth"],
                        plan["tilt_deg"], np.round(plan["pregrasp"], 3)))
            self.RESULT["seat_status"] = None
            try:
                seat_result = self.seat(plan, tag)
            except Exception as exc:
                self.log("%s: seat raised %r" % (tag, exc))
                seat_result = None
            if (seat_result is None and self.cfg["use_p01"] and repositioned < 1
                    and self.RESULT.get("seat_status") == "infeasible_within_cone"
                    and self.motion_ok() and self.elapsed() <= T_NAV_END + 45.0):
                repositioned += 1
                moved_to = self.reposition(plan, tag, "reposition%d" % repositioned)
                if moved_to is not None:
                    self.RESULT["seat_status"] = None
                    try:
                        seat_result = self.seat(plan, tag + "-re")
                    except Exception as exc:
                        self.log("%s: seat after reposition raised %r" % (tag, exc))
                        seat_result = None
            if seat_result is None:
                self.log("%s: plan rejected (%d of %d tries)"
                         % (tag, tries, MAX_PLAN_TRIES))
                continue
            attempts += 1
            self.RESULT["attempts"] = int(attempts)
            if seat_result["empty"]:
                self.log("%s: both pads on air; this aim is not on the knob" % tag)
                continue
            previous = float(self.RESULT["measured_m"])
            self.pull(plan, frame, prompt, baseline, tag, bxy)
            if float(self.RESULT["measured_m"]) >= OPEN_TARGET_M:
                break
            if self.HALT[0] or not self.motion_ok():
                self.log("%s: episode terminated after the drag; ending the loop" % tag)
                break
            gained = float(self.RESULT["measured_m"]) - previous
            if gained < MIN_ANY_GAIN_M:
                self.log("%s: drawer front did not follow this grip" % tag)
                continue
            self.log("%s: measured travel %.3f m; re-aiming"
                     % (tag, float(self.RESULT["measured_m"])))
            self.call(tag + "-reopen", self.api("open_gripper"), plan["arm"])
            fresh = self.relocalize(frame, self.base_xyz())
            if fresh is not frame:
                frame = fresh
                prompt = frame["prompt"]
            found = self.locate_handle(frame, rgb) if rgb is not None else None
            if found is not None:
                aim = np.asarray(found["aim"], dtype=float).reshape(3)
                handle_source = found.get("source")
                self.RESULT["handle_source"] = handle_source
                self.log("knob re-measured after travel at %s (source %s)"
                         % (np.round(aim, 3), handle_source))
            else:
                self.log("knob not re-measured after travel; keeping %s"
                         % np.round(aim, 3))
            chosen = self.lattice(frame, aim, plan["arm"], plan["tilt_deg"],
                                  handle_source)
            index = 0
            self.log("re-aimed from the moved drawer (%d candidate(s))" % len(chosen))
        self.RESULT["opened_m"] = float(self.RESULT["measured_m"])
        self.log("RESULT %s" % self.RESULT)

    def reset_state(self):
        self.T0 = time.time()
        self.HALT[0] = False
        self.IK[0] = IK0
        self.MV[0] = MV0
        self.SOLVED.clear()
        self.PANEL[0] = None
        self.TOOLS[0] = None
        self.CORR[0] = 0
        self.RESULT.clear()
        self.RESULT.update(DEF)
        self.RESULT["notes"] = []

    def bind_public(self, public):
        self.API.clear()
        for name in API_NAMES:
            try:
                fn = getattr(public, name, None)
            except Exception:
                fn = None
            if callable(fn):
                self.API[name] = fn
        missing = [n for n in API_NAMES if n not in self.API]
        if missing:
            self.log("public API unavailable: %s" % ", ".join(missing))

    def run_episode(self, public, tools):
        self.reset_state()
        self.TOOLS[0] = tools
        self.bind_public(public)
        try:
            self.run()
        except BaseException:
            self.log("policy raised:\n%s" % traceback.format_exc())
            self.RESULT["notes"].append("exception")
        finally:
            self.RESULT["seconds"] = round(self.elapsed(), 2)
            self.log("END %s" % self.RESULT)
        return None


def run_episode(public, tools, cfg):
    return Policy(cfg).run_episode(public, tools)

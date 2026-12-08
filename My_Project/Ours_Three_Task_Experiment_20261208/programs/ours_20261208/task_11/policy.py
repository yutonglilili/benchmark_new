"""Pull open the drawer of the white bedside table: verified arm pull.

Strategy family: *verified docking, measured panel seat, arm-led pull*.

The recorded executions of the earlier families (36 sampled and 132 history runs,
all failure at 0.0 progress) fail in two measured ways: the gripper is commanded
to a pose the arm never reaches (``solve_ik`` failures and open-loop
``move_hand`` targets), and a close is accepted although the finger aperture
shows that the jaws met air.  ``close_gripper`` returns True on an empty close,
so its return value is never used as evidence of a grasp here.

This program therefore

1. reads the drawer's own recorded world cloud and measures the front-panel
   frame from it: the outward axis toward the base, the panel band, the panel
   front plane, its recorded thickness and an aim point that is one half
   thickness inside that front face, so the fingers must be inside material and
   not in front of it;
2. asks the frozen navigation candidate ``trial_w05_p02`` after every bounded
   ``navigate_relative`` step and consumes its ``docking_met`` verdict, feeding
   ``corrective_local_delta`` back to the base instead of assuming the requested
   standoff was reached;
3. asks the frozen manipulation candidate ``trial_w05_p01`` for a parallel-jaw
   contact declaration, but only executes a declaration whose two pads sit on
   opposed recorded surfaces with the closing axis on the pad line - a
   declaration whose pads lie on one flat face would close on air;
4. reaches every pose with ``move_hand`` and then *measures* the achieved TCP,
   re-commanding once and creeping the base toward the panel when the residual
   says the arm stalled short, and seats the fingers past the front face before
   closing;
5. accepts a close only when the measured finger separation is inside the
   recorded pinch band, pulls outward along the measured panel axis in small
   increments, stops when the measured aperture says the grip was lost, and
   reports the drawer opening re-projected from the drawer's own fresh cloud.
"""

import math
import traceback

import numpy as np

_Z = np.array([0.0, 0.0, 1.0])

CONFIG = {'candidate_max_points': 600,
 'arm': 0,
 'plane_band_m': 0.012,
 'plane_min_tilt_deg': 60.0,
 'plane_min_inlier': 0.55,
 'pregap_m': 0.06,
 'short_reach_m': 0.04,
 'reach_tol_m': 0.016,
 'contact_sep_m': 0.01,
 'lost_sep_m': 0.005,
 'min_insert_m': 0.014,
 'max_insert_m': 0.03,
 'axis_tol_m': 0.035,
 'tag': 'panel_seat_arm_pull',
 'strategy': 'arm_first',
 'nav_alias': 'trial_w05_p02',
 'nav_extended': True,
 'nav_max_translation_m': 0.12,
 'nav_max_yaw_rad': 0.5,
 'plane_alias': None,
 'pinch_alias': 'trial_w05_p01',
 'pinch_width_band': [0.035, 0.085],
 'standoff_m': 0.52,
 'standoff_tol_m': 0.035,
 'xy_tolerance_m': 0.02,
 'yaw_tolerance_rad': 0.05,
 'max_nav': 10,
 'base_advance_m': 0.05,
 'insert_m': 0.014,
 'too_open_sep_m': 0.08,
 'pull_step_m': 0.022,
 'pull_steps': 8,
 'enough_m': 0.09,
 'base_pull_steps': 6,
 'base_pull_step_m': 0.045,
 'max_hand': 34,
 'cycles': 1,
 'cycle_steps': 3,
 'cycle_limit_m': 0.08}


# ---------------------------------------------------------------- geometry
def unit(v):
    try:
        a = np.asarray(v, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if a.size != 3 or not np.isfinite(a).all():
        return None
    n = float(np.linalg.norm(a))
    if not np.isfinite(n) or n < 1e-9:
        return None
    return a / n


def R_quat_wxyz(m):
    try:
        a = np.asarray(m, dtype=float)
    except (TypeError, ValueError):
        return None
    if a.shape != (3, 3) or not np.isfinite(a).all():
        return None
    t = float(a[0, 0] + a[1, 1] + a[2, 2])
    if t > 0.0:
        s = math.sqrt(t + 1.0) * 2.0
        w, x = 0.25 * s, (a[2, 1] - a[1, 2]) / s
        y, z = (a[0, 2] - a[2, 0]) / s, (a[1, 0] - a[0, 1]) / s
    elif a[0, 0] > a[1, 1] and a[0, 0] > a[2, 2]:
        s = math.sqrt(1.0 + a[0, 0] - a[1, 1] - a[2, 2]) * 2.0
        w, x = (a[2, 1] - a[1, 2]) / s, 0.25 * s
        y, z = (a[0, 1] + a[1, 0]) / s, (a[0, 2] + a[2, 0]) / s
    elif a[1, 1] > a[2, 2]:
        s = math.sqrt(1.0 + a[1, 1] - a[0, 0] - a[2, 2]) * 2.0
        w, x = (a[0, 2] - a[2, 0]) / s, (a[0, 1] + a[1, 0]) / s
        y, z = 0.25 * s, (a[1, 2] + a[2, 1]) / s
    else:
        s = math.sqrt(1.0 + a[2, 2] - a[0, 0] - a[1, 1]) * 2.0
        w, x = (a[1, 0] - a[0, 1]) / s, (a[0, 2] + a[2, 0]) / s
        y, z = (a[1, 2] + a[2, 1]) / s, 0.25 * s
    q = np.array([w, x, y, z], dtype=float)
    n = float(np.linalg.norm(q))
    if n < 1e-9 or not np.isfinite(n):
        return None
    return q / n


def frame_quat(x_axis, y_hint):
    """wxyz quaternion whose +X is ``x_axis`` and +Y leans toward ``y_hint``."""
    x = unit(x_axis)
    if x is None:
        return None
    try:
        hint = np.asarray(y_hint, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None
    if hint.size != 3 or not np.isfinite(hint).all():
        return None
    y = unit(hint - float(np.dot(hint, x)) * x)
    if y is None:
        return None
    z = unit(np.cross(x, y))
    if z is None:
        return None
    return R_quat_wxyz(np.column_stack([x, y, z]))


def to_xyzw(q_wxyz):
    q = np.asarray(q_wxyz, dtype=float).reshape(-1)
    return np.array([q[1], q[2], q[3], q[0]], dtype=float)


def wrap(a):
    v = (float(a) + math.pi) % (2.0 * math.pi) - math.pi
    return math.pi if v <= -math.pi else v


def clamp(v, lo, hi):
    return max(-float(lo), min(float(lo), float(v))) if hi is None else \
        max(-float(lo), min(float(hi), float(v)))


def points_of(value, minimum=8):
    try:
        pts = np.asarray(value, dtype=float)
    except (TypeError, ValueError):
        return None
    if pts.ndim != 2 or pts.shape[1] != 3:
        return None
    if not np.isfinite(pts).all():
        pts = pts[np.isfinite(pts).all(axis=1)]
    if pts.shape[0] < minimum:
        return None
    return pts


def local_normal(pts, point, k=14):
    """Surface normal of the recorded patch nearest ``point``, away from the cloud centre."""
    try:
        d = np.linalg.norm(pts - np.asarray(point, dtype=float).reshape(3), axis=1)
    except (TypeError, ValueError):
        return None
    order = np.argsort(d)
    patch = pts[order[:max(6, min(int(k), pts.shape[0]))]]
    if patch.shape[0] < 6:
        return None
    centre = patch.mean(axis=0)
    try:
        _, _, vt = np.linalg.svd(patch - centre, full_matrices=False)
    except np.linalg.LinAlgError:
        return None
    n = unit(vt[2])
    if n is None:
        return None
    away = centre - pts.mean(axis=0)
    if float(np.dot(n, away)) < 0.0:
        n = -n
    return n


# ----------------------------------------------------------------- episode
class Session(object):
    def __init__(self, public, tools, config):
        self.public = public
        self.tools = tools
        self.cfg = dict(config)
        self.notes = []
        self.halt = False
        self.n_hand = 0
        self.n_nav = 0
        self.arm = int(self.cfg.get("arm", 0))
        self.base0 = None
        self.out = None
        self.tangent = None
        self.ref = None
        self.front0 = None
        self.aim = None
        self.quat = None
        self.approach = None
        self.max_sep = 0.0
        self.best = 0.0
        self._obs = None
        self._obs_read = False

    # -- plumbing ------------------------------------------------------
    def note(self, tag, text):
        if len(self.notes) < 80:
            self.notes.append(str(tag) + ": " + str(text)[:170])

    def observation(self, refresh=True):
        if refresh or not self._obs_read:
            self._obs_read = True
            try:
                self._obs = self.tools.latest_observation()
            except Exception as exc:  # noqa: BLE001
                self.note("context", repr(exc)[:120])
        return self._obs

    def _expired(self, exc):
        text = repr(exc)
        if "ToolContextExpired" in text or "disabled after termination" in text:
            self.halt = True
            self.note("halt", text[:120])
            return True
        return False

    def call(self, name, *args, **kwargs):
        if self.halt:
            return None
        fn = getattr(self.public, name, None)
        if fn is None:
            self.note("missing", name)
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if not self._expired(exc):
                self.note(name, repr(exc)[:150])
            return None

    def tool_call(self, alias, inputs):
        """One frozen candidate call inside an effect scope bound to a fresh context."""
        if self.halt or not alias:
            return None
        try:
            context = self.tools.latest_observation()
        except Exception as exc:  # noqa: BLE001
            if self._expired(exc):
                return None
            context = None
        try:
            with self.tools.effect(context) as scope:
                value = scope.call(alias, inputs=inputs)
        except Exception as exc:  # noqa: BLE001
            if not self._expired(exc):
                self.note("tool", str(alias) + " " + repr(exc)[:130])
            return None
        if not isinstance(value, dict):
            self.note("tool", str(alias) + " non-mapping result")
            return None
        return value

    # -- state reads ---------------------------------------------------
    def base(self):
        raw = self.call("get_robot_position")
        if not isinstance(raw, (tuple, list)) or len(raw) < 3:
            return None
        try:
            pos = np.asarray(raw[0], dtype=float).reshape(-1)
            yaw = float(raw[2])
        except (TypeError, ValueError):
            return None
        if pos.size != 3 or not np.isfinite(pos).all() or not math.isfinite(yaw):
            return None
        return pos, yaw

    def joints(self):
        raw = self.call("get_current_joint_positions")
        if raw is None:
            return None
        try:
            arr = np.asarray(raw, dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None
        if arr.size != 20 or not np.isfinite(arr).all():
            return None
        return arr

    def aperture(self):
        arr = self.joints()
        if arr is None:
            return None
        a, b = (16, 17) if self.arm == 0 else (18, 19)
        sep = float(arr[a] + arr[b])
        if not math.isfinite(sep):
            return None
        self.max_sep = max(self.max_sep, sep)
        return sep

    def eef(self):
        raw = self.call("get_current_eef_pose", self.arm)
        if not isinstance(raw, (tuple, list)) or len(raw) < 2:
            return None
        try:
            pos = np.asarray(raw[0], dtype=float).reshape(-1)
        except (TypeError, ValueError):
            return None
        if pos.size != 3 or not np.isfinite(pos).all():
            return None
        return pos

    def cloud(self, label="drawer"):
        raw = self.call("get_object_pose", label, True)
        out = {"pos": None, "points": None, "extent": None}
        if not isinstance(raw, (tuple, list)) or len(raw) < 2:
            return out
        try:
            if raw[0] is not None:
                pos = np.asarray(raw[0], dtype=float).reshape(-1)
                if pos.size == 3 and np.isfinite(pos).all():
                    out["pos"] = pos
            if len(raw) > 2 and raw[2] is not None:
                ext = np.asarray(raw[2], dtype=float).reshape(-1)
                if ext.size == 3 and np.isfinite(ext).all():
                    out["extent"] = ext
            if len(raw) > 3 and raw[3] is not None:
                pts = points_of(raw[3])
                if pts is not None:
                    out["points"] = pts
        except (TypeError, ValueError):
            pass
        return out

    def in_hand(self):
        raw = self.call("check_object_in_hand", self.arm)
        return raw is True

    # -- frozen candidate verifiers ------------------------------------
    def verify_docking(self, before, delta, after, tol_xy, tol_yaw):
        alias = self.cfg.get("nav_alias")
        if not alias or before is None or after is None:
            return None
        inputs = {
            "base_pose_world": [float(before[0][0]), float(before[0][1]), float(before[1])],
            "requested_local_delta": {
                "forward_m": float(delta[0]),
                "lateral_m": float(delta[1]),
                "delta_yaw": float(delta[2]),
            },
            "achieved_pose_world": [float(after[0][0]), float(after[0][1]), float(after[1])],
            "xy_tolerance_m": float(max(1e-4, tol_xy)),
            "yaw_tolerance_rad": float(max(1e-4, tol_yaw)),
        }
        if self.cfg.get("nav_extended"):
            inputs["max_translation_per_call_m"] = float(self.cfg["nav_max_translation_m"])
            inputs["max_yaw_per_call_rad"] = float(self.cfg["nav_max_yaw_rad"])
        value = self.tool_call(alias, inputs)
        if value is None:
            return None
        if value.get("docking_verified") is False or value.get("error") is not None:
            # frozen rejection branch: no decision, use the measured base instead
            self.note("dockcheck", "rejected")
            return None
        met = value.get("docking_met")
        if met is None:
            met = value.get("within_tolerance")
        corr = value.get("corrective_local_delta")
        return bool(met), corr

    def declare_plane(self, pts, ref):
        alias = self.cfg.get("plane_alias")
        if not alias or pts is None:
            return None
        cap = int(self.cfg.get("candidate_max_points", 600))
        cloud = np.asarray(pts, dtype=float)
        if cloud.shape[0] > cap:
            keep = np.linspace(0, cloud.shape[0] - 1, cap).astype(int)
            cloud = cloud[keep]
        inputs = {
            "target_label": "drawer",
            "points_world_m": [[float(p[0]), float(p[1]), float(p[2])] for p in cloud],
            "point_count": int(cloud.shape[0]),
            "band_m": float(self.cfg.get("plane_band_m", 0.012)),
        }
        value = self.tool_call(alias, inputs)
        if value is None:
            return None
        if value.get("plane_declared") is not True:
            self.note("plane", "rejected")
            return None
        try:
            normal = unit(value["normal_world"])
            centroid = np.asarray(value["centroid_world"], dtype=float).reshape(3)
            frac = float(value["inlier_fraction"])
            tilt = float(value["plane_tilt_deg"])
        except (KeyError, TypeError, ValueError):
            return None
        if normal is None or not np.isfinite(centroid).all():
            return None
        # the declared axis must be horizontal enough to pull along and must fit the cloud
        if tilt < float(self.cfg.get("plane_min_tilt_deg", 60.0)):
            self.note("plane", "tilt %.1f" % tilt)
            return None
        if frac < float(self.cfg.get("plane_min_inlier", 0.55)):
            self.note("plane", "frac %.2f" % frac)
            return None
        if float(np.dot(normal, (self.base0 if self.base0 is not None else centroid) - centroid)) < 0.0:
            normal = -normal
        self.note("plane", "n=%s frac=%.2f tilt=%.0f" % (np.round(normal, 3).tolist(), frac, tilt))
        return {"normal": normal, "centroid": centroid, "frac": frac, "tilt": tilt}

    def declare_pinch(self, pts, ref):
        alias = self.cfg.get("pinch_alias")
        if not alias or pts is None:
            return None
        cap = int(self.cfg.get("candidate_max_points", 600))
        cloud = np.asarray(pts, dtype=float)
        if cloud.shape[0] > cap:
            keep = np.linspace(0, cloud.shape[0] - 1, cap).astype(int)
            cloud = cloud[keep]
        centre = ref if ref is not None else cloud.mean(axis=0)
        inputs = {
            "points_world_m": [[float(p[0]), float(p[1]), float(p[2])] for p in cloud],
            "point_count": int(cloud.shape[0]),
            "observed_object_center_world_m": [float(centre[0]), float(centre[1]), float(centre[2])],
        }
        band = self.cfg.get("pinch_width_band")
        if band:
            inputs["min_pinch_width_m"] = float(band[0])
            inputs["max_pinch_width_m"] = float(band[1])
        value = self.tool_call(alias, inputs)
        if value is None:
            return None
        if value.get("pinch_declared") is False or value.get("error") is not None:
            self.note("pinch", "rejected")
            return None
        try:
            pads = np.asarray(value["pad_points_world_m"], dtype=float).reshape(2, 3)
            closing = unit(value["closing_axis_world"])
            approach = unit(value["approach_axis_world"])
            width = float(value["pinch_width_m"])
        except (KeyError, TypeError, ValueError):
            return None
        tcp = None
        for key in ("tcp_world_m", "tcp_position_world_m"):
            if key in value:
                try:
                    tcp = np.asarray(value[key], dtype=float).reshape(3)
                except (TypeError, ValueError):
                    tcp = None
                break
        if tcp is None or closing is None or approach is None:
            return None
        if not np.isfinite(tcp).all() or not np.isfinite(pads).all() or not math.isfinite(width):
            return None
        if not (0.005 < width < 0.120):
            return None
        decl = {"tcp": tcp, "pads": pads, "closing": closing, "approach": approach,
                "width": width, "kind": str(value.get("feature_kind", "declared"))}
        ok, why = self.straddles(decl, pts)
        self.note("pinch", "%s w=%.3f %s %s"
                  % (decl["kind"], width, "usable" if ok else "rejected", why))
        if not ok:
            return None
        return decl

    def straddles(self, decl, pts):
        """A pinch is executable only if the two pads sit on opposed surfaces."""
        if pts is None or decl.get("pads") is None:
            return False, "no cloud"
        n0 = local_normal(pts, decl["pads"][0])
        n1 = local_normal(pts, decl["pads"][1])
        if n0 is None or n1 is None:
            return False, "no local normal"
        dot = float(np.dot(n0, n1))
        if dot > -0.30:
            return False, "pads face the same way (%.2f): jaws close on air" % dot
        span = unit(decl["pads"][1] - decl["pads"][0])
        if span is None:
            return False, "coincident pads"
        if abs(float(np.dot(span, decl["closing"]))) < 0.80:
            return False, "closing axis off the pad line"
        if float(np.dot(decl["approach"], n0 + n1)) < -0.20:
            return False, "approach leaves the pad pair"
        return True, "opposed"

    # -- measured panel frame -----------------------------------------
    def panel(self, pts, ref):
        out = self.out
        a = (pts - ref) @ out
        b = (pts - ref) @ self.tangent
        c = pts[:, 2] - float(ref[2])
        b0 = float(np.median(b))
        c0 = float(np.median(c))
        win = (np.abs(b - b0) <= 0.11) & (np.abs(c - c0) <= 0.075)
        if int(win.sum()) < 12:
            win = np.ones(pts.shape[0], dtype=bool)
        al = a[win]
        hi = float(np.percentile(al, 80.0))
        lo = float(np.percentile(al, 20.0))
        front = float(np.median(al[al >= hi])) if int((al >= hi).sum()) else float(np.median(al))
        back = float(np.median(al[al <= lo])) if int((al <= lo).sum()) else front - 0.04
        thick = float(front - back)
        if not math.isfinite(thick) or thick <= 0.0:
            thick = 0.04
        thick = max(0.008, min(0.090, thick))
        b1 = float(np.median(b[win]))
        c1 = float(np.median(c[win]))
        depth = 0.5 * thick
        depth = min(float(self.cfg.get("max_insert_m", 0.03)),
                    max(float(self.cfg.get("min_insert_m", 0.014)), depth))
        aim = (np.asarray(ref, dtype=float) + out * (front - depth)
               + self.tangent * b1 + _Z * c1)
        return {"front": front, "back": back, "thick": thick, "b": b1, "c": c1,
                "depth": depth, "aim": aim}

    def travel(self):
        if self.ref is None or self.out is None or self.front0 is None:
            return None
        found = self.cloud("drawer")
        pts = found["points"]
        if pts is None:
            return None
        a = (pts - self.ref) @ self.out
        hi = float(np.percentile(a, 80.0))
        sel = a[a >= hi]
        if sel.size < 3:
            return None
        return float(np.median(sel) - self.front0)

    def measure(self):
        value = self.travel()
        if value is not None and math.isfinite(value):
            self.best = max(self.best, float(value))
        return self.best

    # -- motion --------------------------------------------------------
    def hand(self, position, quat_wxyz, allow_lift=True):
        if self.halt or self.n_hand >= int(self.cfg.get("max_hand", 34)):
            return None
        self.n_hand += 1
        pose = (np.asarray(position, dtype=float).reshape(3).copy(), to_xyzw(quat_wxyz).copy())
        return self.call("move_hand", pose, self.arm, bool(allow_lift))

    def reach(self, position, quat_wxyz, tol=None, iters=2):
        tol = float(self.cfg.get("reach_tol_m", 0.016) if tol is None else tol)
        target = np.asarray(position, dtype=float).reshape(3)
        measured = None
        for index in range(max(1, int(iters))):
            if self.halt or self.n_hand >= int(self.cfg.get("max_hand", 34)):
                break
            self.hand(target, quat_wxyz)
            measured = self.eef()
            if measured is None:
                return None
            if float(np.linalg.norm(measured - target)) <= tol:
                break
            if index > 0:
                break
        if measured is not None:
            self.note("reach", "res=%.3f n=%d" % (float(np.linalg.norm(measured - target)), self.n_hand))
        return measured

    def dock_step(self, forward, lateral, delta_yaw, tol_xy=None, tol_yaw=None, correct=True):
        if self.halt or self.n_nav >= int(self.cfg.get("max_nav", 10)):
            return False
        before = self.base()
        if before is None:
            return False
        fwd = clamp(forward, 0.95, 0.95)
        lat = clamp(lateral, 0.95, 0.95)
        dyaw = clamp(delta_yaw, 0.70, 0.70)
        self.n_nav += 1
        raw = self.call("navigate_relative", fwd, lat, dyaw)
        after = self.base()
        if after is None:
            self.note("nav", "no pose")
            return False
        moved = float(np.linalg.norm(after[0][:2] - before[0][:2]))
        reason = None
        if isinstance(raw, dict) and raw.get("success") is False:
            reason = raw.get("failure_code")
        elif raw is None:
            reason = "no result"
        met = None
        corr = None
        verdict = self.verify_docking(
            before, (fwd, lat, dyaw), after,
            float(tol_xy if tol_xy is not None else self.cfg.get("xy_tolerance_m", 0.020)),
            float(tol_yaw if tol_yaw is not None else self.cfg.get("yaw_tolerance_rad", 0.045)))
        if verdict is not None:
            met, corr = verdict
        self.note("nav", "%s f=%.3f l=%.3f y=%.3f moved=%.3f met=%s"
                  % (reason, fwd, lat, dyaw, moved, met))
        if reason is not None and moved < 0.004:
            return False
        if correct and met is False and isinstance(corr, dict):
            try:
                cf = clamp(float(corr.get("forward_m", 0.0) or 0.0), 0.09, 0.09)
                cl = clamp(float(corr.get("lateral_m", 0.0) or 0.0), 0.09, 0.09)
                cy = clamp(float(corr.get("delta_yaw", 0.0) or 0.0), 0.20, 0.20)
            except (TypeError, ValueError):
                return True
            if abs(cf) > 0.004 or abs(cl) > 0.004 or abs(cy) > 0.02:
                if self.n_nav < int(self.cfg.get("max_nav", 10)):
                    self.n_nav += 1
                    self.call("navigate_relative", cf, cl, cy)
        return True

    def dock_to(self, aim):
        stand = float(self.cfg.get("standoff_m", 0.52))
        tol = float(self.cfg.get("standoff_tol_m", 0.035))
        out = unit(np.array([self.out[0], self.out[1], 0.0]))
        if out is None:
            return False
        for _ in range(int(self.cfg.get("max_nav", 10))):
            cur = self.base()
            if cur is None:
                return False
            want = np.asarray(aim, dtype=float)[:2] + out[:2] * stand
            d = want - cur[0][:2]
            dist = float(np.linalg.norm(d))
            bearing = math.atan2(float(aim[1]) - float(cur[0][1]), float(aim[0]) - float(cur[0][0]))
            face = wrap(bearing - cur[1])
            if dist <= tol and abs(face) <= 0.16:
                self.note("dock", "r=%.3f face=%.2f ok" % (dist, face))
                return True
            if abs(face) > 0.45:
                if not self.dock_step(0.0, 0.0, clamp(face, 0.35, 0.35), correct=False):
                    self.note("dock", "turn stalled")
                    return dist <= tol + 0.10
                continue
            cy, sy = math.cos(cur[1]), math.sin(cur[1])
            fwd = cy * float(d[0]) + sy * float(d[1])
            lat = -sy * float(d[0]) + cy * float(d[1])
            ok = self.dock_step(clamp(fwd, 0.12, 0.12), clamp(lat, 0.12, 0.12), clamp(face, 0.25, 0.25))
            if not ok:
                self.note("dock", "stalled r=%.3f" % dist)
                return dist <= tol + 0.12
        return False

    def advance_base(self, direction, step=None, tol_xy=None):
        back = unit(direction)
        step = float(self.cfg.get("base_advance_m", 0.040) if step is None else step)
        if back is None:
            return False
        cur = self.base()
        if cur is None:
            return False
        cy, sy = math.cos(cur[1]), math.sin(cur[1])
        fwd = cy * float(back[0]) + sy * float(back[1])
        lat = -sy * float(back[0]) + cy * float(back[1])
        return self.dock_step(fwd * step, lat * step, 0.0, tol_xy=tol_xy)

    # -- grip ----------------------------------------------------------
    def close_measure(self):
        self.call("close_gripper", self.arm)
        return self.aperture()

    def grip(self, target, approach, quat, seat_extra=None):
        """Open, approach, seat inside the panel, close, verify by measured aperture."""
        self.call("open_gripper", self.arm)
        gap = float(self.cfg.get("pregap_m", 0.060))
        pre = np.asarray(target, dtype=float).reshape(3) - approach * gap
        measured = self.reach(pre, quat, iters=2)
        if measured is None:
            return 0.0
        short = float(np.linalg.norm(measured - pre))
        if short > float(self.cfg.get("short_reach_m", 0.040)):
            self.note("pre", "short %.3f" % short)
            if self.advance_base(approach):  # base creeps toward the drawer it cannot reach
                measured = self.reach(pre, quat, iters=1)
            if measured is None:
                return 0.0
        insert = float(self.cfg.get("insert_m", 0.012)) if seat_extra is None else float(seat_extra)
        seat = np.asarray(target, dtype=float).reshape(3) + approach * insert
        self.reach(seat, quat, iters=2)
        sep = self.close_measure()
        self.note("close", "sep=%s" % (None if sep is None else round(sep, 4)))
        if sep is None:
            return 0.0
        if sep < float(self.cfg.get("contact_sep_m", 0.010)):
            return 0.0
        if sep > float(self.cfg.get("too_open_sep_m", 0.086)):
            self.note("close", "jaws not blocked")
            return 0.0
        return float(sep)

    # -- pull ----------------------------------------------------------
    def pull_arm(self, step=None, steps=None, limit=None):
        step = float(self.cfg.get("pull_step_m", 0.022) if step is None else step)
        steps = int(self.cfg.get("pull_steps", 8) if steps is None else steps)
        limit = float(self.cfg.get("enough_m", 0.09) if limit is None else limit)
        total = 0.0
        for index in range(steps):
            if self.halt or self.n_hand >= int(self.cfg.get("max_hand", 34)):
                break
            cur = self.eef()
            if cur is None or self.quat is None:
                break
            target = cur + self.out * step
            self.hand(target, self.quat)
            new = self.eef()
            if new is None:
                break
            total += max(0.0, float(np.dot(new - cur, self.out)))
            if index % 2 == 1:
                self.measure()
            sep = self.aperture()
            if sep is not None and sep < float(self.cfg.get("lost_sep_m", 0.005)):
                self.note("pull", "grip lost at %.3f" % total)
                break
            if total >= limit:
                break
        value = self.measure()
        self.note("pull", "arm=%.3f drawer=%.3f" % (total, value))
        return total, value

    def pull_base(self, steps=None, step=None, limit=None):
        steps = int(self.cfg.get("base_pull_steps", 5) if steps is None else steps)
        step = float(self.cfg.get("base_pull_step_m", 0.042) if step is None else step)
        limit = float(self.cfg.get("enough_m", 0.09) if limit is None else limit)
        total = 0.0
        for _ in range(steps):
            if self.halt:
                break
            if not self.advance_base(self.out, step):
                self.note("pull_base", "stalled")
                break
            value = self.measure()
            total = float(value)
            sep = self.aperture()
            self.note("pull_base", "step=%.3f drawer=%.3f sep=%s"
                      % (step, value, None if sep is None else round(sep, 4)))
            if sep is not None and sep < float(self.cfg.get("lost_sep_m", 0.005)):
                self.note("pull_base", "grip lost")
                break
            if total >= limit:
                break
        return total

    # -- episode -------------------------------------------------------
    def prepare(self, pose):
        """Outward/tangent frame, optional candidate plane, measured panel frame."""
        pts = pose["points"]
        ref = pose["pos"] if pose["pos"] is not None else np.median(pts, axis=0)
        self.ref = np.asarray(ref, dtype=float).reshape(3)
        hint = unit(np.array([self.base0[0] - self.ref[0],
                              self.base0[1] - self.ref[1], 0.0]))
        if hint is None:
            hint = unit(self.base0 - self.ref)
        if hint is None:
            self.note("frame", "no outward direction")
            return None
        self.out = hint
        tangent = unit(np.cross(_Z, self.out))
        if tangent is None:
            tangent = unit(np.cross(self.out, _Z))
        if tangent is None:
            self.note("frame", "no tangent")
            return None
        self.tangent = tangent
        plane = self.declare_plane(pts, self.ref)
        if plane is not None:
            self.out = plane["normal"]
            tangent = unit(np.cross(_Z, self.out))
            if tangent is not None:
                self.tangent = tangent
            self.ref = plane["centroid"]
        frame = self.panel(pts, self.ref)
        self.front0 = frame["front"]
        self.aim = frame["aim"]
        self.note("frame", "out=%s front=%.3f thick=%.3f aim=%s"
                  % (np.round(self.out, 3).tolist(), frame["front"], frame["thick"],
                     np.round(self.aim, 3).tolist()))
        return frame

    def set_hand(self, approach, closing):
        approach = unit(approach)
        if approach is None:
            return False
        if float(np.dot(approach, -self.out)) < 0.0:
            approach = -approach
        quat = frame_quat(approach, closing)
        if quat is None:
            quat = frame_quat(approach, _Z)
        if quat is None:
            self.note("grip", "no orientation")
            return False
        self.approach = approach
        self.quat = quat
        self.note("grip", "approach=%s closing=%s"
                  % (np.round(approach, 3).tolist(), np.round(unit(closing), 3).tolist()))
        return True

    def run(self):
        result = {"opened_m": 0.0, "tag": self.cfg.get("tag"), "notes": []}
        try:
            self.observation(refresh=True)
            start = self.base()
            if start is None:
                result["notes"] = list(self.notes)
                return result
            self.base0 = start[0]
            pose = self.cloud("drawer")
            if pose["points"] is None:
                pose = self.cloud("drawer")
            if pose["points"] is None:
                self.note("cloud", "unavailable")
                result["notes"] = list(self.notes)
                return result
            frame = self.prepare(pose)
            if frame is None:
                result["notes"] = list(self.notes)
                return result
            strategy = self.cfg.get("strategy", "arm_first")
            if strategy == "cycle":
                self.best = self.cycle(pose, frame)
            else:
                self.best = self.single(pose, frame)
            result["opened_m"] = round(float(max(0.0, self.best)), 4)
            result["grasped"] = bool(self.max_sep >= float(self.cfg.get("contact_sep_m", 0.010)))
        except Exception as exc:  # noqa: BLE001
            result["error"] = repr(exc)
        result["max_separation_m"] = round(float(self.max_sep), 4)
        result["hand_calls"] = int(self.n_hand)
        result["nav_calls"] = int(self.n_nav)
        result["notes"] = list(self.notes)
        return result

    def single(self, pose, frame):
        """Dock on the measured panel, grip once, pull along the measured outward axis."""
        decl = self.declare_pinch(pose["points"], self.ref)
        if decl is not None:
            target = decl["tcp"]
            closing = decl["closing"]
            approach = decl["approach"]
            self.aim = np.asarray(target, dtype=float).reshape(3)
        else:
            target = np.asarray(frame["aim"], dtype=float).reshape(3)
            closing = _Z
            approach = -self.out
        if not self.set_hand(approach, closing):
            return 0.0
        self.dock_to(target)
        sep = self.grip(target, self.approach, self.quat)
        if sep <= 0.0:
            # one retry: seat deeper and slightly lower, still inside the recorded panel
            alt = target - self.out * 0.010 - _Z * 0.012
            sep = self.grip(alt, self.approach, self.quat, seat_extra=0.026)
            if sep <= 0.0:
                self.call("open_gripper", self.arm)
                return 0.0
        if self.cfg.get("strategy") == "base_first":
            self.pull_base()
            if self.best < float(self.cfg.get("enough_m", 0.09)):
                self.pull_arm()
        else:
            self.pull_arm()
            if self.best < 0.020:
                self.pull_base()
        return self.best

    def cycle(self, pose, frame):
        """Grip, pull a short stroke, release, re-measure the panel and re-seat."""
        budget = int(self.cfg.get("cycles", 3))
        for index in range(budget):
            if self.halt:
                break
            found = self.cloud("drawer")
            if found["points"] is not None and index > 0:
                frame = self.panel(found["points"], self.ref)
                if frame is not None:
                    self.aim = frame["aim"]
            decl = self.declare_pinch(found["points"], self.ref) if found["points"] is not None else None
            if decl is not None:
                target = decl["tcp"]
                closing = decl["closing"]
                approach = decl["approach"]
                self.aim = np.asarray(target, dtype=float).reshape(3)
            else:
                target = np.asarray(self.aim, dtype=float).reshape(3)
                closing = _Z
                approach = -self.out
            if not self.set_hand(approach, closing):
                break
            if index == 0:
                self.dock_to(target)
            sep = self.grip(target, self.approach, self.quat)
            held = self.in_hand()
            self.note("cycle", "i=%d sep=%s in_hand=%s"
                      % (index, None if sep is None else round(sep, 4), held))
            if sep <= 0.0:
                alt = target - self.out * 0.010 - _Z * 0.012
                sep = self.grip(alt, self.approach, self.quat, seat_extra=0.028)
            if sep <= 0.0:
                self.call("open_gripper", self.arm)
                continue
            self.pull_arm(step=0.026, steps=int(self.cfg.get("cycle_steps", 3)),
                          limit=float(self.cfg.get("cycle_limit_m", 0.08)))
            self.call("open_gripper", self.arm)
            self.eef()
        if self.best < 0.020:
            self.pull_base()
        return self.best


def run_task(public, tools):
    """Run one episode; a policy error is reported, never raised."""
    try:
        return Session(public, tools, CONFIG).run()
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        return {"opened_m": 0.0, "error": repr(exc)}

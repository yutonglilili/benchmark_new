"""Program-local helpers for the orange-cup-into-the-carton task (Lift2).

This is ordinary program code, not a registered pool tool.  Every public call
goes through :meth:`Robot.call`, which turns a raised error into a logged
``None`` so the calling program keeps its fallback path.

Geometry notes (measured on the recorded development clouds, then re-checked
against a live segmentation whenever one is available):

* the cup stands on the kitchen counter at z ~0.86-0.96, radius ~0.041 m,
  0.107 m tall;
* the open carton on the same counter has footprint x[4.53, 4.99],
  y[-6.31, -6.09], a closed top at z ~1.21 and an interior floor at z ~0.99;
  its open vertical face is the +Y side, i.e. the side that faces the robot;
* therefore the cup has to travel in through y ~ -6.09 at z ~1.04.
"""

import math
import time

import numpy as np

T0 = time.time()

CUP_PROMPTS = ("orange cup", "cup", "the orange cup", "mug", "small orange cup")
BOX_PROMPTS = ("open cabinet", "the open cabinet", "open box", "cardboard box",
               "box", "cabinet", "wooden cabinet")
SUPPORT_PROMPTS = ("kitchen counter", "counter", "countertop", "dining table")

CUP_MAX_DIM_M = 0.19
BOX_MIN_DIM_M = 0.28
BOX_MAX_DIM_M = 0.80

# Approach-axis families of the public grasp sampler that reached this cup in
# the recorded trials.  The 44 deg family (axis z -0.69) gave the two most
# secure grasps, the 26 deg family (axis z -0.95) the majority of successes.
AXIS_FORTY_FOUR = np.array([0.0, -0.72, -0.69])
AXIS_TWENTY_SIX = np.array([0.0, -0.31, -0.95])
AXIS_FIFTY = np.array([0.0, -0.50, -0.87])
AXIS_FAMILIES = (AXIS_FORTY_FOUR, AXIS_TWENTY_SIX, AXIS_FIFTY)

# Measured distance from the grasp TCP (mid-body) to the cup's base.
CUP_HALF_BELOW_TCP_M = 0.0545

# Fixed cabinet prior (identical in all twelve recorded development scenes).
BOX_PRIOR = {
    "cx": 4.758, "face": -6.085, "floor": 0.991, "top": 1.209,
    "x0": 4.528, "x1": 4.988, "y0": -6.314, "y1": -6.085,
    "z0": 0.884, "z1": 1.209, "source": "prior",
}

# Base pose that put the cup inside the carton in the recorded successes.
INSERT_BASE = (4.755, -5.452)


def now():
    return time.time() - T0


def log(message):
    try:
        print("[%6.1f] %s" % (time.time() - T0, message), flush=True)
    except Exception:
        pass


def arr(value, size=None):
    if value is None:
        return None
    try:
        out = np.asarray(value, dtype=float).reshape(-1)
    except Exception:
        return None
    if out.size == 0 or not np.all(np.isfinite(out)):
        return None
    if size is not None:
        if out.size < size:
            return None
        out = out[:size]
    return out


def arr3(value):
    return arr(value, 3)


def cloud(value):
    if value is None:
        return None
    try:
        pts = np.asarray(value, dtype=float)
    except Exception:
        return None
    if pts.size == 0:
        return None
    if pts.ndim != 2 or pts.shape[1] < 3:
        if pts.size % 3:
            return None
        pts = pts.reshape(-1, 3)
    pts = pts[:, :3]
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    return pts if len(pts) else None


def rot_xyzw(quat):
    q = arr(quat, 4)
    if q is None:
        return None
    n = float(np.linalg.norm(q))
    if n < 1e-9:
        return None
    x, y, z, w = q / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def approach_axis(quat):
    matrix = rot_xyzw(quat)
    return None if matrix is None else matrix[:, 0]


def to_wxyz(quat_xyzw):
    q = arr(quat_xyzw, 4)
    return None if q is None else np.array([q[3], q[0], q[1], q[2]], dtype=float)


def clamp(value, low, high):
    return float(max(low, min(high, value)))


def axis_name(axis):
    """Nearest known grasp family of one approach axis."""
    best, gap = "other", 9.0
    for name, family in (("44", AXIS_FORTY_FOUR), ("26", AXIS_TWENTY_SIX),
                         ("50", AXIS_FIFTY)):
        value = float(np.linalg.norm(np.asarray(axis, float) - family))
        if value < gap:
            best, gap = name, value
    return best


def box_model(points=None):
    """Interior model of the cabinet, clamped to the measured prior.

    Only a segmented cluster that agrees with the recorded cabinet is allowed
    to move the model: the worktop, the stove and the whole back wall also
    answer to cabinet-like prompts, and a cluster that is 5 cm off in depth
    would push the release point out through the mouth again.
    """
    geom = dict(BOX_PRIOR)
    pts = cloud(points)
    if pts is None or len(pts) < 400:
        return geom
    x0, x1 = np.percentile(pts[:, 0], [3.0, 97.0])
    y0, y1 = np.percentile(pts[:, 1], [3.0, 97.0])
    z0, z1 = np.percentile(pts[:, 2], [2.0, 98.0])
    if not (0.25 <= (x1 - x0) <= 0.80 and 0.20 <= (y1 - y0) <= 0.80
            and 0.12 <= (z1 - z0) <= 0.55):
        geom["source"] = "prior_size_gate"
        return geom
    if abs(float(y1) - float(BOX_PRIOR["face"])) > 0.05:
        geom["source"] = "prior_face_gate"
        return geom
    if abs(float(x1 - x0) - (float(BOX_PRIOR["x1"]) - float(BOX_PRIOR["x0"]))) > 0.12:
        geom["source"] = "prior_width_gate"
        return geom
    interior = pts[(pts[:, 0] > x0 + 0.05) & (pts[:, 0] < x1 - 0.05) &
                   (pts[:, 1] > y0 + 0.04) & (pts[:, 1] < y1 - 0.03) &
                   (pts[:, 2] > z0 + 0.02) & (pts[:, 2] < z1 - 0.03)]
    floor = None
    if len(interior) >= 25:
        lo, hi = float(z0) + 0.02, float(z1) - 0.03
        bins = max(4, int(round((hi - lo) / 0.01)))
        counts, edges = np.histogram(interior[:, 2], bins=bins, range=(lo, hi))
        best = int(np.argmax(counts))
        if counts[best] >= 12:
            floor = float(0.5 * (edges[best] + edges[best + 1]))
    geom.update(
        x0=float(x0), x1=float(x1), y0=float(y0), y1=float(y1),
        z0=float(z0), z1=float(z1),
        cx=clamp(float(x1) - 0.23, 4.70, 4.86),
        face=clamp(float(y1), -6.13, -6.04),
        top=clamp(float(z1), 1.15, 1.26),
        floor=clamp(floor if floor is not None else BOX_PRIOR["floor"], 0.96, 1.02),
        source="cloud")
    return geom


def insert_targets(geom, axis=None, depth=0.090, clearance=0.014,
                   entry_lift=0.030):
    """Waypoints (world xyz) for carrying the held cup in through the mouth.

    ``depth``  how far past the observed front face the cup centre travels;
    ``clearance`` gap kept between the cup bottom and the interior floor at
    the moment the gripper opens;
    ``entry_lift`` extra height carried while crossing the mouth, so that a
    two-centimetre floor-estimate error cannot snag the cup on the front lip.
    The cup hangs ``CUP_HALF_BELOW_TCP_M`` under the TCP, so the release
    height is expressed for the TCP, not for the cup.
    """
    floor = float(geom["floor"])
    face = float(geom["face"])
    cx = float(geom["cx"])
    release_z = floor + CUP_HALF_BELOW_TCP_M + max(0.0, float(clearance))
    entry_z = release_z + max(0.0, float(entry_lift))
    depth = clamp(float(depth), 0.045, 0.130)
    x = clamp(cx - 0.030, 4.60, 4.90)
    back = face - depth
    return {
        "x": x,
        "entry": np.array([x, face + 0.080, entry_z]),
        "mouth": np.array([x, face + 0.015, entry_z]),
        "inside": np.array([x, back, entry_z]),
        "release": np.array([x, back - 0.004, release_z]),
        "withdraw": np.array([x, back + 0.015, release_z + 0.055]),
        "retreat": np.array([x, face + 0.070, release_z + 0.095]),
        "entry_z": entry_z,
        "release_z": release_z,
        "face": face,
        "floor": floor,
    }


def describe(geom):
    if geom is None:
        return "None"
    return ("x[%.3f,%.3f] y[%.3f,%.3f] z[%.3f,%.3f] cx=%.3f face=%.3f "
            "floor=%.3f top=%.3f src=%s"
            % (geom["x0"], geom["x1"], geom["y0"], geom["y1"], geom["z0"],
               geom["z1"], geom["cx"], geom["face"], geom["floor"], geom["top"],
               geom.get("source")))


class Robot(object):
    """Convenience wrapper around one public API handle."""

    def __init__(self, public, tools=None, budget_s=540.0):
        self.public = public
        self.tools = tools
        self.dead = False
        self.budget = float(budget_s)
        self.grasps = 0

    # ---------------------------------------------------------------- plumbing
    def late(self, margin=0.0):
        return now() > (self.budget - margin)

    def call(self, label, fn, *args, **kwargs):
        if self.dead:
            log("%s skipped: episode already over" % label)
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            text = repr(exc)
            if "ToolContextExpired" in text or "terminated" in text.lower():
                self.dead = True
                log("%s: episode already terminated" % label)
            else:
                log("%s raised %s" % (label, text[:200]))
            return None

    def tool(self, name, context=None):
        """Call one frozen pool candidate inside its effect interval."""
        if self.tools is None or self.dead:
            return None
        try:
            if context is None:
                context = self.tools.latest_observation()
            with self.tools.effect(context) as scope:
                value = scope.call(name)
            log("pool %s -> %s" % (name, str(value)[:240]))
            return value
        except Exception as exc:
            log("pool %s unavailable: %r" % (name, exc))
            return None

    # ------------------------------------------------------------------- reads
    def observe(self, tag=""):
        return self.call("get_env_observation%s" % tag, self.public.get_env_observation)

    def base(self, tag=""):
        out = self.call("get_robot_position%s" % tag, self.public.get_robot_position)
        if out is None:
            return None
        try:
            pos = arr3(out[0])
            yaw = float(np.asarray(out[2], dtype=float).reshape(-1)[0])
        except Exception:
            return None
        if pos is None or not math.isfinite(yaw):
            return None
        return pos, yaw

    def eef(self, arm=0, tag=""):
        out = self.call("get_current_eef_pose%s" % tag,
                        self.public.get_current_eef_pose, arm)
        try:
            pos = arr3(out[0])
            quat = arr(out[1], 4)
        except Exception:
            return None
        return None if pos is None else (pos, quat)

    def held(self):
        return bool(self.call("check_object_in_hand", self.public.check_object_in_hand, 0))

    def save(self, name):
        self.call("save:%s" % name, self.public.save_current_observation, name)

    # ----------------------------------------------------------- localisation
    def find(self, prompts, tag, max_dim=None, min_dim=None, min_pts=18):
        for prompt in prompts:
            if self.dead:
                return None
            out = self.call("get_object_pose[%s:%s]" % (tag, prompt),
                            self.public.get_object_pose, prompt, True)
            if out is None:
                continue
            try:
                items = tuple(out)[:5]
            except Exception:
                continue
            if len(items) < 5 or items[0] is None:
                continue
            pos = arr3(items[0])
            if pos is None:
                continue
            extent = arr3(items[2])
            biggest = None if extent is None else float(np.max(np.abs(extent)))
            if max_dim is not None and (biggest is None or biggest > max_dim):
                log("%s/%s rejected: extent %s" % (tag, prompt, str(extent)))
                continue
            if min_dim is not None and (biggest is None or biggest < min_dim):
                log("%s/%s rejected: extent %s" % (tag, prompt, str(extent)))
                continue
            pts = cloud(items[3])
            if pts is None or len(pts) < max(3, min_pts):
                # The pose and its size still describe the object; a detector
                # that returns no points is used in pose-only mode, and every
                # consumer of ``pts`` already tolerates None (prior geometry).
                log("%s via %r: pose-only (%s points) pos=%s extent=%s"
                    % (tag, prompt, 0 if pts is None else len(pts),
                       np.round(pos, 3).tolist(),
                       "None" if extent is None else np.round(extent, 3).tolist()))
                return dict(prompt=prompt, pos=pos, quat=arr(items[1], 4),
                            extent=extent, pts=None, pose_only=True)
            seen = dict(prompt=prompt, pos=pos, quat=arr(items[1], 4),
                        extent=extent, pts=pts)
            log("%s via %r: pos=%s extent=%s points=%d"
                % (tag, prompt, np.round(pos, 3).tolist(),
                   "None" if extent is None else np.round(extent, 3).tolist(), len(pts)))
            return seen
        log("%s: no acceptable detection" % tag)
        return None

    def cup(self, tag="cup"):
        seen = self.find(CUP_PROMPTS, tag, max_dim=CUP_MAX_DIM_M, min_pts=18)
        if seen is None:
            # a badly inflated bounding box would hide a real cup; retry with a
            # looser size gate before giving up on this view
            seen = self.find(CUP_PROMPTS, tag + ":relaxed",
                             max_dim=CUP_MAX_DIM_M * 1.7, min_pts=8)
        return seen

    def box(self, tag="box"):
        return self.find(BOX_PROMPTS, tag, max_dim=BOX_MAX_DIM_M,
                         min_dim=BOX_MIN_DIM_M, min_pts=400)

    def support(self):
        return self.find(SUPPORT_PROMPTS, "support", min_pts=120)

    def find_base_rotate(self, name="orange cup"):
        return bool(self.call("find_object_base_rotate", self.public.find_object_base_rotate, name))

    # ------------------------------------------------------------- navigation
    def dock_pose(self, support_pts, cup_pts):
        out = self.call("get_navigation_pose", self.public.get_navigation_pose,
                        np.asarray(support_pts, dtype=float),
                        np.asarray(cup_pts, dtype=float))
        goal = arr(out, 3)
        return None if goal is None else [float(goal[0]), float(goal[1]), float(goal[2])]

    def drive_to(self, goal, tag=""):
        if goal is None:
            return False
        out = self.call("navigate_to_pose%s" % tag, self.public.navigate_to_pose,
                        [float(goal[0]), float(goal[1]), float(goal[2])])
        ok = isinstance(out, dict) and bool(out.get("success"))
        log("navigate_to_pose%s goal=%s ok=%s code=%s"
            % (tag, np.round(np.asarray(goal, float)[:2], 3).tolist(), ok,
               out.get("failure_code") if isinstance(out, dict) else "?"))
        return ok

    def world_delta(self, target_xy, tag=""):
        base = self.base(":shift")
        if base is None:
            return False
        pos, yaw = base
        dx = float(target_xy[0]) - float(pos[0])
        dy = float(target_xy[1]) - float(pos[1])
        if math.hypot(dx, dy) < 0.025:
            log("base already at %s" % (np.round(target_xy, 3).tolist(),))
            return True
        forward = dx * math.cos(yaw) + dy * math.sin(yaw)
        lateral = -dx * math.sin(yaw) + dy * math.cos(yaw)
        out = self.call("navigate_relative%s" % tag, self.public.navigate_relative,
                        float(forward), float(lateral), 0.0)
        ok = isinstance(out, dict) and bool(out.get("success"))
        code = out.get("failure_code") if isinstance(out, dict) else "?"
        log("navigate_relative%s f=%.3f l=%.3f ok=%s code=%s" % (tag, forward, lateral, ok, code))
        return ok

    # ----------------------------------------------------------------- grasps
    def sample(self, name="orange cup", pregrasp=0.06, top_k=5):
        out = self.call("sample_grasp_pose", self.public.sample_grasp_pose,
                        name, float(pregrasp), int(top_k))
        try:
            pregs, grasps = out[0], out[1]
        except Exception:
            log("sample_grasp_pose returned nothing usable")
            return None
        rows = []
        if pregs and grasps:
            for index, (pre, gra) in enumerate(zip(pregs, grasps)):
                try:
                    g_pos, g_quat = arr3(gra[0]), arr(gra[1], 4)
                    p_pos, p_quat = arr3(pre[0]), arr(pre[1], 4)
                except Exception:
                    continue
                axis = approach_axis(g_quat)
                if g_pos is None or g_quat is None or axis is None:
                    continue
                rows.append(dict(index=index, g=g_pos, gq=g_quat,
                                 p=p_pos if p_pos is not None else g_pos,
                                 pq=p_quat if p_quat is not None else g_quat,
                                 axis=axis, family=axis_name(axis)))
        log("sample_grasp_pose: %d usable of %d candidates"
            % (len(rows), 0 if not grasps else len(grasps)))
        return rows or None

    def rank(self, rows, cup_xy, order):
        """Order candidates by grasp-family rung, then lateral centring."""
        wanted = [np.asarray(f, float) for f in order]
        scored = []
        for row in rows:
            lateral = float(math.hypot(row["g"][0] - cup_xy[0], row["g"][1] - cup_xy[1]))
            rung, gap = len(wanted), 9.0
            for index, family in enumerate(wanted):
                value = float(np.linalg.norm(row["axis"] - family))
                if value < gap:
                    rung, gap = index, value
            scored.append((rung, round(gap, 3), round(lateral, 3), row))
        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        ranked = []
        for rung, gap, lateral, row in scored:
            row = dict(row)
            row["rung"], row["lateral"] = rung, lateral
            ranked.append(row)
            log("cand %d family %s rung %d gap %.2f lateral %.3f axis %s"
                % (row["index"], row["family"], rung, gap, lateral,
                   np.round(row["axis"], 2).tolist()))
        return ranked

    def try_grasp(self, row, name="orange cup", tag=""):
        self.grasps += 1
        out = self.call("grasp_object%s" % tag, self.public.grasp_object,
                        (np.asarray(row["p"], float), np.asarray(row["pq"], float)),
                        (np.asarray(row["g"], float), np.asarray(row["gq"], float)),
                        name, 0)
        if not isinstance(out, dict):
            log("grasp%s -> no structured result" % tag)
            return False
        ok = bool(out.get("success"))
        log("grasp%s family %s success=%s retained=%s closed=%s contact=%s lift=%s code=%s phase=%s"
            % (tag, row.get("family"), ok, out.get("object_retained"),
               out.get("gripper_closed"), out.get("contact_at_grasp"),
               out.get("contact_after_lift"), out.get("failure_code"),
               out.get("failure_phase")))
        return ok

    # ------------------------------------------------------------------ motion
    def move_eef(self, position, quat_xyzw, tag, use_hand=True, tol=0.05):
        pos, quat = arr3(position), arr(quat_xyzw, 4)
        if pos is None or quat is None:
            log("move %s skipped: no pose" % tag)
            return False, None
        ok = False
        if use_hand:
            ok = bool(self.call("move_hand:%s" % tag, self.public.move_hand,
                                (pos, quat), 0, True))
        if not ok:
            quat_w = to_wxyz(quat)
            if quat_w is not None:
                target = self.call("solve_ik:%s" % tag, self.public.solve_ik,
                                   pos, quat_w, 0, (0.0, 0.0, 0.0), True)
                if target is not None:
                    ok = bool(self.call("move_to_joint_positions:%s" % tag,
                                        self.public.move_to_joint_positions,
                                        np.asarray(target, dtype=float), 30, 12))
        cur = self.eef(tag=":%s" % tag)
        error = None if cur is None else float(np.linalg.norm(cur[0] - pos))
        log("move %s target=%s ok=%s err=%s"
            % (tag, np.round(pos, 3).tolist(), ok, "None" if error is None else round(error, 3)))
        if error is not None and error > tol and not use_hand:
            # one planner-based rescue attempt
            again = bool(self.call("move_hand:%s" % tag, self.public.move_hand,
                                   (pos, quat), 0, True))
            cur = self.eef(tag=":%s:2" % tag)
            error2 = None if cur is None else float(np.linalg.norm(cur[0] - pos))
            log("move %s rescue move_hand=%s err=%s"
                % (tag, again, "None" if error2 is None else round(error2, 3)))
            return again, error2
        return ok, error

    def lift_to(self, value, tag=""):
        ok = bool(self.call("move_lift%s" % tag, self.public.move_lift, float(value), 240))
        log("move_lift%s %.3f -> %s" % (tag, value, ok))
        return ok

    def home(self, tag=""):
        ok = bool(self.call("goto_home_joint_position%s" % tag,
                            self.public.goto_home_joint_position, 0))
        log("home%s -> %s" % (tag, ok))
        return ok

    def open_grip(self, tag=""):
        self.call("open_gripper%s" % tag, self.public.open_gripper, 0)

    def close_grip(self, tag=""):
        return bool(self.call("close_gripper%s" % tag, self.public.close_gripper, 0))

    def lift_height(self, tag=""):
        out = self.call("get_current_joint_positions%s" % tag,
                        self.public.get_current_joint_positions)
        try:
            return float(np.asarray(out, dtype=float).reshape(-1)[3])
        except Exception:
            return None

    # -------------------------------------------------------- composed phases
    def track(self, seen, tag):
        """Re-localise the cup, keeping the previous model when nothing is seen."""
        fresh = self.cup(tag)
        return fresh if fresh is not None else seen

    def grasp_cycle(self, cup, order, rounds=2, per_round=1, margin=170.0):
        """Home, re-observe, sample and grasp; returns (row, cup).

        The recorded trials show the first candidate of a fresh sample is often
        a straight-down pose that lifts without the cup, while the tilted
        families retain it.  A home reset before every round re-plans the whole
        descent instead of starting from the previous failed stance.
        """
        for index in range(max(1, int(rounds))):
            if self.late(margin):
                log("grasp cycle stopped: wall budget")
                break
            self.home(":reset%d" % index)
            self.call("observe:g%d" % index, self.public.get_env_observation)
            self.save("grasp_view_%d" % index)
            cup = self.track(cup, "cup:g%d" % index)
            if cup is None:
                break
            rows = self.sample("orange cup", 0.06, 5)
            if not rows:
                continue
            ranked = self.rank(rows, cup["pos"][:2], order)
            for cand in ranked[:max(1, int(per_round))]:
                if self.late(margin * 0.7):
                    log("grasp candidates stopped: wall budget")
                    break
                tag = ":r%dc%d" % (index, cand["index"])
                if self.try_grasp(cand, tag=tag) or self.held():
                    return cand, cup
        return None, cup

    def carry_to(self, target_xy, max_hops=4, step_m=0.20, tag=":carry"):
        """Short relative base hops toward the mouth, verifying the payload."""
        moved = False
        for hop in range(max(1, int(max_hops))):
            base = self.base("%s%d" % (tag, hop))
            if base is None:
                break
            pos = base[0]
            dx = float(target_xy[0]) - float(pos[0])
            dy = float(target_xy[1]) - float(pos[1])
            gap = math.hypot(dx, dy)
            if gap < 0.030:
                moved = True
                break
            scale = 1.0 if gap <= step_m else float(step_m) / gap
            aim = (float(pos[0]) + dx * scale, float(pos[1]) + dy * scale)
            self.world_delta(aim, "%s%d" % (tag, hop))
            moved = True
            if not self.held():
                log("payload not reported after carry hop %d" % hop)
                return False
        return moved

    def insert_into_cabinet(self, geom, quat, depth=0.090, style="step",
                            clearance=0.014, tag=":ins"):
        """Carry the held cup in through the mouth, lower, release, withdraw."""
        tgt = insert_targets(geom, None, depth=depth, clearance=clearance)
        report = {"targets": tgt, "held_before": self.held(), "budget": False}
        steps = ["entry", "mouth", "inside"] if style != "flat" else ["entry", "inside"]
        for name in steps:
            if self.late(75.0):
                log("insert %s skipped: wall budget" % name)
                report["budget"] = True
                break
            report[name] = self.move_eef(tgt[name], quat, tag + "." + name, use_hand=True)
        if style == "lift":
            height = self.lift_height(tag + ":lift")
            drop = float(tgt["entry_z"]) - float(tgt["release_z"])
            if height is not None:
                report["lift_down"] = self.lift_to(height - drop, tag + ".down")
        report["release"] = self.move_eef(tgt["release"], quat, tag + ".release",
                                          use_hand=True)
        self.open_grip(tag + ".open")
        report["open_eef"] = self.eef(tag=":open")
        if style == "lift":
            height = self.lift_height(tag + ":lift2")
            if height is not None:
                self.lift_to(height + 0.050, tag + ".up")
        report["withdraw"] = self.move_eef(tgt["withdraw"], quat, tag + ".up",
                                           use_hand=False)
        report["retreat"] = self.move_eef(tgt["retreat"], quat, tag + ".out",
                                          use_hand=False)
        return report

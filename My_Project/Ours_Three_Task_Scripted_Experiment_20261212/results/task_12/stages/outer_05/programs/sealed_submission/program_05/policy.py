"""Pull open the door of the brown bedside table (Lift2, single stage).

Entry point: ``run_task(public, tools)``.

Every number below comes from a public return.  Geometry, motion primitives,
the dock and the door arc follow the proven single-stage policy; the handle
seating and the pinch verification are rebuilt around two frozen generated
tools:

* ``trial_w04_p01`` (handle affordance and rear clearance, perception) is
  handed the segmented handle cloud and a door-panel cloud read BEFORE it, plus
  the real number of public calls between the two reads, so the tool - not this
  caller - decides whether that face is fresh enough to stand the bar off.
  It measures the bar centre / axis / radius, the SIGNED standoff of the bar
  from that face, the free clearance behind the bar and a fits / marginal /
  too_tight verdict.  A rejection, an unresolved or stale face, or a null or
  too-tight clearance keeps the frame's own geometric seat depth; a measured
  clearance is consumed by the seat instead of being assumed.
* ``trial_w01_p02`` (measured pinch state) classifies the hold from the
  MEASURED finger apertures only.
* ``trial_w05_p01`` (bar validator, perception) is handed THIS view's bar
  cloud and decides alone whether the visible surface establishes a graspable
  cylindrical bar: a covered, self-consistent cross-section with a measured
  centre, axis, radius and required jaw gap, or a closed reject reason.  A
  validated bar replaces the door/bar fit as the seat datum (centre, axis,
  radius, pad gap, and only a NUMBER sigma); a surface that did not establish a
  bar (line-like section, diameter wider than the observed section, not
  bar-like) keeps the frame's geometric band instead of seating the aim, the
  pinch axis and the gap gate on a sliver, while a merely sparse detection is
  not evidence against the bar and changes nothing.  ``point_resolution_m`` is
  not published by the public API, so it is null and no sigma is claimed.
* ``trial_w05_p02`` (motion shortfall, motion) classifies the seat leg(s) that
  were ACTUALLY commanded and measured - signed residual, corrected goal, the
  base translation the systematic shortfall implies and a recommended action -
  and gates the close: ``reached`` closes, a measured shortfall is corrected
  (bounded: one base translation, then one corrected goal, re-measured each
  time), ``pose_infeasible`` / ``contact_blocked`` do not spend the attempt on
  a blind close, and an unmeasured seat is never read as a successful one.
* ``pool_tool_01`` (measured retention, manipulation) is asked after every
  drag increment with THIS step's pad angles, the TCP pose, the same-view bar
  observation and the previous sample, and its PUBLISHED verdict vocabulary
  (``engaged`` / ``sliding`` / ``escaped`` / ``unloaded`` / ``unknown``) is
  read as such: engaged and unknown keep the bite, sliding re-seats, escaped
  and unloaded stop the drag.  The per-pad contact channel, the pose sigma, the
  finger calibration and the capture times are not published by the public
  API, so they are null.

Base retreats: a base translation while the bar is pinched must not be CREDITED
as door rotation.  The old code added ``moved / radius`` radians to the banked
opening after every retreat, i.e. it assumed the hand dragged the door by
exactly the distance the base travelled.  That is a commanded motion, not a
measurement: when the pinch slipped the door stayed shut while the banked
opening jumped (a recorded 0.089 m retreat booked +17 deg and the next arc goal
tore the pinch off the bar).  Now every retreat is followed by a fresh
``opening_measure`` and only a MEASURED angle advances the banked opening.

Quaternion conventions: get_object_pose/solve_ik take WXYZ; TCP getters,
move_hand and sampled poses take XYZW.  Public observation contexts only.
"""

import math
import time

import numpy as np

ARM = 0
CLOSED_LIMIT_RAD = 0.0
OPEN_LIMIT_RAD = 0.044
TASK_TEXT = "Pull open the door of the brown bedside table."

CFG = {'adaptive_axis': True,
 'close_trials': 2,
 'dock_end_s': 100.0,
 'grasp_end_s': 150.0,
 'hard_end_s': 286.0,
 'max_attempts': 2,
 'measured_depth': True,
 'name': 'w04-doorgap-pool01-retention',
 'pre_legs': 2,
 'pull_end_s': 258.0,
 'reseat_end_s': 140.0,
 'seat_budget_s': 55.0,
 'seat_legs': 2,
 'seat_steps': 45,
 'seat_tol': 0.015,
 'trial_plan': 'remeasure',
 'use_handle_measure': True,
 'use_hold_state': True}

# Frozen generated-tool identities (alias -> immutable version).  The declared
# alias is tried first; the resolved version is the fallback name for a registry
# that keys the same tool by version, so the declaration is honoured either way.
P01_ALIAS = "trial_w01_p01"
P01_VERSION = "7f2f06b067f4cd6afc7e4fcebb18db18e9aac89b82b974d9deac713e617b1a7f"
P02_ALIAS = "trial_w01_p02"
P02_VERSION = "87df8677a5d44b609bd61f3c46482054a7423ca459738c06e4da1a080f75afa5"
W04_ALIAS = "trial_w04_p01"
W04_VERSION = "03b7fdc742b4fae36c7908932b3afb7f3ccfa907b635bdd796023d80c631615c"
# The declared pad clearance the seat plan needs BEHIND the bar (the same
# 6 mm the official preparation of that tool declares); it is a declared
# requirement, never a measurement.
REQUIRED_CLEARANCE_M = 0.006
RET_ALIAS = "pool_tool_01"
RET_VERSION = "082b3027e25ba75c44438d398fc8b5e75388c50bbb77720bdd163c83903c5eb2"
# Generated bar validator (trial_w05_p01): decides, from ONE view's bar cloud
# alone, whether the visible surface establishes a graspable cylindrical bar.
BAR_ALIAS = "trial_w05_p01"
BAR_VERSION = "01ff49beaa5805e5b301e4ae11658c671eb25e9beb8fef4c87caf81abba4b105"
# Generated motion-shortfall estimator (trial_w05_p02): classifies the seat
# legs that were actually commanded and measured.
SHORT_ALIAS = "trial_w05_p02"
SHORT_VERSION = "a862f51ae2ae1bb31af76cdfdf535ae48e359594cfd62fa816706dbe075eae4c"
# Declared seat tracking limits handed to it: the consumer's own seat tolerance
# and a 5 deg orientation allowance.  Thresholds, never contact evidence.
SEAT_POS_TOL_M = 0.015
SEAT_ORI_TOL_RAD = 0.08726646259971647
# A shortfall is only handed to the BASE when it is small enough to be a reach
# problem; a larger one means the plan is wrong, not that the base is short.
BASE_FIX_MAX_M = 0.14
# A bar surface that did not establish a bar is a reason not to seat on it; the
# bar the door/bar fit measured is not used then.
BAR_REJECT_NO_BAR = ("cross_section_not_covered", "thickness_inconsistent",
                     "not_bar_like")
# One policy text, three submitted programs: each switch removes exactly one
# decision so the variants stay interpretable.
FEATURE_BAR_VALIDATOR = False
FEATURE_SEAT_SHORTFALL = False
FEATURE_LATE_DOOR_REF = False
# The same physical bar (the table's door handle) from one control step to the
# next; the retention tool needs that identity to compare two observations.
HANDLE_TRACK_ID = "bedside_table_door_handle_bar"

# ---- prompts (text, min_score or None) -------------------------------------
SUPPORT_PROMPTS = (("white table", None), ("tabletop", None), ("table", None))
BODY_PROMPTS = (("brown bedside table", None), ("bedside table", None),
                ("brown cabinet", None), ("cabinet", None))
DOOR_PROMPTS = (("cabinet door", 0.05), ("door panel", None), ("door", None),
                ("brown door", None))
HANDLE_PROMPTS = (("cabinet handle", None), ("handle", None),
                  ("door knob", None), ("door handle", None))

# ---- perception gates ------------------------------------------------------
MIN_SUPPORT_POINTS = 150
MIN_BODY_POINTS = 60
MIN_DOOR_POINTS = 25
MIN_HANDLE_POINTS = 6
MAX_BODY_SPAN_M = 1.10
MAX_DOOR_SPAN_M = 0.90
MAX_HANDLE_SPAN_M = 0.28
SUPPORT_Z_BAND = (0.15, 1.40)
BODY_Z_BAND = (0.20, 1.75)
MAX_BASE_DIST_M = 6.0
MIN_BASE_DIST_M = 0.18

# ---- manipulation constants ------------------------------------------------
STEP_RAD = 0.175               # angular bite of one drag segment (~10 deg)
STEP_MIN_M = 0.026
STEP_MAX_M = 0.045
STEP_CAP_M = 0.050
MAX_VDZ_M = 0.015
SEAT_DEEP_M = 0.018            # geometric fallback seat depth (no measurement)
PREGRASP_M = 0.060
PHI_TARGET_DEG = 85.0
# One bite is at most STEP_MAX_M / radius rad (~8.6 deg at 0.30 m), so the old
# 10-step budget could only reach the 85 deg target in a run with no slip at
# all; the loop still stops on measured retention, stall, dry motion or the
# phase clock, so the larger budget only removes that arithmetic ceiling.
MAX_PULL_STEPS = 14
DEEPEN_M = 0.010
LATERAL_FIX_M = 0.014
LATERAL_SEARCH_M = 0.040         # sideways search of the door plane between closes
SEAT_TARGET_M = 0.011            # wanted pinch depth behind the handle front
RETRY_DEEP_MAX_M = 0.030         # a retry may go this much deeper into the bar
RETRY_BACK_MAX_M = 0.060         # ... or come back out this far, not further
RETRY_LAT_MAX_M = 0.100
HANDLE_MEM_TOL_M = 0.055
BLOCKED_ADV_M = 0.010
HINGE_FLIP_LAT_M = 0.020
GRIP_MIN_RAD = 0.0060          # geometric fallback thresholds only
GRIP_OPEN_RAD = 0.0435
GRIP_CLOSED_RAD = 0.0030
# Consumer-side bar-thickness gate on the measured aperture: a real 1.5 cm bar
# held between the pads read 0.0118-0.0170 rad on the one recorded success,
# while the empty closes read 0.00126-0.00238 rad, so a held classification
# whose widest pad never passed 0.006 rad is re-seated rather than pulled.
HOLD_MIN_APERTURE_RAD = 0.0060
HOLD_PROBE_RAD = 0.0090     # a hair-thin hold: halved first bites + slip check
RETREAT_M = 0.120
RETREAT_MIN_M = 0.060
DOOR_CLEAR_KEEP_M = 0.40
DOOR_CLEAR_TARGET_M = 0.48
REACH_MIN_M = 0.26
DEFAULT_RADIUS_M = 0.30
MIN_RADIUS_M = 0.12
MAX_RADIUS_M = 0.48
NUDGE_M = 0.12
LANE_STANDOFF_M = 0.46
BACKOFF_M = 0.090


# ---------------------------------------------------------------------------
def unit(v, fallback=None):
    v = np.asarray(v, float).reshape(3)
    n = float(np.linalg.norm(v))
    if not np.isfinite(n) or n < 1e-9:
        return None if fallback is None else np.asarray(fallback, float).reshape(3)
    return v / n


def horiz(v):
    v = np.asarray(v, float).reshape(3).copy()
    v[2] = 0.0
    return unit(v)


def perp(v):
    return np.array([-float(v[1]), float(v[0]), 0.0])


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def quat_from_R(R):
    """Rotation matrix -> unit quaternion in XYZW order."""
    m = np.asarray(R, float)
    tr = float(m[0, 0] + m[1, 1] + m[2, 2])
    if tr > 0.0:
        s = 2.0 * math.sqrt(tr + 1.0)
        q = [0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
             (m[1, 0] - m[0, 1]) / s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2])
        q = [(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s,
             (m[0, 2] + m[2, 0]) / s]
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2])
        q = [(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s,
             (m[1, 2] + m[2, 1]) / s]
    else:
        s = 2.0 * math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1])
        q = [(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s,
             (m[1, 2] + m[2, 1]) / s, 0.25 * s]
    out = np.asarray([q[1], q[2], q[3], q[0]], float)      # (x, y, z, w)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def to_wxyz(q_xyzw):
    q = np.asarray(q_xyzw, float).reshape(4)
    return np.array([q[3], q[0], q[1], q[2]])


def point_at(frame, proj, tang, z):
    """World point from the door-frame projections (xy only) plus a height."""
    p = frame["n"] * float(proj) + frame["t"] * float(tang)
    p[2] = float(z)
    return p


def plane_frame(pts, toward, min_pts=20):
    """Lateral axis / outward normal of a mostly planar horizontal cloud face."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < min_pts:
        return None
    C = np.cov(P[:, :2].T)
    if C.shape != (2, 2) or not np.all(np.isfinite(C)):
        return None
    w, V = np.linalg.eigh(C)
    order = np.argsort(w)
    t = horiz(np.array([V[0, order[-1]], V[1, order[-1]], 0.0]))
    if t is None:
        return None
    n = perp(t)
    tw = horiz(toward) if toward is not None else None
    if tw is not None and float(n @ tw) < 0.0:
        n = -n
    return {"t": t, "n": n,
            "linearity": float(w[order[-1]] / max(float(w[order[0]]), 1e-12)),
            "count": int(len(P))}


def dominant_z(pts, bin_m=0.02):
    """Height of the dominant horizontal plane of a cloud (support top)."""
    z = np.asarray(pts, float).reshape(-1, 3)[:, 2]
    z = z[np.isfinite(z)]
    if len(z) < 20:
        return None if len(z) == 0 else float(np.median(z))
    lo, hi = float(np.min(z)), float(np.max(z))
    if hi - lo < bin_m:
        return float(np.median(z))
    nb = max(1, int(math.ceil((hi - lo) / bin_m)))
    hist, edges = np.histogram(z, bins=nb, range=(lo, hi + 1e-6))
    i = int(np.argmax(hist))
    sel = z[(z >= edges[i]) & (z <= edges[i + 1])]
    return float(np.median(sel)) if len(sel) else float(np.median(z))


def band_face(pts, frame, face_proj):
    """Front face, tangential centre and height of a thin band in ONE frame."""
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) < 4:
        return None
    n, t = frame["n"], frame["t"]
    proj = P[:, :2] @ n[:2]
    tang = P[:, :2] @ t[:2]
    top = proj >= float(np.percentile(proj, 90)) - 0.010
    h_tang = float(np.median(tang[top])) if int(np.sum(top)) >= 6 else float(np.median(tang))
    near = np.abs(tang - h_tang) <= 0.05
    if int(np.sum(near)) < 8:
        near = np.ones(len(P), dtype=bool)
    h_proj = float(np.percentile(proj[near], 90))
    band = near & (proj >= h_proj - 0.008)
    out = {"proj": h_proj, "tang": float(np.median(tang[band])),
           "z": float(np.median(P[band, 2])), "count": int(len(P))}
    if face_proj is not None and not (-0.045 <= h_proj - float(face_proj) <= 0.075):
        out["reject"] = "protrusion %+0.3f m from the parent face" % (h_proj - float(face_proj))
    return out


def qmul(a, b):
    """Hamilton product of two XYZW quaternions."""
    ax, ay, az, aw = (float(v) for v in np.asarray(a, float).reshape(4))
    bx, by, bz, bw = (float(v) for v in np.asarray(b, float).reshape(4))
    out = np.array([aw * bx + ax * bw + ay * bz - az * by,
                    aw * by - ax * bz + ay * bw + az * bx,
                    aw * bz + ax * by - ay * bx + az * bw,
                    aw * bw - ax * bx - ay * by - az * bz], float)
    n = float(np.linalg.norm(out))
    return out / n if n > 1e-9 else np.array([0.0, 0.0, 0.0, 1.0])


def rot_z(q_xyzw, ang):
    """Rotate an XYZW quaternion by `ang` about the WORLD z axis."""
    q = np.asarray(q_xyzw, float).reshape(4)
    half = 0.5 * float(ang)
    return qmul(np.array([0.0, 0.0, math.sin(half), math.cos(half)]), q)


def pinch_quat(frame):
    """Approach into the door face, close horizontally, binormal up."""
    x = -frame["n"]
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    return quat_from_R(np.column_stack([x, y, z]))


def axis_quat(frame, axis):
    """Approach into the door face, close ACROSS the measured bar axis.

    A parallel pinch only holds a bar it straddles, so the closing direction
    must be perpendicular to that bar's own axis.  Returns None when the bar
    points at the robot (no perpendicular closing direction exists).
    """
    a = unit(axis)
    if a is None:
        return None
    x = -np.asarray(frame["n"], float)
    if abs(float(a @ x)) > 0.90:
        return None
    y = np.cross(a, x)
    y = unit(y)
    if y is None:
        return None
    z = unit(np.cross(x, y))
    if z is None:
        return None
    y2 = unit(np.cross(z, x))
    if y2 is None:
        return None
    return quat_from_R(np.column_stack([x, y2, z]))


def edge_quat(frame, sign):
    """Approach along +/-t, close across the door thickness, binormal up."""
    x = sign * frame["t"]
    y = sign * frame["n"]
    z = np.cross(x, y)
    if float(z[2]) < 0.0:
        y = -y
        z = np.cross(x, y)
    return quat_from_R(np.column_stack([x, y, z]))


def flatten_pts(pts, cap):
    """Finite Nx3 -> plain nested lists (JSON input for an explicit tool)."""
    if pts is None:
        return None
    P = np.asarray(pts, float).reshape(-1, 3)
    P = P[np.all(np.isfinite(P), axis=1)]
    if len(P) == 0:
        return None
    if cap is not None and len(P) > int(cap):
        idx = np.linspace(0, len(P) - 1, int(cap)).astype(int)
        P = P[np.unique(idx)]
    return [[float(x) for x in row] for row in P]


def flatten_vec(v):
    if v is None:
        return None
    try:
        a = np.asarray(v, float).reshape(-1)
    except Exception:
        return None
    if a.shape != (3,) or not np.all(np.isfinite(a)):
        return None
    return [float(x) for x in a]


def as_num(value):
    """A finite float, or None.  A measured 0.0 stays 0.0."""
    try:
        f = float(value)
    except Exception:
        return None
    return f if math.isfinite(f) else None


def as_vec(value, n):
    """`n` finite floats, or None; never a fabricated component."""
    try:
        a = np.asarray(value, float).reshape(-1)
    except Exception:
        return None
    if a.shape != (int(n),) or not np.all(np.isfinite(a)):
        return None
    return a


class Policy(object):
    """One episode of pulling the bedside-table door open."""

    def __init__(self, public, tools, cfg):
        self.public = public
        self.tools = tools
        self.cfg = dict(cfg)
        self.t0 = time.time()
        self.halt = False
        self.base = None
        self.yaw = None
        self.scene = {"support": None, "body": None, "door": None, "handle": None}
        self.door_ref_points = None
        self.handle_cloud = None
        self.handle_fresh = False
        self.handle_meas = None
        self.aim_mem = None
        self.orig_t = None
        self.orig_n = None
        self.mem_guard = False
        self.seat_deadline = None
        self.grips = []
        self.ret_prev = None
        self.calls = 0
        self.door_pair = None
        self.result = {"program": self.cfg.get("name")}
        # commanded/measured seat legs of the CURRENT seat command, for
        # trial_w05_p02; the TCP quaternion of the latest get_current_eef_pose
        # and whether solve_ik returned an explicit target for the last leg.
        self.seat_legs = []
        self._tcp_quat = None
        self._last_ik_ok = None
        self.bar_meas = None
        self.seat_verdict = None

    # -- bookkeeping ---------------------------------------------------------
    def elapsed(self):
        return time.time() - self.t0

    def log(self, msg):
        print("[%6.1f s] %s" % (self.elapsed(), msg))

    def api(self, name):
        """Resolve one public business method; None when it is not exposed.

        The business API is reached through the ``public`` argument.  The
        executed module namespace is consulted first because the proven
        single-stage policy called the same methods as module globals; the
        ``public`` attribute (and a mapping form of it) is the documented path
        and is used when no global was injected.
        """
        fn = globals().get(name)
        if callable(fn):
            return fn
        pub = self.public
        if pub is None:
            return None
        fn = getattr(pub, name, None)
        if callable(fn):
            return fn
        try:
            fn = pub[name]
        except Exception:
            return None
        return fn if callable(fn) else None

    def call(self, label, name, *args, **kwargs):
        """Invoke one public business tool; a tool error becomes evidence."""
        self.calls = int(getattr(self, "calls", 0)) + 1
        if self.halt:
            self.log("%s skipped: episode already terminated" % label)
            return None
        fn = self.api(name)
        if fn is None:
            self.log("%s: public tool %r is not exposed" % (label, name))
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            text = repr(exc)
            if "ToolContextExpired" in text or "disabled after termination" in text:
                self.halt = True
                self.log("%s: episode already terminated (%s)" % (label, text))
            else:
                self.log("%s raised %s" % (label, text))
            return None

    def save(self, name):
        self.call("save:" + name, "save_current_observation", name)

    def latest_observation(self):
        try:
            return self.tools.latest_observation()
        except Exception as exc:
            self.log("latest_observation unavailable: %r" % (exc,))
            return None

    def maybe_effect(self):
        """Effect interval around one generated-tool decision and its actions."""
        return _Effect(self)

    def gen_call(self, scope, alias, version, ins):
        """Invoke one declared generated tool inside `scope`; None on refusal.

        The declared alias is used first.  A registry that responds that the
        version is undeclared is answered once with the frozen version itself,
        which is the same declared tool, so the decision is never silently lost
        to a naming difference; every other error (schema rejection, tool
        exception) is reported and consumed as an unavailable measurement.
        """
        try:
            return scope.call(alias, inputs=ins)
        except Exception as exc:
            text = repr(exc)
            if "undeclared" in text and "version" in text:
                try:
                    self.log("%s: alias not registered (%s) - retrying the "
                             "frozen version" % (alias, text))
                    return scope.call(version, inputs=ins)
                except Exception as exc2:
                    text = repr(exc2)
            self.log("%s: generated tool refused (%s)" % (alias, text))
            return None

    # -- robot state ---------------------------------------------------------
    def fresh_base(self):
        out = self.call("base", "get_robot_position")
        if out is not None:
            try:
                self.base = np.asarray(out[0], float).reshape(3)
                self.yaw = float(out[2])
            except Exception as exc:
                self.log("base pose unreadable: %r" % (exc,))
        j = self.call("joints", "get_current_joint_positions")
        if j is not None:
            try:
                a = np.asarray(j, float).reshape(-1)
                self.log("base=%s yaw=%+0.2f joint4=%.3f fingers=[%.4f, %.4f]" %
                         (np.round(self.base, 3).tolist() if self.base is not None else "n/a",
                          self.yaw if self.yaw is not None else 0.0, float(a[3]),
                          float(a[16]), float(a[17])))
            except Exception:
                pass
        return self.base, self.yaw

    def tcp_now(self):
        """Measured TCP position (world m); the paired XYZW pose is kept too.

        The quaternion of the SAME return is remembered so a leg can be handed
        its measured-after pose from one read; the reader is never turned into
        an achieved pose of anything else.
        """
        out = self.call("tcp", "get_current_eef_pose", ARM)
        self._tcp_quat = self.pose_quat_xyzw(out)
        if out is None:
            return None
        try:
            return np.asarray(out[0], float).reshape(3)
        except Exception:
            return None

    @staticmethod
    def pose_quat_xyzw(out):
        """The pose quaternion of one get_current_eef_pose return (XYZW)."""
        try:
            if out is None or len(out) < 2 or out[1] is None:
                return None
            q = np.asarray(out[1], float).reshape(-1)
        except Exception:
            return None
        if q.size != 4 or not np.all(np.isfinite(q)):
            return None
        return q

    @staticmethod
    def solve_target(target):
        """The finite joint target of a solve_ik return, else None.

        A finite 20-vector is a QUERY result (joint targets), not an achieved
        pose; this only decides whether an IK target existed at all.
        """
        if target is None:
            return None
        try:
            q = np.asarray(target, float).reshape(-1)
        except Exception:
            return None
        if q.size < 20 or not np.all(np.isfinite(q)):
            return None
        return q

    def finger_state(self):
        """Left-gripper finger joints (rad); open limit 0.044, closed 0.0."""
        j = self.call("joints", "get_current_joint_positions")
        if j is None:
            return None
        try:
            a = np.asarray(j, float).reshape(-1)
            if a.size < 18:
                return None
            lo, hi = float(a[16]), float(a[17])
            if not (math.isfinite(lo) and math.isfinite(hi)):
                return None
            return (lo, hi)
        except Exception:
            return None

    def step_ok(self, before, after, goal, expected_m=None, tol_m=0.045):
        if after is None:
            return False
        after = np.asarray(after, float).reshape(3)
        if expected_m is None:
            return float(np.linalg.norm(after - np.asarray(goal, float).reshape(3))) <= tol_m
        if before is None:
            return False
        advanced = float(np.linalg.norm(after - np.asarray(before, float).reshape(3)))
        return advanced >= max(0.008, 0.45 * float(expected_m))

    def tcp_move(self, goal, quat_xyzw, label, expected_m=None, tol_m=0.045,
                 max_steps=30, settle_steps=6):
        """Joint-space execution of the solve_ik target first, move_hand second."""
        goal = np.asarray(goal, float).reshape(3)
        quat_xyzw = np.asarray(quat_xyzw, float).reshape(4)
        before = self.tcp_now()
        target = self.call(label + "-ik", "solve_ik", goal, to_wxyz(quat_xyzw),
                          arm=ARM, include_lift=True)
        # Reported to trial_w05_p02 as "an IK target existed" (True) or "the
        # solver returned no target" (False); nothing is inferred from a
        # shortfall, and an interrupted call reports unknown (None).
        self._last_ik_ok = (True if self.solve_target(target) is not None
                            else (None if self.halt else False))
        ok = False
        how = "none"
        if target is not None:
            self.call(label + "-joint", "move_to_joint_positions", target,
                      max_steps=max_steps, settle_steps=settle_steps)
            ok = self.step_ok(before, self.tcp_now(), goal, expected_m, tol_m)
            how = "joint"
        if not ok:
            self.call(label + "-cart", "move_hand", (goal, quat_xyzw),
                      arm=ARM, allow_lift=True)
            ok = self.step_ok(before, self.tcp_now(), goal, expected_m, tol_m)
            how = "cart"
        after = self.tcp_now()
        adv = None if (before is None or after is None) else float(np.linalg.norm(after - before))
        self.log("%s: ok=%s via %s advanced=%s" %
                 (label, ok, how, "n/a" if adv is None else "%.3f m" % adv))
        return ok, how

    def servo(self, goal, quat_xyzw, label, tol_m=0.010, legs=4,
              max_steps=45, settle_steps=4):
        """Command an absolute Cartesian goal until it is MEASURED there.

        Every leg re-solves IK from the configuration the arm actually reached,
        so a long contact swing that a fixed step budget truncated only has to
        cover the remainder.  The residual is measured, never inferred from the
        motion acknowledgement.
        """
        goal = np.asarray(goal, float).reshape(3)
        cur = None
        for leg in range(max(1, int(legs))):
            self.tcp_move(goal, quat_xyzw, "%s.%d" % (label, leg + 1),
                          expected_m=None, tol_m=max(float(tol_m), 0.020),
                          max_steps=max_steps, settle_steps=settle_steps)
            cur = self.tcp_now()
            if cur is None:
                self.log("%s: TCP unreadable after leg %d" % (label, leg + 1))
                return False, None
            resid = float(np.linalg.norm(np.asarray(cur, float) - goal))
            self.log("%s: residual %.3f m after leg %d" % (label, resid, leg + 1))
            self.note_leg(goal, quat_xyzw, cur)
            if resid <= float(tol_m):
                return True, np.asarray(cur, float)
            if self.halt:
                break
            if self.seat_deadline is not None and self.elapsed() > self.seat_deadline:
                self.log("%s: seat budget spent while correcting" % label)
                break
        return False, None if cur is None else np.asarray(cur, float)

    def note_leg(self, goal, quat_xyzw, cur):
        """Record ONE commanded/measured leg of the current seat command.

        Exactly the public fields trial_w05_p02 declares: the commanded world
        goal (m + XY VW), the pose measured after it, the finger joints 16/17
        in radians (joint coordinates, never a pad gap in metres), whether
        solve_ik returned a target, and the gripper command in force.  The
        capture time is not published by the API and stays null.
        """
        try:
            g = [float(v) for v in np.asarray(goal, float).reshape(3)]
            qc = [float(v) for v in np.asarray(quat_xyzw, float).reshape(4)]
        except Exception:
            return
        if not (np.all(np.isfinite(g)) and np.all(np.isfinite(qc))):
            return
        fingers = self.finger_state()
        pos = (None if cur is None
               else [float(v) for v in np.asarray(cur, float).reshape(3)])
        quat = self._tcp_quat
        leg = {"commanded_position_m": g,
               "commanded_quaternion_xyzw": qc,
               "gripper_command": "open",
               "measured_after_position_m": pos,
               "measured_after_quaternion_xyzw": (None if quat is None
                                                 else [float(v) for v in quat]),
               "finger_joint_angles_rad": (None if fingers is None
                                           else [float(fingers[0]),
                                                 float(fingers[1])]),
               "ik_target_available": self._last_ik_ok,
               "timestamp_s": None}
        self.seat_legs.append(leg)
        if len(self.seat_legs) > 6:
            self.seat_legs = self.seat_legs[-6:]
        self.log("leg %d recorded: commanded %s, measured %s, ik=%s"
                 % (len(self.seat_legs), np.round(g, 3).tolist(),
                    "n/a" if pos is None else np.round(pos, 3).tolist(),
                    self._last_ik_ok))

    def seat_shortfall(self, scope, tag):
        """Ask trial_w05_p02 to classify the seat legs actually measured."""
        if scope is None or not self.seat_legs:
            return None
        legs = [dict(leg) for leg in self.seat_legs[-2:]]
        ins = {"legs": legs,
               "position_tolerance_m": SEAT_POS_TOL_M,
               "orientation_tolerance_rad": SEAT_ORI_TOL_RAD,
               "arm": ARM}
        out = self.gen_call(scope, SHORT_ALIAS, SHORT_VERSION, ins)
        if not isinstance(out, dict):
            self.log("%s: no motion-shortfall verdict (%d legs) - the servo's "
                     "own residual stays the only evidence" % (tag, len(legs)))
            return None
        cls = out.get("classification")
        if cls not in ("reached", "tracking_shortfall", "contact_blocked",
                       "pose_infeasible", "unknown"):
            self.log("%s: shortfall classification %r is outside the published "
                     "vocabulary - not used" % (tag, cls))
            return None
        # A measured 0.0 stays a number, an unavailable quantity stays None:
        # as_num/as_vec never turn one into the other.
        return {"cls": cls,
                "reason": out.get("classification_reason"),
                "action": out.get("recommended_action"),
                "resid": as_num(out.get("last_position_residual_m")),
                "ori": as_num(out.get("last_orientation_residual_rad")),
                "base": as_vec(out.get("suggested_base_translation_m"), 3),
                "corrected": as_vec(out.get("corrected_goal_position_m"), 3),
                "corrected_quat": as_vec(
                    out.get("corrected_goal_quaternion_xyzw"), 4),
                "predicted": as_num(out.get("predicted_position_residual_m")),
                "legs": out.get("legs_measured"),
                "sent": len(legs)}

    def seat_time_left(self, margin):
        """True when the seat budget still has room for one correction."""
        if self.seat_deadline is None:
            return True
        return self.elapsed() < float(self.seat_deadline) - float(margin)

    def seat_gate(self, scope, tag, plan, goal, quat, ok):
        """Spend the close only when the MEASURED seat legs justify it.

        Returns (allowed, classification, goal, quat); `goal`/`quat` may be the
        corrected goal this method actually re-commanded.  A correction is
        bounded: one base translation, then one corrected goal, each followed
        by a fresh measurement instead of an assumption that the motion worked.
        """
        if not FEATURE_SEAT_SHORTFALL:
            return True, ("reached" if ok else "unchecked"), goal, quat
        cur_goal = np.asarray(goal, float).reshape(3)
        cur_quat = quat
        base_left = 1
        goal_left = 1
        for _round in range(3):
            verdict = self.seat_shortfall(scope, tag)
            if verdict is None:
                # no verdict: the servo's own measured residual is the only
                # evidence there is, so it decides (as before)
                return bool(ok), "unchecked", cur_goal, cur_quat
            cls = verdict["cls"]
            resid = verdict["resid"]
            self.seat_verdict = verdict
            self.result.setdefault("seat_shortfall", []).append(
                {"tag": tag, "cls": cls, "reason": verdict["reason"],
                 "action": verdict["action"],
                 "resid": None if resid is None else round(resid, 4),
                 "ori": None if verdict["ori"] is None
                 else round(verdict["ori"], 4),
                 "base": None if verdict["base"] is None
                 else np.round(verdict["base"], 3).tolist(),
                 "legs": verdict["legs"], "servo_ok": bool(ok)})
            self.log("%s: shortfall %s/%s action=%s residual=%s orientation=%s"
                     % (tag, cls, verdict["reason"], verdict["action"],
                        "n/a" if resid is None else "%.4f m" % resid,
                        "n/a" if verdict["ori"] is None
                        else "%.3f rad" % verdict["ori"]))
            # A residual is only evidence about THIS seat when every leg that
            # was commanded also carries a measured pose; when the tool reports
            # an explicit shorter count, the tolerance below describes an
            # earlier leg and the servo's own measurement decides instead.
            n_sent = verdict["sent"]
            n_meas = verdict["legs"]
            try:
                measured_all = (True if (n_sent is None or n_meas is None)
                                else int(n_meas) == int(n_sent))
            except Exception:
                measured_all = True
            if not measured_all:
                self.log("%s: only %s of %d commanded legs carry a measured "
                         "pose - a residual from an earlier leg is not this "
                         "seat's evidence" % (tag, n_meas, n_sent))
            if cls == "reached":
                return True, cls, cur_goal, cur_quat
            if cls in ("contact_blocked", "pose_infeasible"):
                ori = verdict["ori"]
                if ((measured_all or ok) and resid is not None
                        and resid <= SEAT_POS_TOL_M
                        and (ori is None or ori <= SEAT_ORI_TOL_RAD)):
                    # measured AT the goal in position (and in orientation when
                    # one was measured): the close rests on that measurement,
                    # it is not blind.  An unmeasured orientation is reported as
                    # unknown here rather than silently treated as zero, but a
                    # pose measured inside the seat tolerance is still a seat.
                    if ori is None:
                        self.log("%s: %s but the pinch is measured %.4f m from "
                                 "the seat goal and no orientation was measured - "
                                 "closing on the measured position, orientation "
                                 "unknown" % (tag, cls, resid))
                    return True, cls, cur_goal, cur_quat
                self.log("%s: %s - the attempt is not spent on a blind close"
                         % (tag, cls))
                return False, cls, cur_goal, cur_quat
            if resid is None:
                # no leg carried a measured pose: nothing attests the seat
                return bool(ok), "unmeasured", cur_goal, cur_quat
            if resid <= SEAT_POS_TOL_M:
                # the pinch is measured inside the seat tolerance; a dominant
                # orientation residual is reported, and the tool only
                # translates the base in x/y, so it is not "corrected" here
                if measured_all or ok:
                    return True, cls, cur_goal, cur_quat
                return bool(ok), "unmeasured_seat", cur_goal, cur_quat
            # a measured position shortfall beyond the consumer's tolerance
            recovered = False
            action = verdict["action"]
            if action == "move_base" and base_left > 0 and verdict["base"] is not None:
                base_left = 0
                bx, by = float(verdict["base"][0]), float(verdict["base"][1])
                dist = math.hypot(bx, by)
                if 0.004 < dist <= BASE_FIX_MAX_M and self.seat_time_left(14.0):
                    moved = self.base_step(np.array([bx, by, 0.0]), dist,
                                           tag + "-basefix")
                    if abs(moved) > 0.002:
                        self.log("%s: base moved %.3f m to take out the measured "
                                 "shortfall - re-commanding the same seat goal"
                                 % (tag, moved))
                        self.seat_legs = []
                        self.servo(cur_goal, cur_quat, tag + "-baseseat",
                                   tol_m=float(self.cfg.get("seat_tol", 0.015)),
                                   legs=int(self.cfg.get("seat_legs", 2)),
                                   max_steps=int(self.cfg.get("seat_steps", 45)))
                        recovered = True
                    else:
                        self.log("%s: the base did not move; not crediting the "
                                 "commanded translation" % tag)
                elif dist > BASE_FIX_MAX_M:
                    self.log("%s: implied base translation %.3f m is too large "
                             "for a reach problem - keeping the seat" % (tag, dist))
            if not recovered and action == "retry_corrected_goal" and goal_left > 0 \
                    and verdict["corrected"] is not None and self.seat_time_left(14.0):
                goal_left = 0
                cur_goal = np.asarray(verdict["corrected"], float).reshape(3)
                if verdict["corrected_quat"] is not None:
                    cur_quat = np.asarray(verdict["corrected_quat"], float).reshape(4)
                self.log("%s: re-commanding the corrected seat %s (predicted "
                         "residual %s m)"
                         % (tag, np.round(cur_goal, 3).tolist(),
                            "n/a" if verdict["predicted"] is None
                            else "%.4f" % verdict["predicted"]))
                self.seat_legs = []
                self.servo(cur_goal, cur_quat, tag + "-corrseat",
                           tol_m=float(self.cfg.get("seat_tol", 0.015)),
                           legs=int(self.cfg.get("seat_legs", 2)),
                           max_steps=int(self.cfg.get("seat_steps", 45)))
                recovered = True
            if recovered:
                continue
            return False, cls, cur_goal, cur_quat
        return False, "shortfall", cur_goal, cur_quat

    def ik_ok(self, pos, quat_xyzw):
        tgt = self.call("ik-probe", "solve_ik", np.asarray(pos, float).reshape(3),
                        to_wxyz(quat_xyzw), arm=ARM, include_lift=True)
        if tgt is None:
            return False
        try:
            q = np.asarray(tgt, float).reshape(-1)
            if q.size < 20 or not np.all(np.isfinite(q)):
                return False
            return 0.0 <= float(q[3]) <= 0.46
        except Exception:
            return False

    # -- perception ----------------------------------------------------------
    def as_cloud(self, out):
        if out is None:
            return None
        try:
            if len(out) < 5 or out[0] is None:
                return None
            pts = out[3]
        except Exception:
            return None
        if pts is None:
            return None
        try:
            P = np.asarray(pts, float).reshape(-1, 3)
        except Exception:
            return None
        P = P[np.all(np.isfinite(P), axis=1)]
        if len(P) < 4:
            return None
        try:
            pos = np.asarray(out[0], float).reshape(3)
        except Exception:
            pos = np.median(P, axis=0)
        ext = None
        try:
            if out[2] is not None:
                ext = np.asarray(out[2], float).reshape(-1)
        except Exception:
            ext = None
        return {"points": P, "centre": np.median(P, axis=0), "pos": pos,
                "extent": ext, "prompt": None}

    def pose_of(self, prompt, min_score=None):
        kw = {} if min_score is None else {"min_score": float(min_score)}
        cloud = self.as_cloud(self.call("pose:%r" % prompt, "get_object_pose", prompt, **kw))
        if cloud is not None:
            cloud["prompt"] = prompt
            cloud["score_floor"] = min_score
        return cloud

    def near_gate(self, ref, max_xy, z_band, min_points, max_span, label):
        """Reject skies, planes, slivers, the robot's own body and far furniture."""
        def gate(cloud):
            pts = np.asarray(cloud["points"], float).reshape(-1, 3)
            c = cloud["centre"]
            if len(pts) < min_points:
                return "only %d points" % len(pts)
            span = float(np.max(np.ptp(pts, axis=0)))
            if span > max_span:
                return "span %.2f m" % span
            if z_band is not None and not (z_band[0] <= float(c[2]) <= z_band[1]):
                return "height %.2f m" % c[2]
            if self.base is not None:
                db = float(np.linalg.norm(c[:2] - self.base[:2]))
                if not (MIN_BASE_DIST_M <= db <= MAX_BASE_DIST_M):
                    return "%.2f m from base" % db
            if ref is not None and max_xy > 0.0:
                d = float(np.linalg.norm(c[:2] - ref["centre"][:2]))
                if d > max_xy:
                    return "%.2f m from %s" % (d, label)
            return None
        return gate

    def segment(self, prompts, label, gate, min_score=None):
        # Any new segmentation reads a NEW point cloud, so a handle measurement
        # taken before it no longer belongs to "this view".
        self.handle_fresh = False
        for prompt, score in prompts:
            floor = min_score if min_score is not None else score
            cloud = self.pose_of(prompt, min_score=floor)
            if cloud is None:
                self.log("%s: no confident detection for %r" % (label, prompt))
                continue
            reason = None if gate is None else gate(cloud)
            if reason:
                self.log("%s: rejected %r (%s)" % (label, prompt, reason))
                continue
            self.log("%s: accepted %r, %d pts, centre %s" %
                     (label, prompt, len(cloud["points"]),
                      np.round(cloud["centre"], 3).tolist()))
            return cloud
        return None

    @staticmethod
    def best_mask(results):
        """Highest-score boolean mask from a SAM3 result list (best effort)."""
        best, best_score = None, -1.0
        if not isinstance(results, (list, tuple)):
            return None
        for item in results:
            if not isinstance(item, dict):
                continue
            try:
                score = float(item.get("score", item.get("confidence", 0.0)) or 0.0)
            except Exception:
                score = 0.0
            raw = item.get("mask", item.get("segmentation", item.get("bool_mask")))
            if raw is None:
                continue
            mask = np.asarray(raw)
            if mask.ndim == 3:
                mask = mask[..., 0] if mask.shape[-1] <= 4 else mask[0]
            mask = mask > 0.5 if mask.dtype != bool else mask
            if score > best_score:
                best, best_score = mask, score
        return best

    def handle_via_point(self, label="handle"):
        """Molmo point -> SAM3 point mask -> the same depth projection path."""
        obs = self.call("obs", "get_env_observation")
        if obs is None:
            return None
        try:
            rgb = np.asarray(obs[0])
        except Exception:
            return None
        for text in ("door handle", "handle", "cabinet handle"):
            hits = self.call("molmo", "point_prompt_molmo", rgb, text)
            xy = None
            if isinstance(hits, dict):
                for _key, val in hits.items():
                    try:
                        if val is not None and val[0] is not None and val[1] is not None:
                            xy = (float(val[0]), float(val[1]))
                            break
                    except Exception:
                        continue
            if xy is None:
                self.log("%s: molmo gave no point for %r" % (label, text))
                continue
            masks = self.call("ptseg", "segment_sam3_point_prompt", rgb, xy)
            mask = self.best_mask(masks)
            if mask is None:
                self.log("%s: no usable point-prompt mask for %r" % (label, text))
                continue
            if FEATURE_LATE_DOOR_REF:
                self.late_door_ref(label + ":door-late")
            cloud = self.as_cloud(self.call("pose:mask", "get_object_pose",
                                            "door handle", mask=mask))
            if cloud is None:
                self.log("%s: mask projection gave no cloud" % label)
                continue
            cloud["prompt"] = "molmo:%s" % text
            self.log("%s: molmo mask cloud at %s (%d pts)" %
                     (label, np.round(cloud["centre"], 3).tolist(), len(cloud["points"])))
            return cloud
        return None

    def late_door_ref(self, tag):
        """Re-read the door face just before the bar cloud completes.

        The measured standoff needs a door return that is fresh for THIS bar
        cloud.  Reading the face before the whole acquisition chain leaves
        several perception calls between the two reads (a proxy the measurement
        tool judges stale), although none of them moves the arm or the door.
        Reading it as the last call before the bar cloud completes makes the
        pair one call apart - a true call count, no attested capture time -
        and a failed re-read simply keeps the earlier face, whose own staleness
        verdict then stands.
        """
        got = self.door_view(tag)
        if got is None:
            self.log("%s: no door face this late in the acquisition - the "
                     "earlier one is kept" % tag)
            return None
        self.door_pair = {"points": np.asarray(got["points"], float),
                          "call": int(getattr(self, "calls", 0))}
        self.log("%s: door face re-read at public call %d (%d pts), one call "
                 "before the bar cloud completes"
                 % (tag, self.door_pair["call"], len(got["points"])))
        return got

    def handle_gate(self):
        ref = self.scene.get("door")
        if ref is None:
            ref = self.scene.get("body")
        z_band = None
        if ref is not None:
            try:
                P = np.asarray(ref["points"], float)
                z_band = (float(np.percentile(P[:, 2], 5)) - 0.20,
                          float(np.percentile(P[:, 2], 95)) + 0.20)
            except Exception:
                z_band = None
        if z_band is None:
            z_band = (BODY_Z_BAND[0], BODY_Z_BAND[1])
        return self.near_gate(ref, 0.48, z_band, MIN_HANDLE_POINTS,
                              MAX_HANDLE_SPAN_M, "body")

    def observe_scene(self, tag, want_handle=False):
        """Fresh gated localization of support, body, door and (optionally) handle."""
        out = {"support": None, "body": None, "door": None, "handle": None}
        out["support"] = self.segment(SUPPORT_PROMPTS, tag + ":support",
                                      self.near_gate(None, 0.0, SUPPORT_Z_BAND,
                                                     MIN_SUPPORT_POINTS, 3.0, "support"))
        support = out["support"] if out["support"] is not None else self.scene["support"]
        sup_top = dominant_z(support["points"]) if support is not None else None
        if sup_top is not None:
            self.log("%s: support dominant plane z=%.3f" % (tag, sup_top))
        body_band = BODY_Z_BAND
        if sup_top is not None:
            body_band = (max(BODY_Z_BAND[0], sup_top - 0.02), BODY_Z_BAND[1])
        out["body"] = self.segment(BODY_PROMPTS, tag + ":body",
                                   self.near_gate(support, 1.50, body_band,
                                                  MIN_BODY_POINTS, MAX_BODY_SPAN_M,
                                                  "support"))
        if out["body"] is not None and sup_top is not None:
            try:
                zlo = float(np.percentile(out["body"]["points"][:, 2], 10))
                if not (-0.06 <= zlo - sup_top <= 0.16):
                    self.log("%s: body rejected, its low edge (%.3f) does not sit "
                             "on the support plane (%.3f)" % (tag, zlo, sup_top))
                    out["body"] = None
            except Exception:
                pass
        body = out["body"] if out["body"] is not None else self.scene["body"]
        ref = body
        if ref is not None:
            try:
                P = np.asarray(ref["points"], float)
                z_band = (float(np.percentile(P[:, 2], 5)) - 0.05,
                          float(np.percentile(P[:, 2], 95)) + 0.05)
            except Exception:
                z_band = (0.25, 1.40)
        else:
            z_band = (0.25, 1.40)
        out["door"] = self.segment(DOOR_PROMPTS, tag + ":door",
                                   self.near_gate(ref, 0.45, z_band,
                                                  MIN_DOOR_POINTS, MAX_DOOR_SPAN_M,
                                                  "body"))
        if out["door"] is None:
            out["door"] = self.segment(DOOR_PROMPTS, tag + ":door-relaxed",
                                       self.near_gate(ref, 0.45, z_band,
                                                      MIN_DOOR_POINTS,
                                                      MAX_DOOR_SPAN_M, "body"),
                                       min_score=0.05)
        if want_handle:
            out["handle"] = self.door_then_handle(tag + ":handle")
        return out

    def acquire_handle(self, tag):
        """Fresh handle cloud, molmo point chain first (the only recorded win)."""
        gate = self.handle_gate()
        cloud = None
        got = self.handle_via_point(tag + "-molmo")
        if got is not None:
            reason = None if gate is None else gate(got)
            if reason:
                self.log("%s: molmo handle cloud rejected (%s)" % (tag, reason))
            else:
                cloud = got
        if cloud is None:
            cloud = self.segment(HANDLE_PROMPTS, tag + "-text", gate)
        if cloud is None:
            cloud = self.segment(HANDLE_PROMPTS, tag + "-relaxed", gate, min_score=0.05)
        if cloud is not None:
            self.handle_cloud = cloud
            self.scene["handle"] = cloud
            self.handle_fresh = True
        else:
            # Keep the earlier cloud for PLANNING (the door has usually not
            # moved yet), but remember that it came from a different view so no
            # measurement tool is ever fed points that are not from this view.
            self.log("%s: no handle cloud in this view (%s estimate kept)" %
                     (tag, "earlier" if self.handle_cloud is not None else "no"))
            self.handle_fresh = False
        return cloud

    def merge(self, old, new):
        out = dict(old or {})
        for key, val in (new or {}).items():
            if val is not None:
                out[key] = val
        return out

    def door_view(self, tag):
        """One fresh gated door-panel cloud: the face the bar stands off."""
        body = self.scene.get("body")
        if body is not None:
            try:
                P = np.asarray(body["points"], float)
                z_band = (float(np.percentile(P[:, 2], 5)) - 0.05,
                          float(np.percentile(P[:, 2], 95)) + 0.05)
            except Exception:
                z_band = (0.25, 1.40)
        else:
            z_band = (0.25, 1.40)
        gate = self.near_gate(body, 0.45, z_band, MIN_DOOR_POINTS,
                              MAX_DOOR_SPAN_M, "body")
        got = self.segment(DOOR_PROMPTS[:2], tag, gate)
        if got is None:
            got = self.segment(DOOR_PROMPTS[:2], tag + "-relaxed", gate,
                               min_score=0.05)
        return got

    def door_then_handle(self, tag):
        """Door face FIRST, then the bar cloud, as one ordered pair.

        The measurement tool decides whether a door return is fresh enough for
        the bar that stands off it, and it needs the door to be STRICTLY
        earlier than the handle plus the real number of public calls between
        the two reads.  Reading the panel first and remembering the call index
        at that moment is the only way to hand it a true gap; the public API
        publishes no capture timestamp, so no time is attested.
        """
        door = self.door_view(tag + ":door")
        door_call = int(getattr(self, "calls", 0))
        if door is not None:
            self.door_pair = {"points": np.asarray(door["points"], float),
                              "call": door_call}
            self.log("%s: door face read at public call %d (%d pts)"
                     % (tag, door_call, len(door["points"])))
        else:
            self.door_pair = None
            self.log("%s: no door face in this view - the bar standoff and the "
                     "rear clearance stay unmeasured" % tag)
        got = self.acquire_handle(tag)
        if self.door_pair is not None and self.handle_fresh:
            # The bar cloud comes from the LAST public call of the acquisition,
            # so this index is the handle completion and the difference is the
            # declared number of public calls between the two completions -
            # not the distance to some later consumer call.
            self.door_pair["handle_call"] = int(getattr(self, "calls", 0))
        return got

    # -- generated tool: measured handle affordance --------------------------
    def measure_handle(self, scope, tag):
        """Call trial_w04_p01 and consume its decision; None when unusable.

        The panel is read BEFORE the bar cloud by ``door_then_handle``, so the
        tool receives a strictly earlier door return and the true number of
        public calls between the two reads; it decides itself whether that pair
        is fresh (``door_face.freshness``) instead of the caller attesting a
        capture time the public API does not publish.

        Consumed quantities: the measured bar (centre / axis / radius /
        required pad gap) as before, plus ``protrusion_m`` (how far the bar
        stands proud of that face - the seat depth the pinch needs behind it),
        ``rear_clearance_m`` and ``clearance_verdict`` for the room behind the
        bar.  A rejected decision, an unresolved or stale door face, or a null
        protrusion all keep the frame's own geometric seat depth; a measured
        ``too_tight`` clearance keeps it too, but asks for no further view
        because another look cannot change the measured clearance.
        """
        self.handle_meas = None
        if not self.cfg.get("use_handle_measure") or scope is None:
            return None
        cloud = self.handle_cloud if self.handle_fresh else None
        if cloud is None:
            self.log("%s: no handle cloud from THIS view - keeping the geometric "
                     "estimate instead of measuring an older cloud" % tag)
            return None
        pair = getattr(self, "door_pair", None)
        door_pts = None
        gap = None
        if pair is not None:
            # The declared gap is between the two CLOUD COMPLETIONS, which
            # door_then_handle recorded; falling back to the current index only
            # when that record is missing (an older pair) keeps the number from
            # silently describing this later consumer call instead.
            hcall = pair.get("handle_call")
            if hcall is None:
                hcall = int(getattr(self, "calls", 0))
            gap = int(hcall) - int(pair["call"])
            if gap >= 1 and len(pair["points"]) >= 3:
                door_pts = flatten_pts(pair["points"], 600)
            else:
                self.log("%s: the door return is not strictly earlier than the "
                         "bar cloud (gap %s) - reporting no door reference"
                         % (tag, gap))
                gap = None
        ins = {"handle_points_m": flatten_pts(cloud["points"], 400),
               "door_points_m": door_pts,
               "observed_obb_center_m": flatten_vec(cloud.get("pos")),
               "door_call_gap": gap,
               "door_capture_time_s": None,
               "handle_capture_time_s": None,
               "required_clearance_m": REQUIRED_CLEARANCE_M,
               "point_sigma_m": None,
               "plane_sigma_m": None}
        out = self.gen_call(scope, W04_ALIAS, W04_VERSION, ins)
        if out is None:
            self.log("%s: no handle measurement - geometric handle estimate kept"
                     % tag)
            return None
        if not isinstance(out, dict):
            self.log("%s: trial_w04_p01 returned no mapping" % tag)
            return None
        face = out.get("door_face")
        face = face if isinstance(face, dict) else {}
        reason = out.get("reject_reason")
        verdict = out.get("clearance_verdict")
        self.result.setdefault("handle_measure", []).append(
            {"tag": tag, "tool": W04_ALIAS, "decision": out.get("decision"),
             "reject": reason, "count": out.get("point_count"),
             "radius": out.get("bar_radius_m"),
             "gap": out.get("required_pad_gap_m"),
             "protrusion": out.get("protrusion_m"),
             "rear_clearance": out.get("rear_clearance_m"),
             "verdict": verdict, "face_valid": face.get("valid"),
             "face_reason": face.get("reason"),
             "freshness": face.get("freshness"), "door_call_gap": gap})
        if out.get("decision") != "measure":
            self.log("%s: handle measurement rejected (%s, %s pts) - geometric "
                     "band estimate kept" % (tag, reason, out.get("point_count")))
            return None
        c = flatten_vec(out.get("handle_center_m"))
        r = out.get("bar_radius_m")
        if c is None or r is None:
            self.log("%s: handle measurement incomplete - geometric estimate kept"
                     % tag)
            return None
        try:
            r = float(r)
        except Exception:
            return None
        if not math.isfinite(r) or r <= 0.0 or r > 0.06:
            self.log("%s: measured bar radius %.3f m is not a bar - geometric "
                     "estimate kept" % (tag, r))
            return None
        gap = out.get("required_pad_gap_m")
        try:
            gap = None if gap is None else float(gap)
        except Exception:
            gap = None
        if gap is not None and (not math.isfinite(gap) or gap <= 0.0):
            gap = None
        # The jaws have 0.044 rad of stroke and neither tool can convert that to
        # metres without a public jaw calibration, so the metre gap the bar needs
        # is compared with the largest opening the jaws are known to produce
        # (~2.5 cm of daylight): a bar needing more than 4.5 cm cannot sit
        # between them and snapping the seat onto it would wedge the pads.
        if gap is not None and gap > 0.045:
            self.log("%s: measured bar needs %.3f m of pad gap, more than the "
                     "jaws can open - geometric estimate kept" % (tag, gap))
            return None
        prot = out.get("protrusion_m")
        try:
            prot = None if prot is None else float(prot)
        except Exception:
            prot = None
        if prot is not None and not math.isfinite(prot):
            prot = None
        rear = out.get("rear_clearance_m")
        try:
            rear = None if rear is None else float(rear)
        except Exception:
            rear = None
        want_reobserve = True
        prot_reason = None
        if face.get("valid") is not True:
            prot = None
            prot_reason = "door face unresolved (%s)" % (face.get("reason"),)
            self.log("%s: the door face behind the bar is NOT resolved (%s, "
                     "freshness %s) - the standoff stays unmeasured"
                     % (tag, face.get("reason"), face.get("freshness")))
        elif verdict == "too_tight":
            self.log("%s: measured rear clearance %s m is below the declared "
                     "%.3f m a pad needs behind the bar - keeping the geometric "
                     "seat and not trusting the bar standoff"
                     % (tag, "n/a" if rear is None else "%+.4f" % rear,
                        REQUIRED_CLEARANCE_M))
            prot = None
            prot_reason = "rear clearance too tight"
            want_reobserve = False
        else:
            self.log("%s: measured bar stands %+.4f m proud of the door face, "
                     "rear clearance %s m, verdict %s"
                     % (tag, 0.0 if prot is None else prot,
                        "n/a" if rear is None else "%+.4f" % rear, verdict))
        sigma = None
        sig = flatten_vec(out.get("handle_center_sigma_m"))
        if sig is not None:
            sigma = float(max(abs(v) for v in sig))
        rsig = None
        try:
            rsig = None if out.get("bar_radius_sigma_m") is None \
                else float(out.get("bar_radius_sigma_m"))
        except Exception:
            rsig = None
        axis = flatten_vec(out.get("bar_axis_unit"))
        meas = {"c": np.asarray(c, float), "r": r, "sigma": sigma,
                "r_sigma": rsig,
                "axis": None if axis is None else np.asarray(axis, float),
                "gap": gap, "prot": prot, "rear": rear,
                "verdict": verdict, "face_ok": face.get("valid") is True,
                "want_reobserve": want_reobserve, "prot_reason": prot_reason,
                "aperture_known": out.get("pinch_aperture_rad") is not None}
        meas = self.apply_bar_validator(scope, tag, cloud, meas)
        if meas is None:
            self.log("%s: this view's bar surface is not used as the seat datum "
                     "- the frame's geometric band stays in charge" % tag)
            self.handle_meas = None
            return None
        self.handle_meas = meas
        self.log("%s: measured handle c=%s r=%.3f m gap=%s sigma=%s pts=%s"
                 % (tag, np.round(meas["c"], 3).tolist(), float(meas["r"]),
                    "n/a" if meas["gap"] is None else "%.3f" % float(meas["gap"]),
                    "n/a" if sigma is None else "%.3f" % sigma,
                    out.get("point_count")))
        return meas

    def apply_bar_validator(self, scope, tag, cloud, meas):
        """Let trial_w05_p01 decide whether THIS cloud shows a real bar.

        Returns the measurement the seat may use, or None when the visible
        surface did not establish a bar and the frame's geometric band must
        stay in charge.  A validated bar replaces the door/bar fit as the seat
        datum; a sparse detection (<12 points) is not evidence against the bar,
        so the fit keeps its measurement there; an undeclared point resolution
        leaves both sigmas null instead of claiming a zero uncertainty.
        """
        if meas is None or scope is None or not FEATURE_BAR_VALIDATOR:
            return meas
        rows = flatten_pts(cloud["points"], 400) if cloud is not None else None
        ins = {"handle_points_m": [] if rows is None else rows,
               "point_resolution_m": None,
               "min_bar_radius_m": None,
               "max_bar_radius_m": None,
               "min_arc_coverage_rad": None}
        out = self.gen_call(scope, BAR_ALIAS, BAR_VERSION, ins)
        if not isinstance(out, dict):
            self.log("%s: no bar verdict from %s - the door/bar fit keeps the "
                     "seat datum" % (tag, BAR_ALIAS))
            return meas
        decision = out.get("decision")
        reason = out.get("reject_reason")
        self.bar_meas = out
        self.result.setdefault("bar_measure", []).append(
            {"tag": tag, "decision": decision, "reason": reason,
             "count": out.get("point_count"),
             "radius": out.get("bar_radius_m"),
             "w04_radius": meas.get("r"),
             "arc_rad": out.get("cross_section_arc_rad"),
             "width_m": out.get("cross_section_width_m"),
             "resolution_declared": out.get("resolution_declared")})
        if decision == "measure":
            c = as_vec(out.get("handle_center_m"), 3)
            r = as_num(out.get("bar_radius_m"))
            gap = as_num(out.get("required_pad_gap_m"))
            if c is None or r is None or r <= 0.0:
                self.log("%s: the bar verdict says measure but is incomplete - "
                         "the door/bar fit keeps the seat datum" % tag)
                return meas
            if gap is not None and gap > 0.045:
                self.log("%s: the validated bar needs %.3f m of pad gap, more "
                         "than the jaws can open - geometric estimate kept"
                         % (tag, gap))
                return None
            self.log("%s: bar VALIDATED (r=%.4f m, arc %.2f rad, width %.4f m, "
                     "%s pts, uncertainty %s) - it replaces the door/bar fit "
                     "as the seat datum"
                     % (tag, r, 0.0 if out.get("cross_section_arc_rad") is None
                        else float(out["cross_section_arc_rad"]),
                        0.0 if out.get("cross_section_width_m") is None
                        else float(out["cross_section_width_m"]),
                        out.get("point_count"),
                        "declared" if out.get("resolution_declared")
                        else "undeclared (no sigma claimed)"))
            meas["c"] = np.asarray(c, float)
            meas["r"] = float(r)
            meas["gap"] = gap
            axis = as_vec(out.get("bar_axis_unit"), 3)
            if axis is not None:
                nn = float(np.linalg.norm(axis))
                if nn > 0.5:
                    meas["axis"] = np.asarray(axis, float) / nn
            sig = as_num(out.get("handle_center_sigma_m"))
            meas["sigma"] = None if sig is None else abs(sig)
            rsig = as_num(out.get("bar_radius_sigma_m"))
            meas["r_sigma"] = None if rsig is None else abs(rsig)
            meas["validated"] = True
            return meas
        if reason in BAR_REJECT_NO_BAR:
            self.log("%s: the visible surface did not establish a bar (%s, %s "
                     "pts, width %s m) - the geometric band is kept instead of "
                     "seating on it"
                     % (tag, reason, out.get("point_count"),
                        out.get("cross_section_width_m")))
            return None
        self.log("%s: bar verdict withheld (%s) - a sparse detection is not "
                 "evidence against the bar, so the door/bar fit stands"
                 % (tag, reason))
        return meas

    def apply_measure(self, plan, meas, tag):
        """Re-seat the plan on the measured bar (centre, axis, radius)."""
        if plan is None or meas is None:
            return plan
        fr = plan["frame"]
        n, t = np.asarray(fr["n"], float), np.asarray(fr["t"], float)
        c = np.asarray(meas["c"], float).reshape(3)
        c_proj = float(c[0] * n[0] + c[1] * n[1])
        c_tang = float(c[0] * t[0] + c[1] * t[1])
        z = float(c[2])
        if not (math.isfinite(c_proj) and math.isfinite(c_tang) and math.isfinite(z)):
            return plan
        r = float(meas["r"])
        prot = meas.get("prot")
        base_proj = SEAT_DEEP_M
        try:
            base_proj = float(np.asarray(plan["aim"], float)[:2] @ n[:2])
        except Exception:
            pass
        depth = c_proj - SEAT_DEEP_M
        if self.cfg.get("measured_depth"):
            if prot is None:
                # How far the bar stands off the door face is unmeasured (or the
                # measured room behind it is too tight).  Do not assume a
                # flush-mounted handle: keep the frame's own geometric seat
                # depth.  A fresh view is only worth its calls when the face was
                # actually unresolved; a measured "too tight" cannot change.
                depth = base_proj
                again = bool(meas.get("want_reobserve", True))
                plan["reobserve"] = again
                self.log("%s: measured protrusion is unavailable (%s) - "
                         "geometric seat depth kept%s"
                         % (tag, meas.get("prot_reason") or "door face unresolved",
                            ", re-observing before the pull" if again
                            else " (another view cannot change the measured "
                                 "clearance)"))
            elif float(prot) < 0.006:
                depth = base_proj
                plan["reobserve"] = True
                self.log("%s: measured bar stands only %.3f m proud of the door "
                         "face - no room for a pad behind it, geometric seat "
                         "kept" % (tag, float(prot)))
            else:
                # the visible points sit on the near side of the bar, so the
                # axis is one measured bar radius behind that surface.
                depth = c_proj - min(max(r, 0.004), 0.020)
        aim = point_at(fr, depth, c_tang, z)
        pre = point_at(fr, depth + PREGRASP_M, c_tang, z)
        h0 = point_at(fr, c_proj, c_tang, z)
        if self.mem_guard and self.aim_mem is not None:
            try:
                prev_aim = np.asarray(self.aim_mem["aim"], float)
                jumped = float(np.linalg.norm(aim - prev_aim))
                if jumped > HANDLE_MEM_TOL_M:
                    self.log("%s: measured handle moved %.3f m while the door has "
                             "never been opened - keeping the twice-confirmed "
                             "remembered aim %s" %
                             (tag, jumped, np.round(prev_aim, 3).tolist()))
                    return plan
            except Exception:
                pass
        plan["aim"] = aim
        plan["pre"] = pre
        plan["h0"] = h0
        plan["measured"] = True
        cands = []
        if meas.get("axis") is not None and self.cfg.get("adaptive_axis"):
            q = axis_quat(fr, meas["axis"])
            if q is not None:
                cands.append(q)
        cands.append(pinch_quat(fr))
        plan["quat"] = self.choose_quat(plan, cands, tag)
        self.log("%s: measured seat aim %s (%.3f m behind the measured near "
                 "surface, lateral %.3f, z %.3f, protrusion %s, gap %s)"
                 % (tag, np.round(aim, 3).tolist(), c_proj - depth, c_tang, z,
                    "n/a" if prot is None else "%.3f m" % float(prot),
                    "n/a" if meas.get("gap") is None else "%.3f m" % float(meas["gap"])))
        return plan

    def plan_seat(self, scope, plan, tag):
        """Seat the plan on the measured handle, re-observing if it is incomplete.

        When trial_w01_p01 measures the bar but cannot resolve the door face (a
        null protrusion_m) the plan keeps its geometric seat depth, and a fresh
        public view is taken once before the pinch is set instead of assuming
        the handle is flush with the face.
        """
        if plan is None:
            return plan
        meas = self.measure_handle(scope, tag)
        if meas is not None:
            plan = self.apply_measure(plan, meas, tag)
        if not plan.get("reobserve"):
            return plan
        plan.pop("reobserve", None)
        self.log("%s: measured handle geometry is incomplete - taking a fresh "
                 "view before setting the pinch" % tag)
        self.scene.update(self.merge(self.scene, self.observe_scene(tag + "-reobs")))
        self.door_then_handle(tag + "-reobs:handle")
        fresh = self.make_plan(self.scene)
        if fresh is None or fresh.get("aim") is None:
            self.log("%s: re-observation gave no plan; keeping the current seat" % tag)
            return plan
        plan = fresh
        meas2 = self.measure_handle(scope, tag + "-reobs")
        if meas2 is not None:
            plan = self.apply_measure(plan, meas2, tag + "-reobs")
        plan.pop("reobserve", None)
        return plan

    def choose_quat(self, plan, cands, tag):
        first = None
        for k, q in enumerate(cands):
            if q is None:
                continue
            if first is None:
                first = q
            if self.ik_ok(plan["pre"], q) and self.ik_ok(plan["aim"], q):
                if k > 0:
                    self.log("%s: pinch orientation %d (across the measured bar "
                             "axis) is IK-feasible" % (tag, k))
                return q
        self.log("%s: no candidate pinch orientation is fully IK-feasible; "
                 "using the first" % tag)
        return first

    # -- planning ------------------------------------------------------------
    def make_plan(self, scene, seat=SEAT_DEEP_M):
        """Front frame + pinch geometry for the current scene estimate."""
        if self.base is None:
            self.fresh_base()
        if self.base is None:
            return None
        body, door, handle = scene.get("body"), scene.get("door"), scene.get("handle")
        ref = door if door is not None else body
        if ref is None:
            self.log("no plan: no body or door cloud")
            return None
        away = horiz(self.base - ref["centre"])
        if away is None:
            return None
        frame = None
        if door is not None:
            frame = plane_frame(door["points"], away, min_pts=20)
        if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
            if body is not None:
                pts = body["points"]
                zmax = float(np.max(pts[:, 2]))
                lower = pts[pts[:, 2] <= zmax - 0.04]
                if len(lower) < 20:
                    lower = pts
                cand = plane_frame(lower, away, min_pts=20)
                if cand is not None and abs(float(cand["n"] @ away)) >= math.cos(math.radians(55)):
                    frame = cand
        if frame is None or abs(float(frame["n"] @ away)) < math.cos(math.radians(55)):
            frame = {"t": perp(away), "n": away, "linearity": 0.0, "count": 0}
            self.log("front frame taken from the base heading only")
        else:
            self.log("front frame: n=%s t=%s linearity=%.0f pts=%d" %
                     (np.round(frame["n"], 2).tolist(), np.round(frame["t"], 2).tolist(),
                      frame["linearity"], frame["count"]))
        if self.orig_t is not None and float(np.asarray(self.orig_t) @ frame["t"]) < 0.0:
            frame["t"] = -np.asarray(frame["t"], float)
        if self.orig_t is None:
            self.orig_t = np.asarray(frame["t"], float).copy()
            self.orig_n = np.asarray(frame["n"], float).copy()
        face_proj = float(np.percentile(ref["points"][:, :2] @ frame["n"][:2], 90))
        plan = {"frame": frame, "n_out": frame["n"], "t_axis": frame["t"],
                "t_init": np.asarray(self.orig_t, float), "away": away,
                "face_proj": face_proj, "seat": float(seat), "mode": None,
                "h0": None, "aim": None, "pre": None, "quat": None,
                "hinge0": None, "radius0": None, "measured": False,
                "handle_band": None}
        self.log("front face proj=%.3f (parent depth)" % face_proj)

        hf = band_face(handle["points"], frame, face_proj) if handle is not None else None
        if hf is not None and hf.get("reject"):
            self.log("handle band rejected: %s" % hf["reject"])
            hf = None
        if hf is not None:
            plan["mode"] = "handle"
            plan["h0"] = point_at(frame, hf["proj"], hf["tang"], hf["z"])
            plan["aim"] = point_at(frame, hf["proj"] - float(seat), hf["tang"], hf["z"])
            plan["pre"] = point_at(frame, hf["proj"] + PREGRASP_M, hf["tang"], hf["z"])
            plan["quat"] = pinch_quat(frame)
            plan["handle_band"] = hf
            prev = self.aim_mem
            if prev is not None and self.mem_guard:
                try:
                    jumped = float(np.linalg.norm(np.asarray(plan["aim"], float)
                                                  - np.asarray(prev["aim"], float)))
                except Exception:
                    jumped = None
                if jumped is not None and jumped > HANDLE_MEM_TOL_M:
                    # The door has never been measured open, so its handle
                    # cannot have moved; a re-observation taken with the arm
                    # parked on the bar segments the forearm or the upper
                    # panel instead.  Keep the twice-confirmed aim.
                    self.log("handle estimate jumped %.3f m while the door is "
                             "still shut: keeping the remembered aim %s"
                             % (jumped, np.round(np.asarray(prev["aim"], float), 3).tolist()))
                    plan["aim"] = np.asarray(prev["aim"], float).copy()
                    plan["pre"] = np.asarray(prev["pre"], float).copy()
                    plan["h0"] = np.asarray(prev["h0"], float).copy()
                    plan["handle_band"] = dict(prev.get("band") or {})
                    hf = plan["handle_band"]
                    if hf.get("tang") is None or hf.get("proj") is None \
                            or hf.get("z") is None:
                        # A remembered band from a view whose handle cloud was
                        # never resolved carries no tangential centre.  Reading
                        # hf["tang"] there killed the whole episode with a
                        # KeyError, so the band is rebuilt from the remembered
                        # aim point instead of assuming the key exists.
                        h0 = np.asarray(plan["h0"], float)
                        hf = {"proj": float(h0[:2] @ frame["n"][:2]),
                              "tang": float(h0[:2] @ frame["t"][:2]),
                              "z": float(h0[2])}
                        plan["handle_band"] = dict(hf)
                        self.log("remembered handle band carried no tangential "
                                 "centre; band rebuilt from the remembered aim")
            self.fill_hinge(plan, door, body, frame, float(hf["tang"]))
            self.log("geometric handle pinch: front %.3f tang %.3f z %.3f -> aim %s"
                     % (hf["proj"], hf["tang"], hf["z"],
                        np.round(plan["aim"], 3).tolist()))
            return plan

        # Nothing usable as a handle in THIS view: while the door has never been
        # measured open its handle cannot have moved, so reuse the remembered
        # aim instead of dropping to the IK-infeasible cross-thickness edge.
        if self.mem_guard and self.aim_mem is not None:
            prev = self.aim_mem
            self.log("no usable handle band; reusing the remembered aim %s"
                     % np.round(np.asarray(prev["aim"], float), 3).tolist())
            plan["mode"] = "handle-memory"
            plan["aim"] = np.asarray(prev["aim"], float).copy()
            plan["pre"] = np.asarray(prev["pre"], float).copy()
            plan["h0"] = np.asarray(prev["h0"], float).copy()
            plan["handle_band"] = dict(prev.get("band") or {})
            plan["quat"] = (np.asarray(prev["quat"], float).copy()
                            if prev.get("quat") is not None else pinch_quat(frame))
            plan["hinge0"] = float(prev.get("hinge0") or -1.0)
            plan["radius0"] = float(prev.get("radius0") or DEFAULT_RADIUS_M)
            return plan

        # fallback: pinch the door's free vertical edge across its thickness
        panel = door if door is not None else body
        pts = np.asarray(panel["points"], float)
        proj = pts[:, :2] @ frame["n"][:2]
        tang = pts[:, :2] @ frame["t"][:2]
        front = proj >= float(np.percentile(proj, 80))
        tvals = tang[front] if int(np.sum(front)) >= 10 else tang
        t_lo = float(np.percentile(tvals, 3))
        t_hi = float(np.percentile(tvals, 97))
        side = 1.0
        if plan["h0"] is not None:
            mem_t = float(np.asarray(plan["h0"], float)[:2] @ frame["t"][:2])
            side = 1.0 if abs(mem_t - t_lo) <= abs(mem_t - t_hi) else -1.0
        t_edge = t_lo if side > 0 else t_hi
        approach = 1.0 if side > 0 else -1.0
        z_mid = (float(np.median(pts[front, 2])) if int(np.sum(front)) >= 10
                 else float(np.median(pts[:, 2])))
        plan["mode"] = "edge"
        plan["h0"] = point_at(frame, face_proj, t_edge, z_mid)
        plan["aim"] = point_at(frame, face_proj - 0.010, t_edge - approach * 0.020, z_mid)
        plan["pre"] = point_at(frame, face_proj - 0.010, t_edge - approach * PREGRASP_M, z_mid)
        plan["quat"] = edge_quat(frame, approach)
        plan["hinge0"] = float(approach)
        plan["radius0"] = float(min(max(abs(t_hi - t_lo), MIN_RADIUS_M), MAX_RADIUS_M))
        self.log("no handle; edge-pinch fallback on the %s edge (t=%.3f), hinge "
                 "prior %+0.0f, radius prior %.2f m"
                 % ("low" if side > 0 else "high", t_edge, float(plan["hinge0"]),
                    plan["radius0"]))
        return plan

    def fill_hinge(self, plan, door, body, frame, handle_tang):
        """Hinge side / arc radius from the widest front-face span available."""
        cand = []
        for panel in (door, body):
            if panel is None:
                continue
            pt = np.asarray(panel["points"], float)
            pt = pt[np.all(np.isfinite(pt), axis=1)]
            if len(pt) < 30:
                continue
            proj = pt[:, :2] @ frame["n"][:2]
            tang = pt[:, :2] @ frame["t"][:2]
            near_face = proj >= float(np.percentile(proj, 65))
            tv = tang[near_face] if int(np.sum(near_face)) >= 20 else tang
            lo = float(np.percentile(tv, 3))
            hi = float(np.percentile(tv, 97))
            if (hi - lo) < 0.12:
                continue
            cand.append((hi - lo, lo, hi))
        hinge0 = None
        if cand:
            span, lo, hi = max(cand)
            d_lo = abs(float(handle_tang) - lo)
            d_hi = abs(hi - float(handle_tang))
            hinge0 = 1.0 if d_lo < d_hi else -1.0
            far_edge = hi if d_lo < d_hi else lo
            r0 = abs(float(handle_tang) - far_edge)
            plan["radius0"] = float(min(max(r0, MIN_RADIUS_M), MAX_RADIUS_M))
            self.log("hinge prior %+0.0f: front face t-span [%.3f, %.3f], handle at "
                     "%.3f (%.3f m from its near edge, %.2f m from the far edge, "
                     "span %.2f m)" % (hinge0, lo, hi, float(handle_tang),
                                       min(d_lo, d_hi), r0, span))
        if hinge0 is None:
            hinge0 = -1.0
            self.log("hinge prior %+0.0f: no usable front-face span, default side"
                     % hinge0)
        plan["hinge0"] = hinge0
        if plan.get("radius0") is None:
            plan["radius0"] = float(DEFAULT_RADIUS_M)
            self.log("hinge radius prior %.2f m (no front-face span; default)"
                     % plan["radius0"])

    def remember(self, plan):
        if plan is None or plan.get("aim") is None:
            return
        band = plan.get("handle_band")
        self.aim_mem = {"aim": np.asarray(plan["aim"], float).copy(),
                        "pre": np.asarray(plan["pre"], float).copy(),
                        "h0": np.asarray(plan["h0"], float).copy(),
                        "quat": None if plan.get("quat") is None
                        else np.asarray(plan["quat"], float).copy(),
                        "band": dict(band) if band else {},
                        "hinge0": float(plan.get("hinge0") or -1.0),
                        "radius0": float(plan.get("radius0") or DEFAULT_RADIUS_M)}
        if plan.get("h0") is not None:
            self._h_mem = np.asarray(plan["h0"], float)

    # -- navigation ----------------------------------------------------------
    def go_to_pose(self, goal, label):
        if goal is None:
            self.log("%s: no goal" % label)
            return False
        fn = self.api("navigate_to_pose")
        if fn is None:
            self.log("%s: navigate_to_pose is not exposed" % label)
            return False
        try:
            result = fn((float(goal[0]), float(goal[1]), float(goal[2])))
        except Exception as exc:
            self.log("%s: navigate_to_pose raised %r" % (label, exc))
            if "ToolContextExpired" in repr(exc):
                self.halt = True
            return False
        if not isinstance(result, dict):
            return bool(result)
        ok = bool(result.get("success"))
        alt = bool(result.get("alternative_candidate_reached"))
        self.log("%s: success=%s alt=%s candidate=%s final=%s" %
                 (label, ok, alt, result.get("candidate_number"),
                  result.get("final_pose")))
        return ok or alt

    def dock_sane(self, goal, body):
        if goal is None:
            return False
        g = np.asarray(goal, float).reshape(-1)[:2]
        if self.base is not None and float(np.linalg.norm(g - self.base[:2])) > 3.0:
            self.log("planner goal %.2f m away: not a local dock"
                     % float(np.linalg.norm(g - self.base[:2])))
            return False
        if body is not None:
            d = float(np.linalg.norm(g - body["centre"][:2]))
            if not (0.25 <= d <= 1.40):
                self.log("planner goal %.2f m from the body cloud: rejected" % d)
                return False
        return True

    def lane_goal(self, support):
        if support is None or self.base is None:
            return None
        pts = np.asarray(support["points"], float)
        top = pts[pts[:, 2] >= float(np.max(pts[:, 2])) - 0.15]
        if len(top) < 20:
            top = pts
        anchor = np.array([0.5 * (float(np.min(top[:, 0])) + float(np.max(top[:, 0]))),
                           0.5 * (float(np.min(top[:, 1])) + float(np.max(top[:, 1])))])
        d = horiz(np.array([anchor[0] - self.base[0], anchor[1] - self.base[1], 0.0]))
        if d is None:
            return None
        proj = (pts[:, :2] - anchor) @ d[:2]
        near = float(np.max(proj))
        g = anchor + d[:2] * (near + LANE_STANDOFF_M)
        yaw = math.atan2(anchor[1] - float(g[1]), anchor[0] - float(g[0]))
        self.log("lane dock (%.2f, %.2f, %+.2f) anchor=%s near=%.2f" %
                 (g[0], g[1], wrap(yaw), np.round(anchor, 2).tolist(), near))
        return (float(g[0]), float(g[1]), wrap(yaw))

    def dock(self, scene):
        support, body = scene.get("support"), scene.get("body")
        goal = None
        if support is not None and body is not None:
            pose = self.call("navpose", "get_navigation_pose",
                             support["points"], body["points"])
            if pose is not None:
                try:
                    cand = tuple(float(v) for v in np.asarray(pose, float).reshape(-1)[:3])
                except Exception:
                    cand = None
                if cand is not None and self.dock_sane(cand, body):
                    goal = cand
                    self.log("planner dock %s %.2f m from the body cloud" %
                             (np.round(cand, 2).tolist(),
                              float(np.linalg.norm(np.asarray(cand[:2]) - body["centre"][:2]))))
        if goal is None:
            goal = self.lane_goal(support)
        if goal is None:
            return False
        if self.base is not None and float(np.linalg.norm(np.asarray(goal[:2]) - self.base[:2])) < 0.12:
            self.log("already within 0.12 m of the dock pose; not driving")
            return True
        return self.go_to_pose(goal, "dock")

    def base_step(self, dir_world, dist, label):
        """Translate the base `dist` metres along a WORLD horizontal direction."""
        d = np.asarray(dir_world, float).reshape(3).copy()
        d[2] = 0.0
        nn = float(np.linalg.norm(d))
        if not np.isfinite(nn) or nn < 1e-6 or dist <= 0.0:
            return 0.0
        d = d / nn
        self.fresh_base()
        if self.base is None or self.yaw is None:
            return 0.0
        yaw = float(self.yaw)
        fwd = np.array([math.cos(yaw), math.sin(yaw)], float)
        lft = np.array([-math.sin(yaw), math.cos(yaw)], float)
        dxy = d[:2] * float(dist)
        before = np.asarray(self.base, float)[:2].copy()
        got = self.call(label + "-nav", "navigate_relative",
                        forward_m=float(dxy @ fwd), lateral_m=float(dxy @ lft),
                        delta_yaw=0.0)
        self.fresh_base()
        if self.base is None:
            return 0.0
        moved = np.asarray(self.base, float)[:2] - before
        along = float(moved @ d[:2])
        self.log("%s: navigate_relative ok=%s asked %.3f m along %s -> moved %.3f m"
                 % (label, None if not isinstance(got, dict) else got.get("success"),
                    float(dist), np.round(d[:2], 2).tolist(), along))
        return along

    # -- measured pinch state ------------------------------------------------
    def hold_state(self, scope, tag):
        """Measured hold state from trial_w01_p02 (aperture evidence only)."""
        fingers = self.finger_state()
        if fingers is None:
            self.log("%s: finger telemetry unavailable -> unknown hold" % tag)
            return {"cls": "unknown", "apertures": None, "fingers": None,
                    "src": "no_telemetry"}
        out = None
        if self.cfg.get("use_hold_state") and scope is not None:
            ins = {"arm": ARM,
                   "left_pad_angle_rad": float(fingers[0]),
                   "right_pad_angle_rad": float(fingers[1]),
                   "closed_limit_rad": CLOSED_LIMIT_RAD,
                   "open_limit_rad": OPEN_LIMIT_RAD,
                   "left_pad_contact": None,
                   "right_pad_contact": None,
                   "measurement_timestamp_s": None,
                   "finger_telemetry_resolution_rad": None}
            out = self.gen_call(scope, P02_ALIAS, P02_VERSION, ins)
        cls = None
        ap = None
        src = "measured"
        if isinstance(out, dict) and out.get("classification") in (
                "held", "one_pad", "empty", "unknown"):
            cls = out["classification"]
            ap = [out.get("left_pad_aperture_rad"), out.get("right_pad_aperture_rad")]
            if cls == "unknown" and out.get("unavailable_reason", {}).get(
                    "classification") != "finger_telemetry_missing":
                cls = "unknown"
        else:
            cls = self.local_class(fingers)
            ap = [float(fingers[0]), float(fingers[1])]
            src = "local"
        state = {"cls": cls, "apertures": ap,
                 "fingers": [float(fingers[0]), float(fingers[1])], "src": src}
        self.log("%s: hold=%s apertures=%s (fingers [%.4f, %.4f], %s)"
                 % (tag, cls,
                    "n/a" if ap is None else
                    "[%s, %s]" % tuple("n/a" if v is None else "%.4f" % float(v) for v in ap),
                    fingers[0], fingers[1], src))
        return state

    @staticmethod
    def hold_width(state):
        """Widest reported pad aperture (rad) of a hold state, or None."""
        if not isinstance(state, dict):
            return None
        ap = state.get("apertures")
        vals = []
        if isinstance(ap, (list, tuple)):
            for v in ap:
                try:
                    v = None if v is None else float(v)
                except Exception:
                    v = None
                if v is not None and math.isfinite(v):
                    vals.append(v)
        if not vals:
            return None
        return max(vals)

    # -- generated tool: measured bar retention ------------------------------
    def bar_observation(self, plan):
        """The measured bar of the current view, as trial_w02_p01 wants it.

        Only a MEASURED bar radius (from trial_w01_p01 in this same view) makes
        the observation usable; a band centre with no measured cross-section
        would be an assumed cylinder, so it is reported as absent instead.
        """
        meas = self.handle_meas
        if not isinstance(meas, dict):
            return None
        if not getattr(self, "handle_fresh", False):
            # The bar was measured in an earlier cloud; reporting it as this
            # step's observation would turn a stale centre into fabricated
            # bar displacement, so it is reported absent instead.
            return None
        c = None
        try:
            c = flatten_vec(np.asarray(meas["c"], float).reshape(3))
        except Exception:
            c = None
        ax = flatten_vec(meas.get("axis"))
        try:
            rad = float(meas.get("r"))
        except Exception:
            rad = None
        if c is None or rad is None or not math.isfinite(rad):
            return None
        if not (0.001 <= rad <= 0.06):
            return None
        sig = None
        try:
            sig = None if meas.get("sigma") is None else float(meas["sigma"])
        except Exception:
            sig = None
        rsig = None
        try:
            rsig = None if meas.get("r_sigma") is None else float(meas["r_sigma"])
        except Exception:
            rsig = None
        return {"center_m": c, "axis_unit": ax, "radius_m": rad,
                "center_sigma_m": sig, "radius_sigma_m": rsig,
                "track_id": HANDLE_TRACK_ID}

    def retention_state(self, scope, tag, plan):
        """Measured retention from pool_tool_01 for one control step.

        The reader keys are the ones the PUBLISHED contract of this version
        returns: ``state`` (engaged / sliding / escaped / unloaded / unknown),
        ``state_reason``, ``basis``, ``obstructed_pad_count``,
        ``aperture_margin_rad``, ``escape_margin_m``, ``escape_ratio`` and
        ``track_consistent``.  An earlier program read ``classification`` and
        ``bar_displacement_into_gap_m`` from this tool, which its contract does
        not publish, so every step fell through to ``unknown`` and the stop /
        re-seat branch never fired.

        Every input is the public measurement of THIS step.  The per-pad
        contact channel, the TCP pose sigma, the capture timestamp and the
        bar-view timestamp do not exist in the public API, so they are null and
        the tool reports them as missing rather than being invented.
        ``previous`` is the sample of the immediately preceding control step;
        without it the escape / slide verdicts are not measurable at all.

        The returned ``cls`` keeps this loop's own vocabulary so exactly one
        branch table decides the action: engaged and unknown keep the current
        bite, sliding abandons the bite and re-seats, escaped and unloaded stop
        the drag and keep the banked opening.
        """
        self.result.setdefault("retention_calls", 0)
        fingers = self.finger_state()
        if fingers is None:
            self.log("%s: finger telemetry unavailable -> retention unknown" % tag)
            return {"cls": "unknown", "src": "no_telemetry", "state": "unknown",
                    "reason": "finger_telemetry_missing"}
        pos = None
        quat = None
        tcp = self.call("tcp-ret", "get_current_eef_pose", ARM)
        if tcp is not None:
            try:
                pos = flatten_vec(np.asarray(tcp[0], float).reshape(3))
                quat = flatten_vec(np.asarray(tcp[1], float).reshape(4))
            except Exception:
                pos, quat = None, None
        sample = {"pad_a_angle_rad": float(fingers[0]),
                  "pad_b_angle_rad": float(fingers[1]),
                  "pad_a_contact": None,
                  "pad_b_contact": None,
                  "tcp_position_m": pos,
                  "tcp_quaternion_xyzw": quat,
                  "tcp_position_sigma_m": None,
                  "bar_observation": self.bar_observation(plan),
                  "bar_observation_time_s": None,
                  "timestamp_s": None}
        ins = {"arm": ARM,
               "pad_limits_rad": {"closed_rad": CLOSED_LIMIT_RAD,
                                  "open_rad": OPEN_LIMIT_RAD,
                                  "aperture_resolution_rad": None},
               "pad_gap_calibration_m_per_rad": {"pad_a": None, "pad_b": None},
               "sampled": sample,
               "previous": getattr(self, "ret_prev", None),
               "commanded_pad_aperture_rad": {"pad_a": None, "pad_b": None}}
        out = self.gen_call(scope, RET_ALIAS, RET_VERSION, ins)
        self.ret_prev = sample
        self.result["retention_calls"] = int(self.result.get("retention_calls") or 0) + 1
        if not isinstance(out, dict):
            self.log("%s: retention tool unavailable -> retention unknown" % tag)
            return {"cls": "unknown", "src": "refused", "state": "unknown",
                    "reason": "tool_unavailable"}
        state = out.get("state")
        if state not in ("engaged", "sliding", "escaped", "unloaded", "unknown"):
            self.log("%s: retention state %r is outside the published "
                     "vocabulary -> unknown" % (tag, state))
            state = "unknown"
        reason = out.get("state_reason")
        basis = out.get("basis")
        count = out.get("obstructed_pad_count")
        margin = out.get("aperture_margin_rad")
        escape_m = out.get("escape_margin_m")
        escape_r = out.get("escape_ratio")
        track_ok = out.get("track_consistent")
        change_a = out.get("pad_a_aperture_change_rad")
        change_b = out.get("pad_b_aperture_change_rad")
        motion = out.get("tcp_motion_m")
        cls = {"engaged": "engaged", "unknown": "unknown",
               "sliding": "sliding_out",
               "escaped": "empty", "unloaded": "empty"}[state]
        self.result.setdefault("retention", []).append(
            {"tag": tag, "state": state, "reason": reason, "basis": basis,
             "obstructed": count, "margin_rad": margin,
             "escape_margin_m": escape_m, "escape_ratio": escape_r,
             "change_a_rad": change_a, "change_b_rad": change_b,
             "tcp_motion_m": motion, "track_consistent": track_ok,
             "action": cls})
        self.log("%s: retention state=%s%s obstructed=%s margin=%s escape=%s/%s "
                 "da=%s db=%s motion=%s basis=%s -> %s"
                 % (tag, state, "" if reason is None else " (%s)" % reason,
                    "n/a" if count is None else "%d" % int(count),
                    "n/a" if margin is None else "%.4f rad" % float(margin),
                    "n/a" if escape_m is None else "%+.4f m" % float(escape_m),
                    "n/a" if escape_r is None else "%.2f" % float(escape_r),
                    "n/a" if change_a is None else "%+.4f" % float(change_a),
                    "n/a" if change_b is None else "%+.4f" % float(change_b),
                    "n/a" if motion is None else "%.4f m" % float(motion),
                    basis, cls))
        return {"cls": cls, "src": "measured", "state": state, "reason": reason,
                "out": out, "basis": basis, "obstructed": count,
                "margin_rad": margin, "escape_margin_m": escape_m,
                "escape_ratio": escape_r}

    @staticmethod
    def local_class(fingers):
        """Fallback classification on the same aperture limits."""
        lo, hi = float(min(fingers)), float(max(fingers))
        if hi >= OPEN_LIMIT_RAD - 0.0005:
            n = 1 if lo > CLOSED_LIMIT_RAD + 0.001 else 0
        else:
            n = 0
            if lo > CLOSED_LIMIT_RAD + 0.001:
                n += 1
            if hi > CLOSED_LIMIT_RAD + 0.001:
                n += 1
        return "empty" if n == 0 else ("one_pad" if n == 1 else "held")

    def seat_depth_error(self, plan):
        """Measured pinch depth minus the wanted depth behind the handle front.

        Positive means the pinch went THROUGH the bar (too deep, into the
        door), negative means it stopped in front of it.  None when no handle
        front was measured in this view.
        """
        cur = self.tcp_now()
        if cur is None or plan is None:
            return None
        n_out = np.asarray(plan["n_out"], float)
        front = None
        if self.handle_meas is not None:
            c = np.asarray(self.handle_meas["c"], float).reshape(3)
            front = float(c[:2] @ n_out[:2])
        elif plan.get("handle_band"):
            try:
                front = float(plan["handle_band"].get("proj"))
            except Exception:
                front = None
        if front is None:
            return None
        depth = front - float(np.asarray(cur, float)[:2] @ n_out[:2])
        return float(depth) - SEAT_TARGET_M

    def next_seat_goal(self, plan, trial):
        """Absolute seat goal for close trial `trial` (0 = the measured seat).

        The blind ladder is gone: the retry is centred on the MEASURED depth
        error (how far the pinch went past / stopped short of the handle front)
        plus a sideways search of the door plane, because that sideways offset
        is the one error the measurement cannot remove when the handle cloud is
        missing from this view.
        """
        aim = np.asarray(plan["aim"], float)
        if trial == 0:
            return aim
        t_axis = np.asarray(plan["t_axis"], float)
        n_out = np.asarray(plan["n_out"], float)
        err = self.seat_depth_error(plan)
        dep = 0.0 if err is None else max(-RETRY_BACK_MAX_M, min(RETRY_DEEP_MAX_M, err))
        if self.cfg.get("trial_plan") == "search":
            lat = LATERAL_SEARCH_M if trial % 2 == 1 else -LATERAL_SEARCH_M
        else:
            lat = LATERAL_FIX_M if trial % 2 == 1 else 0.0
        self.log("retry %d: measured depth error %s -> %+.3f m along the door "
                 "normal, %+.3f m sideways"
                 % (trial, "n/a" if err is None else "%+.3f m" % err, dep, lat))
        return aim + t_axis * lat + n_out * dep

    # -- grasp + pull --------------------------------------------------------
    def reach_and_grasp(self, scope, plan, tag):
        """Seat the pinch, close, and decide from the MEASURED hold state."""
        if plan is None:
            return False, plan, "noplan"
        self.seat_deadline = self.elapsed() + float(self.cfg.get("seat_budget_s", 62.0))
        plan = self.plan_seat(scope, plan, tag)
        self.remember(plan)
        nudges = 0
        while not (self.ik_ok(plan["pre"], plan["quat"])
                   and self.ik_ok(plan["aim"], plan["quat"])):
            if nudges >= 1:
                self.log("%s: pinch pose still unreachable after a forward nudge" % tag)
                return False, plan, "unreachable"
            nudges += 1
            res = self.call("nudge", "navigate_relative", NUDGE_M, 0.0, 0.0)
            good = isinstance(res, dict) and bool(res.get("success"))
            self.log("%s: pinch pose not IK-reachable; forward nudge success=%s"
                     % (tag, good))
            if not good:
                return False, plan, "unreachable"
            self.fresh_base()
            self.scene.update(self.merge(self.scene,
                                         self.observe_scene(tag + "-nudge")))
            self.door_then_handle(tag + "-nudge:handle")
            plan = self.make_plan(self.scene)
            if plan is None:
                return False, plan, "noplan"
            plan = self.plan_seat(scope, plan, tag + "-nudge")
            self.remember(plan)
        quat = plan["quat"]
        self.log("%s: pregrasp %s aim %s%s"
                 % (tag, np.round(np.asarray(plan["pre"], float), 3).tolist(),
                    np.round(np.asarray(plan["aim"], float), 3).tolist(),
                    " (measured)" if plan.get("measured") else " (geometric)"))
        self.servo(plan["pre"], quat, tag + "-pre", tol_m=0.030,
                   legs=int(self.cfg.get("pre_legs", 2)),
                   max_steps=int(self.cfg.get("seat_steps", 45)))
        trials = int(self.cfg.get("close_trials", 2))
        hold = {"cls": "unknown"}
        cls = "unknown"
        for k in range(max(1, trials)):
            if self.halt:
                return False, plan, "halt"
            if k > 0:
                if self.elapsed() > float(self.cfg.get("grasp_end_s", 175.0)):
                    self.log("%s: grasp phase budget spent after %d closes" % (tag, k))
                    break
                self.call("open", "open_gripper", ARM)
                if self.cfg.get("trial_plan") == "remeasure" and k == 1:
                    # back off along the door normal so the next view is not the
                    # forearm parked on the bar, then re-measure the handle.
                    cur = self.tcp_now()
                    if cur is not None:
                        self.tcp_move(np.asarray(cur, float)
                                      + np.asarray(plan["n_out"], float) * BACKOFF_M,
                                      quat, tag + "-backoff", expected_m=BACKOFF_M,
                                      tol_m=0.03, max_steps=30)
                    self.door_then_handle(tag + "-t2:handle")
                    fresh = self.make_plan(self.scene)
                    fresh = self.plan_seat(scope, fresh, tag + "-t2")
                    if fresh is not None and fresh.get("aim") is not None:
                        plan = fresh
                        self.remember(plan)
                        quat = plan["quat"]
                        self.servo(plan["pre"], quat, tag + "-pre%d" % (k + 1),
                                   tol_m=0.030, legs=2,
                                   max_steps=int(self.cfg.get("seat_steps", 45)))
            goal = self.next_seat_goal(plan, k)
            # the shortfall tool judges the legs of THIS seat command only
            self.seat_legs = []
            ok, tcp = self.servo(goal, quat, "%s-seat%d" % (tag, k + 1),
                                 tol_m=float(self.cfg.get("seat_tol", 0.015)),
                                 legs=int(self.cfg.get("seat_legs", 2)),
                                 max_steps=int(self.cfg.get("seat_steps", 45)))
            resid = None
            depth = None
            if tcp is not None:
                resid = float(np.linalg.norm(np.asarray(tcp, float) - goal))
                try:
                    depth = float(plan["face_proj"]
                                  - float(np.asarray(tcp, float)[:2] @ plan["n_out"][:2]))
                except Exception:
                    depth = None
            self.log("%s: seat%d %s residual=%s pinch %.3f m behind the front face"
                     % (tag, k + 1, "reached" if ok else "short",
                        "n/a" if resid is None else "%.3f m" % resid,
                        -1.0 if depth is None else depth))
            if k == 0 and self.cfg.get("trial_plan") == "remeasure":
                self.save("t12_" + tag + "_seat")
            gate_ok, gate_cls, goal, quat = self.seat_gate(
                scope, "%s-seat%d" % (tag, k + 1), plan, goal, quat, ok)
            if not gate_ok:
                # A MEASURED shortfall, an explicitly infeasible pose or a
                # blocked pad is not a seat: the attempt is not spent on a
                # blind close the measurement says cannot hold the bar.
                self.log("%s: seat%d classified %s - the gripper is NOT closed "
                         "on this attempt" % (tag, k + 1, gate_cls))
                cls = gate_cls
                self.grips.append({"tag": tag, "trial": k, "close": None,
                                   "inhand": None, "hold": None,
                                   "verdict": gate_cls, "width_rad": None,
                                   "apertures": None,
                                   "measured": bool(plan.get("measured")),
                                   "residual": None if resid is None
                                   else round(resid, 4),
                                   "seat_cls": gate_cls})
                self.result["grips"] = self.grips
                if gate_cls in ("contact_blocked", "pose_infeasible"):
                    break
                if self.halt:
                    return False, plan, "halt"
                if self.elapsed() > float(self.cfg.get("grasp_end_s", 175.0)):
                    break
                continue
            closed = self.call("close", "close_gripper", ARM)
            inhand = self.call("inhand", "check_object_in_hand", ARM)
            hold = self.hold_state(scope, tag + "-hold%d" % (k + 1))
            width = self.hold_width(hold)
            cls = hold.get("cls")
            if cls == "held" and (width is None or width < HOLD_MIN_APERTURE_RAD):
                # trial_w01_p02 reports held for any two pads that stopped
                # strictly inside their stroke - including both pads a few
                # 1e-4 rad off the closed limit, which is an aperture
                # coincidence, not a 1.5 cm bar (the recorded empty closes read
                # 0.00126/0.00238 rad).  The consumer's own bar-thickness
                # threshold is applied here; a pinch that narrow is re-seated
                # instead of pulled.
                self.log("%s: close %d reads held but the widest pad only "
                         "opened %s rad (< %.4f) - too thin for the bar, "
                         "re-seating instead of pulling"
                         % (tag, k + 1,
                            "n/a" if width is None else "%.4f" % width,
                            HOLD_MIN_APERTURE_RAD))
                cls = "thin"
            self.grips.append({"tag": tag, "trial": k, "close": closed,
                               "inhand": inhand, "hold": hold.get("cls"),
                               "verdict": cls,
                               "width_rad": None if width is None else round(width, 5),
                               "apertures": hold.get("apertures"),
                               "measured": bool(plan.get("measured")),
                               "residual": None if resid is None else round(resid, 4)})
            self.result["grips"] = self.grips
            self.log("%s: close_gripper=%s check_object_in_hand=%s -> %s "
                     "(widest pad %s rad)"
                     % (tag, closed, inhand, cls,
                        "n/a" if width is None else "%.4f" % width))
            if cls == "held":
                return True, plan, "held"
            if self.halt:
                return False, plan, "halt"
            if self.elapsed() > float(self.cfg.get("grasp_end_s", 175.0)):
                break
        return False, plan, str(cls)

    def opening_measure(self, scene, plan, want_handle):
        """Best available opening estimate in degrees, plus hinge/radius evidence."""
        out = {"deg": None, "source": None, "handle_pt": None}
        body = scene.get("body")
        door = scene.get("door")
        ref = door if door is not None else body
        if ref is not None and plan is not None:
            try:
                P = np.asarray(ref["points"], float)
                zlo = float(np.percentile(P[:, 2], 5))
                zhi = float(np.percentile(P[:, 2], 95))
            except Exception:
                zlo, zhi = 0.0, 2.0
            gate = self.near_gate(ref, 0.50, (zlo - 0.05, zhi + 0.05),
                                  MIN_DOOR_POINTS, 1.20, "door")
            got = self.segment(DOOR_PROMPTS[:2], "measure:door", gate)
            if got is None:
                got = self.segment(DOOR_PROMPTS[:2], "measure:door-relaxed", gate,
                                   min_score=0.05)
            if got is not None:
                fr = plane_frame(got["points"], plan["away"], min_pts=MIN_DOOR_POINTS)
                if fr is not None and abs(float(fr["n"] @ plan["away"])) > math.cos(math.radians(75)):
                    t0, t1 = plan["t_init"], fr["t"]
                    cr = float(t0[0] * t1[1] - t0[1] * t1[0])
                    dt = float(t0[0] * t1[0] + t0[1] * t1[1])
                    out["deg"] = math.degrees(math.atan2(abs(cr), abs(dt) + 1e-9))
                    out["source"] = "door"
        if (want_handle or out["deg"] is None) and plan is not None:
            got = self.segment(HANDLE_PROMPTS[:3], "measure:handle",
                               self.near_gate(ref, 0.45, None, MIN_HANDLE_POINTS,
                                              MAX_HANDLE_SPAN_M, "body"))
            if got is None:
                got = self.handle_via_point("measure:handle-molmo")
            if got is not None:
                hf = band_face(got["points"], plan["frame"], plan["face_proj"])
                if hf is not None and not hf.get("reject"):
                    p = point_at(plan["frame"], hf["proj"], hf["tang"], hf["z"])
                    out["handle_pt"] = p
                    g = np.asarray(p, float) - np.asarray(plan["h0"], float)
                    g_out = float(g @ plan["n_out"])
                    g_lat = float(g @ plan["t_axis"])
                    out["g_out"] = g_out
                    out["g_lat"] = g_lat
                    if g_out > 0.004:
                        phi = 2.0 * math.atan2(abs(g_lat), g_out)
                        out["handle_deg"] = math.degrees(phi)
                        out["radius"] = g_out / max(math.sin(phi), 1e-3)
                        if abs(g_lat) > 0.005:
                            out["hinge_sign"] = 1.0 if g_lat > 0.0 else -1.0
                        if out["deg"] is None or out["handle_deg"] > out["deg"]:
                            out["deg"] = out["handle_deg"]
                            out["source"] = "handle"
        self.log("measure: deg=%s src=%s g_out=%s g_lat=%s r=%s" %
                 ("n/a" if out["deg"] is None else "%.1f" % out["deg"],
                  out["source"],
                  "n/a" if out.get("g_out") is None else "%+0.3f" % out["g_out"],
                  "n/a" if out.get("g_lat") is None else "%+0.3f" % out["g_lat"],
                  "n/a" if out.get("radius") is None else "%.2f" % out["radius"]))
        return out

    def pull_door(self, scope, plan, banked, tag, probe=0):
        """Drag the door open along the circle its own handle must follow.

        ``probe`` is the MEASURED apertures of the pinch that was just closed:
        1 when the widest pad sat below 0.004 rad, i.e. the bar that stopped it
        can only be hair thin.  Such a pinch is only an aperture coincidence
        until the door actually moves, so the first drag step is followed by a
        slip check (see below) and the first two bites are halved.
        """
        n_out = unit(plan["n_out"])
        t_axis = unit(plan["t_axis"])
        if n_out is None or t_axis is None:
            return banked
        z_hold = float(np.asarray(plan["aim"], float)[2])
        r = float(plan.get("radius0") or DEFAULT_RADIUS_M)
        r = min(max(r, MIN_RADIUS_M), MAX_RADIUS_M)
        hinge = plan.get("hinge0")
        hinge = -1.0 if hinge is None else (1.0 if hinge > 0 else -1.0)
        quat0 = plan.get("quat")
        quat0 = None if quat0 is None else np.asarray(quat0, float).reshape(4)
        lat_hist = []
        flips = 0
        best = float(banked.get("deg") or 0.0)
        steps = 0
        dry = 0
        stall = 0
        retreats = 0
        prev_best = float(banked.get("deg") or 0.0)
        grip = "held"
        last_adv = None
        p_h = None
        tgt_deg = None
        for step in range(MAX_PULL_STEPS):
            if self.halt:
                break
            if self.elapsed() > float(self.cfg.get("pull_end_s", 268.0)):
                self.log("%s: pull phase budget spent" % tag)
                break
            cur = self.tcp_now()
            if cur is None:
                break
            if p_h is None:
                phi0 = math.radians(max(best, 0.0))
                u0 = (-hinge * math.cos(phi0) * t_axis + math.sin(phi0) * n_out)
                p_h = np.asarray(cur, float) - r * u0
                self.log("%s: arc origin %s hinge point %s (hinge %+0.0f, r %.2f m)"
                         % (tag, np.round(cur, 3).tolist(), np.round(p_h, 3).tolist(),
                            hinge, r))
            phi_now = math.radians(max(best, 0.0))
            quat_cmd = quat0
            if quat0 is not None and abs(best) > 2.0:
                quat_cmd = rot_z(quat0, -hinge * phi_now)
            if (retreats < 8 and steps >= 1 and grip == "held"
                    and self.elapsed() < float(self.cfg.get("pull_end_s", 268.0)) - 18.0):
                self.fresh_base()
                if self.base is not None:
                    base_xy = np.asarray(self.base, float)[:2]
                    n_phi = (math.cos(phi_now) * n_out
                             + hinge * math.sin(phi_now) * t_axis)
                    clear = float(n_phi[:2] @ (base_xy - np.asarray(p_h, float)[:2]))
                    reach = float(np.linalg.norm(np.asarray(cur, float)[:2] - base_xy))
                    blocked = (last_adv is not None and last_adv < BLOCKED_ADV_M)
                    if clear > 0.05 and (clear < DOOR_CLEAR_KEEP_M
                                         or reach < REACH_MIN_M or blocked):
                        if blocked and clear >= DOOR_CLEAR_KEEP_M and reach >= REACH_MIN_M:
                            self.log("%s: the arm pushed but the door did not move "
                                     "(%.3f m) - stepping back along the door's "
                                     "normal instead of grinding the bar"
                                     % (tag, last_adv))
                        want = min(RETREAT_M, max(RETREAT_MIN_M,
                                                  DOOR_CLEAR_TARGET_M - clear))
                        self.log("%s: door face %.2f m from the base, hand %.2f m out "
                                 "-> stepping back %.2f m along the door's own normal"
                                 % (tag, clear, reach, want))
                        moved = self.base_step(n_phi, want, "%s-ret%d" % (tag, retreats + 1))
                        retreats += 1
                        if moved > 0.004:
                            last_adv = None
                            tgt_deg = None
                            tc = self.tcp_now()
                            if tc is not None:
                                cur = tc
                            # The base translation is a COMMAND; whether the door
                            # followed it is a measurement.  Re-measure instead of
                            # booking moved / radius as opening: a slipped pinch
                            # would otherwise run the arc far ahead of the real
                            # door and tear the grip off on the next goal.
                            m_b = self.opening_measure(self.scene, plan,
                                                       want_handle=(best < 12.0))
                            if m_b.get("deg") is not None:
                                before_best = best
                                best = max(best, float(m_b["deg"]))
                                self.log("%s: base stepped back %.3f m; MEASURED "
                                         "opening %.1f -> %.1f deg (src %s)"
                                         % (tag, moved, before_best, best,
                                            m_b.get("source")))
                            else:
                                self.log("%s: base stepped back %.3f m but no door "
                                         "opening could be measured - banked %.1f deg "
                                         "kept (no credit for the base travel)"
                                         % (tag, moved, best))
                            prev_best = best
                        else:
                            self.log("%s: base step did not move; continuing the pull" % tag)
            theta = math.radians(max(best, 0.0))
            bite = min(max(r * STEP_RAD, STEP_MIN_M), STEP_MAX_M) / max(r, 0.06)
            if probe and steps < 2:
                # a hair-thin pinch has the least bar between the pads; one long
                # first command is what tears it off, so halve the first bites
                bite *= 0.5
            prev = math.radians(tgt_deg) if tgt_deg is not None else theta
            nxt = min(prev + bite, theta + 1.25 * bite, math.radians(PHI_TARGET_DEG))
            tgt_deg = math.degrees(nxt)
            u_r = (-hinge * math.cos(nxt) * t_axis) + math.sin(nxt) * n_out
            goal = np.asarray(p_h, float) + r * u_r
            goal[2] = max(z_hold, float(cur[2]) - MAX_VDZ_M)
            expected = float(np.linalg.norm(goal - cur))
            if expected > STEP_CAP_M:
                d = (np.asarray(goal, float) - np.asarray(cur, float))
                goal = np.asarray(cur, float) + d * (STEP_CAP_M / expected)
                self.log("%s-pull%d: arc point %.3f m away, capped to %.3f m"
                         % (tag, step + 1, expected, STEP_CAP_M))
                expected = STEP_CAP_M
            self.log("%s-pull%d: measured %.1f deg -> arc goal %.1f deg, step %.3f m"
                     % (tag, step + 1, best, math.degrees(nxt), expected))
            self.tcp_move(goal, plan["quat"] if quat_cmd is None else quat_cmd,
                          "%s-pull%d" % (tag, step + 1), expected_m=expected,
                          tol_m=0.020, max_steps=30, settle_steps=6)
            after = self.tcp_now()
            if after is None:
                break
            adv = float(np.linalg.norm(np.asarray(after, float) - np.asarray(cur, float)))
            steps += 1
            last_adv = adv
            dry = 0 if adv >= 0.006 else dry + 1
            prev_best = best
            m = self.opening_measure(self.scene, plan, want_handle=(best < 12.0))
            gained = 0.0
            if m.get("deg") is not None:
                before_best = best
                best = max(best, float(m["deg"]))
                gained = max(best - before_best, 0.0)
            hold_pull = self.hold_state(scope, tag + "-pull%d" % (step + 1))
            if hold_pull.get("cls") in ("held", "one_pad", "empty"):
                grip = hold_pull["cls"]
            if probe and steps == 1:
                # a hair-thin "held" pinch is only an aperture coincidence:
                # require the door to actually move before trusting it.
                probe = 0
                if gained < 1.0 and adv >= 0.006:
                    hw = self.hold_width(hold_pull)
                    self.log("%s: pinch held on a %s rad aperture and the door "
                             "did not move under a %.3f m hand step - treating it "
                             "as a slip"
                             % (tag, "n/a" if hw is None else "%.4f" % hw, adv))
                    banked["grip"] = "slip"
                    banked["deg"] = max(float(banked.get("deg") or 0.0), best)
                    return banked
            # measured retention of THIS step (trial_w02_p01): empty means the
            # bar is out of the jaws, sliding_out means the aperture fell while
            # the hand travelled, one_pad means only one pad still bears on it;
            # engaged / unknown keep the current bite (unknown is not retention).
            try:
                keep = self.retention_state(scope, "%s-ret%d" % (tag, step + 1), plan)
            except Exception as exc:
                self.log("%s: retention call failed (%r) - keeping the bite"
                         % (tag, exc))
                keep = {"cls": "unknown", "src": "error"}
            kc = keep.get("cls")
            if kc == "empty":
                self.log("%s: measured retention empty - both pads sit at a stroke "
                         "end, the bar is out of the jaws; stopping the drag so the "
                         "next attempt can re-seat" % tag)
                grip = "empty"
                break
            if kc == "sliding_out":
                self.log("%s: measured retention sliding_out - re-seating instead of "
                         "dragging the pinch off the bar" % tag)
                grip = "sliding_out"
                banked["grip"] = "slip"
                banked["deg"] = max(float(banked.get("deg") or 0.0), best)
                banked["steps"] = int(banked.get("steps") or 0) + steps
                banked["hinge"] = float(hinge)
                banked["radius"] = float(r)
                banked["retreats"] = int(retreats)
                cur_r = self.tcp_now()
                banked["tcp"] = (None if cur_r is None
                                 else np.round(cur_r, 3).tolist())
                return banked
            if kc == "one_pad":
                self.log("%s: measured retention one_pad - keeping the banked "
                         "opening instead of pulling on one pad" % tag)
                grip = "one_pad"
                break
            if m.get("g_lat") is not None and abs(float(m["g_lat"])) > 0.004:
                lat_hist.append(float(m["g_lat"]))
                if len(lat_hist) >= 3 and flips < 1 and best < 15.0:
                    mean_lat = float(np.mean(lat_hist[-3:]))
                    if abs(mean_lat) > HINGE_FLIP_LAT_M and (mean_lat > 0) != (hinge > 0):
                        flips += 1
                        hinge = 1.0 if mean_lat > 0.0 else -1.0
                        p_h = np.asarray(cur, float) + hinge * r * t_axis
                        tgt_deg = None
                        self.log("%s: handle travelled %+.3f m laterally -> hinge "
                                 "side %+0.0f, arc re-anchored" % (tag, mean_lat, hinge))
            if m.get("radius") is not None and float(m.get("g_out") or 0.0) > 0.010:
                new_r = min(max(float(m["radius"]), MIN_RADIUS_M), MAX_RADIUS_M)
                if abs(new_r - r) > 0.02 and abs(new_r - r) < 0.16:
                    self.log("%s: hinge radius %.2f -> %.2f m (handle geometry)"
                             % (tag, r, new_r))
                    r = new_r
                    p_h = np.asarray(after, float) + hinge * r * t_axis
            self.log("%s-pull%d: banked=%.1f deg adv=%.3f hinge=%+0.0f r=%.2f grip=%s"
                     % (tag, step + 1, best, adv, hinge, r, grip))
            if grip == "empty":
                self.log("%s: both pads completed their stroke - the pinch is empty" % tag)
                break
            stall = stall + 1 if gained < 0.35 * math.degrees(bite) else 0
            if stall >= 3:
                self.log("%s: door stopped turning (%.1f deg) while the hand was still "
                         "asked to move - keeping the opening instead of dragging the "
                         "pinch off the handle" % (tag, best))
                break
            if best >= PHI_TARGET_DEG:
                self.log("%s: door measured open (%.1f deg)" % (tag, best))
                break
            if dry >= 2:
                self.log("%s: TCP stopped advancing (blocked or slipping)" % tag)
                break
        banked["deg"] = max(float(banked.get("deg") or 0.0), best)
        banked["steps"] = int(banked.get("steps") or 0) + steps
        banked["grip"] = grip
        banked["hinge"] = float(hinge)
        banked["radius"] = float(r)
        banked["retreats"] = int(retreats)
        cur = self.tcp_now()
        banked["tcp"] = None if cur is None else np.round(cur, 3).tolist()
        return banked

    def withdraw(self, plan, tag):
        self.call("open", "open_gripper", ARM)
        if plan is None or self.halt:
            return
        cur = self.tcp_now()
        if cur is None:
            return
        back = np.asarray(cur, float) + np.asarray(plan["n_out"], float) * 0.06
        self.tcp_move(back, plan["quat"], tag + "-withdraw", expected_m=0.06, tol_m=0.05)

    # -- main ----------------------------------------------------------------
    def run(self):
        self.log("task: %s" % TASK_TEXT)
        self.log("strategy: %s" % self.cfg.get("name"))
        self.fresh_base()
        self.save("t12_initial")
        self.scene.update(self.observe_scene("pre"))
        if self.scene.get("door") is not None:
            self.door_ref_points = np.asarray(self.scene["door"]["points"], float)
        plan = self.make_plan(self.scene)
        self.remember(plan)
        self.result["start_base"] = (None if self.base is None
                                     else np.round(self.base, 3).tolist())
        if self.elapsed() < float(self.cfg.get("dock_end_s", 85.0)):
            drove = self.dock(self.scene)
            self.log("dock executed=%s at %.1f s" % (drove, self.elapsed()))
            if drove:
                self.fresh_base()
                self.scene.update(self.merge(self.scene, self.observe_scene("post")))
                self.save("t12_docked")
                if (self.door_ref_points is None and self.scene.get("door") is not None):
                    self.door_ref_points = np.asarray(self.scene["door"]["points"], float)
                plan = self.make_plan(self.scene)
                self.remember(plan)
        else:
            self.log("dock phase budget spent before docking")

        banked = {"deg": 0.0, "steps": 0}
        hold = {"cls": "unknown"}
        for attempt in range(int(self.cfg.get("max_attempts", 2))):
            if self.halt:
                break
            tag = "a%d" % (attempt + 1)
            if attempt > 0:
                if self.elapsed() > float(self.cfg.get("reseat_end_s", 185.0)):
                    self.log("skipping re-seat: %.1f s elapsed after %.1f deg banked"
                             % (self.elapsed(), float(banked.get("deg") or 0.0)))
                    break
                self.mem_guard = float(banked.get("deg") or 0.0) < 5.0
                self.scene.update(self.merge(self.scene,
                                             self.observe_scene("re" + tag)))
                plan = self.make_plan(self.scene)
                self.remember(plan)
                if plan is None:
                    break
                self.log("re-seat at %.1f s after %.1f deg banked (grip %s)"
                         % (self.elapsed(), float(banked.get("deg") or 0.0),
                            banked.get("grip")))
            held = False
            grip = "unknown"
            with self.maybe_effect() as scope:
                # the handle is segmented from THIS view, inside the effect
                # interval, so the measurement and the actions it decides stay
                # in one observation context
                self.door_then_handle(tag + ":handle")
                # Re-plan from THAT cloud so the geometric band comes from this
                # view too (a run where the measurement tool rejects must still
                # seat on the current handle, not on a pre-dock estimate).
                fresh = self.make_plan(self.scene)
                if fresh is not None:
                    plan = fresh
                    self.remember(plan)
                if plan is None:
                    self.log("%s: no plan available" % tag)
                    break
                ok, plan, grip = self.reach_and_grasp(scope, plan, tag)
                if ok:
                    self.log("%s: measured pinch held - starting the pull" % tag)
                    probe = 0
                    width = self.hold_width(self.grips[-1]) if self.grips else None
                    if width is not None and width < HOLD_PROBE_RAD:
                        probe = 1
                        self.log("%s: narrow pinch (widest pad %.4f rad) - the "
                                 "first bites are halved and the first drag is "
                                 "checked for slip" % (tag, width))
                    banked = self.pull_door(scope, plan, banked, tag, probe=probe)
                    held = True
            if not held:
                self.log("%s: no measured pinch (%s); keeping the budget" % (tag, grip))
                banked["grip"] = grip
            self.result["banked_deg"] = float(banked.get("deg") or 0.0)
            self.log("%s: banked opening %.1f deg over %d steps (grip %s)"
                     % (tag, float(banked.get("deg") or 0.0),
                        int(banked.get("steps") or 0), banked.get("grip")))
            if float(banked.get("deg") or 0.0) >= 0.85 * PHI_TARGET_DEG:
                break

        hold_cls = banked.get("grip")
        if hold_cls == "held":
            self.log("door still pinched: keeping the grip so a released door "
                     "cannot swing shut before the episode ends")
        elif not self.halt and self.elapsed() < float(self.cfg.get("hard_end_s", 289.0)) - 14.0:
            self.withdraw(plan, "end")
        if not self.halt:
            m = self.opening_measure(self.scene, plan, True) if plan is not None else {"deg": None}
            banked["deg"] = max(float(banked.get("deg") or 0.0),
                                float(m.get("deg") or 0.0))
            self.save("t12_final")
        self.result["final_open_deg"] = float(banked.get("deg") or 0.0)
        self.result["steps"] = int(banked.get("steps") or 0)
        self.result["mode"] = None if plan is None else plan.get("mode")
        self.result["hinge"] = banked.get("hinge")
        self.result["radius"] = banked.get("radius")
        self.result["halted"] = bool(self.halt)
        self.result["elapsed_s"] = round(self.elapsed(), 1)
        self.log("RESULT %s" % self.result)
        return self.result


class _Effect(object):
    """Enter tools.effect(latest observation); degrade when it is unavailable."""

    def __init__(self, policy):
        self.policy = policy
        self.cm = None

    def __enter__(self):
        pol = self.policy
        ctx = pol.latest_observation()
        if ctx is None:
            pol.log("no public observation context: generated tools are skipped")
            return None
        effect = getattr(pol.tools, "effect", None)
        if effect is None:
            pol.log("tools.effect is unavailable: generated tools are skipped")
            return None
        try:
            self.cm = effect(ctx)
            return self.cm.__enter__()
        except Exception as exc:
            pol.log("tools.effect(context) unavailable: %r" % (exc,))
            self.cm = None
            return None

    def __exit__(self, exc_type, exc, tb):
        if self.cm is None:
            return False
        try:
            self.cm.__exit__(exc_type, exc, tb)
        except Exception as inner:
            self.policy.log("closing the effect scope raised %r" % (inner,))
        return False


def run_task(public, tools):
    """Entry point: one episode of pulling the bedside-table door open."""
    policy = Policy(public, tools, CFG)
    return policy.run()

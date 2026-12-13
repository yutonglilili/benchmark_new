"""Pull open the door of the brown bedside table (Lift2, single stage).

Entry point: ``run_task(public, tools)``.

Every number below comes from a public return.  Geometry, motion primitives,
the dock and the door arc follow the proven single-stage policy; the handle
seating and the pinch verification are rebuilt around two frozen generated
tools:

* ``trial_w01_p01`` (handle affordance, world metres) measures the handle
  centre, bar axis, bar radius / required pad gap and resolution sigma from the
  segmented handle cloud plus an earlier door-panel cloud.  When it measures,
  the pinch is centred on the MEASURED bar, seated at the bar AXIS (measured
  near surface minus the measured bar radius instead of a fixed 18 mm) and the
  jaws close across the MEASURED bar axis, so a horizontal bar is closed on
  vertically instead of along its own length.  When it rejects (no detection,
  too few points, not bar-like, not protruding, unresolved door plane) the
  geometric band estimate is kept and the rejection reason is recorded.
* ``trial_w01_p02`` (measured pinch state) classifies the hold from the
  MEASURED finger apertures only: a pad just above the 0.001 rad closed
  tolerance is an obstructed pad, so a real 0.0015/0.0118 rad pinch reads
  ``held`` instead of the old "one pad left at its open limit" bookkeeping, and
  ``empty`` really means both pads completed their stroke on nothing.  The
  consumer keeps its own bar-thickness judgement on the reported apertures.

Aperture admission (program_03): right after each close, ``trial_w03_p01`` is
asked whether the measured aperture clears the measured bar cross-section.
``admit`` keeps the pinch, ``marginal`` (positive metre clearance but not
established beyond its own sigma) opens the pads and re-seats instead of being
read as a fit, ``too_narrow`` re-seats, and ``unknown`` - what an uncalibrated
jaw necessarily returns - keeps the rad-based bar-thickness judgement.  A null
pad gap is never converted into millimetres and a missing calibration is never
a pass.

Pull phase: drag the door open along the circle its own handle must follow.
The circle radius is the measured distance from the handle to the door's far
front-face edge (the hinge edge) and its hinge side is the far edge from the
handle, corrected once by the measured lateral travel of the handle.  Each goal
is an ABSOLUTE point on that circle one bite further open than the MEASURED
opening, so the hand keeps being pulled back onto the arc instead of
accumulating an off-arc drag, and the commanded angle can never run far ahead
of the real door.  The designed wrist yaw follows the measured opening, and the
base is stepped back ALONG THE DOOR'S OWN NORMAL when the swinging face gets
closer than a stand-off floor.

Retention phase (program_02): every drag increment is followed by
``trial_w03_p02`` (per-step retention estimator), fed with THIS step's pad
angles, the TCP pose, the measured bar observation of the same view and the
previous sample.  ``empty`` (both pads at a mechanical stroke end) stops the
drag, ``sliding_out`` abandons the bite and re-seats, ``one_pad`` keeps the
banked opening instead of dragging further, and ``engaged`` / ``unknown`` keep
the current bite - an unknown retention is never read as retention.  The public
Lift2 API exposes no per-pad contact channel and no capture timestamp, so those
fields stay null (a close command or check_object_in_hand result is never
substituted for them).

Base retreats: a base translation while the bar is pinched must not be CREDITED
as door rotation.  The old code added ``moved / radius`` radians to the banked
opening after every retreat, i.e. it assumed the hand dragged the door by
exactly the distance the base travelled.  That is a commanded motion, not a
measurement: when the pinch slipped the door stayed shut while the banked
opening jumped (a recorded 0.089 m retreat booked +17 deg and the next arc goal
tore the pinch off the bar).  Now every retreat is followed by a fresh
``opening_measure`` and only a MEASURED angle advances the banked opening.

Reliability guard: a re-observed handle band can be rejected (or a remembered
plan can carry no band at all), and the hinge prior used to read the band's
tangential offset unconditionally.  An empty band then raised ``KeyError:
'tang'`` and ended the episode with whatever the arm was holding.  Every band
is now screened by ``band_complete`` before its offset is used, the remembered
band is only substituted when it is usable, and ``run_task`` reports the banked
measurement instead of dying on an unexpected bookkeeping error.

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
 'name': 'measured-retention-and-measured-arc',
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
# The old retention estimator (trial_w02_p01) is no longer called: its
# contact test can only answer empty/unknown here, so the swapped tool is
# the only per-step retention source in this program.
# Program_02 swaps the per-step retention estimator for trial_w03_p02, whose
# ordered state table reaches ``engaged`` from the MEASURED apertures alone
# (both pads strictly inside their stroke).  That matters here because the
# public Lift2 API exposes no per-pad contact channel: the older estimator's
# contact test could only ever answer ``empty``/``unknown`` in this task.
RET2_ALIAS = "trial_w03_p02"
RET2_VERSION = "082b3027e25ba75c44438d398fc8b5e75388c50bbb77720bdd163c83903c5eb2"
# Program_03 also asks trial_w03_p01 (calibrated aperture admission) whether the
# MEASURED pinch can clear the MEASURED bar.  The public API publishes no jaw
# calibration, so the metre test comes back ``unknown``; the tool still returns
# the required (2 x measured radius) daylight and the bar-identity verdict, and
# the consumer keeps its rad-based judgement when the metre test cannot run.
ADM_ALIAS = "trial_w03_p01"
ADM_VERSION = "5c5c0a566b76d9249e8dc56e353b08f992879468af308af1c714ffcbd2e86a1f"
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


def band_complete(band):
    """True only for a door-frame band carrying all three finite projections.

    ``band_face`` returns None or ``{"proj", "tang", "z", ...}``; a remembered
    plan stores ``dict(prev.get("band") or {})``, i.e. an empty dict when that
    plan was built by the handle-memory path.  Reading ``band["tang"]`` from
    such a dict raised ``KeyError: 'tang'``, so every consumer screens the band
    first instead of assuming the three keys are there.
    """
    if not isinstance(band, dict) or band.get("reject"):
        return False
    try:
        vals = (float(band["proj"]), float(band["tang"]), float(band["z"]))
    except Exception:
        return False
    return all(math.isfinite(v) for v in vals)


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
        self.result = {"program": self.cfg.get("name")}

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
        out = self.call("tcp", "get_current_eef_pose", ARM)
        if out is None:
            return None
        try:
            return np.asarray(out[0], float).reshape(3)
        except Exception:
            return None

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
            if resid <= float(tol_m):
                return True, np.asarray(cur, float)
            if self.halt:
                break
            if self.seat_deadline is not None and self.elapsed() > self.seat_deadline:
                self.log("%s: seat budget spent while correcting" % label)
                break
        return False, None if cur is None else np.asarray(cur, float)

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
            out["handle"] = self.acquire_handle(tag + ":handle")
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

    # -- generated tool: measured handle affordance --------------------------
    def measure_handle(self, scope, tag):
        """Call trial_w01_p01 and consume its decision; None when unusable."""
        self.handle_meas = None
        if not self.cfg.get("use_handle_measure") or scope is None:
            return None
        cloud = self.handle_cloud if self.handle_fresh else None
        if cloud is None:
            self.log("%s: no handle cloud from THIS view - keeping the geometric "
                     "estimate instead of measuring an older cloud" % tag)
            return None
        handle_pts = flatten_pts(cloud["points"], 400)
        ins = {"handle_points_m": handle_pts,
               "observed_obb_center_m": flatten_vec(cloud.get("pos")),
               "door_points_m": flatten_pts(self.door_ref_points, 600)}
        out = self.gen_call(scope, P01_ALIAS, P01_VERSION, ins)
        if out is None:
            self.log("%s: no handle measurement - geometric handle estimate kept"
                     % tag)
            return None
        if not isinstance(out, dict):
            self.log("%s: trial_w01_p01 returned no mapping" % tag)
            return None
        reason = out.get("reject_reason")
        self.result.setdefault("handle_measure", []).append(
            {"tag": tag, "decision": out.get("decision"), "reject": reason,
             "count": out.get("point_count"),
             "radius": out.get("bar_radius_m"),
             "gap": out.get("required_pad_gap_m"),
             "protrusion": out.get("protrusion_m")})
        if out.get("decision") != "measure":
            self.log("%s: handle measurement rejected (%s, %s pts) - geometric "
                     "band estimate kept" % (tag, reason, out.get("point_count")))
            return None
        c = flatten_vec(out.get("handle_center_m"))
        r = out.get("bar_radius_m")
        if c is None or r is None:
            self.log("%s: handle measurement incomplete - geometric estimate kept" % tag)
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
        # The pads have 0.044 rad of stroke and the tool cannot convert that to
        # metres (pinch_aperture_rad is null: gripper calibration is not public),
        # so the metre gap the bar needs is compared with the largest opening the
        # jaws are known to have produced in this task (~2.5 cm of daylight):
        # a bar that needs more than 4.5 cm of daylight cannot sit between them
        # and snapping the seat onto it would only wedge the pads on nothing.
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
        sigma = None
        sig = flatten_vec(out.get("handle_center_sigma_m"))
        if sig is not None:
            sigma = float(max(abs(v) for v in sig))
        axis = flatten_vec(out.get("bar_axis_unit"))
        meas = {"c": np.asarray(c, float), "r": r, "sigma": sigma,
                "axis": None if axis is None else np.asarray(axis, float),
                "gap": gap, "prot": prot,
                "aperture_known": out.get("pinch_aperture_rad") is not None}
        self.handle_meas = meas
        self.log("%s: measured handle c=%s r=%.3f m gap=%s sigma=%s pts=%s"
                 % (tag, np.round(meas["c"], 3).tolist(), r,
                    "n/a" if meas["gap"] is None else "%.3f" % float(meas["gap"]),
                    "n/a" if sigma is None else "%.3f" % sigma,
                    out.get("point_count")))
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
                # trial_w01_p01 could not resolve the door plane, so how far the
                # bar stands off that face is unmeasured.  Do not assume a
                # flush-mounted handle: keep the frame's own geometric seat
                # depth and require a fresh view before the pull.
                depth = base_proj
                plan["reobserve"] = True
                self.log("%s: measured protrusion is unavailable (door face not "
                         "resolved) - geometric seat depth kept, re-observing "
                         "before the pull" % tag)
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
        self.acquire_handle(tag + "-reobs:handle")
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
                    mem_band = dict(prev.get("band") or {})
                    if band_complete(mem_band):
                        plan["handle_band"] = mem_band
                        hf = mem_band
                    else:
                        # The remembered plan never carried a band (it was built
                        # by the handle-memory path).  Substituting that empty
                        # dict would also throw away the tangential offset this
                        # view DID measure, so the measured band is kept.
                        self.log("remembered handle band carries no usable "
                                 "tangential offset - keeping the band measured "
                                 "in this view")
            tang0 = None
            try:
                tang0 = float(hf["tang"])
            except Exception:
                tang0 = None
            if tang0 is None or not math.isfinite(tang0):
                tang0 = None
                if self.aim_mem is not None:
                    try:
                        tang0 = float(np.asarray(self.aim_mem["aim"], float)[:2]
                                      @ np.asarray(frame["t"], float)[:2])
                    except Exception:
                        tang0 = None
                if tang0 is None:
                    tang0 = 0.0
                self.log("handle band has no measured tangential offset - hinge "
                         "prior taken from the remembered aim")
            self.fill_hinge(plan, door, body, frame, tang0)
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

    # -- generated tool: aperture admission (trial_w03_p01) ------------------
    def aperture_admit(self, scope, tag):
        """Calibrated aperture admission for THIS close (trial_w03_p01)."""
        self.result.setdefault("admission_calls", 0)
        fingers = self.finger_state()
        if fingers is None:
            self.log("%s: finger telemetry unavailable -> admission not requested"
                     % tag)
            return {"decision": None, "src": "no_telemetry"}
        meas = self.handle_meas if isinstance(self.handle_meas, dict) else None
        center = None
        axis = None
        radius = None
        if meas is not None and getattr(self, "handle_fresh", False):
            try:
                center = flatten_vec(np.asarray(meas["c"], float).reshape(3))
            except Exception:
                center = None
            axis = flatten_vec(meas.get("axis"))
            try:
                radius = float(meas.get("r"))
            except Exception:
                radius = None
            if radius is not None and not (math.isfinite(radius)
                                           and 0.001 <= radius <= 0.06):
                radius = None
        # Only a bar measured in THIS view may be reported as available; an
        # older cloud is reported missing instead of being passed off as now.
        status = "available" if (center is not None and radius is not None) else "missing"
        ins = {"arm": ARM,
               "left_pad_angle_rad": float(fingers[0]),
               "right_pad_angle_rad": float(fingers[1]),
               "closed_limit_rad": CLOSED_LIMIT_RAD,
               "open_limit_rad": OPEN_LIMIT_RAD,
               "finger_telemetry_resolution_rad": None,
               "measurement_timestamp_s": None,
               "handle_center_m": center,
               "bar_axis_unit": axis,
               "bar_radius_m": radius,
               "bar_radius_sigma_m": None,
               "bar_observation_gap_calls": None,
               "bar_observation_status": status,
               "bar_track_id": HANDLE_TRACK_ID if status == "available" else None,
               "expected_bar_track_id": HANDLE_TRACK_ID,
               "calibration_id": None,
               "calibration_timestamp_s": None,
               "calibration_samples_rad_m": None,
               "commanded_total_aperture_rad": None}
        out = self.gen_call(scope, ADM_ALIAS, ADM_VERSION, ins)
        self.result["admission_calls"] = int(self.result.get("admission_calls") or 0) + 1
        if not isinstance(out, dict):
            self.log("%s: aperture admission tool unavailable -> keeping the "
                     "rad-based judgement" % tag)
            return {"decision": None, "src": "refused"}
        dec = out.get("decision")
        if dec not in ("admit", "marginal", "too_narrow", "unknown"):
            dec = None
        need = out.get("required_pad_gap_m")
        try:
            need = None if need is None else float(need)
        except Exception:
            need = None
        gap = out.get("pad_gap_m")
        try:
            gap = None if gap is None else float(gap)
        except Exception:
            gap = None
        rec = {"tag": tag, "decision": dec, "required_gap_m": need,
               "pad_gap_m": gap, "margin_m": out.get("aperture_margin_m"),
               "margin_sigma_m": out.get("aperture_margin_sigma_m"),
               "track_match": out.get("bar_track_match"),
               "calibration_source": out.get("calibration_source"),
               "reason": (out.get("unavailable_reason") or {}).get("aperture_margin_m"),
               "bar_status": status}
        self.result.setdefault("admission", []).append(rec)
        self.log("%s: aperture admission=%s required_gap=%s pad_gap=%s margin=%s "
                 "track_match=%s bar=%s (%s)"
                 % (tag, dec,
                    "n/a" if need is None else "%.4f m" % need,
                    "n/a" if gap is None else "%.4f m" % gap,
                    "n/a" if rec["margin_m"] is None else "%+.4f m" % float(rec["margin_m"]),
                    "n/a" if rec["track_match"] is None else rec["track_match"],
                    status, rec["reason"]))
        return {"decision": dec, "required_pad_gap_m": need, "pad_gap_m": gap,
                "margin_m": out.get("aperture_margin_m"),
                "bar_track_match": out.get("bar_track_match"),
                "src": "measured", "out": out, "rec": rec}

    # -- generated tool: per-step retention (trial_w03_p02) ------------------
    def bar_observation(self, plan):
        """The measured bar of the current view, as trial_w03_p02 wants it.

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
        # The centre/radius sigmas are not published by the public pose tool,
        # so they are null (unmeasured) rather than a fabricated 0.0.
        return {"center_m": c, "axis_unit": ax, "radius_m": rad,
                "center_sigma_m": None, "radius_sigma_m": None,
                "track_id": HANDLE_TRACK_ID}

    def retention_state(self, scope, tag, plan):
        """Measured retention from trial_w03_p02 for one control step.

        Returns ``{"cls": engaged|sliding_out|escaped|unloaded|unknown}``.  The
        tool classifies the pair (this sample, the previous sample) from the
        MEASURED pad angles plus the measured bar geometry, so ``engaged`` is
        reachable without any per-pad contact telemetry.  The public Lift2 API
        exposes no contact channel and no capture timestamp, so those fields
        stay null and the tool reports its ``basis`` instead of being handed a
        guess.
        """
        self.result.setdefault("retention_calls", 0)
        fingers = self.finger_state()
        if fingers is None:
            self.log("%s: finger telemetry unavailable -> retention unknown" % tag)
            return {"cls": "unknown", "src": "no_telemetry"}
        pos = None
        quat = None
        tcp = self.call("tcp-ret", "get_current_eef_pose", ARM)
        if tcp is not None:
            try:
                pos = flatten_vec(np.asarray(tcp[0], float).reshape(3))
                # A quaternion is a 4-vector and flatten_vec only accepts
                # 3-vectors, so the measured orientation is converted here
                # explicitly instead of being dropped to null (a null
                # quaternion would hide the whole geometric escape branch).
                q4 = np.asarray(tcp[1], float).reshape(-1)
                quat = ([float(x) for x in q4]
                        if q4.shape == (4,) and bool(np.all(np.isfinite(q4)))
                        else None)
            except Exception:
                pos, quat = None, None
        sample = {"pad_a_angle_rad": float(fingers[0]),
                  "pad_b_angle_rad": float(fingers[1]),
                  "pad_a_contact": None,
                  "pad_b_contact": None,
                  "tcp_position_m": pos,
                  "tcp_quaternion_xyzw": quat,
                  "tcp_position_sigma_m": None,
                  "timestamp_s": None,
                  "bar_observation_time_s": None,
                  "bar_observation": self.bar_observation(plan)}
        ins = {"arm": ARM,
               "pad_limits_rad": {"closed_rad": CLOSED_LIMIT_RAD,
                                  "open_rad": OPEN_LIMIT_RAD,
                                  "aperture_resolution_rad": None},
               "pad_gap_calibration_m_per_rad": {"pad_a": None, "pad_b": None},
               "commanded_pad_aperture_rad": {"pad_a": None, "pad_b": None},
               "sampled": sample,
               "previous": getattr(self, "ret_prev", None)}
        out = self.gen_call(scope, RET2_ALIAS, RET2_VERSION, ins)
        self.ret_prev = sample
        self.result["retention_calls"] = int(self.result.get("retention_calls") or 0) + 1
        if not isinstance(out, dict):
            self.log("%s: retention tool unavailable -> retention unknown" % tag)
            return {"cls": "unknown", "src": "refused"}
        state = out.get("state")
        if state not in ("engaged", "sliding", "escaped", "unloaded", "unknown"):
            state = "unknown"
        # The drag loop's own vocabulary: sliding re-seats NOW, escaped stops the
        # drag for a re-seat, unloaded stops it without claiming an escape (the
        # loss was not evidenced), engaged keeps the bite, and unknown keeps the
        # bite too - an unknown state is never read as retention or as contact.
        cls = {"engaged": "engaged", "sliding": "sliding_out",
               "escaped": "escaped", "unloaded": "unloaded",
               "unknown": "unknown"}[state]
        reason = out.get("state_reason")
        basis = out.get("basis")
        margin = out.get("aperture_margin_m")
        esc = out.get("escape_margin_m")
        perp = out.get("bar_offset_perp_axis_m")
        count = out.get("obstructed_pad_count")
        self.result.setdefault("retention", []).append(
            {"tag": tag, "state": state, "reason": reason, "basis": basis,
             "obstructed_pads": count, "margin_m": margin,
             "escape_margin_m": esc, "perp_axis_m": perp,
             "track_consistent": out.get("track_consistent")})
        self.log("%s: retention=%s%s basis=%s obstructed_pads=%s margin_m=%s "
                 "escape_m=%s perp_axis=%s"
                 % (tag, state, "" if reason is None else " (%s)" % reason,
                    "n/a" if basis is None else basis,
                    "n/a" if count is None else count,
                    "n/a" if margin is None else "%+.4f m" % float(margin),
                    "n/a" if esc is None else "%+.4f m" % float(esc),
                    "n/a" if perp is None else "%+.4f m" % float(perp)))
        return {"cls": cls, "state": state, "src": "measured", "out": out,
                "reason": reason, "basis": basis, "escape_margin_m": esc,
                "bar_offset_perp_axis_m": perp}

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
            self.acquire_handle(tag + "-nudge:handle")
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
                    self.acquire_handle(tag + "-t2:handle")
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
            closed = self.call("close", "close_gripper", ARM)
            inhand = self.call("inhand", "check_object_in_hand", ARM)
            hold = self.hold_state(scope, tag + "-hold%d" % (k + 1))
            width = self.hold_width(hold)
            cls = hold.get("cls")
            adm = self.aperture_admit(scope, "%s-adm%d" % (tag, k + 1))
            adec = adm.get("decision")
            need = adm.get("required_pad_gap_m")
            if cls == "held" and adec == "too_narrow":
                self.log("%s: close %d measured aperture is at or below the "
                         "measured bar cross-section%s - re-seating instead of "
                         "pulling"
                         % (tag, k + 1, "" if need is None else
                            " (the bar needs %.3f m of daylight)" % float(need)))
                cls = "too_narrow"
            elif cls == "held" and adec == "marginal":
                self.log("%s: close %d metre clearance%s is positive but not "
                         "established beyond its own uncertainty - opening the "
                         "pads and re-seating instead of treating it as a fit"
                         % (tag, k + 1, "" if need is None else
                            " against %.3f m" % float(need)))
                cls = "marginal"
            elif cls == "held" and adec == "admit":
                self.log("%s: close %d admitted - the measured pad gap clears "
                         "the measured bar cross-section%s"
                         % (tag, k + 1, "" if need is None else
                            " (needs >= %.3f m)" % float(need)))
            elif cls == "held":
                # unknown: the metric test could not be performed (no public jaw
                # calibration).  Keep the rad-based bar-thickness rule below; a
                # missing calibration is never read as a pass.
                self.log("%s: close %d aperture admission unknown (%s) - keeping "
                         "the rad-based bar-thickness judgement"
                         % (tag, k + 1, adm.get("rec", {}).get("reason")))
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
                               "admission": adec,
                               "required_gap_m": need,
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
            # measured retention of THIS step (trial_w03_p02): escaped means no
            # pad obstructs the bar any more after a measured obstruction and
            # sliding means the aperture fell while the hand travelled - both
            # have to re-seat instead of dragging the pinch further; unloaded
            # means nothing sits between the pads yet no obstruction was ever
            # measured, so the drag stops but this is NOT an escape; engaged
            # keeps the bite and unknown keeps it too (unknown is not retention).
            try:
                keep = self.retention_state(scope, "%s-ret%d" % (tag, step + 1), plan)
            except Exception as exc:
                self.log("%s: retention call failed (%r) - keeping the bite"
                         % (tag, exc))
                keep = {"cls": "unknown", "src": "error"}
            kc = keep.get("cls")
            if kc == "escaped":
                self.log("%s: measured retention escaped - no pad obstructs the "
                         "bar any more after a measured obstruction, so the bar is "
                         "out of the jaws; stopping the drag for a re-seat" % tag)
                grip = "escaped"
                break
            if kc == "unloaded":
                self.log("%s: measured retention unloaded - both pads sit at a "
                         "stroke end with no prior-obstruction evidence, so nothing "
                         "is between them, but the loss is not reported as an "
                         "escape; stopping the drag so the next attempt can re-seat"
                         % tag)
                grip = "unloaded"
                break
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
                self.acquire_handle(tag + ":handle")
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
    try:
        return policy.run()
    except Exception as exc:
        # An unexpected bookkeeping error must not throw away a door that is
        # already pulled open (or a pinch that is still holding it): report the
        # measured state and the terminal, and leave the gripper as it is.
        policy.log("run() raised %r - reporting the state measured so far" % (exc,))
        try:
            result = policy.result
            result["error"] = repr(exc)
            result.setdefault("banked_deg", 0.0)
            result["elapsed_s"] = round(policy.elapsed(), 1)
            result["halted"] = bool(policy.halt)
            return result
        except Exception:
            return {"program": CFG.get("name"), "error": repr(exc)}

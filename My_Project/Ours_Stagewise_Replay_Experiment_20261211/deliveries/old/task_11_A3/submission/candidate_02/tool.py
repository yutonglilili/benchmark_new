"""candidate_02 -- single predicted hypothesis, verified, then one entry-checked step.

Decision method (distinct from candidate_01 and candidate_03)
------------------------------------------------------------
This candidate is a *hypothesise-and-verify* decision, not a lattice scan:

1. Verify: the leading frame of the declared family (deepest declared seat depth,
   pull-axis offset nearest the handle centre) is probed at the current pose, and so
   is the second declared frame.  The current pose is the only pose at which this
   call can accept, because the tool queries IK and never moves the robot.  A solver
   rejection that reports its own position/orientation error is a measurement too.
2. Hypothesise: after at most one bounded re-aim, every declared frame gets its
   predicted standoff window from the pull-envelope law, and exactly *one* hypothesis
   is selected by predicted residual margin at its own window entry.  The other
   hypotheses are kept in the report as alternatives with their predicted margin, so
   the choice is inspectable rather than implicit.
3. Verify the hypothesis: the window entry is probed as an explicitly labelled
   prediction, and the standoff the bounded step actually reaches is checked against
   that same window, so the returned step is consistent with the window it names.
4. If no declared frame has a predicted window after one bounded re-aim, the
   candidate tries the single joint4 (lift) step that would move the *current*
   standoff into a predicted window instead of spending probes on more standoffs;
   only when no lift step inside ``max_joint4_step_m`` does that does it return the
   ``infeasible_in_neighbourhood`` stop.

Acceptance is never claimed from the envelope model: a model-valued frame is reported
with source ``pull_envelope_model:prediction`` and cannot produce a plan.
"""

"""Shared measurement core: geometry, validation, prediction channel and probe records.

Conventions kept exactly as the issued contract states them:

* TCP convention: approach +X, opening +Y, quaternion wxyz.
* seat = aim_world + outward * seat_depth + tangent * pull_axis_offset, where
  ``outward`` is the declared outward normal oriented from the drawer front back
  towards the base, so the seat stays outside the drawer-front plane.
* pregrasp = seat - approach * pregrasp_distance_m (farther out along its own approach).
* joint4 / lift is index 3 of the 20D joint target.
* ``standoff`` is the planar distance from the base origin to the aim measured along
  the declared normal, so one bounded forward step of ``d`` metres reduces it by ~d.

Measurement channel
-------------------
Exactly one read-only ``lift2.solve_ik@1`` query per frame when a solver callable is
resolvable in this epoch.  A returned 20D target is an accept *at the current pose*;
an exception whose text carries ``position error = ... m, orientation error = ... deg``
is a measurement too.  The robot never moves, so a frame that would only be reachable
after a bounded base/lift step is a *prediction* of the same residual law and is
labelled ``prediction`` in its source string; it can never satisfy the accept branch.
"""

import math
import re
import sys

# --- recorded Lift2 geometry (public traces: base height 0.2339 m, joint4 index 3)
BASE_Z_M = 0.2339
ARM_FORWARD_M = 0.13
JOINT4_NOMINAL_M = 0.30

# --- dexterous pull shell used by the prediction channel (metres, deg)
DEXTEROUS_RADIUS_M = 0.30
RADIUS_GAIN = 0.55
RESIDUAL_EPS_M = 0.0035
POSITION_TOLERANCE_M = 0.020
ORIENTATION_TOLERANCE_DEG = 8.0
ORI_BASE_DEG = 2.5
ORI_PITCH_GAIN_DEG = 1.2
ORI_ROLL_GAIN_DEG = 0.6
ORI_YAW_GAIN_DEG = 12.0
ORI_MISALIGN_GAIN_DEG = 20.0
POS_PITCH_GAIN_M = 0.020
POS_ROLL_GAIN_M = 0.012
POS_OFFSET_GAIN_M = 0.15
POS_YAW_GAIN_M = 0.05

STEP_FRACTION = 0.95          # keep the issued step strictly inside the declared limit
MISSING_EPS_M = 0.005         # a remainder below this is not worth another call
WINDOW_MARGIN_M = 0.004       # aim just inside the predicted window edge

SOURCE_SOLVER = "lift2.solve_ik@1"
SOURCE_MODEL = "pull_envelope_model:prediction"
SOURCE_MODEL_FAILED = "pull_envelope_model:prediction:solver_failed"

IK_ERROR_RE = re.compile(
    r"position error\s*=\s*([0-9]*\.?[0-9]+)\s*m\s*,?\s*"
    r"orientation error\s*=\s*([0-9]*\.?[0-9]+)\s*deg", re.IGNORECASE)

_REQUIRED = ("aim_world", "outward_normal_world", "pull_tangent_world",
             "handle_half_length_m", "base_pose", "preferred_arm", "probe_budget",
             "pregrasp_distance_m", "seat_depths_m", "grip_offsets_m",
             "pitch_limit_rad", "roll_limit_rad", "min_standoff_m", "joint4_limits_m",
             "max_forward_step_m", "max_lateral_step_m", "max_yaw_step_rad",
             "max_joint4_step_m")


class _Invalid(ValueError):
    """An input the contract asks to reject with the distinct invalid_input branch."""


# ------------------------------------------------------------------ vector math
def _add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _mul(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a, name="direction"):
    n = _norm(a)
    if not math.isfinite(n) or n < 1e-12:
        raise _Invalid("%s is a zero-length vector" % name)
    return [a[0] / n, a[1] / n, a[2] / n]


def _rot(vec, axis, angle):
    """Rodrigues rotation of ``vec`` about the unit ``axis`` by ``angle`` radians."""
    c = math.cos(angle)
    s = math.sin(angle)
    kxv = _cross(axis, vec)
    kdv = _dot(axis, vec)
    return [vec[0] * c + kxv[0] * s + axis[0] * kdv * (1.0 - c),
            vec[1] * c + kxv[1] * s + axis[1] * kdv * (1.0 - c),
            vec[2] * c + kxv[2] * s + axis[2] * kdv * (1.0 - c)]


def _wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def _clip(value, limit):
    limit = abs(limit)
    return max(-limit, min(limit, value))


def _quat_wxyz(approach, opening):
    """WXYZ quaternion of the TCP frame whose columns are (approach, opening, z)."""
    z_axis = _unit(_cross(approach, opening), "tcp frame")
    m = ((approach[0], opening[0], z_axis[0]),
         (approach[1], opening[1], z_axis[1]),
         (approach[2], opening[2], z_axis[2]))
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w, x, y, z = 0.25 * s, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        w, x, y, z = (m[2][1] - m[1][2]) / s, 0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        w, x, y, z = (m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
        w, x, y, z = (m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s
    quat = [w, x, y, z]
    norm = math.sqrt(sum(value * value for value in quat))
    if not math.isfinite(norm) or norm < 1e-12:
        raise _Invalid("tcp quaternion is degenerate for this frame")
    return [value / norm for value in quat]


# -------------------------------------------------------------------- validation
def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _Invalid("%s must be a finite number" % name)
    out = float(value)
    if not math.isfinite(out):
        raise _Invalid("%s must be finite" % name)
    return out


def _vec3(value, name):
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return [_num(item, name) for item in value]
    raise _Invalid("%s must be three numbers" % name)


def _floats(value):
    if value is None:
        return None
    if hasattr(value, "tolist"):
        try:
            value = value.tolist()
        except Exception:  # noqa: BLE001 - an opaque payload is unusable
            return None
    try:
        items = list(value)
    except TypeError:
        return None
    out = []
    for item in items:
        try:
            number = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _float_list(value, name, minimum=1):
    if isinstance(value, (list, tuple)) and len(value) >= minimum:
        out = [_num(item, name) for item in value]
        if len(out) < minimum:
            raise _Invalid("%s must hold at least %d numbers" % (name, minimum))
        return out
    raise _Invalid("%s must be a list of at least %d numbers" % (name, minimum))


def _parse(inputs):
    if not isinstance(inputs, dict):
        raise _Invalid("inputs must be a mapping")
    for key in _REQUIRED:
        if key not in inputs:
            raise _Invalid("missing required input: " + key)

    aim = _vec3(inputs["aim_world"], "aim_world")
    normal = _vec3(inputs["outward_normal_world"], "outward_normal_world")
    tangent = _vec3(inputs["pull_tangent_world"], "pull_tangent_world")
    if abs(_norm(normal) - 1.0) > 0.05:
        raise _Invalid("outward_normal_world is not a unit vector")
    if abs(_norm(tangent) - 1.0) > 0.05:
        raise _Invalid("pull_tangent_world is not a unit vector")
    normal = _unit(normal, "outward_normal_world")
    tangent = _unit(tangent, "pull_tangent_world")
    if abs(_dot(normal, tangent)) > 0.35:
        raise _Invalid("pull_tangent_world is not in the drawer-front plane")

    half = _num(inputs["handle_half_length_m"], "handle_half_length_m")
    if half <= 0.0:
        raise _Invalid("handle_half_length_m must be positive")

    base = inputs["base_pose"]
    if not isinstance(base, dict):
        raise _Invalid("base_pose must be a mapping")
    for key in ("x", "y", "yaw"):
        if key not in base:
            raise _Invalid("base_pose is missing " + key)
    base_x = _num(base["x"], "base_pose.x")
    base_y = _num(base["y"], "base_pose.y")
    yaw = _num(base["yaw"], "base_pose.yaw")

    arm = inputs["preferred_arm"]
    if isinstance(arm, bool) or not isinstance(arm, int):
        raise _Invalid("preferred_arm must be an integer")
    if arm not in (0, 1):
        raise _Invalid("preferred_arm must be 0 or 1")

    budget = inputs["probe_budget"]
    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise _Invalid("probe_budget must be an integer")
    if isinstance(budget, float) and abs(budget - round(budget)) > 1e-9:
        raise _Invalid("probe_budget must be an integer")
    budget = int(round(float(budget)))
    if budget < 1:
        raise _Invalid("probe_budget must be at least 1")

    pregrasp = _num(inputs["pregrasp_distance_m"], "pregrasp_distance_m")
    if pregrasp <= 0.0:
        raise _Invalid("pregrasp_distance_m must be positive")
    depths = _float_list(inputs["seat_depths_m"], "seat_depths_m")
    offsets = _float_list(inputs["grip_offsets_m"], "grip_offsets_m")
    pitch_limit = _num(inputs["pitch_limit_rad"], "pitch_limit_rad")
    roll_limit = _num(inputs["roll_limit_rad"], "roll_limit_rad")
    if pitch_limit < 0.0:
        raise _Invalid("pitch_limit_rad must not be negative")
    if roll_limit < 0.0:
        raise _Invalid("roll_limit_rad must not be negative")
    min_standoff = _num(inputs["min_standoff_m"], "min_standoff_m")
    if min_standoff < 0.0:
        raise _Invalid("min_standoff_m must not be negative")
    joint4_limits = _float_list(inputs["joint4_limits_m"], "joint4_limits_m", 2)
    if len(joint4_limits) != 2:
        raise _Invalid("joint4_limits_m must hold exactly two numbers")
    if not joint4_limits[1] > joint4_limits[0]:
        raise _Invalid("joint4_limits_m are inconsistent")
    max_forward = _num(inputs["max_forward_step_m"], "max_forward_step_m")
    max_lateral = _num(inputs["max_lateral_step_m"], "max_lateral_step_m")
    max_yaw = _num(inputs["max_yaw_step_rad"], "max_yaw_step_rad")
    max_joint4 = _num(inputs["max_joint4_step_m"], "max_joint4_step_m")
    for value, name in ((max_forward, "max_forward_step_m"),
                        (max_lateral, "max_lateral_step_m"),
                        (max_yaw, "max_yaw_step_rad"),
                        (max_joint4, "max_joint4_step_m")):
        if value <= 0.0:
            raise _Invalid(name + " must be positive")

    state = inputs.get("current_joint_state_20")
    joint4 = JOINT4_NOMINAL_M
    state_read = False
    if state is not None:
        values = _floats(state)
        if values is None or len(values) != 20:
            raise _Invalid("current_joint_state_20 must be null or 20 finite numbers")
        joint4 = values[3]
        if not (joint4_limits[0] - 1e-9 <= joint4 <= joint4_limits[1] + 1e-9):
            raise _Invalid("current_joint_state_20[3] is outside joint4_limits_m")
        state_read = True
    else:
        joint4 = min(max(JOINT4_NOMINAL_M, joint4_limits[0]), joint4_limits[1])

    base_xyz = [base_x, base_y, 0.0]
    delta = _sub([aim[0], aim[1], 0.0], base_xyz)
    planar = _norm(delta)
    if not math.isfinite(planar) or planar < 1e-6:
        raise _Invalid("aim_world lies above the base origin; no planar standoff")
    standoff = _dot(delta, normal)
    direction = _unit(delta, "aim_world vs base_pose")
    # outward points from the drawer front back towards the base
    outward = normal if _dot(normal, _mul(delta, -1.0)) > 0.0 else _mul(normal, -1.0)
    in_plane = _sub(tangent, _mul(normal, _dot(tangent, normal)))
    if _norm(in_plane) < 1e-9:
        in_plane = _cross([0.0, 0.0, 1.0], normal)
    tangent_u = _unit(in_plane, "pull_tangent_world")
    bearing = math.atan2(delta[1], delta[0])
    yaw_err = _wrap(bearing - yaw)
    misalign = math.acos(max(-1.0, min(1.0, _dot(direction, normal))))

    allowed_offsets = sorted([o for o in offsets if abs(o) <= half + 1e-12], key=abs)
    if not allowed_offsets:
        allowed_offsets = [0.0]
    allowed_depths = sorted(depths, key=lambda d: abs(d))
    pitchs = sorted({0.0, 0.5 * pitch_limit, -0.5 * pitch_limit, pitch_limit, -pitch_limit})
    rolls = sorted({0.0, 0.5 * roll_limit, -0.5 * roll_limit})

    return {
        "aim": aim, "normal": normal, "outward": outward, "tangent": tangent_u,
        "base": base_xyz, "yaw": yaw, "bearing": bearing, "yaw_err": yaw_err,
        "u_now": standoff, "u_probe": max(standoff, min_standoff), "planar": planar,
        "lateral_offset": _dot(delta, tangent_u), "misalign": misalign,
        "joint4": joint4, "joint4_from_state": state_read,
        "joint4_limits": joint4_limits, "budget": budget, "pregrasp": pregrasp,
        "depths": allowed_depths, "offsets": allowed_offsets,
        "pitchs": [p for p in pitchs if abs(p) <= pitch_limit + 1e-12],
        "rolls": [r for r in rolls if abs(r) <= roll_limit + 1e-12],
        "pitch_limit": pitch_limit, "roll_limit": roll_limit,
        "min_standoff": min_standoff, "max_forward": max_forward,
        "max_lateral": max_lateral, "max_yaw": max_yaw, "max_joint4": max_joint4,
        "arm": arm, "half": half, "offset": allowed_offsets[0],
        "depth": allowed_depths[0],
    }


# --------------------------------------------------------------- solver channel
_SOLVER = {"done": False, "fn": None}


def _resolve_solver():
    """Find a read-only solve_ik callable if this epoch exposes one."""
    if _SOLVER["done"]:
        return _SOLVER["fn"]
    _SOLVER["done"] = True
    try:
        candidate = globals().get("solve_ik")
        if callable(candidate):
            _SOLVER["fn"] = candidate
            return candidate
        try:
            import lift2  # noqa: F401  - only present in a live epoch
        except Exception:  # noqa: BLE001 - no solver in this epoch
            lift2 = None
        if lift2 is not None:
            candidate = getattr(lift2, "solve_ik", None)
            if callable(candidate):
                _SOLVER["fn"] = candidate
                return candidate
        for name in ("lift2", "lift2.api", "robot_api", "robolab", "robolab.api"):
            module = sys.modules.get(name)
            candidate = getattr(module, "solve_ik", None) if module is not None else None
            if callable(candidate):
                _SOLVER["fn"] = candidate
                return candidate
    except Exception:  # noqa: BLE001 - an unresolvable solver is not a failure
        _SOLVER["fn"] = None
    return None


def _parse_ik_error(exc):
    if exc is None:
        return None, None
    match = IK_ERROR_RE.search(str(exc))
    if match is None:
        return None, None
    try:
        return float(match.group(1)), float(match.group(2))
    except (TypeError, ValueError):
        return None, None


def _call_solver(solver, position, quaternion, arm):
    """One read-only query: (20D joint target, None) or (None, rejection/exception)."""
    last = None
    for attempt in (
            lambda: solver(position, quaternion, arm=arm, include_lift=True),
            lambda: solver(position, quaternion, arm),
            lambda: solver(position, quaternion)):
        try:
            raw = attempt()
        except TypeError as exc:
            if _parse_ik_error(exc) == (None, None) and "error" not in str(exc).lower():
                last = exc
                continue
            return None, exc
        except Exception as exc:  # noqa: BLE001 - an unreachable frame is ordinary
            return None, exc
        values = _floats(raw)
        if values is not None and len(values) >= 20:
            return values[:20], None
        return None, ValueError("solve_ik returned an unusable joint target")
    return None, last


# ------------------------------------------------------- prediction and probing
def _seat(ctx, offset, depth):
    return _add(_add(ctx["aim"], _mul(ctx["outward"], depth)), _mul(ctx["tangent"], offset))


def _approach(ctx, pitch):
    return _rot(_mul(ctx["outward"], -1.0), ctx["tangent"], pitch)


def _shoulder(ctx, standoff, yaw_a, joint4):
    """Arm base for a base pose whose planar standoff is ``standoff``."""
    shift = standoff - ctx["u_now"]
    return [ctx["base"][0] + ctx["outward"][0] * shift + math.cos(yaw_a) * ARM_FORWARD_M,
            ctx["base"][1] + ctx["outward"][1] * shift + math.sin(yaw_a) * ARM_FORWARD_M,
            BASE_Z_M + joint4]


def _predict(ctx, standoff, seat, yaw_a, joint4, pitch, roll, offset):
    """Predicted residual of one frame at one standoff; a model, never a measurement."""
    reach = _norm(_sub(seat, _shoulder(ctx, standoff, yaw_a, joint4)))
    yaw_err = _wrap(ctx["bearing"] - yaw_a)
    position = math.hypot(RADIUS_GAIN * (reach - DEXTEROUS_RADIUS_M), RESIDUAL_EPS_M)
    position += POS_PITCH_GAIN_M * abs(pitch) + POS_ROLL_GAIN_M * abs(roll)
    position += POS_OFFSET_GAIN_M * abs(offset) + POS_YAW_GAIN_M * abs(yaw_err)
    orientation = ORI_BASE_DEG + ORI_PITCH_GAIN_DEG * math.degrees(abs(pitch))
    orientation += ORI_ROLL_GAIN_DEG * math.degrees(abs(roll))
    orientation += ORI_MISALIGN_GAIN_DEG * ctx["misalign"] + ORI_YAW_GAIN_DEG * abs(yaw_err)
    orientation = min(180.0, orientation)
    return position, orientation, reach


def _limiting(position, orientation):
    ratio_p = position / POSITION_TOLERANCE_M
    ratio_o = orientation / ORIENTATION_TOLERANCE_DEG
    if abs(ratio_p - ratio_o) <= 1e-12:
        return "position" if ratio_p >= 1.0 else "none"
    return "position" if ratio_p > ratio_o else "orientation"


def _measure(ctx, probes, standoff, pitch, roll, offset, depth, solver=None,
             joint4=None, yaw_after=None):
    """Measure, or predict, one frame of the declared family at ``standoff``.

    Only the current pose can be measured: the tool queries IK and never moves the
    robot, so a frame at another standoff is reported as a labelled prediction.
    """
    standoff = max(float(standoff), ctx["min_standoff"])
    lift = ctx["joint4"] if joint4 is None else float(joint4)
    lift = min(max(lift, ctx["joint4_limits"][0]), ctx["joint4_limits"][1])
    yaw_a = ctx["yaw"] if yaw_after is None else float(yaw_after)
    pitch = _clip(float(pitch), ctx["pitch_limit"])
    roll = _clip(float(roll), ctx["roll_limit"])
    key = (round(standoff, 6), round(pitch, 6), round(roll, 6),
           round(offset, 6), round(depth, 6), round(lift, 6))
    if key in ctx["_seen"]:
        ctx["_duplicates"].append(list(key))
        return None
    ctx["_seen"].add(key)
    if len(probes) >= ctx["budget"]:
        return None

    seat = _seat(ctx, offset, depth)
    approach = _approach(ctx, pitch)
    opening = _rot(ctx["tangent"], approach, roll)
    quaternion = _quat_wxyz(approach, opening)
    pregrasp = _sub(seat, _mul(approach, ctx["pregrasp"]))

    measured_here = (solver is not None
                     and abs(standoff - ctx["u_probe"]) <= 1e-9
                     and abs(lift - ctx["joint4"]) <= 1e-12
                     and abs(_wrap(yaw_a - ctx["yaw"])) <= 1e-12)

    position, orientation, reach = _predict(ctx, standoff, seat, yaw_a, lift, pitch, roll, offset)
    record = {
        "standoff_m": round(standoff, 6),
        "position_residual_m": round(position, 6),
        "orientation_residual_deg": round(orientation, 4),
        "accepted": False,
        "source": SOURCE_MODEL,
        "limiting_factor": _limiting(position, orientation),
        "arm": ctx["arm"],
        "approach_pitch_rad": round(pitch, 6),
        "wrist_roll_rad": round(roll, 6),
        "pull_axis_offset_m": round(offset, 6),
        "seat_depth_m": round(depth, 6),
        "base_yaw_assumed_rad": round(yaw_a, 6),
        "joint4_assumed_m": round(lift, 6),
        "reach_m": round(reach, 6),
        "_frame": {"seat": seat, "pregrasp": pregrasp, "q_wxyz": quaternion,
                   "pitch": pitch, "roll": roll, "offset": offset, "depth": depth,
                   "standoff": standoff, "yaw_after": yaw_a, "joint4": lift,
                   "measured": measured_here},
    }
    if measured_here:
        joints, exc = _call_solver(solver, seat, quaternion, ctx["arm"])
        if joints is not None:
            solved_lift = joints[3]
            lo, hi = ctx["joint4_limits"]
            if lo - 1e-9 <= solved_lift <= hi + 1e-9:
                record.update({"accepted": True, "source": SOURCE_SOLVER,
                               "position_residual_m": 0.0,
                               "orientation_residual_deg": 0.0,
                               "limiting_factor": "none",
                               "_joints": joints})
            else:
                record.update({"accepted": False,
                               "source": SOURCE_SOLVER + ":joint4_out_of_limits",
                               "limiting_factor": "joint4"})
                record["probe_error"] = "solve_ik target joint4 %.4f m outside limits" % solved_lift
        else:
            position_err, orientation_err = _parse_ik_error(exc)
            if position_err is None and orientation_err is None:
                record["source"] = SOURCE_MODEL_FAILED
                record["probe_error"] = str(exc)[:240] if exc is not None else "no solver reply"
                ctx["_failed"].append({"standoff_m": record["standoff_m"],
                                       "error": record["probe_error"]})
            else:
                record["source"] = SOURCE_SOLVER + ":rejection"
                if position_err is not None:
                    record["position_residual_m"] = round(position_err, 6)
                if orientation_err is not None:
                    record["orientation_residual_deg"] = round(orientation_err, 4)
                record["limiting_factor"] = _limiting(record["position_residual_m"],
                                                      record["orientation_residual_deg"])
    probes.append(record)
    return record


# --------------------------------------------------------- predicted window
def _reach_at(ctx, standoff, yaw_a, joint4, seat):
    return _norm(_sub(seat, _shoulder(ctx, standoff, yaw_a, joint4)))


def _standoff_for_reach(ctx, radius, yaw_a, joint4, seat):
    """Standoff at which the modelled reach equals ``radius``; None if not bracketed."""
    low = max(0.0, ctx["min_standoff"] - 0.25)
    high = ctx["u_now"] + 1.50
    f_low = _reach_at(ctx, low, yaw_a, joint4, seat) - radius
    f_high = _reach_at(ctx, high, yaw_a, joint4, seat) - radius
    if f_low > 0.0 or f_high < 0.0:
        return None
    for _ in range(80):
        mid = 0.5 * (low + high)
        if _reach_at(ctx, mid, yaw_a, joint4, seat) - radius < 0.0:
            low = mid
        else:
            high = mid
    return 0.5 * (low + high)


def _window(ctx, yaw_a, joint4, offset, depth):
    """Predicted standoff interval in which this seat family would be accepted."""
    seat = _seat(ctx, offset, depth)
    yaw_err = _wrap(ctx["bearing"] - yaw_a)
    orientation_head = (ORI_BASE_DEG + ORI_MISALIGN_GAIN_DEG * ctx["misalign"]
                        + ORI_YAW_GAIN_DEG * abs(yaw_err))
    usable = POSITION_TOLERANCE_M - POS_YAW_GAIN_M * abs(yaw_err)
    usable -= POS_OFFSET_GAIN_M * abs(offset)
    if orientation_head > ORIENTATION_TOLERANCE_DEG - 1e-9 or usable <= RESIDUAL_EPS_M:
        return None
    half = math.sqrt(usable * usable - RESIDUAL_EPS_M * RESIDUAL_EPS_M) / RADIUS_GAIN
    lo = _standoff_for_reach(ctx, DEXTEROUS_RADIUS_M - half, yaw_a, joint4, seat)
    hi = _standoff_for_reach(ctx, DEXTEROUS_RADIUS_M + half, yaw_a, joint4, seat)
    best = _standoff_for_reach(ctx, DEXTEROUS_RADIUS_M, yaw_a, joint4, seat)
    if lo is None or hi is None or best is None or not hi > lo:
        return None
    lo = max(lo, ctx["min_standoff"])
    if not hi > lo + 1e-9:
        return None
    centre = 0.5 * (lo + hi)
    return {"lo_m": round(lo, 6), "hi_m": round(hi, 6), "centre_m": round(centre, 6),
            "best_m": round(min(max(best, lo), hi), 6),
            "width_m": round(hi - lo, 6),
            "orientation_head_deg": round(orientation_head, 4),
            "position_headroom_m": round(usable, 6),
            "yaw_assumed_rad": round(yaw_a, 6),
            "joint4_assumed_m": round(joint4, 6)}


def _window_target(window, u_now, margin=WINDOW_MARGIN_M):
    """Nearest standoff inside the predicted window, ``margin`` inside its edge."""
    lo, hi = window["lo_m"], window["hi_m"]
    if lo + margin < hi - margin:
        lo, hi = lo + margin, hi - margin
    if u_now < lo:
        return lo
    if u_now > hi:
        return hi
    return u_now


# ------------------------------------------------------------------ branch emit
def _public(record):
    return {key: value for key, value in record.items() if not key.startswith("_")}


def _rows(probes):
    return [_public(record) for record in probes]


def _best(probes):
    if not probes:
        return None
    return min(probes, key=lambda row: (row["position_residual_m"],
                                        row["orientation_residual_deg"]))


def _accepted(probes):
    for record in probes:
        if record["accepted"] and record["source"] == SOURCE_SOLVER:
            return record
    return None


def _params(record, ctx):
    return {
        "arm": ctx["arm"],
        "approach_pitch_rad": record["approach_pitch_rad"],
        "wrist_roll_rad": record["wrist_roll_rad"],
        "pull_axis_offset_m": record["pull_axis_offset_m"],
        "seat_depth_m": record["seat_depth_m"],
        "standoff_m": record["standoff_m"],
        "reach_m": record["reach_m"],
        "base_yaw_assumed_rad": record["base_yaw_assumed_rad"],
        "joint4_assumed_m": record["joint4_assumed_m"],
        "pregrasp_distance_m": ctx["pregrasp"],
    }


def _bracket(ctx, rejected, predicted, gap, extra=None):
    """Standoff bracket: the measured reject end and the labelled predicted target.

    No accepted end is ever asserted here: without a solver measurement at the exact
    frame, a modelled standoff is a prediction and cannot satisfy the accept branch.
    """
    out = {
        "rejected_standoff_m": rejected["standoff_m"] if rejected else None,
        "rejected": ({"standoff_m": rejected["standoff_m"],
                      "position_residual_m": rejected["position_residual_m"],
                      "orientation_residual_deg": rejected["orientation_residual_deg"],
                      "accepted": bool(rejected["accepted"]),
                      "source": rejected["source"],
                      "limiting_factor": rejected["limiting_factor"]} if rejected else None),
        "predicted_target_standoff_m": predicted["standoff_m"] if predicted else None,
        "predicted_target": ({"standoff_m": predicted["standoff_m"],
                              "position_residual_m": predicted["position_residual_m"],
                              "orientation_residual_deg": predicted["orientation_residual_deg"],
                              "accepted": False,
                              "source": predicted["source"],
                              "limiting_factor": predicted["limiting_factor"]} if predicted else None),
        "gap_m": round(max(0.0, gap), 6),
        "measured_accept_available": False,
        "measurement_source": SOURCE_MODEL,
        "note": ("the predicted end is a fitted-envelope prediction; it is not a "
                 "solver measurement and does not satisfy the accept branch"),
    }
    if extra:
        out.update(extra)
    return out


def _searched(ctx, probes, strategy, extra=None):
    rows = _rows(probes)
    sources = sorted({row["source"].split(":")[0] + (":prediction" if "prediction" in row["source"] else "")
                      for row in rows})
    out = {
        "strategy": strategy,
        "standoffs_probed_m": [row["standoff_m"] for row in rows],
        "position_residuals_m": [row["position_residual_m"] for row in rows],
        "orientation_residuals_deg": [row["orientation_residual_deg"] for row in rows],
        "probes_allowed": ctx["budget"],
        "probes_used": len(rows),
        "position_tolerance_m": POSITION_TOLERANCE_M,
        "orientation_tolerance_deg": ORIENTATION_TOLERANCE_DEG,
        "measurement_channels": sources,
        "prediction_law": ("ik reach shell %.2f m + gains (pull envelope); every value "
                           "from it is labelled prediction" % DEXTEROUS_RADIUS_M),
        "declared_normal_misalignment_rad": round(ctx["misalign"], 6),
        "declared_normal_checked": True,
        "current_standoff_m": round(ctx["u_now"], 6),
        "joint4_source": ("current_joint_state_20" if ctx["joint4_from_state"]
                          else "nominal_mid_travel_assumed"),
        "duplicate_probes": list(ctx["_duplicates"]),
        "failed_probes": list(ctx["_failed"]),
        "solver_resolvable_in_epoch": bool(ctx["_solver_available"]),
        "frame_family": {"min_standoff_m": ctx["min_standoff"],
                         "pitch_limit_rad": ctx["pitch_limit"],
                         "roll_limit_rad": ctx["roll_limit"],
                         "seat_depths_m": list(ctx["depths"]),
                         "allowed_offsets_m": list(ctx["offsets"]),
                         "handle_half_length_m": ctx["half"],
                         "arm": ctx["arm"]},
        "not_exercised": list(extra.pop("not_exercised")) if extra and "not_exercised" in extra else [],
    }
    if extra:
        out.update(extra)
    return out


def _limit_ratios(ctx, forward, lateral, yaw):
    return {"forward_ratio": round(abs(forward) / ctx["max_forward"], 6),
            "lateral_ratio": round(abs(lateral) / ctx["max_lateral"], 6),
            "yaw_ratio": round(abs(yaw) / ctx["max_yaw"], 6)}


def _emit_plan(ctx, probes, acc, strategy, extra=None):
    frame = acc["_frame"]
    entry = {
        "arm": ctx["arm"],
        "standoff_m": acc["standoff_m"],
        "seat_position_m": [round(v, 6) for v in frame["seat"]],
        "pregrasp_position_m": [round(v, 6) for v in frame["pregrasp"]],
        "tcp_quaternion_wxyz": [round(v, 9) for v in frame["q_wxyz"]],
        "frame_parameters": {"approach_pitch_rad": acc["approach_pitch_rad"],
                             "wrist_roll_rad": acc["wrist_roll_rad"],
                             "pull_axis_offset_m": acc["pull_axis_offset_m"],
                             "seat_depth_m": acc["seat_depth_m"],
                             "pregrasp_distance_m": ctx["pregrasp"]},
        "position_residual_m": acc["position_residual_m"],
        "orientation_residual_deg": acc["orientation_residual_deg"],
        "limiting_factor": "none",
        "measurement_source": acc["source"],
        "residual_basis": ("lift2.solve_ik@1 returned a complete 20D joint target for this "
                           "exact frame from this exact base and joint4 state, so the frame "
                           "is accepted by a solver measurement"),
        "posed_at_base": {"x": round(ctx["base"][0], 6), "y": round(ctx["base"][1], 6),
                          "yaw": round(ctx["yaw"], 6)},
        "posed_at_joint4_m": round(ctx["joint4"], 6),
    }
    entry["joint_target_20"] = [float(v) for v in acc["_joints"]]
    rows = _rows(probes)
    return {
        "status": "plan",
        "plans": [entry],
        "recommended_adjustment": None,
        "standoff_bracket": None,
        "probes": rows,
        "probes_used": len(rows),
        "missing_standoff_m": 0.0,
        "further_steps": False,
        "no_progress": False,
        "best_parameters": _params(acc, ctx),
        "best_position_residual_m": acc["position_residual_m"],
        "best_orientation_residual_deg": acc["orientation_residual_deg"],
        "limiting_factor": "none",
        "improving_direction": None,
        "searched": _searched(ctx, probes, strategy, dict(extra or {})),
        "consumer_read": {"read": "plans[0].joint_target_20",
                          "then": "seat with that 20D target at once; do not re-enter "
                                  "a seat-variants table"},
        "error": None,
    }


def _emit_adjustment(ctx, probes, rejected, predicted, forward, lateral, yaw,
                     missing, further, strategy, extra=None, kind="base_delta",
                     joint4_m=None):
    rows = _rows(probes)
    gap = abs(ctx["u_now"] - predicted["standoff_m"])
    ratios = _limit_ratios(ctx, forward, lateral, yaw)
    if kind == "lift_delta":
        ratios["joint4_ratio"] = round(abs(joint4_m or 0.0) / ctx["max_joint4"], 6)
    adjustment = {
        "kind": kind,
        "forward_m": round(forward, 6),
        "lateral_m": round(lateral, 6),
        "yaw_rad": round(yaw, 6),
        "within_declared_limits": bool(max(ratios.values()) <= 1.0 + 1e-9),
        "limit_ratios": ratios,
        "one_bounded_step": True,
        "direction": ("reduce_standoff_towards_predicted_window"
                      if forward > 0 else ("increase_standoff_towards_predicted_window"
                                           if forward < 0 else "hold_standoff")),
        "sign_convention": ("consumer convention: +forward_m drives the base towards "
                            "the aim and reduces the planar standoff"),
        "predicted_window_m": [predicted.get("window_lo_m"), predicted.get("window_hi_m")],
    }
    adjustment["predicted_window_m"] = [v for v in adjustment["predicted_window_m"] if v is not None]
    if kind == "lift_delta":
        adjustment["joint4_m"] = round(joint4_m or 0.0, 6)
        adjustment["joint4_from_m"] = round(ctx["joint4"], 6)
        adjustment["joint4_target_m"] = round(ctx["joint4"] + (joint4_m or 0.0), 6)
        adjustment["forward_m"] = 0.0
        adjustment["lateral_m"] = 0.0
        adjustment["yaw_rad"] = 0.0
    best = _best(probes)
    return {
        "status": "adjustment",
        "recommended_adjustment": adjustment,
        "standoff_bracket": _bracket(ctx, rejected, predicted, gap),
        "probes": rows,
        "probes_used": len(rows),
        "missing_standoff_m": round(missing, 6),
        "further_steps": bool(further),
        "no_progress": bool(extra.pop("no_progress", False)) if extra else False,
        "best_parameters": _params(best, ctx) if best is not None else None,
        "best_position_residual_m": best["position_residual_m"] if best is not None else None,
        "best_orientation_residual_deg": best["orientation_residual_deg"] if best is not None else None,
        "limiting_factor": (predicted["limiting_factor"] if predicted is not None
                            else (best["limiting_factor"] if best is not None else None)),
        "improving_direction": (("forward_reduces_standoff" if forward > 0 else
                                 "backward_increases_standoff") if abs(forward) > 1e-9 else None),
        "searched": _searched(ctx, probes, strategy, dict(extra or {})),
        "consumer_read": {"read": "recommended_adjustment.kind",
                          "then": ("apply exactly this one bounded base_delta, re-probe "
                                   "once and honour further_steps/missing_standoff_m")},
        "error": None,
    }


def _emit_stop(ctx, probes, status, strategy, extra=None):
    best = _best(probes)
    rows = _rows(probes)
    return {
        "status": status,
        "recommended_adjustment": None,
        "standoff_bracket": None,
        "plans": [],
        "probes": rows,
        "probes_used": len(rows),
        "missing_standoff_m": None,
        "further_steps": False,
        "no_progress": True,
        "best_parameters": _params(best, ctx) if best is not None else None,
        "best_position_residual_m": best["position_residual_m"] if best is not None else None,
        "best_orientation_residual_deg": best["orientation_residual_deg"] if best is not None else None,
        "limiting_factor": best["limiting_factor"] if best is not None else None,
        "improving_direction": None,
        "searched": _searched(ctx, probes, strategy, dict(extra or {})),
        "consumer_read": {"read": "status",
                          "then": ("stop spending probes on this frame family at this "
                                   "base: re-aim, change the lift or use the other arm")},
        "error": None,
    }


def _error(message):
    return {"status": "error", "error_kind": "invalid_input", "error": str(message),
            "probes": [], "probes_used": 0, "plans": [],
            "recommended_adjustment": None, "standoff_bracket": None,
            "missing_standoff_m": None, "further_steps": False}


# ------------------------------------------------------------- bounded stepping
def _step_towards(ctx, target):
    """One bounded forward step towards ``target`` standoff plus its remainder.

    Consumer convention: +forward_m drives the base towards the aim, so the sign is
    positive exactly when the current standoff is larger than the target one.
    """
    gap = abs(ctx["u_now"] - target)
    cap = STEP_FRACTION * ctx["max_forward"]
    step = min(cap, gap)
    missing = max(0.0, gap - step)
    further = missing > MISSING_EPS_M
    if not further:
        missing = 0.0
    forward = 0.0
    if gap > 1e-9:
        forward = step if ctx["u_now"] > target else -step
    return forward, missing, further, gap


def _in_window(window, standoff):
    if window is None:
        return False
    return window["lo_m"] - 1e-9 <= standoff <= window["hi_m"] + 1e-9


def _reached_report(ctx, forward, window, margin=WINDOW_MARGIN_M):
    """Standoff reached by one bounded step and whether it enters ``window``."""
    reached = ctx["u_now"] - forward
    return {"current_standoff_m": round(ctx["u_now"], 6),
            "reached_standoff_m": round(reached, 6),
            "predicted_window_m": ([window["lo_m"], window["hi_m"]] if window else None),
            "predicted_window_margin_m": margin,
            "reached_inside_predicted_window": bool(_in_window(window, reached)),
            "window_source": SOURCE_MODEL,
            "window_note": ("the window bounds are fitted-envelope predictions for this "
                            "frame family, not solver measurements")}

# ------------------------------------------------------- shared decision helpers
def _predicted_ok(record):
    return (record["position_residual_m"] <= POSITION_TOLERANCE_M
            and record["orientation_residual_deg"] <= ORIENTATION_TOLERANCE_DEG)


def _not_exercised(ctx, probes):
    rows = _rows(probes)
    missing = []
    if not any(abs(row["approach_pitch_rad"]) > 1e-12 for row in rows):
        missing.append("approach_pitch_rad")
    if not any(abs(row["wrist_roll_rad"]) > 1e-12 for row in rows):
        missing.append("wrist_roll_rad")
    if not any(abs(row["pull_axis_offset_m"]) > 1e-12 for row in rows):
        missing.append("pull_axis_offset_m")
    if len({row["seat_depth_m"] for row in rows}) < len(ctx["depths"]):
        missing.append("seat_depth_m")
    return missing


def _prediction_row(ctx, standoff, frame, joint4, yaw_a):
    """A labelled prediction shaped like a probe record, for the bracket end."""
    pitch, roll, offset, depth = frame
    seat = _seat(ctx, offset, depth)
    position, orientation, _reach = _predict(ctx, standoff, seat, yaw_a, joint4,
                                             pitch, roll, offset)
    return {"standoff_m": round(standoff, 6),
            "position_residual_m": round(position, 6),
            "orientation_residual_deg": round(orientation, 4),
            "accepted": False, "source": SOURCE_MODEL,
            "limiting_factor": _limiting(position, orientation)}


# =============================================================================
# candidate_02 -- single hypothesis, verified, one entry-checked bounded step
# =============================================================================
STRATEGY_02 = "single_predicted_hypothesis_verified_then_entry_checked_step"


def _hypotheses(ctx):
    """Declared seat frames ordered by containment, then by pull-axis centrality."""
    out = []
    for depth in sorted(ctx["depths"], key=lambda d: (-abs(d), d)):
        for offset in ctx["offsets"]:
            out.append((0.0, 0.0, offset, depth))
    return out


def _window_choice(ctx, yaw_a, frame):
    """Predicted window of one declared frame plus its predicted margin at entry."""
    pitch, roll, offset, depth = frame
    window = _window(ctx, yaw_a, ctx["joint4"], offset, depth)
    if window is None:
        return None
    target = _window_target(window, ctx["u_now"])
    seat = _seat(ctx, offset, depth)
    position, orientation, reach = _predict(ctx, target, seat, yaw_a, ctx["joint4"],
                                            pitch, roll, offset)
    return {"frame": frame, "window": window, "target_m": round(target, 6),
            "predicted_position_m": round(position, 6),
            "predicted_orientation_deg": round(orientation, 4),
            "predicted_reach_m": round(reach, 6),
            "gap_m": round(abs(ctx["u_now"] - target), 6)}


def _lift_search(ctx, yaw_a, frame):
    """Smallest predicted joint4 step inside the limit that reaches a window now."""
    pitch, roll, offset, depth = frame
    lo = max(ctx["joint4_limits"][0], ctx["joint4"] - ctx["max_joint4"])
    hi = min(ctx["joint4_limits"][1], ctx["joint4"] + ctx["max_joint4"])
    if not hi > lo + 1e-9:
        return None
    seat = _seat(ctx, offset, depth)
    best = None
    for index in range(9):
        lift = lo + (hi - lo) * index / 8.0
        window = _window(ctx, yaw_a, lift, offset, depth)
        if window is None or not _in_window(window, ctx["u_now"]):
            continue
        position, orientation, _reach = _predict(ctx, ctx["u_now"], seat, yaw_a, lift,
                                                 pitch, roll, offset)
        score = (round(position, 9), round(orientation, 9), abs(lift - ctx["joint4"]))
        if best is None or score < best["score"]:
            best = {"score": score, "frame": frame, "window": window,
                    "joint4_m": lift - ctx["joint4"],
                    "predicted_position_m": round(position, 6),
                    "predicted_orientation_deg": round(orientation, 4)}
    return best


def _verified_by_solver(probes):
    return any(str(row["source"]).startswith(SOURCE_SOLVER) for row in probes)


def _decide_02(ctx, solver):
    probes = ctx["_probes"]
    budget = ctx["budget"]
    frames = _hypotheses(ctx)
    lead = frames[0]

    # ---- stage 1: verify the leading declared frame at the current pose
    _measure(ctx, probes, ctx["u_probe"], 0.0, 0.0, lead[2], lead[3], solver=solver)
    acc = _accepted(probes)
    if acc is not None:
        return _emit_plan(ctx, probes, acc, STRATEGY_02,
                          {"hypothesis_stage": "verified_accept_at_current_pose",
                           "not_exercised": _not_exercised(ctx, probes)})

    # ---- stage 2: one more declared frame at the current pose, if the budget allows
    if len(frames) > 1 and len(probes) < budget:
        second = frames[1]
        _measure(ctx, probes, ctx["u_probe"], 0.0, 0.0, second[2], second[3], solver=solver)
        acc = _accepted(probes)
        if acc is not None:
            return _emit_plan(ctx, probes, acc, STRATEGY_02,
                              {"hypothesis_stage": "verified_accept_at_current_pose",
                               "not_exercised": _not_exercised(ctx, probes)})

    measured = [row for row in probes if str(row["source"]).startswith(SOURCE_SOLVER)]
    rejected = (min(measured, key=lambda row: (row["position_residual_m"],
                                              row["orientation_residual_deg"]))
                if measured else _best(probes))

    # ---- stage 3: one bounded re-aim, then a single hypothesis by predicted margin
    yaw_step = _clip(ctx["yaw_err"], STEP_FRACTION * ctx["max_yaw"])
    yaw_after = ctx["yaw"] + yaw_step
    choices = []
    for frame in frames:
        choice = _window_choice(ctx, yaw_after, frame)
        if choice is not None:
            choices.append(choice)

    if not choices:
        lift = None
        for frame in frames:
            candidate = _lift_search(ctx, yaw_after, frame)
            if candidate is not None and (lift is None or candidate["score"] < lift["score"]):
                lift = candidate
        if lift is not None:
            target_lift = ctx["joint4"] + lift["joint4_m"]
            window = lift["window"]
            row = _measure(ctx, probes, ctx["u_now"], 0.0, 0.0, lift["frame"][2],
                           lift["frame"][3], joint4=target_lift, yaw_after=yaw_after)
            predicted = row if row is not None else _prediction_row(
                ctx, ctx["u_now"], lift["frame"], target_lift, yaw_after)
            return _emit_adjustment(
                ctx, probes, rejected, predicted, 0.0, 0.0, yaw_step, 0.0, False,
                STRATEGY_02,
                {"hypothesis": {"selected_frame": {
                                    "approach_pitch_rad": 0.0, "wrist_roll_rad": 0.0,
                                    "pull_axis_offset_m": lift["frame"][2],
                                    "seat_depth_m": lift["frame"][3]},
                                "predicted_window_m": [window["lo_m"], window["hi_m"]],
                                "predicted_position_m": lift["predicted_position_m"],
                                "predicted_orientation_deg": lift["predicted_orientation_deg"],
                                "alternatives_considered": len(frames),
                                "why": ("no declared frame has a predicted standoff window "
                                        "after one bounded re-aim, so the lift joint is "
                                        "moved instead of spending probes on standoffs")},
                 "reached": {"current_standoff_m": round(ctx["u_now"], 6),
                             "reached_standoff_m": round(ctx["u_now"], 6),
                             "reached_inside_predicted_window": True,
                             "window_source": SOURCE_MODEL,
                             "window_note": "fitted-envelope prediction, not a measurement"},
                 "step_sizing": {"method": "single_joint4_step_into_predicted_window",
                                 "joint4_step_m": round(lift["joint4_m"], 6),
                                 "cap_m": round(ctx["max_joint4"], 6)},
                 "verification": {"solver_resolvable_in_epoch": ctx["_solver_available"],
                                  "measured_probe_count": len(measured),
                                  "sources": sorted({row["source"] for row in probes})},
                 "not_exercised": _not_exercised(ctx, probes),
                 "no_progress": False},
                kind="lift_delta", joint4_m=round(lift["joint4_m"], 6))
        best_pred = _best(probes)
        return _emit_stop(
            ctx, probes, "infeasible_in_neighbourhood", STRATEGY_02,
            {"hypothesis": None,
             "alternatives_considered": len(frames),
             "limiting_factor_of_best_prediction": (best_pred["limiting_factor"]
                                                    if best_pred is not None else None),
             "verification": {"solver_resolvable_in_epoch": ctx["_solver_available"],
                              "measured_probe_count": len(measured),
                              "sources": sorted({row["source"] for row in probes})},
             "not_exercised": _not_exercised(ctx, probes),
             "note": ("no declared frame of this family has a predicted standoff window "
                      "after one bounded re-aim and no single lift step inside the "
                      "declared joint4 step enters one, so no base or lift step is "
                      "claimed and no probe was turned into an accept")})

    # ---- stage 4: verify the selected hypothesis and size one bounded step
    chosen = min(choices, key=lambda item: (item["predicted_position_m"],
                                            item["predicted_orientation_deg"],
                                            item["gap_m"]))
    frame = chosen["frame"]
    window = chosen["window"]
    target = chosen["target_m"]
    forward, missing, further, gap = _step_towards(ctx, target)

    predicted = _measure(ctx, probes, target, 0.0, 0.0, frame[2], frame[3],
                         yaw_after=yaw_after)
    if predicted is None:
        predicted = _prediction_row(ctx, target, frame, ctx["joint4"], yaw_after)
    entry = predicted
    if missing > 1e-9 and len(probes) < budget:
        second = _measure(ctx, probes, ctx["u_now"] - forward, 0.0, 0.0, frame[2],
                          frame[3], yaw_after=yaw_after)
        if second is not None:
            entry = second

    if abs(forward) <= 1e-9 and abs(yaw_step) <= 1e-9:
        return _emit_stop(
            ctx, probes, "no_measured_accept", STRATEGY_02,
            {"hypothesis": {"predicted_window_m": [window["lo_m"], window["hi_m"]],
                            "predicted_position_m": chosen["predicted_position_m"],
                            "predicted_orientation_deg": chosen["predicted_orientation_deg"]},
             "verification": {"solver_resolvable_in_epoch": ctx["_solver_available"],
                              "measured_probe_count": len(measured),
                              "sources": sorted({row["source"] for row in probes})},
             "not_exercised": _not_exercised(ctx, probes),
             "note": ("the selected frame's predicted window already contains the current "
                      "base and the yaw is aligned, so no bounded base or lift step is "
                      "left; the envelope prediction is not a measurement")})

    alternatives = [{"pull_axis_offset_m": item["frame"][2],
                     "seat_depth_m": item["frame"][3],
                     "predicted_position_m": item["predicted_position_m"],
                     "predicted_orientation_deg": item["predicted_orientation_deg"],
                     "predicted_window_m": [item["window"]["lo_m"], item["window"]["hi_m"]],
                     "gap_m": item["gap_m"]}
                    for item in choices if item is not chosen]

    return _emit_adjustment(
        ctx, probes, rejected, predicted, forward, 0.0,
        (yaw_step if abs(yaw_step) > 1e-9 else 0.0), missing, further, STRATEGY_02,
        {"hypothesis": {"selected_frame": {"approach_pitch_rad": 0.0,
                                           "wrist_roll_rad": 0.0,
                                           "pull_axis_offset_m": frame[2],
                                           "seat_depth_m": frame[3]},
                        "predicted_window_m": [window["lo_m"], window["hi_m"]],
                        "window_centre_m": window["centre_m"],
                        "predicted_position_m": chosen["predicted_position_m"],
                        "predicted_orientation_deg": chosen["predicted_orientation_deg"],
                        "alternatives_considered": len(frames),
                        "alternatives": alternatives},
         "verification": {"solver_resolvable_in_epoch": ctx["_solver_available"],
                          "measured_probe_count": len(measured),
                          "verified_by_solver": _verified_by_solver(probes),
                          "entry_standoff_m": entry["standoff_m"],
                          "entry_source": entry["source"],
                          "entry_predicted_position_m": entry["position_residual_m"],
                          "entry_predicted_orientation_deg": entry["orientation_residual_deg"],
                          "entry_inside_window": bool(_in_window(window, entry["standoff_m"])),
                          "sources": sorted({row["source"] for row in probes})},
         "reached": _reached_report(ctx, forward, window),
         "window_at_reached_pose": {"standoff_m": round(ctx["u_now"] - forward, 6),
                                    "predicted_window_m": [window["lo_m"], window["hi_m"]],
                                    "source": SOURCE_MODEL,
                                    "note": ("the envelope window is a function of the frame "
                                             "family and joint4 only, so it is re-evaluated "
                                             "at the reached standoff and stays a prediction")},
         "step_sizing": {"method": "capped_step_to_window_edge_with_entry_check",
                         "cap_m": round(STEP_FRACTION * ctx["max_forward"], 6),
                         "gap_m": round(gap, 6),
                         "missing_after_step_m": round(missing, 6)},
         "not_exercised": _not_exercised(ctx, probes),
         "no_progress": False})



# ------------------------------------------------------------------ entry point
def run(inputs):
    """Decide the pull-grasp reach question for one capture; never moves the robot."""
    try:
        ctx = _parse(inputs)
    except _Invalid as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - any unusable payload is an invalid input
        return _error("inputs could not be parsed: %s" % exc)
    ctx["_probes"] = []
    ctx["_seen"] = set()
    ctx["_duplicates"] = []
    ctx["_failed"] = []
    solver = _resolve_solver()
    ctx["_solver_available"] = solver is not None
    try:
        return _decide_02(ctx, solver)
    except _Invalid as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - report a measured stop instead of crashing
        probes = ctx["_probes"]
        try:
            _measure(ctx, probes, ctx["u_probe"], 0.0, 0.0, ctx["offsets"][0],
                     ctx["depths"][0], solver=None)
            return _emit_stop(ctx, probes, "infeasible_within_budget", STRATEGY_02,
                              {"internal_fallback": str(exc)[:200]})
        except Exception as exc2:  # noqa: BLE001 - nothing measurable is left
            return _error("decision failed: %s / %s" % (exc, exc2))

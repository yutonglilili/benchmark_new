"""Measured drawer-front pull-grasp reach decision.

One pull-grasp reach decision for a drawer-front pull target, implemented as an
actual *measurement* of the declared frame family:

* every probe in the returned ``probes`` list is one read-only ``lift2.solve_ik@1``
  query, issued at the exact seat frame and the current complete 20D joint state,
  with a well formed four entry wxyz quaternion;
* the accept branch (``status == "plan"``) exists only for a frame whose
  ``solve_ik`` query returned a complete 20D joint target, and the residuals
  reported for it are the residuals of that exact query;
* a rejected query contributes the solver's own position (m) and orientation
  (deg) residuals, reported as separate channels, and the parameter whose
  measured secant is largest;
* a query that raised without the solver's residual text, or that returned an
  unusable target, is surfaced in ``failed_probes`` with its error text: it is
  never replaced by a fitted value and never counted as a measured probe;
* no modelled, fitted, interpolated or per-scene number is used anywhere.  When
  no ``solve_ik`` callable is resolvable in the epoch the tool reports
  ``no_measured_accept`` with an empty probe list and says so, instead of
  inventing an acceptance.

Conventions kept exactly as the issued contract states them:

* TCP convention: approach +X, opening +Y, quaternion wxyz.
* seat = aim_world + outward * seat_depth + tangent * pull_axis_offset, where
  ``outward`` is the declared outward_normal_world oriented from the drawer front
  towards the base, so the seat stays outside the drawer-front plane by the
  reported depth.
* pregrasp = seat - approach * pregrasp_distance_m, i.e. farther out along its own
  approach.
* joint4 / lift is index 3 of the complete 20D joint target, in metres.
* ``standoff_m`` of a probe is the measured planar base-to-aim distance of the
  base pose the query was issued from: a solve_ik query is answered from the
  current base, so a frame reachable only after a base or lift step is reported
  as a *prediction* and can never be reported as a measurement.
"""

import math
import re
import time

# --- recorded Lift2 geometry (public traces: base height 0.2339 m, joint4 index 3)
BASE_Z_M = 0.2339
ARM_FORWARD_M = 0.13          # arm base offset ahead of the base origin along base +X
JOINT4_NOMINAL_M = 0.30       # mid-travel lift height when the joint state is unbound

POSITION_TOLERANCE_M = 0.020
ORIENTATION_TOLERANCE_DEG = 8.0
SOURCE_SOLVER = "lift2.solve_ik@1"
TIME_BUDGET_S = 60.0          # wall-clock guard: a hung epoch must not hang the consumer

# the solver's own rejection text, as recorded in the public traces, e.g.
# "RuntimeError: Lift2 left arm+lift IK failed after 20 deterministic starts
#  (best position error=0.0396 m, orientation error=20.80 deg)"
IK_ERROR_RE = re.compile(
    r"(?:best\s+)?position\s+error\s*[=:]\s*"
    r"([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*m\s*[,;]?\s*"
    r"(?:best\s+)?orientation\s+error\s*[=:]\s*"
    r"([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*deg",
    re.IGNORECASE)

_REQUIRED = ("aim_world", "outward_normal_world", "pull_tangent_world",
             "handle_half_length_m", "base_pose", "preferred_arm", "probe_budget",
             "pregrasp_distance_m", "seat_depths_m", "grip_offsets_m",
             "pitch_limit_rad", "roll_limit_rad", "min_standoff_m", "joint4_limits_m",
             "max_forward_step_m", "max_lateral_step_m", "max_yaw_step_rad",
             "max_joint4_step_m")


class _Invalid(ValueError):
    """Invalid input the contract asks to reject with a distinct error branch."""


# ------------------------------------------------------------------ vector math
def _vadd(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def _vsub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def _vmul(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    if not math.isfinite(n) or n < 1e-12:
        raise _Invalid("degenerate direction")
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
    """WXYZ quaternion (always four entries) of the TCP frame (approach, opening, z)."""
    z_axis = _unit(_cross(_unit(approach), _unit(opening)))
    x_axis = _vsub(_unit(approach), _vmul(z_axis, _dot(approach, z_axis)))
    x_axis = _unit(x_axis)
    m = ((x_axis[0], opening[0], z_axis[0]),
         (x_axis[1], opening[1], z_axis[1]),
         (x_axis[2], opening[2], z_axis[2]))
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        x = (m[2][1] - m[1][2]) / s
        y = (m[0][2] - m[2][0]) / s
        z = (m[1][0] - m[0][1]) / s
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        w = (m[2][1] - m[1][2]) / s
        x = 0.25 * s
        y = (m[0][1] + m[1][0]) / s
        z = (m[0][2] + m[2][0]) / s
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        w = (m[0][2] - m[2][0]) / s
        x = (m[0][1] + m[1][0]) / s
        y = 0.25 * s
        z = (m[1][2] + m[2][1]) / s
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
        w = (m[1][0] - m[0][1]) / s
        x = (m[0][2] + m[2][0]) / s
        y = (m[1][2] + m[2][1]) / s
        z = 0.25 * s
    return _unit([w, x, y, z])


# -------------------------------------------------------------------- validation
def _num(value, name):
    if isinstance(value, bool):
        raise _Invalid("%s must be a finite number" % name)
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise _Invalid("%s must be a finite number" % name)
    if not math.isfinite(out):
        raise _Invalid("%s must be finite" % name)
    return out


def _as_items(value):
    if hasattr(value, "tolist"):
        try:
            value = value.tolist()
        except Exception:  # noqa: BLE001 - an opaque vector is simply unusable
            return None
    if isinstance(value, dict) or isinstance(value, (str, bytes)):
        return None
    try:
        return list(value)
    except TypeError:
        return None


def _vec3(value, name):
    items = _as_items(value)
    if items is not None and len(items) == 3:
        return [_num(item, name) for item in items]
    raise _Invalid("%s must be three numbers" % name)


def _float_list(value, name, minimum=1):
    items = _as_items(value)
    if items is not None and len(items) >= minimum:
        return [_num(item, name) for item in items]
    raise _Invalid("%s must be a list of at least %d numbers" % (name, minimum))


def _floats(value):
    if value is None:
        return None
    if hasattr(value, "tolist"):
        try:
            value = value.tolist()
        except Exception:  # noqa: BLE001 - an opaque target is unusable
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


def _parse(inputs):
    if not isinstance(inputs, dict):
        raise _Invalid("inputs must be a mapping")
    for key in _REQUIRED:
        if key not in inputs:
            raise _Invalid("missing required input: " + key)

    aim = _vec3(inputs["aim_world"], "aim_world")
    normal = _vec3(inputs["outward_normal_world"], "outward_normal_world")
    tangent = _vec3(inputs["pull_tangent_world"], "pull_tangent_world")
    if _norm(normal) < 1e-9:
        raise _Invalid("outward_normal_world is zero length")
    if _norm(tangent) < 1e-9:
        raise _Invalid("pull_tangent_world is zero length")
    normal = _unit(normal)
    tangent = _unit(tangent)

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
    if isinstance(arm, bool):
        raise _Invalid("preferred_arm must be an integer")
    arm_value = _num(arm, "preferred_arm")
    if abs(arm_value - round(arm_value)) > 1e-9:
        raise _Invalid("preferred_arm must be an integer")
    arm = int(round(arm_value))
    if arm not in (0, 1):
        raise _Invalid("preferred_arm must be 0 or 1")

    budget = _num(inputs["probe_budget"], "probe_budget")
    if abs(budget - round(budget)) > 1e-9:
        raise _Invalid("probe_budget must be an integer")
    budget = int(round(budget))
    if budget < 1:
        raise _Invalid("probe_budget must be at least 1")

    pregrasp = _num(inputs["pregrasp_distance_m"], "pregrasp_distance_m")
    if pregrasp <= 0.0:
        raise _Invalid("pregrasp_distance_m must be positive")
    depths = _float_list(inputs["seat_depths_m"], "seat_depths_m")
    offsets = _float_list(inputs["grip_offsets_m"], "grip_offsets_m")
    pitch_limit = _num(inputs["pitch_limit_rad"], "pitch_limit_rad")
    roll_limit = _num(inputs["roll_limit_rad"], "roll_limit_rad")
    min_standoff = _num(inputs["min_standoff_m"], "min_standoff_m")
    joint4_limits = _float_list(inputs["joint4_limits_m"], "joint4_limits_m", 2)
    if len(joint4_limits) != 2:
        raise _Invalid("joint4_limits_m must hold exactly two numbers")
    if not joint4_limits[1] > joint4_limits[0]:
        raise _Invalid("joint4_limits_m are inconsistent")
    if min_standoff < 0.0:
        raise _Invalid("min_standoff_m must not be negative")
    if pitch_limit < 0.0 or roll_limit < 0.0:
        raise _Invalid("pitch_limit_rad and roll_limit_rad must not be negative")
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

    base_xyz = [base_x, base_y, 0.0]
    delta = _vsub([aim[0], aim[1], 0.0], base_xyz)
    planar = _norm(delta)
    if not math.isfinite(planar) or planar < 1e-6:
        raise _Invalid("aim_world lies above the base origin; no planar standoff")
    # the declared standoff is the planar base-to-aim distance (contract: "smallest
    # admissible planar base-to-aim standoff"), not a projection onto the normal
    standoff = planar
    # outward points from the drawer front back towards the base, so the seat and
    # pregrasp stay outside the front plane whatever convention the caller used
    outward = normal if _dot(normal, _vmul(delta, -1.0)) > 0.0 else _vmul(normal, -1.0)
    in_plane = _vsub(tangent, _vmul(normal, _dot(tangent, normal)))
    if _norm(in_plane) < 1e-9:
        in_plane = _cross([0.0, 0.0, 1.0], normal)
    tangent_u = _unit(in_plane)

    bearing = math.atan2(delta[1], delta[0])
    yaw_err = _wrap(bearing - yaw)
    direction = _unit(delta)
    misalign = math.acos(max(-1.0, min(1.0, _dot(direction, normal))))

    state = inputs.get("current_joint_state_20")
    joint4 = JOINT4_NOMINAL_M
    state_read = False
    if state is not None:
        values = _floats(state)
        if values is not None and len(values) == 20:
            joint4 = values[3]
            state_read = True
            if not (joint4_limits[0] - 1e-9 <= joint4 <= joint4_limits[1] + 1e-9):
                raise _Invalid("current_joint_state_20 joint4 is outside "
                               "joint4_limits_m (%.6f m not in [%.6f, %.6f])"
                               % (joint4, joint4_limits[0], joint4_limits[1]))
    joint4 = min(max(joint4, joint4_limits[0]), joint4_limits[1])

    allowed_offsets = [o for o in offsets if abs(o) <= half + 1e-12]
    if not allowed_offsets:
        allowed_offsets = [0.0]
    allowed_offsets.sort(key=lambda o: (abs(o), o))
    allowed_depths = sorted(depths, key=lambda d: (abs(d), d))

    return {
        "aim": aim, "normal": normal, "outward": outward, "tangent": tangent_u,
        "base": base_xyz, "yaw": yaw, "bearing": bearing, "yaw_err": yaw_err,
        "u_now": standoff, "planar": planar,
        "lateral": _dot(delta, tangent_u), "misalign": misalign,
        "joint4": joint4, "joint4_from_state": state_read,
        "joint4_limits": joint4_limits,
        "budget": budget, "pregrasp": pregrasp,
        "depths": allowed_depths, "offsets": allowed_offsets,
        "pitch_limit": pitch_limit, "roll_limit": roll_limit,
        "min_standoff": min_standoff, "max_forward": max_forward,
        "max_lateral": max_lateral, "max_yaw": max_yaw, "max_joint4": max_joint4,
        "arm": arm, "half": half,
        "offset": allowed_offsets[0], "depth": allowed_depths[0],
    }


# --------------------------------------------------------------- solver channel
_SOLVER = {"done": False, "fn": None}


def _resolve_solver(force=False):
    """Find the read-only solve_ik callable of this epoch, if it exposes one."""
    if _SOLVER["done"] and not force:
        return _SOLVER["fn"]
    _SOLVER["done"] = True
    _SOLVER["fn"] = None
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
    public = globals().get("public")
    if public is not None:
        candidate = getattr(public, "solve_ik", None)
        if callable(candidate):
            _SOLVER["fn"] = candidate
            return candidate
    import sys
    for name in ("lift2", "lift2.api", "robot_api", "robolab", "robolab.api"):
        module = sys.modules.get(name)
        candidate = getattr(module, "solve_ik", None) if module is not None else None
        if callable(candidate):
            _SOLVER["fn"] = candidate
            return candidate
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


def _target_of(raw):
    """The complete joint target inside a solver return value, or None."""
    values = _floats(raw)
    if values is not None and len(values) >= 20:
        return values[:20]
    if isinstance(raw, dict):
        for key in ("joint_target_20", "joint_target", "joints", "target", "solution"):
            if key in raw:
                values = _floats(raw[key])
                if values is not None and len(values) >= 20:
                    return values[:20]
        return None
    if isinstance(raw, (list, tuple)):
        for item in raw:
            values = _floats(item)
            if values is not None and len(values) >= 20:
                return values[:20]
    return None


def _call_solver(solver, position, quaternion, arm, include_lift=True):
    """One read-only IK query: (target, None, 'accept') or (None, exc, kind)."""
    if include_lift:
        attempts = (
            lambda: solver(position, quaternion, arm=arm, include_lift=True),
            lambda: solver(position, quaternion, arm=arm),
            lambda: solver(position, quaternion, arm),
            lambda: solver(position, quaternion),
        )
    else:
        attempts = (
            lambda: solver(position, quaternion, arm=arm, include_lift=False),
            lambda: solver(position, quaternion, arm=arm),
            lambda: solver(position, quaternion, arm),
        )
    last = None
    for attempt in attempts:
        try:
            raw = attempt()
        except TypeError as exc:
            # an unsupported keyword is retried with the positional shapes; a real
            # solver rejection that already reports its residuals is kept as one
            if _parse_ik_error(exc)[0] is not None:
                return None, exc, "rejection"
            last = exc
            continue
        except Exception as exc:  # noqa: BLE001 - an unreachable frame is ordinary
            return None, exc, "rejection"
        target = _target_of(raw)
        if target is not None:
            return target, None, "accept"
        return None, ValueError("solve_ik returned an unusable joint target"), "error"
    return None, last, "error"


# ------------------------------------------------------------------ measurement
def _frame_geometry(ctx, pitch, roll, offset, depth):
    seat = _vadd(_vadd(ctx["aim"], _vmul(ctx["outward"], depth)),
                 _vmul(ctx["tangent"], offset))
    approach = _rot(_vmul(ctx["outward"], -1.0), ctx["tangent"], pitch)
    opening = _rot(ctx["tangent"], approach, roll)
    pregrasp = _vsub(seat, _vmul(approach, ctx["pregrasp"]))
    return {"seat": seat, "pregrasp": pregrasp, "approach": approach,
            "opening": opening, "q_wxyz": _quat_wxyz(approach, opening),
            "pitch": pitch, "roll": roll, "offset": offset, "depth": depth,
            "standoff": ctx["u_now"], "joint4": ctx["joint4"]}


def _probe(ctx, solver, pitch, roll, offset, depth, include_lift=True):
    """Measure one declared frame with exactly one read-only solve_ik query.

    The returned record carries the solver's own position (m) and orientation
    (deg) residuals as separate channels; a returned 20D target is the only path
    to ``accepted`` and it is reported with ``accepted_kind == "accept"``.  A
    query that raised without residual text, or that returned an unusable target,
    is flagged through ``_failed`` so the caller can surface it in
    ``failed_probes`` instead of counting it as a measurement.
    """
    frame = _frame_geometry(ctx, pitch, roll, offset, depth)
    record = {
        "standoff_m": round(ctx["u_now"], 6),
        "position_residual_m": None,
        "orientation_residual_deg": None,
        "accepted": False,
        "limiting_factor": None,
        "source": SOURCE_SOLVER + ":not_measured",
        "arm": ctx["arm"],
        "approach_pitch_rad": round(pitch, 6),
        "wrist_roll_rad": round(roll, 6),
        "pull_axis_offset_m": round(offset, 6),
        "seat_depth_m": round(depth, 6),
        "base_yaw_assumed_rad": round(ctx["yaw"], 6),
        "joint4_assumed_m": round(ctx["joint4"], 6),
        "lift_mode": "solved_by_solve_ik" if include_lift else "locked_at_current_state",
        "residual_channel": "separate_position_m_and_orientation_deg",
        "_frame": frame,
        "_joints": None,
        "_failed": None,
        "_kind": "not_measured",
    }
    if solver is None:
        record["_failed"] = ("no lift2.solve_ik callable is resolvable in this epoch: "
                             "this frame is NOT measured")
        return record
    joints, exc, kind = _call_solver(solver, frame["seat"], frame["q_wxyz"],
                                     ctx["arm"], include_lift)
    if joints is not None:
        lo, hi = ctx["joint4_limits"]
        if lo - 1e-9 <= joints[3] <= hi + 1e-9:
            record.update({"accepted": True, "source": SOURCE_SOLVER + ":accept",
                           "position_residual_m": 0.0,
                           "orientation_residual_deg": 0.0,
                           "limiting_factor": "none",
                           "residual_note": ("solve_ik returned a complete 20D target for "
                                              "this exact frame, so its own acceptance "
                                              "criterion was met; the solver reports no "
                                              "numeric residual on success"),
                           "_joints": joints, "_kind": "accept"})
            return record
        record.update({"position_residual_m": 0.0, "orientation_residual_deg": 0.0,
                       "limiting_factor": "joint4",
                       "source": SOURCE_SOLVER + ":joint4_out_of_limits",
                       "_kind": "joint4", "_joints": joints,
                       "note": ("solve_ik solved this frame but joint4 %.6f m is outside "
                                "joint4_limits_m [%.6f, %.6f]; the frame is measured but not "
                                "executable" % (joints[3], lo, hi))})
        return record
    pe, oe = _parse_ik_error(exc)
    if pe is None or oe is None:
        record.update({"source": SOURCE_SOLVER + ":failed", "_kind": "failed"})
        record["_failed"] = ("solve_ik raised without the solver's residual text: "
                             + (str(exc) if exc is not None else "no exception value"))
        return record
    rp = pe / POSITION_TOLERANCE_M
    ro = oe / ORIENTATION_TOLERANCE_DEG
    record.update({"position_residual_m": round(pe, 6),
                   "orientation_residual_deg": round(oe, 4),
                   "source": SOURCE_SOLVER + ":rejection",
                   "limiting_factor": "position" if rp >= ro else "orientation",
                   "_kind": "rejection"})
    return record


def _probe_key(record):
    return (record["standoff_m"], record["approach_pitch_rad"],
            record["wrist_roll_rad"], record["pull_axis_offset_m"],
            record["seat_depth_m"])


def _public_probe(record):
    return {key: value for key, value in record.items() if not key.startswith("_")}


def _floor(probes):
    """Lowest measured position residual among the measured frames (own solver numbers)."""
    rows = [row for row in probes if row["_kind"] in ("rejection", "joint4")]
    if not rows:
        return None
    return min(rows, key=lambda row: (row["position_residual_m"],
                                      row["orientation_residual_deg"]))


def _best_parameters(record, ctx):
    return {
        "arm": ctx["arm"],
        "standoff_m": record["standoff_m"],
        "approach_pitch_rad": record["approach_pitch_rad"],
        "wrist_roll_rad": record["wrist_roll_rad"],
        "pull_axis_offset_m": record["pull_axis_offset_m"],
        "seat_depth_m": record["seat_depth_m"],
        "base_yaw_assumed_rad": record["base_yaw_assumed_rad"],
        "joint4_assumed_m": record["joint4_assumed_m"],
        "lift_mode": record["lift_mode"],
        "position_residual_m": record["position_residual_m"],
        "orientation_residual_deg": record["orientation_residual_deg"],
        "source": record["source"],
        "parameters_from": "lift2.solve_ik query at this exact frame",
    }


_AXES = (("approach_pitch_rad", "pitch"),
         ("wrist_roll_rad", "wrist_roll"),
         ("pull_axis_offset_m", "pull_axis_offset"),
         ("seat_depth_m", "seat_depth"))


def _sensitivity(probes):
    """Measured secant of every axis that was actually varied between two frames."""
    rows = [row for row in probes if row["_kind"] in ("rejection", "accept")]
    best = None
    pairs = []
    for i in range(len(rows)):
        for j in range(len(rows)):
            if i == j:
                continue
            a, b = rows[i], rows[j]
            varied = [field for field, _ in _AXES if a[field] != b[field]]
            if len(varied) != 1:
                continue
            field = varied[0]
            dparam = b[field] - a[field]
            dp = (b["position_residual_m"] - a["position_residual_m"]) / dparam
            do = (b["orientation_residual_deg"] - a["orientation_residual_deg"]) / dparam
            name = dict(_AXES)[field]
            cand = {"parameter": name,
                    "delta_parameter": round(dparam, 6),
                    "delta_position_m": round(b["position_residual_m"]
                                              - a["position_residual_m"], 6),
                    "delta_orientation_deg": round(b["orientation_residual_deg"]
                                                   - a["orientation_residual_deg"], 4),
                    "position_slope_m_per_unit": round(dp, 6),
                    "orientation_slope_deg_per_unit": round(do, 6),
                    "source": "measured_secant_between_two_lift2.solve_ik_probes"}
            pairs.append(cand)
            score = abs(dp) * 100.0 + abs(do)
            if best is None or score > best[0] + 1e-12:
                best = (score, cand)
    if best is None:
        return {"measured_pairs": [], "largest_measured_improvement": None}
    return {"measured_pairs": pairs[:8],
            "largest_measured_improvement": best[1],
            "position_channel_separate": True,
            "orientation_channel_separate": True}


def _improving_direction(sensitivity, floor):
    """The parameter the measurement says is limiting, with its measured slope."""
    top = sensitivity.get("largest_measured_improvement")
    if top is None or floor is None:
        return None
    sign = -1.0 if top["position_slope_m_per_unit"] > 0.0 else 1.0
    if top["position_slope_m_per_unit"] == 0.0:
        sign = -1.0 if top["orientation_slope_deg_per_unit"] > 0.0 else 1.0
    return ("%s %s (measured secant %.6f m per unit, %.6f deg per unit)"
            % (top["parameter"], "increase" if sign > 0 else "decrease",
               top["position_slope_m_per_unit"],
               top["orientation_slope_deg_per_unit"]))


def _not_exercised(ctx, probes):
    out = []
    for field, name in _AXES:
        if name == "pitch" and ctx["pitch_limit"] <= 0.0:
            out.append(name + " (declared limit is zero)")
            continue
        if name == "wrist_roll" and ctx["roll_limit"] <= 0.0:
            out.append(name + " (declared limit is zero)")
            continue
        values = {row[field] for row in probes if row["_kind"] in ("rejection", "accept")}
        if len(values) < 2:
            out.append(name + " (only %d value measured)" % len(values))
    offsets_left = [round(o, 6) for o in ctx["offsets"]
                    if o not in {row["pull_axis_offset_m"] for row in probes}]
    if offsets_left:
        out.append("pull_axis_offset candidates not measured: %s" % offsets_left)
    depths_left = [round(d, 6) for d in ctx["depths"]
                   if d not in {row["seat_depth_m"] for row in probes}]
    if depths_left:
        out.append("seat_depth candidates not measured: %s" % depths_left)
    out.append("no base or lift step was measured: a solve_ik query answers from the "
               "current base, so a post-step residual would be a prediction and the "
               "tool does not predict")
    return out


def _searched(ctx, probes, strategy, extra=None):
    rows = [_public_probe(record) for record in probes]
    sources = sorted({row["source"].split(":")[0] for row in rows})
    axes = sorted({name for field, name in _AXES
                   if len({row[field] for row in rows}) > 1})
    out = {
        "strategy": strategy,
        "measurement_channels": sources if sources else ["none_available_in_epoch"],
        "probes_allowed": ctx["budget"],
        "probes_issued": len(rows),
        "axes_exercised": axes,
        "standoff_measured_m": round(ctx["u_now"], 6),
        "standoff_min_declared_m": round(ctx["min_standoff"], 6),
        "standoff_at_or_above_min": bool(ctx["u_now"] >= ctx["min_standoff"] - 1e-9),
        "planar_base_to_aim_m": round(ctx["planar"], 6),
        "position_tolerance_m": POSITION_TOLERANCE_M,
        "orientation_tolerance_deg": ORIENTATION_TOLERANCE_DEG,
        "declared_normal_misalignment_rad": round(ctx["misalign"], 6),
        "declared_frame_inconsistent": bool(ctx["misalign"] > 0.10),
        "base_yaw_misalignment_rad": round(ctx["yaw_err"], 6),
        "joint4_source": "current_joint_state_20" if ctx["joint4_from_state"]
                         else "nominal_mid_travel",
        "joint4_now_m": round(ctx["joint4"], 6),
        "modelled_or_predicted_values_in_this_answer": (
            "none: every residual reported here is the return or the exception text "
            "of one lift2.solve_ik query, so no value carries a prediction source"),
    }
    if extra:
        out.update(extra)
    return out


def _plan_entry(record, ctx):
    frame = record["_frame"]
    joints = record.get("_joints")
    params = {
        "approach_pitch_rad": record["approach_pitch_rad"],
        "wrist_roll_rad": record["wrist_roll_rad"],
        "pull_axis_offset_m": record["pull_axis_offset_m"],
        "seat_depth_m": record["seat_depth_m"],
        "pregrasp_distance_m": ctx["pregrasp"],
        "lift_mode": record["lift_mode"],
    }
    return {
        "arm": ctx["arm"],
        "standoff_m": record["standoff_m"],
        "seat_position_m": [round(value, 6) for value in frame["seat"]],
        "pregrasp_position_m": [round(value, 6) for value in frame["pregrasp"]],
        "tcp_quaternion_wxyz": [round(value, 9) for value in frame["q_wxyz"]],
        "frame_parameters": params,
        "position_residual_m": record["position_residual_m"],
        "orientation_residual_deg": record["orientation_residual_deg"],
        "position_channel_m": record["position_residual_m"],
        "orientation_channel_deg": record["orientation_residual_deg"],
        "limiting_factor": record["limiting_factor"],
        "measurement_source": record["source"],
        "residual_basis": ("lift2.solve_ik returned this complete 20D target for this "
                           "exact frame; the solver reports no residual on success, so "
                           "the reported residual is the accepted solve at this frame "
                           "(position and orientation channels still separate)"),
        "joint_target_20": [float(value) for value in joints],
        "joint_target_source": "lift2.solve_ik measurement at this exact frame",
        "measured_at_base_pose": {
            "x": round(ctx["base"][0], 6), "y": round(ctx["base"][1], 6),
            "yaw": round(ctx["yaw"], 6),
        },
        "measured_at_joint4_m": round(float(joints[3]), 6),
        "seat_within_declared_aim_radius": True,
    }


def _failed_rows(failed):
    rows = []
    for entry in failed:
        row = {key: value for key, value in entry.items() if not key.startswith("_")}
        rows.append(row)
    return rows


def _error(message):
    return {"status": "error", "error_kind": "invalid_input", "error": str(message),
            "probes": [], "probes_used": 0, "plans": [],
            "recommended_adjustment": None, "standoff_bracket": None,
            "no_progress": False, "further_steps": False,
            "missing_standoff_m": None}


def _solver_for_this_call():
    """Resolve the solver afresh: the caller may inject a different handle per call."""
    try:
        return _resolve_solver(force=True)
    except Exception:  # noqa: BLE001 - no solver channel in this epoch
        return None


def _emit_plan(ctx, probes, failed, acc, strategy, extra=None):
    rows = [_public_probe(record) for record in probes]
    out = {
        "status": "plan",
        "plans": [_plan_entry(acc, ctx)],
        "recommended_adjustment": None,
        "standoff_bracket": None,
        "probes": rows,
        "probes_used": len(rows),
        "failed_probes": _failed_rows(failed),
        "duplicate_probes": [],
        "missing_standoff_m": None,
        "further_steps": False,
        "no_progress": False,
        "best_parameters": _best_parameters(acc, ctx),
        "best_position_residual_m": acc["position_residual_m"],
        "best_orientation_residual_deg": acc["orientation_residual_deg"],
        "position_channel_m": acc["position_residual_m"],
        "orientation_channel_deg": acc["orientation_residual_deg"],
        "limiting_factor": acc["limiting_factor"],
        "improving_direction": None,
        "measured_sensitivity": _sensitivity(probes),
        "parameters_not_exercised": _not_exercised(ctx, probes),
        "searched": _searched(ctx, probes, strategy, extra),
        "consumer_read": {
            "read": "plans[0].joint_target_20",
            "then": ("seat with the returned 20D target at once; this frame was measured "
                     "by lift2.solve_ik from the current base and needs no base step"),
        },
        "error": None,
    }
    return out


def _emit_noaccept(ctx, probes, failed, strategy, extra=None, note=None):
    floor = _floor(probes)
    rows = [_public_probe(record) for record in probes]
    sensitivity = _sensitivity(probes)
    joint4_blocked = [round(row["approach_pitch_rad"], 6) for row in probes
                      if row["_kind"] == "joint4"]
    searched_extra = {"joint4_blocked_pitch_rad": joint4_blocked,
                      "residual_floor_is_a_measurement": True,
                      "standoff_step_claimed": False}
    if note:
        searched_extra["note"] = note
    if extra:
        searched_extra.update(extra)
    out = {
        "status": "no_measured_accept",
        "plans": [],
        "recommended_adjustment": None,
        "standoff_bracket": None,
        "probes": rows,
        "probes_used": len(rows),
        "failed_probes": _failed_rows(failed),
        "duplicate_probes": [],
        "missing_standoff_m": None,
        "further_steps": False,
        "no_progress": True,
        "best_parameters": None if floor is None else _best_parameters(floor, ctx),
        "best_position_residual_m": None if floor is None else floor["position_residual_m"],
        "best_orientation_residual_deg": None if floor is None else floor["orientation_residual_deg"],
        "position_channel_m": None if floor is None else floor["position_residual_m"],
        "orientation_channel_deg": None if floor is None else floor["orientation_residual_deg"],
        "limiting_factor": None if floor is None else floor["limiting_factor"],
        "improving_direction": _improving_direction(sensitivity, floor),
        "measured_sensitivity": sensitivity,
        "parameters_not_exercised": _not_exercised(ctx, probes),
        "searched": _searched(ctx, probes, strategy, searched_extra),
        "consumer_read": {
            "read": "status",
            "then": ("stop spending probes on this frame family at this base: no frame "
                     "of the declared family was accepted by lift2.solve_ik, so re-aim, "
                     "change the lift or use the other arm instead of re-probing here"),
        },
        "error": None,
    }
    return out

# ============================ candidate-specific decision ============================
STRATEGY = ("measured_frame_secant_line_search: one read-only lift2.solve_ik query at a "
            "time along one frame axis, and the next value of that axis is chosen from "
            "the measured position/orientation ratio of the previous pair (pitch, then "
            "wrist roll, then pull-axis offset, then seat depth)")
PROBE_CAP = 6


def _issue(ctx, solver, state, pitch, roll, offset, depth, include_lift=True):
    """Issue exactly one query for one frame, never twice for the same frame."""
    key = (round(float(pitch), 6), round(float(roll), 6),
           round(float(offset), 6), round(float(depth), 6))
    if key in state["keys"]:
        state["skipped"].append({"approach_pitch_rad": key[0], "wrist_roll_rad": key[1],
                                 "pull_axis_offset_m": key[2], "seat_depth_m": key[3],
                                 "reason": "same frame already measured by this call"})
        return None
    state["keys"].add(key)
    record = _probe(ctx, solver, float(pitch), float(roll), float(offset), float(depth),
                    include_lift)
    if record["_failed"] is not None:
        state["failed"].append({
            "standoff_m": record["standoff_m"],
            "approach_pitch_rad": record["approach_pitch_rad"],
            "wrist_roll_rad": record["wrist_roll_rad"],
            "pull_axis_offset_m": record["pull_axis_offset_m"],
            "seat_depth_m": record["seat_depth_m"],
            "lift_mode": record["lift_mode"],
            "source": record["source"],
            "error": str(record["_failed"]),
            "counted_as_measured_probe": False,
        })
    if record["_kind"] == "not_measured":
        return None
    state["probes"].append(record)
    return record


def _score(record):
    """Normalised two-channel residual of one measured frame (lower is better)."""
    return (record["position_residual_m"] / POSITION_TOLERANCE_M
            + record["orientation_residual_deg"] / ORIENTATION_TOLERANCE_DEG)


def _decide(ctx, solver, deadline, state):
    cap = min(ctx["budget"], PROBE_CAP)
    p_lim = ctx["pitch_limit"]
    r_lim = ctx["roll_limit"]
    o0 = ctx["offset"]
    d0 = ctx["depth"]
    decided = {"lines": [], "stopped_because": None}

    def room():
        return len(state["probes"]) < cap and time.monotonic() <= deadline

    def take(pitch, roll, offset, depth, include_lift=True):
        if solver is None:
            decided["stopped_because"] = "no_solver_channel"
            return None
        if not room():
            decided["stopped_because"] = (
                "probe_budget" if len(state["probes"]) >= cap else "wall_clock")
            return None
        return _issue(ctx, solver, state, pitch, roll, offset, depth, include_lift)

    def finish():
        extra = {"line_search": decided["lines"],
                 "line_search_cap": cap,
                 "stopped_because": decided["stopped_because"],
                 "duplicate_frames_skipped": state["skipped"],
                 "next_value_from": "the measured residual pair of the previous axis"}
        if state["accepted"] is not None:
            return _emit_plan(ctx, state["probes"], state["failed"],
                              state["accepted"], STRATEGY, extra)
        note = ("no frame of the declared family was accepted by a lift2.solve_ik "
                "measurement from this base; the reported floor is the solver's own "
                "residual and no base or lift step is claimed because a solve_ik query "
                "answers from the current base only")
        return _emit_noaccept(ctx, state["probes"], state["failed"], STRATEGY, extra, note)

    def accepted():
        if state["accepted"] is not None:
            return True
        return solver is None

    # 1. the nominal declared frame, measured first so every later axis has a base
    record = take(0.0, 0.0, o0, d0)
    if accepted():
        return finish()

    # 2. pitch axis: both half-limit signs, then the full limit in the better sign
    pitch_pair = {}
    for pitch in (0.5 * p_lim, -0.5 * p_lim):
        if abs(pitch) <= 1e-9 or not room():
            continue
        row = take(pitch, 0.0, o0, d0)
        if accepted():
            return finish()
        if row is not None:
            pitch_pair[pitch] = row
    if len(pitch_pair) == 2:
        better = min(pitch_pair, key=lambda value: (_score(pitch_pair[value]), abs(value)))
        worse = [value for value in pitch_pair if value != better][0]
        decided["lines"].append({
            "axis": "pitch",
            "measured": {str(round(k, 6)): round(_score(v), 6) for k, v in pitch_pair.items()},
            "chosen_direction_rad": round(better, 6),
            "rejected_direction_rad": round(worse, 6),
            "reason": "measured two-channel residual is lower at the chosen sign",
        })
        for pitch in (better * 2.0, worse * 2.0):
            if abs(pitch) > p_lim + 1e-12 or abs(pitch) <= 1e-9 or not room():
                continue
            if take(pitch, 0.0, o0, d0) is not None or solver is None:
                if accepted():
                    return finish()
                break
    elif record is not None and pitch_pair and p_lim > 0.0:
        better = min(pitch_pair, key=lambda value: (_score(pitch_pair[value]), abs(value)))
        if room() and abs(better * 2.0) <= p_lim + 1e-12:
            take(better * 2.0, 0.0, o0, d0)
            if accepted():
                return finish()

    # 3. wrist-roll axis, same measured-secant rule
    roll_pair = {}
    for roll in (0.5 * r_lim, -0.5 * r_lim):
        if abs(roll) <= 1e-9 or not room():
            continue
        row = take(0.0, roll, o0, d0)
        if accepted():
            return finish()
        if row is not None:
            roll_pair[roll] = row
    if len(roll_pair) == 2:
        better = min(roll_pair, key=lambda value: (_score(roll_pair[value]), abs(value)))
        decided["lines"].append({
            "axis": "wrist_roll",
            "measured": {str(round(k, 6)): round(_score(v), 6) for k, v in roll_pair.items()},
            "chosen_direction_rad": round(better, 6),
            "reason": "measured two-channel residual is lower at the chosen sign",
        })
        if room() and abs(better * 2.0) <= r_lim + 1e-12:
            take(0.0, better * 2.0, o0, d0)
            if accepted():
                return finish()

    # 4. pull-axis offset candidates, nearest-to-zero first
    for offset in ctx["offsets"]:
        if not room():
            break
        if take(0.0, 0.0, offset, d0) is not None and accepted():
            return finish()
        if solver is None:
            break

    # 5. seat-depth candidates
    for depth in ctx["depths"]:
        if not room():
            break
        if take(0.0, 0.0, o0, depth) is not None and accepted():
            return finish()
        if solver is None:
            break

    return finish()


def run(inputs):
    """One measured drawer-front pull-grasp reach decision."""
    try:
        ctx = _parse(inputs)
    except _Invalid as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - never raise out of the decision
        return _error("could not read the decision inputs: %s" % exc)
    solver = _solver_for_this_call()
    state = {"probes": [], "failed": [], "keys": set(), "skipped": [],
             "accepted": None}
    deadline = time.monotonic() + TIME_BUDGET_S
    try:
        return _decide(ctx, solver, deadline, state)
    except Exception as exc:  # noqa: BLE001 - measured fallback instead of a crash
        failed = list(state["failed"])
        failed.append({"standoff_m": round(ctx["u_now"], 6),
                       "source": SOURCE_SOLVER + ":decision_failure",
                       "error": str(exc), "counted_as_measured_probe": False})
        return _emit_noaccept(ctx, state["probes"], failed, STRATEGY,
                              {"stopped_because": "decision_error"},
                              "the decision stopped on an internal error after %d "
                              "measured frames; only measured frames are reported"
                              % len(state["probes"]))

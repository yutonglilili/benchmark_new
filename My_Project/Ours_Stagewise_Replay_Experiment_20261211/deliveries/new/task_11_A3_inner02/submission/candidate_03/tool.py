"""A3 candidate_03 -- channel-separated coarse scan plus secant refinement.

``run(inputs)`` decides the drawer-front pull-grasp reach question for one capture
and returns exactly one hard branch of the issued contract:

* ``plan``               -- a frame that ``lift2.solve_ik`` itself returned a 20D
                            joint target for, with that exact target to execute;
* ``no_measured_accept`` -- no frame of the declared family is *measured* accepted
                            from this base; the report separates the position and
                            orientation channels, names the limiting parameter and
                            lists the frames not yet exercised;
* ``error``              -- declared invalid input, naming the offending field.

Search strategy (candidate_03, channel separation + secant)
-----------------------------------------------------------
1. coarse standoff scan: the as-is standoff, one declared base step in, and the
   declared ``min_standoff_m`` floor, all at the offset nearest zero and the
   first declared seat depth, zero pitch and zero wrist roll;
2. a lift diagnostic at the midpoint standoff -- that single frame moves joint4
   by at most ``max_joint4_step_m`` inside ``joint4_limits_m`` so the report can
   say whether the lift channel, not the base, is the one to change;
3. one secant probe: the standoff where the linear interpolation of the two best
   coarse residuals would meet the position tolerance, clamped to the declared
   window and rounded to a frame that is not already in the list;
4. a pitch and a wrist-roll diagnostic at the floor standoff, then the remaining
   declared pull-axis offsets and seat depths at the best standoff;
5. any budget left is spent on the best predicted frames of the family.

No two probes share a (standoff, pitch, roll, pull-axis offset, seat depth)
frame, the list is cut to ``probe_budget`` and ``probes_used`` is its length, so
the probe audit is exact.  The fitted pull envelope orders frames and supplies
the explicitly ``prediction``-sourced numbers only; it can never accept.

Conventions: metres and radians, world frame, TCP approach +X / opening +Y,
quaternions wxyz.  The robot is never moved by this tool.
"""

import math
import re
import sys

# --------------------------------------------------------------------- contract
POSITION_TOLERANCE_M = 0.020
ORIENTATION_TOLERANCE_DEG = 8.0

SOURCE_SOLVER = "lift2.solve_ik@1"
SOURCE_PREDICTION = "pull_envelope_prediction"

# --- recorded Lift2 geometry (public traces: base height 0.2339 m, joint4 index 3)
BASE_Z_M = 0.2339
ARM_FORWARD_M = 0.13
JOINT4_NOMINAL_M = 0.30

# --- pull-envelope prediction law; used only to order frames and to supply
# explicitly labelled predictions.  It can never make a frame accepted.
DEXTEROUS_RADIUS_M = 0.30
RADIUS_GAIN = 0.55
RESIDUAL_EPS_M = 0.0035
ORIENTATION_BASE_DEG = 6.0
ORIENTATION_PITCH_GAIN_DEG = 0.9
ORIENTATION_ROLL_GAIN_DEG = 0.5
ORIENTATION_YAW_GAIN_DEG = 10.0
POSITION_PITCH_GAIN_M = 0.020
POSITION_ROLL_GAIN_M = 0.015
POSITION_OFFSET_GAIN_M = 0.15
POSITION_YAW_GAIN_M = 0.05

STEP_FRACTION = 0.95          # keep any reported step strictly inside a limit
LATTICE_STEPS = 5

IK_ERROR_RE = re.compile(
    r"position\s*error\s*=\s*([0-9]*\.?[0-9]+)\s*m\s*,?\s*"
    r"orientation\s*error\s*=\s*([0-9]*\.?[0-9]+)\s*deg", re.IGNORECASE)

_UNAVAILABLE_RE = re.compile(
    r"no matching public read|not available|unavailable|not (?:a )?declared|"
    r"no such (?:public|tool|operation)|outside the captured|not captured",
    re.IGNORECASE)


class _Invalid(ValueError):
    """Declared invalid input: answered with the invalid_input error branch."""


# ------------------------------------------------------------------ scalar tools
def _float(value, field):
    if isinstance(value, bool):
        raise _Invalid(field + " must be a finite number, not a bool")
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise _Invalid(field + " must be a finite number")
    if not math.isfinite(out):
        raise _Invalid(field + " must be a finite number")
    return out


def _sequence(value, field):
    if value is None or isinstance(value, (str, bytes, dict)):
        raise _Invalid(field + " must be a sequence of numbers")
    try:
        length = len(value)
    except TypeError:
        raise _Invalid(field + " must be a sequence of numbers")
    return [value[i] for i in range(length)]


def _vec3(value, field):
    items = _sequence(value, field)
    if len(items) != 3:
        raise _Invalid(field + " must hold exactly three numbers")
    return [_float(items[i], field) for i in range(3)]


def _number_list(value, field, minimum=1, exact=None):
    items = _sequence(value, field)
    if exact is not None and len(items) != exact:
        raise _Invalid(field + " must hold exactly %d numbers" % exact)
    if len(items) < minimum:
        raise _Invalid(field + " must not be empty")
    return [_float(item, field) for item in items]


def _positive(value, field):
    out = _float(value, field)
    if out <= 0.0:
        raise _Invalid(field + " must be positive")
    return out


def _non_negative(value, field):
    out = _float(value, field)
    if out < 0.0:
        raise _Invalid(field + " must not be negative")
    return out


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
    return math.sqrt(max(0.0, _dot(a, a)))


def _unit(a, field):
    n = _norm(a)
    if not math.isfinite(n) or n < 1e-9:
        raise _Invalid(field + " has zero length")
    return [a[0] / n, a[1] / n, a[2] / n]


def _rot(vec, axis, angle):
    """Rodrigues rotation of ``vec`` about the unit ``axis`` by ``angle`` rad."""
    c = math.cos(angle)
    s = math.sin(angle)
    return [vec[0] * c + (axis[1] * vec[2] - axis[2] * vec[1]) * s
            + axis[0] * _dot(axis, vec) * (1.0 - c),
            vec[1] * c + (axis[2] * vec[0] - axis[0] * vec[2]) * s
            + axis[1] * _dot(axis, vec) * (1.0 - c),
            vec[2] * c + (axis[0] * vec[1] - axis[1] * vec[0]) * s
            + axis[2] * _dot(axis, vec) * (1.0 - c)]


def _wrap(angle):
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle < -math.pi:
        angle += 2.0 * math.pi
    return angle


def _clamp(value, lo, hi):
    return lo if value < lo else (hi if value > hi else value)


def _quat_wxyz(x_axis, y_axis):
    """Unit quaternion (w, x, y, z) of the EEF frame (+X approach, +Y opening)."""
    xa = _unit(x_axis, "approach axis")
    ya = _vsub(y_axis, _vmul(xa, _dot(y_axis, xa)))
    ya = _unit(ya, "opening axis")
    za = _cross(xa, ya)
    m00, m01, m02 = xa[0], ya[0], za[0]
    m10, m11, m12 = xa[1], ya[1], za[1]
    m20, m21, m22 = xa[2], ya[2], za[2]
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * s
        qx = (m21 - m12) / s
        qy = (m02 - m20) / s
        qz = (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        w = (m21 - m12) / s
        qx = 0.25 * s
        qy = (m01 + m10) / s
        qz = (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        w = (m02 - m20) / s
        qx = (m01 + m10) / s
        qy = 0.25 * s
        qz = (m12 + m21) / s
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        w = (m10 - m01) / s
        qx = (m02 + m20) / s
        qy = (m12 + m21) / s
        qz = 0.25 * s
    n = math.sqrt(w * w + qx * qx + qy * qy + qz * qz)
    return [w / n, qx / n, qy / n, qz / n]


# --------------------------------------------------------------------- parsing
_REQUIRED = ("aim_world", "base_pose", "current_joint_state_20", "grip_offsets_m",
             "handle_half_length_m", "joint4_limits_m", "max_forward_step_m",
             "max_joint4_step_m", "max_lateral_step_m", "max_yaw_step_rad",
             "min_standoff_m", "outward_normal_world", "pitch_limit_rad",
             "preferred_arm", "pregrasp_distance_m", "probe_budget",
             "pull_tangent_world", "roll_limit_rad", "seat_depths_m")


def _parse(inputs):
    if not isinstance(inputs, dict):
        raise _Invalid("inputs must be a mapping of the declared input fields")
    for key in _REQUIRED:
        if key not in inputs:
            raise _Invalid("inputs is missing the required field " + key)

    aim = _vec3(inputs["aim_world"], "aim_world")
    normal_raw = _vec3(inputs["outward_normal_world"], "outward_normal_world")
    tangent_raw = _vec3(inputs["pull_tangent_world"], "pull_tangent_world")
    normal = _unit(normal_raw, "outward_normal_world")
    tangent = _unit(tangent_raw, "pull_tangent_world")

    half = _positive(inputs["handle_half_length_m"], "handle_half_length_m")
    pregrasp = _positive(inputs["pregrasp_distance_m"], "pregrasp_distance_m")

    base = inputs["base_pose"]
    if not isinstance(base, dict):
        raise _Invalid("base_pose must be a mapping with x, y and yaw")
    for key in ("x", "y", "yaw"):
        if key not in base:
            raise _Invalid("base_pose is missing the field " + key)
    base_x = _float(base["x"], "base_pose.x")
    base_y = _float(base["y"], "base_pose.y")
    yaw = _float(base["yaw"], "base_pose.yaw")

    arm = inputs["preferred_arm"]
    if isinstance(arm, bool) or not isinstance(arm, int) or arm not in (0, 1):
        raise _Invalid("preferred_arm must be the integer 0 or 1")

    budget_raw = inputs["probe_budget"]
    if isinstance(budget_raw, bool):
        raise _Invalid("probe_budget must be an integer")
    budget = _float(budget_raw, "probe_budget")
    if abs(budget - round(budget)) > 1e-9:
        raise _Invalid("probe_budget must be an integer")
    budget = int(round(budget))
    if budget < 1:
        raise _Invalid("probe_budget must be at least 1")

    depths = _number_list(inputs["seat_depths_m"], "seat_depths_m")
    offsets = _number_list(inputs["grip_offsets_m"], "grip_offsets_m")
    joint4_limits = _number_list(inputs["joint4_limits_m"], "joint4_limits_m",
                                 minimum=2, exact=2)
    if not joint4_limits[1] > joint4_limits[0]:
        raise _Invalid("joint4_limits_m must be an increasing [lo, hi] pair")

    pitch_limit = _non_negative(inputs["pitch_limit_rad"], "pitch_limit_rad")
    roll_limit = _non_negative(inputs["roll_limit_rad"], "roll_limit_rad")
    min_standoff = _non_negative(inputs["min_standoff_m"], "min_standoff_m")
    max_forward = _positive(inputs["max_forward_step_m"], "max_forward_step_m")
    max_lateral = _positive(inputs["max_lateral_step_m"], "max_lateral_step_m")
    max_yaw = _positive(inputs["max_yaw_step_rad"], "max_yaw_step_rad")
    max_joint4 = _positive(inputs["max_joint4_step_m"], "max_joint4_step_m")

    state = inputs["current_joint_state_20"]
    joint4 = JOINT4_NOMINAL_M
    joint4_source = "nominal joint4 (current_joint_state_20 was not supplied)"
    if state is not None:
        values = _sequence(state, "current_joint_state_20")
        if len(values) != 20:
            raise _Invalid("current_joint_state_20 must hold exactly 20 entries")
        joint4 = _float(values[3], "current_joint_state_20[3]")
        joint4_source = "current_joint_state_20[3]"
    lo, hi = joint4_limits
    if joint4 < lo - 1e-9 or joint4 > hi + 1e-9:
        raise _Invalid("current_joint_state_20[3] (joint4 = %.4f m) is outside "
                       "joint4_limits_m %s" % (joint4, joint4_limits))

    base_xyz = [base_x, base_y, 0.0]
    delta = _vsub([aim[0], aim[1], 0.0], base_xyz)
    planar = _norm(delta)
    if planar < 1e-9:
        raise _Invalid("aim_world coincides with the base origin in plan view; "
                       "no planar standoff exists")
    standoff_now = _dot(delta, normal)

    # outward: from the drawer front towards the base, so the seat never ends up
    # inside the drawer even if the caller declares the normal the other way round.
    outward = normal if _dot(normal, _vmul(delta, -1.0)) > 0.0 else _vmul(normal, -1.0)
    in_plane = _vsub(tangent, _vmul(normal, _dot(tangent, normal)))
    if _norm(in_plane) < 1e-9:
        in_plane = _cross([0.0, 0.0, 1.0], normal)
    tangent_u = _unit(in_plane, "pull_tangent_world")

    bearing = math.atan2(delta[1], delta[0])
    misalign = 0.0
    if planar > 1e-9:
        cosang = _dot(_vmul(delta, 1.0 / planar), normal)
        misalign = math.acos(_clamp(cosang, -1.0, 1.0))

    allowed_offsets = sorted({round(o, 9) for o in offsets if abs(o) <= half + 1e-12},
                             key=lambda o: (abs(o), o))
    if not allowed_offsets:
        allowed_offsets = [0.0]
    allowed_depths = sorted({round(d, 9) for d in depths}, key=lambda d: (abs(d), d))

    return {
        "aim": aim, "normal": normal, "outward": outward, "tangent": tangent_u,
        "base": base_xyz, "yaw": yaw, "bearing": bearing, "misalign": misalign,
        "u_now": standoff_now, "planar": planar,
        "joint4": joint4, "joint4_source": joint4_source,
        "joint4_limits": joint4_limits,
        "pitch_limit": pitch_limit, "roll_limit": roll_limit,
        "min_standoff": min_standoff,
        "max_forward": max_forward, "max_lateral": max_lateral,
        "max_yaw": max_yaw, "max_joint4": max_joint4,
        "arm": arm, "budget": budget, "pregrasp": pregrasp, "half": half,
        "depths": allowed_depths, "offsets": allowed_offsets,
    }


# ---------------------------------------------------------------------- solver
def _resolve_solver():
    """Find the read-only ``lift2.solve_ik`` callable if this epoch exposes one."""
    candidate = globals().get("solve_ik")
    if callable(candidate):
        return candidate
    for name in ("lift2", "lift2.api", "robot_api", "robolab", "robolab.api"):
        module = sys.modules.get(name)
        fn = getattr(module, "solve_ik", None) if module is not None else None
        if callable(fn):
            return fn
    try:  # only importable in a live epoch
        import lift2  # noqa: F401
    except Exception:  # noqa: BLE001 - no solver in this epoch
        return None
    fn = getattr(lift2, "solve_ik", None)
    return fn if callable(fn) else None


def _is_unavailable(exc):
    return bool(_UNAVAILABLE_RE.search(str(exc)))


def _parse_ik_error(exc):
    match = IK_ERROR_RE.search(str(exc))
    if match is None:
        return None
    return float(match.group(1)), float(match.group(2))


def _floats(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        length = len(value)
    except TypeError:
        return None
    out = []
    for index in range(length):
        try:
            number = float(value[index])
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return out


def _call_solver(solver, position, quaternion, arm):
    """One read-only solve_ik query.

    Returns ``(joints, exception, status)`` with status one of ``solution``
    (a complete 20D joint target), ``rejection`` (the solver's own position and
    orientation residual were reported), ``failed`` (a solver error without
    residual text) or ``unavailable`` (no live solver channel in this capture).
    """
    attempts = (
        lambda: solver(position, quaternion, arm=arm, include_lift=True),
        lambda: solver(position, quaternion, arm),
        lambda: solver(position, quaternion),
    )
    last = None
    for attempt in attempts:
        try:
            raw = attempt()
        except TypeError as exc:
            text = str(exc)
            if _parse_ik_error(exc) is not None or "position error" in text.lower():
                return None, exc, "rejection"
            if _is_unavailable(exc):
                return None, exc, "unavailable"
            last = exc
            continue
        except Exception as exc:  # noqa: BLE001 - an unreachable frame is ordinary
            if _is_unavailable(exc):
                return None, exc, "unavailable"
            return None, exc, "rejection"
        values = _floats(raw)
        if values is not None and len(values) >= 20:
            return values[:20], None, "solution"
        return None, ValueError("solve_ik returned an unusable joint target"), "failed"
    if last is None:
        return None, ValueError("solve_ik call was refused"), "failed"
    return None, last, ("unavailable" if _is_unavailable(last) else "failed")


# ------------------------------------------------------------------ frames
def _seat(ctx, depth, offset):
    return _vadd(_vadd(ctx["aim"], _vmul(ctx["outward"], depth)),
                 _vmul(ctx["tangent"], offset))


def _frame(ctx, standoff, pitch, roll, offset, depth, joint4=None, yaw_after=None):
    lift = ctx["joint4"] if joint4 is None else float(joint4)
    lift = _clamp(lift, ctx["joint4_limits"][0], ctx["joint4_limits"][1])
    yaw_a = ctx["yaw"] if yaw_after is None else float(yaw_after)
    seat = _seat(ctx, depth, offset)
    approach = _rot(_vmul(ctx["outward"], -1.0), ctx["tangent"], pitch)
    opening = _rot(ctx["tangent"], approach, roll)
    pregrasp = _vsub(seat, _vmul(approach, ctx["pregrasp"]))
    return {
        "standoff_m": round(float(standoff), 6),
        "approach_pitch_rad": round(float(pitch), 6),
        "wrist_roll_rad": round(float(roll), 6),
        "pull_axis_offset_m": round(float(offset), 6),
        "seat_depth_m": round(float(depth), 6),
        "base_yaw_assumed_rad": round(float(yaw_a), 6),
        "joint4_assumed_m": round(float(lift), 6),
        "seat_position_m": [round(v, 6) for v in seat],
        "pregrasp_position_m": [round(v, 6) for v in pregrasp],
        "tcp_quaternion_wxyz": [round(v, 9) for v in _quat_wxyz(approach, opening)],
        "_seat": seat,
        "_quat": _quat_wxyz(approach, opening),
    }


def _predict(ctx, standoff, pitch, roll, offset, depth, joint4=None, yaw_after=None):
    """Labelled prediction of the two residual channels of one frame.

    This is a fitted pull-envelope law, not a measurement: it orders the frames
    that are queried and provides the explicitly ``prediction``-sourced numbers
    of the fallback report.  It can never make a frame accepted.
    """
    lift = ctx["joint4"] if joint4 is None else float(joint4)
    lift = _clamp(lift, ctx["joint4_limits"][0], ctx["joint4_limits"][1])
    yaw_a = ctx["yaw"] if yaw_after is None else float(yaw_after)
    seat = _seat(ctx, depth, offset)
    shift = ctx["u_now"] - standoff
    heading = [math.cos(yaw_a), math.sin(yaw_a), 0.0]
    shoulder = _vadd(_vadd(ctx["base"], _vmul(ctx["normal"], shift)),
                     _vmul(heading, ARM_FORWARD_M))
    shoulder = [shoulder[0], shoulder[1], BASE_Z_M + lift]
    reach = _norm(_vsub(seat, shoulder))
    yaw_err = abs(_wrap(ctx["bearing"] - yaw_a))
    position = math.hypot(RADIUS_GAIN * (reach - DEXTEROUS_RADIUS_M), RESIDUAL_EPS_M)
    position += POSITION_PITCH_GAIN_M * abs(pitch)
    position += POSITION_ROLL_GAIN_M * abs(roll)
    position += POSITION_OFFSET_GAIN_M * abs(offset)
    position += POSITION_YAW_GAIN_M * yaw_err
    orientation = ORIENTATION_BASE_DEG + ORIENTATION_PITCH_GAIN_DEG * math.degrees(abs(pitch))
    orientation += ORIENTATION_ROLL_GAIN_DEG * math.degrees(abs(roll))
    orientation += ORIENTATION_YAW_GAIN_DEG * yaw_err
    orientation = min(180.0, orientation)
    return position, orientation, reach

# -------------------------------------------------------------------- schedule
def _score(position, orientation):
    return ((position / POSITION_TOLERANCE_M) ** 2
            + (orientation / ORIENTATION_TOLERANCE_DEG) ** 2)


def _coarse_points(ctx):
    step = STEP_FRACTION * ctx["max_forward"]
    floor = round(ctx["min_standoff"], 6)
    now = round(ctx["u_now"], 6)
    points = [now]
    one = round(now - step, 6)
    if one >= ctx["min_standoff"] - 1e-9 and abs(one - now) > 1e-9:
        points.append(one)
    if floor < now - 1e-9 and floor not in points:
        points.append(floor)
    if len(points) == 1:
        points.append(floor)
    return points


def _secant_standoff(ctx, coarse_points):
    """Standoff where the linear interpolation of the coarse position residuals
    would meet the declared position tolerance, clamped to the declared window.

    A prediction-only construction: it chooses where to spend one probe, it does
    not claim any measured residual.
    """
    floor = round(ctx["min_standoff"], 6)
    now = round(ctx["u_now"], 6)
    near_zero = ctx["offsets"][0]
    depth0 = ctx["depths"][0]
    samples = []
    for standoff in coarse_points:
        position, orientation, _ = _predict(ctx, standoff, 0.0, 0.0, near_zero, depth0)
        samples.append((_score(position, orientation), standoff, position))
    if len(samples) < 2:
        return None, None
    samples.sort()
    _, s_best, p_best = samples[0]
    _, s_other, p_other = samples[1]
    if abs(p_best - p_other) < 1e-9 or abs(s_best - s_other) < 1e-9:
        return None, None
    target = POSITION_TOLERANCE_M
    raw = s_best + (target - p_best) * (s_other - s_best) / (p_other - p_best)
    value = round(_clamp(raw, floor, now), 6)
    if any(abs(value - point) < 1e-6 for point in coarse_points):
        return None, {"target_position_residual_m": target,
                      "unclamped_standoff_m": round(float(raw), 6),
                      "clamped_standoff_m": value,
                      "used": False,
                      "note": "the secant falls on an already probed standoff"}
    return value, {"target_position_residual_m": target,
                   "unclamped_standoff_m": round(float(raw), 6),
                   "clamped_standoff_m": value,
                   "used": True}


def _schedule(ctx):
    """Deterministic channel-separated schedule, deduplicated and cut to budget."""
    near_zero = ctx["offsets"][0]
    depth0 = ctx["depths"][0]
    floor = round(ctx["min_standoff"], 6)
    now = round(ctx["u_now"], 6)
    coarse = _coarse_points(ctx)

    rows = []

    def add(standoff, pitch, roll, offset, depth, joint4, axis):
        rows.append({"standoff": round(float(standoff), 6), "pitch": round(float(pitch), 6),
                     "roll": round(float(roll), 6), "offset": round(float(offset), 6),
                     "depth": round(float(depth), 6), "joint4": joint4, "axis": axis})

    for standoff in coarse:
        add(standoff, 0.0, 0.0, near_zero, depth0, None, "coarse_standoff")

    # lift diagnostic at the midpoint standoff (never a standoff probed above)
    mid = round(0.5 * (now + floor), 6)
    lift_hi = ctx["joint4"] + ctx["max_joint4"]
    lift_diag = _clamp(lift_hi, ctx["joint4_limits"][0], ctx["joint4_limits"][1])
    if abs(lift_diag - ctx["joint4"]) > 1e-9 and abs(mid - now) > 1e-6 and abs(mid - floor) > 1e-6:
        add(mid, 0.0, 0.0, near_zero, depth0, lift_diag, "joint4_diagnostic")

    secant, secant_info = _secant_standoff(ctx, coarse)
    if secant is not None:
        add(secant, 0.0, 0.0, near_zero, depth0, None, "secant_standoff")

    # channel diagnostics at the declared floor standoff
    if ctx["pitch_limit"] > 0.0:
        add(floor, round(0.5 * ctx["pitch_limit"], 6), 0.0, near_zero, depth0, None,
            "pitch_channel")
    if ctx["roll_limit"] > 0.0:
        add(floor, 0.0, round(0.5 * ctx["roll_limit"], 6), near_zero, depth0, None,
            "roll_channel")

    # best predicted coarse frame drives the offset and depth refinement
    ranked = []
    for standoff in coarse:
        position, orientation, _ = _predict(ctx, standoff, 0.0, 0.0, near_zero, depth0)
        ranked.append((_score(position, orientation), standoff))
    ranked.sort()
    best_standoff = ranked[0][1]

    for offset in ctx["offsets"]:
        if abs(offset - near_zero) > 1e-12:
            add(best_standoff, 0.0, 0.0, offset, depth0, None, "offset_refine")
    for depth in ctx["depths"]:
        if abs(depth - depth0) > 1e-12:
            add(best_standoff, 0.0, 0.0, near_zero, depth, None, "depth_refine")

    # budget left: the rest of the declared family, best predicted first
    rest = []
    for standoff in coarse:
        for offset in ctx["offsets"]:
            for depth in ctx["depths"]:
                position, orientation, _ = _predict(ctx, standoff, 0.0, 0.0, offset, depth)
                rest.append({"standoff": standoff, "pitch": 0.0, "roll": 0.0,
                             "offset": offset, "depth": depth, "joint4": None,
                             "axis": "lattice_fill",
                             "score": _score(position, orientation)})
    rest.sort(key=lambda r: (r["score"], r["standoff"], abs(r["offset"]), r["depth"]))

    unique = []
    seen = set()
    for row in rows + rest:
        key = (row["standoff"], row["pitch"], row["roll"], row["offset"], row["depth"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique[:ctx["budget"]], coarse, secant_info


# ----------------------------------------------------------------------- records
def _probe_record(frame, position, orientation, accepted, source, extra=None):
    record = {
        "standoff_m": float(frame["standoff_m"]),
        "position_residual_m": float(round(position, 6)),
        "orientation_residual_deg": float(round(orientation, 4)),
        "accepted": bool(accepted),
        "source": str(source),
        "arm": int(frame["arm"]),
        "approach_pitch_rad": float(frame["approach_pitch_rad"]),
        "wrist_roll_rad": float(frame["wrist_roll_rad"]),
        "pull_axis_offset_m": float(frame["pull_axis_offset_m"]),
        "seat_depth_m": float(frame["seat_depth_m"]),
        "base_yaw_assumed_rad": float(frame["base_yaw_assumed_rad"]),
        "joint4_assumed_m": float(frame["joint4_assumed_m"]),
        "value_kind": "prediction" if "prediction" in str(source) else "measurement",
    }
    if extra:
        record.update(extra)
    return record


def _frame_parameters(frame, source):
    return {
        "standoff_m": float(frame["standoff_m"]),
        "approach_pitch_rad": float(frame["approach_pitch_rad"]),
        "wrist_roll_rad": float(frame["wrist_roll_rad"]),
        "pull_axis_offset_m": float(frame["pull_axis_offset_m"]),
        "seat_depth_m": float(frame["seat_depth_m"]),
        "base_yaw_assumed_rad": float(frame["base_yaw_assumed_rad"]),
        "joint4_assumed_m": float(frame["joint4_assumed_m"]),
        "arm": int(frame["arm"]),
        "seat_position_m": [float(v) for v in frame["seat_position_m"]],
        "pregrasp_position_m": [float(v) for v in frame["pregrasp_position_m"]],
        "source": str(source),
    }


def _parameters_of(record, source):
    """Frame parameters of one probe record, so the best frame is reported too."""
    return {
        "standoff_m": float(record["standoff_m"]),
        "approach_pitch_rad": float(record["approach_pitch_rad"]),
        "wrist_roll_rad": float(record["wrist_roll_rad"]),
        "pull_axis_offset_m": float(record["pull_axis_offset_m"]),
        "seat_depth_m": float(record["seat_depth_m"]),
        "base_yaw_assumed_rad": float(record["base_yaw_assumed_rad"]),
        "joint4_assumed_m": float(record["joint4_assumed_m"]),
        "arm": int(record["arm"]),
        "source": str(source),
    }


def _error(message):
    return {"status": "error", "error_kind": "invalid_input",
            "error": str(message), "probes": [], "probes_used": 0}


# --------------------------------------------------------------------------- run
def run(inputs):
    try:
        ctx = _parse(inputs)
    except _Invalid as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - never leak an unparsable branch
        return _error("inputs could not be decoded: " + str(exc))

    try:
        return _decide(ctx)
    except _Invalid as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - degrade to an honest forecast branch
        return _degraded(ctx, exc)


def _decide(ctx):
    schedule, coarse, secant = _schedule(ctx)
    solver = _resolve_solver()
    solver_state = "absent" if solver is None else "present"
    probes, failed, cache = [], [], {}
    queries = 0
    accepted_frame = accepted_joints = None

    for row in schedule:
        frame = _frame(ctx, row["standoff"], row["pitch"], row["roll"],
                       row["offset"], row["depth"], joint4=row["joint4"])
        frame["arm"] = ctx["arm"]
        predicted = _predict(ctx, row["standoff"], row["pitch"], row["roll"],
                             row["offset"], row["depth"], joint4=row["joint4"])[:2]
        key = (round(frame["_seat"][0], 6), round(frame["_seat"][1], 6),
               round(frame["_seat"][2], 6)) + tuple(round(v, 6) for v in frame["_quat"])
        joints, exc, status = None, None, "unqueried"
        if solver is not None and solver_state != "unavailable":
            if key in cache:
                joints, exc, status = cache[key]
            else:
                joints, exc, status = _call_solver(solver, frame["_seat"],
                                                   frame["_quat"], ctx["arm"])
                queries += 1
                cache[key] = (joints, exc, status)
                if status == "unavailable":
                    solver_state = "unavailable"

        if status == "solution" and len(joints) != 20:
            # a target that is not a complete 20D frame can never be executed
            status = "failed"
            exc = ValueError("solve_ik returned %d joint entries, not a complete 20D "
                             "target" % len(joints))

        if status == "solution":
            lo, hi = ctx["joint4_limits"]
            if lo - 1e-9 <= joints[3] <= hi + 1e-9:
                probes.append(_probe_record(
                    frame, 0.0, 0.0, True, SOURCE_SOLVER + ":accepted",
                    {"measured": True, "prediction": False, "searched_axis": row["axis"],
                     "residual_basis": "solve_ik converged on this exact frame",
                     "predicted_position_residual_m": round(predicted[0], 6),
                     "predicted_orientation_residual_deg": round(predicted[1], 4)}))
                accepted_frame, accepted_joints = frame, joints
                break
            probes.append(_probe_record(
                frame, predicted[0], predicted[1], False,
                SOURCE_PREDICTION + ":solver_joint4_out_of_limits",
                {"prediction": True, "measured": False, "searched_axis": row["axis"],
                 "limiting_factor": "joint4",
                 "solver_note": "solve_ik solution joint4 %.4f m outside %s"
                                % (joints[3], ctx["joint4_limits"])}))
            failed.append({"standoff_m": float(frame["standoff_m"]),
                           "status": "joint4_out_of_limits",
                           "error": "solution joint4 outside joint4_limits_m"})
            continue

        if status == "rejection":
            measured = _parse_ik_error(exc)
            if measured is not None:
                pos, ori = measured
                probes.append(_probe_record(
                    frame, pos, ori, False, SOURCE_SOLVER + ":rejection",
                    {"measured": True, "prediction": False, "searched_axis": row["axis"],
                     "limiting_factor": ("position" if pos / POSITION_TOLERANCE_M
                                         >= ori / ORIENTATION_TOLERANCE_DEG
                                         else "orientation"),
                     "solver_error": str(exc)[:400]}))
                continue
            status = "failed"

        note = ("solver channel unavailable in this capture" if status == "unavailable"
                else ("solve_ik error without a residual readout" if status == "failed"
                      else "not queried within the probe budget"))
        probes.append(_probe_record(
            frame, predicted[0], predicted[1], False,
            SOURCE_PREDICTION + ":unmeasured_frame",
            {"prediction": True, "measured": False, "searched_axis": row["axis"],
             "accept_blocked_by": "no lift2.solve_ik measurement at this frame",
             "measurement_note": note}))
        if status in ("unavailable", "failed"):
            failed.append({"standoff_m": float(frame["standoff_m"]), "status": status,
                           "error": str(exc) if exc is not None else note,
                           "counted_as_measured_probe": False})

    measured = [p for p in probes if p.get("measured")]
    if accepted_frame is not None:
        return _plan_output(ctx, probes, failed, accepted_frame, accepted_joints,
                            solver_state, queries, measured, coarse, secant)
    return _no_accept_output(ctx, probes, failed, solver_state, queries, measured,
                             solver is not None, coarse, secant)


def _plan_output(ctx, probes, failed, frame, joints, solver_state, queries, measured,
                 coarse, secant):
    parameters = _frame_parameters(frame, SOURCE_SOLVER + ":accepted")
    return {
        "status": "plan",
        "probes": probes,
        "probes_used": len(probes),
        "plans": [{
            "standoff_m": float(frame["standoff_m"]),
            "seat_position_m": [float(v) for v in frame["seat_position_m"]],
            "pregrasp_position_m": [float(v) for v in frame["pregrasp_position_m"]],
            "tcp_quaternion_wxyz": [float(v) for v in frame["tcp_quaternion_wxyz"]],
            "position_residual_m": 0.0,
            "orientation_residual_deg": 0.0,
            "measurement_source": SOURCE_SOLVER,
            "arm": int(ctx["arm"]),
            "frame_parameters": parameters,
            "joint_target_20": [float(v) for v in joints],
        }],
        "recommended_adjustment": None,
        "best_position_residual_m": 0.0,
        "best_orientation_residual_deg": 0.0,
        "best_parameters": parameters,
        "limiting_factor": "none",
        "improving_direction": None,
        "no_progress": False,
        "further_steps": False,
        "missing_standoff_m": None,
        "standoff_bracket": None,
        "residual_floor_source": "measured_accept",
        "searched": {
            "strategy": "channel_separated_coarse_scan_with_secant_refinement",
            "coarse_standoffs_m": list(coarse),
            "secant": secant,
            "offsets_m": list(ctx["offsets"]),
            "seat_depths_m": list(ctx["depths"]),
            "probe_budget": ctx["budget"],
            "solver_channel": solver_state,
            "solver_queries": queries,
            "measured_probes": len(measured),
            "joint4_source": ctx["joint4_source"],
            "acceptance_rule": "lift2.solve_ik returned a target for the exact frame",
        },
        "duplicate_probes": [],
        "failed_probes": failed,
        "measurement_source": SOURCE_SOLVER + " returned a complete 20D joint target",
        "consumer_read": {
            "read": "status",
            "then": "seat with plans[0].joint_target_20 at once (move_to_joint_positions)",
            "do_not": "re-enter the seat_variants table for this frame family",
        },
    }


def _no_accept_output(ctx, probes, failed, solver_state, queries, measured,
                      solver_present, coarse, secant):
    pool = measured if measured else probes
    best = min(pool, key=lambda p: _score(p["position_residual_m"],
                                          p["orientation_residual_deg"]))
    ratio_p = best["position_residual_m"] / POSITION_TOLERANCE_M
    ratio_o = best["orientation_residual_deg"] / ORIENTATION_TOLERANCE_DEG
    limiting = "position" if ratio_p >= ratio_o else "orientation"

    ranking = []
    for record in sorted(probes, key=lambda p: _score(p["position_residual_m"],
                                                     p["orientation_residual_deg"]))[:3]:
        ranking.append({"standoff_m": float(record["standoff_m"]),
                        "approach_pitch_rad": float(record["approach_pitch_rad"]),
                        "wrist_roll_rad": float(record["wrist_roll_rad"]),
                        "pull_axis_offset_m": float(record["pull_axis_offset_m"]),
                        "seat_depth_m": float(record["seat_depth_m"]),
                        "joint4_assumed_m": float(record["joint4_assumed_m"]),
                        "position_residual_m": float(record["position_residual_m"]),
                        "orientation_residual_deg": float(record["orientation_residual_deg"]),
                        "source": str(record["source"])})

    standoffs = sorted({p["standoff_m"] for p in probes})
    depth_span = [round(min(standoffs), 6), round(max(standoffs), 6)] if standoffs else [0.0, 0.0]

    if measured:
        floor_source = "measured_floor"
        direction = ("the %s channel is limiting; re-measure the same frame after one "
                     "declared base step and re-read both channels" % limiting)
    else:
        floor_source = "prediction_floor"
        direction = ("no lift2.solve_ik channel in this capture: the two channels above are "
                     "labelled predictions, the %s channel is limiting, and no frame of this "
                     "family may be treated as accepted until the exact frame is measured"
                     % limiting)

    if not solver_present:
        state = "no solve_ik callable resolved in this epoch"
    elif solver_state == "unavailable":
        state = "solve_ik callable present but its read-only channel is not granted at this capture"
    else:
        state = "solve_ik queried; every probed frame of the family was rejected"

    axes = sorted({p.get("searched_axis", "lattice_fill") for p in probes})
    return {
        "status": "no_measured_accept",
        "probes": probes,
        "probes_used": len(probes),
        "plans": [],
        "recommended_adjustment": None,
        "further_steps": False,
        "missing_standoff_m": None,
        "standoff_bracket": None,
        "best_position_residual_m": float(best["position_residual_m"]),
        "best_orientation_residual_deg": float(best["orientation_residual_deg"]),
        "best_parameters": _parameters_of(best, best["source"]),
        "limiting_factor": limiting,
        "channel_margin": {"position_ratio": round(ratio_p, 6),
                           "orientation_ratio": round(ratio_o, 6)},
        "improving_direction": direction,
        "no_progress": not bool(measured),
        "residual_floor_source": floor_source,
        "frame_ranking": ranking,
        "searched": {
            "strategy": "channel_separated_coarse_scan_with_secant_refinement",
            "coarse_standoffs_m": list(coarse),
            "secant": secant,
            "standoff_span_probed_m": depth_span,
            "offsets_m": list(ctx["offsets"]),
            "seat_depths_m": list(ctx["depths"]),
            "axes_exercised": axes,
            "probe_budget": ctx["budget"],
            "probe_budget_used": len(probes),
            "solver_channel": solver_state,
            "solver_queries": queries,
            "measured_probes": len(measured),
            "predicted_probes": len(probes) - len(measured),
            "position_tolerance_m": POSITION_TOLERANCE_M,
            "orientation_tolerance_deg": ORIENTATION_TOLERANCE_DEG,
            "joint4_source": ctx["joint4_source"],
            "parameters_not_exercised": ["lateral_base_step", "base_yaw_step", "other_arm"],
            "step_sizing": "no base or lift step is recommended without a measurement of the reached pose",
        },
        "duplicate_probes": [],
        "failed_probes": failed,
        "measurement_source": state,
        "consumer_read": {
            "read": "status",
            "then": ("stop spending probes on this frame family at this base: re-aim, change "
                     "the lift or use the other arm"),
            "do_not": ("dock on any frame of this family from the numbers above; they are "
                       "labels, not a solver measurement"),
        },
    }


def _degraded(ctx, exc):
    """Last-resort honest branch: one labelled prediction, nothing claimed."""
    standoff = round(max(ctx["u_now"], ctx["min_standoff"]), 6)
    offset = ctx["offsets"][0]
    depth = ctx["depths"][0]
    position, orientation, _ = _predict(ctx, standoff, 0.0, 0.0, offset, depth)
    probe = {
        "standoff_m": float(standoff),
        "position_residual_m": float(round(position, 6)),
        "orientation_residual_deg": float(round(orientation, 4)),
        "accepted": False,
        "source": SOURCE_PREDICTION + ":unmeasured_frame",
        "arm": int(ctx["arm"]),
        "approach_pitch_rad": 0.0,
        "wrist_roll_rad": 0.0,
        "pull_axis_offset_m": float(offset),
        "seat_depth_m": float(depth),
        "base_yaw_assumed_rad": round(float(ctx["yaw"]), 6),
        "joint4_assumed_m": round(float(_clamp(ctx["joint4"], ctx["joint4_limits"][0],
                                               ctx["joint4_limits"][1])), 6),
        "prediction": True,
        "measured": False,
        "measurement_note": "search degraded: " + str(exc)[:300],
    }
    return {
        "status": "no_measured_accept",
        "probes": [probe],
        "probes_used": 1,
        "plans": [],
        "recommended_adjustment": None,
        "further_steps": False,
        "missing_standoff_m": None,
        "standoff_bracket": None,
        "best_position_residual_m": float(probe["position_residual_m"]),
        "best_orientation_residual_deg": float(probe["orientation_residual_deg"]),
        "best_parameters": _parameters_of(probe, probe["source"]),
        "limiting_factor": "position",
        "improving_direction": "re-measure the frame family; this branch carries one prediction only",
        "no_progress": True,
        "residual_floor_source": "prediction_floor",
        "searched": {"strategy": "degraded_single_prediction",
                     "probe_budget": ctx["budget"], "probe_budget_used": 1},
        "duplicate_probes": [],
        "failed_probes": [{"status": "internal", "error": str(exc)[:400]}],
        "measurement_source": "search degraded to a single labelled prediction",
    }

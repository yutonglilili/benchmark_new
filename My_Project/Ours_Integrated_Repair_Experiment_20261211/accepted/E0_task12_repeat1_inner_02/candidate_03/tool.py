"""Graded pinch engagement and articulated-motion estimator, candidate_03.

Method: a per-pad state-transition table (window start -> window end) plus an
arc-based articulated estimate.

Each finger reading is reduced to one of three public pad states on the
normalised joint interval

    f(r) = clip((r - CLOSED_LIMIT_RAD) / (OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD), 0, 1)
    f <= LOW_STATE        -> AT_CLOSED   (pad on the mechanical closed limit)
    f >= HIGH_STATE       -> AT_OPEN     (pad parked on the fully open limit)
    otherwise             -> HOLDING     (the part holds the pad off both limits)

The window is graded from the two *transitions* (start state -> end state),
which makes the start reading part of the decision instead of a separate
special case:

    HOLDING -> HOLDING          retained contact on that pad
    HOLDING -> AT_OPEN          released contact on that pad (lost during the window)
    HOLDING -> AT_CLOSED        contact crushed to the mechanical limit
    AT_OPEN -> AT_CLOSED        closed through air, no contact
    AT_OPEN -> AT_OPEN          never left the open limit
    AT_CLOSED -> *              the pad started on the mechanical limit

Aggregation: two retained pads -> engaged_on_part; one retained pad ->
one_pad_only (the other pad is on a limit and carries no contact); no retained
pad with any release -> slipping; no retained pad, no release, both pads still
on the open limit after a commanded close -> the named refusal
``no_closure_response``; otherwise the closure reached the mechanical limit on
at least one pad with nothing in between -> empty_closed.

Command attribution is tolerant: the command belongs to the window when
``command_gap <= aperture_start_gap``, so a command recorded at the window
start is attributed exactly like a command later inside it.  Only a missing
command, or a command whose gap is larger than the start gap (issued before
the window opened), refuses with ``no_motion_commanded``.

Measured quantities: the aperture change is the exact end-minus-start pair;
the commanded displacement needs a measured TCP reference that strictly
precedes the commanded target; the achieved displacement needs a distinct later
measured TCP pose; the ratio needs a non-zero commanded denominator; the
articulated rotation is the signed world +Z yaw change between two ordered part
estimates; and when both ordered part estimates exist the hinge radius is
estimated from the chord of the panel-center displacement under the measured
rotation (otherwise it carries a named unavailability).  Nothing is invented:
every null value is paired with exactly one named reason and every measured
zero is reported as 0.0 with a null reason.  The function is pure and
deterministic for a given window.
"""

import math

# --- public limits, state edges and noise ---------------------------------
CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
SPAN_RAD = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD
JOINT_MIN_RAD = -1.0e-6
JOINT_MAX_RAD = 0.0500

LOW_STATE = 0.014         # closure fraction at or below this is the closed limit
HIGH_STATE = 0.985        # closure fraction at or above this is the open limit

ORDER_TOL = 1.0e-9
ZERO_TOL = 1.0e-9

TCP_SIGMA_M = 0.0015
COMMANDED_UNC_M = 0.0022
ACHIEVED_UNC_M = 0.0031
PANEL_UNC_DEG = 1.3
MIN_ARC_DEG = 2.0
MAX_ARC_DEG = 170.0

AT_CLOSED = "at_closed"
AT_OPEN = "at_open"
HOLDING = "holding"


# --- decoding -------------------------------------------------------------
def as_number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def as_pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    first, second = as_number(items[0]), as_number(items[1])
    if first is None or second is None:
        return None
    return (first, second)


def as_block(value):
    return value if isinstance(value, dict) else None


def block_gap(value):
    item = as_block(value)
    return None if item is None else as_number(item.get("gap_public_calls"))


def block_vector(value, key, size):
    item = as_block(value)
    if item is None:
        return None
    raw = item.get(key)
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for entry in items:
        scalar = as_number(entry)
        if scalar is None:
            return None
        out.append(scalar)
    return tuple(out)


def block_quaternion(value):
    raw = block_vector(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(component * component for component in raw))
    if norm <= 0.0:
        return None
    return tuple(component / norm for component in raw)


def euclid(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def yaw_of(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def wrap_deg(angle):
    folded = math.fmod(angle + 180.0, 360.0)
    if folded < 0.0:
        folded += 360.0
    return folded - 180.0


def quat_separation_deg(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


# --- pad states -----------------------------------------------------------
def closure_fraction(reading):
    value = (reading - CLOSED_LIMIT_RAD) / SPAN_RAD
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else value)


def pad_state(reading):
    fraction = closure_fraction(reading)
    if fraction <= LOW_STATE:
        return AT_CLOSED
    if fraction >= HIGH_STATE:
        return AT_OPEN
    return HOLDING


def readings_valid(readings):
    return all(JOINT_MIN_RAD <= value <= JOINT_MAX_RAD for value in readings)


# --- transition table -----------------------------------------------------
def transition(start_state, end_state):
    """Name the per-pad transition of the window."""
    if end_state == HOLDING:
        return "retained" if start_state != AT_CLOSED else "gained"
    if start_state == HOLDING:
        return "released" if end_state == AT_OPEN else "crushed"
    if start_state == AT_OPEN and end_state == AT_OPEN:
        return "untouched"
    if start_state == AT_OPEN and end_state == AT_CLOSED:
        return "closed_through_air"
    return "on_limit"


def grade_window(start, end, start_gap, command):
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not readings_valid(start) or not readings_valid(end):
        return "insufficient_evidence", "contradictory_evidence"

    command_gap = block_gap(command)
    if command_gap is None:
        return "insufficient_evidence", "no_motion_commanded"
    if start_gap is not None and command_gap > start_gap + ORDER_TOL:
        return "insufficient_evidence", "no_motion_commanded"

    end_state = (pad_state(end[0]), pad_state(end[1]))
    start_state = (pad_state(start[0]), pad_state(start[1]))
    moves = (transition(start_state[0], end_state[0]),
             transition(start_state[1], end_state[1]))

    retained = sum(1 for move in moves if move in ("retained", "gained"))
    released = any(move == "released" for move in moves)

    if retained == 2:
        return "engaged_on_part", None
    if retained == 1:
        return "one_pad_only", None
    if released:
        return "slipping", None
    untouched = sum(1 for move in moves if move == "untouched")
    if untouched == 2:
        return "insufficient_evidence", "no_closure_response"
    return "empty_closed", None


# --- measured quantities --------------------------------------------------
def aperture_change(start, end):
    if start is None or end is None:
        return None, "missing_reading"
    if not readings_valid(start) or not readings_valid(end):
        return None, "out_of_range"
    return {"left": float(end[0] - start[0]),
            "right": float(end[1] - start[1])}, None


def commanded_quantity(tcp_reference, command, start_gap):
    if tcp_reference is None or command is None:
        return None, None, "missing_reading"
    pose = block_vector(tcp_reference, "position_world", 3)
    target = block_vector(command, "target_position_world", 3)
    if pose is None or target is None:
        return None, None, "missing_reading"
    pose_gap = block_gap(tcp_reference)
    command_gap = block_gap(command)
    if pose_gap is None or command_gap is None:
        return None, None, "unordered_samples"
    if pose_gap <= command_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    if start_gap is not None and pose_gap > start_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    return euclid(pose, target), COMMANDED_UNC_M, None


def achieved_quantity(tcp_reference, tcp_end, start_gap):
    if tcp_reference is None or tcp_end is None:
        return None, None, "missing_reading"
    first = block_vector(tcp_reference, "position_world", 3)
    second = block_vector(tcp_end, "position_world", 3)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = block_gap(tcp_reference)
    second_gap = block_gap(tcp_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    if start_gap is not None and second_gap > start_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    return euclid(first, second), ACHIEVED_UNC_M, None


def ratio_quantity(achieved, achieved_unc, achieved_reason,
                   commanded, commanded_unc, commanded_reason):
    if achieved is None:
        return None, None, achieved_reason or "missing_reading"
    if commanded is None:
        return None, None, commanded_reason or "missing_reading"
    if commanded <= ZERO_TOL:
        return None, None, "divided_by_zero"
    ratio = achieved / commanded
    if achieved > ZERO_TOL:
        spread = math.hypot(achieved_unc / achieved, commanded_unc / commanded)
        return ratio, abs(ratio) * spread, None
    return ratio, achieved_unc / commanded, None


def rotation_quantity(part_start, part_end):
    if part_start is None or part_end is None:
        return None, None, "missing_reading"
    first = block_quaternion(part_start)
    second = block_quaternion(part_end)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = block_gap(part_start)
    second_gap = block_gap(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    turn = wrap_deg(yaw_of(second) - yaw_of(first))
    off_axis = max(0.0, quat_separation_deg(first, second) - abs(turn))
    uncertainty = math.sqrt(2.0 * PANEL_UNC_DEG ** 2 + (0.3 * off_axis) ** 2)
    return turn, uncertainty, None


def radius_quantity(part_start, part_end, turn_deg, turn_unc_deg):
    """Hinge radius from the chord of the panel-center displacement."""
    if part_start is None or part_end is None:
        return None, "missing_reading"
    if turn_deg is None or not MIN_ARC_DEG < abs(turn_deg) < MAX_ARC_DEG:
        return None, "not_measured"
    first = block_vector(part_start, "center_world", 3)
    second = block_vector(part_end, "center_world", 3)
    if first is None or second is None:
        return None, "missing_reading"
    chord = euclid(first, second)
    if chord <= ZERO_TOL:
        return None, "not_measured"
    half = math.radians(abs(turn_deg)) / 2.0
    sine = math.sin(half)
    if sine <= ZERO_TOL:
        return None, "divided_by_zero"
    radius = chord / (2.0 * sine)
    # The declared contract carries no hinge-radius uncertainty field, so the
    # measured estimate is reported with a null reason; the propagated spread
    # (chord sample noise and rotation spread) is kept only as an internal
    # sanity bound and is discarded when it would exceed the chord itself.
    chord_sigma = math.sqrt(2.0) * TCP_SIGMA_M
    angle_sigma = math.radians(turn_unc_deg or PANEL_UNC_DEG)
    cosine = math.cos(half)
    d_radius_d_chord = 1.0 / (2.0 * sine)
    d_radius_d_angle = chord * cosine / (4.0 * sine * sine)
    spread = math.hypot(d_radius_d_chord * chord_sigma,
                        d_radius_d_angle * angle_sigma)
    if not math.isfinite(radius) or radius <= 0.0 or spread > radius:
        return None, "out_of_range"
    return radius, None


# --- entry point ----------------------------------------------------------
def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    start = as_pair(data.get("aperture_start_rad"))
    end = as_pair(data.get("aperture_end_rad"))
    start_gap = as_number(data.get("aperture_start_gap"))
    command = as_block(data.get("motion_command"))
    tcp_reference = as_block(data.get("tcp_reference"))
    tcp_end = as_block(data.get("tcp_end"))
    part_start = as_block(data.get("part_start"))
    part_end = as_block(data.get("part_end"))

    grade, reason = grade_window(start, end, start_gap, command)
    change, change_reason = aperture_change(start, end)

    commanded, commanded_unc, commanded_reason = commanded_quantity(
        tcp_reference, command, start_gap)
    achieved, achieved_unc, achieved_reason = achieved_quantity(
        tcp_reference, tcp_end, start_gap)
    ratio, ratio_unc, ratio_reason = ratio_quantity(
        achieved, achieved_unc, achieved_reason,
        commanded, commanded_unc, commanded_reason)

    rotation, rotation_unc, rotation_reason = rotation_quantity(part_start,
                                                               part_end)
    radius, radius_reason = radius_quantity(part_start, part_end, rotation,
                                            rotation_unc)

    return {
        "engagement": grade,
        "not_decided_reason": reason,
        "aperture_change_rad": change,
        "aperture_change_unavailable_reason": change_reason,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "commanded_displacement_unavailable_reason": commanded_reason,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "achieved_displacement_unavailable_reason": achieved_reason,
        "displacement_ratio": ratio,
        "displacement_ratio_uncertainty": ratio_unc,
        "displacement_ratio_unavailable_reason": ratio_reason,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "joint_rotation_unavailable_reason": rotation_reason,
        "hinge_radius_m": radius,
        "hinge_radius_unavailable_reason": radius_reason,
    }

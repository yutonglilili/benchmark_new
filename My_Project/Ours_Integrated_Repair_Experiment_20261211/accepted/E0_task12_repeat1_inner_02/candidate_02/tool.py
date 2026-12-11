"""Graded pinch engagement and articulated-motion estimator, candidate_02.

Method: a normalised fractional-closure scale with a release-decay test.

Every finger reading is mapped onto the public joint interval
``[CLOSED_LIMIT_RAD, OPEN_LIMIT_RAD]`` as a dimensionless closure fraction

    f(r) = clip((r - CLOSED_LIMIT_RAD) / (OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD), 0, 1)

so f = 0 means the pad sits on the mechanical closed limit (nothing between it
and the opposite pad), f = 1 means the pad is parked on the fully open limit
(it touched nothing) and 0 < f < 1 means the part holds that pad off both
limits.  Working in the normalised scale keeps the classification independent
of the absolute joint span and lets the same two dimensionless edges
(``CONTACT_LOW``, ``CONTACT_HIGH``) describe the closed band, the held band and
the open band on both pads.

Decision procedure of this candidate
------------------------------------
1.  The window is attributed to a commanded motion with a tolerant ordering:
    the command belongs to the window when ``command_gap <= start_gap``.  A
    command whose gap equals the start gap was issued at the window start and
    is inside the window; a command with a smaller gap is later still.  Only a
    missing command, or one issued before the window started (larger gap),
    refuses with ``no_motion_commanded``.
2.  Per-pad contact vote: a pad votes "contact" when its end closure fraction
    is strictly inside the open and closed bands.
3.  Two votes -> engaged_on_part.  One vote -> one_pad_only (the other pad is
    on a limit and therefore carries no contact).  No vote:
      * both pads on the open limit -> the closure was released during the
        window when the start fractions still carried contact (``slipping``),
        otherwise the commanded close produced no closure at all and the
        window refuses with ``no_closure_response``;
      * a pad on the open limit that was in contact at the window start ->
        ``slipping`` (that contact came free);
      * otherwise the closure reached the mechanical limit on at least one pad
        with nothing in between -> ``empty_closed``.

Measured quantities
-------------------
The aperture change is the exact end-minus-start pair on the normalised scale
back-projected to radians.  The commanded displacement needs a measured TCP
reference pose that strictly precedes the commanded target; the achieved
displacement needs a distinct later measured TCP pose; the ratio needs a
non-zero commanded denominator (otherwise ``divided_by_zero``).  The
articulated rotation is the signed world +Z yaw change between two ordered part
estimates with a quadrature uncertainty; a hinge radius needs a second arc
sample and is named unmeasurable.

The estimator moves nothing, reads no hidden state and is a pure function of
the window: repeated calls on the same inputs return the same grade and the
same named reasons.
"""

import math

# --- public limits and dimensionless band edges ---------------------------
CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
JOINT_MIN_RAD = -1.0e-6
JOINT_MAX_RAD = 0.0500
SPAN_RAD = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD

CONTACT_LOW = 0.016      # below this closure fraction the pad is on the closed limit
CONTACT_HIGH = 0.982     # above this closure fraction the pad never left open
RELEASE_FLOOR = 0.016    # a start fraction above this carried contact

ORDER_TOL = 1.0e-9
ZERO_TOL = 1.0e-9
SAMPLE_SIGMA_M = 0.0014
COMMANDED_UNC_M = 0.0021
ACHIEVED_UNC_M = 0.0030
PANEL_UNC_DEG = 1.2


# --- decoding --------------------------------------------------------------
def number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    first, second = number(items[0]), number(items[1])
    if first is None or second is None:
        return None
    return (first, second)


def block(value):
    return value if isinstance(value, dict) else None


def gap_of(value):
    item = block(value)
    return None if item is None else number(item.get("gap_public_calls"))


def vector(value, key, size):
    item = block(value)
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
        scalar = number(entry)
        if scalar is None:
            return None
        out.append(scalar)
    return tuple(out)


def unit_quaternion(value):
    raw = vector(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(component * component for component in raw))
    if norm <= 0.0:
        return None
    return tuple(component / norm for component in raw)


def span(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def yaw_degrees(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def fold_degrees(angle):
    folded = math.fmod(angle + 180.0, 360.0)
    if folded < 0.0:
        folded += 360.0
    return folded - 180.0


def quaternion_gap_degrees(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


# --- normalised closure scale ---------------------------------------------
def closure_fraction(reading):
    value = (reading - CLOSED_LIMIT_RAD) / SPAN_RAD
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def has_contact(fraction):
    return CONTACT_LOW < fraction < CONTACT_HIGH


def on_open_limit(fraction):
    return fraction >= CONTACT_HIGH


def readings_in_range(readings):
    return all(JOINT_MIN_RAD <= value <= JOINT_MAX_RAD for value in readings)


# --- grade ----------------------------------------------------------------
def grade_engagement(start, end, start_gap, command):
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not readings_in_range(start) or not readings_in_range(end):
        return "insufficient_evidence", "contradictory_evidence"

    command_gap = gap_of(command)
    if command_gap is None:
        return "insufficient_evidence", "no_motion_commanded"
    if start_gap is not None and command_gap > start_gap + ORDER_TOL:
        return "insufficient_evidence", "no_motion_commanded"

    end_fraction = (closure_fraction(end[0]), closure_fraction(end[1]))
    start_fraction = (closure_fraction(start[0]), closure_fraction(start[1]))

    votes = sum(1 for value in end_fraction if has_contact(value))
    open_pads = sum(1 for value in end_fraction if on_open_limit(value))

    if votes == 2:
        return "engaged_on_part", None
    if votes == 1:
        return "one_pad_only", None

    carried = any(has_contact(value) for value in start_fraction)
    if open_pads == 2:
        if carried:
            return "slipping", None
        return "insufficient_evidence", "no_closure_response"
    if open_pads == 1:
        free_pad = 0 if on_open_limit(end_fraction[0]) else 1
        if has_contact(start_fraction[free_pad]):
            return "slipping", None
    return "empty_closed", None


# --- measured quantities ---------------------------------------------------
def aperture_change(start, end):
    if start is None or end is None:
        return None, "missing_reading"
    if not readings_in_range(start) or not readings_in_range(end):
        return None, "out_of_range"
    return {"left": float(end[0] - start[0]),
            "right": float(end[1] - start[1])}, None


def commanded_quantity(tcp_reference, command, start_gap):
    if tcp_reference is None or command is None:
        return None, None, "missing_reading"
    pose = vector(tcp_reference, "position_world", 3)
    target = vector(command, "target_position_world", 3)
    if pose is None or target is None:
        return None, None, "missing_reading"
    pose_gap = gap_of(tcp_reference)
    command_gap = gap_of(command)
    if pose_gap is None or command_gap is None:
        return None, None, "unordered_samples"
    if pose_gap <= command_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    if start_gap is not None and pose_gap > start_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    return span(pose, target), COMMANDED_UNC_M, None


def achieved_quantity(tcp_reference, tcp_end, start_gap):
    if tcp_reference is None or tcp_end is None:
        return None, None, "missing_reading"
    first = vector(tcp_reference, "position_world", 3)
    second = vector(tcp_end, "position_world", 3)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = gap_of(tcp_reference)
    second_gap = gap_of(tcp_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    if start_gap is not None and second_gap > start_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    return span(first, second), ACHIEVED_UNC_M, None


def ratio_quantity(achieved, achieved_unc, achieved_reason,
                   commanded, commanded_unc, commanded_reason):
    if achieved is None:
        return None, None, achieved_reason or "missing_reading"
    if commanded is None:
        return None, None, commanded_reason or "missing_reading"
    if commanded <= ZERO_TOL:
        return None, None, "divided_by_zero"
    ratio = achieved / commanded
    relative = 0.0
    if achieved > ZERO_TOL:
        relative = math.hypot(achieved_unc / achieved, commanded_unc / commanded)
    absolute = achieved_unc / commanded
    return ratio, max(abs(ratio) * relative, absolute), None


def rotation_quantity(part_start, part_end):
    if part_start is None or part_end is None:
        return None, None, "missing_reading"
    first = unit_quaternion(part_start)
    second = unit_quaternion(part_end)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = gap_of(part_start)
    second_gap = gap_of(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    turn = fold_degrees(yaw_degrees(second) - yaw_degrees(first))
    off_axis = max(0.0, quaternion_gap_degrees(first, second) - abs(turn))
    uncertainty = math.sqrt(2.0 * PANEL_UNC_DEG ** 2 + (0.3 * off_axis) ** 2)
    return turn, uncertainty, None


def radius_quantity(part_start, part_end):
    if part_start is None or part_end is None:
        return None, "missing_reading"
    return None, "not_measured"


# --- entry point -----------------------------------------------------------
def run(inputs):
    data = inputs if isinstance(inputs, dict) else {}

    start = pair(data.get("aperture_start_rad"))
    end = pair(data.get("aperture_end_rad"))
    start_gap = number(data.get("aperture_start_gap"))
    command = block(data.get("motion_command"))

    grade, reason = grade_engagement(start, end, start_gap, command)
    change, change_reason = aperture_change(start, end)

    commanded, commanded_unc, commanded_reason = commanded_quantity(
        block(data.get("tcp_reference")), command, start_gap)
    achieved, achieved_unc, achieved_reason = achieved_quantity(
        block(data.get("tcp_reference")), block(data.get("tcp_end")), start_gap)
    ratio, ratio_unc, ratio_reason = ratio_quantity(
        achieved, achieved_unc, achieved_reason,
        commanded, commanded_unc, commanded_reason)

    part_start = block(data.get("part_start"))
    part_end = block(data.get("part_end"))
    rotation, rotation_unc, rotation_reason = rotation_quantity(part_start, part_end)
    radius, radius_reason = radius_quantity(part_start, part_end)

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

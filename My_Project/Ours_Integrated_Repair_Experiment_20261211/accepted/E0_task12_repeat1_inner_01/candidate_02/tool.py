"""Graded pinch engagement and articulated-motion estimator, candidate_02.

Method: a per-pad state vector plus a pair-state dispatch table.

Each finger reading of the window end is decoded into one of three mechanical
states by the public joint limits - ``open`` (parked at the fully open limit,
therefore no contact on that pad), ``closed`` (at the mechanical closed limit,
therefore no contact on that pad either) or ``held`` (deflected away from both
limits by a part).  One pad on either limit therefore never makes the reading
unusable; it only says what that pad did not touch.  The *pair* of states, plus
the pair of start states for a released contact, selects the engagement grade
through a table, with a small ordered precondition chain for the genuinely
non-attributable windows (missing reading, out-of-range reading, no command
inside the window, no closure at all under a command).

Command attribution is order-tolerant: a command whose public-call gap equals
``aperture_start_gap`` was issued at the window start and is inside the
window, exactly like a command with a strictly smaller gap.

Every output quantity is produced by one measurement helper that returns the
triple (value, uncertainty, unavailability reason); exactly one of the value
and the reason is populated, so a measured zero is never confused with an
unavailable quantity.
"""

import math

# public mechanical limits (metres, radians) and window constants
CLOSED_LIMIT = 0.0015
OPEN_LIMIT = 0.0435
LIMIT_TOL = 0.0005
JOINT_MIN = -1.0e-6
JOINT_MAX = 0.0500

POSE_UNCERTAINTY_M = 0.002
TWO_POSE_UNCERTAINTY_M = 0.003
ORIENTATION_UNCERTAINTY_DEG = 1.0

OPEN = "open"
CLOSED = "closed"
HELD = "held"

MISSING = "missing_reading"
UNORDERED = "unordered_samples"
OUT_OF_RANGE = "out_of_range"
DIV_ZERO = "divided_by_zero"
NOT_MEASURED = "not_measured"


# --- transport decoding ----------------------------------------------------
def as_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def as_pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    first = as_number(items[0])
    second = as_number(items[1])
    if first is None or second is None:
        return None
    return (first, second)


def as_mapping(value):
    return value if isinstance(value, dict) else None


def gap_of(value):
    mapping = as_mapping(value)
    if mapping is None:
        return None
    return as_number(mapping.get("gap_public_calls"))


def vector_of(value, key, size):
    mapping = as_mapping(value)
    if mapping is None:
        return None
    raw = mapping.get(key)
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    numbers = []
    for item in items:
        number = as_number(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def unit_quaternion(value):
    raw = vector_of(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(component * component for component in raw))
    if norm <= 0.0:
        return None
    return tuple(component / norm for component in raw)


def euclidean(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def yaw_of(quaternion):
    w, x, y, z = quaternion
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def principal_degrees(angle):
    wrapped = math.fmod(angle + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    return wrapped - 180.0


# --- pad decoding ----------------------------------------------------------
def decode_pad(reading):
    """Mechanical state of one finger pad at the window end."""
    if reading <= CLOSED_LIMIT + LIMIT_TOL:
        return CLOSED
    if reading >= OPEN_LIMIT - LIMIT_TOL:
        return OPEN
    return HELD


def readable(readings):
    """True when both values are usable joint readings of the selected arm."""
    if readings is None:
        return False
    for value in readings:
        if value < JOINT_MIN or value > JOINT_MAX:
            return False
    return True


# --- engagement: ordered preconditions, then the pair-state table ----------
PAIR_TABLE = {
    # (state_left, state_right) : grade
    (CLOSED, CLOSED): "empty_closed",      # closed on nothing
    (CLOSED, OPEN): "empty_closed",        # neither pad touches the part
    (OPEN, CLOSED): "empty_closed",
    (CLOSED, HELD): "one_pad_only",        # the part sits on one side only
    (HELD, CLOSED): "one_pad_only",
    (OPEN, HELD): "one_pad_only",          # one pad parked, one pad deflected
    (HELD, OPEN): "one_pad_only",
    (HELD, HELD): "engaged_on_part",       # bilateral deflection
}


def engagement_of(start, end, start_gap, command):
    """Return (grade, not_decided_reason) for one public window."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not readable(start) or not readable(end):
        return "insufficient_evidence", "contradictory_evidence"

    command_gap = gap_of(command)
    if command_gap is None:
        return "insufficient_evidence", "no_motion_commanded"
    if start_gap is not None and command_gap > start_gap:
        return "insufficient_evidence", "no_motion_commanded"

    end_state = (decode_pad(end[0]), decode_pad(end[1]))
    start_state = (decode_pad(start[0]), decode_pad(start[1]))

    if end_state == (OPEN, OPEN):
        if HELD in start_state:
            # a pad that was holding the part came free: the contact was lost
            return "slipping", None
        # a command was recorded and no pad ever left its open limit
        return "insufficient_evidence", "no_closure_response"

    return PAIR_TABLE[end_state], None


# --- measured quantities ---------------------------------------------------
def measure_aperture_change(start, end):
    """End minus start aperture per pad, radians."""
    if start is None or end is None:
        return None, None, MISSING
    if not readable(start) or not readable(end):
        return None, None, OUT_OF_RANGE
    return ({"left": float(end[0] - start[0]),
             "right": float(end[1] - start[1])}, None, None)


def measure_commanded(tcp_reference, command):
    """Commanded hand displacement: measured reference pose to command target."""
    pose = vector_of(tcp_reference, "position_world", 3)
    target = vector_of(command, "target_position_world", 3)
    if pose is None or target is None:
        return None, None, MISSING
    if gap_of(tcp_reference) is None or gap_of(command) is None:
        return None, None, UNORDERED
    return euclidean(pose, target), POSE_UNCERTAINTY_M, None


def measure_achieved(tcp_reference, tcp_end):
    """Achieved hand displacement: two distinct, ordered measured TCP poses."""
    if tcp_end is None:
        return None, None, MISSING
    first = vector_of(tcp_reference, "position_world", 3)
    second = vector_of(tcp_end, "position_world", 3)
    if first is None or second is None:
        return None, None, MISSING
    first_gap = gap_of(tcp_reference)
    second_gap = gap_of(tcp_end)
    if first_gap is None or second_gap is None:
        return None, None, UNORDERED
    if second_gap >= first_gap:
        return None, None, UNORDERED
    return euclidean(first, second), TWO_POSE_UNCERTAINTY_M, None


def measure_ratio(achieved, achieved_unc, commanded, commanded_unc):
    """Achieved over commanded displacement, with propagated uncertainty."""
    if achieved is None or commanded is None:
        return None, None, MISSING
    if commanded == 0.0:
        return None, None, DIV_ZERO
    ratio = achieved / commanded
    if achieved > 0.0 and achieved_unc is not None and commanded_unc:
        spread = math.hypot(achieved_unc / achieved, commanded_unc / commanded)
        return ratio, abs(ratio) * spread, None
    return ratio, abs(achieved_unc or 0.0) / commanded, None


def measure_rotation(part_start, part_end):
    """Signed world +Z rotation of the panel between two ordered estimates."""
    if part_start is None or part_end is None:
        return None, None, MISSING
    first = unit_quaternion(part_start)
    second = unit_quaternion(part_end)
    if first is None or second is None:
        return None, None, MISSING
    first_gap = gap_of(part_start)
    second_gap = gap_of(part_end)
    if first_gap is None or second_gap is None:
        return None, None, UNORDERED
    if second_gap >= first_gap:
        return None, None, UNORDERED
    return principal_degrees(yaw_of(second) - yaw_of(first)), ORIENTATION_UNCERTAINTY_DEG, None


def measure_hinge_radius(part_start, part_end):
    """One window of this call pattern does not identify a hinge radius."""
    if part_start is None or part_end is None:
        return None, MISSING
    return None, NOT_MEASURED


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Grade one public pinch window and report every measurable quantity."""
    data = inputs if isinstance(inputs, dict) else {}

    start = as_pair(data.get("aperture_start_rad"))
    end = as_pair(data.get("aperture_end_rad"))
    start_gap = as_number(data.get("aperture_start_gap"))
    command = as_mapping(data.get("motion_command"))
    tcp_reference = as_mapping(data.get("tcp_reference"))
    tcp_end = as_mapping(data.get("tcp_end"))
    part_start = as_mapping(data.get("part_start"))
    part_end = as_mapping(data.get("part_end"))

    grade, reason = engagement_of(start, end, start_gap, command)

    change, change_unc, change_reason = measure_aperture_change(start, end)
    commanded, commanded_unc, commanded_reason = measure_commanded(tcp_reference, command)
    achieved, achieved_unc, achieved_reason = measure_achieved(tcp_reference, tcp_end)
    ratio, ratio_unc, ratio_reason = measure_ratio(achieved, achieved_unc,
                                                   commanded, commanded_unc)
    rotation, rotation_unc, rotation_reason = measure_rotation(part_start, part_end)
    radius, radius_reason = measure_hinge_radius(part_start, part_end)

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

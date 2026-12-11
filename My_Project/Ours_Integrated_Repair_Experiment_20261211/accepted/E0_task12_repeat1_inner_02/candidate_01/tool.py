"""Graded pinch engagement and articulated-motion estimator from one public window.

candidate_01 -- ordered pad-state rule table with a tolerant command epoch.

Frozen contract (metres, radians, world frame, gaps in public calls; a SMALLER
``gap_public_calls`` is a LATER public call, so gap 0 is the window end):

  inputs : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
           tcp_reference {position_world, quaternion_xyzw, gap_public_calls},
           tcp_end (same shape, or null), motion_command
           {target_position_world, target_quaternion_wxyz, gap_public_calls},
           part_start / part_end {center_world, quaternion_wxyz,
           gap_public_calls} (either may be null).
  output : engagement, not_decided_reason, aperture_change_rad,
           aperture_change_unavailable_reason, commanded_displacement_m and
           uncertainty and reason, achieved_displacement_m and uncertainty and
           reason, displacement_ratio and uncertainty and reason,
           joint_rotation_deg and uncertainty and reason, hinge_radius_m and
           reason.

Method
------
1.  Command attribution uses a *tolerant* window ordering.  A commanded close
    or pull is inside the window whenever ``command_gap <= aperture_start_gap``
    (equal gaps mean the command was issued at the window start) and whenever
    the command is later still (smaller gap).  Only a missing command, or a
    command whose gap is larger than the start gap (issued before the window
    opened), is a ``no_motion_commanded`` refusal.  The ordering test is
    evaluated with an explicit tolerance so a command recorded exactly at the
    start gap is never pushed out of the window.
2.  Each end finger reading is placed in one of three physical bands of the
    public joint interval: the closed band (the pad reached the mechanical
    closed limit, nothing between the pads), the open band (the pad is parked
    at the fully open limit, it touched nothing) or the held band (the part
    keeps that pad away from both limits).  A parked pad is a *contact fact*,
    never an unusable reading.
3.  ``held``/``held`` -> engaged_on_part; one held pad -> one_pad_only; both
    parked open -> slipping when the start pair still showed a held pad (the
    contact came free) and otherwise the named refusal ``no_closure_response``;
    no held pad with a closed pad present -> empty_closed, except that a pad
    which came free from a held start deflects the grade to slipping.
4.  Aperture change is the exact end-minus-start pair.  Commanded displacement
    is the measured reference pose against the commanded target, reported only
    when that measured pose strictly precedes the command; achieved
    displacement needs a distinct later measured TCP pose; the ratio needs a
    non-zero commanded denominator.  The articulated rotation is the signed
    world +Z yaw change between two ordered part estimates; the hinge radius
    needs an arc and is named unmeasurable here.

Every quantity is either measured (finite value, uncertainty where the field
exists, null reason) or null with exactly one named unavailability reason.  A
measured zero is reported as 0.0 with a null reason.  The function moves
nothing, reads no hidden state and is a pure function of its input window.
"""

import math

# --- public mechanical limits, noise and tolerance constants ---------------
CLOSED_LIMIT_RAD = 0.0015    # mechanical closed limit of one finger joint
OPEN_LIMIT_RAD = 0.0435      # fully open finger joint
BAND_TOL_RAD = 0.0006        # band edge tolerance of the limit reading
JOINT_MIN_RAD = -1.0e-6      # outside this interval a reading is not a joint
JOINT_MAX_RAD = 0.0500
ORDER_TOL = 1.0e-9           # tolerant public-call ordering
ZERO_TOL = 1.0e-9

POSITION_SIGMA_M = 0.0014    # one measured TCP position sample
COMMANDED_SIGMA_M = 0.0020   # commanded displacement, two independent samples
TRAVEL_SIGMA_M = 0.0028      # achieved displacement, two independent samples
PANEL_SIGMA_DEG = 1.4        # one segmented part orientation

CLOSED_BAND = "closed"
OPEN_BAND = "open"
HELD_BAND = "held"


# --- decoding helpers ------------------------------------------------------
def _f(value):
    """Finite float or None.  Accepts python and numpy scalars."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _pair(value):
    """Two finite floats or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = _f(items[0]), _f(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _block(value):
    return value if isinstance(value, dict) else None


def _gap(value):
    block = _block(value)
    if block is None:
        return None
    return _f(block.get("gap_public_calls"))


def _vec(value, key, size):
    block = _block(value)
    if block is None:
        return None
    raw = block.get(key)
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        number = _f(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _quat_wxyz(value):
    raw = _vec(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(component * component for component in raw))
    if norm <= 0.0:
        return None
    return tuple(component / norm for component in raw)


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _yaw_deg(quaternion):
    w, x, y, z = quaternion
    sine = 2.0 * (w * z + x * y)
    cosine = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(sine, cosine))


def _fold_deg(angle):
    folded = math.fmod(angle + 180.0, 360.0)
    if folded < 0.0:
        folded += 360.0
    return folded - 180.0


def _quat_angle_deg(first, second):
    dot = abs(sum(p * q for p, q in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


# --- window attribution ----------------------------------------------------
def command_inside(command_gap, start_gap):
    """True when the command belongs to the window (start gap is inclusive)."""
    if command_gap is None:
        return False
    if start_gap is None:
        # The start gap is absent, so no strict ordering can be asserted; the
        # command is still the only motion evidence in the window.
        return True
    return command_gap <= start_gap + ORDER_TOL


def _in_joint_range(readings):
    return all(JOINT_MIN_RAD <= value <= JOINT_MAX_RAD for value in readings)


def _band(reading):
    if reading <= CLOSED_LIMIT_RAD + BAND_TOL_RAD:
        return CLOSED_BAND
    if reading >= OPEN_LIMIT_RAD - BAND_TOL_RAD:
        return OPEN_BAND
    return HELD_BAND


# --- engagement rule table -------------------------------------------------
def classify(start, end, start_gap, command):
    """Ordered rule table over the end pad bands.  Returns (grade, reason)."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not _in_joint_range(start) or not _in_joint_range(end):
        return "insufficient_evidence", "contradictory_evidence"

    command_gap = _gap(command)
    if not command_inside(command_gap, start_gap):
        return "insufficient_evidence", "no_motion_commanded"

    end_bands = (_band(end[0]), _band(end[1]))
    start_bands = (_band(start[0]), _band(start[1]))
    held = sum(1 for band in end_bands if band == HELD_BAND)
    opened = sum(1 for band in end_bands if band == OPEN_BAND)

    if held == 2:
        return "engaged_on_part", None
    if held == 1:
        return "one_pad_only", None
    if opened == 2:
        # Nothing left the open limit after the command: if the start pair
        # still held a pad the contact was lost, otherwise there was no
        # closure response at all.
        if any(band == HELD_BAND for band in start_bands):
            return "slipping", None
        return "insufficient_evidence", "no_closure_response"

    # No held pad and at least one pad at the closed limit.
    if opened == 1:
        open_side = end_bands.index(OPEN_BAND)
        if start_bands[open_side] == HELD_BAND:
            return "slipping", None
    return "empty_closed", None


# --- measured quantities ---------------------------------------------------
def aperture_change(start, end):
    if start is None or end is None:
        return None, "missing_reading"
    if not _in_joint_range(start) or not _in_joint_range(end):
        return None, "out_of_range"
    return ({"left": float(end[0] - start[0]),
             "right": float(end[1] - start[1])}, None)


def commanded_displacement(tcp_reference, command, start_gap):
    """Measured reference pose versus the commanded target."""
    if tcp_reference is None or command is None:
        return None, None, "missing_reading"
    pose = _vec(tcp_reference, "position_world", 3)
    target = _vec(command, "target_position_world", 3)
    if pose is None or target is None:
        return None, None, "missing_reading"
    reference_gap = _gap(tcp_reference)
    command_gap = _gap(command)
    if reference_gap is None or command_gap is None:
        return None, None, "unordered_samples"
    if not reference_gap > command_gap + ORDER_TOL:
        # The measured pose does not precede the command: the pair cannot be
        # ordered into a commanded interval, so the displacement is not
        # measurable from this window (it is not a measured zero).
        return None, None, "unordered_samples"
    if start_gap is not None and (reference_gap > start_gap + ORDER_TOL
                                  or command_gap > start_gap + ORDER_TOL):
        return None, None, "unordered_samples"
    return _distance(pose, target), COMMANDED_SIGMA_M, None


def achieved_displacement(tcp_reference, tcp_end, start_gap):
    """Travel between two ordered measured TCP poses, when both are present."""
    if tcp_reference is None or tcp_end is None:
        return None, None, "missing_reading"
    first = _vec(tcp_reference, "position_world", 3)
    second = _vec(tcp_end, "position_world", 3)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = _gap(tcp_reference)
    second_gap = _gap(tcp_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if not second_gap < first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    if start_gap is not None and second_gap > start_gap + ORDER_TOL:
        return None, None, "unordered_samples"
    return _distance(first, second), TRAVEL_SIGMA_M, None


def travel_ratio(achieved, achieved_unc, achieved_reason,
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


def joint_rotation(part_start, part_end):
    if part_start is None or part_end is None:
        return None, None, "missing_reading"
    first = _quat_wxyz(part_start)
    second = _quat_wxyz(part_end)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = _gap(part_start)
    second_gap = _gap(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if not second_gap < first_gap - ORDER_TOL:
        return None, None, "unordered_samples"
    turn = _fold_deg(_yaw_deg(second) - _yaw_deg(first))
    tilt = max(0.0, _quat_angle_deg(first, second) - abs(turn))
    uncertainty = math.hypot(PANEL_SIGMA_DEG * math.sqrt(2.0), 0.25 * tilt)
    return turn, uncertainty, None


def hinge_radius(part_start, part_end):
    """A hinge radius needs the arc of the panel, not one orientation pair."""
    if part_start is None or part_end is None:
        return None, "missing_reading"
    return None, "not_measured"


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Grade one public pinch window and name every unmeasurable quantity."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _f(data.get("aperture_start_gap"))
    command = _block(data.get("motion_command"))
    tcp_reference = _block(data.get("tcp_reference"))
    tcp_end = _block(data.get("tcp_end"))
    part_start = _block(data.get("part_start"))
    part_end = _block(data.get("part_end"))

    grade, reason = classify(start, end, start_gap, command)

    change, change_reason = aperture_change(start, end)

    commanded, commanded_unc, commanded_reason = commanded_displacement(
        tcp_reference, command, start_gap)
    achieved, achieved_unc, achieved_reason = achieved_displacement(
        tcp_reference, tcp_end, start_gap)
    ratio, ratio_unc, ratio_reason = travel_ratio(
        achieved, achieved_unc, achieved_reason,
        commanded, commanded_unc, commanded_reason)
    rotation, rotation_unc, rotation_reason = joint_rotation(part_start, part_end)
    radius, radius_reason = hinge_radius(part_start, part_end)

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

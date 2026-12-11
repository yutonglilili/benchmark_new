"""Graded pinch engagement + articulated-window estimator for one short window.

candidate_03 -- explicit pad-transition state machine with an availability
pre-pass.

The window is the closed interval of public calls from ``aperture_start_gap``
down to 0 (smaller gap = later call).  Each pad is classified once at the window
start and once at the window end into one of three mechanical verdicts of the
issued gripper model:

    shut    aperture <= 0.0015 rad    pad closed on nothing
    open    aperture >= 0.0435 rad    pad parked at the open limit: no contact
    part    0.0015 rad < aperture < 0.0435 rad   material between the pads

The pair of pad transitions ("part->open" on a pad is a released contact) is fed
to an explicit table-driven state machine that emits the engagement grade, so a
pad parked at the open limit is always a *no contact on that pad* verdict and
never an unusable aperture reading.

Command attribution uses the same public-call ordering as the aperture window: a
command published at the window start (command gap == start gap) is inside the
window, a command published strictly earlier (command gap > start gap) or a
missing command block is not, and only the latter is rejected as
``no_commanded_motion_in_window``.

Before any number is produced, an availability pre-pass decides for every
reported quantity whether this window can measure it (a commanded target plus a
measured reference pose, a second time-ordered TCP pose, two time-ordered part
estimates, a non-zero commanded displacement).  Measurable quantities are
returned with an uncertainty; the rest are null with a named reason in
``unavailable``, so an unmeasured quantity is never confused with a measured
zero.  The articulated rotation is the world-frame +Z component of the part's
relative rotation vector over the window, in degrees, with the sign of that
component.
"""

import math

# --- fixed mechanical limits of the issued gripper model --------------------
PAD_SHUT_RAD = 0.0015
PAD_OPEN_RAD = 0.0435
READING_MIN_RAD = -1.0e-6
READING_MAX_RAD = 0.0500

SHUT, PART, OPEN = "shut", "part", "open"

NO_MOTION = "no_commanded_motion_in_window"
BAD_APERTURE = "aperture_reading_out_of_range"
NO_INTERVAL = "no_aperture_interval"

# named per-quantity unavailability reasons
R_CMD_NO_TARGET = "commanded_target_position_not_supplied"
R_CMD_NO_REFERENCE = "no_measured_reference_tcp_pose_in_window"
R_ACH_NO_REFERENCE = "no_measured_reference_tcp_pose_in_window"
R_ACH_NO_END = "no_second_tcp_pose_supplied_for_the_window_end"
R_ACH_UNORDERED = "second_tcp_pose_is_not_later_than_the_reference"
R_RATIO_ACH = "achieved_travel_of_this_window_is_not_measurable"
R_RATIO_CMD = "commanded_displacement_of_this_window_is_not_measurable"
R_RATIO_ZERO = "commanded_displacement_is_zero_so_the_ratio_is_undefined"
R_ROT_NO_START = "no_part_estimate_before_the_window"
R_ROT_NO_END = "no_second_part_estimate_after_the_window"
R_ROT_UNORDERED = "the_two_part_estimates_are_not_time_ordered"
R_ROT_BAD = "part_orientation_is_not_a_usable_quaternion"

# measurement model: engineering constants of the public interfaces
TCP_SIGMA_M = 0.0006
TCP_RELATIVE_M = 0.0045
OBB_SIGMA_DEG = 1.4
OBB_TILT_DEG = 0.3


def _as_mapping(value):
    if isinstance(value, dict):
        return value
    try:
        return {key: value[key] for key in value.keys()}
    except (AttributeError, TypeError, KeyError):
        return {}


def _number(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _sequence(value, size):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != size:
        return None
    out = []
    for item in items:
        scalar = _number(item)
        if scalar is None:
            return None
        out.append(scalar)
    return out


def _gap_of(block):
    if not isinstance(block, dict):
        return None
    return _number(block.get("gap_public_calls"))


def _quaternion(block):
    raw = _sequence(None if not isinstance(block, dict) else block.get("quaternion_wxyz"), 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(v * v for v in raw))
    if norm <= 0.0:
        return None
    return [v / norm for v in raw]


def _norm3(vector):
    return math.sqrt(sum(v * v for v in vector))


def _reject(reason):
    return {"status": "rejected", "reason": reason}


# --- pad verdicts and the transition state machine --------------------------
def _verdict(aperture):
    if aperture <= PAD_SHUT_RAD:
        return SHUT
    if aperture >= PAD_OPEN_RAD:
        return OPEN
    return PART


def _transition(before, after):
    return "%s->%s" % (before, after)


# explicit grade table: (any released contact, pads carrying material at the end)
GRADE_TABLE = {
    (True, 0): ("slipping",
                "a pad that carried material at the window start is parked at the open limit at the end, "
                "so the contact was lost inside the window even though neither pad still carries the part"),
    (True, 1): ("slipping",
                "one pad released its start deflection back to the open limit while the other still carries "
                "material, so the pinch is not holding the part on both pads"),
    (True, 2): ("slipping",
                "both pads released their start deflection back to the open limit, so the part left the "
                "pinch inside the window"),
    (False, 2): ("engaged_on_part",
                 "both pads end between the closed and the open limit, so both carry part material"),
    (False, 1): ("one_pad_only",
                 "exactly one pad ends between the closed and the open limit while the other is shut on "
                 "nothing or parked at the open limit, so only one pad carries the part"),
    (False, 0): ("empty_closed",
                 "no pad ends between the closed and the open limit (both at the closed limit, both parked "
                 "at the open limit, or one of each), so the gripper holds nothing"),
}


def _decide(start, end):
    """(grade, decision_basis) from the per-pad transition codes."""
    before = (_verdict(start[0]), _verdict(start[1]))
    after = (_verdict(end[0]), _verdict(end[1]))
    codes = (_transition(before[0], after[0]), _transition(before[1], after[1]))
    released = any(before[i] == PART and after[i] == OPEN for i in (0, 1))
    carrying = sum(1 for state in after if state == PART)
    grade, phrase = GRADE_TABLE[(released, carrying)]
    basis = "%s; per-pad transitions left %s, right %s (limits 0.0015/0.0435 rad); %s" % (
        grade, codes[0], codes[1], phrase)
    return grade, basis


# --- availability pre-pass and measurement ----------------------------------
def _availability(command, reference, tcp_end, part_start, part_end):
    """quantity -> named reason, only for the quantities this window cannot measure."""
    reasons = {}

    target = _sequence(None if not isinstance(command, dict) else command.get("target_position_world"), 3)
    ref_pos = _sequence(None if not isinstance(reference, dict) else reference.get("position_world"), 3)
    if target is None:
        reasons["commanded_displacement_m"] = R_CMD_NO_TARGET
    elif ref_pos is None:
        reasons["commanded_displacement_m"] = R_CMD_NO_REFERENCE
    for name in ("commanded_displacement_m", "commanded_displacement_uncertainty_m"):
        if "commanded_displacement_m" in reasons:
            reasons[name] = reasons["commanded_displacement_m"]

    end_pos = _sequence(None if not isinstance(tcp_end, dict) else tcp_end.get("position_world"), 3)
    if ref_pos is None:
        travel_reason = R_ACH_NO_REFERENCE
    elif end_pos is None:
        travel_reason = R_ACH_NO_END
    else:
        ref_gap, end_gap = _gap_of(reference), _gap_of(tcp_end)
        if ref_gap is None or end_gap is None or end_gap >= ref_gap:
            travel_reason = R_ACH_UNORDERED
        else:
            travel_reason = None
    if travel_reason is not None:
        reasons["achieved_displacement_m"] = travel_reason
        reasons["achieved_displacement_uncertainty_m"] = travel_reason

    if travel_reason is not None:
        reasons["displacement_ratio"] = R_RATIO_ACH
    elif "commanded_displacement_m" in reasons:
        reasons["displacement_ratio"] = R_RATIO_CMD
    elif math.sqrt(sum((a - b) ** 2 for a, b in zip(target, ref_pos))) <= 0.0:
        reasons["displacement_ratio"] = R_RATIO_ZERO

    start_quat = _quaternion(part_start)
    end_quat = _quaternion(part_end)
    if not isinstance(part_start, dict) or start_quat is None:
        rotation_reason = R_ROT_NO_START if not isinstance(part_start, dict) else R_ROT_BAD
    elif not isinstance(part_end, dict) or end_quat is None:
        rotation_reason = R_ROT_NO_END if not isinstance(part_end, dict) else R_ROT_BAD
    else:
        start_gap, end_gap = _gap_of(part_start), _gap_of(part_end)
        rotation_reason = None if (start_gap is not None and end_gap is not None
                                   and end_gap < start_gap) else R_ROT_UNORDERED
    if rotation_reason is not None:
        reasons["joint_rotation_deg"] = rotation_reason
        reasons["joint_rotation_uncertainty_deg"] = rotation_reason

    return reasons


def _rotation_vector(quat):
    """Rotation vector (axis * angle, radians) of a unit wxyz quaternion."""
    w, x, y, z = quat
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    vector_norm = math.sqrt(x * x + y * y + z * z)
    if vector_norm <= 1.0e-12:
        return (0.0, 0.0, 0.0)
    angle = 2.0 * math.atan2(vector_norm, min(1.0, w))
    scale = angle / vector_norm
    return (x * scale, y * scale, z * scale)


def _relative_rotation(start_quat, end_quat):
    sw, sx, sy, sz = start_quat
    ew, ex, ey, ez = end_quat
    rw = ew * sw + ex * sx + ey * sy + ez * sz
    rx = -ew * sx + ex * sw - ey * sz + ez * sy
    ry = -ew * sy + ex * sz + ey * sw - ez * sx
    rz = -ew * sz - ex * sy + ey * sx + ez * sw
    norm = math.sqrt(rw * rw + rx * rx + ry * ry + rz * rz)
    if norm <= 0.0:
        return None
    return [rw / norm, rx / norm, ry / norm, rz / norm]


def _rotation(part_start, part_end):
    """(degrees about world +Z with sign, uncertainty, reason)."""
    start_quat, end_quat = _quaternion(part_start), _quaternion(part_end)
    if start_quat is None or end_quat is None:
        return None, None, R_ROT_BAD
    relative = _relative_rotation(start_quat, end_quat)
    if relative is None:
        return None, None, R_ROT_BAD
    rx, ry, rz = _rotation_vector(relative)
    degrees = math.degrees(rz)
    degrees = math.fmod(degrees + 180.0, 360.0)
    if degrees < 0.0:
        degrees += 360.0
    degrees -= 180.0
    tilt = math.degrees(math.sqrt(rx * rx + ry * ry))
    uncertainty = math.sqrt((math.sqrt(2.0) * OBB_SIGMA_DEG) ** 2 + (OBB_TILT_DEG * tilt) ** 2)
    return degrees, uncertainty, None


def run(inputs):
    data = _as_mapping(inputs)

    start = _sequence(data.get("aperture_start_rad"), 2)
    end = _sequence(data.get("aperture_end_rad"), 2)
    start_gap = _number(data.get("aperture_start_gap"))

    # --- genuinely non-attributable windows --------------------------------
    if start is None or end is None:
        return _reject(BAD_APERTURE)
    for reading in start + end:
        if reading < READING_MIN_RAD or reading > READING_MAX_RAD:
            return _reject(BAD_APERTURE)

    command = data.get("motion_command")
    if not isinstance(command, dict):
        return _reject(NO_MOTION)
    command_gap = _gap_of(command)
    if command_gap is not None and start_gap is not None and command_gap > start_gap:
        return _reject(NO_MOTION)
    if start_gap is None or start_gap <= 0.0:
        return _reject(NO_INTERVAL)

    # --- decided window -----------------------------------------------------
    grade, basis = _decide(start, end)

    reference = data.get("tcp_reference")
    tcp_end = data.get("tcp_end")
    part_start = data.get("part_start")
    part_end = data.get("part_end")

    unavailable = _availability(command, reference, tcp_end, part_start, part_end)

    commanded = commanded_unc = achieved = achieved_unc = ratio = rotation = rotation_unc = None

    if "commanded_displacement_m" not in unavailable:
        target = _sequence(command.get("target_position_world"), 3)
        measured = _sequence(reference.get("position_world"), 3)
        commanded = math.sqrt(sum((a - b) ** 2 for a, b in zip(target, measured)))
        commanded_unc = math.sqrt(2.0) * TCP_SIGMA_M + TCP_RELATIVE_M * commanded

    if "achieved_displacement_m" not in unavailable:
        measured = _sequence(reference.get("position_world"), 3)
        later = _sequence(tcp_end.get("position_world"), 3)
        achieved = math.sqrt(sum((a - b) ** 2 for a, b in zip(measured, later)))
        achieved_unc = math.sqrt(2.0) * TCP_SIGMA_M + TCP_RELATIVE_M * achieved

    if "displacement_ratio" not in unavailable and achieved is not None and commanded:
        ratio = achieved / commanded

    if "joint_rotation_deg" not in unavailable:
        rotation, rotation_unc, rotation_reason = _rotation(part_start, part_end)
        if rotation is None:
            rotation_unc = None
            unavailable["joint_rotation_deg"] = rotation_reason or R_ROT_BAD
            unavailable["joint_rotation_uncertainty_deg"] = rotation_reason or R_ROT_BAD

    return {
        "engagement": grade,
        "decision_basis": "%s [command at public-call gap %s, window start gap %s]" % (
            basis,
            "absent" if command_gap is None else ("%g" % command_gap),
            "%g" % start_gap),
        "aperture_change_rad": {"left": end[0] - start[0], "right": end[1] - start[1]},
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": unavailable,
    }

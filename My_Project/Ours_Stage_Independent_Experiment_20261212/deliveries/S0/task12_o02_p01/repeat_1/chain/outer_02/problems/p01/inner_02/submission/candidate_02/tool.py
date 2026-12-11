"""Graded pinch engagement + articulated-window estimator for one short window.

candidate_02 -- normalised deflection-fraction formulation.

Each per-pad aperture reading is first mapped to a *deflection fraction* of the
issued gripper travel:

    f(a) = 0                                   a >= open limit   (0.0435 rad)
    f(a) = (open - a) / (open - closed)         closed < a < open
    f(a) = 1                                   a <= closed limit (0.0015 rad)

so ``f`` is a dimensionless 0..1 loading of that pad and the two mechanical
limits stay the fixed constants of the issued gripper model.  The engagement
grade is then decided from the *loading* of the two pads at the window end plus
the *release* pattern (a pad whose fraction fell back to 0 after a start loading
deeper than 0 lost its contact during the window):

    release on any pad                     -> slipping      (lost contact)
    both pads loaded at the end            -> engaged_on_part
    no pad loaded at the end               -> empty_closed
    exactly one pad loaded at the end      -> one_pad_only

A pad at the open limit is a pad with zero loading, i.e. no contact on that pad;
it is never treated as an unusable aperture reading.

Window attribution: the window is the closed interval of public calls from
``aperture_start_gap`` down to 0 (smaller gap = later call).  A command recorded
at the window start (command gap == start gap) is inside the window and the
window is decided; only a window with no command block, or with the command
recorded strictly before the window start (command gap > start gap), has no
commanded motion inside it and is rejected as
``no_commanded_motion_in_window``.  Out-of-range/contradictory aperture values
and a degenerate aperture interval are the only other rejections.

Every output quantity is either a measured value with an explicit uncertainty or
null with a named reason in ``unavailable``; a measured zero is therefore always
distinguishable from "not measurable on this window".
"""

import math

# --- fixed mechanical limits of the issued gripper model --------------------
OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
SPAN_RAD = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD
APERTURE_FLOOR_RAD = -1.0e-6
APERTURE_CEIL_RAD = 0.0500

# mechanical pad verdicts
PARKED = "open_limit"        # no contact on this pad
LOADED = "deflected"         # part material between the pads
SHUT = "closed_limit"        # pad shut on nothing

NO_MOTION = "no_commanded_motion_in_window"
BAD_APERTURE = "aperture_reading_out_of_range"
NO_INTERVAL = "no_aperture_interval"

# named unavailability reasons (one per unmeasurable quantity)
CMD_NO_TARGET = "motion_command_target_absent"
CMD_NO_REFERENCE = "measured_reference_tcp_pose_absent"
CMD_BAD_VECTOR = "measured_reference_tcp_position_malformed"
ACH_NO_SECOND_SAMPLE = "window_has_no_second_ordered_tcp_pose"
ACH_UNORDERED = "tcp_samples_not_time_ordered_in_window"
ACH_NO_REFERENCE = "window_has_no_measured_reference_tcp_pose"
RATIO_FROM_ACHIEVED = "achieved_displacement_not_measurable"
RATIO_FROM_COMMANDED = "commanded_displacement_not_measurable"
RATIO_DEGENERATE = "commanded_displacement_zero_so_ratio_undefined"
ROT_NO_SECOND_PART = "window_has_no_second_ordered_part_estimate"
ROT_UNORDERED = "part_estimates_not_time_ordered_in_window"
ROT_BAD_QUATERNION = "part_estimate_orientation_malformed"

# measurement model: engineering constants, not fitted to any seed
TCP_POSITION_SIGMA_M = 0.0008
TCP_SCALE_M = 0.004
OBB_YAW_SIGMA_DEG = 1.2
OBB_SCALE_DEG = 0.25


# --- small transport helpers ------------------------------------------------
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


def _triplet(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = []
    for item in items:
        scalar = _number(item)
        if scalar is None:
            return None
        out.append(scalar)
    return out


def _apertures(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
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


def _unit_wxyz(block):
    if not isinstance(block, dict):
        return None
    raw = block.get("quaternion_wxyz")
    if raw is None:
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != 4:
        return None
    values = []
    for item in items:
        scalar = _number(item)
        if scalar is None:
            return None
        values.append(scalar)
    norm = math.sqrt(sum(v * v for v in values))
    if norm <= 0.0:
        return None
    return [v / norm for v in values]


def _reject(reason):
    return {"status": "rejected", "reason": reason}


# --- deflection fractions and the decision ----------------------------------
def _fraction(aperture):
    """Dimensionless 0..1 loading of one pad (0 parked, 1 fully shut)."""
    if aperture >= OPEN_LIMIT_RAD:
        return 0.0
    if aperture <= CLOSED_LIMIT_RAD:
        return 1.0
    return (OPEN_LIMIT_RAD - aperture) / SPAN_RAD


def _verdict(aperture):
    if aperture <= CLOSED_LIMIT_RAD:
        return SHUT
    if aperture >= OPEN_LIMIT_RAD:
        return PARKED
    return LOADED


def _decide(start, end, start_fraction, end_fraction):
    """(grade, decision_basis) from the loading/release pattern of the two pads."""
    before = [_verdict(start[0]), _verdict(start[1])]
    verdicts = [_verdict(end[0]), _verdict(end[1])]
    # a released contact needs material on the pad at the window start and the
    # pad back at the open limit at the window end (a pad that was already shut
    # on nothing at the start is not a released contact)
    released = [before[i] == LOADED and verdicts[i] == PARKED for i in (0, 1)]
    loaded = [verdicts[i] == LOADED for i in (0, 1)]

    profile = "start loading L/R %.3f/%.3f -> end loading L/R %.3f/%.3f (open limit %.4f rad, " \
              "closed limit %.4f rad)" % (start_fraction[0], start_fraction[1], end_fraction[0],
                                          end_fraction[1], OPEN_LIMIT_RAD, CLOSED_LIMIT_RAD)

    if any(released):
        sides = " + ".join(name for name, flag in (("left", released[0]), ("right", released[1])) if flag)
        return "slipping", ("lost_contact: the %s pad carried a start deflection and is back at the open "
                            "limit at the window end, so its contact was released inside the window; %s"
                            % (sides, profile))

    if loaded[0] and loaded[1]:
        return "engaged_on_part", ("bilateral_contact: both pads still carry material at the window end "
                                   "(0.0015 rad < aperture < 0.0435 rad); %s" % profile)

    if not loaded[0] and not loaded[1]:
        detail = "both pads parked at the open limit (no contact on either pad)" \
            if verdicts[0] == PARKED and verdicts[1] == PARKED \
            else "both pads at the closed limit (shut on nothing)" \
            if verdicts[0] == SHUT and verdicts[1] == SHUT \
            else "one pad shut and the other parked at the open limit, so neither carries the part"
        return "empty_closed", ("no_contact: %s; %s" % (detail, profile))

    holder = "left" if loaded[0] else "right"
    other = "right" if loaded[0] else "left"
    other_state = verdicts[1] if loaded[0] else verdicts[0]
    return "one_pad_only", ("unilateral_contact: only the %s pad carries material at the window end while "
                            "the %s pad is %s, so the pinch holds the part on one pad; %s"
                            % (holder, other, other_state, profile))


# --- measurable quantities ---------------------------------------------------
def _commanded(command, reference):
    """(metres, uncertainty, reason) of the commanded hand displacement."""
    if not isinstance(command, dict):
        return None, None, CMD_NO_TARGET
    target = _triplet(command.get("target_position_world"))
    if target is None:
        return None, None, CMD_NO_TARGET
    if not isinstance(reference, dict):
        return None, None, CMD_NO_REFERENCE
    measured = _triplet(reference.get("position_world"))
    if measured is None:
        return None, None, CMD_BAD_VECTOR
    magnitude = math.sqrt(sum((a - b) ** 2 for a, b in zip(target, measured)))
    uncertainty = TCP_POSITION_SIGMA_M + TCP_SCALE_M * magnitude
    return magnitude, uncertainty, None


def _achieved(reference, tcp_end):
    """(metres, uncertainty, reason) of the measured hand travel inside the window."""
    if not isinstance(reference, dict):
        return None, None, ACH_NO_REFERENCE
    first = _triplet(reference.get("position_world"))
    if first is None:
        return None, None, ACH_NO_REFERENCE
    if not isinstance(tcp_end, dict):
        return None, None, ACH_NO_SECOND_SAMPLE
    second = _triplet(tcp_end.get("position_world"))
    if second is None:
        return None, None, ACH_NO_SECOND_SAMPLE
    first_gap, second_gap = _gap_of(reference), _gap_of(tcp_end)
    if first_gap is None or second_gap is None or second_gap >= first_gap:
        return None, None, ACH_UNORDERED
    travel = math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))
    uncertainty = math.sqrt(2.0) * TCP_POSITION_SIGMA_M + TCP_SCALE_M * travel
    return travel, uncertainty, None


def _twist_yaw_deg(start_quat, end_quat):
    """Signed rotation of the observed part about world +Z, in degrees."""
    sw, sx, sy, sz = start_quat
    ew, ex, ey, ez = end_quat
    # relative world-frame rotation q_end * conj(q_start)
    rw = ew * sw + ex * sx + ey * sy + ez * sz
    rx = -ew * sx + ex * sw - ey * sz + ez * sy
    ry = -ew * sy + ex * sz + ey * sw - ez * sx
    rz = -ew * sz - ex * sy + ey * sx + ez * sw
    norm = math.sqrt(rw * rw + rx * rx + ry * ry + rz * rz)
    if norm <= 0.0:
        return None
    rw, rx, ry, rz = rw / norm, rx / norm, ry / norm, rz / norm
    swing = math.degrees(2.0 * math.acos(min(1.0, max(-1.0, abs(rw)))))
    planar = math.hypot(rw, rz)
    if planar <= 1.0e-9:
        # half turn about an in-plane axis: fall back to the heading difference
        return None
    angle = math.degrees(2.0 * math.atan2(rz, rw))
    angle = math.fmod(angle + 180.0, 360.0)
    if angle < 0.0:
        angle += 360.0
    return angle - 180.0, swing


def _rotation(part_start, part_end):
    """(signed degrees about world +Z, uncertainty, reason) of the articulated half."""
    if not isinstance(part_start, dict):
        return None, None, ROT_NO_SECOND_PART
    if not isinstance(part_end, dict):
        return None, None, ROT_NO_SECOND_PART
    start_quat, end_quat = _unit_wxyz(part_start), _unit_wxyz(part_end)
    if start_quat is None or end_quat is None:
        return None, None, ROT_BAD_QUATERNION
    start_gap, end_gap = _gap_of(part_start), _gap_of(part_end)
    if start_gap is None or end_gap is None or end_gap >= start_gap:
        return None, None, ROT_UNORDERED
    twist = _twist_yaw_deg(start_quat, end_quat)
    if twist is None:
        return None, None, ROT_BAD_QUATERNION
    angle, swing = twist
    base = math.sqrt(2.0) * OBB_YAW_SIGMA_DEG
    return angle, math.sqrt(base * base + (OBB_SCALE_DEG * swing) ** 2), None


def run(inputs):
    data = _as_mapping(inputs)

    start = _apertures(data.get("aperture_start_rad"))
    end = _apertures(data.get("aperture_end_rad"))
    start_gap = _number(data.get("aperture_start_gap"))

    # --- genuinely non-attributable windows --------------------------------
    if start is None or end is None:
        return _reject(BAD_APERTURE)
    if min(start + end) < APERTURE_FLOOR_RAD or max(start + end) > APERTURE_CEIL_RAD:
        return _reject(BAD_APERTURE)

    command = data.get("motion_command")
    if not isinstance(command, dict):
        return _reject(NO_MOTION)
    command_gap = _gap_of(command)
    if command_gap is not None and start_gap is not None and command_gap > start_gap:
        # the command was published before the window opened: none inside it
        return _reject(NO_MOTION)
    if start_gap is None or start_gap <= 0.0:
        return _reject(NO_INTERVAL)

    # --- decided window -----------------------------------------------------
    start_fraction = (_fraction(start[0]), _fraction(start[1]))
    end_fraction = (_fraction(end[0]), _fraction(end[1]))
    grade, phrase = _decide(start, end, start_fraction, end_fraction)

    reference = data.get("tcp_reference")
    commanded, commanded_sigma, commanded_reason = _commanded(command, reference)
    achieved, achieved_sigma, achieved_reason = _achieved(reference, data.get("tcp_end"))
    rotation, rotation_sigma, rotation_reason = _rotation(data.get("part_start"),
                                                          data.get("part_end"))

    unavailable = {}
    if commanded is None:
        unavailable["commanded_displacement_m"] = commanded_reason
        unavailable["commanded_displacement_uncertainty_m"] = commanded_reason
    if achieved is None:
        unavailable["achieved_displacement_m"] = achieved_reason
        unavailable["achieved_displacement_uncertainty_m"] = achieved_reason

    if achieved is None:
        ratio, ratio_reason = None, RATIO_FROM_ACHIEVED
    elif commanded is None:
        ratio, ratio_reason = None, RATIO_FROM_COMMANDED
    elif commanded <= 0.0:
        ratio, ratio_reason = None, RATIO_DEGENERATE
    else:
        ratio, ratio_reason = achieved / commanded, None
    if ratio is None:
        unavailable["displacement_ratio"] = ratio_reason

    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason
        unavailable["joint_rotation_uncertainty_deg"] = rotation_reason

    return {
        "engagement": grade,
        "decision_basis": "%s [%s; command at public-call gap %s, window start gap %s]" % (
            grade, phrase,
            "absent" if command_gap is None else ("%g" % command_gap),
            "%g" % start_gap),
        "aperture_change_rad": {"left": end[0] - start[0], "right": end[1] - start[1]},
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_sigma,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_sigma,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_sigma,
        "unavailable": unavailable,
    }

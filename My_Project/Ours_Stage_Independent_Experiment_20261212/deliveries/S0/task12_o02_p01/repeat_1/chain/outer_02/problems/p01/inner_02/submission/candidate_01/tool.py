"""Graded pinch engagement + articulated-window estimator for one short window.

candidate_01 -- explicit per-pad state-code table.

Method
------
The two per-pad apertures are read at the window start (public-call gap
``aperture_start_gap``) and at the window end (gap 0); a smaller gap is a later
public call, so the window is the closed interval of public calls
``[start_gap .. 0]``.  Each pad reading is reduced to one mechanical state with
the fixed limits of the issued gripper model (no fitted constants):

    CLOSED     aperture <= 0.0015 rad   shut on nothing
    PARKED     aperture >= 0.0435 rad   never left the open limit: no contact
    DEFLECTED  otherwise                part material between the pads

The engagement grade is then a lookup of the end pad-state pair.  Two ordered
guards run before the lookup:

  * released contact -- a pad that was DEFLECTED at the start and is PARKED at
    the end is lost contact, which grades the window ``slipping`` even when the
    other pad still carries material;
  * commanded-motion precondition -- a command recorded at the window start
    (command gap == start gap) is inside the window and is decidable; only a
    missing command, or one recorded strictly before the window start (command
    gap > start gap, i.e. the aperture interval contains no commanded motion),
    makes the window non-attributable and is rejected as
    ``no_commanded_motion_in_window``.

Every reported quantity is either measured with an explicit uncertainty or is
null with a named reason in ``unavailable``; a measured zero is never confused
with "not measurable".  Achieved hand travel needs two ordered TCP samples and
the articulated rotation needs two time-ordered part estimates; with a single
TCP sample / a single part estimate they are reported as unmeasurable by name.
"""

import math

# --- fixed mechanical limits of the issued gripper model --------------------
CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
APERTURE_MIN_RAD = -1.0e-6
APERTURE_MAX_RAD = 0.0500

CLOSED, DEFLECTED, PARKED = 0, 1, 2
PAD_STATE_NAME = {CLOSED: "closed_limit", DEFLECTED: "deflected", PARKED: "open_limit"}

NO_MOTION = "no_commanded_motion_in_window"
BAD_APERTURE = "aperture_reading_out_of_range"
NO_INTERVAL = "no_aperture_interval"

# --- named unavailability reasons ------------------------------------------
NEED_TCP_PAIR = "no_second_ordered_tcp_sample_in_window"
TCP_UNORDERED = "tcp_samples_not_time_ordered"
NO_COMMAND_POSE = "motion_command_pose_absent"
NO_REFERENCE_POSE = "no_measured_reference_tcp_pose"
ZERO_COMMAND = "commanded_displacement_is_zero"
NEED_PART_PAIR = "needs_two_time_ordered_part_estimates"
PART_UNORDERED = "part_estimates_not_time_ordered"
NEED_TRAVEL = "achieved_displacement_unmeasured"

# measurement model (engineering constants, not fitted to any seed)
TCP_SAMPLE_SIGMA_M = 0.0007
TCP_DISTANCE_SCALE = 0.005
OBB_YAW_SIGMA_DEG = 1.5


# --- transport parsing ------------------------------------------------------
def _finite(value):
    """Finite float or None; accepts python/numpy scalars."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = _finite(items[0]), _finite(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _vec(block, key, size):
    if not isinstance(block, dict):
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
        value = _finite(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _finite(block.get("gap_public_calls"))


def _quat_wxyz(block):
    items = _vec(block, "quaternion_wxyz", 4)
    if items is None:
        return None
    norm = math.sqrt(sum(v * v for v in items))
    if norm <= 0.0:
        return None
    return tuple(v / norm for v in items)


def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def _yaw_deg(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _quat_angle_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _reject(reason):
    return {"status": "rejected", "reason": reason}


# --- pad states and the grade table ---------------------------------------
def _pad_state(aperture):
    if aperture <= CLOSED_LIMIT_RAD:
        return CLOSED
    if aperture >= OPEN_LIMIT_RAD:
        return PARKED
    return DEFLECTED


def _grade(start_states, end_states):
    """(grade, decision_basis) from the start/end pad-state pairs."""
    released = [start_states[i] == DEFLECTED and end_states[i] == PARKED for i in (0, 1)]
    if any(released):
        if all(released):
            side = "both pads were deflected at the window start and are back at the open limit"
        elif released[0]:
            side = "the left pad was deflected at the window start and is back at the open limit"
        else:
            side = "the right pad was deflected at the window start and is back at the open limit"
        return "slipping", "lost_contact: %s at the window end, so contact was released during the window" % side

    loaded = [state == DEFLECTED for state in end_states]
    if all(loaded):
        return "engaged_on_part", ("bilateral_contact: both pads end deflected between the closed "
                                   "(0.0015 rad) and the open (0.0435 rad) limit, so both carry part material")
    if not any(loaded):
        return "empty_closed", ("no_contact: neither pad ends deflected (a pad at the closed limit or "
                                "parked at the open limit carries no part material), so the gripper holds nothing")
    return "one_pad_only", ("unilateral_contact: exactly one pad ends deflected while the other ends "
                            "closed or parked at the open limit, so only one pad carries the part")


# --- measured quantities ---------------------------------------------------
def _commanded(command, reference):
    """(metres, uncertainty, reason) for the commanded hand displacement."""
    if not isinstance(command, dict):
        return None, None, NO_COMMAND_POSE
    target = _vec(command, "target_position_world", 3)
    if target is None:
        return None, None, NO_COMMAND_POSE
    pose = _vec(reference, "position_world", 3)
    if pose is None:
        return None, None, NO_REFERENCE_POSE
    distance = _distance(pose, target)
    return distance, TCP_SAMPLE_SIGMA_M + TCP_DISTANCE_SCALE * distance, None


def _achieved(reference, tcp_end):
    """(metres, uncertainty, reason) for the measured hand travel in the window."""
    pose = _vec(reference, "position_world", 3)
    end_pose = _vec(tcp_end, "position_world", 3)
    if pose is None or end_pose is None:
        return None, None, NEED_TCP_PAIR
    reference_gap, end_gap = _gap(reference), _gap(tcp_end)
    if reference_gap is None or end_gap is None:
        return None, None, TCP_UNORDERED
    if end_gap >= reference_gap:
        return None, None, TCP_UNORDERED
    travel = _distance(pose, end_pose)
    uncertainty = math.sqrt(2.0) * TCP_SAMPLE_SIGMA_M + TCP_DISTANCE_SCALE * travel
    return travel, uncertainty, None


def _rotation(part_start, part_end):
    """(signed degrees about world +Z, uncertainty, reason)."""
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, NEED_PART_PAIR
    start_quat, end_quat = _quat_wxyz(part_start), _quat_wxyz(part_end)
    if start_quat is None or end_quat is None:
        return None, None, NEED_PART_PAIR
    start_gap, end_gap = _gap(part_start), _gap(part_end)
    if start_gap is None or end_gap is None:
        return None, None, PART_UNORDERED
    if end_gap >= start_gap:
        return None, None, PART_UNORDERED
    delta = _wrap_deg(_yaw_deg(end_quat) - _yaw_deg(start_quat))
    tilt = max(0.0, _quat_angle_deg(start_quat, end_quat) - abs(delta))
    base = math.sqrt(2.0) * OBB_YAW_SIGMA_DEG
    uncertainty = math.sqrt(base * base + (0.3 * tilt) ** 2)
    return delta, uncertainty, None


def _basis_text(grade, phrase, start, end, start_states, end_states, start_gap, command_gap):
    def block(gap):
        return "unknown" if gap is None else ("%d" % int(gap) if float(gap).is_integer() else ("%g" % gap))
    return "%s; end apertures left %.4f rad (%s), right %.4f rad (%s) [start %.4f / %.4f rad]; " \
           "command at public-call gap %s inside the window that starts at gap %s" % (
               phrase, end[0], PAD_STATE_NAME[end_states[0]], end[1], PAD_STATE_NAME[end_states[1]],
               start[0], start[1], block(command_gap), block(start_gap))


def _mapping(value):
    """The decoded public-call inputs as a plain mapping (empty when unusable)."""
    if isinstance(value, dict):
        return value
    try:
        return {key: value[key] for key in value.keys()}
    except (AttributeError, TypeError, KeyError):
        return {}


def run(inputs):
    data = _mapping(inputs)

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _finite(data.get("aperture_start_gap"))
    command = data.get("motion_command")
    reference = data.get("tcp_reference")

    # --- genuinely non-attributable windows --------------------------------
    if start is None or end is None:
        return _reject(BAD_APERTURE)
    for value in start + end:
        if value < APERTURE_MIN_RAD or value > APERTURE_MAX_RAD:
            return _reject(BAD_APERTURE)

    if not isinstance(command, dict):
        return _reject(NO_MOTION)
    command_gap = _gap(command)
    if command_gap is not None and start_gap is not None and command_gap > start_gap:
        # the commanded call precedes the window start: no commanded motion inside
        return _reject(NO_MOTION)

    if start_gap is None or start_gap <= 0.0:
        # the two aperture readings are the same public call: no interval
        return _reject(NO_INTERVAL)

    # --- decided window -----------------------------------------------------
    start_states = (_pad_state(start[0]), _pad_state(start[1]))
    end_states = (_pad_state(end[0]), _pad_state(end[1]))
    grade, phrase = _grade(start_states, end_states)

    change = {"left": float(end[0] - start[0]), "right": float(end[1] - start[1])}

    commanded, commanded_unc, commanded_reason = _commanded(command, reference)
    achieved, achieved_unc, achieved_reason = _achieved(reference, data.get("tcp_end"))

    if achieved is not None and commanded is not None and commanded > 0.0:
        ratio, ratio_reason = float(achieved / commanded), None
    else:
        ratio = None
        if achieved is None:
            ratio_reason = achieved_reason or NEED_TRAVEL
        elif commanded is None:
            ratio_reason = commanded_reason or NO_COMMAND_POSE
        else:
            ratio_reason = ZERO_COMMAND

    rotation, rotation_unc, rotation_reason = _rotation(data.get("part_start"), data.get("part_end"))

    unavailable = {}
    if commanded is None:
        unavailable["commanded_displacement_m"] = commanded_reason or NO_REFERENCE_POSE
        unavailable["commanded_displacement_uncertainty_m"] = commanded_reason or NO_REFERENCE_POSE
    if achieved is None:
        unavailable["achieved_displacement_m"] = achieved_reason or NEED_TCP_PAIR
        unavailable["achieved_displacement_uncertainty_m"] = achieved_reason or NEED_TCP_PAIR
    if ratio is None:
        unavailable["displacement_ratio"] = ratio_reason or NEED_TRAVEL
    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason or NEED_PART_PAIR
        unavailable["joint_rotation_uncertainty_deg"] = rotation_reason or NEED_PART_PAIR

    return {
        "engagement": grade,
        "decision_basis": _basis_text(grade, phrase, start, end, start_states, end_states,
                                      start_gap, command_gap),
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": unavailable,
    }

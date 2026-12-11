"""Graded pinch engagement and measured window quantities for one public window.

candidate_01 - explicit ordered rule table.  Each pad is decoded into
parked-open / closed-limit / deflected against the fixed mechanical limits, a
pad that was deflected at the window start and is parked open at the window end
is a released (lost) contact, and the grade then follows from the number of
pads still deflected at the window end.

Frozen A2 contract implemented here (metres, radians, world frame):

  run(inputs) with inputs = arm, aperture_start_rad[2], aperture_end_rad[2],
  aperture_start_gap, and optionally tcp_reference, tcp_end, motion_command,
  part_start, part_end.  Every optional block may be absent; absence is a
  measured-unavailability case, never a wrong window.

  normal    -> engagement, decision_basis, aperture_change_rad{left,right},
               commanded_displacement_m (+uncertainty), achieved_displacement_m
               (+uncertainty), displacement_ratio, joint_rotation_deg
               (+uncertainty), unavailable{quantity: named reason}
  rejection -> {"status": "rejected", "reason": <named reason>}

Window ordering (fixed by the contract): gap_public_calls counts public calls
back from the window end (the anchor call, gap 0), so a SMALLER gap is a LATER
call.  A command recorded with the same gap as the reference pose therefore
lies inside this window; the old "the reference must strictly precede the
command" test - which made every command-at-window-start call undecidable - is
deliberately not used.  A pad parked at the open limit at the window end is no
contact on that pad, never an unusable aperture reading.

Deterministic: no call history, no randomness, no time, no hidden contact or
simulator state.  The same window always yields the same grade and the same
named reasons.
"""

import math

# --- fixed mechanical and window constants (public, not fitted) ------------
OPEN_LIMIT_RAD = 0.0435        # a pad parked here carries nothing
CLOSED_LIMIT_RAD = 0.0015      # mechanical closed limit (aperture noise ~1e-3)
APERTURE_MIN_RAD = -1.0e-6     # outside this a reading is not a finger joint
APERTURE_MAX_RAD = 0.05
TCP_POSITION_UNCERTAINTY_M = 0.0015   # one measured TCP position
PART_YAW_UNCERTAINTY_DEG = 1.5        # one single-view OBB orientation

PARKED = "parked_open"
SHUT = "closed_limit"
DEFLECTED = "deflected"


# --- small parsing helpers (accept python / numpy / transport scalars) ------
def _number(value):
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
    left, right = _number(items[0]), _number(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _number(block.get("gap_public_calls"))


def _vector(block, key, size):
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
        value = _number(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _unit_quaternion_wxyz(block):
    if not isinstance(block, dict):
        return None
    raw = block.get("quaternion_wxyz")
    if raw is None:
        return None
    try:
        items = [_number(v) for v in list(raw)]
    except TypeError:
        return None
    if len(items) != 4 or any(v is None for v in items):
        return None
    norm = math.sqrt(sum(v * v for v in items))
    if not norm > 0.0:
        return None
    return tuple(v / norm for v in items)


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    if not math.isfinite(angle):
        return None
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _quat_angle_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


# --- engagement: per-pad decode + ordered rule table -----------------------
def _pad_state(aperture):
    """Parked at the open limit / shut at the closed limit / holding material."""
    if aperture >= OPEN_LIMIT_RAD:
        return PARKED
    if aperture <= CLOSED_LIMIT_RAD:
        return SHUT
    return DEFLECTED


def _grade(start, end):
    """(engagement, decision_basis) from the two public per-pad aperture pairs."""
    start_state = (_pad_state(start[0]), _pad_state(start[1]))
    end_state = (_pad_state(end[0]), _pad_state(end[1]))

    # Rule 1: a pad that held material at the window start and is parked at the
    # open limit at the window end released it during the commanded motion.
    for index, side in ((0, "left"), (1, "right")):
        if start_state[index] == DEFLECTED and end_state[index] == PARKED:
            return (
                "slipping",
                "lost_contact: the %s pad was deflected at the window start "
                "(%.4f rad) and sits back at the open limit at the window end "
                "(%.4f rad), so that pad was released during the window"
                % (side, start[index], end[index]),
            )

    deflected = (end_state[0] == DEFLECTED, end_state[1] == DEFLECTED)

    # Rule 2: both pads hold material away from both mechanical limits.
    if deflected[0] and deflected[1]:
        return (
            "engaged_on_part",
            "bilateral_deflection: both pads end strictly between the closed "
            "limit (%.4f rad) and the open limit (%.4f rad) - left %.4f rad, "
            "right %.4f rad - so both pads carry part material"
            % (CLOSED_LIMIT_RAD, OPEN_LIMIT_RAD, end[0], end[1]),
        )

    # Rule 3: exactly one pad holds material, the other parked open or shut.
    if deflected[0] or deflected[1]:
        side = "left" if deflected[0] else "right"
        other = "right" if deflected[0] else "left"
        other_state = end_state[1] if deflected[0] else end_state[0]
        return (
            "one_pad_only",
            "unilateral_contact: the %s pad ends deflected (%.4f rad) while "
            "the %s pad ends %s, so only one pad carries the part"
            % (side, end[0] if deflected[0] else end[1], other, other_state),
        )

    # Rule 4: no pad holds material (both shut, both parked, or one of each).
    return (
        "empty_closed",
        "no_pad_contact: neither pad ends deflected (left %s, right %s), so "
        "the gripper carries nothing on this window" % (end_state[0], end_state[1]),
    )


# --- measured quantities ---------------------------------------------------
def _commanded_displacement(tcp_reference, motion_command):
    """(value, uncertainty, named reason) for the commanded hand displacement."""
    if not isinstance(motion_command, dict):
        return None, None, "motion_command_absent_in_window"
    target = _vector(motion_command, "target_position_world", 3)
    if target is None:
        return None, None, "motion_command_target_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose = _vector(tcp_reference, "position_world", 3)
    if pose is None:
        return None, None, "measured_tcp_reference_unavailable"
    # The window command is the straight-line offset from the measured
    # reference TCP to the commanded target, whether the measured pose was
    # taken before or after the command was issued; only its gap is retained
    # for the uncertainty note, it does not make the offset unmeasurable.
    return _distance(pose, target), math.sqrt(2.0) * TCP_POSITION_UNCERTAINTY_M, None


def _achieved_displacement(tcp_reference, tcp_end):
    """(value, uncertainty, named reason) for the achieved hand travel."""
    if not isinstance(tcp_end, dict):
        return None, None, "no_second_ordered_tcp_sample_in_window"
    pose_end = _vector(tcp_end, "position_world", 3)
    if pose_end is None:
        return None, None, "measured_tcp_end_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose_ref = _vector(tcp_reference, "position_world", 3)
    if pose_ref is None:
        return None, None, "measured_tcp_reference_unavailable"
    gap_end = _gap(tcp_end)
    gap_ref = _gap(tcp_reference)
    if gap_end is None or gap_ref is None or not gap_end < gap_ref:
        return None, None, "tcp_samples_not_time_ordered"
    return _distance(pose_ref, pose_end), math.sqrt(2.0) * TCP_POSITION_UNCERTAINTY_M, None


def _joint_rotation(part_start, part_end):
    """(signed degrees about world +Z, uncertainty, named reason)."""
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "needs_two_ordered_part_estimates"
    quat_start = _unit_quaternion_wxyz(part_start)
    quat_end = _unit_quaternion_wxyz(part_end)
    if quat_start is None or quat_end is None:
        return None, None, "part_orientation_unavailable"
    gap_start = _gap(part_start)
    gap_end = _gap(part_end)
    if gap_start is None or gap_end is None or not gap_end < gap_start:
        return None, None, "part_estimates_not_time_ordered"
    delta = _wrap_deg(_yaw_deg(quat_end) - _yaw_deg(quat_start))
    if delta is None:
        return None, None, "part_orientation_unavailable"
    tilt = max(0.0, _quat_angle_deg(quat_start, quat_end) - abs(delta))
    base = math.sqrt(2.0) * PART_YAW_UNCERTAINTY_DEG
    return delta, math.sqrt(base * base + (0.25 * tilt) ** 2), None


def run(inputs):
    """Decide one short public pinch window; never move the robot."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _number(data.get("aperture_start_gap"))

    # Rejection is reserved for genuinely non-attributable windows.
    if start is None or end is None:
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if any(v < APERTURE_MIN_RAD or v > APERTURE_MAX_RAD for v in start + end):
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if start_gap is not None and start_gap <= 0.0:
        # start and end are the same public call: no interval to attribute.
        return {"status": "rejected", "reason": "no_aperture_interval"}

    change = {"left": float(end[0] - start[0]), "right": float(end[1] - start[1])}
    grade, basis = _grade(start, end)

    tcp_reference = data.get("tcp_reference")
    commanded, commanded_unc, commanded_reason = _commanded_displacement(
        tcp_reference, data.get("motion_command"))
    achieved, achieved_unc, achieved_reason = _achieved_displacement(
        tcp_reference, data.get("tcp_end"))

    ratio = None
    if achieved is not None and commanded is not None and commanded > 0.0:
        ratio = achieved / commanded

    rotation, rotation_unc, rotation_reason = _joint_rotation(
        data.get("part_start"), data.get("part_end"))

    unavailable = {}
    if commanded is None:
        unavailable["commanded_displacement_m"] = commanded_reason
        unavailable["commanded_displacement_uncertainty_m"] = commanded_reason
    if achieved is None:
        unavailable["achieved_displacement_m"] = achieved_reason
        unavailable["achieved_displacement_uncertainty_m"] = achieved_reason
    if ratio is None:
        if achieved is None:
            unavailable["displacement_ratio"] = "achieved_displacement_unmeasured"
        elif commanded is None:
            unavailable["displacement_ratio"] = "commanded_displacement_unmeasured"
        else:
            unavailable["displacement_ratio"] = "zero_commanded_displacement"
    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason
        unavailable["joint_rotation_uncertainty_deg"] = rotation_reason

    return {
        "engagement": grade,
        "decision_basis": basis,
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

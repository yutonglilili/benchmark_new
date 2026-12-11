"""Graded pinch engagement and measured window quantities for one public window.

candidate_02 - per-pad transition machine.  Instead of a priority cascade over
whole-window end states, every pad is run through a small transition table
(start state x end state -> contact verdict: held / released / none) and the
window grade is the join of the two pad verdicts.  The commanded displacement is
reported only when the measured reference does not postdate the command; when
it does, the offset is a post-command residual rather than the displacement of
this window and the quantity is returned as a named unavailability.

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

Window ordering: gap_public_calls counts public calls back from the window end
(anchor call, gap 0), so a smaller gap is a later call.  A command recorded at
the window start is inside the window; a pad parked at the open limit at the
window end is simply no contact on that pad.

Deterministic: no history, no randomness, no time, no hidden state.
"""

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_MIN_RAD = -1.0e-6
APERTURE_MAX_RAD = 0.05
TCP_SIGMA_M = 0.002            # one measured TCP position, quadrature component
PART_YAW_SIGMA_DEG = 1.5

OPEN = "open"
CLOSED = "closed"
LOADED = "loaded"

HELD = "held"
RELEASED = "released"
NO_CONTACT = "none"

# start state x end state -> per-pad contact verdict
PAD_TRANSITION = {
    (OPEN, OPEN): NO_CONTACT,        # parked throughout
    (OPEN, CLOSED): NO_CONTACT,      # closed on nothing
    (OPEN, LOADED): HELD,            # closed onto material
    (CLOSED, OPEN): NO_CONTACT,      # opened, nothing was carried
    (CLOSED, CLOSED): NO_CONTACT,    # shut throughout
    (CLOSED, LOADED): HELD,          # opened onto material
    (LOADED, OPEN): RELEASED,        # carried material, then let it go
    (LOADED, CLOSED): NO_CONTACT,    # squeezed material out and shut
    (LOADED, LOADED): HELD,          # still carrying material
}


# --- scalar parsing --------------------------------------------------------
def _num(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _seq(value, size):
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
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return out


def _gap_of(block):
    if not isinstance(block, dict):
        return None
    return _num(block.get("gap_public_calls"))


def _position(block):
    if not isinstance(block, dict):
        return None
    return _seq(block.get("position_world"), 3)


def _target(block):
    if not isinstance(block, dict):
        return None
    return _seq(block.get("target_position_world"), 3)


def _quaternion(block):
    """Normalised (w, x, y, z) of a WXYZ block, or None."""
    if not isinstance(block, dict):
        return None
    values = _seq(block.get("quaternion_wxyz"), 4)
    if values is None:
        return None
    norm = math.sqrt(sum(v * v for v in values))
    if not norm > 0.0:
        return None
    return [v / norm for v in values]


def _yaw_deg(quat):
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _angle_between_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _norm3(vec):
    return math.sqrt(sum(v * v for v in vec))


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _wrap(angle):
    return (angle + 180.0) % 360.0 - 180.0


# --- engagement ------------------------------------------------------------
def _state(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return OPEN
    if aperture <= CLOSED_LIMIT_RAD:
        return CLOSED
    return LOADED


def _grade(start, end):
    """(engagement, decision_basis) via the per-pad transition machine."""
    sides = ("left", "right")
    verdicts = []
    for i in (0, 1):
        key = (_state(start[i]), _state(end[i]))
        verdicts.append(PAD_TRANSITION[key])

    if RELEASED in verdicts:
        i = verdicts.index(RELEASED)
        return (
            "slipping",
            "transition %s: %s pad went %s -> %s (%.4f -> %.4f rad), i.e. it "
            "carried material at the window start and let it go during the "
            "window" % ("loaded->open", sides[i], _state(start[i]),
                        _state(end[i]), start[i], end[i]),
        )

    held = [i for i in (0, 1) if verdicts[i] == HELD]
    if len(held) == 2:
        return (
            "engaged_on_part",
            "transition held+held: both pads end between the closed limit "
            "(%.4f rad) and the open limit (%.4f rad) - %.4f and %.4f rad - so "
            "both carry part material" % (CLOSED_LIMIT_RAD, OPEN_LIMIT_RAD,
                                          end[0], end[1]),
        )
    if len(held) == 1:
        i = held[0]
        j = 1 - i
        return (
            "one_pad_only",
            "transition held+%s: the %s pad carries material at %.4f rad while "
            "the %s pad ends %s (%.4f rad); the open-limit pad is decoded as no "
            "contact, not as an unusable reading"
            % (verdicts[j], sides[i], end[i], sides[j], _state(end[j]), end[j]),
        )
    return (
        "empty_closed",
        "transition none+none: pad verdicts are %s/%s with end states %s/%s "
        "(%.4f/%.4f rad), so no pad carries the part on this window"
        % (verdicts[0], verdicts[1], _state(end[0]), _state(end[1]),
           end[0], end[1]),
    )


# --- quantities ------------------------------------------------------------
def _commanded(tcp_reference, motion_command):
    if not isinstance(motion_command, dict):
        return None, None, "motion_command_absent_in_window"
    target = _target(motion_command)
    if target is None:
        return None, None, "motion_command_target_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose = _position(tcp_reference)
    if pose is None:
        return None, None, "measured_tcp_reference_unavailable"
    ref_gap = _gap_of(tcp_reference)
    cmd_gap = _gap_of(motion_command)
    if ref_gap is not None and cmd_gap is not None and ref_gap < cmd_gap:
        return None, None, "tcp_reference_postdates_command"
    length = _norm3(_sub(target, pose))
    return length, math.sqrt(2.0) * TCP_SIGMA_M, None


def _achieved(tcp_reference, tcp_end):
    if not isinstance(tcp_end, dict):
        return None, None, "no_second_ordered_tcp_sample_in_window"
    pose_end = _position(tcp_end)
    if pose_end is None:
        return None, None, "measured_tcp_end_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose_ref = _position(tcp_reference)
    if pose_ref is None:
        return None, None, "measured_tcp_reference_unavailable"
    gap_end = _gap_of(tcp_end)
    gap_ref = _gap_of(tcp_reference)
    if gap_end is None or gap_ref is None or gap_end >= gap_ref:
        return None, None, "tcp_samples_not_time_ordered"
    return _norm3(_sub(pose_end, pose_ref)), math.sqrt(2.0) * TCP_SIGMA_M, None


def _rotation(part_start, part_end):
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "needs_two_ordered_part_estimates"
    quat_start = _quaternion(part_start)
    quat_end = _quaternion(part_end)
    if quat_start is None or quat_end is None:
        return None, None, "part_orientation_unavailable"
    gap_start = _gap_of(part_start)
    gap_end = _gap_of(part_end)
    if gap_start is None or gap_end is None or gap_end >= gap_start:
        return None, None, "part_estimates_not_time_ordered"
    delta = _wrap(_yaw_deg(quat_end) - _yaw_deg(quat_start))
    tilt = max(0.0, _angle_between_deg(quat_start, quat_end) - abs(delta))
    return delta, math.sqrt(2.0 * PART_YAW_SIGMA_DEG ** 2 + (0.3 * tilt) ** 2), None


def run(inputs):
    """Decide one short public pinch window; never move the robot."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _seq(data.get("aperture_start_rad"), 2)
    end = _seq(data.get("aperture_end_rad"), 2)
    start_gap = _num(data.get("aperture_start_gap"))

    if start is None or end is None:
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if any(v < APERTURE_MIN_RAD or v > APERTURE_MAX_RAD for v in start + end):
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if start_gap is not None and start_gap <= 0.0:
        return {"status": "rejected", "reason": "no_aperture_interval"}

    grade, basis = _grade(start, end)
    tcp_reference = data.get("tcp_reference")
    commanded, commanded_unc, commanded_reason = _commanded(
        tcp_reference, data.get("motion_command"))
    achieved, achieved_unc, achieved_reason = _achieved(
        tcp_reference, data.get("tcp_end"))
    rotation, rotation_unc, rotation_reason = _rotation(
        data.get("part_start"), data.get("part_end"))

    ratio = None
    ratio_reason = None
    if achieved is None:
        ratio_reason = "achieved_displacement_unmeasured"
    elif commanded is None:
        ratio_reason = "commanded_displacement_unmeasured"
    elif commanded <= 0.0:
        ratio_reason = "zero_commanded_displacement"
    else:
        ratio = achieved / commanded

    unavailable = {}
    if commanded is None:
        unavailable["commanded_displacement_m"] = commanded_reason
        unavailable["commanded_displacement_uncertainty_m"] = commanded_reason
    if achieved is None:
        unavailable["achieved_displacement_m"] = achieved_reason
        unavailable["achieved_displacement_uncertainty_m"] = achieved_reason
    if ratio_reason is not None:
        unavailable["displacement_ratio"] = ratio_reason
    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason
        unavailable["joint_rotation_uncertainty_deg"] = rotation_reason

    return {
        "engagement": grade,
        "decision_basis": basis,
        "aperture_change_rad": {"left": start[0] * -1.0 + end[0],
                                "right": start[1] * -1.0 + end[1]},
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": unavailable,
    }

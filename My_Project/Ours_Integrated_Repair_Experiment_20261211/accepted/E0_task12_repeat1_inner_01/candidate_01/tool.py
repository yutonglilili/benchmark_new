"""Graded pinch engagement and articulated-motion estimator, candidate_01.

Method: an explicit ordered rule table (state machine) over one public window.

The window runs from the earlier per-pad finger reading (gap
``aperture_start_gap``, a larger gap means an earlier public call) to the anchor
reading (gap 0).  Every public call is ordered by that gap only; nothing is
inferred from call history, robot state or simulator state, so repeated calls
on the same window return the same answer.

Decision order (first applicable rule wins):

  1. a missing / undecodable finger pair            -> aperture_unavailable
  2. a finger value outside the physical joint range -> contradictory_evidence
  3. no commanded motion inside the window           -> no_motion_commanded
     (no motion_command at all, or its gap is larger than the start gap, i.e.
     the command predates the window start)
  4. both pads parked at the open limit at window end -> no_closure_response
     (nothing ever left the open limit), or ``slipping`` when a start pad was
     already deflected, i.e. a contact was released back to the open limit
  5. both pads at the closed limit, or one closed and one parked open
                                                     -> empty_closed
  6. exactly one pad deflected and the other closed or parked open
                                                     -> one_pad_only
  7. both pads deflected away from the limits        -> engaged_on_part

A commanded motion whose gap equals ``aperture_start_gap`` was issued at the
window start and is inside the window, so it is attributed exactly like a
command that lands strictly inside; a pad parked at the open limit is decoded
as "no contact on that pad" instead of collapsing the whole window.

Quantities that this single window cannot measure are returned as null with
exactly one named reason, never as an invented zero.
"""

import math

# --- public mechanical limits and window constants -------------------------
CLOSED_LIMIT_RAD = 0.0015      # a pad here carries nothing between it and the part
OPEN_LIMIT_RAD = 0.0435        # a pad here never left its fully open limit
LIMIT_TOL_RAD = 0.0005         # public aperture tolerance at either limit
APERTURE_MIN_RAD = -1.0e-6     # outside [MIN, MAX] the value is not a joint reading
APERTURE_MAX_RAD = 0.0500

TCP_UNCERTAINTY_M = 0.002      # one measured TCP pose
TCP_END_UNCERTAINTY_M = 0.003  # two measured TCP poses
ROTATION_UNCERTAINTY_DEG = 1.0  # one segmented part orientation pair

OPEN = "open"
CLOSED = "closed"
CONTACT = "contact"


# --- decoding helpers ------------------------------------------------------
def _num(value):
    """Finite float, or None for anything that is not a usable number."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    """Two finite floats [left, right], or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = _num(items[0]), _num(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _block(value):
    return value if isinstance(value, dict) else None


def _gap(value):
    block = _block(value)
    if block is None:
        return None
    return _num(block.get("gap_public_calls"))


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
        number = _num(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _quat_wxyz(value):
    raw = _vec(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(c * c for c in raw))
    if norm <= 0.0:
        return None
    return tuple(c / norm for c in raw)


def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def _yaw_deg(quat_wxyz):
    """Signed yaw about world +Z of a normalised WXYZ quaternion."""
    w, x, y, z = quat_wxyz
    sin_y = 2.0 * (w * z + x * y)
    cos_y = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(sin_y, cos_y))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


# --- per-pad state ---------------------------------------------------------
def pad_state(value):
    """Open-limit, closed-limit or deflected (part holding the pad) state."""
    if value <= CLOSED_LIMIT_RAD + LIMIT_TOL_RAD:
        return CLOSED
    if value >= OPEN_LIMIT_RAD - LIMIT_TOL_RAD:
        return OPEN
    return CONTACT


# --- measured quantities ---------------------------------------------------
def aperture_change(start, end, out_of_range):
    """Per-pad end-minus-start aperture change, or (None, named reason)."""
    if start is None or end is None:
        return None, "missing_reading"
    if out_of_range:
        return None, "out_of_range"
    return {"left": float(end[0] - start[0]),
            "right": float(end[1] - start[1])}, None


def commanded_displacement(tcp, command):
    """|command target - measured reference pose| and its uncertainty."""
    pose = _vec(tcp, "position_world", 3)
    target = _vec(command, "target_position_world", 3)
    pose_gap = _gap(tcp)
    command_gap = _gap(command)
    if pose is None or target is None:
        return None, None, "missing_reading"
    if pose_gap is None or command_gap is None:
        return None, None, "unordered_samples"
    return _distance(pose, target), TCP_UNCERTAINTY_M, None


def achieved_displacement(tcp, tcp_end):
    """|end pose - reference pose| for one distinct later measured pose."""
    if tcp_end is None:
        return None, None, "missing_reading"
    start_pos = _vec(tcp, "position_world", 3) if tcp is not None else None
    end_pos = _vec(tcp_end, "position_world", 3)
    start_gap = _gap(tcp)
    end_gap = _gap(tcp_end)
    if start_pos is None or end_pos is None:
        return None, None, "missing_reading"
    if start_gap is None or end_gap is None:
        return None, None, "unordered_samples"
    if end_gap >= start_gap:
        # the two poses are the same public call or cannot be ordered
        return None, None, "unordered_samples"
    return _distance(start_pos, end_pos), TCP_END_UNCERTAINTY_M, None


def displacement_ratio(achieved, achieved_unc, commanded, commanded_unc):
    """Achieved / commanded with a propagated uncertainty."""
    if achieved is None:
        return None, None, "missing_reading"
    if commanded is None:
        return None, None, "missing_reading"
    if commanded <= 0.0:
        return None, None, "divided_by_zero"
    ratio = achieved / commanded
    if achieved > 0.0 and commanded_unc and achieved_unc is not None:
        relative = math.hypot(achieved_unc / achieved, commanded_unc / commanded)
        return ratio, abs(ratio) * relative, None
    return ratio, abs(achieved_unc or 0.0) / commanded, None


def joint_rotation(part_start, part_end):
    """Signed world +Z yaw rotation between two ordered part estimates."""
    if part_start is None or part_end is None:
        return None, None, "missing_reading"
    start_gap = _gap(part_start)
    end_gap = _gap(part_end)
    start_q = _quat_wxyz(part_start)
    end_q = _quat_wxyz(part_end)
    if start_q is None or end_q is None:
        return None, None, "missing_reading"
    if start_gap is None or end_gap is None:
        return None, None, "unordered_samples"
    if end_gap >= start_gap:
        return None, None, "unordered_samples"
    delta = _wrap_deg(_yaw_deg(end_q) - _yaw_deg(start_q))
    return delta, ROTATION_UNCERTAINTY_DEG, None


def hinge_radius(part_start, part_end):
    """Hinge radius is not identifiable from one window of this call pattern."""
    if part_start is None or part_end is None:
        return None, "missing_reading"
    return None, "not_measured"


# --- engagement decision ---------------------------------------------------
def classify(start, end, start_gap, command):
    """Ordered rule table over the public window. Returns (grade, reason, tag)."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable", "aperture_missing"

    for value in (start[0], start[1], end[0], end[1]):
        if value < APERTURE_MIN_RAD or value > APERTURE_MAX_RAD:
            return "insufficient_evidence", "contradictory_evidence", "out_of_range"

    command_gap = _gap(command)
    if command_gap is None:
        # nothing was commanded inside this window
        return "insufficient_evidence", "no_motion_commanded", "no_command"
    if start_gap is not None and command_gap > start_gap:
        # the command predates the window start: still no motion inside it
        return "insufficient_evidence", "no_motion_commanded", "command_before_window"

    left, right = pad_state(end[0]), pad_state(end[1])
    start_states = (pad_state(start[0]), pad_state(start[1]))

    if left == OPEN and right == OPEN:
        if CONTACT in start_states:
            # a pad that was holding the part came free again: lost contact
            return "slipping", None, "released_to_open_limit"
        return "insufficient_evidence", "no_closure_response", "never_left_open_limit"

    if left == CLOSED and right == CLOSED:
        return "empty_closed", None, "both_at_closed_limit"

    if {left, right} == {OPEN, CLOSED}:
        return "empty_closed", None, "no_pad_holds_part"

    if CONTACT in (left, right):
        if left == CONTACT and right == CONTACT:
            return "engaged_on_part", None, "bilateral_deflection"
        return "one_pad_only", None, "single_pad_contact"

    # unreachable with the three states above; keep the contract total
    return "insufficient_evidence", "contradictory_evidence", "undecodable_pad_pair"


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Estimate graded engagement and measured quantities for one public window."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _num(data.get("aperture_start_gap"))
    command = _block(data.get("motion_command"))
    tcp = _block(data.get("tcp_reference"))
    tcp_end = _block(data.get("tcp_end"))
    part_start = _block(data.get("part_start"))
    part_end = _block(data.get("part_end"))

    grade, reason, _tag = classify(start, end, start_gap, command)

    out_of_range = False
    if start is not None and end is not None:
        out_of_range = any(value < APERTURE_MIN_RAD or value > APERTURE_MAX_RAD
                           for value in (start[0], start[1], end[0], end[1]))

    change, change_reason = aperture_change(start, end, out_of_range)

    commanded, commanded_unc, commanded_reason = commanded_displacement(tcp, command)
    achieved, achieved_unc, achieved_reason = achieved_displacement(tcp, tcp_end)
    ratio, ratio_unc, ratio_reason = displacement_ratio(achieved, achieved_unc,
                                                        commanded, commanded_unc)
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

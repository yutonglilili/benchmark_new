"""Graded pinch / articulated-motion estimator for one short public window.

candidate_01 - ordered rule table over the PAIR of end apertures.

Read of the frozen contract (metres, radians, world frame; gaps in public calls
of one episode where a LARGER gap is an EARLIER call):

  input  : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
           tcp_reference, motion_command, part_start, part_end
  output : engagement, not_decided_reason, aperture_change_rad{left,right},
           commanded_displacement_m, achieved_displacement_m,
           displacement_ratio, joint_rotation_deg,
           joint_rotation_uncertainty_deg, per-quantity named reasons and an
           unavailable_reasons map.

Window ordering: the window runs from the start finger reading
(gap == aperture_start_gap) to the window end (gap 0).  A call whose gap is
larger than the start gap happened before the window; a call whose gap equals
the start gap is AT the window start and is therefore INSIDE the window; a call
whose gap is 0 is the window end.  Command attribution is presence based: the
input contract makes motion_command null exactly when no command was captured,
so a non-null command is the commanded motion of this window - at its start,
inside it, or issued just before it - and a recorded command is never a reason
to refuse the window.

Decision method of this candidate: an explicit, precedence-ordered rule table
over the *pair* of end apertures, guarded only by readability and by the
published sanity range.  The aperture response (end - start) is reported as
measured evidence and is never folded into the label.  There is no fitted
weight, no per-seed table and no call history: the same window always returns
the same grade and the same named reasons.

Pad states are the published mechanical limits of the Lift2 fingers:

  closed : a <= 0.0015 rad   (mechanical closed limit; nothing between the pads)
  open   : a >= 0.0435 rad   (parked at the open limit; no contact on that pad)
  loaded : in between        (part material between pad and part)

A pad parked at the open limit is decisive evidence ("no contact on that pad"),
never an unusable aperture reading.
"""

import math

# --- published Lift2 finger limits (radians) ------------------------------
CLOSED_LIMIT_RAD = 0.0015    # mechanical closed limit, about one noise step
OPEN_LIMIT_RAD = 0.0435      # fully open; a pad parked here holds nothing
SANE_MIN_RAD = -1.0e-6       # outside this the value is not a joint angle
SANE_MAX_RAD = 0.0500        # outside this the value is not a joint angle

PART_YAW_UNCERTAINTY_DEG = 1.5   # one single-view OBB orientation estimate
TILT_PENALTY = 0.25              # weight of non-yaw rotation in the uncertainty

# --- named unavailability of the quantities one window cannot measure -----
ACHIEVED_REASON = ("no_second_ordered_tcp_sample_in_window: the frozen input "
                   "contract carries one measured TCP pose, so hand travel is "
                   "not measurable and is never reported as zero")
RATIO_REASON = ("achieved_displacement_not_measurable: the ratio needs a "
                "measured achieved displacement, which one TCP sample cannot "
                "supply")
HINGE_REASON = ("hinge_radius_not_identifiable_from_one_window: one TCP sample "
                "and at most one distinct part capture cannot separate hinge "
                "radius from pad compliance")


# --- parsing helpers ------------------------------------------------------
def _finite(value):
    """Finite float or None (never a silent zero for a missing reading)."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    """Two finite floats as a tuple, or None when the pair is unreadable."""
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


def _vector(value, size):
    """A finite vector of the requested length, or None."""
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
        number = _finite(item)
        if number is None:
            return None
        out.append(number)
    return tuple(out)


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _finite(block.get("gap_public_calls"))


def _quat_wxyz(block):
    """Unit quaternion in the published WXYZ order, or None."""
    if not isinstance(block, dict):
        return None
    values = _vector(block.get("quaternion_wxyz"), 4)
    if values is None:
        return None
    norm = math.sqrt(sum(v * v for v in values))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return tuple(v / norm for v in values)


def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


# --- ordering (larger gap == earlier public call) -------------------------
def command_carried_by_window(command, start_gap):
    """True when this window carries a commanded TCP target.

    The frozen input contract makes motion_command null exactly when no command
    was captured for the window, so the presence of the block - not its
    public-call gap ordering - is the evidence that motion was commanded.  A
    command recorded at the window start (its gap equals the start reading's
    gap) is inside the window, and a command issued before the window opened is
    still the motion this window observes; neither is a reason to refuse.
    """
    if not isinstance(command, dict):
        return False
    return True


# --- pad states -----------------------------------------------------------
def pad_state(aperture):
    if aperture <= CLOSED_LIMIT_RAD:
        return "closed"
    if aperture >= OPEN_LIMIT_RAD:
        return "open"
    return "loaded"


def held_material_at_start(start):
    """A pad carried part material at the window start (not at a limit)."""
    return any(CLOSED_LIMIT_RAD < value < OPEN_LIMIT_RAD for value in start)


# --- the ordered rule table ----------------------------------------------
def grade_window(start, end, start_gap, command):
    """Return (engagement, not_decided_reason) for one window."""
    if start is None or end is None:
        # No readable per-pad pair: this is a missing reading, not a closure.
        return "insufficient_evidence", "aperture_unavailable"

    readings = (start[0], start[1], end[0], end[1])
    if any(value < SANE_MIN_RAD or value > SANE_MAX_RAD for value in readings):
        return "insufficient_evidence", "contradictory_evidence"

    states = (pad_state(end[0]), pad_state(end[1]))
    closed_n = states.count("closed")
    open_n = states.count("open")
    loaded_n = states.count("loaded")
    carried = held_material_at_start(start)

    # 1) both pads at the mechanical closed limit: closed on nothing.
    if closed_n == 2:
        return "empty_closed", None

    # 2) one pad closed on nothing, the other carrying material: re-seat.
    if closed_n == 1 and loaded_n == 1:
        return "one_pad_only", None

    # 3) one pad closed on nothing, the other parked open: nothing was ever
    #    gripped unless a pad still held material at the window start, which
    #    would mean the part was released during the window.
    if closed_n == 1 and open_n == 1:
        return ("slipping" if carried else "empty_closed"), None

    # 4) one pad parked at the open limit, the other loaded: one-sided contact.
    #    A parked pad is decisive, never an unusable reading.
    if open_n == 1 and loaded_n == 1:
        return "one_pad_only", None

    # 5) both pads held away from both limits by part material.
    if loaded_n == 2:
        return "engaged_on_part", None

    # 6) both pads parked at the open limit: nothing is held between them.
    if not command_carried_by_window(command, start_gap):
        return "insufficient_evidence", "no_motion_commanded"
    if carried:
        return "slipping", None
    return "insufficient_evidence", "no_closure_under_command"


# --- commanded / achieved displacement -----------------------------------
def commanded_displacement(tcp, command):
    """(|measured TCP - commanded target|, None) or (None, named reason)."""
    if not isinstance(tcp, dict):
        return None, "no_measured_tcp_pose_in_window"
    pose = _vector(tcp.get("position_world"), 3)
    if pose is None:
        return None, "measured_tcp_pose_unreadable"
    if not isinstance(command, dict):
        return None, "no_commanded_target_in_window"
    target = _vector(command.get("target_position_world"), 3)
    if target is None:
        return None, "commanded_target_unreadable"

    tcp_gap, command_gap = _gap(tcp), _gap(command)
    if tcp_gap is None or command_gap is None:
        return None, "tcp_and_command_call_order_unknown"
    if tcp_gap <= command_gap:
        # The measured pose was taken at or after the command, so it cannot
        # serve as the reference the command was issued from.
        return None, "measured_tcp_pose_does_not_precede_the_command"
    return _distance(pose, target), None


# --- articulated rotation -------------------------------------------------
def quat_yaw_deg(quat_wxyz):
    """Signed yaw about world +Z of a WXYZ quaternion, in degrees."""
    w, x, y, z = quat_wxyz
    sin_yaw = 2.0 * (w * z + x * y)
    cos_yaw = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(sin_yaw, cos_yaw))


def wrap_deg(angle):
    """Wrap an angle in degrees to (-180, 180]."""
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def quat_angle_deg(a, b):
    """Unsigned angle in degrees between two unit WXYZ quaternions."""
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def joint_rotation(part_start, part_end):
    """(degrees, uncertainty_deg, None) or (None, None, named reason)."""
    first_q = _quat_wxyz(part_start)
    second_q = _quat_wxyz(part_end)
    if first_q is None and second_q is None:
        return None, None, "part_not_observed_in_window"
    if first_q is None or second_q is None:
        return None, None, "only_one_part_capture_in_window"

    first_gap, second_gap = _gap(part_start), _gap(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "part_capture_order_unknown"
    if abs(first_gap - second_gap) <= 1.0e-9:
        return None, None, ("part_start_and_part_end_are_one_capture: "
                            "the window carries a single part estimate")

    earlier, later = ((first_q, second_q) if first_gap > second_gap
                      else (second_q, first_q))
    yaw_change = wrap_deg(quat_yaw_deg(later) - quat_yaw_deg(earlier))
    tilt = max(0.0, quat_angle_deg(earlier, later) - abs(yaw_change))
    base = math.sqrt(2.0) * PART_YAW_UNCERTAINTY_DEG
    uncertainty = math.sqrt(base * base + (TILT_PENALTY * tilt) ** 2)
    return yaw_change, uncertainty, None


# --- top level -----------------------------------------------------------
def _fallback():
    """Schema-valid honest unknown; used only if the inputs cannot be parsed."""
    reasons = {
        "commanded_displacement_m": "estimator_failed_to_read_the_window",
        "achieved_displacement_m": ACHIEVED_REASON,
        "displacement_ratio": RATIO_REASON,
        "joint_rotation_deg": "estimator_failed_to_read_the_window",
        "joint_rotation_uncertainty_deg": "estimator_failed_to_read_the_window",
        "hinge_radius_m": HINGE_REASON,
    }
    return {
        "engagement": "insufficient_evidence",
        "not_decided_reason": "contradictory_evidence",
        "aperture_change_rad": {"left": 0.0, "right": 0.0},
        "commanded_displacement_m": None,
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None,
        "joint_rotation_uncertainty_deg": None,
        "commanded_displacement_reason": "estimator_failed_to_read_the_window",
        "achieved_displacement_reason": ACHIEVED_REASON,
        "displacement_ratio_reason": RATIO_REASON,
        "joint_rotation_reason": "estimator_failed_to_read_the_window",
        "hinge_radius_m": None,
        "hinge_radius_reason": HINGE_REASON,
        "unavailable_reasons": reasons,
    }


def _estimate(data):
    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _finite(data.get("aperture_start_gap"))
    command = data.get("motion_command")

    engagement, not_decided_reason = grade_window(start, end, start_gap, command)

    if start is not None and end is not None:
        change = {"left": float(end[0] - start[0]),
                  "right": float(end[1] - start[1])}
    else:
        change = {"left": 0.0, "right": 0.0}

    commanded, commanded_reason = commanded_displacement(
        data.get("tcp_reference"), command)
    achieved, achieved_reason = None, ACHIEVED_REASON
    ratio, ratio_reason = None, RATIO_REASON
    rotation, rotation_unc, rotation_reason = joint_rotation(
        data.get("part_start"), data.get("part_end"))
    hinge, hinge_reason = None, HINGE_REASON

    reasons = {}
    for name, value, why in (
            ("commanded_displacement_m", commanded, commanded_reason),
            ("achieved_displacement_m", achieved, achieved_reason),
            ("displacement_ratio", ratio, ratio_reason),
            ("joint_rotation_deg", rotation, rotation_reason),
            ("hinge_radius_m", hinge, hinge_reason)):
        if value is None and why is not None:
            reasons[name] = why
    if rotation is None and rotation_reason is not None:
        reasons["joint_rotation_uncertainty_deg"] = rotation_reason

    return {
        "engagement": engagement,
        "not_decided_reason": not_decided_reason,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "commanded_displacement_reason": commanded_reason,
        "achieved_displacement_reason": achieved_reason,
        "displacement_ratio_reason": ratio_reason,
        "joint_rotation_reason": rotation_reason,
        "hinge_radius_m": hinge,
        "hinge_radius_reason": hinge_reason,
        "unavailable_reasons": reasons,
    }


def run(inputs):
    """One graded decision plus every measurable quantity for one window."""
    data = inputs if isinstance(inputs, dict) else {}
    try:
        return _estimate(data)
    except Exception:
        return _fallback()

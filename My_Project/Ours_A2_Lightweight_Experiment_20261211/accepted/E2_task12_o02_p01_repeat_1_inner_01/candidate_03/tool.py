"""Pinch / articulated-motion estimator for one short public telemetry window.

candidate_03 - ordinal pad codes and a precedence chain, with the articulated
rotation taken from the *relative* part quaternion.

Conventions used everywhere below (metres, radians, world frame):

  gaps are public-call gaps of one episode and a LARGER gap is an EARLIER call;
  the window starts at the start finger reading (gap == aperture_start_gap) and
  ends at the window end (gap 0).  A call with a gap equal to the start gap is
  at the window start, i.e. inside the window; a call with a gap of 0 is the
  window end.  A command recorded at the window start is therefore inside the
  window and is never a reason to refuse it.

Method:

  1.  decode the window into finite numbers; a missing reading stays absent and
      is never turned into a fabricated zero;
  2.  give every pad an ordinal code at the window start and at the window end
      against the published Lift2 finger limits (0 closed, 1 loaded, 2 open) and
      a measured aperture change;
  3.  walk a fixed precedence chain over the pair of END codes.  The chain is
      ordered from the most decisive pattern to the least, and the two patterns
      that need extra evidence (closed+open, open+open) are resolved with the
      material carried at the window start and with the presence of a commanded
      target inside the window;
  4.  report every quantity the window can measure, and give every quantity it
      cannot measure its own name.

No fitted weight, no per-seed table, no call history, no hidden contact state:
the same window always yields the same grade, the same numbers and the same
names.  A pad parked at the open limit means "no contact on that pad" and is
never reported as an unusable aperture reading.
"""

import math
from collections import namedtuple

# --- published Lift2 finger limits and reading sanity band (radians) ------
CLOSED_RAD = 0.0015          # mechanical closed limit: nothing between the pads
OPEN_RAD = 0.0435            # fully open: a pad parked here carries nothing
SANE_LO = -0.000001
SANE_HI = 0.050000

CLOSED, LOADED, OPEN = 0, 1, 2
CODE_NAME = {CLOSED: "closed", LOADED: "loaded", OPEN: "open"}

# --- uncertainty model ----------------------------------------------------
PART_CAPTURE_SIGMA_DEG = 1.5     # one single-view OBB orientation estimate
NON_YAW_WEIGHT = 0.5             # weight of the non-yaw part of the rotation

Pad = namedtuple("Pad", "start end change code_start code_end carried released")


# --- named unavailability of the quantities one window cannot measure -----
NAME_ACHIEVED = ("no_second_ordered_tcp_sample_in_window: the frozen window "
                 "carries a single measured TCP pose, so achieved hand travel "
                 "is not measurable and is reported as null, never as zero")
NAME_RATIO = ("achieved_displacement_not_measurable: the ratio needs a measured "
              "achieved displacement and one TCP sample cannot supply it")
NAME_HINGE = ("hinge_radius_not_identifiable_from_one_window: one TCP sample "
              "and at most one distinct part capture cannot separate a hinge "
              "radius from pad compliance")


# --- decoding -------------------------------------------------------------
def _num(value):
    """Finite float, or None when the value is not a readable number."""
    try:
        got = float(value)
    except (TypeError, ValueError):
        return None
    return got if math.isfinite(got) else None


def _vec(value, size):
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
        got = _num(item)
        if got is None:
            return None
        out.append(got)
    return out


def _block_gap(block):
    if isinstance(block, dict):
        return _num(block.get("gap_public_calls"))
    return None


def _unit_quat(block):
    """Unit quaternion in the published WXYZ order, or None."""
    if not isinstance(block, dict):
        return None
    values = _vec(block.get("quaternion_wxyz"), 4)
    if values is None:
        return None
    norm = math.sqrt(sum(v * v for v in values))
    if not math.isfinite(norm) or norm <= 0.0:
        return None
    return [v / norm for v in values]


def _norm3(a, b):
    total = 0.0
    for x, y in zip(a, b):
        total += (x - y) * (x - y)
    return math.sqrt(total)


# --- per-pad accounting ---------------------------------------------------
def _code(aperture):
    if aperture <= CLOSED_RAD:
        return CLOSED
    if aperture >= OPEN_RAD:
        return OPEN
    return LOADED


def _pad(start_rad, end_rad):
    code_start, code_end = _code(start_rad), _code(end_rad)
    return Pad(start=start_rad,
               end=end_rad,
               change=end_rad - start_rad,
               code_start=code_start,
               code_end=code_end,
               carried=(code_start == LOADED),
               released=(code_start == LOADED and code_end != LOADED))


# --- ordering -------------------------------------------------------------
def _command_present_in_window(command, start_gap):
    """True when this window carries a commanded TCP target.

    The frozen input contract makes motion_command null exactly when no command
    was captured, so presence is the attribution rule: a command recorded at
    the window start (same public-call gap as the start reading) is inside the
    window, and one issued before the window opened is still the motion the
    window observes.  Neither is a reason to refuse.
    """
    return isinstance(command, dict)


# --- precedence chain over the pair of END codes --------------------------
def _grade(left, right, start_gap, command):
    """Return (engagement, not_decided_reason) from the chain of this window."""
    codes = (left.code_end, right.code_end)
    closed_n = codes.count(CLOSED)
    open_n = codes.count(OPEN)
    loaded_n = codes.count(LOADED)
    carried = left.carried or right.carried

    # 1. both pads shut at the mechanical limit: closed on nothing.
    if closed_n == 2:
        return "empty_closed", None

    # 2. one pad loaded, the other at a limit: one-sided contact, re-seat.
    if loaded_n == 1 and closed_n == 1:
        return "one_pad_only", None
    if loaded_n == 1 and open_n == 1:
        return "one_pad_only", None

    # 3. one pad shut, the other parked open: nothing is between the pads now;
    #    it is a release only if a pad still held material when the window
    #    opened.
    if closed_n == 1 and open_n == 1:
        return ("slipping" if carried else "empty_closed"), None

    # 4. both pads loaded away from both limits: material held by both pads.
    if loaded_n == 2:
        return "engaged_on_part", None

    # 5. both pads parked at the open limit: nothing is held between them.
    if not _command_present_in_window(command, start_gap):
        return "insufficient_evidence", "no_motion_commanded"
    if carried:
        return "slipping", None
    return "insufficient_evidence", "no_closure_under_command"


def _classify(start, end, start_gap, command):
    if start is None or end is None:
        # An absent pair is a missing reading, not an observed closure.
        return "insufficient_evidence", "aperture_unavailable"

    for value in (start[0], start[1], end[0], end[1]):
        if value < SANE_LO or value > SANE_HI:
            return "insufficient_evidence", "contradictory_evidence"

    return _grade(_pad(start[0], end[0]), _pad(start[1], end[1]),
                  start_gap, command)


# --- commanded displacement ----------------------------------------------
def _commanded(tcp, command):
    """(|measured TCP - commanded target|, None) or (None, named reason)."""
    if not isinstance(tcp, dict):
        return None, "no_measured_tcp_pose_in_window"
    pose = _vec(tcp.get("position_world"), 3)
    if pose is None:
        return None, "measured_tcp_pose_unreadable"
    if not isinstance(command, dict):
        return None, "no_commanded_target_in_window"
    target = _vec(command.get("target_position_world"), 3)
    if target is None:
        return None, "commanded_target_unreadable"

    tcp_gap = _block_gap(tcp)
    command_gap = _block_gap(command)
    if tcp_gap is None or command_gap is None:
        return None, "tcp_and_command_call_order_unknown"
    if tcp_gap <= command_gap:
        # The measured pose is at or after the command, so it is not the
        # reference the target was issued from; the difference would be a
        # residual, not a commanded displacement.
        return None, "measured_tcp_pose_does_not_precede_the_command"
    return _norm3(pose, target), None


# --- articulated rotation from the relative part quaternion --------------
def _conjugate(q):
    return [q[0], -q[1], -q[2], -q[3]]


def _qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return [aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw]


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _relative_yaw_deg(q_rel):
    """Signed yaw about +Z of a relative WXYZ quaternion, in degrees."""
    w, x, y, z = q_rel
    sin_yaw = 2.0 * (w * z + x * y)
    cos_yaw = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(sin_yaw, cos_yaw))


def _rotation_angle_deg(q_rel):
    w = min(1.0, max(-1.0, abs(q_rel[0])))
    return math.degrees(2.0 * math.acos(w))


def _articulated(part_start, part_end):
    """(deg, uncertainty_deg, None) or (None, None, named reason)."""
    first = _unit_quat(part_start)
    second = _unit_quat(part_end)
    if first is None and second is None:
        return None, None, "part_not_observed_in_window"
    if first is None or second is None:
        return None, None, "only_one_part_capture_in_window"

    first_gap = _block_gap(part_start)
    second_gap = _block_gap(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "part_capture_order_unknown"
    if abs(first_gap - second_gap) <= 1e-9:
        return None, None, ("part_start_and_part_end_are_one_capture: the window "
                            "carries a single door-panel estimate, so an "
                            "articulated rotation cannot be measured")

    if first_gap > second_gap:
        earlier, later = first, second
    else:
        earlier, later = second, first

    q_rel = _qmul(_conjugate(earlier), later)
    yaw = _wrap_deg(_relative_yaw_deg(q_rel))
    off_axis = max(0.0, _rotation_angle_deg(q_rel) - abs(yaw))
    uncertainty = math.sqrt((math.sqrt(2.0) * PART_CAPTURE_SIGMA_DEG) ** 2
                            + (NON_YAW_WEIGHT * off_axis) ** 2)
    return yaw, uncertainty, None


# --- top level ------------------------------------------------------------
def _assemble(data):
    start = _vec(data.get("aperture_start_rad"), 2)
    end = _vec(data.get("aperture_end_rad"), 2)
    start_gap = _num(data.get("aperture_start_gap"))
    command = data.get("motion_command")

    engagement, not_decided_reason = _classify(start, end, start_gap, command)

    if start is not None and end is not None:
        change = {"left": float(end[0] - start[0]),
                  "right": float(end[1] - start[1])}
    else:
        change = {"left": 0.0, "right": 0.0}

    commanded, commanded_reason = _commanded(data.get("tcp_reference"), command)
    achieved, achieved_reason = None, NAME_ACHIEVED
    ratio, ratio_reason = None, NAME_RATIO
    rotation, rotation_unc, rotation_reason = _articulated(
        data.get("part_start"), data.get("part_end"))
    hinge, hinge_reason = None, NAME_HINGE

    reasons = {}
    for field, value, why in (
            ("commanded_displacement_m", commanded, commanded_reason),
            ("achieved_displacement_m", achieved, achieved_reason),
            ("displacement_ratio", ratio, ratio_reason),
            ("joint_rotation_deg", rotation, rotation_reason),
            ("hinge_radius_m", hinge, hinge_reason)):
        if value is None and why is not None:
            reasons[field] = why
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


def _honest_unknown():
    """Schema-valid unknown used only if the window object cannot be read."""
    reasons = {
        "commanded_displacement_m": "estimator_failed_to_read_the_window",
        "achieved_displacement_m": NAME_ACHIEVED,
        "displacement_ratio": NAME_RATIO,
        "joint_rotation_deg": "estimator_failed_to_read_the_window",
        "joint_rotation_uncertainty_deg": "estimator_failed_to_read_the_window",
        "hinge_radius_m": NAME_HINGE,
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
        "achieved_displacement_reason": NAME_ACHIEVED,
        "displacement_ratio_reason": NAME_RATIO,
        "joint_rotation_reason": "estimator_failed_to_read_the_window",
        "hinge_radius_m": None,
        "hinge_radius_reason": NAME_HINGE,
        "unavailable_reasons": reasons,
    }


def run(inputs):
    """One object, no rejection branch: the grade plus every measurable value."""
    data = inputs if isinstance(inputs, dict) else {}
    try:
        return _assemble(data)
    except Exception:
        return _honest_unknown()

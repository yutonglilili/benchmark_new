"""Graded pinch engagement and articulated motion from one short public window.

candidate_01 - explicit ordered rule table (state machine).

What the tool does
------------------
One public telemetry window of the brown bedside-table door, Lift2 arm 0.
Every pose is in the world frame; the two finger apertures are radians read
from the 20-D joint state indices 16 (left) and 17 (right), 0.0 rad is the
mechanical closed limit and about 0.0435 rad is fully open.  ``gap_public_calls``
counts public calls back from the window end (gap 0), so a SMALLER gap is a
LATER call and the window runs from ``aperture_start_gap`` through 0.

Decision contract implemented here (window attribution)
-------------------------------------------------------
A commanded solve_ik target is attributable to the window exactly when its
public-call gap lies inside the window, i.e. ``0 <= command_gap <=
aperture_start_gap``.  A command recorded with a gap EQUAL to the window-start
gap is issued at the window start and is therefore inside the window.  A window
with no attributable command is the only kind that can be refused for
attribution: the apertures alone cannot say which command produced them.

Engagement is then decided from the pair of end apertures only:

  slipping           a pad that was deflected off its open limit at the window
                     start is parked back at the open limit at the window end
                     (contact lost during the window; stop the drag)
  no_closure (ref.)  a command was recorded, but both end pads are still parked
                     at the open limit, so no pad ever closed
  empty_closed       both end pads at the mechanical closed limit
  one_pad_only       exactly one end pad held off both limits, the other shut
                     at the closed limit or parked at the open limit
  engaged_on_part    both end pads held off the closed limit and off the open
                     limit

A pad parked at the open limit is NO CONTACT on that pad; it is never reported
as an unusable aperture reading.

Measured quantities
-------------------
``aperture_change_rad`` is pure measurement (end - start per pad) and is never
thresholded and never null.  ``commanded_displacement_m`` uses the measured TCP
reference and the commanded target when the reference pose is not later than the
command (``tcp_gap >= command_gap``).  ``achieved_displacement_m`` needs two
ordered measured TCP samples (``tcp_end.gap < tcp_reference.gap``).
``displacement_ratio`` needs both.  ``joint_rotation_deg`` is the signed world
+Z yaw change of the segmented part between two ordered part estimates.
``hinge_radius_m`` follows the circular arc of the part centre about the hinge
axis and needs a measured rotation of at least one degree.

Every quantity the window cannot measure is null AND carries its own named
unavailability, and its uncertainty is null exactly when the value is null; a
measured value never carries a null uncertainty.  Nothing here depends on call
history, robot motion, simulator state or any hidden contact flag.
"""

import math

# --- declared public constants (engineering constants, not fitted tables) ---
CLOSED_LIMIT_RAD = 0.0015     # at or below this a pad sits at the closed limit
OPEN_LIMIT_RAD = 0.0405       # at or above this a pad is parked at the open limit
SANE_APERTURE_RAD = (-0.005, 0.050)
MIN_HINGE_ROTATION_DEG = 1.0

TCP_POSE_UNCERTAINTY_M = 0.005    # one measured TCP sample
TARGET_UNCERTAINTY_M = 0.010      # commanded Cartesian target
PART_ORIENTATION_UNCERTAINTY_DEG = 1.5
HINGE_UNCERTAINTY_MAX_M = 2.0
ROTATION_UNCERTAINTY_MAX_DEG = 30.0
RATIO_UNCERTAINTY_MAX = 1.0


# --- parsing -----------------------------------------------------------------
def _scalar(value):
    """Finite float or None; accepts python/numpy scalars from the transport."""
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    """Two finite floats, or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    first, second = _scalar(items[0]), _scalar(items[1])
    if first is None or second is None:
        return None
    return (first, second)


def _vec(block, key, size):
    """Finite float tuple of the requested size from a mapping, or None."""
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
        value = _scalar(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _gap(block):
    """Public-call gap of a block: nonnegative float, or None."""
    if not isinstance(block, dict):
        return None
    value = _scalar(block.get("gap_public_calls"))
    if value is None or value < 0.0:
        return None
    return value


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


# --- attribution -------------------------------------------------------------
def command_is_attributable(command, start_gap):
    """True when the commanded target lies inside [0, window-start gap].

    A command whose gap equals the window-start gap is exactly at the window
    start and is inside the window.  A larger gap is an earlier call that
    precedes the window, so it cannot be attributed to this aperture response.
    """
    if not isinstance(command, dict):
        return False
    cmd_gap = _gap(command)
    if cmd_gap is None:
        return False
    if start_gap is None:
        # The window extent is unknown: a recorded command is still attributed
        # rather than refusing a window the contract says must be decidable.
        return True
    return cmd_gap <= start_gap


# --- engagement --------------------------------------------------------------
def classify(start, end, start_gap, command):
    """Ordered rule table.  Returns (engagement, not_decided_reason)."""
    if start is None or end is None:
        # No usable joint reading: the aperture itself is the non-attributability.
        return "insufficient_evidence", "aperture_out_of_range"

    low, high = SANE_APERTURE_RAD
    for value in (start[0], start[1], end[0], end[1]):
        if value < low or value > high:
            return "insufficient_evidence", "aperture_out_of_range"

    if start_gap is not None and start_gap <= 0.0:
        # Start and end readings are the same public call: no interval.
        return "insufficient_evidence", "contradictory_evidence"

    if not command_is_attributable(command, start_gap):
        return "insufficient_evidence", "no_motion_commanded"

    # 1) Contact lost during the window: a pad that was deflected off the open
    #    limit has gone back to the open limit.
    for index in (0, 1):
        if start[index] < OPEN_LIMIT_RAD <= end[index]:
            return "slipping", None

    parked_left = end[0] >= OPEN_LIMIT_RAD
    parked_right = end[1] >= OPEN_LIMIT_RAD
    shut_left = end[0] <= CLOSED_LIMIT_RAD
    shut_right = end[1] <= CLOSED_LIMIT_RAD

    # 2) A command was recorded but no pad ever closed on anything.
    if parked_left and parked_right:
        return "insufficient_evidence", "no_closure_commanded"

    # 3) Both pads shut at the mechanical closed limit: closed on nothing.
    if shut_left and shut_right:
        return "empty_closed", None

    held_left = (not shut_left) and (not parked_left)
    held_right = (not shut_right) and (not parked_right)

    if held_left and held_right:
        # 4) Both pads held off both limits under the recorded command.
        return "engaged_on_part", None

    # 5) Exactly one pad carries material; the other pad carries none.
    return "one_pad_only", None


# --- measured quantities -----------------------------------------------------
def commanded_displacement(tcp_reference, command):
    """(|reference - target|, uncertainty, reason).  Reason None when measured."""
    if not isinstance(command, dict):
        return None, None, "no_motion_command"
    target = _vec(command, "target_position_world", 3)
    cmd_gap = _gap(command)
    if target is None or cmd_gap is None:
        return None, None, "no_motion_command"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_tcp_reference"
    pose = _vec(tcp_reference, "position_world", 3)
    tcp_gap = _gap(tcp_reference)
    if pose is None or tcp_gap is None:
        return None, None, "no_tcp_reference"
    if tcp_gap < cmd_gap:
        # The measured pose postdates the command: it cannot be its reference.
        return None, None, "reference_after_command"
    value = _distance(pose, target)
    uncertainty = math.sqrt(TCP_POSE_UNCERTAINTY_M ** 2 +
                            TARGET_UNCERTAINTY_M ** 2)
    return value, uncertainty, None


def achieved_displacement(tcp_reference, tcp_end):
    """(|end - reference|, uncertainty, reason).  Reason None when measured."""
    if not isinstance(tcp_end, dict):
        return None, None, "no_second_tcp_sample"
    end_pose = _vec(tcp_end, "position_world", 3)
    end_gap = _gap(tcp_end)
    if end_pose is None or end_gap is None:
        return None, None, "no_second_tcp_sample"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_tcp_reference"
    pose = _vec(tcp_reference, "position_world", 3)
    tcp_gap = _gap(tcp_reference)
    if pose is None or tcp_gap is None:
        return None, None, "no_tcp_reference"
    if not end_gap < tcp_gap:
        # The two samples are not ordered (same call or reversed): no travel.
        return None, None, "unordered_tcp_samples"
    value = _distance(end_pose, pose)
    uncertainty = math.sqrt(2.0) * TCP_POSE_UNCERTAINTY_M
    return value, uncertainty, None


def displacement_ratio(commanded, achieved):
    """achieved / commanded, with a propagated uncertainty and a named reason."""
    if commanded is None:
        return None, None, "commanded_unavailable"
    if achieved is None:
        return None, None, "achieved_unavailable"
    if not commanded > 0.0:
        return None, None, "commanded_zero"
    value = achieved / commanded
    # commanded > 0 here, so the propagation is well defined.
    rel_a = (math.sqrt(2.0) * TCP_POSE_UNCERTAINTY_M) / achieved if achieved > 0.0 else 0.0
    rel_c = math.sqrt(TCP_POSE_UNCERTAINTY_M ** 2 +
                      TARGET_UNCERTAINTY_M ** 2) / commanded
    uncertainty = value * math.sqrt(rel_a ** 2 + rel_c ** 2)
    # A measured zero travel still carries a small declared ratio uncertainty.
    return value, min(max(uncertainty, 0.01), RATIO_UNCERTAINTY_MAX), None


def _quat_wxyz(block):
    """Normalised WXYZ quaternion from a block, or None."""
    raw = _vec(block, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(value * value for value in raw))
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return tuple(value / norm for value in raw)


def _yaw_deg(quat_wxyz):
    """Signed yaw about world +Z of a WXYZ quaternion, in degrees."""
    w, x, y, z = quat_wxyz
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    """Wrap an angle in degrees into (-180, 180]."""
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _quat_angle_deg(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def joint_rotation(part_start, part_end):
    """(signed yaw change deg, uncertainty deg, reason)."""
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "part_not_observable"
    start_quat = _quat_wxyz(part_start)
    end_quat = _quat_wxyz(part_end)
    if start_quat is None or end_quat is None:
        return None, None, "part_not_observable"
    start_gap, end_gap = _gap(part_start), _gap(part_end)
    if start_gap is None or end_gap is None or not end_gap < start_gap:
        # Both estimates exist but the window cannot order them.
        return None, None, "part_not_ordered"
    delta = _wrap_deg(_yaw_deg(end_quat) - _yaw_deg(start_quat))
    if not math.isfinite(delta):
        return None, None, "part_not_ordered"
    # Two single-view OBB orientations, plus any non-yaw tilt of the estimate
    # that the yaw component does not explain.
    tilt = max(0.0, _quat_angle_deg(start_quat, end_quat) - abs(delta))
    base = math.sqrt(2.0) * PART_ORIENTATION_UNCERTAINTY_DEG
    uncertainty = math.sqrt(base * base + (0.25 * tilt) ** 2)
    return delta, min(uncertainty, ROTATION_UNCERTAINTY_MAX_DEG), None


def hinge_radius(part_start, part_end, rotation_deg, rotation_uncertainty_deg):
    """(|dc| / (2 sin(|rot|/2)), uncertainty m, reason)."""
    if rotation_deg is None:
        return None, None, "rotation_not_measured"
    if abs(rotation_deg) < MIN_HINGE_ROTATION_DEG:
        # Below one degree the arc is indistinguishable from translation.
        return None, None, "rotation_too_small"
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "rotation_not_measured"
    start_centre = _vec(part_start, "center_world", 3)
    end_centre = _vec(part_end, "center_world", 3)
    if start_centre is None or end_centre is None:
        return None, None, "rotation_not_measured"
    chord = _distance(end_centre, start_centre)
    angle = math.radians(abs(rotation_deg))
    half_sin = math.sin(0.5 * angle)
    if half_sin <= 1.0e-9:
        return None, None, "rotation_too_small"
    value = chord / (2.0 * half_sin)
    # Propagate the two-part chord error and the rotation error through
    # R = chord / (2 sin(theta/2)).
    sigma_chord = math.sqrt(2.0) * TCP_POSE_UNCERTAINTY_M
    sigma_angle = math.radians(max(0.0, rotation_uncertainty_deg or 0.0))
    d_chord = 1.0 / (2.0 * half_sin)
    d_angle = chord * math.cos(0.5 * angle) / (4.0 * half_sin * half_sin)
    uncertainty = math.sqrt((d_chord * sigma_chord) ** 2 +
                            (d_angle * sigma_angle) ** 2)
    if not math.isfinite(uncertainty):
        uncertainty = HINGE_UNCERTAINTY_MAX_M
    uncertainty = min(max(uncertainty, 0.0), HINGE_UNCERTAINTY_MAX_M)
    return value, uncertainty, None


def run(inputs):
    """One engagement decision plus every measurable quantity for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    start_gap = _scalar(data.get("aperture_start_gap"))

    if start is not None and end is not None:
        change = {"left": float(end[0] - start[0]),
                  "right": float(end[1] - start[1])}
    else:
        change = {"left": 0.0, "right": 0.0}

    engagement, reason = classify(start, end, start_gap,
                                  data.get("motion_command"))

    commanded, commanded_unc, commanded_reason = commanded_displacement(
        data.get("tcp_reference"), data.get("motion_command"))
    achieved, achieved_unc, achieved_reason = achieved_displacement(
        data.get("tcp_reference"), data.get("tcp_end"))
    ratio, ratio_unc, ratio_reason = displacement_ratio(commanded, achieved)

    rotation, rotation_unc, rotation_reason = joint_rotation(
        data.get("part_start"), data.get("part_end"))
    hinge, hinge_unc, hinge_reason = hinge_radius(
        data.get("part_start"), data.get("part_end"), rotation, rotation_unc)

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "displacement_ratio_uncertainty": ratio_unc,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "hinge_radius_m": hinge,
        "hinge_radius_uncertainty_m": hinge_unc,
        "unavailable_reasons": {
            "commanded_displacement": commanded_reason,
            "achieved_displacement": achieved_reason,
            "displacement_ratio": ratio_reason,
            "joint_rotation": rotation_reason,
            "hinge_radius": hinge_reason,
        },
    }

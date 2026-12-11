"""Graded pinch engagement and articulated motion for one short public window.

candidate_02 - per-pad limit-state vector with deflection decay.

Method
------
Instead of an ordered if/else chain, each pad is first reduced to a small
discrete state at the window start and at the window end:

    "shut"    aperture at the mechanical closed limit  (a <= 0.0015 rad)
    "parked"  aperture at the open limit               (a >= 0.0405 rad)
    "loaded"  aperture held strictly between the limits

The engagement is then read out of the (left, right) end-state vector, with a
release (deflection decay) rule applied first: a pad that was NOT parked at the
window start and is parked at the window end lost its contact during the
window, which is ``slipping`` regardless of what the other pad does.  The state
vector table is:

    parked, parked    -> no_closure_commanded  (a command ran, no pad ever shut)
    shut,   shut      -> empty_closed          (closed on nothing)
    loaded, loaded    -> engaged_on_part       (material between both pads)
    any other pair    -> one_pad_only          (exactly one pad carries material)

A pad parked at the open limit is a pad with NO MATERIAL, never an unusable
aperture reading, so a one-sided pinch is reported as ``one_pad_only`` and a
parked-at-both-ends window is ``no_closure_commanded`` rather than refused.

Window attribution is the contract ordering: the commanded solve_ik target is
attributable when its public-call gap lies in [0, aperture_start_gap] (smaller
gap = later call), so a command recorded exactly at the window start is inside
the window and must be decided.  Only a window with no attributable command is
refused, and then with ``no_motion_commanded``.

Measured quantities are reported with an uncertainty, and every quantity the
window cannot measure is null with its own named reason.  This candidate names
the reason of the first missing member in the order the contract states the
quantity (reference first for commanded travel, end sample first for achieved
travel, achieved side first for the ratio), and it declares a hinge radius only
when the measured rotation is at least one degree.

Pure deterministic function of the supplied window: no robot motion, no extra
public calls, no call history, no hidden contact or simulator state.
"""

import math

CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0405
APERTURE_RANGE_RAD = (-0.005, 0.050)
MIN_HINGE_ROTATION_DEG = 1.0

SIGMA_TCP_POSITION_M = 0.006
SIGMA_TARGET_POSITION_M = 0.012
SIGMA_PART_YAW_DEG = 1.6
HINGE_UNCERTAINTY_CEILING_M = 2.0
ROTATION_UNCERTAINTY_CEILING_DEG = 30.0
RATIO_UNCERTAINTY_CEILING = 1.0


# --- value parsing -----------------------------------------------------------
def _number(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _aperture_pair(value):
    if value is None:
        return None
    try:
        entries = list(value)
    except TypeError:
        return None
    if len(entries) != 2:
        return None
    left, right = _number(entries[0]), _number(entries[1])
    if left is None or right is None:
        return None
    return (left, right)


def _triple(block, key):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if raw is None:
        return None
    try:
        entries = list(raw)
    except TypeError:
        return None
    if len(entries) != 3:
        return None
    out = []
    for entry in entries:
        value = _number(entry)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _quad(block, key):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if raw is None:
        return None
    try:
        entries = list(raw)
    except TypeError:
        return None
    if len(entries) != 4:
        return None
    values = []
    for entry in entries:
        value = _number(entry)
        if value is None:
            return None
        values.append(value)
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return tuple(value / norm for value in values)


def _call_gap(block):
    if not isinstance(block, dict):
        return None
    gap = _number(block.get("gap_public_calls"))
    if gap is None or gap < 0.0:
        return None
    return gap


def _euclid(first, second):
    total = 0.0
    for a, b in zip(first, second):
        total += (a - b) * (a - b)
    return math.sqrt(total)


# --- pad limit states --------------------------------------------------------
def pad_state(aperture):
    """'shut', 'parked' or 'loaded' for one finger aperture in radians."""
    if aperture <= CLOSED_LIMIT_RAD:
        return "shut"
    if aperture >= OPEN_LIMIT_RAD:
        return "parked"
    return "loaded"


def _attributable(command, start_gap):
    if not isinstance(command, dict):
        return False
    gap = _call_gap(command)
    if gap is None:
        return False
    if start_gap is None:
        return True
    return gap <= start_gap


def grade_window(start, end, start_gap, command):
    """Engagement grade and named non-decided reason for one window."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_out_of_range"

    low, high = APERTURE_RANGE_RAD
    for value in (start[0], start[1], end[0], end[1]):
        if value < low or value > high:
            return "insufficient_evidence", "aperture_out_of_range"

    if start_gap is not None and start_gap <= 0.0:
        # Both readings are the same public call, so the window has no extent.
        return "insufficient_evidence", "contradictory_evidence"

    if not _attributable(command, start_gap):
        return "insufficient_evidence", "no_motion_commanded"

    start_state = (pad_state(start[0]), pad_state(start[1]))
    end_state = (pad_state(end[0]), pad_state(end[1]))

    # Release first: a pad that was not parked and is now parked lost contact.
    released = 0
    for index in (0, 1):
        if start_state[index] != "parked" and end_state[index] == "parked":
            released += 1
    if released > 0:
        return "slipping", None

    table = {
        ("parked", "parked"): ("insufficient_evidence", "no_closure_commanded"),
        ("shut", "shut"): ("empty_closed", None),
        ("loaded", "loaded"): ("engaged_on_part", None),
    }
    return table.get(end_state, ("one_pad_only", None))


# --- measured quantities -----------------------------------------------------
def measure_commanded(tcp_reference, command):
    """(value m, uncertainty m, reason)."""
    if not isinstance(command, dict):
        return None, None, "no_motion_command"
    if isinstance(tcp_reference, dict):
        reference = _triple(tcp_reference, "position_world")
        reference_gap = _call_gap(tcp_reference)
    else:
        reference, reference_gap = None, None
    if reference is None or reference_gap is None:
        return None, None, "no_tcp_reference"
    if not isinstance(command, dict):
        return None, None, "no_motion_command"
    target = _triple(command, "target_position_world")
    command_gap = _call_gap(command)
    if target is None or command_gap is None:
        return None, None, "no_motion_command"
    if reference_gap < command_gap:
        return None, None, "reference_after_command"
    value = _euclid(reference, target)
    uncertainty = math.sqrt(SIGMA_TCP_POSITION_M ** 2 +
                            SIGMA_TARGET_POSITION_M ** 2)
    return value, uncertainty, None


def measure_achieved(tcp_reference, tcp_end):
    """(value m, uncertainty m, reason)."""
    end_pose = _triple(tcp_end, "position_world") if isinstance(tcp_end, dict) else None
    end_gap = _call_gap(tcp_end)
    if end_pose is None or end_gap is None:
        return None, None, "no_second_tcp_sample"
    reference = _triple(tcp_reference, "position_world") if isinstance(tcp_reference, dict) else None
    reference_gap = _call_gap(tcp_reference)
    if reference is None or reference_gap is None:
        return None, None, "no_tcp_reference"
    if end_gap >= reference_gap:
        return None, None, "unordered_tcp_samples"
    value = _euclid(end_pose, reference)
    return value, math.sqrt(2.0) * SIGMA_TCP_POSITION_M, None


def measure_ratio(commanded, achieved):
    """(dimensionless value, uncertainty, reason)."""
    if achieved is None:
        # The numerator of the ratio is the member that is missing first here.
        return None, None, "achieved_unavailable"
    if commanded is None:
        return None, None, "commanded_unavailable"
    if commanded <= 0.0:
        return None, None, "commanded_zero"
    value = achieved / commanded
    relative = 0.0
    relative += (math.sqrt(2.0) * SIGMA_TCP_POSITION_M / achieved) ** 2 if achieved > 0.0 else 0.0
    relative += (math.sqrt(SIGMA_TCP_POSITION_M ** 2 +
                           SIGMA_TARGET_POSITION_M ** 2) / commanded) ** 2
    uncertainty = max(value * math.sqrt(relative), 0.01)
    return value, min(uncertainty, RATIO_UNCERTAINTY_CEILING), None


def _yaw_radians(quat_wxyz):
    w, x, y, z = quat_wxyz
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def _signed_degrees(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def _orientation_gap_deg(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def measure_rotation(part_start, part_end):
    """(signed world +Z rotation deg, uncertainty deg, reason)."""
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "part_not_observable"
    start_quat = _quad(part_start, "quaternion_wxyz")
    end_quat = _quad(part_end, "quaternion_wxyz")
    if start_quat is None or end_quat is None:
        return None, None, "part_not_observable"
    start_gap, end_gap = _call_gap(part_start), _call_gap(part_end)
    if start_gap is None or end_gap is None or not end_gap < start_gap:
        return None, None, "part_not_ordered"
    delta = _signed_degrees(math.degrees(_yaw_radians(end_quat) - _yaw_radians(start_quat)))
    if not math.isfinite(delta):
        return None, None, "part_not_ordered"
    tilt = max(0.0, _orientation_gap_deg(start_quat, end_quat) - abs(delta))
    uncertainty = SIGMA_PART_YAW_DEG * math.sqrt(2.0) + tilt / 3.0
    return delta, min(uncertainty, ROTATION_UNCERTAINTY_CEILING_DEG), None


def measure_hinge(part_start, part_end, rotation_deg, rotation_unc_deg):
    """(radius m, uncertainty m, reason)."""
    if rotation_deg is None:
        return None, None, "rotation_not_measured"
    if abs(rotation_deg) < MIN_HINGE_ROTATION_DEG:
        return None, None, "rotation_too_small"
    start_centre = _triple(part_start, "center_world") if isinstance(part_start, dict) else None
    end_centre = _triple(part_end, "center_world") if isinstance(part_end, dict) else None
    if start_centre is None or end_centre is None:
        return None, None, "rotation_not_measured"
    chord = _euclid(end_centre, start_centre)
    angle = math.radians(abs(rotation_deg))
    half_sin = math.sin(0.5 * angle)
    if half_sin <= 1.0e-9:
        return None, None, "rotation_too_small"
    value = chord / (2.0 * half_sin)
    sigma_chord = math.sqrt(2.0) * SIGMA_TCP_POSITION_M
    sigma_angle = math.radians(max(0.0, rotation_unc_deg or 0.0))
    sensitivity_chord = 1.0 / (2.0 * half_sin)
    sensitivity_angle = chord * math.cos(0.5 * angle) / (4.0 * half_sin * half_sin)
    uncertainty = math.sqrt((sensitivity_chord * sigma_chord) ** 2 +
                            (sensitivity_angle * sigma_angle) ** 2)
    if not math.isfinite(uncertainty):
        uncertainty = HINGE_UNCERTAINTY_CEILING_M
    return value, min(max(uncertainty, 0.0), HINGE_UNCERTAINTY_CEILING_M), None


def run(inputs):
    """Estimate the graded engagement and the measured window quantities."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _aperture_pair(data.get("aperture_start_rad"))
    end = _aperture_pair(data.get("aperture_end_rad"))
    start_gap = _number(data.get("aperture_start_gap"))

    if start is None or end is None:
        aperture_change = {"left": 0.0, "right": 0.0}
    else:
        aperture_change = {"left": float(end[0] - start[0]),
                           "right": float(end[1] - start[1])}

    engagement, reason = grade_window(start, end, start_gap,
                                      data.get("motion_command"))

    commanded, commanded_unc, commanded_reason = measure_commanded(
        data.get("tcp_reference"), data.get("motion_command"))
    achieved, achieved_unc, achieved_reason = measure_achieved(
        data.get("tcp_reference"), data.get("tcp_end"))
    ratio, ratio_unc, ratio_reason = measure_ratio(commanded, achieved)

    rotation, rotation_unc, rotation_reason = measure_rotation(
        data.get("part_start"), data.get("part_end"))
    hinge, hinge_unc, hinge_reason = measure_hinge(
        data.get("part_start"), data.get("part_end"), rotation, rotation_unc)

    return {
        "engagement": engagement,
        "not_decided_reason": reason,
        "aperture_change_rad": aperture_change,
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

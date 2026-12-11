"""Graded pinch engagement and articulated-motion estimator, candidate_03.

Method: a normalised deflection estimator with limit bands and a release test.

Each finger reading is expressed on the public joint interval
``[closed limit, open limit]`` and placed in one of three bands: the closed
band (the pad reached the mechanical closed limit, so nothing is between it and
the opposite pad), the open band (the pad never left the fully open limit, so
it touched nothing) or the deflection band (a part is holding that pad away
from both limits).  The deflection of the window end is what the grade is built
from, weighted as follows:

    n_held = number of pads in the deflection band at window end
    n_open = number of pads parked at the open limit at window end

    n_held = 2                     -> engaged_on_part
    n_held = 1                     -> one_pad_only  (the other pad is on a limit,
                                      so that pad carries no contact)
    n_held = 0, n_open = 2         -> no closure at all: slipping when the start
                                      pair still showed a deflection (the contact
                                      came free), otherwise a refusal with the
                                      named reason no_closure_response
    n_held = 0, n_open < 2         -> empty_closed (closed on nothing)

The estimator refuses only windows that carry no attributable evidence: a
missing or undecodable finger reading, a reading outside the joint range, a
window without a commanded motion (no command at all, or a command whose
public-call gap is larger than the start gap, i.e. issued before the window),
and the no-closure case above.  A command whose gap equals
``aperture_start_gap`` was issued at the window start and is inside the window,
so it is attributed exactly like a command strictly inside it.

All reported quantities are finite measured values with an uncertainty, or
null with exactly one named unavailability reason.
"""

import math

# public mechanical limits and window constants
CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0435
BAND_TOL_RAD = 0.0005
JOINT_LOW_RAD = -1.0e-6
JOINT_HIGH_RAD = 0.0500

POSITION_NOISE_M = 0.002
TRAVEL_NOISE_M = 0.003
PANEL_NOISE_DEG = 1.0

CLOSED_BAND = "closed_band"
OPEN_BAND = "open_band"
DEFLECTION_BAND = "deflection_band"


# --- decoding --------------------------------------------------------------
def scalar(value):
    """Finite float or None."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def pair_of(value):
    """Two finite floats or None."""
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left = scalar(items[0])
    right = scalar(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def mapping(value):
    return value if isinstance(value, dict) else None


def gap(value):
    block = mapping(value)
    if block is None:
        return None
    return scalar(block.get("gap_public_calls"))


def vector(value, key, size):
    block = mapping(value)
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
    numbers = []
    for item in items:
        number = scalar(item)
        if number is None:
            return None
        numbers.append(number)
    return tuple(numbers)


def quaternion_wxyz(value):
    raw = vector(value, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(component * component for component in raw))
    if norm <= 0.0:
        return None
    return tuple(component / norm for component in raw)


def norm_of_difference(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def heading_deg(quaternion):
    w, x, y, z = quaternion
    sine = 2.0 * (w * z + x * y)
    cosine = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(sine, cosine))


def fold_degrees(angle):
    folded = math.fmod(angle + 180.0, 360.0)
    if folded < 0.0:
        folded += 360.0
    return folded - 180.0


# --- deflection model ------------------------------------------------------
def band_of(reading):
    """Place one finger reading on the public joint interval."""
    if reading <= CLOSED_LIMIT_RAD + BAND_TOL_RAD:
        return CLOSED_BAND
    if reading >= OPEN_LIMIT_RAD - BAND_TOL_RAD:
        return OPEN_BAND
    return DEFLECTION_BAND


def usable(reading_pair):
    if reading_pair is None:
        return False
    return all(JOINT_LOW_RAD <= value <= JOINT_HIGH_RAD for value in reading_pair)


def engagement_estimate(start, end, start_gap, command):
    """Return (grade, not_decided_reason) from the deflection estimate."""
    if start is None or end is None:
        return "insufficient_evidence", "aperture_unavailable"
    if not usable(start) or not usable(end):
        return "insufficient_evidence", "contradictory_evidence"

    command_gap = gap(command)
    if command_gap is None:
        return "insufficient_evidence", "no_motion_commanded"
    if start_gap is not None and command_gap > start_gap:
        # the command was issued before the window opened: no motion inside it
        return "insufficient_evidence", "no_motion_commanded"

    end_bands = (band_of(end[0]), band_of(end[1]))
    start_bands = (band_of(start[0]), band_of(start[1]))
    held = sum(1 for band in end_bands if band == DEFLECTION_BAND)
    parked_open = sum(1 for band in end_bands if band == OPEN_BAND)

    if held == 2:
        return "engaged_on_part", None
    if held == 1:
        return "one_pad_only", None
    if parked_open == 2:
        released = any(band == DEFLECTION_BAND for band in start_bands)
        if released:
            return "slipping", None
        return "insufficient_evidence", "no_closure_response"
    return "empty_closed", None


# --- quantity helpers ------------------------------------------------------
def aperture_change(start, end):
    if start is None or end is None:
        return None, None, "missing_reading"
    if not usable(start) or not usable(end):
        return None, None, "out_of_range"
    return ({"left": float(end[0] - start[0]),
             "right": float(end[1] - start[1])}, None, None)


def commanded_travel(tcp_reference, command):
    reference_point = vector(tcp_reference, "position_world", 3)
    target_point = vector(command, "target_position_world", 3)
    if reference_point is None or target_point is None:
        return None, None, "missing_reading"
    if gap(tcp_reference) is None or gap(command) is None:
        return None, None, "unordered_samples"
    return (norm_of_difference(reference_point, target_point),
            POSITION_NOISE_M, None)


def achieved_travel(tcp_reference, tcp_end):
    if tcp_end is None:
        return None, None, "missing_reading"
    first = vector(tcp_reference, "position_world", 3)
    second = vector(tcp_end, "position_world", 3)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = gap(tcp_reference)
    second_gap = gap(tcp_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap:
        # same public call, or the two poses cannot be ordered into an interval
        return None, None, "unordered_samples"
    return norm_of_difference(first, second), TRAVEL_NOISE_M, None


def travel_ratio(achieved, achieved_unc, commanded, commanded_unc):
    if achieved is None or commanded is None:
        return None, None, "missing_reading"
    if commanded <= 0.0:
        return None, None, "divided_by_zero"
    ratio = achieved / commanded
    if achieved > 0.0 and achieved_unc is not None and commanded_unc:
        spread = math.hypot(achieved_unc / achieved, commanded_unc / commanded)
        return ratio, abs(ratio) * spread, None
    return ratio, abs(achieved_unc or 0.0) / commanded, None


def panel_rotation(part_start, part_end):
    if part_start is None or part_end is None:
        return None, None, "missing_reading"
    first = quaternion_wxyz(part_start)
    second = quaternion_wxyz(part_end)
    if first is None or second is None:
        return None, None, "missing_reading"
    first_gap = gap(part_start)
    second_gap = gap(part_end)
    if first_gap is None or second_gap is None:
        return None, None, "unordered_samples"
    if second_gap >= first_gap:
        return None, None, "unordered_samples"
    turn = fold_degrees(heading_deg(second) - heading_deg(first))
    return turn, PANEL_NOISE_DEG, None


def hinge_radius(part_start, part_end):
    if part_start is None or part_end is None:
        return None, "missing_reading"
    return None, "not_measured"


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Grade one public pinch window and name every unmeasurable quantity."""
    data = inputs if isinstance(inputs, dict) else {}

    start = pair_of(data.get("aperture_start_rad"))
    end = pair_of(data.get("aperture_end_rad"))
    start_gap = scalar(data.get("aperture_start_gap"))
    command = mapping(data.get("motion_command"))
    tcp_reference = mapping(data.get("tcp_reference"))
    tcp_end = mapping(data.get("tcp_end"))
    part_start = mapping(data.get("part_start"))
    part_end = mapping(data.get("part_end"))

    grade, reason = engagement_estimate(start, end, start_gap, command)

    output = {
        "engagement": grade,
        "not_decided_reason": reason,
    }

    change, _change_unc, change_reason = aperture_change(start, end)
    output["aperture_change_rad"] = change
    output["aperture_change_unavailable_reason"] = change_reason

    commanded, commanded_unc, commanded_reason = commanded_travel(tcp_reference, command)
    output["commanded_displacement_m"] = commanded
    output["commanded_displacement_uncertainty_m"] = commanded_unc
    output["commanded_displacement_unavailable_reason"] = commanded_reason

    achieved, achieved_unc, achieved_reason = achieved_travel(tcp_reference, tcp_end)
    output["achieved_displacement_m"] = achieved
    output["achieved_displacement_uncertainty_m"] = achieved_unc
    output["achieved_displacement_unavailable_reason"] = achieved_reason

    ratio, ratio_unc, ratio_reason = travel_ratio(achieved, achieved_unc,
                                                  commanded, commanded_unc)
    output["displacement_ratio"] = ratio
    output["displacement_ratio_uncertainty"] = ratio_unc
    output["displacement_ratio_unavailable_reason"] = ratio_reason

    rotation, rotation_unc, rotation_reason = panel_rotation(part_start, part_end)
    output["joint_rotation_deg"] = rotation
    output["joint_rotation_uncertainty_deg"] = rotation_unc
    output["joint_rotation_unavailable_reason"] = rotation_reason

    radius, radius_reason = hinge_radius(part_start, part_end)
    output["hinge_radius_m"] = radius
    output["hinge_radius_unavailable_reason"] = radius_reason

    return output

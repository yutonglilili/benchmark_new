"""Graded pinch engagement and measured window quantities for one public window.

candidate_03 - bitmask lookup table.  Each pad is reduced to a two-bit end-state
code (closed limit / deflected / parked open) plus a one-bit release flag, and
the engagement grade is read from a small table keyed by the combined pad masks.
This keeps the decision rule explicit and inspectable while making the two
non-negotiable decodings structural: a pad parked at the open limit counts as
no contact, and a pad that was deflected at the window start and is back at the
open limit at the window end counts as released contact.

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
(anchor call, gap 0), so a smaller gap is a later call; a command recorded at
the window start lies inside the window and is decided from the aperture
response, never refused.

Deterministic: no history, no randomness, no time, no hidden state.
"""

import math

OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_MIN_RAD = -1.0e-6
APERTURE_MAX_RAD = 0.05
TCP_POSITION_BOUND_M = 0.002      # conservative bound per measured TCP position
PART_YAW_BOUND_DEG = 1.5          # single-view OBB yaw bound

# per-pad end-state code
CODE_CLOSED = 0
CODE_DEFLECTED = 1
CODE_PARKED = 2

# number of pads still deflected at the window end -> grade
GRADE_BY_DEFLECTED = {2: "engaged_on_part", 1: "one_pad_only", 0: "empty_closed"}

BASIS_BY_GRADE = {
    "engaged_on_part": "bilateral_contact: both pads end between the closed "
                       "limit and the open limit, so both carry part material",
    "one_pad_only": "unilateral_contact: exactly one pad ends deflected while "
                    "the other ends at the closed or at the open limit; the "
                    "open-limit pad is decoded as no contact on that pad",
    "empty_closed": "no_contact: no pad ends deflected, so neither pad carries "
                    "the part on this window",
    "slipping": "lost_contact: a pad that was deflected at the window start is "
                "back at the open limit at the window end, so it was released "
                "during the window",
}


# --- parsing ---------------------------------------------------------------
def _float_or_none(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _floats(value, size):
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
        number = _float_or_none(item)
        if number is None:
            return None
        out.append(number)
    return out


def _gap(block):
    return _float_or_none(block.get("gap_public_calls")) if isinstance(block, dict) else None


def _field_vec(block, key, size):
    if not isinstance(block, dict):
        return None
    return _floats(block.get(key), size)


def _normalised_wxyz(block):
    if not isinstance(block, dict):
        return None
    values = _floats(block.get("quaternion_wxyz"), 4)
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


def _tilt_deg(a, b):
    dot = abs(sum(p * q for p, q in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return math.degrees(2.0 * math.acos(dot))


def _signed_deg(angle):
    return (angle + 180.0) % 360.0 - 180.0


def _separation(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


# --- decision --------------------------------------------------------------
def _code(aperture):
    if aperture >= OPEN_LIMIT_RAD:
        return CODE_PARKED
    if aperture <= CLOSED_LIMIT_RAD:
        return CODE_CLOSED
    return CODE_DEFLECTED


def _grade(start, end):
    """(engagement, decision_basis) from the two public aperture pairs."""
    start_codes = [_code(start[0]), _code(start[1])]
    end_codes = [_code(end[0]), _code(end[1])]

    # release bit per pad: loaded at the window start, parked open at the end
    released = [start_codes[i] == CODE_DEFLECTED and end_codes[i] == CODE_PARKED
                for i in (0, 1)]
    if released[0] or released[1]:
        index = 0 if released[0] else 1
        side = "left" if index == 0 else "right"
        basis = (BASIS_BY_GRADE["slipping"]
                 + "; %s pad %.4f -> %.4f rad" % (side, start[index], end[index]))
        return "slipping", basis

    deflected = sum(1 for code in end_codes if code == CODE_DEFLECTED)
    grade = GRADE_BY_DEFLECTED[deflected]
    basis = (BASIS_BY_GRADE[grade]
             + "; end apertures left %.4f rad (code %d), right %.4f rad (code %d)"
             % (end[0], end_codes[0], end[1], end_codes[1]))
    return grade, basis


# --- quantities ------------------------------------------------------------
def _commanded(tcp_reference, motion_command):
    """(value, uncertainty, named reason); the offset is measured if both poses exist."""
    if not isinstance(motion_command, dict):
        return None, None, "motion_command_absent_in_window"
    target = _field_vec(motion_command, "target_position_world", 3)
    if target is None:
        return None, None, "motion_command_target_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose = _field_vec(tcp_reference, "position_world", 3)
    if pose is None:
        return None, None, "measured_tcp_reference_unavailable"
    # |commanded target - measured reference TCP| is measurable whenever both
    # positions are present; the gap ordering does not make it unmeasurable.
    return _separation(pose, target), math.sqrt(2.0) * TCP_POSITION_BOUND_M, None


def _achieved(tcp_reference, tcp_end):
    if not isinstance(tcp_end, dict):
        return None, None, "no_second_ordered_tcp_sample_in_window"
    pose_end = _field_vec(tcp_end, "position_world", 3)
    if pose_end is None:
        return None, None, "measured_tcp_end_unavailable"
    if not isinstance(tcp_reference, dict):
        return None, None, "no_measured_tcp_reference"
    pose_ref = _field_vec(tcp_reference, "position_world", 3)
    if pose_ref is None:
        return None, None, "measured_tcp_reference_unavailable"
    gap_end = _gap(tcp_end)
    gap_ref = _gap(tcp_reference)
    if gap_end is None or gap_ref is None or not gap_end < gap_ref:
        return None, None, "tcp_samples_not_time_ordered"
    return _separation(pose_ref, pose_end), math.sqrt(2.0) * TCP_POSITION_BOUND_M, None


def _rotation(part_start, part_end):
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None, None, "needs_two_ordered_part_estimates"
    quat_start = _normalised_wxyz(part_start)
    quat_end = _normalised_wxyz(part_end)
    if quat_start is None or quat_end is None:
        return None, None, "part_orientation_unavailable"
    gap_start = _gap(part_start)
    gap_end = _gap(part_end)
    if gap_start is None or gap_end is None or not gap_end < gap_start:
        return None, None, "part_estimates_not_time_ordered"
    delta = _signed_deg(_yaw_deg(quat_end) - _yaw_deg(quat_start))
    tilt = max(0.0, _tilt_deg(quat_start, quat_end) - abs(delta))
    return delta, math.sqrt(2.0) * PART_YAW_BOUND_DEG + 0.5 * tilt, None


def run(inputs):
    """Decide one short public pinch window; never move the robot."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _floats(data.get("aperture_start_rad"), 2)
    end = _floats(data.get("aperture_end_rad"), 2)
    start_gap = _float_or_none(data.get("aperture_start_gap"))

    if start is None or end is None:
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if any(v < APERTURE_MIN_RAD or v > APERTURE_MAX_RAD for v in start + end):
        return {"status": "rejected", "reason": "aperture_reading_out_of_range"}
    if start_gap is not None and start_gap <= 0.0:
        return {"status": "rejected", "reason": "no_aperture_interval"}

    grade, basis = _grade(start, end)

    tcp_reference = data.get("tcp_reference")
    commanded, commanded_unc, commanded_reason = _commanded(tcp_reference,
                                                            data.get("motion_command"))
    achieved, achieved_unc, achieved_reason = _achieved(tcp_reference,
                                                        data.get("tcp_end"))
    rotation, rotation_unc, rotation_reason = _rotation(data.get("part_start"),
                                                        data.get("part_end"))

    ratio = None
    ratio_reason = None
    if achieved is None:
        ratio_reason = "achieved_displacement_unmeasured"
    elif commanded is None:
        ratio_reason = "commanded_displacement_unmeasured"
    elif not commanded > 0.0:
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
        "aperture_change_rad": {"left": end[0] - start[0],
                                "right": end[1] - start[1]},
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "achieved_displacement_uncertainty_m": achieved_unc,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "joint_rotation_uncertainty_deg": rotation_unc,
        "unavailable": unavailable,
    }

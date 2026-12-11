"""Graded pinch / articulated-motion estimator for one short public window.

candidate_03 - priority-ordered rule list over the pair of end apertures plus
an articulation-aware rotation term that is only reported when the window
really carries an ordered pair of part estimates.

Contract read implemented here (metres, radians, world frame):

  input  : arm, aperture_start_rad[2], aperture_end_rad[2],
           aperture_start_gap, tcp_reference, motion_command, part_start,
           part_end.
  output : engagement, aperture_change_rad[2], commanded_displacement_m,
           commanded_displacement_uncertainty_m, achieved_displacement_m,
           displacement_ratio, joint_rotation_deg, hinge_radius_m,
           unavailable{...}; or a rejection with rejection_reason + detail.

Method: the two end apertures are reduced to the published pad states
(>= 0.0435 rad parked at the open limit and therefore in contact with
nothing; <= 0.0015 rad on the pad's own hard stop; anything between is a
deflection produced by something between the pads).  A priority-ordered rule
list decides the grade from that pair alone - never from where the command
landed inside the window - so a command recorded at the window start is
decided exactly like one recorded strictly inside.  A pad parked at the open
limit is an observation ("no contact on this pad"), not an unusable reading.

Articulation: the articulated rotation is reported only when part_start and
part_end are both present and ordered by their public-call gaps (a strictly
earlier call has the larger gap).  Then the world +Z yaw change of the two
panel quaternions is reported in degrees, right-hand positive about world +Z.
Otherwise, and for achieved travel, the displacement ratio and the hinge
lever arm, the quantity is null and named in ``unavailable`` so that a null
can never be read as a measured zero.
"""

import math

# --- published mechanical / window constants -------------------------------
OPEN_LIMIT_RAD = 0.0435
CLOSED_LIMIT_RAD = 0.0015
APERTURE_MIN_RAD = -1.0e-4
APERTURE_MAX_RAD = 0.0500

POSE_SIGMA_M = 5.0e-4          # per-axis endpoint position error
PART_YAW_SIGMA_DEG = 1.5       # a single segmented OBB yaw estimate

NAMED_ABSENCE = {
    "achieved_displacement_m":
        "no_post_window_tcp_sample: travel cannot be measured from one pose",
    "displacement_ratio":
        "no_achieved_displacement: the ratio needs a measured travel",
    "joint_rotation_deg":
        "no_ordered_part_pair: part_start and part_end are not both present "
        "and ordered by their public-call gaps",
    "hinge_radius_m":
        "not_identifiable: no hinge axis plus handle arc in one short window",
    "commanded_displacement_m":
        "no_measured_reference_pose: the window carries no TCP position",
}


# --- parsing ---------------------------------------------------------------
def _num(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pads(value):
    if value is None or isinstance(value, (str, bytes)):
        return None
    if isinstance(value, dict):
        readings = [_num(value.get("left")), _num(value.get("right"))]
    else:
        try:
            items = list(value)
        except TypeError:
            return None
        if len(items) != 2:
            return None
        readings = [_num(items[0]), _num(items[1])]
    if any(reading is None for reading in readings):
        return None
    return readings


def _vec(block, key, size):
    if not isinstance(block, dict):
        return None
    raw = block.get(key)
    if raw is None or isinstance(raw, (str, bytes)):
        return None
    try:
        items = list(raw)
    except TypeError:
        return None
    if len(items) != size:
        return None
    values = [_num(item) for item in items]
    if any(item is None for item in values):
        return None
    return values


def _gap(block):
    if not isinstance(block, dict):
        return None
    return _num(block.get("gap_public_calls"))


# --- pad states ------------------------------------------------------------
def pad_state(reading):
    if reading >= OPEN_LIMIT_RAD:
        return "parked_open"
    if reading <= CLOSED_LIMIT_RAD:
        return "hard_stop"
    return "deflected"


def _is_deflected(reading):
    return CLOSED_LIMIT_RAD < reading < OPEN_LIMIT_RAD


# --- articulation ----------------------------------------------------------
def _quat_wxyz(block):
    values = _vec(block, "quaternion_wxyz", 4)
    if values is None:
        return None
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 0.0:
        return None
    return [value / norm for value in values]


def yaw_deg(quat_wxyz):
    """Signed yaw about world +Z of a wxyz quaternion, in degrees."""
    w, x, y, z = quat_wxyz
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


def articulated_rotation(part_start, part_end):
    """(rotation_deg, None) when the window orders two part estimates."""
    if not isinstance(part_start, dict) or not isinstance(part_end, dict):
        return None
    start_gap, end_gap = _gap(part_start), _gap(part_end)
    start_q, end_q = _quat_wxyz(part_start), _quat_wxyz(part_end)
    if None in (start_gap, end_gap) or start_q is None or end_q is None:
        return None
    # A strictly earlier public call carries the larger gap: part_start must
    # precede part_end, otherwise the pair carries no signed rotation.
    if not start_gap > end_gap:
        return None
    delta = wrap_deg(yaw_deg(end_q) - yaw_deg(start_q))
    return None if not math.isfinite(delta) else float(delta)


# --- engagement ------------------------------------------------------------
def decide(start, end):
    """Priority-ordered rule list over the pair of end apertures."""
    loaded = [_is_deflected(reading) for reading in end]
    released = any(_is_deflected(reading) for reading in start)
    end_states = [pad_state(reading) for reading in end]

    rules = [
        ("two pads deflected", loaded[0] and loaded[1], "engaged_on_part"),
        ("one pad deflected", loaded[0] or loaded[1], "one_pad_only"),
        ("both pads on their hard stop",
         end_states[0] == "hard_stop" and end_states[1] == "hard_stop",
         "empty_closed"),
        ("both pads parked with a released start deflection",
         end_states[0] == "parked_open" and end_states[1] == "parked_open"
         and released, "slipping"),
        ("both pads parked under a command, no start deflection",
         end_states[0] == "parked_open" and end_states[1] == "parked_open",
         "no_pad_closure"),
        ("mixed park/stop pair with a released start deflection",
         released, "slipping"),
        ("mixed park/stop pair with nothing released", True, "empty_closed"),
    ]
    for _name, condition, outcome in rules:
        if not condition:
            continue
        if outcome == "no_pad_closure":
            return None, ("no_pad_closure",
                          "under the recorded command both pads are still "
                          "parked at the open limit and neither was deflected "
                          "at the window start")
        return outcome, None
    return "empty_closed", None


def run(inputs):
    """Estimate graded engagement and measured part motion for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    command = data.get("motion_command")
    command = command if isinstance(command, dict) else None
    target = _vec(command, "target_position_world", 3) if command else None
    if target is None:
        return {"rejection_reason": "no_commanded_motion",
                "detail": "the window carries no attributable command target, "
                          "so its aperture response cannot be attributed"}

    start = _pads(data.get("aperture_start_rad"))
    end = _pads(data.get("aperture_end_rad"))
    if start is None or end is None:
        return {"rejection_reason": "aperture_out_of_range",
                "detail": "two finite pad readings are required at both ends "
                          "of the window"}
    for reading in start + end:
        if reading < APERTURE_MIN_RAD or reading > APERTURE_MAX_RAD:
            return {"rejection_reason": "aperture_out_of_range",
                    "detail": "pad reading %.6g rad is outside [%.4g, %.4g]"
                              % (reading, APERTURE_MIN_RAD, APERTURE_MAX_RAD)}

    grade, refusal = decide(start, end)
    if refusal is not None:
        return {"rejection_reason": refusal[0], "detail": refusal[1]}

    unavailable = {}

    reference = _vec(data.get("tcp_reference"), "position_world", 3)
    if reference is None:
        commanded = None
        uncertainty = None
        unavailable["commanded_displacement_m"] = NAMED_ABSENCE["commanded_displacement_m"]
    else:
        commanded = math.sqrt(sum((reference[i] - target[i]) ** 2
                                  for i in range(3)))
        uncertainty = math.sqrt(2.0) * POSE_SIGMA_M

    rotation = articulated_rotation(data.get("part_start"), data.get("part_end"))
    if rotation is None:
        unavailable["joint_rotation_deg"] = NAMED_ABSENCE["joint_rotation_deg"]

    # Not measurable from one short window, by contract.
    unavailable["achieved_displacement_m"] = NAMED_ABSENCE["achieved_displacement_m"]
    unavailable["displacement_ratio"] = NAMED_ABSENCE["displacement_ratio"]
    unavailable["hinge_radius_m"] = NAMED_ABSENCE["hinge_radius_m"]

    return {
        "engagement": grade,
        "aperture_change_rad": [float(end[0] - start[0]),
                                float(end[1] - start[1])],
        "commanded_displacement_m": (None if commanded is None
                                     else float(commanded)),
        "commanded_displacement_uncertainty_m": (None if uncertainty is None
                                                 else float(uncertainty)),
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": rotation,
        "hinge_radius_m": None,
        "unavailable": unavailable,
    }

"""Graded pinch engagement + availability estimator for one short public window.

candidate_03 -- complete 18-cell regime lookup table with provenance-tracked
quantity records.

Frozen contract (metres, radians, world frame; gaps are public calls of the same
episode and a SMALLER gap is a LATER call):

  in  : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
        aperture_end_gap, tcp_reference, motion_command, part_start, part_end
  out : normal     -> engagement, aperture_change_rad, commanded_displacement_m,
                      commanded_displacement_uncertainty_m,
                      achieved_displacement_m, displacement_ratio,
                      joint_rotation_deg, unavailable, hinge_radius_m
        rejection  -> rejection_reason, detail

Decision method
---------------
No cascade and no scoring: both pads of the reported gripper are quantised into
the three regimes published by the interface - open park (reading at or above
0.0435 rad), hard stop (reading at or below 0.0015 rad) and deflection
(strictly between) - and the triple (left regime, right regime, was any pad
deflected at the window start) is looked up in an explicit, fully enumerated
18-cell table.  The table is the whole decision: it can be read, reviewed and
diffed, and every cell states which physical situation it encodes.  A pad
parked at the open limit is "no contact on this pad", never an unusable
reading.  A command whose public-call gap equals the start reading, or which
precedes the window, is inside the window: attribution comes from the input
binding, never from gap ordering, so only a missing command refuses.

Every output quantity is carried as an explicit record that is either
``measured(value)`` or ``missing(reason)``; the projection step writes the
value or the null plus its entry in ``unavailable``, so a reported number can
never be confused with an absent measurement.  The uncertainty of the commanded
displacement is a two-term budget (fixed metrology floor plus a per-call term
for the skew between the reference epoch and the command epoch).
Deterministic and side-effect free.
"""

import math

# --- published mechanical limits and window constants ----------------------
OPEN_LIMIT = 0.0435
CLOSED_LIMIT = 0.0015
APERTURE_MIN = -1.0e-4
APERTURE_MAX = 0.0500

UNCERTAINTY_FLOOR_M = 0.0030
UNCERTAINTY_PER_CALL_M = 0.0015

PAD_OPEN = "open"
PAD_CLOSED = "closed"
PAD_DEFLECTED = "deflected"

# --- the decision table: (left end regime, right end regime, was a pad
#     deflected at the window start) -> outcome ------------------------------
#   engaged_on_part : material between two deflected pads
#   one_pad_only    : one pad holds material, the other rests on a limit
#   slipping        : a pad was deflected at the start and nothing is held now
#   empty_closed    : both pads shut on their own stops, nothing between them
#   reject          : no contact evidence at all under a recorded command
DECISION_TABLE = {
    (PAD_DEFLECTED, PAD_DEFLECTED, False): ("grade", "engaged_on_part"),
    (PAD_DEFLECTED, PAD_DEFLECTED, True): ("grade", "engaged_on_part"),
    (PAD_DEFLECTED, PAD_OPEN, False): ("grade", "one_pad_only"),
    (PAD_DEFLECTED, PAD_OPEN, True): ("grade", "one_pad_only"),
    (PAD_DEFLECTED, PAD_CLOSED, False): ("grade", "one_pad_only"),
    (PAD_DEFLECTED, PAD_CLOSED, True): ("grade", "one_pad_only"),
    (PAD_OPEN, PAD_DEFLECTED, False): ("grade", "one_pad_only"),
    (PAD_OPEN, PAD_DEFLECTED, True): ("grade", "one_pad_only"),
    (PAD_CLOSED, PAD_DEFLECTED, False): ("grade", "one_pad_only"),
    (PAD_CLOSED, PAD_DEFLECTED, True): ("grade", "one_pad_only"),
    (PAD_CLOSED, PAD_CLOSED, False): ("grade", "empty_closed"),
    (PAD_CLOSED, PAD_CLOSED, True): ("grade", "empty_closed"),
    (PAD_OPEN, PAD_OPEN, True): ("grade", "slipping"),
    (PAD_OPEN, PAD_CLOSED, True): ("grade", "slipping"),
    (PAD_CLOSED, PAD_OPEN, True): ("grade", "slipping"),
    (PAD_OPEN, PAD_OPEN, False): ("reject", "no_pad_closure"),
    (PAD_OPEN, PAD_CLOSED, False): ("reject", "no_pad_closure"),
    (PAD_CLOSED, PAD_OPEN, False): ("reject", "no_pad_closure"),
}

REASON_NO_ACHIEVED = ("no_post_window_measured_tcp_sample: the window holds one "
                      "measured TCP pose, so achieved hand travel is unmeasurable")
REASON_NO_RATIO = ("achieved_displacement_unmeasurable: the ratio needs the "
                   "achieved hand travel, which this window does not hold")
REASON_NO_ROTATION = ("no_ordered_pair_of_part_observations: one in-window part "
                      "estimate cannot measure the articulated rotation")
REASON_NO_HINGE = ("hinge_radius_not_identifiable: no lever arm between hinge "
                   "axis and handle is observable in one short window")
REASON_CMD_NO_COMMAND = ("no_commanded_motion_attributable: no solve_ik target "
                         "position belongs to this window")
REASON_CMD_NO_POSE = ("no_measured_reference_tcp_pose: no measured TCP pose was "
                      "published in the window, so the commanded displacement is "
                      "unmeasurable")


# --- quantity records ------------------------------------------------------
class Quantity(object):
    """One output quantity: either a measured value or a named absence."""

    __slots__ = ("value", "reason")

    def __init__(self, value, reason):
        self.value = value
        self.reason = reason

    @property
    def measured(self):
        return self.reason is None


def measured(value):
    return Quantity(float(value), None)


def missing(reason):
    return Quantity(None, reason)


# --- parsing ---------------------------------------------------------------
def _finite(value):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _get(block, key):
    if isinstance(block, dict):
        return block.get(key)
    getter = getattr(block, "get", None)
    if callable(getter):
        try:
            return getter(key)
        except Exception:
            return None
    return None


def _pair(value):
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


def _vec(block, key, size):
    raw = _get(block, key)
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
        value = _finite(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


def _gap(block):
    return _finite(_get(block, "gap_public_calls"))


# --- geometry --------------------------------------------------------------
def _distance(p, q):
    return math.sqrt(math.fsum((a - b) * (a - b) for a, b in zip(p, q)))


def _quat_wxyz(block):
    raw = _get(block, "quaternion_wxyz")
    if raw is None:
        return None
    try:
        items = [_finite(v) for v in list(raw)]
    except TypeError:
        return None
    if len(items) != 4 or any(v is None for v in items):
        return None
    norm = math.sqrt(math.fsum(v * v for v in items))
    if norm <= 0.0:
        return None
    return tuple(v / norm for v in items)


def _yaw_deg(quat):
    w, x, y, z = quat
    siny = 2.0 * (w * z + x * y)
    cosy = 1.0 - 2.0 * (y * y + z * z)
    return math.degrees(math.atan2(siny, cosy))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


# --- regime quantisation and table lookup ---------------------------------
def _regime(reading):
    if reading >= OPEN_LIMIT:
        return PAD_OPEN
    if reading <= CLOSED_LIMIT:
        return PAD_CLOSED
    return PAD_DEFLECTED


def _lookup(start, end):
    """(grade, None) or (None, (rejection_reason, detail))."""
    left_end = _regime(end[0])
    right_end = _regime(end[1])
    started = (_regime(start[0]) == PAD_DEFLECTED or
               _regime(start[1]) == PAD_DEFLECTED)
    kind, outcome = DECISION_TABLE[(left_end, right_end, started)]
    if kind == "grade":
        return outcome, None
    detail = ("cell (%s, %s, start_deflected=%s) records no contact evidence "
              "under the recorded command: pads started %s/%s and ended "
              "%s/%s" % (left_end, right_end, str(started).lower(),
                         _regime(start[0]), _regime(start[1]),
                         left_end, right_end))
    return None, (outcome, detail)


# --- measured quantities ---------------------------------------------------
def _commanded(reference_block, command_block):
    pose = _vec(reference_block, "position_world", 3)
    target = _vec(command_block, "target_position_world", 3)
    if pose is None or target is None:
        return None, None, None
    value = _distance(pose, target)
    if not math.isfinite(value):
        return None, None, None
    pose_gap, command_gap = _gap(reference_block), _gap(command_block)
    skew_calls = 0.0
    if pose_gap is not None and command_gap is not None:
        skew_calls = abs(pose_gap - command_gap)
    uncertainty = UNCERTAINTY_FLOOR_M + UNCERTAINTY_PER_CALL_M * skew_calls
    if not math.isfinite(uncertainty) or uncertainty < 0.0:
        uncertainty = UNCERTAINTY_FLOOR_M
    return value, uncertainty, None


def _rotation(part_start, part_end):
    quat_a, quat_b = _quat_wxyz(part_start), _quat_wxyz(part_end)
    if quat_a is None or quat_b is None:
        return missing(REASON_NO_ROTATION)
    gap_a, gap_b = _gap(part_start), _gap(part_end)
    if gap_a is None or gap_b is None or not gap_a > gap_b:
        return missing(REASON_NO_ROTATION)
    value = _wrap_deg(_yaw_deg(quat_b) - _yaw_deg(quat_a))
    if not math.isfinite(value):
        return missing(REASON_NO_ROTATION)
    return measured(value)


def _reject(reason, detail):
    return {"rejection_reason": reason, "detail": detail}


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Estimate graded engagement and measured quantities for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))

    for name, pair in (("aperture_start_rad", start), ("aperture_end_rad", end)):
        if pair is None:
            return _reject("aperture_out_of_range",
                           "%s: two finite per-pad readings are required" % name)
        for index in range(len(pair)):
            value = pair[index]
            if not (APERTURE_MIN <= value <= APERTURE_MAX):
                return _reject(
                    "aperture_out_of_range",
                    "%s[%d]=%r lies outside the published joint range [%g, %g]"
                    % (name, index, value, APERTURE_MIN, APERTURE_MAX))

    command_block = data.get("motion_command")
    command_target = _vec(command_block, "target_position_world", 3)
    if command_target is None:
        return _reject(
            "no_commanded_motion",
            "no solve_ik target position is attributable to the window, so the "
            "aperture response cannot be attributed to a commanded motion")

    grade, rejection = _lookup(start, end)
    if grade is None:
        return _reject(rejection[0], rejection[1])

    reference_block = data.get("tcp_reference")
    commanded_value, commanded_uncertainty, _ = _commanded(reference_block,
                                                           command_block)
    if commanded_value is None:
        commanded = missing(REASON_CMD_NO_POSE
                            if _vec(reference_block, "position_world", 3) is None
                            else REASON_CMD_NO_COMMAND)
        uncertainty = None
    else:
        commanded = measured(commanded_value)
        uncertainty = commanded_uncertainty

    quantities = {
        "commanded_displacement_m": commanded,
        "achieved_displacement_m": missing(REASON_NO_ACHIEVED),
        "displacement_ratio": missing(REASON_NO_RATIO),
        "joint_rotation_deg": _rotation(data.get("part_start"),
                                        data.get("part_end")),
        "hinge_radius_m": missing(REASON_NO_HINGE),
    }

    unavailable = {}
    for name, quantity in quantities.items():
        if not quantity.measured:
            unavailable[name] = quantity.reason or "not_measured_in_this_window"

    return {
        "engagement": grade,
        "aperture_change_rad": [float(end[0] - start[0]),
                                float(end[1] - start[1])],
        "commanded_displacement_m": quantities["commanded_displacement_m"].value,
        "commanded_displacement_uncertainty_m": (None if uncertainty is None
                                                 else float(uncertainty)),
        "achieved_displacement_m": quantities["achieved_displacement_m"].value,
        "displacement_ratio": quantities["displacement_ratio"].value,
        "joint_rotation_deg": quantities["joint_rotation_deg"].value,
        "unavailable": unavailable,
        "hinge_radius_m": quantities["hinge_radius_m"].value,
    }

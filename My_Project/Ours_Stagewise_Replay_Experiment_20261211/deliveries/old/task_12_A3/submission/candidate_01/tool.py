"""Graded pinch engagement + availability estimator for one short public window.

candidate_01 -- ordered per-pad regime cascade (explicit state machine).

Frozen contract (metres, radians, world frame; gaps are public calls of the
same episode and a SMALLER gap is a LATER call):

  in  : arm, aperture_start_rad[2], aperture_end_rad[2], aperture_start_gap,
        aperture_end_gap, tcp_reference, motion_command, part_start, part_end
  out : normal     -> engagement, aperture_change_rad, commanded_displacement_m,
                      commanded_displacement_uncertainty_m,
                      achieved_displacement_m, displacement_ratio,
                      joint_rotation_deg, unavailable, hinge_radius_m
        rejection  -> rejection_reason, detail

Decision method
---------------
Each pad of the reported gripper is decoded into one of exactly three regimes
from the published mechanical limits (open limit 0.0435 rad = the pad never
left its park, closed limit 0.0015 rad = the pad met its own hard stop,
anything strictly between = a deflection produced by material between the
pads).  The pair of end regimes, guarded by the start-deflection flag, is then
consumed by an ordered rule cascade:

  1. both pads deflected                  -> engaged_on_part
  2. exactly one pad deflected            -> one_pad_only (a pad shut on its own
                                             hard stop next to a holding pad is
                                             the same one-sided contact)
  3. no pad deflected, a pad deflected at the window start -> slipping
  4. no pad deflected, both pads at the closed limit       -> empty_closed
  5. otherwise (no contact evidence at all under a recorded command)
                                           -> rejection no_pad_closure

A pad parked at the open limit means "no contact on that pad"; it is never an
unusable reading.  The command belongs to the window because the input binding
says so: a command recorded at the same public-call gap as the start reading,
or earlier in the episode, is inside the window and is never discarded by gap
ordering.  Only an absent command makes the window non-attributable.

Every quantity this window cannot measure is returned as null *and* named in
``unavailable``, so a reported number never means the same thing as an absent
measurement.  Deterministic: the output depends only on the input values, not
on call history, and the robot is not moved.
"""

import math

# --- published mechanical limits and window constants ----------------------
OPEN_LIMIT = 0.0435      # a pad at or above this never left its open park
CLOSED_LIMIT = 0.0015    # a pad at or below this met its own hard stop
APERTURE_MIN = -1.0e-4   # published usable joint range of one pad reading
APERTURE_MAX = 0.0500

SIGMA_TCP_POSE_M = 0.0020    # measured TCP position quantisation / tracking
SIGMA_COMMAND_M = 0.0010     # solve_ik target representation
SIGMA_PER_CALL_M = 0.0020    # plausible hand travel per public call of skew
                             # between the reference pose and the command epoch

REASON_NO_ACHIEVED = (
    "no_post_window_measured_tcp_sample: the window carries one measured "
    "reference pose and no end-of-window TCP sample, so hand travel is not "
    "measurable")
REASON_NO_RATIO = (
    "achieved_displacement_unmeasurable: the ratio needs a measured hand "
    "travel, which this window does not contain")
REASON_NO_ROTATION = (
    "no_ordered_pair_of_part_observations: one in-window part estimate cannot "
    "measure the articulated rotation")
REASON_NO_HINGE = (
    "hinge_radius_not_identifiable: the hinge-to-handle lever arm needs an arc "
    "of measured hand and part motion, which one short window does not contain")
REASON_CMD_NO_COMMAND = (
    "no_commanded_motion_attributable: no solve_ik target belongs to this window")
REASON_CMD_NO_POSE = (
    "no_measured_reference_tcp_pose: the window publishes no measured TCP pose, "
    "so the commanded displacement cannot be measured")

PAD_OPEN = "open"
PAD_CLOSED = "closed"
PAD_DEFLECTED = "deflected"


# --- transport-safe parsing helpers ---------------------------------------
def _finite(value):
    """Finite float or None; tolerates python/numpy scalars from the transport."""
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


def _command_target(block):
    if block is None:
        return None
    return _vec(block, "target_position_world", 3)


def _reference_position(block):
    if block is None:
        return None
    return _vec(block, "position_world", 3)


# --- geometry --------------------------------------------------------------
def _distance(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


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
    norm = math.sqrt(sum(v * v for v in items))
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


# --- measured quantities ---------------------------------------------------
def _commanded_displacement(reference_block, command_block):
    """(commanded displacement, uncertainty) or (None, None).

    The reference pose is used whatever its public-call gap: the binding
    already attributed it to this window, and a reference that postdates the
    command simply widens the uncertainty instead of erasing the measurement.
    """
    pose = _reference_position(reference_block)
    target = _command_target(command_block)
    if pose is None or target is None:
        return None, None
    value = _distance(pose, target)
    if not math.isfinite(value):
        return None, None
    pose_gap = _gap(reference_block)
    command_gap = _gap(command_block)
    skew_calls = 0.0
    if pose_gap is not None and command_gap is not None:
        skew_calls = abs(pose_gap - command_gap)
    stale = SIGMA_PER_CALL_M * skew_calls
    variance = SIGMA_TCP_POSE_M ** 2 + SIGMA_COMMAND_M ** 2 + stale ** 2
    uncertainty = math.sqrt(variance)
    if not math.isfinite(uncertainty) or uncertainty < 0.0:
        return value, None
    return value, uncertainty


def _joint_rotation(part_start, part_end):
    """(degrees, reason).  Only an ordered pair of part estimates measures it."""
    quat_a = _quat_wxyz(part_start)
    quat_b = _quat_wxyz(part_end)
    if quat_a is None or quat_b is None:
        return None, REASON_NO_ROTATION
    gap_a = _gap(part_start)
    gap_b = _gap(part_end)
    if gap_a is None or gap_b is None or not gap_a > gap_b:
        return None, REASON_NO_ROTATION
    value = _wrap_deg(_yaw_deg(quat_b) - _yaw_deg(quat_a))
    if not math.isfinite(value):
        return None, REASON_NO_ROTATION
    return value, None


# --- decision --------------------------------------------------------------
def _regime(value):
    if value >= OPEN_LIMIT:
        return PAD_OPEN
    if value <= CLOSED_LIMIT:
        return PAD_CLOSED
    return PAD_DEFLECTED


def _decide(start, end):
    """(grade, None) or (None, (rejection_reason, detail))."""
    left_end, right_end = _regime(end[0]), _regime(end[1])
    left_start, right_start = _regime(start[0]), _regime(start[1])
    started_deflected = left_start == PAD_DEFLECTED or right_start == PAD_DEFLECTED

    if left_end == PAD_DEFLECTED and right_end == PAD_DEFLECTED:
        return "engaged_on_part", None
    if left_end == PAD_DEFLECTED or right_end == PAD_DEFLECTED:
        return "one_pad_only", None
    if started_deflected:
        return "slipping", None
    if left_end == PAD_CLOSED and right_end == PAD_CLOSED:
        return "empty_closed", None
    return None, (
        "no_pad_closure",
        "under the recorded command the pads ended at (%s, %s) after starting "
        "at (%s, %s): neither pad shows contact and neither was deflected at "
        "the window start, so this window carries no engagement evidence"
        % (left_end, right_end, left_start, right_start))


def _reject(reason, detail):
    return {"rejection_reason": reason, "detail": detail}


def _aperture_problem(start, end):
    for name, pair in (("aperture_start_rad", start), ("aperture_end_rad", end)):
        if pair is None:
            return "%s: two finite per-pad readings are required" % name
        for index, value in enumerate(pair):
            if not (APERTURE_MIN <= value <= APERTURE_MAX):
                return ("%s[%d]=%r lies outside the published joint range "
                        "[%g, %g]" % (name, index, value, APERTURE_MIN, APERTURE_MAX))
    return None


# --- entry point -----------------------------------------------------------
def run(inputs):
    """Estimate graded engagement and measured quantities for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))

    problem = _aperture_problem(start, end)
    if problem is not None:
        return _reject("aperture_out_of_range", problem)

    command_block = data.get("motion_command")
    if _command_target(command_block) is None:
        return _reject(
            "no_commanded_motion",
            "no solve_ik target position is attributable to this window, so an "
            "aperture response here cannot be attributed to a commanded motion")

    grade, rejection = _decide(start, end)
    if grade is None:
        return _reject(rejection[0], rejection[1])

    reference_block = data.get("tcp_reference")
    commanded, commanded_uncertainty = _commanded_displacement(
        reference_block, command_block)
    rotation, rotation_reason = _joint_rotation(data.get("part_start"),
                                                data.get("part_end"))

    unavailable = {}
    if commanded is None:
        if _reference_position(reference_block) is None:
            unavailable["commanded_displacement_m"] = REASON_CMD_NO_POSE
        else:
            unavailable["commanded_displacement_m"] = REASON_CMD_NO_COMMAND
        commanded_uncertainty = None
    unavailable["achieved_displacement_m"] = REASON_NO_ACHIEVED
    unavailable["displacement_ratio"] = REASON_NO_RATIO
    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason or REASON_NO_ROTATION
    unavailable["hinge_radius_m"] = REASON_NO_HINGE

    return {
        "engagement": grade,
        "aperture_change_rad": [float(end[0] - start[0]),
                                float(end[1] - start[1])],
        "commanded_displacement_m": (None if commanded is None
                                     else float(commanded)),
        "commanded_displacement_uncertainty_m": (None if commanded_uncertainty is None
                                                 else float(commanded_uncertainty)),
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None if rotation is None else float(rotation),
        "unavailable": unavailable,
        "hinge_radius_m": None,
    }

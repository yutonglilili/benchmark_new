"""Graded pinch engagement + availability estimator for one short public window.

candidate_02 -- exhaustive admissible-hypothesis enumeration with physical
confidence margins (no rule cascade).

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
Instead of walking a cascade, this candidate builds, for every pad, two
continuous physical features from the published mechanical limits (open limit
0.0435 rad, closed limit 0.0015 rad):

  deflection margin  m = min(r - closed, open - r)   > 0  <=> the pad holds material
  limit margin       l = max(r - open, closed - r)   > 0  <=> the pad rests on a limit
                                                          (parked open or at its stop)

Each of the four published outcomes then carries an explicit admissibility
predicate over those features, and the winner is the admissible outcome with
the largest physical margin (ties resolve by the declared priority order).
Reporting an outcome therefore always names the physical quantity that
supports it, and the margins themselves are reported as measured aperture
changes.  A pad parked at the open limit is "no contact on this pad", never an
unusable reading.  A command whose public-call gap equals the start reading, or
which precedes the window, is inside the window: attribution comes from the
input binding, not from gap ordering, so only a missing command refuses.

Every quantity the window cannot measure is null *and* named in ``unavailable``.
The uncertainty of the commanded displacement is a conservative envelope
(worst-case sum), not a quadrature, so it never understates the skew between
the measured reference epoch and the command epoch.  Deterministic and
side-effect free.
"""

import math

# --- published mechanical limits and window constants ----------------------
OPEN_LIMIT = 0.0435
CLOSED_LIMIT = 0.0015
APERTURE_MIN = -1.0e-4
APERTURE_MAX = 0.0500
MARGIN_SCALE = 0.0100     # normalises a deflection margin into a confidence

SIGMA_TCP_POSE_M = 0.0020
SIGMA_COMMAND_M = 0.0010
SIGMA_PER_CALL_M = 0.0020

REASON_NO_ACHIEVED = (
    "no_post_window_measured_tcp_sample: only one measured TCP pose exists in "
    "the window, so achieved hand travel is not measurable")
REASON_NO_RATIO = (
    "achieved_displacement_unmeasurable: the ratio requires the achieved hand "
    "travel, which this window does not contain")
REASON_NO_ROTATION = (
    "no_ordered_pair_of_part_observations: at most one in-window part estimate "
    "exists, so the articulated rotation is not measurable")
REASON_NO_HINGE = (
    "hinge_radius_not_identifiable: one short window gives no lever arm between "
    "hinge axis and handle")
REASON_CMD_NO_COMMAND = (
    "no_commanded_motion_attributable: no solve_ik target position belongs to "
    "this window")
REASON_CMD_NO_POSE = (
    "no_measured_reference_tcp_pose: no measured TCP pose was published in the "
    "window, so the commanded displacement cannot be measured")

PRIORITY = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping")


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
    squared = math.fsum((a - b) ** 2 for a, b in zip(p, q))
    return math.sqrt(squared) if squared >= 0.0 else 0.0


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
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    out = math.fmod(angle + 180.0, 360.0)
    if out < 0.0:
        out += 360.0
    return out - 180.0


# --- features --------------------------------------------------------------
def _deflection_margin(reading):
    return min(reading - CLOSED_LIMIT, OPEN_LIMIT - reading)


def _limit_margin(reading):
    return max(reading - OPEN_LIMIT, CLOSED_LIMIT - reading)


def _closed_margin(reading):
    return CLOSED_LIMIT - reading


def _confidence(margin):
    return max(0.0, margin) / MARGIN_SCALE


# --- hypothesis enumeration ------------------------------------------------
def _hypotheses(start, end):
    """List of (grade, admissible, confidence, evidence) rows."""
    m_left, m_right = _deflection_margin(end[0]), _deflection_margin(end[1])
    l_left, l_right = _limit_margin(end[0]), _limit_margin(end[1])
    c_left, c_right = _closed_margin(end[0]), _closed_margin(end[1])
    held_left, held_right = m_left > 0.0, m_right > 0.0
    started = (_deflection_margin(start[0]) > 0.0 or
               _deflection_margin(start[1]) > 0.0)

    rows = []
    rows.append(("engaged_on_part", held_left and held_right,
                 _confidence(min(m_left, m_right)),
                 "both pads hold material between them"))
    if held_left and not held_right:
        rows.append(("one_pad_only", True,
                     _confidence(min(m_left, l_right)),
                     "left pad holds material, right pad rests on a limit"))
    elif held_right and not held_left:
        rows.append(("one_pad_only", True,
                     _confidence(min(m_right, l_left)),
                     "right pad holds material, left pad rests on a limit"))
    else:
        rows.append(("one_pad_only", False, 0.0, "not one-sided"))
    closed_both = (not held_left and not held_right and
                   c_left >= 0.0 and c_right >= 0.0)
    rows.append(("empty_closed", closed_both,
                 _confidence(min(c_left, c_right)) if closed_both else 0.0,
                 "both pads reached their own closed limit on nothing"))
    rows.append(("slipping", (not held_left) and (not held_right) and started,
                 _confidence(max(_deflection_margin(start[0]),
                                 _deflection_margin(start[1])))
                 if (not held_left and not held_right and started) else 0.0,
                 "a pad was deflected at the window start and no pad is "
                 "deflected at its end"))
    return rows


def _decide(start, end):
    """(grade, None) or (None, (reason, detail))."""
    rows = _hypotheses(start, end)
    admissible = [(score, -PRIORITY.index(grade), grade)
                  for grade, ok, score, _ev in rows if ok]
    if admissible:
        _score, _rank, grade = max(admissible)
        return grade, None
    detail = ("no outcome is admissible: end margins left=%+.6g right=%+.6g, "
              "left start deflection %+.6g, right start deflection %+.6g"
              % (_deflection_margin(end[0]), _deflection_margin(end[1]),
                 _deflection_margin(start[0]), _deflection_margin(start[1])))
    return None, ("no_pad_closure", detail)


# --- measured quantities ---------------------------------------------------
def _commanded_displacement(reference_block, command_block):
    pose = _vec(reference_block, "position_world", 3)
    target = _vec(command_block, "target_position_world", 3)
    if pose is None or target is None:
        return None, None
    value = _distance(pose, target)
    if not math.isfinite(value):
        return None, None
    pose_gap, command_gap = _gap(reference_block), _gap(command_block)
    skew_calls = 0.0
    if pose_gap is not None and command_gap is not None:
        skew_calls = abs(pose_gap - command_gap)
    # Worst-case envelope: the terms are added, never combined optimistically.
    uncertainty = (SIGMA_TCP_POSE_M + SIGMA_COMMAND_M +
                   SIGMA_PER_CALL_M * skew_calls)
    if not math.isfinite(uncertainty) or uncertainty < 0.0:
        return value, None
    return value, uncertainty


def _joint_rotation(part_start, part_end):
    quat_a, quat_b = _quat_wxyz(part_start), _quat_wxyz(part_end)
    if quat_a is None or quat_b is None:
        return None, REASON_NO_ROTATION
    gap_a, gap_b = _gap(part_start), _gap(part_end)
    if gap_a is None or gap_b is None or not gap_a > gap_b:
        return None, REASON_NO_ROTATION
    value = _wrap_deg(_yaw_deg(quat_b) - _yaw_deg(quat_a))
    if not math.isfinite(value):
        return None, REASON_NO_ROTATION
    return value, None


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
        outside = [index for index, value in enumerate(pair)
                   if not (APERTURE_MIN <= value <= APERTURE_MAX)]
        if outside:
            index = outside[0]
            return _reject(
                "aperture_out_of_range",
                "%s[%d]=%r lies outside the published joint range [%g, %g]"
                % (name, index, pair[index], APERTURE_MIN, APERTURE_MAX))

    command_block = data.get("motion_command")
    if _vec(command_block, "target_position_world", 3) is None:
        return _reject(
            "no_commanded_motion",
            "no solve_ik target position is attributable to the window, so the "
            "aperture response cannot be attributed to a commanded motion")

    grade, rejection = _decide(start, end)
    if grade is None:
        return _reject(rejection[0], rejection[1])

    reference_block = data.get("tcp_reference")
    commanded, uncertainty = _commanded_displacement(reference_block,
                                                    command_block)
    rotation, rotation_reason = _joint_rotation(data.get("part_start"),
                                                data.get("part_end"))

    unavailable = {}
    if commanded is None:
        unavailable["commanded_displacement_m"] = (
            REASON_CMD_NO_POSE
            if _vec(reference_block, "position_world", 3) is None
            else REASON_CMD_NO_COMMAND)
        uncertainty = None
    unavailable["achieved_displacement_m"] = REASON_NO_ACHIEVED
    unavailable["displacement_ratio"] = REASON_NO_RATIO
    if rotation is None:
        unavailable["joint_rotation_deg"] = rotation_reason or REASON_NO_ROTATION
    unavailable["hinge_radius_m"] = REASON_NO_HINGE

    return {
        "engagement": grade,
        "aperture_change_rad": [float(end[0] - start[0]),
                                float(end[1] - start[1])],
        "commanded_displacement_m": None if commanded is None else float(commanded),
        "commanded_displacement_uncertainty_m": (None if uncertainty is None
                                                 else float(uncertainty)),
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None if rotation is None else float(rotation),
        "unavailable": unavailable,
        "hinge_radius_m": None,
    }

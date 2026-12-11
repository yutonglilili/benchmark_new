"""Graded pinch / articulated-motion estimator for one short public window.

candidate_01 - explicit ordered rule table over the pair of per-pad end
apertures, with a paired named-unavailability record for every quantity the
window cannot measure.

Contract read implemented here (metres, radians, world frame):

  input  : arm, aperture_start_rad[2], aperture_end_rad[2],
           aperture_start_gap, tcp_reference, motion_command, part_start,
           part_end.
  output : engagement, aperture_change_rad[2], commanded_displacement_m,
           commanded_displacement_uncertainty_m, achieved_displacement_m,
           displacement_ratio, joint_rotation_deg, hinge_radius_m,
           unavailable{...}; or a rejection with rejection_reason + detail.

Decision method: the *pair* of end apertures is turned into two pad states
with the published mechanical limits (a pad at or above 0.0435 rad is parked
at its open limit and carries no contact; a pad at or below 0.0015 rad has
closed onto its own hard stop; anything between is a deflection produced by
something between the pads).  A single ordered rule table maps the pair of
states to a grade, so the same rule applies whether the commanded motion
lands strictly inside the window or exactly at its start: gap ordering is
never used to discard a window.  The aperture response (end - start) is
reported as measured evidence and is never folded into the label.  No fitted
weights and no per-seed table: every branch is a stated threshold on a
public, physically interpretable reading.

Everything the window cannot measure is reported as null *and* named in
``unavailable``: one measured TCP pose cannot measure travel, a single part
estimate cannot measure articulated rotation, and the hinge lever arm is not
identifiable from one short window.
"""

import math

# --- published mechanical / window constants -------------------------------
OPEN_LIMIT_RAD = 0.0435      # at or above: pad parked at its open limit
CLOSED_LIMIT_RAD = 0.0015    # at or below: pad on its own mechanical stop
APERTURE_MIN_RAD = -1.0e-4   # below: not a finger-joint reading
APERTURE_MAX_RAD = 0.0500    # above: not a finger-joint reading

# One measured pose and one commanded target each carry a per-axis position
# error of about 0.5 mm; the Euclidean distance therefore carries
# sqrt(2) * 0.5 mm.  Stated as a constant, not fitted.
POSE_SIGMA_M = 5.0e-4

OPEN = "open"
CLOSED = "closed"
DEFLECTED = "deflected"

REASONS = {
    "achieved_displacement_m":
        "no_post_window_tcp_sample: one measured TCP pose cannot measure travel",
    "displacement_ratio":
        "not_measurable: achieved displacement is unmeasured, so the ratio is too",
    "joint_rotation_deg":
        "no_ordered_part_pair: the window carries no ordered pair of part estimates",
    "hinge_radius_m":
        "not_identifiable: one short window gives no hinge-to-handle lever arm",
    "commanded_displacement_m":
        "not_attributable: no measured reference TCP pose for this window",
}


# --- parsing helpers -------------------------------------------------------
def _finite(value):
    """Finite float or None (bool is not a number here)."""
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    """Two finite pad readings, from the contract list or a left/right map."""
    if value is None or isinstance(value, (str, bytes)):
        return None
    if isinstance(value, dict):
        left, right = _finite(value.get("left")), _finite(value.get("right"))
    else:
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
    """Finite tuple of `size` numbers from block[key], or None."""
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
    out = []
    for item in items:
        value = _finite(item)
        if value is None:
            return None
        out.append(value)
    return tuple(out)


# --- pad state and geometry ------------------------------------------------
def pad_state(reading):
    """One pad: parked open (no contact), on its hard stop, or deflected."""
    if reading >= OPEN_LIMIT_RAD:
        return OPEN
    if reading <= CLOSED_LIMIT_RAD:
        return CLOSED
    return DEFLECTED


def distance(p, q):
    return math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 +
                     (p[2] - q[2]) ** 2)


def reject(reason, detail):
    return {"rejection_reason": reason, "detail": detail}


# --- engagement: one rule table over the pair of end apertures -------------
def grade_from_states(start_states, end_states):
    """Return ('grade', None) or (None, (rejection_reason, detail))."""
    deflected = [state == DEFLECTED for state in end_states]
    start_deflected = [state == DEFLECTED for state in start_states]

    if deflected[0] and deflected[1]:
        return "engaged_on_part", None
    if deflected[0] or deflected[1]:
        # One pad carries the part; the other is parked open or shut on
        # nothing.  The caller must re-seat, never treat an open-limit pad as
        # an unusable reading.
        return "one_pad_only", None
    if end_states[0] == CLOSED and end_states[1] == CLOSED:
        # Both pads met their own hard stop: closed on nothing.  A start
        # deflection that has been released is still empty, not loaded.
        return "empty_closed", None
    if end_states[0] == OPEN and end_states[1] == OPEN:
        if start_deflected[0] or start_deflected[1]:
            return "slipping", None      # a start deflection has been released
        return None, ("no_pad_closure",
                      "both pads parked at the open limit under the recorded "
                      "command, and neither was deflected at the window start")
    # Mixed open/closed pair, nothing deflected: no pad can be holding the
    # part; a released start deflection means the contact was lost.
    if start_deflected[0] or start_deflected[1]:
        return "slipping", None
    return "empty_closed", None


def run(inputs):
    """Estimate graded engagement and measured part motion for one window."""
    data = inputs if isinstance(inputs, dict) else {}

    command = data.get("motion_command")
    command = command if isinstance(command, dict) else None
    target = _vec(command, "target_position_world", 3) if command else None
    if target is None:
        # No attributable commanded motion: the window cannot be attributed,
        # and a pad that never moved is not a measured outcome.
        return reject("no_commanded_motion",
                      "no solve_ik target position is attributable to this "
                      "window, so the aperture response cannot be attributed")

    start = _pair(data.get("aperture_start_rad"))
    end = _pair(data.get("aperture_end_rad"))
    if start is None or end is None:
        return reject("aperture_out_of_range",
                      "the window does not carry two finite pad readings at "
                      "both ends")
    for value in start + end:
        if value < APERTURE_MIN_RAD or value > APERTURE_MAX_RAD:
            return reject("aperture_out_of_range",
                          "pad reading %.6g rad is outside [%.4g, %.4g]"
                          % (value, APERTURE_MIN_RAD, APERTURE_MAX_RAD))

    start_states = (pad_state(start[0]), pad_state(start[1]))
    end_states = (pad_state(end[0]), pad_state(end[1]))

    grade, refusal = grade_from_states(start_states, end_states)
    if refusal is not None:
        return reject(refusal[0], refusal[1])

    change = [float(end[0] - start[0]), float(end[1] - start[1])]

    reference = data.get("tcp_reference")
    pose = _vec(reference, "position_world", 3)
    unavailable = {}
    if pose is None:
        commanded = None
        commanded_unc = None
        unavailable["commanded_displacement_m"] = REASONS["commanded_displacement_m"]
    else:
        commanded = float(distance(pose, target))
        commanded_unc = float(math.sqrt(2.0) * POSE_SIGMA_M)

    achieved = None
    ratio = None
    rotation = None
    hinge_radius = None
    unavailable["achieved_displacement_m"] = REASONS["achieved_displacement_m"]
    unavailable["displacement_ratio"] = REASONS["displacement_ratio"]
    unavailable["joint_rotation_deg"] = REASONS["joint_rotation_deg"]
    unavailable["hinge_radius_m"] = REASONS["hinge_radius_m"]

    return {
        "engagement": grade,
        "aperture_change_rad": change,
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": commanded_unc,
        "achieved_displacement_m": achieved,
        "displacement_ratio": ratio,
        "joint_rotation_deg": rotation,
        "hinge_radius_m": hinge_radius,
        "unavailable": unavailable,
    }

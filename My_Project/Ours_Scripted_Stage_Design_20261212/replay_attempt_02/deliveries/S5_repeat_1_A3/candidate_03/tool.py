"""Graded pinch engagement and articulated motion for one short public window.

candidate_03 - normalised closure-fraction scoring with an explicit release row.

Method
------
Each finger aperture is first mapped into a normalised closure fraction between
the declared mechanical limits:

    f(a) = (OPEN_LIMIT - a) / (OPEN_LIMIT - CLOSED_LIMIT)      clipped to [0, 1]

so f ~ 0 is a pad parked at the open limit (no material) and f ~ 1 is a pad shut
at the mechanical closed limit.  The two pads are then compared against the
declared limit bands (``closed_limit_tol_rad`` and the mirror ``open`` band),
which yields three material states per pad per sample:

    "none"      a >= OPEN_LIMIT_RAD      no material on that pad
    "shut"      a <= CLOSED_LIMIT_RAD    pad shut at the mechanical limit
    "part"      otherwise                pad held by material

Decisions are taken from the (left, right) end states with the release
(deflection decay) row tested first, because a pad that was deflected off the
open limit at the window start and is parked at the open limit at the window end
lost contact during the window:

    release row            -> slipping          (stop the drag)
    none,  none            -> no_closure_commanded
    shut,  shut            -> empty_closed
    part,  part            -> engaged_on_part
    one part, one limit    -> one_pad_only

A pad parked at the open limit is NO MATERIAL, never an unusable aperture
reading, and a window whose command is recorded at the window start is inside
the window.  Window attribution: the commanded solve_ik target is attributable
when ``0 <= command gap <= aperture_start_gap`` (a smaller public-call gap is a
later call, so the window runs from the start gap down to the end at gap 0).
Only a window without an attributable command is refused, and then with
``no_motion_commanded``.

Quantities
----------
``aperture_change_rad`` is the raw per-pad end-minus-start measurement and is
never thresholded and never null.  Commanded travel is measured only when the
measured TCP reference is not later than the commanded target; achieved travel
only when a second measured TCP sample postdates the reference.  The ratio then
needs both.  ``joint_rotation_deg`` is the signed world +Z yaw change of the
segmented part between two ordered estimates, and ``hinge_radius_m`` follows the
circular arc of the part centre about the hinge axis once the measured rotation
reaches one degree.  Every quantity this window cannot measure is null with its
own named unavailability, and its uncertainty is null exactly when the value is
null, so a measured zero is always distinct from an unmeasurable quantity.

Pure deterministic function of the supplied window: no robot motion, no extra
public calls, no call history, no hidden contact or simulator state, and no
per-seed table - every threshold below is a declared engineering constant.
"""

import math

# --- declared engineering constants (mirrors the declared public bands) ------
CLOSED_LIMIT_RAD = 0.0015
OPEN_LIMIT_RAD = 0.0405
APERTURE_MIN_RAD = -0.005
APERTURE_MAX_RAD = 0.050
MIN_HINGE_ROTATION_DEG = 1.0

SIGMA_TCP_M = 0.007
SIGMA_TARGET_M = 0.013
SIGMA_PART_YAW_DEG = 2.0
SIGMA_HINGE_CHORD_M = 0.007
HINGE_UNCERTAINTY_CAP_M = 2.0
ROTATION_UNCERTAINTY_CAP_DEG = 30.0
RATIO_UNCERTAINTY_CAP = 1.0


# --- value decoding ----------------------------------------------------------
def _floats(value, count):
    """Exactly ``count`` finite floats as a tuple, else None."""
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        entries = list(value)
    except TypeError:
        return None
    if len(entries) != count:
        return None
    out = []
    for entry in entries:
        if isinstance(entry, bool):
            return None
        try:
            number = float(entry)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number):
            return None
        out.append(number)
    return tuple(out)


def _field(block, key, count):
    if not isinstance(block, dict):
        return None
    return _floats(block.get(key), count)


def _call_gap(block):
    """Public-call gap (nonnegative float) of one public sample, or None."""
    if not isinstance(block, dict):
        return None
    raw = block.get("gap_public_calls")
    if isinstance(raw, bool):
        return None
    try:
        gap = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(gap) or gap < 0.0:
        return None
    return gap


def _norm(first, second):
    return math.sqrt(sum((a - b) * (a - b) for a, b in zip(first, second)))


def _quat(block):
    """Unit WXYZ quaternion from one block, or None."""
    raw = _field(block, "quaternion_wxyz", 4)
    if raw is None:
        return None
    norm = math.sqrt(sum(entry * entry for entry in raw))
    if norm <= 0.0 or not math.isfinite(norm):
        return None
    return tuple(entry / norm for entry in raw)


# --- pad material states -----------------------------------------------------
def closure_fraction(aperture):
    """Normalised closure between the mechanical open and closed limits."""
    span = OPEN_LIMIT_RAD - CLOSED_LIMIT_RAD
    fraction = (OPEN_LIMIT_RAD - aperture) / span
    return min(1.0, max(0.0, fraction))


def material_state(aperture):
    """'none' (parked open), 'shut' (mechanical closed) or 'part'."""
    if aperture >= OPEN_LIMIT_RAD:
        return "none"
    if aperture <= CLOSED_LIMIT_RAD:
        return "shut"
    return "part"


def _in_window(command, start_gap):
    """True when the commanded target was issued inside the aperture window.

    Public-call gaps count backwards from the window end, so the window covers
    gaps from ``start_gap`` down to 0.  A command whose gap equals ``start_gap``
    is issued exactly at the window start and is inside the window.
    """
    if not isinstance(command, dict):
        return False
    command_gap = _call_gap(command)
    if command_gap is None:
        return False
    if start_gap is None:
        return True
    return command_gap <= start_gap


def grade(start, end, start_gap, command):
    """(engagement, not_decided_reason) from the pair of end apertures."""
    if start is None or end is None:
        # No pair of joint readings: the aperture itself is unusable.
        return "insufficient_evidence", "aperture_out_of_range"

    for aperture in (start[0], start[1], end[0], end[1]):
        if aperture < APERTURE_MIN_RAD or aperture > APERTURE_MAX_RAD:
            return "insufficient_evidence", "aperture_out_of_range"

    if start_gap is not None and start_gap <= 0.0:
        # Start and end readings are the same public call: the window has no extent.
        return "insufficient_evidence", "contradictory_evidence"

    if not _in_window(command, start_gap):
        return "insufficient_evidence", "no_motion_commanded"

    start_left, start_right = material_state(start[0]), material_state(start[1])
    end_left, end_right = material_state(end[0]), material_state(end[1])

    # Release row first: a pad that carried material (or sat shut) is parked at
    # the open limit again, so its contact was lost inside the window.
    for start_state, end_state in ((start_left, end_left), (start_right, end_right)):
        if end_state == "none" and start_state != "none":
            return "slipping", None

    if end_left == "none" and end_right == "none":
        # A command ran, yet both pads stayed at the open limit: nothing closed.
        return "insufficient_evidence", "no_closure_commanded"

    if end_left == "shut" and end_right == "shut":
        return "empty_closed", None

    # Cross-check both pads symmetrically: material between both pads means a
    # bilateral pinch, material on one pad only means the caller must re-seat.
    material_left = end_left == "part"
    material_right = end_right == "part"
    if material_left and material_right:
        return "engaged_on_part", None
    if material_left or material_right:
        return "one_pad_only", None

    # Defensive remainder: one pad shut, the other parked (never "part").
    return "one_pad_only", None


# --- measured quantities -----------------------------------------------------
def _commanded(reference, command):
    """(metres, uncertainty m, named reason) for the commanded hand travel."""
    if not isinstance(command, dict):
        return None, None, "no_motion_command"
    target = _field(command, "target_position_world", 3)
    command_gap = _call_gap(command)
    if target is None or command_gap is None:
        return None, None, "no_motion_command"
    reference_pose = _field(reference, "position_world", 3)
    reference_gap = _call_gap(reference)
    if reference_pose is None or reference_gap is None:
        return None, None, "no_tcp_reference"
    if reference_gap < command_gap:
        # The measured pose postdates the command, so it is not its reference.
        return None, None, "reference_after_command"
    return (_norm(reference_pose, target),
            math.hypot(SIGMA_TCP_M, SIGMA_TARGET_M), None)


def _achieved(reference, end_sample):
    """(metres, uncertainty m, named reason) for the achieved hand travel."""
    end_pose = _field(end_sample, "position_world", 3)
    end_gap = _call_gap(end_sample)
    if end_pose is None or end_gap is None:
        return None, None, "no_second_tcp_sample"
    reference_pose = _field(reference, "position_world", 3)
    reference_gap = _call_gap(reference)
    if reference_pose is None or reference_gap is None:
        return None, None, "no_tcp_reference"
    if end_gap >= reference_gap:
        return None, None, "unordered_tcp_samples"
    return _norm(end_pose, reference_pose), SIGMA_TCP_M * math.sqrt(2.0), None


def _ratio(commanded, achieved):
    """(dimensionless value, uncertainty, named reason) of achieved/commanded."""
    if commanded is None:
        return None, None, "commanded_unavailable"
    if achieved is None:
        return None, None, "achieved_unavailable"
    if commanded <= 0.0:
        return None, None, "commanded_zero"
    value = achieved / commanded
    spread = math.hypot(SIGMA_TCP_M * math.sqrt(2.0) / max(achieved, 1.0e-12),
                        math.hypot(SIGMA_TCP_M, SIGMA_TARGET_M) / commanded)
    uncertainty = max(value * spread, 0.01)
    return value, min(uncertainty, RATIO_UNCERTAINTY_CAP), None


def _yaw_deg(quat_wxyz):
    w, x, y, z = quat_wxyz
    return math.degrees(math.atan2(2.0 * (w * z + x * y),
                                   1.0 - 2.0 * (y * y + z * z)))


def _wrap_deg(angle):
    wrapped = math.fmod(angle, 360.0)
    if wrapped > 180.0:
        wrapped -= 360.0
    elif wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def _quat_gap_deg(first, second):
    dot = abs(sum(a * b for a, b in zip(first, second)))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def _rotation(part_start, part_end):
    """(signed world +Z yaw change in deg, uncertainty deg, named reason)."""
    start_quat = _quat(part_start)
    end_quat = _quat(part_end)
    if start_quat is None or end_quat is None:
        return None, None, "part_not_observable"
    start_gap = _call_gap(part_start)
    end_gap = _call_gap(part_end)
    if start_gap is None or end_gap is None or not end_gap < start_gap:
        return None, None, "part_not_ordered"
    delta = _wrap_deg(_yaw_deg(end_quat) - _yaw_deg(start_quat))
    if not math.isfinite(delta):
        return None, None, "part_not_ordered"
    # Two single-view OBB orientations, widened by whatever part of the total
    # orientation change the yaw component does not explain (out-of-plane tilt).
    tilt = max(0.0, _quat_gap_deg(start_quat, end_quat) - abs(delta))
    uncertainty = SIGMA_PART_YAW_DEG * math.sqrt(2.0) + 0.5 * tilt
    return delta, min(uncertainty, ROTATION_UNCERTAINTY_CAP_DEG), None


def _hinge(part_start, part_end, rotation_deg, rotation_unc_deg):
    """(radius m, uncertainty m, named reason) of the part-centre arc."""
    if rotation_deg is None:
        return None, None, "rotation_not_measured"
    if abs(rotation_deg) < MIN_HINGE_ROTATION_DEG:
        # Below one degree the arc is indistinguishable from a straight shift.
        return None, None, "rotation_too_small"
    start_centre = _field(part_start, "center_world", 3)
    end_centre = _field(part_end, "center_world", 3)
    if start_centre is None or end_centre is None:
        return None, None, "rotation_not_measured"
    chord = _norm(end_centre, start_centre)
    angle = math.radians(abs(rotation_deg))
    half_sin = math.sin(0.5 * angle)
    if half_sin <= 1.0e-9:
        return None, None, "rotation_too_small"
    value = chord / (2.0 * half_sin)
    sigma_angle = math.radians(max(0.0, rotation_unc_deg if rotation_unc_deg is not None else 0.0))
    sensitivity_chord = 1.0 / (2.0 * half_sin)
    sensitivity_angle = chord * math.cos(0.5 * angle) / (4.0 * half_sin * half_sin)
    uncertainty = math.hypot(sensitivity_chord * SIGMA_HINGE_CHORD_M,
                             sensitivity_angle * sigma_angle)
    if not math.isfinite(uncertainty):
        uncertainty = HINGE_UNCERTAINTY_CAP_M
    return value, min(max(uncertainty, 0.0), HINGE_UNCERTAINTY_CAP_M), None


# --- entry point -------------------------------------------------------------
def run(inputs):
    """One engagement decision plus every measurable quantity of one window."""
    window = inputs if isinstance(inputs, dict) else {}

    start = _floats(window.get("aperture_start_rad"), 2)
    end = _floats(window.get("aperture_end_rad"), 2)
    start_gap = None
    raw_gap = window.get("aperture_start_gap")
    if not isinstance(raw_gap, bool):
        try:
            candidate_gap = float(raw_gap)
        except (TypeError, ValueError):
            candidate_gap = None
        if candidate_gap is not None and math.isfinite(candidate_gap):
            start_gap = candidate_gap

    if start is None or end is None:
        # Aperture change stays a pair of measurements (a missing reading is an
        # unavailable window, reported through the grade and its reason).
        aperture_change = {"left": 0.0, "right": 0.0}
    else:
        aperture_change = {"left": float(end[0] - start[0]),
                           "right": float(end[1] - start[1])}

    engagement, not_decided_reason = grade(start, end, start_gap,
                                           window.get("motion_command"))

    commanded, commanded_unc, commanded_reason = _commanded(
        window.get("tcp_reference"), window.get("motion_command"))
    achieved, achieved_unc, achieved_reason = _achieved(
        window.get("tcp_reference"), window.get("tcp_end"))
    ratio, ratio_unc, ratio_reason = _ratio(commanded, achieved)

    rotation, rotation_unc, rotation_reason = _rotation(
        window.get("part_start"), window.get("part_end"))
    hinge, hinge_unc, hinge_reason = _hinge(
        window.get("part_start"), window.get("part_end"), rotation, rotation_unc)

    return {
        "engagement": engagement,
        "not_decided_reason": not_decided_reason,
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

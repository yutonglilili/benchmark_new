"""Graded pinch / articulated-motion estimator - candidate 3.

Contact-loss / decay-oriented decoding of the two pads. Load is read per pad at
the window end and compared with the load at the window start, so a parked pad
means 'no contact on this pad', a released deflection means lost contact, and a
closed pad beside a loaded pad means one-sided contact. Every quantity the
window cannot measure is null with its own named reason.
"""

import math

OPEN_LIMIT = 0.0435
SHUT_LIMIT = 0.0015
MIN_READING = -1.0e-4
MAX_READING = 0.05

NAMED_ACHIEVED = "no_end_of_window_measured_tcp_sample"
NAMED_RATIO = "requires_measured_achieved_travel"
NAMED_ROTATION = "no_ordered_part_observations_inside_the_window"
NAMED_HINGE = "lever_arm_from_hinge_to_handle_not_identifiable_from_one_window"
NAMED_COMMANDED = "no_measured_tcp_reference_pose_in_window"


def run(inputs):
    """Grade one short public aperture window. Pure, deterministic, no side effects."""
    try:
        return _estimate(inputs)
    except Exception as exc:  # never fabricate a grade for an undecodable window
        return {
            "rejection_reason": "aperture_out_of_range",
            "detail": "undecodable window: %r" % (exc,),
        }


def _estimate(inputs):
    window = inputs if isinstance(inputs, dict) else {}
    rejection = _rejection(window)
    if rejection is not None:
        return rejection

    start = [float(value) for value in window["aperture_start_rad"]]
    end = [float(value) for value in window["aperture_end_rad"]]

    loaded = [_loaded(reading) for reading in end]
    shut = [reading <= SHUT_LIMIT for reading in end]
    start_loaded = any(_loaded(reading) for reading in start)

    if loaded[0] and loaded[1]:
        engagement = "engaged_on_part"
    elif loaded[0] or loaded[1]:
        engagement = "one_pad_only"
    elif shut[0] and shut[1]:
        engagement = "empty_closed"
    elif not shut[0] and not shut[1]:
        if start_loaded:
            engagement = "slipping"
        else:
            return {
                "rejection_reason": "no_pad_closure",
                "detail": (
                    "both pads are still parked at the open limit under the recorded command and "
                    "neither was deflected at the window start"
                ),
            }
    else:
        # one pad on its hard stop, the other parked at the open limit, nothing loaded
        engagement = "slipping" if start_loaded else "one_pad_only"

    commanded, uncertainty, commanded_reason = _displacement(window)

    unavailable = {
        "achieved_displacement_m": NAMED_ACHIEVED,
        "displacement_ratio": NAMED_RATIO,
        "joint_rotation_deg": NAMED_ROTATION,
        "hinge_radius_m": NAMED_HINGE,
    }
    if commanded_reason is not None:
        unavailable["commanded_displacement_m"] = commanded_reason

    return {
        "engagement": engagement,
        "aperture_change_rad": [end[0] - start[0], end[1] - start[1]],
        "commanded_displacement_m": commanded,
        "commanded_displacement_uncertainty_m": uncertainty,
        "achieved_displacement_m": None,
        "displacement_ratio": None,
        "joint_rotation_deg": None,
        "unavailable": unavailable,
        "hinge_radius_m": None,
    }


def _loaded(reading):
    """True when the pad holds material: strictly between the closed and open limits."""
    return SHUT_LIMIT < reading < OPEN_LIMIT


def _rejection(window):
    """Ordered rejection ladder: no command, then unreadable apertures, else None."""
    if not isinstance(window.get("motion_command"), dict):
        return {
            "rejection_reason": "no_commanded_motion",
            "detail": "motion_command is null: no commanded motion is attributable to this window",
        }
    for name in ("aperture_start_rad", "aperture_end_rad"):
        readings = window.get(name)
        if not isinstance(readings, (list, tuple)) or len(readings) != 2:
            return {
                "rejection_reason": "aperture_out_of_range",
                "detail": "%s must carry exactly two numbers" % (name,),
            }
        for reading in readings:
            try:
                value = float(reading)
            except (TypeError, ValueError):
                return {
                    "rejection_reason": "aperture_out_of_range",
                    "detail": "%s carries a non-numeric reading" % (name,),
                }
            if not math.isfinite(value) or value < MIN_READING or value > MAX_READING:
                return {
                    "rejection_reason": "aperture_out_of_range",
                    "detail": "%s reading %r is outside the readable range [%r, %r]"
                    % (name, value, MIN_READING, MAX_READING),
                }
    return None


def _triple(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = []
    for item in value:
        try:
            out.append(float(item))
        except (TypeError, ValueError):
            return None
    return out


def _displacement(window):
    """Commanded hand travel from the measured reference pose to the commanded target.

    Presence of the command makes it part of this window, whether its public-call
    gap equals the start gap (command at the window start) or sits strictly inside
    it; the two gaps are never ordered against each other.
    """
    command = window.get("motion_command")
    target = _triple(command.get("target_position_world")) if isinstance(command, dict) else None
    reference = window.get("tcp_reference")
    measured = _triple(reference.get("position_world")) if isinstance(reference, dict) else None
    if target is None or measured is None:
        return None, None, NAMED_COMMANDED
    squares = []
    for axis in range(3):
        delta = target[axis] - measured[axis]
        if not math.isfinite(delta):
            return None, None, NAMED_COMMANDED
        squares.append(delta * delta)
    distance = math.sqrt(sum(squares))
    # stated model: 3 mm reference-tracking term growing at 0.8 % of the commanded travel
    return distance, 0.003 + 0.008 * distance, None

"""Graded pinch / articulated-motion estimator - candidate 1.

One short public window of the left gripper is graded from the pair of
end-of-window per-pad apertures. A command recorded with the same public-call
gap as the start reading is inside the window: gap ordering is never used to
discard a window. Every quantity the window cannot measure is returned as null
together with a named reason, so a null can never be read as a measured zero.
"""

import math

OPEN_LIMIT_RAD = 0.0435        # at or above: pad parked at the open limit (no contact)
CLOSED_LIMIT_RAD = 0.0015      # at or below: pad closed until it met its own hard stop
READABLE_MIN_RAD = -1.0e-4     # published readable aperture range
READABLE_MAX_RAD = 0.05

CLOSED = "closed"
DEFLECTED = "deflected"
OPEN = "open"

REASON_ACHIEVED = "no_post_window_measured_tcp_sample"
REASON_RATIO = "achieved_displacement_not_measured_in_this_window"
REASON_ROTATION = "no_ordered_pair_of_part_observations"
REASON_HINGE = "hinge_lever_arm_not_identifiable_from_one_short_window"
REASON_COMMANDED = "no_measured_tcp_reference_pose_in_window"

# One rule table over the pair of end-of-window pad states (left, right).
_GRADE_BY_PAIR = {
    (DEFLECTED, DEFLECTED): "engaged_on_part",
    (DEFLECTED, CLOSED): "one_pad_only",
    (DEFLECTED, OPEN): "one_pad_only",
    (CLOSED, DEFLECTED): "one_pad_only",
    (OPEN, DEFLECTED): "one_pad_only",
    (CLOSED, CLOSED): "empty_closed",
    (CLOSED, OPEN): "one_pad_only",
    (OPEN, CLOSED): "one_pad_only",
    (OPEN, OPEN): "slipping",
}


def run(inputs):
    """Grade one short public aperture window. Pure, deterministic, no side effects."""
    try:
        return _estimate(inputs)
    except Exception as exc:  # never fabricate a grade for an undecodable window
        return _rejection("aperture_out_of_range", "undecodable window: %r" % (exc,))


def _estimate(inputs):
    window = inputs if isinstance(inputs, dict) else {}
    command = window.get("motion_command")
    if not isinstance(command, dict):
        return _rejection(
            "no_commanded_motion",
            "motion_command is null: no commanded close or pull is attributable to this window",
        )

    start = _numbers(window.get("aperture_start_rad"), 2)
    end = _numbers(window.get("aperture_end_rad"), 2)
    if start is None or end is None:
        return _rejection(
            "aperture_out_of_range",
            "aperture_start_rad and aperture_end_rad must each carry exactly two numbers",
        )
    for reading in (start[0], start[1], end[0], end[1]):
        if not math.isfinite(reading) or reading < READABLE_MIN_RAD or reading > READABLE_MAX_RAD:
            return _rejection(
                "aperture_out_of_range",
                "aperture reading %r rad is outside the readable range [%r, %r]"
                % (reading, READABLE_MIN_RAD, READABLE_MAX_RAD),
            )

    start_deflected = _is_deflected(start[0]) or _is_deflected(start[1])
    pair = (_pad_state(end[0]), _pad_state(end[1]))
    if pair == (OPEN, OPEN) and not start_deflected:
        return _rejection(
            "no_pad_closure",
            "both pads are still parked at the open limit and neither was deflected at the "
            "window start, so the window records no closure and no contact",
        )

    engagement = _GRADE_BY_PAIR[pair]
    commanded, uncertainty, commanded_reason = _commanded_displacement(window, command)

    unavailable = {
        "achieved_displacement_m": REASON_ACHIEVED,
        "displacement_ratio": REASON_RATIO,
        "joint_rotation_deg": REASON_ROTATION,
        "hinge_radius_m": REASON_HINGE,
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


def _pad_state(reading):
    if reading >= OPEN_LIMIT_RAD:
        return OPEN
    if reading <= CLOSED_LIMIT_RAD:
        return CLOSED
    return DEFLECTED


def _is_deflected(reading):
    return CLOSED_LIMIT_RAD < reading < OPEN_LIMIT_RAD


def _commanded_displacement(window, command):
    """Euclidean distance from the measured reference TCP to the commanded target.

    Both poses carry a public-call gap, but the distance is a pure pose difference:
    the command is attributable to the window whether it landed strictly inside it
    or exactly at the window start, so no gap ordering is applied here.
    """
    target = _numbers(command.get("target_position_world"), 3)
    reference = window.get("tcp_reference")
    measured = _numbers(reference.get("position_world"), 3) if isinstance(reference, dict) else None
    if target is None or measured is None:
        return None, None, REASON_COMMANDED
    for value in (target[0], target[1], target[2], measured[0], measured[1], measured[2]):
        if not math.isfinite(value):
            return None, None, REASON_COMMANDED
    squared = 0.0
    for axis in range(3):
        delta = target[axis] - measured[axis]
        squared += delta * delta
    distance = math.sqrt(squared)
    # stated model: 2 mm pose-difference floor plus 0.5 % of the commanded travel
    return distance, 0.002 + 0.005 * distance, None


def _numbers(value, count):
    if not isinstance(value, (list, tuple)) or len(value) != count:
        return None
    out = []
    for item in value:
        try:
            out.append(float(item))
        except (TypeError, ValueError):
            return None
    return out


def _rejection(reason, detail):
    return {"rejection_reason": reason, "detail": detail}

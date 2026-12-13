"""Graded pinch / articulated-motion estimator - candidate 2.

Count-driven classifier over decoded per-pad contact states. The end apertures
are decoded into shut / touch / free and the grade is read off the counts, so a
pad parked at the open limit is decoded as 'no contact on this pad' instead of
an unusable reading. The command is attributed by presence, never by public-call
gap ordering, so a window that begins at the commanded close or pull is decided.
"""

import math

PAD_OPEN_LIMIT_RAD = 0.0435
PAD_SHUT_LIMIT_RAD = 0.0015
APERTURE_FLOOR_RAD = -1.0e-4
APERTURE_CEILING_RAD = 0.05

SHUT = "shut"
TOUCH = "touch"
FREE = "free"

# Quantities this one short window cannot measure, each with its own named reason.
_UNMEASURABLE = (
    ("achieved_displacement_m", "no_second_measured_tcp_sample_in_window"),
    ("displacement_ratio", "achieved_travel_is_not_measured_in_this_window"),
    ("joint_rotation_deg", "no_ordered_pair_of_part_estimates_for_this_window"),
    ("hinge_radius_m", "hinge_lever_arm_is_not_identifiable_from_one_window"),
)

_COMMANDED_REASON = "no_measured_tcp_reference_pose_for_the_commanded_target"


def run(inputs):
    """Grade one short public aperture window. Pure, deterministic, no side effects."""
    try:
        return _estimate(inputs)
    except Exception as exc:  # never fabricate a grade for an undecodable window
        return _reject("aperture_out_of_range", "undecodable window: %r" % (exc,))


def _estimate(inputs):
    window = inputs if isinstance(inputs, dict) else {}
    command = window.get("motion_command")
    if not isinstance(command, dict):
        return _reject(
            "no_commanded_motion",
            "no motion_command is attributable to this window, so no aperture response can be attributed",
        )

    start = _readings(window.get("aperture_start_rad"))
    end = _readings(window.get("aperture_end_rad"))
    problem = _range_problem(start, end)
    if problem is not None:
        return _reject("aperture_out_of_range", problem)

    start_touch = any(_decode(reading) == TOUCH for reading in start)
    end_states = [_decode(reading) for reading in end]
    n_touch = end_states.count(TOUCH)
    n_shut = end_states.count(SHUT)
    n_free = end_states.count(FREE)

    if n_touch == 2:
        engagement = "engaged_on_part"
    elif n_touch == 1:
        engagement = "one_pad_only"
    elif n_shut == 2:
        engagement = "empty_closed"
    elif n_free == 2:
        if start_touch:
            engagement = "slipping"
        else:
            return _reject(
                "no_pad_closure",
                "under the recorded command both pads are still parked at the open limit and "
                "neither was deflected at the window start, so nothing closed",
            )
    else:
        # one pad on its own hard stop, the other still parked: shut on nothing
        engagement = "empty_closed"

    commanded, uncertainty, commanded_reason = _displacement(window, command)

    unavailable = {}
    for name, reason in _UNMEASURABLE:
        unavailable[name] = reason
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


def _decode(reading):
    if reading >= PAD_OPEN_LIMIT_RAD:
        return FREE
    if reading <= PAD_SHUT_LIMIT_RAD:
        return SHUT
    return TOUCH


def _readings(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    out = []
    for item in value:
        try:
            out.append(float(item))
        except (TypeError, ValueError):
            return None
    return out


def _range_problem(start, end):
    if start is None or end is None:
        return "aperture_start_rad and aperture_end_rad must each carry exactly two numbers"
    for reading in start + end:
        if not math.isfinite(reading):
            return "aperture reading %r is not a finite number" % (reading,)
        if reading < APERTURE_FLOOR_RAD or reading > APERTURE_CEILING_RAD:
            return "aperture reading %r rad is outside the readable range [%r, %r]" % (
                reading,
                APERTURE_FLOOR_RAD,
                APERTURE_CEILING_RAD,
            )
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


def _displacement(window, command):
    """Measured-reference to commanded-target distance, independent of gap ordering.

    A command recorded at the window start still belongs to the window, so the
    distance is computed from the poses alone; the two public-call gaps are not
    compared and never gate or null the measurement.
    """
    target = _triple(command.get("target_position_world"))
    reference = window.get("tcp_reference")
    measured = _triple(reference.get("position_world")) if isinstance(reference, dict) else None
    if target is None or measured is None:
        return None, None, _COMMANDED_REASON
    total = 0.0
    for axis in range(3):
        delta = target[axis] - measured[axis]
        if not math.isfinite(delta):
            return None, None, _COMMANDED_REASON
        total += delta * delta
    distance = math.sqrt(total)
    # stated model: one 1 mm endpoint-sample term in quadrature with 1 % of travel
    uncertainty = math.sqrt(0.001 ** 2 + (0.01 * distance) ** 2)
    return distance, uncertainty, None


def _reject(reason, detail):
    return {"rejection_reason": reason, "detail": detail}

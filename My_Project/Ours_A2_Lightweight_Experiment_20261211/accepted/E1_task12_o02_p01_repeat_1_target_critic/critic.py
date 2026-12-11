"""Independent functional critic for the revised graded pinch / articulated estimator.

The independent evidence is the public window itself: the two per-pad aperture
readings with their public-call gaps, the commanded TCP target with its gap, the
measured TCP pose(s) and the single segmented part estimate.  Everything the
consumer branches on is recomputed here from those values, so no candidate output,
self-reported residual or prediction is used as truth.

Truth construction (one decision per window, frozen precedence):

* pad state at a reading: ``open_limit`` at or above 0.040 rad (parked open, no
  part on that pad), ``closed_limit`` at or below 0.002 rad (fully closed,
  nothing between the pads on that side), ``contact`` in between (deflected).
  Every sampled reading is <= 0.0013, >= 0.0439 or inside [0.0022, 0.0372] rad,
  so any closed limit inside (0.0013, 0.0022) and any open limit inside
  (0.0372, 0.0439) decodes every prepared window identically; the constants are
  therefore not fitted to the sample.
* grade precedence: slipping (a pad in contact at the start is parked at the open
  limit at the end, i.e. a released deflection) > engaged_on_part (both pads end
  in contact) > one_pad_only (exactly one pad ends in contact) > empty_closed
  (both pads end at the closed limit) > insufficient_evidence.
* ``not_decided_reason`` is null on a decided grade, ``no_motion_commanded`` when
  no command lies inside the window, and ``no_closure_observed`` when a command
  does lie inside it.  A command whose gap equals the window-start gap lies
  inside the window, so the grade never depends on the command being strictly
  inside.
* measurable distances: commanded = |target - tcp_pre|, achieved =
  |tcp_post - tcp_pre|, residual = |tcp_post - target|.  A quantity is measurable
  only when the window carries every pose it needs; the ratio additionally needs
  a nonzero commanded distance.  The declared window carries at most one part
  estimate and never a commanded/achieved pose pair in the sampled telemetry, so
  the articulated rotation and the hinge radius are not identifiable from it and
  the honest answer is a named unavailability, not a number.
"""

PAD_CLOSED_LIMIT = 0.002   # rad, fully closed pad
PAD_OPEN_LIMIT = 0.040     # rad, pad parked open
APERTURE_MIN = -1.0e-4     # rad, sane mechanical range of a finger joint
APERTURE_MAX = 0.055

QUALITY_SCALARS = (
    "commanded_displacement_m",
    "achieved_displacement_m",
    "target_residual_m",
    "displacement_ratio",
    "joint_rotation_deg",
    "hinge_radius_m",
)
QUALITY_UNCERTAINTY = {
    "commanded_displacement_m": "commanded_displacement_uncertainty_m",
    "achieved_displacement_m": "achieved_displacement_uncertainty_m",
    "target_residual_m": "target_residual_uncertainty_m",
    "displacement_ratio": "displacement_ratio_uncertainty",
    "joint_rotation_deg": "joint_rotation_uncertainty_deg",
}


# --------------------------------------------------------------------------- #
# small numeric helpers
# --------------------------------------------------------------------------- #
def _number(value):
    """Finite real number, else None (bools and strings are not numbers)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    out = []
    for entry in value:
        number = _number(entry)
        if number is None:
            return None
        out.append(number)
    return out


def _pair(value):
    return _vector(value, 2)


def _distance3(first, second):
    total = 0.0
    for a, b in zip(first, second):
        total += (a - b) * (a - b)
    return total ** 0.5


def _pose_position(pose):
    if not isinstance(pose, dict):
        return None
    return _vector(pose.get("position_world"), 3)


def _pose_gap(pose):
    if not isinstance(pose, dict):
        return None
    return _number(pose.get("gap_public_calls"))


def _command_position(command):
    if not isinstance(command, dict):
        return None
    return _vector(command.get("target_position_world"), 3)


# --------------------------------------------------------------------------- #
# independent window truth
# --------------------------------------------------------------------------- #
def pad_state(aperture):
    """Decoded state of one pad at one reading."""
    value = _number(aperture)
    if value is None:
        return None
    if value >= PAD_OPEN_LIMIT:
        return "open_limit"
    if value <= PAD_CLOSED_LIMIT:
        return "closed_limit"
    return "contact"


def window_truth(inputs):
    """Independent decision and measurability of one window, or None."""
    if not isinstance(inputs, dict):
        return None
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return None
    start_gap = _number(inputs.get("aperture_start_gap"))
    end_gap = _number(inputs.get("aperture_end_gap"))
    command = inputs.get("motion_command")
    command_gap = _number(command.get("gap_public_calls")) if isinstance(command, dict) else None
    command_position = _command_position(command)
    pre_position = _pose_position(inputs.get("tcp_pre_command"))
    post_position = _pose_position(inputs.get("tcp_post_command"))

    start_states = [pad_state(value) for value in start]
    end_states = [pad_state(value) for value in end]
    change = [end[index] - start[index] for index in range(2)]

    # A command inside the window: end_gap < command_gap <= start_gap.  The
    # command may sit exactly at the window start (command_gap == start_gap).
    command_inside = False
    if command_gap is not None and start_gap is not None:
        lower = end_gap if end_gap is not None else 0.0
        command_inside = lower < command_gap <= start_gap

    released = any(
        start_states[index] == "contact" and end_states[index] == "open_limit"
        for index in range(2)
    )
    contacts = sum(1 for state in end_states if state == "contact")

    if released:
        grade, reason = "slipping", None
    elif contacts == 2:
        grade, reason = "engaged_on_part", None
    elif contacts == 1:
        grade, reason = "one_pad_only", None
    elif end_states == ["closed_limit", "closed_limit"]:
        grade, reason = "empty_closed", None
    else:
        grade = "insufficient_evidence"
        reason = "no_closure_observed" if command_inside else "no_motion_commanded"

    commanded = None
    achieved = None
    residual = None
    if pre_position is not None and command_position is not None:
        commanded = _distance3(command_position, pre_position)
    if pre_position is not None and post_position is not None:
        achieved = _distance3(post_position, pre_position)
    if post_position is not None and command_position is not None:
        residual = _distance3(post_position, command_position)

    measurable = {
        "commanded_displacement_m": commanded is not None,
        "achieved_displacement_m": achieved is not None,
        "target_residual_m": residual is not None,
        "displacement_ratio": (
            commanded is not None and achieved is not None and commanded > 1.0e-6
        ),
        # One part estimate and at most one measured pose pair cannot identify an
        # articulated angle or a hinge radius, so neither is measurable here.
        "joint_rotation_deg": False,
        "hinge_radius_m": False,
    }

    return {
        "grade": grade,
        "reason": reason,
        "start_states": start_states,
        "end_states": end_states,
        "change": change,
        "command_inside": command_inside,
        "measurable": measurable,
        "commanded_m": commanded,
        "achieved_m": achieved,
        "residual_m": residual,
    }


def in_domain(inputs):
    """True when the window carries two sane, ordered aperture readings."""
    if not isinstance(inputs, dict):
        return False
    for key in ("aperture_start_rad", "aperture_end_rad"):
        pair = _pair(inputs.get(key))
        if pair is None:
            return False
        if any(value < APERTURE_MIN or value > APERTURE_MAX for value in pair):
            return False
    return True


def _finite_or_none(value):
    return _number(value)


# --------------------------------------------------------------------------- #
# quality of one output against the independent truth
# --------------------------------------------------------------------------- #
def measure(output, inputs, parameters):
    """Score one output and its measurements against the window truth."""
    truth = window_truth(inputs)
    if truth is None:
        return None, None
    e_bad_aperture = float(parameters["e_bad_aperture_rad"])
    e_bad_distance = float(parameters["e_bad_distance_m"])

    if not isinstance(output, dict):
        output = {}

    measurements = {}

    # 1. the decision the consumer branches on
    engagement_quality = 1.0 if output.get("engagement") == truth["grade"] else 0.0
    measurements["engagement_quality"] = engagement_quality

    # 2. per-pad decode: the open-limit pad must be decoded, never discarded
    reported_contact = output.get("pad_contact")
    if not isinstance(reported_contact, dict):
        reported_contact = {}
    matched = 0
    for side, index in (("left", 0), ("right", 1)):
        if reported_contact.get(side) == truth["end_states"][index]:
            matched += 1
    pad_contact_quality = matched / 2.0
    measurements["pad_contact_quality"] = pad_contact_quality

    # 3. per-pad measured aperture change (a measured zero is the number 0.0)
    reported_change = output.get("aperture_change_rad")
    if not isinstance(reported_change, dict):
        reported_change = {}
    aperture_error = 0.0
    for side, index in (("left", 0), ("right", 1)):
        value = _number(reported_change.get(side))
        if value is None:
            aperture_error = max(aperture_error, e_bad_aperture)
        else:
            aperture_error = max(aperture_error, abs(value - truth["change"][index]))
    measurements["aperture_change_error_rad"] = aperture_error
    aperture_quality = max(0.0, 1.0 - aperture_error / e_bad_aperture)

    # 4. named reason; null exactly on a decided grade
    reported_reason = output.get("not_decided_reason")
    if isinstance(reported_reason, str) and not reported_reason.strip():
        reported_reason = ""
    reason_quality = 1.0 if reported_reason == truth["reason"] else 0.0
    measurements["not_decided_reason_quality"] = reason_quality

    # 5. commanded-versus-achieved distances: numeric only where measurable
    residual_quality = None
    if truth["measurable"]["target_residual_m"]:
        value = _number(output.get("target_residual_m"))
        if value is None:
            residual_error = e_bad_distance
        else:
            residual_error = abs(value - truth["residual_m"])
        measurements["target_residual_error_m"] = residual_error
        residual_quality = max(0.0, 1.0 - residual_error / e_bad_distance)

    # 6. named unavailability for everything the window cannot measure
    unavailable = output.get("unavailable")
    if not isinstance(unavailable, dict):
        unavailable = {}
    discipline = 1.0
    for name in QUALITY_SCALARS:
        value = output.get(name)
        numeric = _finite_or_none(value)
        named = False
        if name in unavailable:
            text = unavailable.get(name)
            named = isinstance(text, str) and bool(text.strip())
        if truth["measurable"][name]:
            if numeric is None or named:
                discipline = 0.0
            uncertainty_name = QUALITY_UNCERTAINTY.get(name)
            if uncertainty_name is not None:
                uncertainty = _number(output.get(uncertainty_name))
                if uncertainty is None or uncertainty < 0.0:
                    discipline = 0.0
        else:
            if value is not None or not named:
                discipline = 0.0
    for name, text in unavailable.items():
        # a name without a reason, or a name for a measured quantity, is a defect
        if name in QUALITY_SCALARS:
            continue
        discipline = 0.0
    measurements["unavailability_discipline"] = discipline

    components = [engagement_quality, pad_contact_quality, aperture_quality,
                  reason_quality, discipline]
    if residual_quality is not None:
        components.append(residual_quality)
    score = min(components)
    return float(max(0.0, score)), measurements


# --------------------------------------------------------------------------- #
# fixed interfaces
# --------------------------------------------------------------------------- #
def classify_case(case, api):
    inputs = getattr(case, "inputs", None)
    if not isinstance(inputs, dict):
        return {"evaluation_status": "unscorable",
                "reason": "no decoded public window inputs"}
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return {"evaluation_status": "unscorable",
                "reason": "window without two per-pad aperture readings"}
    for value in list(start) + list(end):
        if value < APERTURE_MIN or value > APERTURE_MAX:
            return {"evaluation_status": "expected_rejection",
                    "reason": "per-pad aperture reading outside the mechanical range "
                              "is a contradictory_aperture window, not a gradeable one"}
    start_gap = _number(inputs.get("aperture_start_gap"))
    end_gap = _number(inputs.get("aperture_end_gap"))
    if start_gap is None or start_gap <= (end_gap if end_gap is not None else 0.0):
        return {"evaluation_status": "expected_rejection",
                "reason": "no public-call interval orders the start reading before "
                          "the end reading, so the window has no interval to grade"}
    return {"evaluation_status": "quality",
            "reason": "public window with two ordered per-pad aperture readings, its "
                      "gaps and the commanded/measured pose evidence of the same episode"}


def evaluate(output, case, api):
    inputs = getattr(case, "inputs", None)
    score, measurements = measure(output, inputs, api.parameters)
    if score is None:
        return {"score": 0.0,
                "measurements": {"engagement_quality": 0.0,
                                 "pad_contact_quality": 0.0,
                                 "aperture_change_error_rad": api.parameters["e_bad_aperture_rad"],
                                 "not_decided_reason_quality": 0.0,
                                 "unavailability_discipline": 0.0}}
    return {"score": score, "measurements": measurements}


def check_effect(event, api):
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return {"status": "unknown", "measurements": {},
                "reason": "no output subject to grade"}
    subject = subjects[0]
    output = getattr(subject, "output", None)
    inputs = getattr(subject, "inputs", None)
    score, measurements = measure(output, inputs, api.parameters)
    if score is None:
        return {"status": "unknown", "measurements": {},
                "reason": "subject window carries no decodable aperture pair"}
    threshold = float(api.parameters["effect_min_quality"])
    status = "pass" if score >= threshold else "fail"
    reason = ("one decision from the per-pad aperture response with named "
              "unavailability for the unmeasured quantities"
              if status == "pass" else
              "the returned decision, decode, reason or unavailability disagrees "
              "with the public window")
    return {"status": status, "measurements": measurements, "reason": reason}

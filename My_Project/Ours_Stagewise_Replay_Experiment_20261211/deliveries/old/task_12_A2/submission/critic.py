"""Offline evaluation of the graded pinch / articulated-motion estimator.

The critic measures four independent things on one prepared public window:

1. ``engagement_decision`` - does the reported grade equal the grade that the
   published decision rule gives for the *published* end apertures?  Two pads
   deflected (0.0015 < reading < 0.0435 rad) is engaged_on_part; exactly one
   deflected pad is one_pad_only; both pads at the closed limit and none
   deflected is empty_closed; both pads parked at the open limit with a pad
   deflected at the window start is slipping (contact lost).  The rule is
   applied by this module from the inputs alone, so it never reads a claim of
   the output under test.
2. ``aperture_change_accuracy`` - the reported per-pad aperture change is
   compared with ``end - start`` computed here from the two published readings.
3. ``commanded_displacement_accuracy`` - the reported commanded displacement is
   compared with the Euclidean distance between the published reference TCP
   position and the published commanded target position, which is exactly the
   quantity the frozen output description defines.
4. ``unavailability_discipline`` - achieved displacement, displacement ratio,
   articulated rotation and hinge radius are not measurable from one short
   window (no post-window measured TCP sample, and the prepared windows carry no
   ordered pair of part observations except where declared), so each must be
   null *and* named in ``unavailable``.  Reporting a number there (a fabricated
   measured zero) is the defect this metric exists for and zeroes the metric.

Nothing rewards formatting, length, confidence or a self-claimed residual: only
the four independently measurable components enter the score.
"""

import math

OPEN_LIMIT = 0.0435          # a pad parked here never left its open limit
CLOSED_LIMIT = 0.0015        # mechanical closed limit (aperture noise ~1e-3)
APERTURE_MIN = -1.0e-4       # outside this range the reading is not a joint
APERTURE_MAX = 0.0500

APERTURE_SCALE = 5.0e-3      # rad of error that costs the whole aperture metric
COMMANDED_SCALE = 5.0e-2     # m of error that costs the whole commanded metric
COMMANDED_ATOL = 1.0e-3      # m, slack for any legitimate float transport

GRADES = ("engaged_on_part", "one_pad_only", "empty_closed", "slipping")
REJECTIONS = ("no_commanded_motion", "aperture_out_of_range", "no_pad_closure")
UNMEASURABLE = ("achieved_displacement_m", "displacement_ratio",
                "joint_rotation_deg", "hinge_radius_m")

WEIGHTS = {
    "engagement_decision": 0.45,
    "aperture_change_accuracy": 0.20,
    "commanded_displacement_accuracy": 0.15,
    "unavailability_discipline": 0.20,
}


# --------------------------------------------------------------------------
# plain parsing helpers
# --------------------------------------------------------------------------
def _number(value):
    """Finite float or None; booleans and non-numeric values are not numbers."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _pair(value):
    if isinstance(value, (str, bytes, dict)) or value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 2:
        return None
    left, right = _number(items[0]), _number(items[1])
    if left is None or right is None:
        return None
    return (left, right)


def _triple(value):
    if isinstance(value, (str, bytes, dict)) or value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    out = [_number(item) for item in items]
    return None if any(item is None for item in out) else tuple(out)


def _inputs(case):
    inputs = getattr(case, "inputs", None)
    if inputs is None and isinstance(case, dict):
        inputs = case.get("inputs")
    return inputs if isinstance(inputs, dict) else {}


def _block(inputs, key):
    value = inputs.get(key)
    return value if isinstance(value, dict) else None


def _has_command(inputs):
    command = _block(inputs, "motion_command")
    return command is not None and _triple(command.get("target_position_world")) is not None


def _named(output, key):
    """True when ``key`` carries a nonempty named unavailability reason."""
    reasons = output.get("unavailable")
    if not isinstance(reasons, dict):
        return False
    text = reasons.get(key)
    return isinstance(text, str) and bool(text.strip())


def _pad_state(reading):
    if reading >= OPEN_LIMIT:
        return "open"
    if reading <= CLOSED_LIMIT:
        return "closed"
    return "contact"


def _rotation_measurable(inputs):
    """Articulated rotation needs two ordered part observations in the window."""
    start, end = _block(inputs, "part_start"), _block(inputs, "part_end")
    if start is None or end is None:
        return False
    for block in (start, end):
        if _triple(block.get("center_world")) is None:
            return False
        quaternion = block.get("quaternion_wxyz")
        if not isinstance(quaternion, (list, tuple)) or len(quaternion) != 4:
            return False
        if any(_number(item) is None for item in quaternion):
            return False
    start_gap, end_gap = _number(start.get("gap_public_calls")), _number(end.get("gap_public_calls"))
    if start_gap is None or end_gap is None or start_gap == end_gap:
        return False
    return start_gap > end_gap  # smaller public-call gap is the later observation


# --------------------------------------------------------------------------
# the published decision rule, evaluated from the inputs only
# --------------------------------------------------------------------------
def decision(inputs):
    """(kind, value) for one public window: ('grade', name), ('rejection', reason)
    or ('unscorable', why)."""
    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    if start is None or end is None:
        return ("unscorable", "the window carries no ordered pair of pad apertures")
    if any(value < APERTURE_MIN or value > APERTURE_MAX for value in start + end):
        return ("rejection", "aperture_out_of_range")

    start_state = [_pad_state(value) for value in start]
    end_state = [_pad_state(value) for value in end]
    contact = [state == "contact" for state in end_state]

    if all(contact):
        return ("grade", "engaged_on_part")
    if any(contact):
        return ("grade", "one_pad_only")
    if end_state[0] == "closed" and end_state[1] == "closed":
        return ("grade", "empty_closed")
    if end_state[0] == "open" and end_state[1] == "open":
        if "contact" in start_state:
            return ("grade", "slipping")
        if _has_command(inputs):
            return ("rejection", "no_pad_closure")
        return ("rejection", "no_commanded_motion")
    # one pad at its closed hard stop and the other parked open: the declared
    # rule has no grade for that reading and no evaluation evidence exists.
    return ("unscorable", "asymmetric hard-stop reading, undecided by the declared rule")


# --------------------------------------------------------------------------
# A2 interfaces
# --------------------------------------------------------------------------
def classify_case(case, api=None):
    """Classify one prepared public window without looking at any output."""
    inputs = _inputs(case)
    kind, value = decision(inputs)
    if kind == "grade":
        return {"evaluation_status": "quality",
                "reason": "public end apertures decide the grade " + value
                          + " under the published rule"}
    if kind == "rejection":
        return {"evaluation_status": "expected_rejection",
                "reason": "the declared contract refuses this window: " + value}
    return {"evaluation_status": "unscorable", "reason": value}


def evaluate(output, case, api=None):
    from critic_math import score_result

    inputs = _inputs(case)
    kind, expected = decision(inputs)
    data = output if isinstance(output, dict) else {}
    measurements = {name: 0.0 for name in WEIGHTS}

    if kind != "grade":
        return score_result(0.0, measurements=measurements)

    # A legal rejection on a decidable window is the consumer-visible defect the
    # revision must remove; it earns nothing on any component.
    if "engagement" not in data or "rejection_reason" in data:
        return score_result(0.0, measurements=measurements)

    grade = data.get("engagement")
    measurements["engagement_decision"] = 1.0 if grade == expected else 0.0

    start = _pair(inputs.get("aperture_start_rad"))
    end = _pair(inputs.get("aperture_end_rad"))
    reported = _pair(data.get("aperture_change_rad"))
    if reported is not None and start is not None and end is not None:
        error = max(abs(reported[0] - (end[0] - start[0])),
                    abs(reported[1] - (end[1] - start[1])))
        measurements["aperture_change_accuracy"] = max(
            0.0, min(1.0, 1.0 - error / APERTURE_SCALE))

    reference = _block(inputs, "tcp_reference")
    command = _block(inputs, "motion_command")
    ref_position = _triple(reference.get("position_world")) if reference else None
    target = _triple(command.get("target_position_world")) if command else None
    if ref_position is not None and target is not None:
        from critic_math import distance3
        wanted = distance3(ref_position, target)
        reported = _number(data.get("commanded_displacement_m"))
        if reported is None:
            accuracy = 0.0
        else:
            error = abs(reported - wanted)
            accuracy = 1.0 if error <= COMMANDED_ATOL else max(
                0.0, min(1.0, 1.0 - error / COMMANDED_SCALE))
        uncertainty = _number(data.get("commanded_displacement_uncertainty_m"))
        if uncertainty is None or uncertainty < 0.0:
            accuracy *= 0.5   # a measurement without its declared uncertainty
        measurements["commanded_displacement_accuracy"] = accuracy

    measurable = {
        "achieved_displacement_m": False,   # no post-window measured TCP sample
        "displacement_ratio": False,        # requires an achieved displacement
        "joint_rotation_deg": _rotation_measurable(inputs),
        "hinge_radius_m": False,            # not identifiable from one short window
    }
    credited, fabricated = 0, False
    for key in UNMEASURABLE:
        value = _number(data.get(key))
        if measurable[key]:
            if value is not None and not _named(data, key):
                credited += 1
        elif value is not None:
            fabricated = True               # a number where nothing was measured
        elif _named(data, key):
            credited += 1
    discipline = 0.0 if fabricated else credited / float(len(UNMEASURABLE))
    for key in ("commanded_displacement_m",) + UNMEASURABLE:
        if _number(data.get(key)) is not None and _named(data, key):
            discipline *= 0.5              # a number is not also an absence
            break
    measurements["unavailability_discipline"] = discipline

    score = sum(WEIGHTS[name] * measurements[name] for name in WEIGHTS)
    return score_result(score, measurements=measurements)


def _legal_output(output):
    """Schema-legal published output: a decided grade or a declared rejection."""
    if not isinstance(output, dict):
        return False
    if "engagement" in output:
        return (output.get("engagement") in GRADES
                and _pair(output.get("aperture_change_rad")) is not None
                and isinstance(output.get("unavailable"), dict))
    reason = output.get("rejection_reason")
    return (reason in REJECTIONS and isinstance(output.get("detail"), str)
            and bool(output["detail"].strip()))


def check_effect(event, api=None):
    """output_quality / subject_output_available: did the subject answer legally?

    The declared checkpoint is availability of the subject output, not task success:
    this module reports pass only when every subject exposes a schema-legal published
    output (a decided grade with its per-pad response, or one of the declared refusal
    reasons) and fail when a subject returned nothing usable.  A functional score is
    not re-derived here, and a checkpoint that was never reached is unknown.
    """
    from critic_math import effect_result

    checkpoint = getattr(event, "checkpoint", None)
    if isinstance(checkpoint, dict) and checkpoint.get("reached") is False:
        return effect_result("unknown", measurements={},
                             reason="the output-availability checkpoint was not reached, "
                                    "so no subject output exists to judge")
    subjects = getattr(event, "subjects", None) or []
    if not isinstance(subjects, (list, tuple)) or not subjects:
        return effect_result("unknown", measurements={},
                             reason="the event carries no subject whose output could be judged")
    legal = 0
    for subject in subjects:
        output = subject.get("output") if isinstance(subject, dict) else getattr(subject, "output", None)
        if _legal_output(output):
            legal += 1
    available = 1.0 if legal == len(subjects) else 0.0
    if legal == len(subjects):
        return effect_result("pass", measurements={"subject_output_available": available},
                             reason="every subject returned a schema-legal grade or declared refusal")
    return effect_result("fail", measurements={"subject_output_available": available},
                         reason="%d of %d subjects returned no schema-legal grade or declared refusal"
                                % (len(subjects) - legal, len(subjects)))

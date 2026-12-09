"""Independent evaluation of the pad-bar pinch and retention decision.

The expected decision is derived here from the case's own public inputs -- the
measured 20D joint state and the caller-declared finger model -- under the rule
declared by the frozen target.  Nothing is read from the candidate output to
build the answer, and no candidate code is imported.  The declared necessary
gates (aperture echo, span echo, internal usability) only decide READY; the
comparative score comes from the state, side and correction matches, so a legal
but wrong decision can never be READY-equivalent to the analytic decision.

Scope: this evaluates one decision over public telemetry.  It does not observe
the door, the bar, slip, hinge motion or task success.
"""
import math

from critic_math import effect_result, score_result

SEATED = "seated_bilateral"
OFF_CENTRE = "off_centre"
SINGLE_PAD = "single_pad"
CLOSED_EMPTY = "closed_empty"
NOT_SEATED_WIDE = "pads_not_seated_wide"
SIDE_STATES = (OFF_CENTRE, SINGLE_PAD)
NO_SIDE_STATES = (CLOSED_EMPTY, NOT_SEATED_WIDE)
JOINT_COUNT = 20
LEFT_INDEX = 16
RIGHT_INDEX = 17
MODEL_FIELDS = ("finger_contact_epsilon_rad", "finger_open_limit_rad",
                "tight_pad_limit_rad", "pad_span_tolerance_rad")


def _field(container, name):
    if isinstance(container, dict):
        return container.get(name)
    return getattr(container, name, None)


def _real(value):
    """A finite real number as float, or None.  Booleans are not numbers here."""
    if type(value) not in (int, float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _finite_vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return None
    numbers = []
    for item in value:
        number = _real(item)
        if number is None:
            return None
        numbers.append(number)
    return numbers


def _inputs(case):
    value = _field(case, "inputs")
    return value if isinstance(value, dict) else None


def _measured_pair(inputs):
    joints = _finite_vector(inputs.get("joint_positions_20"), JOINT_COUNT)
    if joints is None:
        return None
    return joints[LEFT_INDEX], joints[RIGHT_INDEX]


def _finger_model(inputs):
    model = {}
    for name in MODEL_FIELDS:
        number = _real(inputs.get(name))
        if number is None:
            return None
        model[name] = number
    return model


def _model_usable(model):
    epsilon = model["finger_contact_epsilon_rad"]
    open_limit = model["finger_open_limit_rad"]
    tight = model["tight_pad_limit_rad"]
    tolerance = model["pad_span_tolerance_rad"]
    return 0.0 < epsilon < tight < open_limit and tolerance > 0.0


def _decision(left, right, model):
    """The declared priority rule over the measured pair; limits are inclusive."""
    epsilon = model["finger_contact_epsilon_rad"]
    tight = model["tight_pad_limit_rad"]
    tolerance = model["pad_span_tolerance_rad"]
    widest, narrowest = max(left, right), min(left, right)
    if widest > tight:
        state = NOT_SEATED_WIDE
    elif widest <= epsilon:
        state = CLOSED_EMPTY
    elif narrowest <= epsilon:
        state = SINGLE_PAD
    elif abs(left - right) <= tolerance:
        state = SEATED
    else:
        state = OFF_CENTRE
    if state == SEATED:
        side, correction = "centre", "hold"
    elif state in SIDE_STATES:
        side, correction = ("left" if left > right else "right"), "shift_lateral"
    else:
        side, correction = "unknown", "deepen"
    return dict(pinch_state=state, retain=state == SEATED, bar_side=side,
                correction=correction, pad_apertures_rad=[left, right],
                pad_span_rad=abs(left - right))


def _usable(output):
    """Declared per-state usability of the output's own fields, independent of truth."""
    retain = _field(output, "retain")
    state = _field(output, "pinch_state")
    side = _field(output, "bar_side")
    correction = _field(output, "correction")
    if type(retain) is not bool:
        return 0.0
    if state == SEATED:
        usable = retain is True and side == "centre" and correction == "hold"
    elif state in SIDE_STATES:
        usable = retain is False and side in ("left", "right") and correction == "shift_lateral"
    elif state in NO_SIDE_STATES:
        usable = retain is False and side == "unknown" and correction == "deepen"
    else:
        usable = False
    return 1.0 if usable else 0.0


def _aperture_error(reported, pair):
    values = _finite_vector(reported, 2)
    if values is None:
        return None
    return max(abs(values[0] - pair[0]), abs(values[1] - pair[1]))


def _rejection_branch(output):
    return (isinstance(output, dict) and output.get("rejected") is True
            and isinstance(output.get("reason"), str) and bool(output["reason"].strip()))


def classify_case(case, api):
    inputs = _inputs(case)
    if inputs is None:
        return {"evaluation_status": "unscorable",
                "reason": "case carries no decoded public inputs"}
    joints = inputs.get("joint_positions_20")
    if joints is None:
        return {"evaluation_status": "unscorable",
                "reason": "joint read missing: no measured pad pair exists for this capture"}
    if _finite_vector(joints, JOINT_COUNT) is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "joint state is not a finite 20-number vector, so the declared rejection applies"}
    model = _finger_model(inputs)
    if model is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "finger model constants are not finite numbers, so the declared rejection applies"}
    if not _model_usable(model):
        return {"evaluation_status": "expected_rejection",
                "reason": "declared finger model is degenerate (needs 0 < epsilon < tight < open limit and a positive span tolerance)"}
    return {"evaluation_status": "quality",
            "reason": "measured 20D joint state and a usable declared finger model are available"}


def evaluate(output, case, api):
    tolerance = api.parameters["echo_tolerance_rad"]
    weight_state = api.parameters["score_weight_state"]
    weight_side = api.parameters["score_weight_side"]
    weight_correction = api.parameters["score_weight_correction"]
    status = classify_case(case, api)["evaluation_status"]
    if status == "unscorable":
        # A missing measurement is not a declared telemetry rejection: no answer,
        # neither a decision nor a rejected branch, can earn credit here.
        return score_result(0.0, False, {})
    if status == "expected_rejection":
        matched = 1.0 if _rejection_branch(output) else 0.0
        return score_result(matched, False, {"contract_rejection_match": matched})
    inputs = _inputs(case)
    pair = _measured_pair(inputs)
    truth = _decision(pair[0], pair[1], _finger_model(inputs))
    if not isinstance(output, dict) or _rejection_branch(output):
        # A declared rejection on a case that carries a usable measurement answers
        # no decision at all: no gate can pass and no comparative credit is given.
        return score_result(0.0, False, {})
    measurements = {}
    aperture_error = _aperture_error(output.get("pad_apertures_rad"), pair)
    span_error = None
    reported_span = _real(output.get("pad_span_rad"))
    if reported_span is not None:
        span_error = abs(reported_span - truth["pad_span_rad"])
    if aperture_error is not None:
        measurements["aperture_echo_error_rad"] = aperture_error
    if span_error is not None:
        measurements["pad_span_echo_error_rad"] = span_error
    aperture_ok = 1.0 if aperture_error is not None and aperture_error <= tolerance else 0.0
    span_ok = 1.0 if span_error is not None and span_error <= tolerance else 0.0
    usable = _usable(output)
    state_match = 1.0 if output.get("pinch_state") == truth["pinch_state"] else 0.0
    side_match = 1.0 if output.get("bar_side") == truth["bar_side"] else 0.0
    correction_match = 1.0 if output.get("correction") == truth["correction"] else 0.0
    measurements["aperture_echo_ok"] = aperture_ok
    measurements["span_echo_ok"] = span_ok
    measurements["retain_consistent"] = usable
    measurements["pinch_state_match"] = state_match
    measurements["bar_side_match"] = side_match
    measurements["correction_match"] = correction_match
    ready = aperture_ok == 1.0 and span_ok == 1.0 and usable == 1.0
    score = (weight_state * state_match + weight_side * side_match
             + weight_correction * correction_match)
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if _field(event, "goal_kind") != "output_quality":
        return effect_result("unknown", reason="this critic implements only the declared output-quality checkpoint")
    checkpoint = _field(event, "checkpoint")
    if _field(checkpoint, "reached") is not True:
        return effect_result("unknown", reason="declared checkpoint was not reached, so no output evidence exists")
    subjects = _field(event, "subjects") or []
    if not subjects:
        return effect_result("unknown", reason="no subject output is attached to this checkpoint")
    subject = subjects[0]
    inputs = _field(subject, "inputs")
    output = _field(subject, "output")
    if not isinstance(inputs, dict):
        return effect_result("unknown", reason="the checkpoint subject carries no decoded public inputs")
    status = classify_case({"inputs": inputs}, api)["evaluation_status"]
    measurements = {}
    if status == "unscorable":
        return effect_result("unknown", reason="joint measurement missing at this checkpoint; no pad pair to decide")
    if status == "expected_rejection":
        matched = 1.0 if _rejection_branch(output) else 0.0
        measurements["contract_rejection_match"] = matched
        return effect_result("pass" if matched == 1.0 else "fail", measurements,
                             "declared telemetry rejection required by the input contract")
    result = evaluate(output, {"inputs": inputs}, api)
    measurements = result["measurements"]
    accepted = result["ready"] is True and result["score"] >= 1.0
    return effect_result("pass" if accepted else "fail", measurements,
                         "one usable decision equal to the analytic pad-bar rule at the output-quality checkpoint; "
                         "this does not observe the door, bar retention or task success")

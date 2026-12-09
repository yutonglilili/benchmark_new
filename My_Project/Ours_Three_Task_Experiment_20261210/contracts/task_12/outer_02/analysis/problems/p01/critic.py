"""Independent evaluation of the pre-pull pinch decision on a recorded close attempt.

The critic recomputes everything from the frozen public inputs, never from the
candidate's own claims:

* the two measured pad apertures are joint entries 16 (left) and 17 (right) of the
  recorded 20D state; the declared finger model (contact floor / open limit) and the
  two caller-declared usability limits (tight-pad limit / span tolerance) come from
  the same case inputs;
* the grip state, the stopped-pad count, the required action and the trust rule are
  derived by hand from that model, and each is compared with the candidate field;
* a commit is admissible only when the pair really is usable, which is expressed as
  a signed excess beyond the two declared limits, so a commit exactly on an inclusive
  limit is admissible and any commit past either limit is a hard failure.

READY means only this declared decision capability holds for the evaluated close
attempt: correct pad geometry classification, correct action and a correct trust
flag.  It says nothing about slip, target identity, hinge motion or whether a
committed pull actually opens the door; those remain outside this critic.

No Python default thresholds: the analytic echo tolerance is read from
``api.parameters``.  No reference profiles are used, so nothing here depends on
private evidence.
"""
import math

from critic_math import effect_result, score_result

JOINT_COUNT = 20
LEFT_FINGER_INDEX = 16
RIGHT_FINGER_INDEX = 17


def _field(value, name, default=None):
    """Read one field from a decoded object or a simple attribute holder."""
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _flag(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    return None


def _vector(value):
    if value is None or isinstance(value, (str, bytes, dict)):
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != JOINT_COUNT:
        return None
    numbers = [_number(item) for item in items]
    if any(item is None for item in numbers):
        return None
    return numbers


def _model(inputs):
    """Interpretable finger model and pads, or None when telemetry is unusable."""
    if inputs is None:
        return None
    joints = _vector(_field(inputs, "joint_positions_20"))
    if joints is None:
        return None
    epsilon = _number(_field(inputs, "finger_contact_epsilon_rad"))
    limit = _number(_field(inputs, "finger_open_limit_rad"))
    tight = _number(_field(inputs, "tight_pad_limit_rad"))
    span_tolerance = _number(_field(inputs, "pad_span_tolerance_rad"))
    if epsilon is None or epsilon <= 0.0:
        return None
    if limit is None or limit <= 0.0 or not epsilon < limit:
        return None
    if tight is None or tight <= 0.0 or not tight < limit:
        return None
    if span_tolerance is None or span_tolerance <= 0.0:
        return None
    if _flag(_field(inputs, "close_command_contact")) is None:
        return None
    in_hand = _flag(_field(inputs, "in_hand_reported"))
    if in_hand is None:
        return None
    return dict(left=joints[LEFT_FINGER_INDEX], right=joints[RIGHT_FINGER_INDEX],
                epsilon=epsilon, limit=limit, tight=tight,
                span_tolerance=span_tolerance, in_hand=in_hand)


def _reference_decision(model):
    left, right = model["left"], model["right"]
    epsilon, limit = model["epsilon"], model["limit"]
    tight, span_tolerance = model["tight"], model["span_tolerance"]

    def in_band(aperture):
        return epsilon < aperture < limit

    left_stopped, right_stopped = in_band(left), in_band(right)
    stopped = int(left_stopped) + int(right_stopped)
    lo, hi = (left, right) if left <= right else (right, left)
    if lo >= limit:
        state = "open"
    elif lo > epsilon and hi < limit:
        state = "bilateral"
    elif (epsilon < hi < limit and lo <= epsilon) or (epsilon < lo < limit and hi >= limit):
        state = "unilateral"
    else:
        state = "empty"
    span = abs(left - right)
    if stopped == 2 and hi <= tight and span <= span_tolerance:
        action = "commit"
    elif stopped >= 1:
        action = "reseat"
    else:
        action = "abandon"
    trustworthy = (not model["in_hand"]) or stopped == 2
    return dict(state=state, stopped=stopped, action=action, trustworthy=trustworthy,
                span=span, lo=lo, hi=hi)


def _measure(output, model, parameters):
    """Full independent measurement set, or None for an unusable normal output."""
    echo_tolerance = parameters["aperture_echo_tolerance_rad"]
    reference = _reference_decision(model)
    if not isinstance(output, dict):
        return None
    reported = _field(output, "pad_apertures_rad")
    if isinstance(reported, (str, bytes, dict)):
        return None
    try:
        reported = list(reported)
    except TypeError:
        return None
    if len(reported) != 2:
        return None
    left, right = _number(reported[0]), _number(reported[1])
    if left is None or right is None:
        return None
    count = _number(_field(output, "pinch_sides"))
    if count is None:
        return None
    action = _field(output, "action")
    state = _field(output, "grip_state")
    reported_trust = _flag(_field(output, "hand_report_trustworthy"))

    aperture_error = max(abs(left - model["left"]), abs(right - model["right"]))
    pinch_count_error = abs(count - reference["stopped"])
    grip_state_mismatch = 0.0 if state == reference["state"] else 1.0
    decision_mismatch = 0.0 if action == reference["action"] else 1.0
    hand_report_mismatch = 0.0 if reported_trust is not None and reported_trust == reference["trustworthy"] else 1.0
    if action == "commit":
        commit_excess = max(reference["hi"] - model["tight"], reference["span"] - model["span_tolerance"])
    else:
        commit_excess = 0.0

    measurements = {
        "pad_aperture_error_rad": float(aperture_error),
        "pinch_count_error": float(pinch_count_error),
        "grip_state_mismatch": float(grip_state_mismatch),
        "decision_mismatch": float(decision_mismatch),
        "commit_excess_rad": float(commit_excess),
        "hand_report_mismatch": float(hand_report_mismatch),
    }
    if reference["stopped"] == 2:
        measurements["pinch_tightness_rad"] = float(model["tight"] - reference["hi"])
    gates_pass = (aperture_error <= echo_tolerance
                  and pinch_count_error == 0.0
                  and grip_state_mismatch == 0.0
                  and decision_mismatch == 0.0
                  and commit_excess <= 0.0
                  and hand_report_mismatch == 0.0)
    penalty = (aperture_error / echo_tolerance + pinch_count_error + grip_state_mismatch
               + decision_mismatch + hand_report_mismatch
               + max(0.0, commit_excess) / model["span_tolerance"])
    return dict(reference=reference, measurements=measurements,
                ready=bool(gates_pass), penalty=float(penalty))


def _is_rejection(output):
    return isinstance(output, dict) and "rejected" in output


def _rejection_supported(output):
    return (_is_rejection(output)
            and output.get("rejected") is True
            and isinstance(output.get("reason"), str) and output["reason"].strip())


def classify_case(case, api):
    """Interpretable recorded telemetry is a quality case; unusable telemetry expects a rejection."""
    inputs = _field(case, "inputs")
    if _model(inputs) is None:
        return {"evaluation_status": "expected_rejection",
                "reason": "the recorded inputs carry no interpretable finger model and pad pair, so only a declared rejection is supportable"}
    return {"evaluation_status": "quality",
            "reason": "the recorded inputs carry a complete 20D joint state, a consistent finger model, explicit usability limits and boolean close/in-hand reports"}


def evaluate(output, case, api):
    inputs = _field(case, "inputs")
    model = _model(inputs)
    if model is None:
        if _rejection_supported(output):
            return score_result(1.0, False, {"rejection_correct": 1.0})
        return score_result(0.0, False, {"rejection_correct": 0.0})
    if _is_rejection(output):
        return score_result(0.0, False, {"rejection_correct": 0.0})
    measured = _measure(output, model, api.parameters)
    if measured is None:
        return score_result(0.0, False, {})
    return score_result(1.0 / (1.0 + measured["penalty"]), measured["ready"], measured["measurements"])


def check_effect(event, api):
    goal_kind = _field(event, "goal_kind")
    if goal_kind != "output_quality":
        return effect_result("unknown", reason="only the declared output_quality checkpoint is supported")
    checkpoint = _field(event, "checkpoint")
    if _field(checkpoint, "reached") is not True:
        return effect_result("unknown", reason="the output checkpoint was not reached, so no evidence exists")
    subjects = _field(event, "subjects") or []
    if len(subjects) != 1:
        return effect_result("unknown", reason="exactly one measured output subject is expected")
    subject = subjects[0]
    inputs, output = _field(subject, "inputs"), _field(subject, "output")
    model = _model(inputs)
    if model is None:
        if _rejection_supported(output):
            return effect_result("pass", {"rejection_correct": 1.0},
                                 "uninterpretable telemetry was declared rejected, not decided")
        return effect_result("fail", {"rejection_correct": 0.0},
                             "uninterpretable telemetry was not declared rejected")
    if _is_rejection(output):
        return effect_result("fail", {"rejection_correct": 0.0},
                             "interpretable telemetry was rejected instead of decided")
    measured = _measure(output, model, api.parameters)
    if measured is None:
        return effect_result("unknown", reason="the supplied output cannot be measured against the recorded pads")
    status = "pass" if measured["ready"] else "fail"
    return effect_result(status, measured["measurements"],
                         "same independent pad-geometry decision as evaluate")

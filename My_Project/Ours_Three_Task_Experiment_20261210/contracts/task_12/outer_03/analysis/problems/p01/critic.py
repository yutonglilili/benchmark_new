"""Evaluate one attributed pinch-close decision against the measured public evidence.

The critic never trusts the candidate's own geometry claims: the two necessary
commit gates are computed from the MEASURED pad pair of the input joint read, so a
candidate cannot invent a favourable aperture.  ``decision_agreement`` compares all
six declared decision fields against an independent recomputation of the declared
decision function from the measured pair, the two recorded boolean reports and the
caller-declared finger model.  No robot call, no private reference.
"""
import math

from critic_math import effect_result, score_result

LEFT_APERTURE_INDEX = 16
RIGHT_APERTURE_INDEX = 17
JOINT_COUNT = 20
APERTURE_ATOL = 1e-9

ACTIONS = ("commit", "reseat", "abandon")
GRIP_STATES = ("bilateral", "unilateral", "open", "empty")
ATTRIBUTIONS = ("none", "wide_pair", "asymmetric_pair", "unilateral_miss",
                "slipped_past", "unattributed_contact", "no_object")
GATE_NAMES = ("pad_measurement_error_rad", "commit_span_margin_rad",
              "commit_tight_margin_rad")


class DecisionError(ValueError):
    """The candidate output is not interpretable under the declared contract."""


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DecisionError("field " + name + " is not a real number")
    out = float(value)
    if not math.isfinite(out):
        raise DecisionError("field " + name + " is not finite")
    return out


def _flag(value, name):
    if not isinstance(value, bool):
        raise DecisionError("field " + name + " is not a boolean report")
    return value


def _measured_pair(inputs):
    if not isinstance(inputs, dict):
        raise DecisionError("case inputs are not an object")
    joints = inputs.get("joint_positions_20")
    if not isinstance(joints, (list, tuple)) or len(joints) != JOINT_COUNT:
        raise DecisionError("joint_positions_20 is not the 20D Lift2 state")
    left = _number(joints[LEFT_APERTURE_INDEX], "joint_positions_20[16]")
    right = _number(joints[RIGHT_APERTURE_INDEX], "joint_positions_20[17]")
    return left, right


def _model(inputs):
    epsilon = _number(inputs.get("finger_contact_epsilon_rad"), "finger_contact_epsilon_rad")
    open_limit = _number(inputs.get("finger_open_limit_rad"), "finger_open_limit_rad")
    tight = _number(inputs.get("tight_pad_limit_rad"), "tight_pad_limit_rad")
    span = _number(inputs.get("pad_span_tolerance_rad"), "pad_span_tolerance_rad")
    if not 0.0 < epsilon < open_limit:
        raise DecisionError("degenerate finger model: no contact band")
    if not tight < open_limit:
        raise DecisionError("degenerate finger model: tight limit is not below the open limit")
    if not span > 0.0:
        raise DecisionError("pad_span_tolerance_rad is not positive")
    contact = _flag(inputs.get("close_command_contact"), "close_command_contact")
    in_hand = _flag(inputs.get("in_hand_reported"), "in_hand_reported")
    return epsilon, open_limit, tight, span, contact, in_hand


def reference_decision(inputs):
    """The declared decision function, recomputed from public measurements only."""
    left, right = _measured_pair(inputs)
    epsilon, open_limit, tight, span, contact, in_hand = _model(inputs)
    widest = left if left >= right else right
    narrowest = right if left >= right else left
    span_abs = left - right if left >= right else right - left

    stopped_left = epsilon < left < open_limit
    stopped_right = epsilon < right < open_limit
    stopped = int(stopped_left) + int(stopped_right)
    both_closed = left <= epsilon and right <= epsilon
    both_open = left >= open_limit and right >= open_limit

    if stopped == 2:
        grip_state = "bilateral"
    elif stopped == 1:
        grip_state = "unilateral"
    elif both_open:
        grip_state = "open"
    else:
        grip_state = "empty"

    tight_margin = tight - widest
    span_margin = span - span_abs

    if stopped == 2 and tight_margin >= 0.0 and span_margin >= 0.0:
        action, attribution = "commit", "none"
    elif stopped == 2 and tight_margin < 0.0:
        action, attribution = "reseat", "wide_pair"
    elif stopped == 2:
        action, attribution = "reseat", "asymmetric_pair"
    elif stopped == 1:
        action, attribution = "reseat", "unilateral_miss"
    elif both_closed:
        action, attribution = ("reseat", "slipped_past") if contact else ("abandon", "no_object")
    elif contact or in_hand:
        action, attribution = "reseat", "unattributed_contact"
    else:
        action, attribution = "abandon", "no_object"

    trustworthy = not (in_hand and stopped == 0 and not contact)
    return {
        "action": action,
        "grip_state": grip_state,
        "pinch_sides": stopped,
        "pad_apertures_rad": [left, right],
        "hand_report_trustworthy": trustworthy,
        "failure_attribution": attribution,
        "widest_rad": widest,
        "narrowest_rad": narrowest,
        "span_abs_rad": span_abs,
        "tight_margin_rad": tight_margin,
        "span_margin_rad": span_margin,
    }


def _normal_fields(output):
    """Strict structural reading of the declared normal branch."""
    if not isinstance(output, dict):
        raise DecisionError("output is not an object")
    required = ("action", "grip_state", "pinch_sides", "pad_apertures_rad",
                "hand_report_trustworthy", "failure_attribution")
    missing = [name for name in required if name not in output]
    if missing:
        raise DecisionError("output lacks declared fields: " + ", ".join(missing))
    extra = set(output) - set(required)
    if extra:
        raise DecisionError("output has undeclared fields: " + ", ".join(sorted(extra)))
    if output["action"] not in ACTIONS:
        raise DecisionError("action is not a declared label")
    if output["grip_state"] not in GRIP_STATES:
        raise DecisionError("grip_state is not a declared label")
    if output["failure_attribution"] not in ATTRIBUTIONS:
        raise DecisionError("failure_attribution is not a declared label")
    sides = output["pinch_sides"]
    if isinstance(sides, bool) or not isinstance(sides, int) or not 0 <= sides <= 2:
        raise DecisionError("pinch_sides is not an integer in 0..2")
    if not isinstance(output["hand_report_trustworthy"], bool):
        raise DecisionError("hand_report_trustworthy is not a boolean")
    apertures = output["pad_apertures_rad"]
    if isinstance(apertures, (str, bytes)) or not isinstance(apertures, (list, tuple)) \
            or len(apertures) != 2:
        raise DecisionError("pad_apertures_rad is not a pair")
    return [_number(apertures[0], "pad_apertures_rad[0]"),
            _number(apertures[1], "pad_apertures_rad[1]")]


def _is_rejection(output):
    return isinstance(output, dict) and output.get("rejected") is True


def _measure(output, inputs):
    """Declared measurements for one normal-branch output."""
    left, right = _measured_pair(inputs)
    reference = reference_decision(inputs)
    reported = _normal_fields(output)
    measurement_error = max(abs(reported[0] - left), abs(reported[1] - right))
    if output["action"] == "commit":
        span_margin = reference["span_margin_rad"]
        tight_margin = reference["tight_margin_rad"]
    else:
        span_margin = 0.0
        tight_margin = 0.0
    agreement = 1.0 if (
        output["action"] == reference["action"]
        and output["grip_state"] == reference["grip_state"]
        and output["pinch_sides"] == reference["pinch_sides"]
        and output["hand_report_trustworthy"] == reference["hand_report_trustworthy"]
        and output["failure_attribution"] == reference["failure_attribution"]
        and abs(reported[0] - left) <= APERTURE_ATOL
        and abs(reported[1] - right) <= APERTURE_ATOL
    ) else 0.0
    return {
        "pad_measurement_error_rad": measurement_error,
        "commit_span_margin_rad": span_margin,
        "commit_tight_margin_rad": tight_margin,
        "decision_agreement": agreement,
        "pad_span_abs_rad": reference["span_abs_rad"],
        "pad_pair_widest_rad": reference["widest_rad"],
    }


GATE_RULES = (
    ("pad_measurement_error_rad", "le", 0.0),
    ("commit_span_margin_rad", "ge", 0.0),
    ("commit_tight_margin_rad", "ge", 0.0),
)


def _gates_pass(measurements):
    """Every declared necessary gate must hold under its own operator."""
    for name, operator, threshold in GATE_RULES:
        value = measurements.get(name)
        if value is None or not math.isfinite(value):
            return False
        if operator == "le" and not value <= threshold:
            return False
        if operator == "ge" and not value >= threshold:
            return False
    return True


def classify_case(case, api):
    inputs = getattr(case, "inputs", None) if not isinstance(case, dict) else case.get("inputs")
    try:
        _measured_pair(inputs)
        _model(inputs)
    except DecisionError as exc:
        return {"evaluation_status": "unscorable", "reason": str(exc)}
    return {"evaluation_status": "quality", "reason": "measured pad pair and the two contact reports are available"}


def evaluate(output, case, api):
    inputs = case.inputs if not isinstance(case, dict) else case["inputs"]
    if _is_rejection(output):
        reason = output.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise DecisionError("rejection branch requires a nonempty reason")
        # A rejection carries no label and no measured geometry: the necessary
        # gates stay unmeasured, so it can never be promoted to an accepted commit.
        return score_result(0.0, False, {})
    measurements = _measure(output, inputs)
    return score_result(measurements["decision_agreement"], _gates_pass(measurements), measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        return effect_result("unknown", reason="this capability declares only an output-quality checkpoint")
    subject = event.subjects[0]
    try:
        measurements = _measure(subject.output, subject.inputs)
    except DecisionError as exc:
        return effect_result("unknown", reason="uninterpretable output: " + str(exc))
    passed = _gates_pass(measurements) and measurements["decision_agreement"] == 1.0
    return effect_result("pass" if passed else "fail", measurements,
                         "same measured decision check as evaluate")

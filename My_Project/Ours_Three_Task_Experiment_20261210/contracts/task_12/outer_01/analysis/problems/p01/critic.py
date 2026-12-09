"""Independent evaluator for the pinch-commit decision capability.

The expected pad telemetry is derived only from the recorded public joint state
plus the frozen finger-model constants declared in api.parameters.  Nothing the
candidate reports is used to define its own expected answer, and no threshold is
written into Python: every literal comes from the declared critic parameters.

Necessary gates: the reported pinch count matches the recorded pads, a commit is
never returned with fewer than two pads stopped, and the reported pad apertures
stay within half the contact floor of the recorded joints.  Ranking metrics score
the grip-state label, the action alignment and the trust flag; they never reject.
"""

import math

from critic_math import effect_result, score_result

ACTIONS = ("commit", "reseat", "abandon")
STATES = ("open", "empty", "unilateral", "bilateral")


def _inputs(case):
    value = case.get("inputs") if isinstance(case, dict) else getattr(case, "inputs", None)
    return value if isinstance(value, dict) else None


def _joints(inputs):
    """Recorded 20D joint state, or None when the public read is unavailable."""
    if not isinstance(inputs, dict):
        return None
    raw = inputs.get("joint_positions_20")
    if not isinstance(raw, (list, tuple)) or len(raw) != 20:
        return None
    try:
        values = [float(item) for item in raw]
    except (TypeError, ValueError):
        return None
    return values if all(math.isfinite(item) for item in values) else None


def _parameters(api):
    declared = api.parameters
    try:
        epsilon = float(declared["finger_contact_epsilon_rad"])
        open_limit = float(declared["finger_open_limit_rad"])
        tolerance = float(declared["pad_aperture_tolerance_rad"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("critic parameters must declare the frozen finger model") from exc
    if not (0.0 < epsilon < open_limit) or tolerance <= 0.0:
        raise ValueError("critic parameters are not a usable finger model")
    return epsilon, open_limit, tolerance


def _truth(joints, inputs, epsilon, open_limit):
    """Pad stops, grip state, implied action and trust flag from recorded joints."""
    reported = inputs.get("in_hand_reported")
    if type(reported) is not bool:
        return None
    apertures = [joints[16], joints[17]]
    stopped = [value > epsilon and value < open_limit for value in apertures]
    count = int(sum(1 for item in stopped if item))
    if apertures[0] >= open_limit and apertures[1] >= open_limit:
        state = "open"
    elif count == 2:
        state = "bilateral"
    elif count == 1:
        state = "unilateral"
    else:
        state = "empty"
    action = "commit" if count == 2 else "reseat" if count == 1 else "abandon"
    return dict(apertures=apertures, pinch_sides=count, grip_state=state,
                action=action, trustworthy=(not reported) or count == 2)


def _decision(output):
    """Normal-branch decision fields, or None when no interpretable decision exists."""
    if not isinstance(output, dict) or "rejected" in output:
        return None
    action = output.get("action")
    state = output.get("grip_state")
    pinch = output.get("pinch_sides")
    pads = output.get("pad_apertures_rad")
    trust = output.get("hand_report_trustworthy")
    if action not in ACTIONS or state not in STATES:
        return None
    if type(pinch) is not int or not 0 <= pinch <= 2:
        return None
    if not isinstance(pads, (list, tuple)) or len(pads) != 2:
        return None
    try:
        pads = [float(value) for value in pads]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in pads) or type(trust) is not bool:
        return None
    return dict(action=action, grip_state=state, pinch_sides=pinch,
                pad_apertures_rad=pads, hand_report_trustworthy=trust)


def _measure(output, case, api):
    """Measurements and the derived truth, or (None, None) when evidence is missing."""
    epsilon, open_limit, tolerance = _parameters(api)
    inputs = _inputs(case)
    joints = _joints(inputs)
    if joints is None:
        return None, None, tolerance
    truth = _truth(joints, inputs, epsilon, open_limit)
    decision = _decision(output)
    if truth is None or decision is None:
        return None, None, tolerance
    measurements = {
        "pinch_count_error": float(abs(decision["pinch_sides"] - truth["pinch_sides"])),
        "unsupported_commit": 1.0 if decision["action"] == "commit" and truth["pinch_sides"] < 2 else 0.0,
        "pad_aperture_error_rad": float(max(abs(decision["pad_apertures_rad"][0] - truth["apertures"][0]),
                                            abs(decision["pad_apertures_rad"][1] - truth["apertures"][1]))),
        "grip_state_agreement": 1.0 if decision["grip_state"] == truth["grip_state"] else 0.0,
        "decision_alignment": 1.0 if decision["action"] == truth["action"] else 0.0,
        "hand_report_consistency": 1.0 if decision["hand_report_trustworthy"] == truth["trustworthy"] else 0.0,
    }
    return measurements, truth, tolerance


def _accepted(measurements, tolerance):
    """Every necessary gate, evaluated explicitly rather than through the score."""
    if not measurements:
        return False
    return (measurements["pinch_count_error"] <= 0.0
            and measurements["unsupported_commit"] <= 0.0
            and measurements["pad_aperture_error_rad"] <= tolerance)


def _score(measurements, tolerance):
    count_error = measurements["pinch_count_error"]
    count_term = 1.0 if count_error == 0.0 else max(0.0, 1.0 - count_error / 2.0)
    aperture_term = 1.0 / (1.0 + measurements["pad_aperture_error_rad"] / tolerance)
    score = (0.40 * count_term + 0.20 * aperture_term
             + 0.15 * measurements["grip_state_agreement"]
             + 0.15 * measurements["decision_alignment"]
             + 0.10 * measurements["hand_report_consistency"])
    return min(1.0, max(0.0, float(score)))


def classify_case(case, api):
    inputs = _inputs(case)
    joints = _joints(inputs)
    if joints is None:
        return {"evaluation_status": "unscorable",
                "reason": "the recorded public joint read is unavailable, so no pad telemetry can be scored"}
    try:
        _parameters(api)
    except ValueError as exc:
        return {"evaluation_status": "unscorable", "reason": str(exc)}
    if _truth(joints, inputs, *_parameters(api)[:2]) is None:
        return {"evaluation_status": "unscorable",
                "reason": "the recorded in-hand report is not a boolean value"}
    return {"evaluation_status": "quality",
            "reason": "recorded joint state and in-hand report are available for independent measurement"}


def evaluate(output, case, api):
    measurements, _truth_value, tolerance = _measure(output, case, api)
    if not measurements:
        return score_result(0.0, False, {})
    return score_result(_score(measurements, tolerance),
                        _accepted(measurements, tolerance), measurements)


def check_effect(event, api):
    """Subject-output checkpoint: pass only when the declared gates hold."""
    if getattr(event, "goal_kind", None) != "output_quality":
        return effect_result("unknown", reason="only the subject output checkpoint is declared")
    checkpoint = getattr(event, "checkpoint", None)
    if checkpoint is not None and getattr(checkpoint, "reached", None) is False:
        return effect_result("unknown", reason="subject output is unavailable at this checkpoint")
    subjects = getattr(event, "subjects", None) or []
    if not subjects:
        return effect_result("unknown", reason="no subject output was supplied")
    subject = subjects[0]
    inputs = getattr(subject, "inputs", None)
    case = {"inputs": inputs} if isinstance(inputs, dict) else None
    measurements, _truth_value, tolerance = _measure(getattr(subject, "output", None), case, api)
    if not measurements:
        return effect_result("unknown", reason="recorded joint telemetry is unavailable for this subject")
    passed = _accepted(measurements, tolerance)
    return effect_result("pass" if passed else "fail", measurements,
                         "same independent gate measurement as evaluate")

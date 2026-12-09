"""Necessary-condition and comparative evaluation of one corrective grasp retry.

The critic measures the returned retry request against the recorded failed
attempt: geometric self-consistency of the returned pair, the declared standoff
band, a materially different retry, the declared downward cone and a correction
kind admissible for the recorded failure class. Nothing here plans motion, checks
collision or asserts grasp retention. All numeric margins come from
api.parameters; no Python default threshold is used for a decision bound.

Missing evidence policy: a gate whose own public operand is absent (or degenerate)
is reported as None, never as a satisfied or a failed measurement, so an absent
field cannot be read as a geometric failure or as acceptance. An output whose
operands are present and inconsistent is a measured 0.0.
"""
import math

from critic_math import (distance3, direction_error, orientation_error_xyzw,
                         rotate_vector_xyzw, score_result, effect_result)

WORLD_DOWN = (0.0, 0.0, -1.0)
TCP_X = (1.0, 0.0, 0.0)
KINDS = ("tilt_shift", "roll_about_approach", "standoff_retreat", "lateral_shift", "approach_deepen")
ADMISSIBLE = {
    # failure before the pregrasp was reached: the approach geometry itself did not work
    "PREGRASP_PLANNING_FAILED": ("tilt_shift", "standoff_retreat", "lateral_shift"),
    # pregrasp reached, the grasp motion itself did not: change where/how the grasp happens
    "GRASP_EXECUTION_FAILED": ("approach_deepen", "tilt_shift", "lateral_shift"),
    # object was grasped but lost during the lift: change jaw alignment or contact depth
    "OBJECT_NOT_RETAINED_AFTER_LIFT": ("roll_about_approach", "approach_deepen"),
    "POSTGRASP_LIFT_FAILED": ("roll_about_approach", "approach_deepen"),
}
PREFERRED = {
    "PREGRASP_PLANNING_FAILED": "tilt_shift",
    "GRASP_EXECUTION_FAILED": "approach_deepen",
    "OBJECT_NOT_RETAINED_AFTER_LIFT": "roll_about_approach",
    "POSTGRASP_LIFT_FAILED": "approach_deepen",
}
GATES = ("contract_validity", "standoff_within_bounds", "escape_from_failed_attempt",
         "downward_cone_adherence", "correction_strategy_admissible")
REQUIRED_INPUTS = ("failed_grasp_position", "failed_grasp_quaternion_xyzw",
                   "failed_pregrasp_position", "failure_code", "failure_phase",
                   "pregrasp_reached", "grasp_reached", "contact_at_grasp",
                   "object_retained", "target_label")


def _get(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _case_inputs(case):
    inputs = _get(case, "inputs")
    return inputs if isinstance(inputs, dict) else {}


def _output(output):
    return output if isinstance(output, dict) else {}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _vector(value, size):
    if isinstance(value, (list, tuple)) and len(value) == size:
        items = [_number(item) for item in value]
        if all(item is not None for item in items):
            return items
    return None


def _norm(values):
    return math.sqrt(sum(value * value for value in values))


def _unit(values):
    length = _norm(values)
    return [value / length for value in values] if length > 0.0 else None


def _measure(output, inputs, parameters):
    """Return (gates, ranking, diagnostics).

    Gate and ranking values are None when their own public operands are missing or
    degenerate; measured values are exact 0.0/1.0 gates and real-number rankings.
    """
    out = _output(output)
    grasp = _vector(out.get("grasp_position"), 3)
    quaternion = _vector(out.get("grasp_quaternion_xyzw"), 4)
    axis = _vector(out.get("approach_axis"), 3)
    pregrasp = _vector(out.get("pregrasp_position"), 3)
    standoff = _number(out.get("pregrasp_standoff_m"))
    kind = out.get("correction_kind")
    failed_grasp = _vector(inputs.get("failed_grasp_position"), 3)
    failed_quaternion = _vector(inputs.get("failed_grasp_quaternion_xyzw"), 4)
    tcp_x = _unit(quaternion) if quaternion is not None else None
    if tcp_x is not None:
        tcp_x = [float(value) for value in rotate_vector_xyzw(quaternion, TCP_X)]
    axis_unit = _unit(axis) if axis is not None else None
    code = inputs.get("failure_code")
    known_code = code if isinstance(code, str) and code in ADMISSIBLE else None

    # contract_validity: the returned request must be one self-consistent TCP pair
    contract = None
    if None not in (grasp, pregrasp, tcp_x, axis_unit, standoff) and standoff > 0.0:
        predicted_pregrasp = [grasp[index] - standoff * tcp_x[index] for index in range(3)]
        consistency_error = max(distance3(pregrasp, predicted_pregrasp),
                                distance3(axis_unit, tcp_x),
                                abs(_norm(axis) - 1.0))
        contract = 1.0 if consistency_error <= parameters["consistency_tol_m"] else 0.0

    # standoff_within_bounds: the requested standoff must be a usable approach distance
    in_band = None if standoff is None else float(
        parameters["standoff_min_m"] <= standoff <= parameters["standoff_max_m"])

    # escape_from_failed_attempt: the retry must leave the failed local pose behind
    orientation_change = position_change = ratio = None
    escape = None
    if failed_grasp is not None and failed_quaternion is not None and tcp_x is not None:
        orientation_change = orientation_error_xyzw(failed_quaternion, quaternion)
        if grasp is not None:
            position_change = distance3(failed_grasp, grasp)
            ratio = max(orientation_change / math.radians(parameters["min_orientation_change_deg"]),
                        position_change / parameters["min_position_change_m"])
            escape = 1.0 if ratio >= 1.0 else 0.0

    # downward_cone_adherence: the approach direction must stay inside the declared cone
    cone_angle = direction_error(tcp_x, WORLD_DOWN) if tcp_x is not None else None
    cone = None if cone_angle is None else float(cone_angle <= math.radians(parameters["max_cone_angle_deg"]))

    # correction_strategy_admissible: the named correction must fit the failure class
    admissible = ADMISSIBLE[known_code] if known_code is not None else KINDS
    strategy = None if not isinstance(kind, str) else float(kind in admissible)
    preferred = PREFERRED.get(known_code) if known_code is not None else None
    preference = (None if strategy is None else
                  (1.0 if preferred is not None and kind == preferred else (0.5 if strategy else 0.0)))

    gates = {"contract_validity": contract, "standoff_within_bounds": in_band,
             "escape_from_failed_attempt": escape, "downward_cone_adherence": cone,
             "correction_strategy_admissible": strategy}
    ranking = {"correction_strategy_preference": preference,
               "escape_margin": None if ratio is None else min(ratio, parameters["escape_cap"])}
    diagnostics = {}
    if orientation_change is not None:
        diagnostics["orientation_change_rad"] = orientation_change
    if position_change is not None:
        diagnostics["position_change_m"] = position_change
    if cone_angle is not None:
        diagnostics["cone_angle_rad"] = cone_angle
    return gates, ranking, diagnostics


def _ready(gates):
    return all(gates[name] == 1.0 for name in GATES)


def _score(ranking, cap):
    preference = ranking["correction_strategy_preference"]
    margin = ranking["escape_margin"]
    if preference is None or margin is None:
        return 0.0
    return 50.0 * preference + 50.0 * min(margin, cap) / cap


def classify_case(case, api):
    inputs = _case_inputs(case)
    missing = [name for name in REQUIRED_INPUTS if name not in inputs]
    if missing:
        return {"evaluation_status": "unscorable", "reason": "case lacks declared input fields: " + ", ".join(missing)}
    if _vector(inputs.get("failed_grasp_position"), 3) is None or _vector(inputs.get("failed_grasp_quaternion_xyzw"), 4) is None:
        return {"evaluation_status": "unscorable", "reason": "case carries non-finite or mis-shaped failed pose geometry"}
    if not isinstance(inputs.get("failure_code"), str) or not inputs["failure_code"].strip():
        return {"evaluation_status": "unscorable", "reason": "case carries no recorded failure_code"}
    return {"evaluation_status": "quality", "reason": "recorded failed attempt with usable public geometry and failure facts"}


def evaluate(output, case, api):
    parameters = api.parameters
    gates, ranking, diagnostics = _measure(output, _case_inputs(case), parameters)
    measurements = dict(gates)
    measurements.update(ranking)
    measurements.update(diagnostics)
    ready = _ready(gates)
    score = _score(ranking, parameters["escape_cap"]) if ready else 0.0
    return score_result(score, ready, measurements)


def check_effect(event, api):
    if _get(event, "goal_kind") != "output_quality":
        return effect_result("unknown", reason="no execution checkpoint is declared for this decision")
    subjects = _get(event, "subjects") or []
    if not subjects:
        return effect_result("unknown", reason="effect event carries no subject output")
    subject = subjects[0]
    gates, ranking, diagnostics = _measure(_get(subject, "output"),
                                           _get(subject, "inputs", {}) or {}, api.parameters)
    measurements = dict(gates)
    measurements.update(ranking)
    measurements.update(diagnostics)
    passed = _ready(gates)
    return effect_result("pass" if passed else "fail", measurements,
                         "same necessary-condition measurement as evaluate, applied to the returned retry request")

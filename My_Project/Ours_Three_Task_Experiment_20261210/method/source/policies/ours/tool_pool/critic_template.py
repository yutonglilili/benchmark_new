"""Executable example of the existing critic API, not a task policy.

The short format reference is the injected authoring section and authoring.reference().
Use authoring helpers to construct independent canonical fixtures and bind an
explicit caller-chosen parameter to a declared literal threshold. This template
reads api.parameters; it supplies no Python default threshold or expected answers.
Use each interface's frame/unit/quaternion order. Pose copying is required only
when the declared output semantics explicitly require it.
"""
from critic_math import distance3, score_result, effect_result


def classify_case(case, api):
    if not api.resolve("origin").available:
        return {"evaluation_status":"unscorable", "reason":"required private origin unavailable"}
    return {"evaluation_status":"quality", "reason":"public input and required origin available"}


def measure_output(output, api):
    ref = api.resolve("origin")
    if not ref.available:
        return None
    return {"position_error": distance3(output["position_world"], ref.value)}


def evaluate(output, case, api):
    measurements = measure_output(output, api)
    if measurements is None:
        return score_result(0., False, {"reference": "unavailable"})
    error = measurements["position_error"]
    return score_result(1. / (1. + error), error <= api.parameters["tolerance"], measurements)


def check_effect(event, api):
    if event.goal_kind != "output_quality":
        # A real execution_effect needs actual checkpoint/subjects semantics.
        return effect_result("unknown", reason="implement this execution checkpoint")
    measurements = measure_output(event.subjects[0].output, api)
    if measurements is None:
        return effect_result("unknown", reason="origin unavailable")
    return effect_result("pass" if measurements["position_error"] <= api.parameters["tolerance"] else "fail",
                         measurements, "same output measurement as evaluate")

"""Executable position-output template. Adapt fields, references and parameters.

critic.json: {"parameters":{"tolerance":0.001},
 "references":[{"name":"origin","profile":"entity_origin",
                "entity_binding":"context.target_entity"}]}
This sample threshold illustrates the interface; it is not a benchmark rule.
"""
from critic_math import distance3, score_result, effect_result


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

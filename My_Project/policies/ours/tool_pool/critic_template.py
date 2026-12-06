"""Executable position-output template. Adapt fields, references and parameters.

critic.json: {"metrics":[{"name":"position_error","role":"gate",
 "semantic":"Euclidean error to independent origin","unit":"m","reference":"origin",
 "applicability":"origin available","missing":"unknown",
 "scopes":["quality","output_quality"],"operator":"le","threshold":0.001}],
 "parameters":{"tolerance":0.001},
 "references":[{"name":"origin","profile":"entity_origin",
                "required":true,"entity_binding":"context.target_entity"}]}
This sample threshold illustrates the interface; it is not a benchmark rule.
Keep the metric gate threshold and tolerance parameter consistent. Same-case
pair_id fixtures need independent answers and gate satisfied/boundary/failed/
missing coverage; missing output required by schema can use an explicit hard
contract_error fixture. A declaration is not proof of mathematical independence.

A12 critic/reference contract:
## Deliverables and call objects
Write critic.py and critic.json. Required Python entries:
  classify_case(case, api) -> {"evaluation_status":"quality"|
      "expected_rejection"|"unscorable", "reason": text}
The classifier receives inputs/context only and required references, no candidate,
output, ID, seed or old outcome. It runs before candidates; its common full-case
plan is frozen. Missing private required evidence is unscorable, not a public
input rejection. Optional references are diagnostic, never weights or masks.
  evaluate(output, case, api) -> {"score": finite_nonnegative_number,
      "measurements": dict, "ready": strict_bool}
All three keys are required; score excludes bool, NaN and infinity. Invalid
returns are critic errors. Use score_result rather than filling missing keys.
  check_effect(event, api) -> {"status":"pass"|"fail"|"unknown",
      "measurements": JSON_object, "reason": text}
case is an object; case.inputs and case.context are dictionaries. event is an
object with checker_id, goal_kind, public_context, checkpoint and subjects.
event.public_context is a dictionary; event.checkpoint has .reached and .event.
event.subjects is a list of objects with .inputs, .output and .subject_role.
api.parameters is a dictionary. api.resolve(reference_name) returns an object;
check .available before reading .value. It also exposes .unit, .frame, .semantic.
api.evaluate_ik(name, pose, arm, include_lift) uses a supplied historical_ik
reference; no live robot or solver service is available here.

## critic.json format
metrics is an explicit list (gate/ranking/diagnostic declarations); parameters
(object), references and effects (lists) retain their ordinary defaults. {} is
not the current protocol. Omitting effects creates one
output_quality check at subject_output_available, with subject_role="output".
Each reference needs profile (a catalog key), required (strict bool), and optionally name.
Use entity_id for an exact recorded entity/joint/camera ID, or entity_binding such
as "context.target_entity". Robot references can use robot_id. Use the catalog's
other selectors where needed: joint_id, sensor_id, camera_binding, time_binding,
sample_phase ("before", "after" or "terminal"). Fixed semantic/frame/units are
filled by the controller; when unit is dynamic declare the actual recorded unit.
Recorded scene-name correspondences are supplied when available. Never guess that
an authored angle unit is the same as a native joint-position unit.

Each reference must identify its subject with entity_id or entity_binding;
robot_state and historical_ik may instead use robot_id. For camera_state the
subject is the camera: normally entity_binding="context.input_camera" and
time_binding="context.input_frame". time_binding alone does not identify a camera.
Complete camera-state example, when these public context fields exist:
  {"name":"capture_camera","profile":"camera_state",
   "entity_binding":"context.input_camera","time_binding":"context.input_frame"}
For a joint reference, use entity_id with the recorded joint ID, or bind an
entity and supply its connected joint_id as described by the catalog.

Camera-dependent references need their selectors explicitly. visible_geometry and
visible_mask REQUIRE camera_binding and time_binding; camera_state requires
time_binding. They identify the camera and frame of the saved public observation,
not a newly captured view. Normally use "context.input_camera" and
"context.input_frame", after checking those fields in the case's context.
For example, when those fields exist:
  {"name":"observed_center","profile":"visible_geometry",
   "entity_binding":"context.target_entity",
   "camera_binding":"context.input_camera","time_binding":"context.input_frame"}
Do not add an unused reference just in case: declare the references your checks
actually read. Omitting camera selectors does not select a camera automatically.

Each effect may contain name (text), kind (output_quality or execution_effect),
references (list of reference NAMES), checkpoint (text), subject_role (text), or
subject_roles (list of texts for a combined check over multiple tool outputs).
For physical effects use consumer_completed or after_<public operation name>.
For an output check use subject_output_available. A4 brackets calls and related
public actions in tools.effect(context). Its scope.call(..., role="name") sets
the output role. subject_roles:["first","second"] means BOTH actual outputs are
needed; it is unrelated to a mechanical joint. Omit it for an ordinary single
output. The checker sees only subjects and references at its real checkpoint.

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

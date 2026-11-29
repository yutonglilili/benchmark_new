## A2 goal
Write ONE fixed critic for this direction's target: offline score/READY and
scripted real-execution effect checks. Read target_file, contract_file,
prepare_source_ref, preview and reference_profiles_file through the current
stage index. Inspect assets and recorded facts as needed. The critic remains
fixed through this outer round's inner loops; A3 cannot request a revision.

## Deliverables and call objects
Write critic.py and critic.json. Required Python entries:
  evaluate(output, case, api) -> {"score": finite_number,
      "measurements": JSON_object, "ready": boolean}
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
All three top-level fields are optional: parameters (object), references (list
of objects), effects (list of objects). {} is valid. Omitting effects creates one
output_quality check at subject_output_available, with subject_role="output".
Each reference needs profile (a catalog key) and optionally name (its lookup name).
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

## Complete generic example
critic.json:
  {"parameters":{"tolerance":0.001},"references":[],
   "effects":[{"name":"scalar_output","kind":"output_quality",
               "checkpoint":"subject_output_available","subject_role":"output"}]}
critic.py:
  def evaluate(output, case, api):
      error = abs(float(output["value"]) - float(case.inputs["value"]))
      return {"score":1.0/(1.0+error),"measurements":{"error":error},
              "ready":error <= api.parameters["tolerance"]}
  def check_effect(event, api):
      valid = isinstance(event.subjects[0].output, dict)
      return {"status":"pass" if valid else "fail","measurements":{},
              "reason":"output is a dictionary"}
This only demonstrates call shapes. Define meaningful checks for YOUR tool goal.
The example tolerance is an agent-authored parameter, not a Benchmark criterion.

## Work sequence and optional tests
Inspect actual previews and recorded truth availability, choose references,
implement scoring and real-effect checks, and exercise compatible/missing-data
branches. Use nonnegative finite scores, larger is better. Error/missing cases
contribute zero to fixed-case ranking; READY is your decision. There is no host
quality calibration. A missing reference must be handled explicitly.

For a local function test (not a simulator test):
  from self_test import load_case, load_module, effect_event
  case, api = load_case("preview/case_01.json", {"tolerance":0.001})
  critic = load_module("outputs/submission/critic.py")
  result = critic.evaluate({"value":case.inputs["value"]}, case, api)
  import json
  json.dumps(result, allow_nan=False)  # verify serializable finite return data
A2 references are not yet bound in preview cases: inspect snapshot_file, and use
ours_critic_api.make_api with explicitly read recorded values when testing a
reference-dependent function. The controller binds declared selectors at S05;
unavailable readings remain unavailable, never fabricated. Use effect_event on
your own small event dictionary to test check_effect's object shape. Do not claim
a fabricated event proves a physical effect. No test report is required.

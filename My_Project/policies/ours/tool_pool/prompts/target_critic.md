## A12 goal: one task analysis, 1–3 independent problems
Read the current program, matrix and global_package.file; direction_packages lists
five existing direction packets to inspect as needed. execution_baseline_file
provides W0 public summaries/examples even without labelled generated-tool calls.
Select 1–3 concrete computational tool problems. Two may share the same Q.
Q is one of perception/navigation/manipulation/motion/recovery; define it once.
Tool Pool includes locked original public APIs and immutable generated tools.
Never modify a locked API or overwrite an active generated implementation.

## Submission and host preparation
Write outputs/submission/problems.json:
{"problems":[{"id":"p01","Q":"perception","kind":"new_tool",
"source_tool":null,"problem":"Observable capability gap and evidence",
"use_plan":"Real input source, invocation condition, downstream use and expected observation"}]}
IDs are consecutive p01..p03. For improve_existing, source_tool is an active
unlocked formal tool's selection_name. Keep reusable functionality in the tool
goal; task-specific need and intended use belong in problem/use_plan.

For each pXX write problems/pXX/target.json and prepare_inputs.py. Target needs
objective, input_description/output_description (fields, units, frames) and
optional context_operations (exact saved operation names). Host supplies Q.
prepare_inputs(context) receives ONE real saved public context with operation,
args, kwargs, observation and any recorded target/camera/frame fields. Return a
dictionary, or raise ours_public_api.InputUnavailable for incompatible contexts.
Never combine unrelated captures or fabricate new observations.

Call prepare_cases({"problem_id":"p01"}). Read its returned index_path directly
from workspace (it includes inputs/). The host uses the full frozen context index,
not the direction packet's selected traces, and freezes this problem's target,
preparer, contract and cases on first success. Each problem has its own path
inputs/prepared/p01/bundle.json. Do not change frozen bytes or problem metadata.
Failed preparation can be corrected within this session and original budget.
No defer/empty problem path: every submitted problem requires nonempty valid cases.

Then write problems/pXX/critic.json and critic.py plus optional direction_notes.json.
Use critic_template.py, critic_math.py and the reference_profiles_file catalog.
Each problem's evaluate/READY and real-execution checker stay fixed for all its A3
rounds. Do not prescribe A4's entire control structure. No additional Agent session.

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

## Complete generic reference example
This shows interfaces, not a task answer or a Benchmark threshold. Choose the
actual tool goal, reference subject and parameters from your authorized evidence.

critic.json:
  {"parameters":{"tolerance":0.001},
   "references":[{"name":"origin","profile":"entity_origin",
                  "entity_binding":"context.target_entity"}],
   "effects":[{"name":"position_output","kind":"output_quality",
               "checkpoint":"subject_output_available","references":["origin"]}]}
critic.py:
  import math
  def evaluate(output, case, api):
      ref = api.resolve("origin")
      if not ref.available:
          return {"score":0.0,"ready":False,"measurements":{"reference":"unavailable"}}
      error = math.dist(output["position_world"], ref.value)
      return {"score":1.0/(1.0+error),"ready":error <= api.parameters["tolerance"],
              "measurements":{"error":error}}
  def check_effect(event, api):
      output = event.subjects[0].output
      ref = api.resolve("origin")
      if not ref.available:
          return {"status":"unknown","measurements":{},"reason":"origin unavailable"}
      error = math.dist(output["position_world"], ref.value)
      return {"status":"pass" if error <= api.parameters["tolerance"] else "fail",
              "measurements":{"error":error},"reason":"explicit output comparison"}

## Optional tests in this same session
Call self_test({"problem_id":"p01","cases":["all"]}) or run:
python inputs/self_test.py A12 outputs/submission --problem-id p01 --cases all
Optional --fixtures outputs/samples.jsonl supplies explicit output/event samples
and --out outputs/self_test/<new_run> preserves details. Without output samples,
numerical evaluate/check_effect were not tested. No physical validation occurs.
For an imported loader set self_test.PROBLEM_ID="p01" before load_a2_case(
"case_01", "outputs/submission/problems/p01/critic.json"). Use actual preview refs.
Unavailable references stay unknown; integrity errors remain errors. Do not alter
thresholds after acceptance. All problems share the original 3000-second budget.

The prepared bundle includes target, preparation_contract, preview, input_schemas
and prepare_sha256. The checksum is metadata; the preparer source stays in your
problem submission directory. The reference_profiles_file path is relative to inputs.

## A12 goal
Define one useful computational tool goal for this direction. Inspect the task,
current program and relevant execution evidence. When no direction-labelled tool
trace exists, execution_baseline_file supplies W0 summaries and public observation
examples. It is not an empty experiment. Assets and supplied API contracts can
help interpret names, return shapes, units and coordinate frames.

## Deliverables
Write target.json and prepare_inputs.py. target.json needs objective (text).
input_description and output_description explain fields, units and frames.
Optional context_operations lists the exact saved context.operation names the
preparer can accept. Public calls normally use bare API names; the automatic
initial capture uses initial_observation, which is also a valid filter value.
Inspect the actual operation fields. If you only support particular operations,
list them so the script filters other operations before launching the preparer.
Omit the list only when inspecting all available operations is useful; this can
launch many preparation calls as execution history grows. The preparer still
checks data availability within the selected operations.
A preparer receives ONE saved context, not the complete episode. It cannot fetch
new observations or combine unrelated captures. Its context has operation, args,
kwargs and observation; target_entity, input_camera, input_frame and capture_stamp
may be present. Return a tool-input dictionary. Raise
ours_public_api.InputUnavailable(reason) for an incompatible context.

Generic structural example, not a task solution:
  target.json:
    {"objective":"Estimate a scalar from a public observation",
     "input_description":"value: finite scalar in the observation's units",
     "output_description":"value: scalar estimate in the same units"}
  prepare_inputs.py:
    from ours_public_api import InputUnavailable
    def prepare_inputs(context):
        obs = context.get("observation")
        if not isinstance(obs, dict) or "value" not in obs:
            raise InputUnavailable("scalar value not present")
        return {"value": float(obs["value"])}
If no useful goal is supported, deliver target.json as
  {"defer":true,"reason":"Explain why the current evidence is insufficient"}
No preparer is needed for defer.


## One session, one stage budget
After writing target.json and prepare_inputs.py, call the host tool prepare_cases
with {}. Read the returned index_path (also inputs/prepared_bundle.json after
a successful nonempty preview). It contains the real preview index and field schemas. The first
successful preview freezes target, preparer, preparation I/O contract and cases.
Do not change them afterwards. An unsuccessful preparation can be corrected and
explicitly retried in this same session and remaining budget. Repeating identical
requests reuses progress. Zero compatible inputs ends this direction; do not
invent a critic. Defer before preparation when no supported target exists.
Then write critic.json and critic.py here, without starting another session.
Use inputs/critic_template.py and critic_math.py for reference/output plumbing and
small numerical operations. Write optional direction_notes.json with rationale,
verified_conventions, known_issues, hypotheses. Keep facts and hypotheses separate,
brief, and link statements to case refs, traces or tests. IDs are host-generated.
Call self_test with {"cases":["all"]} or with fixtures:"outputs/samples.jsonl";
the host waits for long tests. All work shares the existing 3000-second budget.

## Fixed critic from prepared materials
Write ONE fixed critic: offline score/READY and real-execution effect checks.
Open the returned index_path directly relative to the workspace: it already
contains inputs/. The bundle embeds target, preparation_contract, preview and
input_schemas; prepare_sha256 is a checksum, not a source path. Your preparer
source remains outputs/submission/prepare_inputs.py. Read the reference catalog
at inputs/<stage_context.reference_profiles_file>; that reference is relative to
inputs. Only successful preparation with a usable preview publishes the optional
inputs/prepared_bundle.json alias. Defer, failure or zero compatible cases must
not assume that alias exists. Inspect only published assets and recorded facts.
The critic stays fixed for this outer round; A3 cannot request a revision.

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

## Work sequence and optional tests
Inspect actual previews and reference availability, implement scoring and real
effect checks, and test useful numerical and missing-data cases. Use finite
nonnegative scores, larger is better. Error/missing cases contribute zero to
fixed-case ranking; READY is your decision, without host quality calibration.

Use the supplied loader; do not rebuild ordinary snapshot/reference plumbing:
  from self_test import load_a2_case, load_module
  case, api, diagnostics = load_a2_case(
      "case_01", "outputs/submission/critic.json")
  critic = load_module("outputs/submission/critic.py")
case_01 comes from the preview INDEX, not a field inside a case. The loader
rereads your current critic.json and binds only published facts using the formal
reference rules. It returns the formal case shape; case_ref, snapshot paths and
binding diagnostics are in diagnostics, not extra critic fields. Missing data
remains unavailable; integrity failures are errors. No new epoch is created.

Optional structural/binding checks without numerical fixtures:
  python inputs/self_test.py A12 outputs/submission
Reference availability only:
  python inputs/self_test.py A12 outputs/submission --bind-preview case_01 case_02 --out outputs/self_test/binding_01
For numerical tests supply your OWN contract-compatible output or an applicable
authorized existing output. Nothing generates ideal outputs or treats inputs as
outputs. Example outputs/function_samples.jsonl, deliberately artificial:
  {"case_ref":"case_01","output":{"position_world":[0.0,0.0,0.0]}}
Optional explicit effect-function sample on a separate JSONL line:
  {"case_ref":"case_01","event":{"checker_id":"position_output","goal_kind":"output_quality","public_context":{},"checkpoint":{"reached":true,"event":"subject_output_available"},"subjects":[{"subject_role":"output","inputs":{},"output":{"position_world":[0.0,0.0,0.0]}}]}}
Run:
  python inputs/self_test.py A12 outputs/submission --fixtures outputs/function_samples.jsonl --out outputs/self_test/functions_01
Use a new output directory for each run. Detailed returns, arrays, traceback and
function stdout/stderr are saved there; the terminal prints a short summary.
No output/event sample means the corresponding function was NOT tested.
Unavailable references still reach evaluate; required missing effect references
produce unknown. Low score or READY=false is a completed function test, not a
program exception. A function returning does not prove your scoring is correct;
synthetic events do not validate physical effects. Tests and reports are optional,
stay in this stage, are not submissions and do not alter formal scores or budgets.

Batch command (actual CLI):
  python inputs/self_test.py A12 outputs/submission --cases all
The script loads the prepared bundle automatically. No fixtures means evaluate
and check_effect are explicitly untested. Synthetic events test functions only.

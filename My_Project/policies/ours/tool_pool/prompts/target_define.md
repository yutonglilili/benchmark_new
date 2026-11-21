TASK
Define one useful target tool for the supplied fixed direction Q.
Do not write a full task program and do not generate candidate implementations.

READ
Use this Q's start-of-wave pool and applicable pending maintenance requests. Inspect H_d.history entries that inform your target.
For the oldest applicable request, report adoption, revision or task-inapplicability; do not add another target slot.
History is at most 36 traces and 72 linked results in total. Use matched calls
to inspect actual local success, failure and unknown outcomes. An empty Q history
is legal. Authorized L2/L3 analysis is limited to supplied snapshot sources.

DO
Choose a concrete task-relevant function whose public input and output can be
evaluated offline. Consider reusing, adapting, splitting or merging supplied
tools, or starting a new implementation. State the useful functional change.
Use execution evidence to choose the objective; do not optimize only the first
observed failure. Do not invent an optimization just to fill the direction.
Define input/output schemas, pure prepare_inputs(public_context), output semantics,
a portable consumer_contract and one or more named local goals.
Declare nonempty primary_goal_ids from local_goals before candidates exist.
A5 must report the observed outcome of these goals, including unknown or unobserved.
Suggest a concise Q-local subclass only as a retrieval hint; do not change Q.
Write the goal in your own words. goal_kind only selects how to check it:
output_quality checks the tool's return at subject_output_available;
execution_effect checks an effect after the consumer's actual operation.
Use consumer_completed or after_<bare public API name> for execution_effect.
target_binding names exactly one available subject field, e.g. context.target_entity.
Each goal has one Q, subject_role (or subject_roles) and a checkpoint.
Each public context is one saved call: operation, args, kwargs, observation,
capture_id and, where measured, target_entity, input_camera and input_frame.
operation is the bare public function name, e.g. "get_object_pose".
input_frame is an integer camera frame number, e.g. 2, paired with input_camera.
The spatial coordinate system of world_points is world, independent of that frame number.
get_object_pose observation is [center, quaternion_wxyz, extent, world_points, box]
or five None values. Other API results keep their declared structure. Use
context_operations to list just the source operations that your preparer accepts.
Use 'from ours_public_api import InputUnavailable'. Fixtures are examples of the
prepared input matching input_schema; use the selection_name for generated dependencies.
List a native read dependency only when the target truly uses it. Offline, the
recorded operation and arguments must match at this case's capture.
Keep the requested direction Q. Do not bind to a future program or call_site.
prepare_inputs returns exactly one input dictionary for one supplied context.
If a required public field is unavailable, raise the supplied public
InputUnavailable(reason); do not return None or a list. Other code/contract
errors must be reported as delivery errors.
prepare_inputs may transform supplied public context only. It cannot obtain new
observations, advance simulation, query private facts or hardcode instance truth.
Declare required fields, coordinate frames, units and unavailable inputs.
The later program author must be able to use the tool through this contract.
Consumer tolerances must cite supplied task/consumer requirements, not arbitrary
numbers selected to make an offline score look good.

DELIVER
Write target.json, input/output schemas, prepare_inputs.py and public fixtures.
Include exact source tool IDs when applicable; an empty source list is legal.
Submit action="defer" with a concrete reason when no valid target can be defined.

STOP
Do not write critic.py, candidate tools, a shared skeleton or a complete policy.

Example delivery shapes follow. Use IDs, profiles and files from your stage packet.

```json
{
  "action": "define",
  "target_id": "t_o01_perception",
  "direction_id": "outer_01/perception",
  "primary_Q": "perception",
  "tool_key": "target_center_estimator",
  "Q": ["perception"],
  "objective": "Estimate the specified target's visible geometry center from public points.",
  "source_tool_version_ids": [],
  "input_schema": "schemas/input.json",
  "output_schema": "schemas/output.json",
  "prepare_inputs": "prepare_inputs.prepare_inputs",
  "public_dependencies": [],
  "consumer_contract": {
    "consumer_contract_id": "center_for_geometry.v1",
    "required_output_paths": ["center_world"],
    "meaning": "Use the specified target center in subsequent public geometry decisions.",
    "frame": "world",
    "unit": "m",
    "tolerance_refs": ["contract.consumer_max_position_error_m"]
  },
  "primary_goal_ids": ["target_center_quality"],
  "subcategory_hint": "perception/object_localization",
  "maintenance_request_dispositions": [],
  "local_goals": [{
    "goal_id": "target_center_quality",
    "goal_kind": "output_quality",
    "subject_role": "center_estimate",
    "Q": "perception",
    "target_binding": "context.target_entity",
    "checkpoint": "subject_output_available"
  }],
  "fixtures": ["fixtures/public_center_input.json"],
  "evidence_ids": ["trace_o00_s03"],
  "rationale": "Incorrect geometry input was observed before a target-relative decision."
}
```

```json
{
  "$id": "PointsWorldInput.v1",
  "type": "object",
  "required": ["points_world", "target_entity", "capture_id"],
  "additionalProperties": false,
  "properties": {
    "points_world": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "array",
        "minItems": 3,
        "maxItems": 3,
        "items": {"type": "number"}
      }
    },
    "target_entity": {"type": "string"},
    "capture_id": {"type": "string"}
  }
}
```

```json
{
  "$id": "TargetCenterOutput.v1",
  "type": "object",
  "required": ["center_world"],
  "additionalProperties": false,
  "properties": {
    "center_world": {
      "type": "array",
      "minItems": 3,
      "maxItems": 3,
      "items": {"type": "number"}
    }
  }
}
```

```json
{
  "action": "defer",
  "target_id": "t_o01_perception",
  "direction_id": "outer_01/perception",
  "reason": "No supplied public context supports a task-relevant replayable input contract."
}
```

For each maintenance disposition state request_id and status (adopted,
deferred_for_task or rejected). For a split consider its next_target index.

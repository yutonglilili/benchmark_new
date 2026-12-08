# a12_guide_design

Goal: align the capability, its actual consumer, and an evidence-supported
evaluation before formally freezing inputs.

1. State the functional outcome and which consumer decision will change. Define
   public inputs available both in replay and real use, output semantics,
   units/frames, normal/rejection behavior, and evidence-unavailable behavior.
2. Distinguish exact computation from quality optimization. Exact computation
   may have a specified function. For quality optimization, fix shared semantics
   and necessary constraints while leaving meaningful method choices to A3.
   Do not convert an unsupported strategy preference into the only valid answer.
3. Separate necessary usability conditions from comparative quality metrics.
   A candidate passing the former must be interpretable by the declared consumer;
   the latter must explain why one legal output is more useful than another.
   Reconcile static consumer guards with the declared contract. A runtime guard
   based on new observations remains legitimate and is a different condition.
4. For every proposed metric, identify the required public input or authorized
   evaluator reference and why it supports the claimed functionality. Inspect
   a small relevant sample now to confirm availability. Do not bulk-prepare
   unrelated material or freeze an evaluation that the records cannot support.
5. A recorded output is not automatically the unique correct answer. Historical
   success/failure belongs to the action actually executed; it does not label
   unexecuted candidate actions. Use only evidence that evaluates the candidate
   output being scored, and state the capability's unverified physical limits.
6. Plan discriminating fixtures: useful versus poorer legal outputs, necessary
   condition failures, missing evidence, and valid rejection. The ordering must
   follow independent functional evidence, not resemblance to one preferred
   implementation. Keep synthetic fixtures separate from real formal cases.

Put these decisions in existing target/use_plan and critic drafts. No separate
design report is required. If a metric is unsupported, revise the unfrozen
design, narrow the honest capability, or choose a different justified problem;
do not manufacture evidence or rename a weak proxy as physical success.
Next: a12_guide_prepare once the input and evaluation design are mutually feasible.

## Authoritative format reference

```json
{
  "target": [
    "objective",
    "context_operations",
    "input_schema",
    "output_schema",
    "input_description",
    "output_description",
    "output_handling"
  ],
  "io_fields": [
    "input_schema",
    "output_schema",
    "input_description",
    "output_description",
    "output_handling"
  ],
  "schemas": "JSON Schema 2020-12; ndarray={__ours_array__:true,dtype,shape,items}, tuple={__ours_tuple__:[...]}; normal/rejection disjoint; undeclared rejection and handling are null",
  "critic": {
    "metrics": {
      "required_fields": [
        "name",
        "semantic",
        "unit",
        "reference",
        "applicability",
        "role",
        "missing",
        "scopes"
      ],
      "roles": [
        "gate",
        "ranking",
        "diagnostic"
      ],
      "scopes": [
        "quality",
        "output_quality",
        "execution_effect"
      ],
      "missing": [
        "error",
        "unknown"
      ],
      "gate_operators": [
        "ge",
        "le",
        "eq"
      ],
      "gate": "add finite literal threshold; optional output_pointer"
    },
    "parameters": "bind_parameter(critic,parameter=...,metric=...,value=explicit_value) generates parameters and literal threshold; critic uses api.parameters, no Python defaults",
    "references": "profile, required:bool, optional name; subject entity_id/entity_binding or robot_id for robot references. visible_mask/visible_geometry require camera_binding+time_binding; camera_state requires camera subject+time_binding. Dynamic units explicit; sample_phase before/after/terminal",
    "effects": "optional list: name,kind,checkpoint,subject_role/subject_roles,references (reference NAMES). A default effect is output_quality/subject_output_available. Output quality permits only that checkpoint. execution_effect requires explicit consumer_completed or after_<public function name> from the complete authorized public catalog, not a version/alias/path or observed trace subset. Explicit null, unknown names and mixed kind/checkpoint pairs are rejected; no automatic correction. Normalize via the shared effect_checkpoint/normalize_critic. No execution_effect is invented."
  }
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a12_guide_prepare"]}
```

# A2 stage brief

Source version: c625bbfd1061fa43cfcaf5645ee05e23111c075bcd228a72a1e7274155ead531

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A2 can resolve its own authorized references.

## objective

{"task": "scalar task", "problem": {"Q": "perception", "evidence_refs": ["global:T01"], "id": "p01", "problem": "Estimate a public scalar robustly", "tool_goal": {"function": "Estimate the scalar from a public observation", "functional_requirements": ["Return the observed value accurately"], "inputs": "observe.observation.value, dimensionless", "outputs": "value, dimensionless scalar", "search_space": "Different robust scalar estimation algorithms"}, "use_plan": "Read observe.value, call the tool and consume value in the next action"}, "target": null}

## program

{"entry": null, "functions": [], "inherited_aliases": {}}

## record_binding

{"packet_id": "4c6a6d985fe3b8b854ba4a5788b932371c77408c4642f8ca25dd9b10274e65d5", "snapshot_id": "fdc671c0718034d014f6d44399399a0147626d96da138b4f4c2aec6d1dbef0d8", "scope": "direction/perception", "root": "inputs/rebuffer/directions/perception/", "manifest_sha256": "0f50a751566835446c3a6feaedb7c7d5c736367a12eb764bff8e5977ae8092a9"}

## record_summary

{"packet_id": "4c6a6d985fe3b8b854ba4a5788b932371c77408c4642f8ca25dd9b10274e65d5", "snapshot_id": "fdc671c0718034d014f6d44399399a0147626d96da138b4f4c2aec6d1dbef0d8", "scope": "direction/perception", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["fixture-0"], "selected_execution_set_id": "be492ae26c0c5567e49a37f33e3a51716c45d019a6cff957ededad1808b08006", "sampled_records": {"denominator": 1, "executions": 1, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 1, "success_n": 0, "task_outcomes": {"failure": 1}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 2, "executions": 2, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 2, "success_n": 0, "task_outcomes": {"failure": 2}}, "official_cohorts": [{"programs": [{"denominator": 2, "executions": 2, "fresh_execution_n": 2, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "fix", "progress_missing_n": 0, "progress_present_n": 2, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 2}}], "wave_id": "fixture-0"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 1, "generated_tool_calls": 0, "record_ids": ["direction:perception:T01"], "source_program_hash": "fix", "tools": [], "view_program_ids": ["fix"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["direction:perception:statistics"]}}

## pool_notes

{}

## context_catalog

{"source_identity": "5ee815f7a492c6529ea72f689f1ce292447de126d20b4b38a13c164a7171176b", "entry_count": 1, "operations": [{"operation": "observe", "contexts": 1}], "structure_kind": "example_not_JSON_Schema", "examples": [{"entry_id": "643b6d92f1c4e69eead09dcc61bf47ec42ffbfb9fb6f9dcc1f5cff6712697ac5", "capture_id": "capture_1", "execution_id": "fix_2", "seed": 2, "outcome": "failure", "program": "fix", "operation": "observe", "sha256": "d1b60b85eba1dee25d03cfeed3fd57100f04b189fbb43a8d5b82d698a14dd18d"}], "displayed_examples": 1, "full_catalog_query": {"sections": ["context_catalog"]}, "material_projection": {"scope": "material_fields selects decoded context keys, not catalog entry metadata", "return_value_field": "observation", "discovery": "A summary material read returns available_fields for each exact context. Omit material_fields to discover them.", "entry_metadata": "entry_id, execution_id, seed, outcome and program are returned separately; do not put them in material_fields.", "selection": "Choose exactly one of operations or entry_ids, using the exact registered identifiers."}}

## evidence_mapping

[{"source_ref": "global:T01", "current_queries": ["direction:perception:T01", "direction:perception:T01:F01"]}]

## public_background

"All earlier public captures of these selected executions are authorized; context_catalog lists exact scope."

## submission_contract

{"prepared": {"status": "prepared"}, "blocked": {"status": "blocked", "reason_code": ["public_input_unavailable", "evaluation_evidence_unavailable", "goal_contract_conflict"], "detail": "concrete unresolved limitation", "evidence_refs": ["direction:motion:T01:F01"]}, "files": ["submit.json", "target.json", "prepare_inputs.py", "critic.json", "critic.py", "critic_fixtures.jsonl"]}

## tools

[]

## scene

{"scene_entity_binding": null, "scene_entity_names": null, "scene_entity_validation": null}

## reference_capabilities

[{"profile": "body_angular_velocity", "semantic": "body_angular_velocity", "frame": "world", "unit": "rad/s", "subject_kind": "entity"}, {"profile": "body_linear_velocity", "semantic": "body_com_linear_velocity", "frame": "world", "unit": "m/s", "subject_kind": "entity"}, {"profile": "camera_state", "semantic": "camera_pose_calibration_and_frame", "frame": "world", "unit": "record", "subject_kind": "camera"}, {"profile": "closed_angle_residual", "semantic": "closed_angle_residual", "frame": "joint", "unit": "deg", "subject_kind": "entity"}, {"profile": "closed_distance_residual", "semantic": "closed_distance_residual", "frame": "joint", "unit": "m", "subject_kind": "entity"}, {"profile": "collider_bounds", "semantic": "conservative_collider_aabb_min_max", "frame": "world", "unit": "m", "subject_kind": "entity"}, {"profile": "contact_forces", "semantic": "sensor_normal_force_vectors", "frame": "world", "unit": "N", "subject_kind": "entity"}, {"profile": "contact_points", "semantic": "sensor_contact_point_records", "frame": "world", "unit": "record", "subject_kind": "entity"}, {"profile": "entity_orientation", "semantic": "entity_orientation_xyzw", "frame": "world", "unit": "unit_quaternion", "subject_kind": "entity"}, {"profile": "entity_origin", "semantic": "entity_origin", "frame": "world", "unit": "m", "subject_kind": "entity"}, {"profile": "held_target", "semantic": "native_target_held", "frame": "robot", "unit": "bool", "subject_kind": "entity"}, {"profile": "historical_ik", "semantic": "historical_ik_state", "frame": "robot", "unit": "snapshot", "subject_kind": "robot"}, {"profile": "joint_anchor", "semantic": "joint_anchor", "frame": "world", "unit": "m", "subject_kind": "joint"}, {"profile": "joint_axis", "semantic": "joint_axis", "frame": "world", "unit": "unit_vector", "subject_kind": "joint"}, {"profile": "joint_geometric_position", "semantic": "geometric_joint_coordinate", "frame": "joint", "unit": null, "subject_kind": "joint"}, {"profile": "joint_limits", "semantic": "authored_lower_upper", "frame": "joint", "unit": null, "subject_kind": "joint"}, {"profile": "joint_position", "semantic": "joint_position", "frame": "joint", "unit": null, "subject_kind": "joint"}, {"profile": "joint_transverse_distance", "semantic": "joint_transverse_distance", "frame": "joint", "unit": "m", "subject_kind": "entity"}, {"profile": "opening_angle_from_closed", "semantic": "opening_angle_from_closed", "frame": "joint", "unit": "deg", "subject_kind": "entity"}, {"profile": "opening_distance_from_closed", "semantic": "opening_distance_from_closed", "frame": "joint", "unit": "m", "subject_kind": "entity"}, {"profile": "part_structure", "semantic": "authored_part_records", "frame": "asset", "unit": "record", "subject_kind": "entity"}, {"profile": "robot_state", "semantic": "articulation_links_and_joints", "frame": "robot", "unit": "record", "subject_kind": "robot"}, {"profile": "rotation_since_reset", "semantic": "rotation_since_reset", "frame": "world", "unit": "deg", "subject_kind": "entity"}, {"profile": "surface_bounds", "semantic": "visual_vertex_aabb_min_max", "frame": "world", "unit": "m", "subject_kind": "entity"}, {"profile": "visible_geometry", "semantic": "visible_obb_center", "frame": "world", "unit": "m", "subject_kind": "entity"}, {"profile": "visible_mask", "semantic": "visible_mask", "frame": "image", "unit": "bool", "subject_kind": "entity"}]

## a2_guides

[{"section": "a2_guide_design", "file": "inputs/stage/a2_guides/01_design_evaluation.md", "query": {"sections": ["a2_guide_design"]}}, {"section": "a2_guide_prepare", "file": "inputs/stage/a2_guides/02_prepare_cases.md", "query": {"sections": ["a2_guide_prepare"]}}, {"section": "a2_guide_critic", "file": "inputs/stage/a2_guides/03_critic_verify.md", "query": {"sections": ["a2_guide_critic"]}}]

# a2_guide_design

Goal: evaluate the fixed useful function without replacing it with an easy proxy.

1. Use the A1 declaration, concrete consumer, relevant exact interfaces and linked
   direction fragments to establish what a better output changes. Read missing source
   or evidence directly. Do not repeat global problem discovery.
2. Verify public input acquisition and validity at that consumer. Refine normal and
   rejection output semantics, schema, units, frames and time meaning. Preserve A1's
   function and intended domain; the immutable problem is not your editable output.
3. Locate recorded public contexts and permitted reference capabilities using the
   supplied selectors. Inspect a relevant batch when needed. Separate public inputs,
   historical method outputs and independent correctness evidence. A missing workspace
   file does not establish that its source was never captured.
4. Separate legality, usability, local functional completion, comparative quality and
   downstream effects. Put indispensable functional conditions in READY gates. A legal
   consumable output may still be functionally insufficient. Rank outputs by useful
   properties, not surface similarity or uncalibrated confidence.
5. For each metric define the quantity, units, independent evidence and connection to
   the consumer. Leave meaningful implementation choices to A3. A geometric proxy
   cannot alone prove physical contact, motion completion or whole-task success.
6. Plan legal functional positives/negatives on the same input, better/worse ordering,
   completion boundaries, missing evidence and applicable rejection. Use a truthful
   current-method comparison when possible. Do not invent a baseline or fake positive
   to satisfy coverage; not every real input must have a feasible successful output.

Write this design in the existing target and critic fields. Do not add a design report.
If evidence is insufficient, look for a valid evaluation of the same function. If the
goal remains unsupported or contradictory, report blocked with its exact limitation.
Do not silently narrow it. Next activity: a2_guide_prepare.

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
  "context_bindings": {
    "fields": [
      "operation",
      "target_entity",
      "required",
      "max_public_calls",
      "invalidated_by"
    ],
    "optional_fields": [
      "target_entity"
    ],
    "role": "ASCII identifier, 1-64 characters",
    "operation": "Exact complete authorized public catalog name or initial_observation",
    "required": "strict bool",
    "max_public_calls": "nonnegative integer, not bool; includes anchor public invocation",
    "invalidated_by": "explicit public operation list, checked against the complete authorized catalog",
    "statuses": [
      "available",
      "missing",
      "too_old",
      "invalidated",
      "order_unavailable"
    ],
    "selection": "Nearest strictly earlier returned public capture from the same execution; no fallback to older values. Unknown legacy order is unavailable.",
    "public_bindings": {
      "status": "one declared status",
      "context": "decoded public context when available, otherwise null",
      "public_call_gap": "public calls after bound completion through anchor completion, or null when unknown",
      "invalidating_operations": "actual public invalidating operation names",
      "order_kind": "public_return/reset or null",
      "order_seq": "completion sequence/reset 0 or null"
    },
    "input_delivery": "Host derives explicit for bindings; target must not declare input_delivery. Online scope.call(alias, inputs=...) supplies real public fields; no automatic history collection."
  },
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
      "gate": "add finite literal threshold; optional output_pointer. Include indispensable local functional completion in ready gates, not ranking alone; legal/usable may still mean ready=False. Use evidence-based local units, never task-private success thresholds"
    },
    "parameters": "bind_parameter(critic,parameter=...,metric=...,value=explicit_value) generates parameters and literal threshold; critic uses api.parameters, no Python defaults",
    "references": "profile, required:bool, optional name; subject entity_id/entity_binding or robot_id for robot references. visible_mask/visible_geometry require camera_binding+time_binding; reserved context.input_frame is Host anchor binding metadata, not required public tool input. camera_state requires camera subject+time_binding. Dynamic units explicit; sample_phase before/after/terminal",
    "effects": "optional list: name,kind,checkpoint,subject_role/subject_roles,references (reference NAMES). A default effect is output_quality/subject_output_available. Output quality permits only that checkpoint. execution_effect requires explicit consumer_completed or after_<public function name> from the complete authorized public catalog, not a version/alias/path or observed trace subset. Explicit null, unknown names and mixed kind/checkpoint pairs are rejected; no automatic correction. Normalize via the shared effect_checkpoint/normalize_critic. No execution_effect is invented."
  }
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a2_guide_prepare"]}
```


## conditional_deliverables

{"when": "submit.status is prepared", "files": ["target.json", "prepare_inputs.py", "critic.json", "critic.py", "critic_fixtures.jsonl"]}

## trace_sources

[{"execution_id": "fix_2", "view_program_id": "fix", "source_program_hash": "fix", "record_id": "direction:perception:T01", "source_query": {"source": "sample:fix"}}]

## sampled_programs

[{"source_program_hash": "fix", "record_ids": ["direction:perception:T01"], "execution_ids": ["fix_2"], "view_program_ids": ["fix"], "source_query": {"source": "sample:fix"}}]

## Available materials

{"available_sections": ["a2_guide_critic", "a2_guide_design", "a2_guide_prepare", "a2_guides", "authoring", "baseline", "conditional_deliverables", "context_catalog", "deliverables", "directions", "evidence_mapping", "feedback", "historical_evaluations", "objective", "pool_notes", "program", "public_background", "record_binding", "record_summary", "reference_capabilities", "references", "sampled_programs", "scene", "stage_status", "submission_contract", "tools", "trace_sources"], "sources": ["helper:authoring.py", "helper:critic_math.py", "helper:case_data.py", "sample:fix"], "query_types": ["sections", "tools", "records", "source", "cases", "materials"]}

## Deliver and check

["submit.json"]

{
  "reader": "packet_read({\"sections\": [\"context_catalog\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": null,
  "self_test": "self_test({})",
  "materials": "packet_read({\"materials\":{\"operations\":[\"EXACT_OPERATION\"]},\"view\":\"summary\"})",
  "prepared_reader": "packet_read({\"sections\":[\"prepared\"],\"fields\":[\"version\",\"summary\",\"preview\",\"preparation_contract\"]})",
  "case_reader": "packet_read({\"cases\":[\"case_01\"],\"case_fields\":[\"inputs\",\"context\"]})",
  "status": "packet_read({\"sections\":[\"stage_status\"]})",
  "guide": "packet_read({\"sections\": [\"a2_guide_design\"]})",
  "self_test_applicability": "Only this issued problem can be prepared and checked. Prepared needs a complete current-byte receipt; blocked uses evidence and no scientific receipt.",
  "records": "packet_read({\"records\":[\"direction:perception:T01\"]})"
}

Submit prepared with a current passing receipt, or a justified blocked delivery.

Use native packet_read for the current activity's issued stage guide or a concrete needed fact; combine related evidence when useful. If incomplete, call the returned next_query unchanged. source_version identifies the issued packet; version for pagination must equal export_version. Changing selectors, fields or summary/full view starts a fresh query without offset/version. Records return full selected L2, including ordinary values and L3 descriptions. Explicit record_assets with full reads only selected assets as text or verified files. Cases/materials keep their original summary/full semantics. An export is distinct from fully displaying it.

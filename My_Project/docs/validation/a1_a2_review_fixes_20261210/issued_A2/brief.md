# A2 stage brief

Source version: 8957b38d41fe6ccf8a447a5e447fd00f83f0ca9c74602c2bc22e307ed0459b84

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A2 can resolve its own authorized references.

## objective

{"task": "Recover the synthetic scalar using observed public evidence", "problem": {"Q": "perception", "evidence_refs": ["global:T01:F01"], "id": "p02", "problem": "Recorded scalar selection is insufficient", "tool_goal": {"function": "Select the independently correct scalar", "functional_requirements": ["Preserve the observed scalar exactly"], "inputs": "Public observed scalar", "outputs": "Selected scalar", "search_space": "Any public evidence based computation"}, "use_plan": "Consumer reads the scalar"}, "target": null}

## program

{"entry": {"program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "file": "inputs/programs/d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa/code.py", "inherited_aliases": {}}, "functions": [{"name": "run_task", "line": 1}], "inherited_aliases": {}}

## record_binding

{"packet_id": "bf1301ec3fb2b6cc71647ec2964959f8a3b0b39d06704858f5227e96c6161417", "snapshot_id": "6ad945a28c097b8b41a8356cb52d884719e2e633bd24b1702bb65bd79f276d7e", "scope": "direction/perception", "root": "inputs/rebuffer/directions/perception/", "manifest_sha256": "bf14fe2c25fd802e3c87fdcea5fadc19ece8b7e4f186173757ce768571d1b97c"}

## record_summary

{"packet_id": "bf1301ec3fb2b6cc71647ec2964959f8a3b0b39d06704858f5227e96c6161417", "snapshot_id": "6ad945a28c097b8b41a8356cb52d884719e2e633bd24b1702bb65bd79f276d7e", "scope": "direction/perception", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["wave"], "selected_execution_set_id": "cdbf9276d3f5db54436fd93d0d3b758fa66e59356aae809f30fc5e519edef4b9", "sampled_records": {"denominator": 36, "executions": 36, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 36, "success_n": 0, "task_outcomes": {"failure": 36}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 40, "executions": 40, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 40, "success_n": 0, "task_outcomes": {"failure": 40}}, "official_cohorts": [{"programs": [{"denominator": 40, "executions": 40, "fresh_execution_n": 40, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "progress_missing_n": 0, "progress_present_n": 40, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 40}}], "wave_id": "wave"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 36, "generated_tool_calls": 72, "record_ids": ["direction:perception:T01", "direction:perception:T02", "direction:perception:T03", "direction:perception:T04", "direction:perception:T05", "direction:perception:T06", "direction:perception:T07", "direction:perception:T08", "direction:perception:T09", "direction:perception:T10", "direction:perception:T11", "direction:perception:T12", "direction:perception:T13", "direction:perception:T14", "direction:perception:T15", "direction:perception:T16", "direction:perception:T17", "direction:perception:T18", "direction:perception:T19", "direction:perception:T20", "direction:perception:T21", "direction:perception:T22", "direction:perception:T23", "direction:perception:T24", "direction:perception:T25", "direction:perception:T26", "direction:perception:T27", "direction:perception:T28", "direction:perception:T29", "direction:perception:T30", "direction:perception:T31", "direction:perception:T32", "direction:perception:T33", "direction:perception:T34", "direction:perception:T35", "direction:perception:T36"], "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "tools": [{"calls": 72, "execution_effect": {"joint_outcomes": {}, "known_coverage": null, "outcomes": {}, "requested": false, "status": "not_requested"}, "executions_with_calls": 36, "output_quality": {"joint_outcomes": {}, "known_coverage": 1.0, "outcomes": {"fail": 72}, "requested": true, "status": "observed"}, "query": {"records": ["direction:perception:T01:F01", "direction:perception:T01:F02", "direction:perception:T02:F01", "direction:perception:T02:F02", "direction:perception:T03:F01", "direction:perception:T03:F02", "direction:perception:T04:F01", "direction:perception:T04:F02", "direction:perception:T05:F01", "direction:perception:T05:F02", "direction:perception:T06:F01", "direction:perception:T06:F02", "direction:perception:T07:F01", "direction:perception:T07:F02", "direction:perception:T08:F01", "direction:perception:T08:F02", "direction:perception:T09:F01", "direction:perception:T09:F02", "direction:perception:T10:F01", "direction:perception:T10:F02", "direction:perception:T11:F01", "direction:perception:T11:F02", "direction:perception:T12:F01", "direction:perception:T12:F02", "direction:perception:T13:F01", "direction:perception:T13:F02", "direction:perception:T14:F01", "direction:perception:T14:F02", "direction:perception:T15:F01", "direction:perception:T15:F02", "direction:perception:T16:F01", "direction:perception:T16:F02", "direction:perception:T17:F01", "direction:perception:T17:F02", "direction:perception:T18:F01", "direction:perception:T18:F02", "direction:perception:T19:F01", "direction:perception:T19:F02", "direction:perception:T20:F01", "direction:perception:T20:F02", "direction:perception:T21:F01", "direction:perception:T21:F02", "direction:perception:T22:F01", "direction:perception:T22:F02", "direction:perception:T23:F01", "direction:perception:T23:F02", "direction:perception:T24:F01", "direction:perception:T24:F02", "direction:perception:T25:F01", "direction:perception:T25:F02", "direction:perception:T26:F01", "direction:perception:T26:F02", "direction:perception:T27:F01", "direction:perception:T27:F02", "direction:perception:T28:F01", "direction:perception:T28:F02", "direction:perception:T29:F01", "direction:perception:T29:F02", "direction:perception:T30:F01", "direction:perception:T30:F02", "direction:perception:T31:F01", "direction:perception:T31:F02", "direction:perception:T32:F01", "direction:perception:T32:F02", "direction:perception:T33:F01", "direction:perception:T33:F02", "direction:perception:T34:F01", "direction:perception:T34:F02", "direction:perception:T35:F01", "direction:perception:T35:F02", "direction:perception:T36:F01", "direction:perception:T36:F02"]}, "runtime": {"attempted": 72, "statuses": {"returned": 72}}, "tool_version": "9ae1fbd5cad996c298caabee9a8a3ffbcf5d8f7fbe0d0934fa511626e8ad1bee"}], "view_program_ids": ["d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["direction:perception:statistics"]}}

## incumbent_sample_coverage

{"source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "status": "sampled"}

## pool_notes

{}

## context_catalog

{"source_identity": "95f28de143bcf49e23fca720896c9a4feff7ad476a38e159f8331561d83648ee", "entry_count": 108, "operations": [{"operation": "get_env_observation", "contexts": 72}, {"operation": "navigate_relative", "contexts": 36}], "structure_kind": "example_not_JSON_Schema", "examples": [{"entry_id": "002a6089f2d3389db0a5b1b520a1b3167572d54aa8129bf37cf651762ff1e352", "capture_id": "c3", "execution_id": "e33", "seed": 1, "outcome": "failure", "program": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "operation": "get_env_observation", "sha256": "a5150de7086cd9729d2299364b3fc9d6ba951ba7fa5a912eafba982335269bbf"}, {"entry_id": "053a356f4c97dc47b5af175045a41e18f79bf38e6935b54a6796573a062155f1", "capture_id": "c2", "execution_id": "e19", "seed": 1, "outcome": "failure", "program": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "operation": "navigate_relative", "sha256": "bfed1c7d8b7b5275f8b24a2cb172686f482aea869f5ec8895ed70cfd421e1226"}, {"entry_id": "056ec292def2a2109412d6b60f8a359ba7484d661e5eebeb2ed8685687df56b0", "capture_id": "c1", "execution_id": "e03", "seed": 1, "outcome": "failure", "program": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "operation": "get_env_observation", "sha256": "9ed82e7bcbb08f0fa9d1f7e6de393bfc29910b33521c5d84ea2c14bbea292440"}], "displayed_examples": 3, "full_catalog_query": {"sections": ["context_catalog"]}, "material_projection": {"scope": "material_fields selects decoded context keys, not catalog entry metadata", "return_value_field": "observation", "discovery": "A summary material read returns available_fields for each exact context. Omit material_fields to discover them.", "entry_metadata": "entry_id, execution_id, seed, outcome and program are returned separately; do not put them in material_fields.", "selection": "Choose exactly one of operations or entry_ids, using the exact registered identifiers."}}

## evidence_mapping

[{"source_ref": "global:T01:F01", "current_queries": ["direction:perception:T01:F01", "direction:perception:T01:F02", "direction:perception:T01:F03"]}]

## public_background

"All earlier public captures of these selected executions are authorized; context_catalog lists exact scope."

## submission_contract

{"file": "outputs/submission/submit.json", "prepared": {"example": {"status": "prepared"}, "required_files": ["submit.json", "target.json", "prepare_inputs.py", "critic.json", "critic.py", "critic_fixtures.jsonl"], "receipt_required": true}, "blocked": {"required_fields": ["status", "reason_code", "detail", "evidence_refs"], "status_value": "blocked", "reason_code_enum": ["public_input_unavailable", "evaluation_evidence_unavailable", "goal_contract_conflict"], "reason_code_type": "one enum string, not an array", "detail_rule": "Concrete nonempty unresolved limitation within the shared text limit.", "detail_max_characters": 4000, "evidence_refs_rule": "Use exact authorized IDs from this problem's issued evidence or validated original A1 references; do not copy an example ID.", "evidence_refs_min": 1, "evidence_refs_max": 36, "required_files": ["submit.json"], "receipt_required": false}, "optional_files": ["direction_notes.json"]}

## tools

[{"alias": "pool_tool_01", "version": "9ae1fbd5cad996c298caabee9a8a3ffbcf5d8f7fbe0d0934fa511626e8ad1bee", "signature": "run(inputs)", "purpose": "existing scalar estimator", "locked": false, "side_effect": null, "interface": {}, "dependencies": [], "contract_query": {"tools": ["pool_tool_01"]}}, {"alias": "get_env_observation", "version": "lift2.get_env_observation@1", "signature": "() -> 'tuple[np.ndarray, np.ndarray]'", "purpose": "Return native 160x120 ego RGB and metric depth images in metres.", "locked": true, "side_effect": "read", "interface": {}, "dependencies": ["camera"], "contract_query": {"tools": ["get_env_observation"]}}, {"alias": "navigate_relative", "version": "lift2.navigate_relative@1", "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'", "purpose": "Attempt one bounded base adjustment in the robot's current local frame: +forward_m is forward, +lateral_m is left, and +delta_yaw turns left. Translation is limited to 1 m and yaw to 45 degrees per call. It uses the same full-scene 2 cm occupancy map and Lift2 footprint as navigate_to_pose, tries no fallback candidates, and reports success only within 0.01 m and 3 degrees by default. Optional fina", "locked": true, "side_effect": "robot_motion", "interface": {}, "dependencies": ["base_motion", "base_state"], "contract_query": {"tools": ["navigate_relative"]}}]

## scene

{"scene_entity_binding": null, "scene_entity_names": null, "scene_entity_validation": null}

## reference_capabilities

[{"profile": "body_angular_velocity", "semantic": "body_angular_velocity", "frame": "world", "unit": "rad/s", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "body_linear_velocity", "semantic": "body_com_linear_velocity", "frame": "world", "unit": "m/s", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "camera_state", "semantic": "camera_pose_calibration_and_frame", "frame": "world", "unit": "record", "subject_kind": "camera", "selectors": {"time_binding": "Host reference-binding selector from the verified anchor capture; not a required public tool input", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "closed_angle_residual", "semantic": "closed_angle_residual", "frame": "joint", "unit": "deg", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "closed_distance_residual", "semantic": "closed_distance_residual", "frame": "joint", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "collider_bounds", "semantic": "conservative_collider_aabb_min_max", "frame": "world", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "contact_forces", "semantic": "sensor_normal_force_vectors", "frame": "world", "unit": "N", "subject_kind": "entity", "selectors": {"sensor_id": "required exact first body ID of a captured sensor/target pair", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "contact_points", "semantic": "sensor_contact_point_records", "frame": "world", "unit": "record", "subject_kind": "entity", "selectors": {"sensor_id": "required exact first body ID of a captured sensor/target pair", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "entity_orientation", "semantic": "entity_orientation_xyzw", "frame": "world", "unit": "unit_quaternion", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "entity_origin", "semantic": "entity_origin", "frame": "world", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "held_target", "semantic": "native_target_held", "frame": "robot", "unit": "bool", "subject_kind": "entity", "selectors": {"arm_binding": "public arm field (default context.arm)", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "historical_ik", "semantic": "historical_ik_state", "frame": "robot", "unit": "snapshot", "subject_kind": "robot", "selectors": {"robot_id": "exact catalog robot ID, alternative to entity_binding", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_anchor", "semantic": "joint_anchor", "frame": "world", "unit": "m", "subject_kind": "joint", "selectors": {"joint_id": "optional exact catalog joint ID attached to the bound entity", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_axis", "semantic": "joint_axis", "frame": "world", "unit": "unit_vector", "subject_kind": "joint", "selectors": {"joint_id": "optional exact catalog joint ID attached to the bound entity", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_geometric_position", "semantic": "geometric_joint_coordinate", "frame": "joint", "unit": null, "subject_kind": "joint", "selectors": {"joint_id": "optional exact catalog joint ID attached to the bound entity", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_limits", "semantic": "authored_lower_upper", "frame": "joint", "unit": null, "subject_kind": "joint", "selectors": {"joint_id": "optional exact catalog joint ID attached to the bound entity", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_position", "semantic": "joint_position", "frame": "joint", "unit": null, "subject_kind": "joint", "selectors": {"joint_id": "optional exact catalog joint ID attached to the bound entity", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "joint_transverse_distance", "semantic": "joint_transverse_distance", "frame": "joint", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "opening_angle_from_closed", "semantic": "opening_angle_from_closed", "frame": "joint", "unit": "deg", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "opening_distance_from_closed", "semantic": "opening_distance_from_closed", "frame": "joint", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "part_structure", "semantic": "authored_part_records", "frame": "asset", "unit": "record", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "robot_state", "semantic": "articulation_links_and_joints", "frame": "robot", "unit": "record", "subject_kind": "robot", "selectors": {"robot_id": "exact catalog robot ID, alternative to entity_binding", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "rotation_since_reset", "semantic": "rotation_since_reset", "frame": "world", "unit": "deg", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "surface_bounds", "semantic": "visual_vertex_aabb_min_max", "frame": "world", "unit": "m", "subject_kind": "entity", "selectors": {"entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "visible_geometry", "semantic": "visible_obb_center", "frame": "world", "unit": "m", "subject_kind": "entity", "selectors": {"camera_binding": "required public-context selector, normally context.input_camera", "time_binding": "Host reference-binding selector from the verified anchor capture; not a required public tool input", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}, {"profile": "visible_mask", "semantic": "visible_mask", "frame": "image", "unit": "bool", "subject_kind": "entity", "selectors": {"camera_binding": "required public-context selector, normally context.input_camera", "time_binding": "Host reference-binding selector from the verified anchor capture; not a required public tool input", "entity_binding": "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id", "entity_id": "exact recorded entity or joint ID, alternative to entity_binding"}}]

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
   injected catalog's selector definitions. These describe how to request an allowed
   reference, not whether it exists for every case. Check availability through the
   existing reference inventory or an exact authorized query before relying on it.
   Inspect a relevant batch when needed. Separate public inputs,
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

[{"execution_id": "e33", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T01", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e32", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T02", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e09", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T03", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e14", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T04", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e12", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T05", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e22", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T06", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e10", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T07", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e01", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T08", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e17", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T09", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e03", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T10", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e19", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T11", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e16", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T12", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e05", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T13", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e00", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T14", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e36", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T15", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e24", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T16", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e21", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T17", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e31", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T18", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e28", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T19", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e37", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T20", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e18", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T21", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e30", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T22", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e06", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T23", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e08", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T24", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e27", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T25", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e34", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T26", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e29", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T27", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e04", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T28", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e15", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T29", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e02", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T30", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e23", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T31", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e38", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T32", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e25", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T33", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e39", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T34", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e13", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T35", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}, {"execution_id": "e07", "view_program_id": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_id": "direction:perception:T36", "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}]

## sampled_programs

[{"source_program_hash": "d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa", "record_ids": ["direction:perception:T01", "direction:perception:T02", "direction:perception:T03", "direction:perception:T04", "direction:perception:T05", "direction:perception:T06", "direction:perception:T07", "direction:perception:T08", "direction:perception:T09", "direction:perception:T10", "direction:perception:T11", "direction:perception:T12", "direction:perception:T13", "direction:perception:T14", "direction:perception:T15", "direction:perception:T16", "direction:perception:T17", "direction:perception:T18", "direction:perception:T19", "direction:perception:T20", "direction:perception:T21", "direction:perception:T22", "direction:perception:T23", "direction:perception:T24", "direction:perception:T25", "direction:perception:T26", "direction:perception:T27", "direction:perception:T28", "direction:perception:T29", "direction:perception:T30", "direction:perception:T31", "direction:perception:T32", "direction:perception:T33", "direction:perception:T34", "direction:perception:T35", "direction:perception:T36"], "execution_ids": ["e33", "e32", "e09", "e14", "e12", "e22", "e10", "e01", "e17", "e03", "e19", "e16", "e05", "e00", "e36", "e24", "e21", "e31", "e28", "e37", "e18", "e30", "e06", "e08", "e27", "e34", "e29", "e04", "e15", "e02", "e23", "e38", "e25", "e39", "e13", "e07"], "view_program_ids": ["d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"], "source_query": {"source": "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"}}]

## Available materials

{"available_sections": ["a2_guide_critic", "a2_guide_design", "a2_guide_prepare", "a2_guides", "authoring", "baseline", "conditional_deliverables", "context_catalog", "deliverables", "directions", "evidence_mapping", "feedback", "historical_evaluations", "incumbent_sample_coverage", "objective", "pool_notes", "program", "public_background", "record_binding", "record_summary", "reference_capabilities", "references", "sampled_programs", "scene", "stage_status", "submission_contract", "tools", "trace_sources"], "sources": ["incumbent", "program:code.py", "runtime:runtime.py", "pool_tool_01", "helper:authoring.py", "helper:critic_math.py", "helper:case_data.py", "sample:d747f2e3a62e2fb45881f76f89310a9c60562eb476f7ea5885f224da2cb873aa"], "query_types": ["sections", "tools", "records", "source", "cases", "materials"]}

## Deliver and check

["submit.json"]

{
  "reader": "packet_read({\"sections\": [\"context_catalog\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": "packet_read({\"source\":\"incumbent\"})",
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

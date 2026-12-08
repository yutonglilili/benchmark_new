# A12 stage brief

Source version: 069d49b7e0eb36f2fb338415f8fa1e83ad584eaa6054891da9d03e434f3cabf8

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{
  "task": "scalar",
  "problem": null,
  "target": null
}

## program

{
  "entry": null,
  "functions": [],
  "inherited_aliases": {}
}

## program_results

{
  "06d56c7deb62be8a177d84f40803ec6e248cfffd68911ce86e43bd829a59f088": {
    "executions": 12,
    "outcomes": {
      "success": 4,
      "failure": 8
    }
  }
}

## directions

{
  "perception": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect selection; zero is not no task failures"
  },
  "navigation": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect selection; zero is not no task failures"
  },
  "manipulation": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect selection; zero is not no task failures"
  },
  "motion": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect selection; zero is not no task failures"
  },
  "recovery": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect selection; zero is not no task failures"
  }
}

## tools

[]

## scene

{
  "scene_entity_binding": null,
  "scene_entity_names": null,
  "scene_entity_validation": null
}

## reference_capabilities

[
  {
    "profile": "body_angular_velocity",
    "semantic": "body_angular_velocity",
    "frame": "world",
    "unit": "rad/s",
    "subject_kind": "entity"
  },
  {
    "profile": "body_linear_velocity",
    "semantic": "body_com_linear_velocity",
    "frame": "world",
    "unit": "m/s",
    "subject_kind": "entity"
  },
  {
    "profile": "camera_state",
    "semantic": "camera_pose_calibration_and_frame",
    "frame": "world",
    "unit": "record",
    "subject_kind": "camera"
  },
  {
    "profile": "closed_angle_residual",
    "semantic": "closed_angle_residual",
    "frame": "joint",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "closed_distance_residual",
    "semantic": "closed_distance_residual",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "collider_bounds",
    "semantic": "conservative_collider_aabb_min_max",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "contact_forces",
    "semantic": "sensor_normal_force_vectors",
    "frame": "world",
    "unit": "N",
    "subject_kind": "entity"
  },
  {
    "profile": "contact_points",
    "semantic": "sensor_contact_point_records",
    "frame": "world",
    "unit": "record",
    "subject_kind": "entity"
  },
  {
    "profile": "entity_orientation",
    "semantic": "entity_orientation_xyzw",
    "frame": "world",
    "unit": "unit_quaternion",
    "subject_kind": "entity"
  },
  {
    "profile": "entity_origin",
    "semantic": "entity_origin",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "held_target",
    "semantic": "native_target_held",
    "frame": "robot",
    "unit": "bool",
    "subject_kind": "entity"
  },
  {
    "profile": "historical_ik",
    "semantic": "historical_ik_state",
    "frame": "robot",
    "unit": "snapshot",
    "subject_kind": "robot"
  },
  {
    "profile": "joint_anchor",
    "semantic": "joint_anchor",
    "frame": "world",
    "unit": "m",
    "subject_kind": "joint"
  },
  {
    "profile": "joint_axis",
    "semantic": "joint_axis",
    "frame": "world",
    "unit": "unit_vector",
    "subject_kind": "joint"
  },
  {
    "profile": "joint_geometric_position",
    "semantic": "geometric_joint_coordinate",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_limits",
    "semantic": "authored_lower_upper",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_position",
    "semantic": "joint_position",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_transverse_distance",
    "semantic": "joint_transverse_distance",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "opening_angle_from_closed",
    "semantic": "opening_angle_from_closed",
    "frame": "joint",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "opening_distance_from_closed",
    "semantic": "opening_distance_from_closed",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "part_structure",
    "semantic": "authored_part_records",
    "frame": "asset",
    "unit": "record",
    "subject_kind": "entity"
  },
  {
    "profile": "robot_state",
    "semantic": "articulation_links_and_joints",
    "frame": "robot",
    "unit": "record",
    "subject_kind": "robot"
  },
  {
    "profile": "rotation_since_reset",
    "semantic": "rotation_since_reset",
    "frame": "world",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "surface_bounds",
    "semantic": "visual_vertex_aabb_min_max",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "visible_geometry",
    "semantic": "visible_obb_center",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "visible_mask",
    "semantic": "visible_mask",
    "frame": "image",
    "unit": "bool",
    "subject_kind": "entity"
  }
]

## a12_guides

[
  {
    "section": "a12_guide_diagnose",
    "file": "inputs/stage/a12_guides/01_diagnose_route.md",
    "query": {
      "sections": [
        "a12_guide_diagnose"
      ]
    }
  },
  {
    "section": "a12_guide_design",
    "file": "inputs/stage/a12_guides/02_contract_evaluation.md",
    "query": {
      "sections": [
        "a12_guide_design"
      ]
    }
  },
  {
    "section": "a12_guide_prepare",
    "file": "inputs/stage/a12_guides/03_prepare_cases.md",
    "query": {
      "sections": [
        "a12_guide_prepare"
      ]
    }
  },
  {
    "section": "a12_guide_critic",
    "file": "inputs/stage/a12_guides/04_critic_verify.md",
    "query": {
      "sections": [
        "a12_guide_critic"
      ]
    }
  }
]

# a12_guide_diagnose

Goal: choose the smallest useful change at the actual failure boundary.

1. Identify the earliest unmet condition in the complete task execution using
   the current program, execution facts, and public observations. Separate task
   failure, API execution failure, unavailable evidence, and tool rejection.
2. Check the exact current consumer and tool version before asserting that a
   field, behavior, or capability is absent. Batch-read only the relevant code,
   contract, and record fragments; do not repeat a broad repository survey.
3. Ask whether existing outputs already support the required decision. If the
   error is in invocation, branching, state refresh, stopping, or fallback,
   route it to program integration. If the capability exists but its output
   quality or coverage is inadequate, revise that tool. Create a new capability
   only when an actual consumer needs something existing tools cannot provide.
4. A4 being able to reimplement an algorithm does not prove the tool pool is
   sufficient. A substantial reusable estimator/planner belongs in the tool
   decision; a small control-flow repair does not need a new tool.
5. Select zero to three problems by expected relevance to the measured failure.
   Reuse a correct deterministic capability. Do not fill a quota or use READY
   as proof of physical task sufficiency.

For each selected problem, retain the observed failure, exact consumer, missing
capability, and expected decision change in the existing problem/use_plan fields.
For zero problems, record the known evidence, a supported integration change
if any, why no tool problem is currently justified, and unresolved uncertainty
in integration_note. Do not claim capability sufficiency without evidence.
Then submit directly for Host manifest validation. Do not invoke a per-problem
scientific self-test without a problem, create dummy artifacts, or load the
remaining capability-design guides. Do not erase an already-prepared problem
to bypass a later critic defect; frozen-problem consistency still applies.

If the previous round chose integration-only but the same failure remains,
recheck whether the change was correctly applied and whether capability
sufficiency was supported. This is a reassessment, not an automatic tool quota.
Next: a12_guide_design for each selected problem.

## Authoritative format reference

```json
{
  "manifest": {
    "file": "problems.json",
    "min_problems": 0,
    "max_problems": 3,
    "fields": [
      "id",
      "Q",
      "problem",
      "use_plan"
    ],
    "ids": "consecutive p01..p03 when nonempty",
    "directions": [
      "perception",
      "navigation",
      "manipulation",
      "motion",
      "recovery"
    ],
    "text_max_characters": 4000,
    "integration_note": {
      "type": "string",
      "required_when": "problems is empty",
      "nonempty_when": "problems is empty",
      "max_characters": 4000
    },
    "zero_problem_route": "Submit the manifest and short integration_note directly for Host acceptance; no per-problem files or scientific self_test."
  },
  "lifecycle": "Zero problems: submit the manifest and short integration_note for Host acceptance; no critic self_test. Actual problems: first successful prepare freezes problem/use_plan,target,preparer and full real cases; then critic/independent fixtures; native self_test must pass current bytes, original accept_critic freezes epoch. stage_status.manifest_valid reports current format only; checked_current_bytes is per problem, not final A12 acceptance. Unfinished other declarations do not invalidate this problem's receipt. No automatic unfreezing or deletion of already-prepared problems."
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a12_guide_design"]}
```


## conditional_deliverables

{
  "when": "problems is nonempty",
  "files": [
    "problems/pXX/target.json",
    "problems/pXX/prepare_inputs.py",
    "problems/pXX/critic.json",
    "problems/pXX/critic.py",
    "problems/pXX/critic_fixtures.jsonl"
  ]
}

## Available materials

{"available_sections": ["a12_guide_critic", "a12_guide_design", "a12_guide_diagnose", "a12_guide_prepare", "a12_guides", "authoring", "baseline", "conditional_deliverables", "deliverables", "directions", "feedback", "objective", "program", "program_results", "reference_capabilities", "references", "results", "scene", "stage_status", "tools"], "sources": ["helper:authoring.py", "helper:critic_math.py", "helper:case_data.py"], "query_types": ["sections", "tools", "source", "cases", "materials"]}

## Deliver and check

["problems.json"]

{
  "reader": "packet_read({\"sections\": [\"objective\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": null,
  "self_test": "self_test({\"problem_id\":\"p01\"})",
  "materials": "packet_read({\"materials\":{\"operations\":[\"EXACT_OPERATION\"]},\"view\":\"summary\"})",
  "prepared_reader": "packet_read({\"sections\":[\"prepared\"],\"fields\":[\"version\",\"preview\",\"preparation_contract\",\"summary\"],\"problem_id\":\"p01\"})",
  "case_reader": "packet_read({\"cases\":[\"case_01\"],\"case_fields\":[\"inputs\",\"context\"],\"problem_id\":\"p01\"})",
  "status": "packet_read({\"sections\":[\"stage_status\"]})",
  "guide": "packet_read({\"sections\": [\"a12_guide_design\"]})",
  "self_test_applicability": "Only actual declared problems use per-problem self_test; zero problems submit problems.json and integration_note directly for Host acceptance."
}

Zero problems: submit problems.json with integration_note for Host manifest/frozen-problem acceptance, without critic self_test. Actual problems: each final problem's current bytes must pass Host self_test; then submit and stop.

Use native packet_read for the current activity's issued stage guide or a concrete needed fact; combine related evidence when useful. If incomplete, call the returned next_query unchanged. source_version identifies the issued packet; version for pagination must equal export_version. Changing selectors, fields or summary/full view starts a fresh query without offset/version. Records return full selected L2, including ordinary values and L3 descriptions. Explicit record_assets with full reads only selected assets as text or verified files. Cases/materials keep their original summary/full semantics. An export is distinct from fully displaying it.

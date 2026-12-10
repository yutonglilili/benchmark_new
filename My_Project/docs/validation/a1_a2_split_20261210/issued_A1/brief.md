# A1 stage brief

Source version: 6d7b94918b71b8fdb41ea3c35eba14fcad23ce7bc948c261873c8ae06e0006b5

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A2 can resolve its own authorized references.

## objective

{"task": "scalar task", "problem": null, "target": null}

## program

{"entry": null, "functions": [], "inherited_aliases": {}}

## record_binding

{"packet_id": "d0dfc2aeda6f647c3703fb5e41d9ede99c4bd167a5e0a4130726fe0d529384c7", "snapshot_id": "fdc671c0718034d014f6d44399399a0147626d96da138b4f4c2aec6d1dbef0d8", "scope": "global", "root": "inputs/rebuffer/global/", "manifest_sha256": "9754aa4f33eac4a8dc1203f90bff25f0cced7c344bbd502b41117f65d21fbba3"}

## record_summary

{"packet_id": "d0dfc2aeda6f647c3703fb5e41d9ede99c4bd167a5e0a4130726fe0d529384c7", "snapshot_id": "fdc671c0718034d014f6d44399399a0147626d96da138b4f4c2aec6d1dbef0d8", "scope": "global", "schema_version": "ours-public-execution-v4-public-context", "layout_revision": "ours-three-level-records-v3-audit", "summary_revision": "program-usage-cohort-provenance-v1", "source_waves": ["fixture-0"], "selected_execution_set_id": "0635e55947cf5e90ee6245c68e9b72912908a62d39a0ce1b73d91d43e3981be8", "sampled_records": {"denominator": 2, "executions": 2, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 2, "success_n": 0, "task_outcomes": {"failure": 2}}, "history_records": {"coverage": "recent three waves, deduplicated by execution_id", "denominator": 2, "executions": 2, "mean_progress": 0.0, "mean_progress_exact": "0", "progress_missing_n": 0, "progress_present_n": 2, "success_n": 0, "task_outcomes": {"failure": 2}}, "official_cohorts": [{"programs": [{"denominator": 2, "executions": 2, "fresh_execution_n": 2, "mean_progress": 0.0, "mean_progress_exact": "0", "program_id": "fix", "progress_missing_n": 0, "progress_present_n": 2, "reused_execution_n": 0, "success_n": 0, "task_outcomes": {"failure": 2}}], "wave_id": "fixture-0"}], "sampled_program_statistics": [{"coverage": "selected sample only", "executions": 2, "generated_tool_calls": 0, "record_ids": ["global:T01", "global:T02"], "source_program_hash": "fix", "tools": [], "view_program_ids": ["fix"]}], "coverage": "Selected traces only; absence from this sample does not establish absence of calls.", "structure": "L1 batch facts; L2 traces/fragments/statistics; L3 explicit registered assets.", "statistics_query": {"records": ["global:statistics"]}}

## pool_notes

{}

## program_results

{"fix": {"executions": 2, "outcomes": {"failure": 2}}}

## context_catalog

{"source_identity": "baa644d2c6c20dfedf234bf8ae37eb3426c9ed42f8531a02ec97cf4fb5174a74", "entry_count": 2, "operations": [{"operation": "observe", "contexts": 2}], "structure_kind": "example_not_JSON_Schema", "examples": [{"entry_id": "643b6d92f1c4e69eead09dcc61bf47ec42ffbfb9fb6f9dcc1f5cff6712697ac5", "capture_id": "capture_1", "execution_id": "fix_2", "seed": 2, "outcome": "failure", "program": "fix", "operation": "observe", "sha256": "d1b60b85eba1dee25d03cfeed3fd57100f04b189fbb43a8d5b82d698a14dd18d"}, {"entry_id": "78c0fbb7cf5e50bd116d936a1b7f3fe5a2ba79ebe725a48213368eca8712df85", "capture_id": "capture_1", "execution_id": "fix_1", "seed": 1, "outcome": "failure", "program": "fix", "operation": "observe", "sha256": "c1d9b8ae2b35aa67b0c2396a91beacd9cdc8a506176e97a725e982be38aa1c32"}], "displayed_examples": 2, "full_catalog_query": {"sections": ["context_catalog"]}, "material_projection": {"scope": "material_fields selects decoded context keys, not catalog entry metadata", "return_value_field": "observation", "discovery": "A summary material read returns available_fields for each exact context. Omit material_fields to discover them.", "entry_metadata": "entry_id, execution_id, seed, outcome and program are returned separately; do not put them in material_fields.", "selection": "Choose exactly one of operations or entry_ids, using the exact registered identifiers."}}

## directions

{"perception": {"trace_count": 0, "result_count": 0, "scope": "original generated-tool Q/effect selection; zero is not no task failures"}, "navigation": {"trace_count": 0, "result_count": 0, "scope": "original generated-tool Q/effect selection; zero is not no task failures"}, "manipulation": {"trace_count": 0, "result_count": 0, "scope": "original generated-tool Q/effect selection; zero is not no task failures"}, "motion": {"trace_count": 0, "result_count": 0, "scope": "original generated-tool Q/effect selection; zero is not no task failures"}, "recovery": {"trace_count": 0, "result_count": 0, "scope": "original generated-tool Q/effect selection; zero is not no task failures"}}

## submission_contract

{"file": "problems.json", "min_problems": 0, "max_problems": 3, "fields": ["id", "Q", "problem", "use_plan", "tool_goal", "evidence_refs"], "ids": "consecutive p01..p03 when nonempty", "tool_goal": {"function": "nonempty text", "inputs": "public online inputs and time/units", "outputs": "normal/rejection semantics", "functional_requirements": ["indispensable condition"], "search_space": "open implementation choices"}, "evidence_refs": "1–36 distinct exact trace/fragment IDs in the issued global package", "directions": ["perception", "navigation", "manipulation", "motion", "recovery"], "text_max_characters": 4000, "integration_note": {"type": "string", "required_when": "problems is empty", "nonempty_when": "problems is empty", "max_characters": 4000}, "zero_problem_route": "Submit the manifest and short integration_note directly for Host acceptance; no per-problem files or scientific self_test."}

## trace_sources

[{"execution_id": "fix_2", "view_program_id": "fix", "source_program_hash": "fix", "record_id": "global:T01", "source_query": {"source": "sample:fix"}}, {"execution_id": "fix_1", "view_program_id": "fix", "source_program_hash": "fix", "record_id": "global:T02", "source_query": {"source": "sample:fix"}}]

## sampled_programs

[{"source_program_hash": "fix", "record_ids": ["global:T01", "global:T02"], "execution_ids": ["fix_2", "fix_1"], "view_program_ids": ["fix"], "source_query": {"source": "sample:fix"}}]

## Available materials

{"available_sections": ["context_catalog", "deliverables", "directions", "feedback", "objective", "pool_notes", "program", "program_results", "record_binding", "record_summary", "results", "sampled_programs", "submission_contract", "tools", "trace_sources"], "sources": ["sample:fix"], "query_types": ["sections", "tools", "records", "source", "materials"]}

## Deliver and check

["problems.json"]

{
  "reader": "packet_read({\"sections\": [\"context_catalog\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": null,
  "self_test": null,
  "records": "packet_read({\"records\":[\"global:T01\"]})"
}

Submit only problems.json; no scientific self_test.

Use native packet_read for the current activity's issued stage guide or a concrete needed fact; combine related evidence when useful. If incomplete, call the returned next_query unchanged. source_version identifies the issued packet; version for pagination must equal export_version. Changing selectors, fields or summary/full view starts a fresh query without offset/version. Records return full selected L2, including ordinary values and L3 descriptions. Explicit record_assets with full reads only selected assets as text or verified files. Cases/materials keep their original summary/full semantics. An export is distinct from fully displaying it.

# Repair the complete program and prepare offline tool development

Read the task, plan, actual program, relevant traces and previous preparation errors.
This compatibility stage edits the caller and observation/control wiring only.
Retain the supplied numerical tool algorithms and transparent extraction adapters;
the next offline tool stage edits their numerical implementation.

Inspect the whole execution path. Fix known shape/arithmetic errors, stale inputs,
ignored action results, premature stopping and ineffective recovery. Update every
consumer when an interface changes. Preserve useful measured improvements; do not
confuse a downstream failure with evidence that all previous changes were wrong.
A major rewrite is allowed when justified by the task and traces.

Read execution-budget.json. An inherited shorter cutoff is editable program code.
Schedule bounded useful actions and cleanup against the supplied duration, using
measured costs. Observe after actions when the next decision needs new state;
failed actions may have moved partially. Contact feedback is not proof of target
identity or a stable grasp. Missing measurements remain explicitly unavailable.

Prepare numerical tools for offline iterations: pass required public inputs,
retain fixed anchors only where intended, and make outputs actually control their
consumer. Do not replace a selected tool's decisions downstream while claiming it
owns them. Check input_capture_requirements and update all relevant call sites.

Deliver policy.py, registry.json, tools/<ID>.py, contracts/<ID>.json, plan.json and
extraction.json when extracting. Keep stable tool IDs/origins. Record substantial
changes and outstanding problems in plan.json.preparation_changes. Start from
prepared_plan when supplied: it already maps selected extractions to registered
tool IDs. The feedback plan describes the earlier discovery decision and may have
an empty tool_targets list before extraction; do not copy it over the prepared
plan. Preserve selected targets and optimization metadata while updating the
implementation coherently. Check that every selected tool has an entry in both
plan.json.tool_targets and registry.json.tools.

Registry: {"tools":{"t001":{"name":"geometry","origin":"supplied origin",
 "call_sites":["site"]}}}.
Contract: {"name":"geometry","purpose":"downstream use","replayable":true,
 "input_notes":"types/frames/units","output_notes":"output meaning",
 "replay_comparison":{"mode":"exact"}}.
Each tool exposes run(inputs). Import runtime before using runtime.call_tool;
the runner does not inject that name. Every call uses a registered call_site_id.
Contract name matches the registry name.
Optional output_schema supports type (dict/list/tuple/array/number/string/bool),
required, properties, items, shape, finite,
minimum, maximum and nullable (boolean; true explicitly permits None).
array means NumPy ndarray; tuple/list retain their actual types.
Optional replay_comparison supports mode, atol, rtol, position_path, rotation_path.
Do not invent unsupported schema fields.

The controller supplies extraction.json as a JSON list and original reference modules.
Keep its entries in the supplied format, e.g. [{"candidate_id":"c1",
"source_ref":"code:...","tool_id":"t001","mode":"function"}]. The candidate_id,
source_ref, tool_id and mode remain top-level fields of each entry; preserve any
additional adapter fields and origin mapping. Function adapters capture args/kwargs;
region adapters bind explicit input_names and
consume output_names. Coordinated edits may restructure the implementation/caller
coherently; legacy edits preserve exact adapters and original numerical behavior.
Keep pure dependencies in the same registered module. The edited program will
provide new captures for the subsequent offline tool comparison.

Before submitting, run preparation_check.argv when supplied and resolve its
reported problems. Check actual input assembly and representative numerical calls
against the public API definitions. Report what the checks establish and what
remains untested; a failed motion or caught exception alone is not a task-success
signal. Mocked API tests and comments such as "verified" are not physical evidence.

# Diagnose the task and plan the next program revision

Read the public task, current program, source inventory and relevant execution
traces in the bound feedback. Identify the earliest failed required step, its
observed cause and what remains unknown. Check action results, observation freshness,
contact, actual endpoints, stopping conditions and recovery. Choose a coherent
repair; compare local edits with a structural rewrite when the strategy is unsuitable.

Select a supplied source package using skeleton_selection:
{"base_version":"available version","strategy":"inherit|merge|rewrite",
 "reference_versions":[],"reason":"evidence-based choice"}.
Describe the complete intended program change in policy_issue. The following
preparation stage can edit policy, tool algorithms, interfaces and consumers.
Separate changes needed to reach a tool from improvements to the tool itself.

Choose inner_decision={"action":"optimize_tools|outer_only","reason":"specific purpose"}.
Use outer_only with no selected inner targets when the needed repair is program
control. Pure computations may still be marked extract to prepare public tool
boundaries; extraction alone does not claim that an inner target was selected.
If inner_loop_required is true, select a substantive feasible numerical target.
The inner developer works offline: prepare recorded inputs, useful outputs and
read-only factual evidence, not an expectation of new robot executions in that loop.

Write plan.json only:
{
 "skeleton_selection":{"base_version":"available version","strategy":"inherit",
                       "reference_versions":[],"reason":"why"},
 "inner_decision":{"action":"optimize_tools","reason":"why"},
 "policy_issue":"program changes and evidence",
 "tool_candidates":[{"candidate_id":"c1","source_ref":"exact inventory reference",
   "disposition":"select|extract|blocked|not_relevant","reason":"why",
   "failure_hypothesis":"testable change","evidence_refs":["exact evidence ID"]}],
 "tool_targets":[{"tool_id":"t001","failure_hypothesis":"testable change",
   "evidence_refs":["exact evidence ID"],"depends_on":[],"priority":1}]
}

Review each supplied inventory entry. select applies to an existing tool:<ID>;
extract applies to a pure computation in policy source. For a dispatcher alias,
use not_relevant and identify its canonical tool. blocked requires
blocker={"kind":"one of this entry's supported_blockers"}. Do not invent filler tools.
Every candidate requires candidate_id, source_ref, disposition, reason and evidence_refs.
Use exact execution/case IDs from the feedback for evidence_refs, not file paths,
operation names or path fragments. Nominate at most three candidates in total with
select/extract; review the other entries without selecting or extracting them.

Every select/extract candidate also requires optimization:
{"input_names":["captured key"],"output_names":["output"],
 "owned_decisions":["what may change"],
 "preserved_semantics":"types, frames, units and necessary constraints",
 "evaluation_targets":["specific offline check and intended downstream effect"]}.
All lists are nonempty string lists. Describe output meaning without freezing the
old formula. Declare missing public inputs and their acquisition in policy_issue.

For extraction, use supported whole-function extraction={"mode":"function"} with
input_names=["args","kwargs"], output_names=["output"], or an explicit pure region:
{"mode":"region","line_range":[start,end],"input_names":["x"],"output_names":["y"]}.
Use exact inventory ranges and complete statements; include numerical dependencies
as inputs or pure helpers. Do not extract robot API calls or an existing dispatcher.
Only already registered IDs enter tool_targets here; preparation adds extracted IDs.

If discovery_repair_only is set, fix plan.json using preparation_error and retain
valid work. If routing_repair_only is set, choose minimum_ready_targets from the
supplied ready_tool_ids; do not change the frozen program or add extractions.

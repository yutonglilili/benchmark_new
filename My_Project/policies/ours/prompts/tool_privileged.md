# Generate an offline batch for one tool direction

Read the target, caller contract, recorded public inputs, factual snapshots and
prior retained candidates in feedback. Propose up to max_candidates distinct
implementations of this one tool. You may develop a retained candidate or try a
new algorithm. Submit concrete algorithm changes, not cosmetic variants. The
controller already supplies the baseline reference; unchanged baseline controls
and duplicate algorithms are not new candidates.

The preseeded c001, c002, ... directories share a frozen caller and interface.
Edit only their specified target tools/<ID>.py. Each candidate exposes run(inputs)
and computes from public inputs using numerical libraries. Keep helpers in that
module. Do not import simulator/project internals, privileged readers or developer
files, or encode private instance coordinates/identifiers/answers in deployed code.
Copy parent_version exactly from the keys of feedback.parents: the baseline
program bundle or a retained candidate. A tool-version ID or slot name is not a
parent ID. Adapt the chosen parent implementation into that slot.

This loop is offline: the controller runs all submitted tools on recorded inputs,
then returns results for analysis and selection. It does not execute a robot or
collect new simulator observations. Use inputs/replay_codec.py for encoded values.
Read SnapshotScene through inputs/privileged_api.py for developer analysis only.
Use available_queries() and actual entity IDs. Reading.data contains the value;
missing channels are unavailable, not zero. before/after/terminal belong to the
recorded program, not a new candidate. Geometry, contact and fit residuals are
local evidence, not stable-grasp or complete-task success labels.

Write batch.json:
{"candidates":[{"slot":1,"parent_version":"supplied version",
 "hypothesis":"specific change and why it should help",
 "evidence_refs":["exact supplied case/execution ID"]}],
 "factual_checks":[]}
The list has 1..max_candidates entries with unique supplied slots. factual_checks
is optional: use the supplied check schema for position/orientation/axis/trajectory/
mask with exact output/reference bindings when useful. Checks are common to the
comparison; unsupported geometry remains unknown, not a fabricated score.

If the fixed public interface lacks a necessary input or output decision, leave
code unchanged and write decision.json instead of batch.json:
{"action":"boundary_repair","reason":"concrete missing capability",
 "evidence":"observed mechanism","evidence_refs":["exact supplied ID"],
 "missing_inputs":[],"missing_output_control":[],
 "required_source_region":"policy.py:start-end"}.
At least one missing list is nonempty. Use actual current caller lines. Explain
public requirements without copying private snapshot values into the handoff.

TASK
Each candidate card accepts only the fields and limits in stage_interface.tool_card.
For a small draft, name, purpose and method_steps suffice.
Generate up to five complete implementations for this one frozen target.

READ
Use the current target contract, prepare_inputs and frozen critic. Choose
supporting cases and diagnostics from the supplied history, current feedback,
candidate summaries and retained Top3 materials.
Detailed current diagnostics total at most 108 results, not 108 per old round.
Do not open old feedback versions or unselected detailed attachments.
Authorized L2/L3 analysis is restricted to supplied snapshots and cases.

DO
Use concrete output/measurement failures to form computational hypotheses.
At a continuing round boundary with allow_revision_request=true, you may submit
action="request_critic_revision" with reason and evidence_ids in submit.json,
before generating candidates. Identify the evaluator defect for A2. A low score
alone does not require a revision. Only A2 writes a replacement critic.
When re-entering the same round after revision, use the new epoch and rescored
history to propose candidates. READY and the final round have no review call.
You may improve a supplied parent or start afresh with parent_id=null.
Different names are not different mechanisms. Explain a meaningful change in
representation, estimation, filtering, search, ranking, parameters or decision.
Parameter tuning is allowed when justified, but does not create a new target.
Every run(inputs) must use the fixed public contract and allowed dependencies.
Do not import private readers, stored answers, critic scores or instance truth.
Do not change input preparation, the consumer contract, cases, target, critic,
weights, references, comparison reference or READY conditions.
Do not use another Q's unpublished new tools from this wave.

DELIVER
Write submit.json and complete candidate folders, each with tool.py,
candidate.json and a bounded tool_card.json draft describing its actual method,
parameter sources and limitations. A tool exports run(inputs) and satisfies
the output schema.
Use an empty candidates list plus a concrete reason if no proposal is supported.

STOP
Do not self-declare READY or stop because earlier scores did not improve.
The controller checks READY and the frozen 1/3/5-round cap and retains historical Top3.
Stop after saving the complete units; do not run your own unbounded search.

Example delivery shapes follow. Use IDs, profiles and files from your stage packet.

```json
{"action":"request_critic_revision","target_id":"t_o01_perception","reason":"The reference and prediction use different frames.","evidence_ids":["diagnostics_01"]}
```

```json
{
  "action": "propose",
  "target_id": "t_o01_perception",
  "candidates": ["candidate_01"]
}
```

```json
{
  "target_id": "t_o01_perception",
  "parent_id": null,
  "Q": ["perception"],
  "tool_file": "tool.py",
  "card_file": "tool_card.json",
  "entry": "run",
  "public_dependencies": [],
  "change": "Reject isolated public point components before estimating the center.",
  "evidence_ids": ["case_s03_02", "result_t01_i01_c02_k07"],
  "expected_effect": "Reduce center error caused by a nearby disconnected distractor."
}
```

Use case_01, diagnostics_01 or errors_01 for the corresponding ordered entry. For generated dependencies import tool_<selection_name>. The host links their sealed versions.
Declared native reads listed in stage_interface.offline_replayable_native_reads may
replay the matching public operation and arguments at the frozen case capture.
Other observations and state-changing operations require native execution.

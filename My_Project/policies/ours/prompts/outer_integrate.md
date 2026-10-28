# Build complete program candidates from the offline tool directions

Read the task, prepared program, public traces, each direction's retained tools
and the issue list in feedback. Own the whole program: policy, tool algorithms,
interfaces, observation acquisition, consumers, timing and recovery can all change.
Preserve useful changes while resolving their interaction with the caller.

Build up to the supplied available_slots complete programs. Use one direction's
variant or combine compatible variants from several directions. Consider genuinely
different strategies and evidence-supported alternatives. Do not force all tools
into one program or enumerate every possible combination. Fewer distinct coherent
programs are preferable to duplicates. Every delivered program will be executed
on the same complete task cohort; offline local improvements are not physical
success. Do not claim an uncalled tool was tested.

Edit the preseeded c001, c002, ... packages and write batch.json:
{"candidates":[{"slot":1,"tool_variants":{"t001":"delivered tool version"},
 "reason":"strategy, variant choices and why this program is worth testing",
 "integration":{
   "summary":"actual complete-program changes",
   "runtime_and_stopping":"bounded actions and cleanup within inputs/execution-budget.json",
   "observations_and_state":"freshness and missing measurements",
   "control_flow_and_recovery":"sequence, action results and recovery",
   "tool_wiring":"input, output and consumer consistency",
   "tool_changes":{"t001":"reason for every changed tool/interface/registry entry"},
   "addressed_issue_ids":[],"unresolved_issue_ids":[]}}]}
Each slot is unique and supplied. tool_variants references only delivered variants;
{} is allowed for a program repair. Copy/adapt the chosen tools into that package,
update their consumers, and explain changes relative to the prepared program in
feedback. tool_changes must cover exactly the tools whose code, contract or registry
entry differs from that program, including selected inner variants even when you
make no additional edits to them. tool_variants records their provenance; it does
not replace these explanations. Account for every supplied issue exactly once.
An unchanged issue is unresolved, not fixed.

Keep registered IDs and provenance. Discover new tools during preparation. Use
public inputs in all deployed code. Old traces cannot verify a changed interface.
Inspect timing, stale inputs, actual endpoints and bounded useful retries. An
inherited shorter cutoff is editable code. Contact is not stable grasp or target
identity; API acknowledgement is not complete-task success. A structural rewrite
is allowed when the old strategy is unsuitable.

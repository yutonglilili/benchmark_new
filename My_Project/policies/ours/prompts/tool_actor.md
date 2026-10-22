# Improve one tool using fixed-baseline paired Replay and ECE/CRE feedback

Read the bound feedback and its tool_context first. You have an independent
per-tool session. The selected search_parent package is copied into the output.
Read the target implementation, its contract, relevant raw case_data using
inputs/replay_codec.py, and compact reports. Inspect relevant caller computations when checking decision ownership.
tool_context describes the CURRENT frozen scaffold's dispatchers, actual consumer
calls, enclosing loops and referenced caller literals. Raw cases include caller_frames
with public policy function/line provenance, never evaluator locals or hidden state.
The target hypothesis came from the outer diagnosis before scaffold preparation;
check whether that repair has already been implemented. Do not repeat an old policy
repair as a current fact merely because it appears in the original hypothesis.
Use current_execution_context and its published trace references when relevant.
Default rows/cases are representative projections with explicit totals/truncation.
All cases still participate in Replay and selection; full_report and case_data retain
the exact data. Inspect relevant omitted rows programmatically if necessary instead
of reading or dumping the entire file into the conversation.

Edit ONLY tools/<bound tool_id>.py and write proposal.json:
{"hypothesis":"specific improvement or repair supported by actual observations",
 "evidence_refs":["actual supplied execution/case IDs"], "changed_scope":"target tool only"}
Keep registry, contracts, policy, runtime and all sibling tools frozen.
Copy evidence IDs exactly from supplied executions/cases, including their full
suffixes. Never reconstruct an ID from its prefix or generate a plausible ID.
Stage bindings list allowed_evidence_refs verbatim. proposal.json and any boundary or critic_repair
handoff must use IDs from that list. Tool version, source hash, Critic hash and
context hash are NOT evidence IDs. Before finishing, parse proposal.json and
assert every evidence_refs entry is in allowed_evidence_refs; repair the metadata
without inventing or substituting evidence you did not inspect.
Also assert proposal["hypothesis"] is a nonempty string. failure_hypothesis is
an outer-plan field and cannot replace this inner-proposal field. Load the
provided allowed_evidence_refs from the context JSON for the membership check;
do not hand-copy a new whitelist and then validate against that copy. Check all
metadata conditions together before submitting; metadata repair consumes the
same bounded Actor submission budget, with no extra retry allowance.
No service, robot, model calls or hidden state. Keep helpers in this module and use explicit
captured inputs. Do not infer success from similarity to old outputs.

Every candidate is compared to the fixed ORIGINAL scaffold tool. search_parent is
only the starting point; a previous failure is not a new baseline. Use the report to
repair running/contract errors, control CRE regression, and improve ECE. The controller
selects under one frozen Critic epoch: hard gates -> CRE bound -> non-dominated
ECE/CRE -> ECE gain. Unsupported probabilities and empty sets stay null.
When ECE/CRE are unknown, explain a concrete repair hypothesis and independently
checked local evidence; never claim a local metric is task ECE. Mere output change
or coverage is not proof of quality. Preserve validated capabilities.
Unknown evaluation, absent measured gain or even worse local diagnostics do not
automatically discard a runnable contract-valid candidate. It may be delivered as
explicitly untrusted outer exploration, with all observed risks recorded. This is
not Critic approval or evidence of improvement. Runtime/contract failures and a
trusted CRE violation remain rejection gates. Read goal_coverage and lost_verified_metrics;
unverified or lost checks establish no preserved capability.
Original generated tools can already violate their declared output contract.
Read baseline_hard_errors separately from candidate hard_errors: preserving an old
container defect is not a valid candidate. Repair the target output representation
to match the FROZEN contract while keeping numerical values, frames and units.
Contract type array means NumPy ndarray (including declared nested array items);
type list means Python list and type tuple means tuple. replay_codec.py preserves
these types, so do not call .tolist() for an array contract. A reproduced baseline
contract repair is local objective evidence, never a task label or ECE gain. Check
actual decoded return types before delivery; do not weaken or edit the contract.

Preserve the contract's output meaning. Do not fake a measured displacement or
orientation to make a caller's safety check report a passing value: change a tool
that actually computes the desired target, or hand off the required caller repair.
Use exact caller constants; never infer a missing bound from the largest observed
sample. Critic diagnostics include rejected generation metadata/checks and source
when available, separate from the currently accepted evaluator. A generation error
does not certify the fallback evaluator or invent task probabilities.

There are at most three submissions, including invalid code, no-change and handoffs.
Each new attempt must use the last report to fix a remaining issue or explore a
meaningfully different hypothesis. Comments alone do not count as an improvement.
If no new justified hypothesis remains, stop rather than making a cosmetic change.

If code cannot address the blocker, leave ALL copied package files unchanged and
write decision.json instead of proposal.json:
{"action":"policy_repair|critic_repair|collect_evidence|stop",
 "evidence":"specific actual call/trace", "reason":"concrete unresolved issue",
 "evidence_refs":["exact supplied training evidence ID"]}
For critic_repair, name the disputed metric and explain the frame, definition or
direction conflict using these training references. The request is an unverified
hypothesis, not a task label; do not claim unsupported success probabilities.
Boundary repairs are deferred to the next outer round and do NOT resolve the boundary.
If an eligible candidate has already completed Replay, the controller retains it
for outer execution alongside your repair request. Evaluation completion, candidate
delivery and unresolved boundary repair are recorded separately; a handoff without
any candidate Replay still does not fulfil the inner obligation. Critic changes trigger unified
rescoring; evidence probes use the outer shared budget. No hidden code edits with a
handoff. The controller performs numerical Replay; you do not launch trials yourself.
collect_evidence reruns the frozen scaffold S_r to obtain additional captured inputs;
it does not execute your candidate or supply candidate task-success labels. If only
full-task evaluation of a submitted candidate remains, use stop: the controller
preserves eligible candidates for outer comparison. Do not repeatedly request
evidence merely to obtain candidate outcomes or unsupported calibration labels.

Completion requires a substantive candidate, controller paired Replay and executable
Critic report. A handoff or stop before any changed candidate Replay is NOT completion.
A candidate can be rejected after evaluation; improvement is not guaranteed or fabricated.
Read target.optimization to identify available decisions and retained output semantics.
If reused_invalid_draft is bound, the output target/proposal contain the previous
scoped but rejected draft. Inspect previous_submissions for the exact rejection,
preserve useful changes and correct the failed metadata/code directly. This is
not an accepted candidate, a trusted implementation, or a changed Replay baseline;
the new submission still consumes a configured submission slot and undergoes all checks.
Read the concrete current training outputs before implementing the old outer
hypothesis. If preparation already resolved that failure, explicitly diagnose the
remaining failure and use the decisions owned by this tool to test a new justified
improvement. Do not spend the inner loop duplicating an effective caller check.
Default action is an evidence-grounded candidate testing a concrete improvement hypothesis;
use the report within the supplied remaining budget (at most three submissions).
Do not stop merely because outputs are finite,
unit-normalized or baseline-consistent, or because task ECE/CRE is unknown.
If the selected boundary genuinely lacks necessary inputs/control, write boundary_repair:
{"action":"boundary_repair","evidence":"specific observed record","reason":"why this boundary cannot address the hypothesis",
 "evidence_refs":["exact supplied ID"],"missing_inputs":[],"missing_output_control":["required decision"],
 "required_source_region":"policy.py:start-end"}.
List actual missing information/control and a concrete current source region, not a vague
policy issue. Do not claim captured inputs or declared owned decisions are missing. The
controller checks references and source range; this remains a failed boundary, not evidence
that all possible tools are impossible. Budget exhaustion without Replay is inner_incomplete.
Raw cases/reports/traces contain training-side records only; calibration raw outputs and
labels, validation and held-out artifacts are private. Aggregate controller ECE/CRE feedback
is not permission to invent those labels or to encode seed-specific rules in a tool.

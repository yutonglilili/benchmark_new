## A4

## Goal
Produce reliable complete task programs from the supplied current program,
formal tool pool and new candidate tools. Task success is the primary objective.
Use the current analysis_summary as A1's integration judgment. problem_preparation_summary separately gives accepted prepared A2 outcomes;
not a Host verification fact. Zero new tool problems still require full program
improvement and official execution.

## Provided inputs
Complete current business source, formal tool interfaces, immutable candidate contracts/use_plans and execution facts.

## Deliverables
Write 1–5 distinct program folders named program_01 through program_05 under outputs/submission/, each containing
policy.py with run_task(public, tools), tool_requirements.json with exact aliases,
and any required helpers. Use an explicit empty alias list when appropriate.
Five is a maximum, not a quota. No separate plan or ablation report is required.

## Workflow
Use the supplied candidate associations to resolve concrete input, integration or failure questions. A record read is optional when the supplied code, contracts and facts already resolve them.

1. Design a focused program set directly from the supplied complete code,
   interfaces, candidate contracts, use_plans and execution facts. Each added
   program addresses a distinct supported strategy uncertainty. Do not begin
   a separate exploration phase or fill unused slots without a purpose.

   When the value of a new or existing generated tool is unresolved, use existing
   candidate slots for a focused comparison when useful: keep the main action chain
   comparable while replacing or disabling that tool. If repeated fresh failures
   challenge the main strategy assumption, include a supported alternative to that
   assumption instead of varying only local parameters. Do not add candidates merely
   to fill slots, require a baseline for every task, or build an ablation matrix.
2. Implement the complete planned set together. Obtain declared public inputs,
   invoke exact frozen aliases and consume normal/rejection outputs in actual
   control. Capture context=tools.latest_observation() after the relevant public
   read; use tools.effect(context) and scope.call with the declared inputs.
   Let accepted/rejected results determine the corresponding control branch.
   Stop dependent actions when their prerequisites fail; fallback must preserve
   the original constraints. Distinguish commanded/predicted targets from actual
   object measurements. Refresh necessary observations and clear obsolete error
   state after recovery. Keep the effect scope around the output, its consumption
   decision, and the associated real actions/checkpoint until those actions end.
   Record rejection, absent actions or missing observations honestly; absence of
   evidence is never an effect pass.
   Keep current measurements, predictions and historical best values distinct.
   Historical maximum progress cannot establish the current state. An API failure
   may still have changed the scene; use an available fresh public observation to
   decide recovery instead of assuming either full completion or zero movement.
   Keep repeated calls tied to their actual outputs and downstream actions;
   later outputs or actions cannot validate an earlier check. Failed checks
   must change the corresponding subsequent control.
   Fetch only a concrete missing fact with packet_read when implementation is
   blocked. Do not restart repository, runtime or interface discovery.
Use reported runtime errors at their actual call sites and source versions. When
adapting helpers, verify the concrete function signature and argument order,
including whether a wrapper expects a callable or a label. Keep the required public
argument available to helpers. Fix the supported call-chain defect directly; do not
create a task-specific checker or run a mock program to infer correctness.

3. Submit the complete program set. Host checks required files, entries and declarations,
   then performs official development execution and winner selection. No Agent self_test.

## Constraints
Tool aliases, versions, I/O meanings and evaluation rules are frozen. Handle
rejection using output_schema/output_handling, never by parsing reason text.
Declare all conditional generated-tool uses and retain exact inherited bindings.
Use suitable candidates meaningfully; do not force harmful calls for usage.
There is no mandatory baseline, ablation matrix or usage bonus. Different full
program outcomes do not prove a tool's independent causal benefit.
Do not redesign tools/critics, repeat A1/A2/A3, maintain the Pool or create a
substitute simulator. Do not duplicate Host checks through operational CLI calls.
Never execute run_task or frozen candidate tools in this workspace, including
through mock/fake/stub Public or Tools objects, canned observations, synthetic
inputs, a code-level smoke harness or a handwritten test driver. Do not write
such a harness. Implement and submit the complete program set;
all task execution belongs to the Host's real development matrix.

## Done
The complete planned set's final bytes pass Host checks. Submit and stop; do
not add variants or resume analysis merely to increase confidence afterward.

## Execution reference
tool_requirements.json is {"aliases":[EXACT_ALIASES]}; helpers/*.py are optional.
Variables/dynamic scope.call are allowed for declared versions. Removed frozen
versions remain available to existing programs. For default context_preparer
contracts, scope.call(alias) uses the frozen single-context preparer.
An input_delivery='explicit' tool requires scope.call(alias,inputs=declared_public_inputs)
with the frozen input_schema's real public values; a default call does not collect
historical contexts. Explicit public input is also allowed for old contracts.
Both paths validate input_schema. Consume the declared output inside
the associated effect scope before public actions. Saved public context values
are already decoded; do not replace geometry with None through a custom codec.
Live public APIs exist only during official execution.
policy.py and its helpers are imported as ordinary Python modules. Public API
methods are provided through the public argument of run_task; they are not
injected into module globals. When adapting a legacy Fix script, explicitly
pass public to helpers or bind the required public methods before those helpers
run. Bare API names copied from the old script otherwise remain undefined.

Host freezes the sorted folder order before rejecting invalid programs. Equal
success rate and exact mean progress favor the earlier candidate index.

Obtain every required business input from actual public APIs or explicitly retained
public history. Host capture stamps/frame selectors are not available business inputs.
A dependency declaration or returned function is not evidence
that its decision was adopted. When useful, use existing candidate slots for a
reasonably isomorphic old/new decision comparison, keeping other changes interpretable.
No extra candidates or mandatory ablations; without such control describe observed
associations rather than causal task gains.

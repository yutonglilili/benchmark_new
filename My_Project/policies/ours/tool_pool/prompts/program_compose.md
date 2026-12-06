## A4

## Goal
Produce reliable complete task programs from the supplied current program,
formal tool pool and new candidate tools. Task success is the primary objective.

## Deliverables
Write 1–5 distinct program folders under outputs/submission/, each containing
policy.py with run_task(public, tools), tool_requirements.json with exact aliases,
and any required helpers. Use an explicit empty alias list when appropriate.
Five is a maximum, not a quota. No separate plan or ablation report is required.

## Workflow
1. Design a focused program set directly from the supplied complete code,
   interfaces, candidate contracts, use_plans and execution facts. Each added
   program addresses a distinct supported strategy uncertainty. Do not begin
   a separate exploration phase or fill unused slots without a purpose.
2. Implement the complete planned set together. Obtain declared public inputs,
   invoke exact frozen aliases and consume normal/rejection outputs in actual
   control. Capture context=tools.latest_observation() after the relevant public
   read; use tools.effect(context) and scope.call with the declared inputs.
   Consume the result in the effect scope for the associated public actions.
   Fetch only a concrete missing fact with packet_read when implementation is
   blocked. Do not restart repository, runtime or interface discovery.
3. Run native self_test({}) on the complete set, repair actual contract defects,
   and submit the valid final bytes. This check covers layout, signatures,
   declarations and isolated imports; it does not run run_task or any seed.
   Host performs official development execution and winner selection afterward.

## Constraints
Tool aliases, versions, I/O meanings and evaluation rules are frozen. Handle
rejection using output_schema/output_handling, never by parsing reason text.
Declare all conditional generated-tool uses and retain exact inherited bindings.
Use suitable candidates meaningfully; do not force harmful calls for usage.
There is no mandatory baseline, ablation matrix or usage bonus. Different full
program outcomes do not prove a tool's independent causal benefit.
Do not redesign tools/critics, repeat A12/A3, maintain the Pool or create a
substitute simulator. Do not duplicate Host checks through operational CLI calls.
Never execute run_task or frozen candidate tools in this workspace, including
through mock/fake/stub Public or Tools objects, canned observations, synthetic
inputs, a code-level smoke harness or a handwritten test driver. Do not write
such a harness. Implement the complete program set and use native self_test;
all task execution belongs to the Host's real development matrix.

## Done
The complete planned set's final bytes pass Host checks. Submit and stop; do
not add variants or resume analysis merely to increase confidence afterward.

## Contract reference
Submit one to five distinct full program folders, each containing policy.py
with run_task(public,tools), tool_requirements.json {"aliases":[EXACT_ALIASES]},
and optional helpers/*.py. Empty aliases is explicit when no generated tool is
needed. Declare possible conditional uses; variables/dynamic scope.call are
allowed for declared versions. Inherited aliases retain exact bindings. Frozen
removed pool versions remain available to existing programs. No mandatory
baseline/ablation matrix or usage bonus exists; variant results alone are not
independent causal evidence for a tool.

context=tools.latest_observation() immediately after the relevant public read;
with tools.effect(context) as scope, call scope.call(alias) for frozen preparer
input or scope.call(alias,inputs=declared_public_inputs) for explicit input.
Both paths validate the frozen input_schema. Consume normal/rejection outputs
inside that scope before real public actions. Saved contexts already preserve
numeric public representations; do not invent metadata or replace geometry with
None through a handwritten converter. Live public APIs exist only at execution.

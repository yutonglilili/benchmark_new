## A12 — Define 1–3 frozen evaluation problems in this one outer analysis

## Goal
Define 1–3 concrete reusable capability problems from measured task bottlenecks,
then freeze one complete evaluation contract per problem. Candidates for the
same problem receive the same public inputs and the same critic, references,
parameters and case plan.

## Deliverables
Write outputs/submission/problems.json with consecutive p01..p03 entries.
For each problems/pXX/, write target.json, prepare_inputs.py, critic.json,
critic.py and critic_fixtures.jsonl using the Contract reference below.
Optional direction_notes.json stays brief. Do not write a separate analysis plan.

## Workflow
1. Select concrete problems from the supplied lightweight execution facts.
   State what reusable capability is missing and which task decision consumes
   its output. A problem intent is editable and is not a frozen contract.
2. Batch-read materials relevant to those selected problems with packet_read.
   Inspect recorded public inputs, exact interfaces, necessary current code and
   reference definitions. Do not survey unrelated directions or require a full
   target/preparer before reading diagnostic contexts.
3. Complete problems.json, target.json and prepare_inputs.py together.
   Define normal/rejection behavior, fields, shapes, units, frames, pose order,
   missing values and output consumption. Distinguish exact computation of a
   specified function from quality optimization under shared output semantics;
   leave algorithm choice to A3 when the objective does not prescribe it.
4. Call prepare_cases for each complete declaration and inspect coverage and
   exclusions. The first successful preparation freezes the problem, use_plan,
   I/O, preparer and real cases. Diagnostic selections do not select formal cases.
5. Complete the critic and independent fixtures against those fixed cases.
   Implement classify_case, evaluate and check_effect with declared parameters,
   references and metrics. Cover same-case better/worse outputs, gate boundaries,
   missing evidence and applicable effect events. A diagnostic metric alone is
   not an enforced gate. A pass event needs its declared evidence prerequisites.
6. Run native self_test for each complete final problem. Repair the reported
   file, fixture, pointer or prerequisite. Do not redesign frozen inputs to
   work around an unrelated critic/fixture error. Submit when final bytes pass.

## Constraints
prepare_inputs extracts/converts one saved real public context. It does not
fabricate captures, implement the candidate algorithm or expose private refs.
InputUnavailable cannot remove difficult valid cases. Missing private evidence
is unscorable, not a rejection the candidate must infer.
Use the existing classification, fixture, scoring and freezing protocols.
Equal perfect scores on a fixed formula establish that computation only, not
physical success or causal task improvement. Keep unsupported claims explicit.
Do not implement tools, full task programs or Pool changes.

## Done
All planned final problems pass their required Host checks; submit and stop.

## Contract reference
Deliver outputs/submission/problems.json with consecutive p01..p03 entries:
{"problems":[{"id":"p01","Q":"perception","problem":"measured bottleneck",
"use_plan":"public input source, invocation condition, consumption and effect"}]}.
Choose one of perception/navigation/manipulation/motion/recovery for each.
Multiple independent problems may share Q. Q does not restrict allowed tools.
For each problems/pXX/ write target.json, prepare_inputs.py, critic.json,
critic.py, critic_fixtures.jsonl; optional direction_notes.json stays brief.
Do not write candidate tools, whole programs or Pool changes.

target.json requires objective, nonempty exact recorded context_operations,
input_schema, input_description, output_schema, output_description and
output_handling:{normal:TEXT,rejection:TEXT_OR_NULL}. Undeclared rejection has
null handling. Descriptions include missing/null/empty/negative, units/frames,
pose order and branch consumption; do not parse free-form reason prefixes.
Schemas use JSON Schema 2020-12 over canonical public values. Ordinary
JSON stays ordinary; ndarray is {"__ours_array__":true,"dtype":"float32",
"shape":[N,3],"items":[...]}; tuple is {"__ours_tuple__":[...]}. Every item is
validated, including deep/late items; branch schemas must be disjoint. Schema
alone cannot prove a frame/unit is physically truthful: bind trusted evidence.

prepare_inputs(context) extracts/converts ONE saved real public context; no
core candidate algorithm, fabricated capture, cross-case read or private input.
Represent valid missing/negative inputs by the schema. InputUnavailable means
no compatible public capture, not a way to exclude difficult valid negatives.
Call prepare_cases({"problem_id":"p01"}) after finalizing the declaration and
contract. Inspect coverage/exclusions. The first successful prepare freezes
problem/use_plan, target/I/O, preparer and real cases; do not reword them later.
Read the prepared section using native packet_read for precise cases; input_schemas
are sample_structure_preview_not_contract. Continue critic/fixtures on this
fixed problem, under the same original budget.
The bundle includes preparation_contract and prepare_sha256. The stage_context
reference_profiles_file is relative to inputs/; it identifies the full reference
catalog. Uncovered validation branches are listed as not_tested.

Read inputs/critic_template.py for reference selectors, call objects and event
bindings. critic.py defines classify_case(case,api), evaluate(output,case,api),
check_effect(event,api). classify_case sees inputs/context and required refs,
no output, ID, seed or outcome. Freeze candidate-independent quality,
expected_rejection and unscorable before candidates; zero quality rejects the
problem. Missing private evidence is unscorable. Optional refs are diagnostic,
never weights or masks. Declare required:true/false on each reference.
The Host preserves the common denominator, seed-balanced comparison and exact
Top1/READY rules. Hard execution/contract errors, correct rejection, missing
reference and low quality remain separate. A3 only runs five-case hard smoke;
formal full-case scoring belongs to Host.

critic.json has explicit metrics (list), parameters (object), references and
effects (lists). Every metric has name (measurement key), role gate/ranking/
diagnostic, semantic, unit, reference, applicability, missing:error/unknown,
and scopes:[quality,output_quality,execution_effect] selecting applicable scopes.
Gate metrics additionally have operator:ge/le/eq and a literal numeric threshold.
An output_pointer may bind a measurement to an exact canonical output field.
The shared validator rejects READY/pass that contradicts a necessary gate.
Additional complex criteria stay in critic and require independent boundary
samples; the shared numeric checks do not prove arbitrary mathematics.
Ranking/diagnostic metrics do not silently become readiness gates.
Return finite nonnegative score, strict boolean ready, and measurements object;
check_effect returns status pass/fail/unknown, measurements and reason. Physical
claims need actual bound checkpoints/subjects; absent evidence stays unknown.

Write 1–64 JSONL fixture objects, unique id. Output fixtures select case_ref OR
synthetic case:{inputs,context} with literal declared references; contain output,
role better/worse/boundary/example, independent expected score_min/score_max/
ready/measurements. Better/worse require pair_id. Within each pair the input,
context, references and parameters are identical and outputs differ; each pair's
better score must exceed worse. Scores across unrelated cases are not ordered.
Boundary fixtures explicitly specify expected.ready. Each gate covers gate_cases:
{METRIC:"satisfied"|"boundary"|"failed"|"missing"}. Independent answer_source is
{kind:"analytic_literal"|"trusted_operator"|"independent_reference",
explanation:"actual derivation and evidence"}; independent=true is insufficient.
An output that must fail the hard schema uses role:"example" with only
expected:{contract_error:true}; its gate_cases may cover missing/failed, and
the Host proves rejection before running a critic. Ordinary negative outputs
remain valid schema values and need independent score/READY answers.
Do not derive expected values through the critic/candidate helper being tested.
Trusted numerical invariants are available with explicit units. Source declarations
record provenance but cannot mechanically prove all independent derivations.
Classification fixtures have expected.evaluation_status. Event fixtures have
event:{checker_id,goal_kind,public_context,subjects,checkpoint:{reached,event}},
references and expected.status; they need no dummy case. The static preflight
checks all fixture shapes/enums/case and metric names before any worker.

An event reaches check_effect only when its subject roles match, its checkpoint
is reached, and every reference requested by that effect checker is available.
Otherwise the Host records unknown without executing the checker. A pass fixture
must supply those prerequisites. Check the reported expected/actual status and
unavailable prerequisite before editing critic code; inventing measurements for
an unexecuted checker cannot repair a blocked event.

Run native self_test({"problem_id":"p01"}) for each complete final problem.
It checks full case plan, I/O, reference bindings, determinism, independent paired
answers and gate boundaries. Short failures identify fixture/file/line/pointer;
details_file is published under inputs/checks with documented summary/details.
Passing validates covered properties only, not arbitrary mathematics or physical
success. Narrow unsupported claims and report limitations. Submit and stop.

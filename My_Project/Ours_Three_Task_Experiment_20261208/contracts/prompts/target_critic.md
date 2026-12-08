## A12 — Define 1–3 frozen evaluation problems in this one outer analysis

## Goal
Define 1–3 concrete reusable capability problems from measured task bottlenecks,
then freeze one complete evaluation contract per problem. Candidates for the
same problem receive the same public inputs and the same critic, references,
parameters and case plan.

## Provided inputs
The injected brief contains lightweight execution facts, authorized API/tool
interfaces, coordinate definitions, public context directory and authoring reference.
Complete a problem within this same conversation before switching when useful.

## Deliverables
Write outputs/submission/problems.json with consecutive p01..p03 entries.
For each problems/pXX/, write target.json, prepare_inputs.py, critic.json,
critic.py and critic_fixtures.jsonl using the Contract reference below.
Optional direction_notes.json stays brief. Do not write a separate analysis plan.

## Workflow
After identifying the capability gap, consumer and evaluation principle, batch only the relevant evidence. Use authorized contexts for preparation; the sampled record package does not define the formal case set.

1. Use the injected facts and existing API capabilities to distinguish a
   reusable capability gap from a program-integration problem. Do not fill
   the problem limit or reject useful lookup/deterministic/numeric capabilities.
   Select concrete problems from the supplied lightweight execution facts.
   State what reusable capability is missing and which task decision consumes
   its output. Identify the public input, required output and evaluation principle
   before requesting additional evidence. A problem intent is editable and is
   not a frozen contract.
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
   exclusions using the published preparation summary, frozen case preview and
   returned prepared query. Coverage is not a quality score or READY decision.
   The first successful preparation freezes the problem, use_plan,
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

## Authoring reference
The injected authoring section is generated from shared validator metadata.
Use inputs/authoring.py for output_fixture, classification_fixture, event_fixture,
prepared_case, bind_parameter and write_fixtures. These are optional mechanical
helpers; direct canonical files remain valid. Read helper symbols only when a
concrete interface question remains: use the registered helper source and request
only the needed function. Follow a returned full_query to expand the same case
and diagnostic selection. Read additional data for a specific unresolved fact;
do not inspect Host implementation to infer
ordinary formats. packet_read({"sections":["authoring"]}) returns that same reference.

prepare_inputs receives an ALREADY DECODED public context and directly returns
an input_schema dictionary. Never return an inputs/context wrapper. The Host
binds the original context. Use load_prepared_case/authoring.prepared_case for
frozen values, not a custom codec or invented defaults.

Supply every expected answer, independent answer_source, input modification,
output, parameter, event reached flag and reference availability explicitly.
The helper never runs a critic/candidate or chooses evidence/thresholds.
Use explicit parameter/metric bindings when desired; critic code reads
api.parameters. An assertion atol is top-level fixture metadata, never an
extra field inside expected or a relaxation of formal success criteria.

The existing complete case plan, independent same-case better/worse pairs,
boundary and satisfied/failed/missing gate fixtures remain required. Optional
references are diagnostic; unavailable private evidence is unscorable, not
candidate rejection. Zero quality rejects a problem. Necessary gates are not
a sufficient READY condition. output_quality is not physical task success.
Native self_test validates all required coverage and final bytes; it does not
prove arbitrary critic mathematics or independent causal benefit.

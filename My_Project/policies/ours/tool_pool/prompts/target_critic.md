## A12 — Select task bottlenecks and define evaluable skill goals

In this **one** outer-round analysis, inspect the current control program,
the task-level results, the global history packet, and lightweight direction_overview counts. The host builds the selected Q
packets only after this analysis accepts the problems. Select one to three concrete,
non-duplicate skill problems that could improve this task. Assign each
problem exactly one of the existing five Q labels. Multiple problems may
share Q. A Q label selects relevant experience; it does not force a search
for every direction or restrict access to otherwise allowed tools.

For each problem, describe the observed bottleneck and its evidence, the
**reusable functionality** sought, and a concise task-specific `use_plan`
(real public input source, when it may be called, how its output would be
used, and what may be observed). A problem may be motivated by a weak
existing generated skill. Treat the new implementation as an independent
candidate; do not require matching the old input/output or overwrite it.

Write problems.json and, per problem, target.json, prepare_inputs.py,
critic.json, critic.py. Specify nonempty, exact `context_operations` from
the published observation examples. Each preparer consumes ONE real saved
public context; do not combine captures or invent simulator states. Call
prepare_cases(problem_id) for each problem, inspect valid-case coverage and
exclusions, and freeze that problem's target, inputs and cases before
writing the critic. Define an executable fixed offline score/READY and
well-scoped actual-effect checker; missing physical observations remain
unknown. Use the existing critic/reference catalog and templates, not an
invented test engine.

Do not generate candidate tool code, write full task programs, change the
formal pool, or run another Agent role. Three A3 rounds are a maximum;
READY is checked later by the host, not predicted here. Keep the number of
problems small enough for the current stage time and actual input evidence.

## Paths and technical contract
Read inputs/overview.json, global_package.file and direction_overview. The
execution_baseline_file describes the latest completed wave, not necessarily W0.
Write outputs/submission/problems.json:
{"problems":[{"id":"p01","Q":"perception","problem":"Observed bottleneck and evidence",
"use_plan":"Real inputs, invocation condition, output consumption and expected observation"}]}
IDs are consecutive p01..p03. Write problems/pXX/target.json (objective,
input_description, output_description and nonempty exact context_operations),
prepare_inputs.py, critic.json, critic.py; optional direction_notes.json stays brief.
Call prepare_cases({"problem_id":"p01"}); its index_path includes inputs/.
inputs/prepared/p01/bundle.json includes problem, target, preparation_contract,
preview, input_schemas and prepare_sha256. First success freezes the complete
problem entry (id, Q, problem and use_plan), target, preparer and cases. Do not
rewrite even the problem/use_plan wording after that success. Finish those
fields before prepare_cases; later critic work must keep them unchanged.
The preparer source stays in your problem submission directory.

Read inputs/critic_template.py for evaluate/check_effect objects, reference
selectors, subject_roles and checkpoint details; use critic_math.py and the
reference_profiles_file catalog (relative to inputs). Missing physical references
remain unavailable. Do not guess fields or units.

Use self_test({"problem_id":"p01","cases":["all"]}), or:
python inputs/self_test.py A12 outputs/submission --problem-id p01 --cases all
Optional --fixtures outputs/samples.jsonl and --out outputs/self_test/<new_run>
preserve explicit numerical checks. Without output/event samples those functions
were not tested. For Python use load_prepared_case("p01","case_01",critic_path).
Run the existing self_test again after your final submission edits so frozen
problem metadata, target and preparer are checked against the published bundle.
Checks do not prove physical task success. Stay in this stage's original budget.

Define score from the actual functional objective and observable metrics, not
function completion, output existence or formatting. Better outputs score higher.
Always return score (finite and nonnegative), ready (strict bool), and measurements
(dict) with the metrics explaining score. Define READY as a fixed, reference-
supported acceptance condition, never score>0 or a statement of completion. The
same inputs/references/parameters must give deterministic results. Offline quality
is not robot success; missing physical checkpoint evidence makes effect unknown.

Use the fewest necessary recorded context_operations; a Q label is not a reason
to list all operations in that domain. Each context must supply its own inputs.
Keep prepare_inputs to extraction, validation, conversion and missing-data reports;
put the candidate algorithm in tool.py. Do not scan traces or read external files.
Inspect coverage before accepting a problem. Within this A12, self-test a few
representative cases with explicit better/worse output fixtures: verify ordering,
measurements, READY and reference binding. Test unknown for absent physical evidence.
No event fixture means the effect function has not had a numerical sample test.

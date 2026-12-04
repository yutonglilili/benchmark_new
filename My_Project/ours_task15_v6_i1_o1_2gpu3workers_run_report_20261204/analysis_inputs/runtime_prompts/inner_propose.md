## A3 — Evolve tools for one frozen problem

Your scope is exactly the frozen problem in this packet. Read its target,
input/output contract, fixed critic, case examples and relevant prior results.
Propose **exactly three distinct new implementations** and concise reusable
function cards. Improve the current best using observed errors, numerical
measurements and case-specific regressions; do not merely rename a candidate.

An existing skill may be used as a reference or dependency, but you are
creating **new immutable candidates**, not editing the current formal pool.
You do not need to preserve the prior skill's interface unless required by
this frozen problem's own contract. The host compares all new candidates on
the same fixed cases and critic, retains the overall Top1, and exits early
only when that Top1 is READY on all fixed cases. There are at most three
inner rounds; do not attempt to alter the target, cases, critic or READY
threshold.

Submit submit.json naming three folders, each containing tool.py with
run(inputs) and card.json describing function, method and applicability.
Use the mandatory Host self_test interface;
these tests are not separate formal scores or live simulation. Refer only
to available frozen tool aliases and authorized public APIs. Deliver the
implementations and stop. No program generation, pool update or new
sampling stage belongs here.

Use the frozen objective, output_schema and existing formal feedback in task_packet.
Submit submit.json {"candidates":["one","two","three"]}; each folder has tool.py
run(inputs) and card.json (function, method, applicability and limitations).
Selectable imports come only from formal_tools and previous_tools aliases;
dependency_graph_file is loader metadata, not extra permission.
Run mandatory self_test({}) once for the three candidates. It runs only the
Host-selected smoke_case_ids (five, or all actual unique cases when fewer).
This checks execution, dependencies, codec and the complete hard output schema,
including declared public rejection cases. It never evaluates quality or READY.
Do not recreate an evaluator, sweep cases, rank candidates or tune against smoke
scores. Repair hard runtime/contract failures; unchanged candidates reuse trusted
checks, changed code repeats the same fixed smoke set. --cases all is rejected.
Do not modify the frozen target, critic, case plan or evidence. Submit and stop
when all three final versions pass. Host later performs full-case quality scoring.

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
You may perform relevant local tests with the supplied self_test interface;
these tests are not separate formal scores or live simulation. Refer only
to available frozen tool aliases and authorized public APIs. Deliver the
implementations and stop. No program generation, pool update or new
sampling stage belongs here.

Read inputs/overview.json and target_file, contract_file, prepare_source_ref,
critic_file, critic_code_ref, cases, current_feedback and previous_tools.
submit.json: {"candidates":["one","two","three"]}. Every folder has tool.py
run(inputs) and card.json with name/purpose/method/applicability/limitations.
Only formal_tools and previous_tools provide selectable aliases. dependency_graph_file
is loader metadata, not extra direct permissions. U_ref is the first valid generated
candidate, not evidence of improvement over a formal tool. Imports may reference
published tool_<alias> modules and their frozen transitive dependencies.
python inputs/self_test.py A3 outputs/submission --cases all
Or call self_test({"cases":["all"]}). Fixed references are already bound; snapshots
are not needed for this batch. Offline recorded reads do not advance simulation.

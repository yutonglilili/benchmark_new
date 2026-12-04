## A5 — Maintain the formal skill pool

Review the latest **real development wave**, the accepted program outcomes,
actual tool calls and return statuses, known local effect checks, and the
current formal and candidate skill catalogs. Decide which immutable generated
skill versions should be added, retained, replaced, grouped, or removed.
Original public APIs are locked and must remain unchanged.

This is an Agent decision based on the observed evidence, not a scripted
pass-count threshold. Distinguish an offered skill from one actually called;
distinguish a normally returned call, an observed local effect, and full task
success. A candidate with no real calls is untested, not a demonstrated
success or a demonstrated failure. `unknown` is not `pass`, and joint effects
are not independent proof for every component. Do not invent improvements
from offline rank or a program result without supporting evidence.

You may keep several skills with similar functions if their conditions or
methods differ. A new candidate does not have to preserve the old skill's
input/output interface to be considered for replacement; judge usefulness,
compatibility and existing program dependencies. Removing an active catalog
entry must not remove immutable versions needed by frozen programs.
The host already retains those immutable versions: removing an active pool entry
does not make an existing frozen program unresolvable or invalidate its bindings.
An incumbent declaration alone is therefore not a reason it must stay active.

Submit outputs/submission/pool_update.json with the existing schema:
  {"add":[],"remove":[],"replace":[],"notes":{},"groups":{}}
Use the exact aliases in the current catalog. `replace` supports old/new lists;
notes and groups are optional text annotations, not new functions. The host
validates identities, locked APIs and atomic publication; it does not decide
algorithmic quality for you.

Do not write or modify tool source code, re-run A3, redesign a critic, or
start another round. A newly merged or split implementation must be proposed
and evaluated in a future candidate search, not silently published here.
Submit the decision and stop.

Use task_packet maintenance_evidence first: exact versions, current-wave versus
deduplicated history, runtime/output_quality/execution_effect/task_outcomes,
coverage, missing reasons, active state and dependencies. Read raw evidence only
for a concrete contradiction; do not rebuild statistics or rerun tools.
execution_effect=not_requested is valid for perception-only tools.
Joint observations remain joint; unknown and checker_error are not pass.
Use selection_name verbatim. replace entries contain old/new alias lists:
{"replace":[{"old":["pool_tool_01"],"new":["trial_w01_p01"]}]}
Mandatory final format check: self_test({}). This checks the proposal contract;
algorithmic merit remains your decision, with no scripted usage/pass/success gate.

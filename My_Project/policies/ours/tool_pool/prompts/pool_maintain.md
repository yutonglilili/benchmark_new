## A5 goal and inputs
Update the reusable pool using the current real execution wave. Inspect formal
and candidate descriptions, current program, real task results, actual calls,
effect measurements and script-computed statistics. Detailed offline records are
not in this global package. Candidate rankings are per-problem summaries,
not comparable scores across different critics.

## Deliverable format
Write pool_update.json. Every operation is optional; {} means no change:
  {"add":["candidate_01"],"remove":[],"replace":[],
   "notes":{"candidate_01":"Observed strengths and limits"},
   "groups":{"candidate_01":"Optional retrieval label"}}
add/remove are lists of tool aliases. add selects current candidates; remove
selects active generated pool tools. replace is a list of objects:
  {"replace":[{"old":["pool_tool_01"],"new":["candidate_02"]}]}
old/new are lists, supporting one-to-one, many-to-one or one-to-many replacement.
Copy the exact selection_name from each current catalog entry, for example
candidate_01 or pool_tool_01. Catalog dictionary keys and version fields are
storage identities; do not abbreviate them or use their prefixes as aliases.
The host applies actual pool operations atomically. Initial public APIs are locked.

notes/groups are OBJECTS mapping active generated tool aliases to plain text,
not lists. They are optional annotations; omit either field if unused. Notes
record observed experience, not a mandatory request or decision for the next A1.
Tools can be retained with zero calls, unknown outcomes or failures. Do not invent
counts or rates; the host computes them from actual calls and effects.

## Work sequence and self-check
Read relevant real outcomes, choose useful pool edits, record concise experience,
then check the JSON format and aliases against the current catalog. Optional:
  python inputs/self_test.py A5 outputs/submission
No taxonomy transaction, operation IDs, evidence declarations, hashes, patch files
or future maintenance-request plan is required. Save the pool update and stop.

Read trial_report_file first. Host eligibility is authoritative for add and
replace.new: exact current Top1, actual real invocation and an independent known
primary-goal pass or a positive same-seed single-tool task comparison. Offline
scores, registry membership, unknown or joint-only effects do not qualify. Joint
comparisons never imply independent member gains. No candidate source edits here;
merge/split code must enter a future A3 and real trial. Locked original APIs stay
unchanged. Untried formal tools need not be removed. Preserve notes and immutable
winner dependencies even when a candidate is not promoted.

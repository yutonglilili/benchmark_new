# Current task: summarize completed Fix development


Read the bound final_code, initial_results, latest development results and your existing
analysis. The selected program is already frozen from the last revision. Do not change
it, replay it or synthesize another program. Stage 2 is owned by the program.
For earlier revisions, use revision_results in round order. Each round_NN.json records
that round's actual replay. parent_NN.json records the historical best selected before
round NN; it is not necessarily the preceding round's result. Attribute code identity
and outcomes to the same actual result record.
Take code identity, counts and seed outcomes from the bound code and result files,
not remembered prose. Distinguish observed changes from causal hypotheses; do not
describe an untested approach or a pattern absent from final_code as a proven fix.
Compute combined counts and rates from the result JSON with Python in Bash rather
than mental arithmetic. Use those values consistently in the file and summary.
For a composed task, also report the initial and final mean_progress_score; a
partial score alone does not prove which physical subtask completed.
Attribute observations available only in earlier analysis to that analysis.

Write outputs/findings.md with:

## Root causes observed
One bullet per distinct failure mode, identifying affected development seeds.
## What fixed them
Concrete changes and which development seeds flipped to success.
## Generalizable patterns
For each pattern: trigger/symptom; working code (5–20 lines) copied from the final code
with task-specific prompts/constants generalized; supporting seeds; target shared skill
(localize, grasp, transport, manipulation, or the Lift2 navigation topic).
Write "none" if nothing generalizes. Do not replace working code with prose.
## Blocked seeds
Remaining failures, attempted approaches and Physical/Perception/Algorithmic root causes.
## Summary
Initial and final passed/failed seeds, actual success counts and remaining uncertainty.

Return the final code/findings paths, initial/final development results and key findings.
Include the useful findings in the returned summary too: if findings.md is absent, the
Coordinator uses that summary. Only the Coordinator promotes shared skills, from
development evidence; held-out outcomes cannot drive policy or skill edits.

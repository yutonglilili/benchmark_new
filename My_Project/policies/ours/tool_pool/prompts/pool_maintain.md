## A5

## Goal
Maintain the formal Pool using this outer round's real development evidence and
the deduplicated historical evidence supplied by Host.

## Provided inputs
Current candidates, immutable identities, actual calls, output_quality, execution_effect and whole-task outcomes with coverage.

## Deliverables
Write outputs/submission/pool_update.json with the existing add/remove/replace,
notes and groups schema. Do not create a separate statistics or audit report.

## Workflow
Use the official maintenance statistics for counts and coverage. Inspect linked fragments for contradictions or uncertainty; sampled records do not replace those statistics.

1. Use supplied maintenance_evidence and the current Pool. Distinguish runtime
   validity, output_quality, execution_effect and task_outcomes, including
   coverage, missing reasons and current-wave versus historical scope.
2. Decide additions, removals, replacements and annotations under existing Pool
   rules. Read detailed calls/code only for a concrete contradiction or gap.
3. Write the complete proposal with exact aliases/versions and evidence limits
   in existing notes fields. Copy counts with their scope and denominator from
   maintenance_evidence (whole wave) or record_summary.sampled_program_statistics
   (selected sample); do not infer extra undecoded calls or replace Host counts
   with prose estimates. Reuse those counts instead of recounting every trace.
   Use existing notes to preserve relevant contradictions between local evaluation
   and actual use: observed consumer corrections/overrides, repeated rejection,
   missing inputs, and the exact evaluation coverage. Separate observations from
   hypotheses and retain the cited version and evidence scope. Do not treat call
   count or local READY as task benefit, or infer causation from unmatched programs.
   Cite a fragment for a concrete claim only after checking it in its original
   record scope; a card limitation is not itself an observed incident. Omit an
   unverified example instead of assigning a convenient historical fragment ID.
4. Submit the complete proposal and stop. Host checks its format and dependencies;
   A5 does not call self_test.

## Constraints
Uncalled means untested; unknown/checker_error establish neither a pass nor a
functional failure. They mean no valid judgment was completed. not_requested is
valid when no execution-effect check is declared. Quality alone is not task
benefit; joint observations do not prove each component's independent benefit.
No new usage/pass-rate/success-rate threshold is introduced. Public APIs stay
locked. add/replace.new select only this round's offered immutable candidates.
Removed active versions remain resolvable for existing frozen programs.
Do not change frozen behavior, rerun critics or implement tools. Changed merged
or split semantics require a future immutable candidate and normal validation.

## Done
The final proposal passes Host format/dependency checks; submit and stop.
Pool maintenance judgment remains the Agent's responsibility.

## Contract reference
Write outputs/submission/pool_update.json:
{"add":[],"remove":[],"replace":[{"old":[OLD_ALIAS],"new":[NEW_ALIAS]}],
"notes":{},"groups":{}}. replace is optional; notes/groups map aliases to text.

Use existing short notes to distinguish output_quality, execution_effect, actual
consumer adoption/rejection, fallback and task outcome within the same scope. When
local quality passes but related actions keep failing, report the recorded facts
and specific capabilities still unmeasured. Task failure alone does not prove tool
failure. Do not add an admission success-rate gate, an automatic attribution verdict,
or a new report; the next A1 receives these facts through the existing materials.

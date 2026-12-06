## A3

## Goal
Implement exactly three distinct candidate tools for the supplied frozen problem.

## Deliverables
Write outputs/submission/submit.json with the three candidate folder names.
Each folder contains tool.py defining run(inputs), and card.json describing
method, applicability, dependencies and limitations. Use the existing format.

## Workflow
1. Choose three distinct implementations from the supplied frozen contract,
   public case information and formal earlier-inner feedback. Resolve only
   concrete input/dependency gaps that block implementation.
2. Implement all three candidates and cards together. Preserve normal/rejection
   semantics, units, frames and numerical conventions. Use authorized immutable
   dependencies through their published interfaces.
3. Run native self_test({}) on the complete submission. This is the candidate
   execution entry here: fixed Host smoke cases and hard contract checks only.
4. Repair actual hard failures and rerun the affected check. Unchanged candidates
   may reuse trusted passes. Submit when all three final candidates pass.

## Constraints
Do not change the problem, preparer, I/O meanings, critic, denominator or READY.
Public cases may be inspected, but do not run local candidate comparisons,
parameter sweeps, reconstructed quality scoring or surrogate ranking tables.
An upstream public estimate is an observation, not an independent golden answer.
Only matching saved public reads replay; no live actions or private references.
Host performs formal scoring on the full fixed case set after submission.

## Done
Exactly three final candidates pass hard smoke checks. Submit and stop.
Report a contradictory frozen contract through the existing failure path.

## Contract reference
Submit submit.json {"candidates":["one","two","three"]} naming exactly three
distinct new folders, each with tool.py defining run(inputs) and a concise
card.json describing reusable function, method, applicability and limitations.
Existing immutable skills may be references/dependencies through authorized
formal_tools and previous_tools aliases. dependency_graph_file is loader
metadata, not extra permission. Public reads may replay only a matching saved
operation/arguments from this case; no new observations or robot actions.

### Candidate execution boundary
All authorized public cases remain readable, not only the smoke five. Reader
case.api is None and diagnostics give public file location, not private reference
APIs. You are not supplied executable critic/scoring workers. The native Host self_test is the sole candidate execution entry in this stage.
Do not run candidate algorithms yourself, sweep cases, recreate quality scoring,
compare estimators locally or tune against any surrogate quality reference.
This includes geometric error tables, parameter sweeps and algorithm rankings
computed from public case observations or reference implementations. A public
upstream estimate in case.context is an observation, not an independent golden
answer. Public cases may be inspected for input structure/distribution and
applicability; use only supplied Host formal feedback for quality comparisons.
Implement the three algorithm choices, check them with native Host self_test,
repair hard failures, submit and stop. Formal comparative scoring runs only on
Host after submission, on all frozen cases with the existing Top1/READY and inner cap.


Do not import the submitted candidate modules or call run() through Bash/Python,
even for a single toy input, edge case, numerical check or output-schema check.
Do not create local verification or edge-test scripts or compute expected-output
errors over the public cases. Those are candidate execution/comparison, even
when the target prescribes an exact formula and no ranking table is printed.
Write the three implementations, then use native self_test({}) as the sole
execution entry. A reported Host failure is the input to a repair; uncertainty
alone is not permission to build a parallel checker. After the final trusted
pass submit and stop.

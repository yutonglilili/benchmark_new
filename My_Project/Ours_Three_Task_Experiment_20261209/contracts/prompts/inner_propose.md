## A3

## Goal
Implement exactly three distinct candidate tools for the supplied frozen problem.

## Provided inputs
Frozen problem I/O, public cases, allowed dependencies and original Host feedback.

## Deliverables
Write outputs/submission/submit.json as the JSON object shown in the injected
submission_contract: {"candidates":["candidate_01","candidate_02","candidate_03"]}.
Use your actual three local folder names, not paths, objects or tool versions.
Each folder contains tool.py defining run(inputs), and card.json describing
method, applicability, dependencies and limitations. Use the existing format.

## Workflow
Start from the frozen contract and formal comparison. Read exact cases, diagnostics or direction fragments for a concrete implementation question; do not reread the full direction package each inner round.

1. Choose three distinct implementations from the supplied frozen contract,
   public case information and formal earlier-inner feedback. Resolve only
   concrete input/dependency gaps that block implementation.
2. Implement all three candidates and cards together. Preserve normal/rejection
   semantics, units, frames and numerical conventions. Use authorized immutable
   dependencies through their published interfaces.
3. Write submit.json and all six candidate files before native self_test({}).
   This is the candidate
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

## Execution reference
The Host self_test is the sole candidate execution entry. Do not import/call
submitted run(), write a toy/edge verification driver, reconstruct a quality
proxy or tune against public upstream estimates, including for a fixed formula.
All authorized public cases remain readable; they do not carry private critic
APIs. Inspect structure/distribution and use formal Host feedback for quality.
Immutable dependencies use the published formal_tools/previous_tools aliases;
dependency_graph_file is loader metadata, not additional permission. A public
read replays only this case's matching saved operation/arguments. No new robot
observations or actions are available.

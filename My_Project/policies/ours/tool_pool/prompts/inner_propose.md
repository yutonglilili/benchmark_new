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

   For quality optimization, use genuinely different supported decision methods;
   algebraic rewrites of one formula are not distinct functional strategies. For an
   exact computation, preserve its specified semantics and describe any numerical
   or coverage differences honestly.

   Formal feedback does not authorize changing a public frame, quaternion order,
   axis meaning or the frozen functional contract. If a score appears inconsistent,
   keep the correct public semantics and record the exact conflict and evidence in
   the existing card limitations. Do not transpose a rotation or reinterpret an axis
   solely to fit a score. Do not reconstruct the private scorer or run a local proxy.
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
If the public contract remains implementable, submit legal candidates and record
the conflict in card limitations. An impossible contract follows the existing
delivery failure path. The accepted A2 evaluation stays fixed. Record defects for the next outer A1/A2; no critic unfreezing exists.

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

READY is Host-derived from the complete formal offline evaluation: exact seed-balanced
Q >= the frozen scoring.ready_threshold. Read the frozen formula, threshold and
candidate feedback (Q, threshold, gap, coverage, errors, measurements). Quality defects
must lower the functional score. Do not change the critic, threshold or fixed case set.
Smoke checks validate execution/contracts only and never produce a formal score.

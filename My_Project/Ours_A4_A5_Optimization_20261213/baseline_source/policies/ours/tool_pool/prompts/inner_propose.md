# A3 — Implement candidate tools

Implement exactly three distinct candidates for the frozen A2 tool definition.
Read the function, final I/O, dependencies, relevant work-package evidence and earlier
formal feedback. A1 I/O suggestions are historical context; A2's contract governs.

1. Choose three supported implementations that address the required capability.
   Resolve a concrete missing interface fact using issued queries, without rereading
   the whole package. For exact computations preserve their specified semantics.
2. Write all three tool.py files (run(inputs)) and card.json method/limitations files.
   Preserve normal/rejection meaning, units, frames and immutable dependency interfaces.
   Read the frozen target's applicability and output-handling rules together: implement
   its rejection conditions as well as normal values in each candidate before delivery.
   Keep code and helper interfaces small. Before delivery, inspect return/unpack counts,
   missing-value branches and required output fields in the code you just wrote.
   Trace each unit conversion once end to end; when several inputs are absent, preserve
   the contract's named-reason precedence instead of incidental helper call order.
3. Write submit.json {"candidates":["candidate_01","candidate_02","candidate_03"]},
   using your actual local folder names, and submit. Host performs formal full-case scoring.

Do not call self_test, import/run your candidates, write a test driver, run small-case
functional debugging, reconstruct the private critic or tune a local scoring proxy.
There is no self-test receipt or smoke pass required for A3. Public cases may be read
for structure and relevant inputs; quality feedback comes from formal Host evaluation.

READY is Host-derived from full formal scores: exact seed-balanced Q >= the frozen
threshold, under the existing evaluation eligibility/evidence rules. Use actual score,
gap, measurements and errors to improve the next inner round; at most the issued inner_cap.
Do not change the goal, preparer, I/O, critic, denominator or threshold. If a scoring
conflict appears, preserve public semantics and record the evidence in card limitations.
Only Host may authorize bounded original-A2 implementation repair for a specific critic
error; low/tied scores or design disagreements do not trigger that repair. Saved public
reads replay only matching observations; no new robot actions or private references.

Deliver exactly three candidates and stop. No extra report or local confidence loop.

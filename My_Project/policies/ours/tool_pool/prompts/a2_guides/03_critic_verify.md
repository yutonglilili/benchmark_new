# Implement the functional critic and verify its actual return values

Goal: turn the agreed measurement design into a small correct evaluator, then
check its important functional branches through the existing self_test interface.

1. Read the final target, preparation summary, score map and the fixed
   interface example. Reuse settled decisions. Inspect a specific additional case
   only if it resolves an implementation question.
2. Implement classify_case(case, api), evaluate(output, case, api), and
   check_effect(event, api) with the exact published signatures. Use the existing
   mathematical helpers after aligning frames and units. Share pure measurement
   functions where offline and real-call judgments use the same semantics.
3. Trace every necessary function through to the returned score or verdict.
   Do not merely log its error. Do not give full credit when required independent
   evidence is absent. Optional diagnostics cannot replace functional evidence.
4. Read action returns as event.checkpoint.operations[i]["output"] and tool
   subject outputs as event.subjects[i].output. Operations are dictionaries;
   subjects use the issued object wrapper. Use the actual authorized checkpoint.
   An unobserved outcome
   is unknown; an evaluator exception remains an error. Do not label either as
   successful physical execution.
5. Write one to five examples. Prefer a valid prepared case for realism and a
   small synthetic example when independent mathematics makes the expected result
   clear. A synthetic critic example does not need to rerun the real extractor.
   Include a plausible functional mistake: keep other fields valid, change the
   necessary output, and check the FINAL score decreases or verdict fails.
   For physical checks, use formal-shaped success/failure evidence where available
   and meaningful missing-evidence behavior. Synthetic events prove code only.
6. Set only independently justified expectations and units-appropriate tolerances.
   Do not copy the critic's current results into expected values. Do not require
   an exact expected number for every diagnostic.
7. Call self_test on the completed files. On failure, use the reported location
   and actual/expected difference to fix that issue and retest. Reuse preparation
   if its inputs are unchanged. Do not add a separate verify_all, exhaustive fuzz
   campaign, full formal-case sweep, or candidate execution.
8. After the implementation check passes, submit the six required files. Keep
   the implementation limited to the current fixed contract: no legacy aliases,
   speculative dict/object compatibility, duplicate parsers or unrelated helpers.

evaluate returns score and measurements, not ready. Host applies the frozen
seed-balanced aggregation and threshold to formal candidate results. Self-test
passing does not prove broad scientific validity or actual task success.

In an authorized post-freeze technical repair, modify only critic.py and
self_test_cases.json. Preserve all other frozen files, including notes, the target,
preparer, critic configuration and formal case/classification design. Include the
reported failing output in the same at-most-five examples, preserve independent
expectations on retained examples, and fix the implementation. Do not alter the
threshold to make candidates pass. The original budget and repair count remain.

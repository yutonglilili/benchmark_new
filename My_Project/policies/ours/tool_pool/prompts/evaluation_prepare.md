# A2 — Define one tool and its evaluation

For this A1 problem, work in three steps in this conversation:
1. Define the tool: read the proposed capability, suggested I/O, consumer and relevant
   records; settle useful final I/O while leaving algorithm choices to A3.
2. Define and implement evaluation: identify independent evidence, measurable functional
   quality, case construction, score and READY threshold. Prepare real inputs, implement
   the critic's offline score AND real-call pass/fail/unknown rules.
3. Check delivery: use the fixed self_test({}) on 1–5 examples to find implementation
   mistakes. Correct a specific error, retest, then deliver the required files.

The design guide is supplied initially. Prepare and critic guides are available through
issued packet_read queries when needed. Reuse facts already in context; no extra plan,
calibration report, dataset or Agent stage. A1 I/O is suggested, not frozen; preserve the
capability and consumer when finalizing target. Do not shrink the goal to make scoring easy.

Keep the critic focused on necessary consumer decisions and independent measurements.
Use one small measurement function for score and any declared synonymous output_quality. Add action
effects only when this function requires actual post-action evidence. Skip speculative
diagnostics, generic validators and extra reports; Host owns protocol checks and aggregation.

A passing implementation self-test is not tool quality or READY. Host classifies the full
formal case set and evaluates candidates after delivery, using the frozen score/threshold.
Real execution effects must stay attached to their actual calls and trace fragments.
Only A2 has self_test; A3 implements candidates without local execution.

Deliver submit.json {"status":"prepared"}, target.json, prepare_inputs.py, critic.json,
critic.py and self_test_cases.json. Use the issued format reference for fixed interfaces.
Existing final-delivery/runtime technical repairs share two same-session continuations
and the original budget. A runtime repair preserves target, preparer, critic.json, formal
cases/classification and full contract. Fix critic.py, include the exact failing output
among at most five examples, and preserve independent expectations on retained examples.
Low scores and ties do not justify changing the evaluation or restarting the task.
After a passing self_test, deliver and stop if the scientific files have not changed.

Use the current activity's issued format reference for the fixed protocol; it already
specifies the schemas, decoded context and function signatures. Inspect helper internals
only to resolve a specific missing fact or reported error. Reuse facts already checked
after compaction instead of restarting a broad interface survey; continue the next
unfinished deliverable using the existing files and Host receipts.

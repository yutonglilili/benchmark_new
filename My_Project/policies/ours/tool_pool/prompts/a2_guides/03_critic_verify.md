Implement the fixed interfaces, then check a few examples and deliver.

critic.py defines classify_case(case, api), evaluate(output, case, api) and
check_effect(event, api). prepare_inputs.py defines prepare_inputs(context).
Use the issued format reference for the complete schema and example file.
evaluate returns score/measurements only. Host aggregates the full formal quality scores
and compares with frozen ready_threshold. Structural checks and self_test never give READY.

Share pure functional measurements between evaluate and output_quality where appropriate.
Use independent recorded/math references; no comparison of one candidate claim with another.
For each necessary measured result, compare its numeric value with that reference;
checking only finite/non-null values or the presence of an uncertainty is not accuracy.
Preserve every explicit capability requirement when finalizing I/O. A required quantity
or its named unavailability cannot be omitted or demoted to an optional diagnostic.
For per-quantity availability, require all necessary entries: averaging correct entries
must not let one missing reason or invented measurement reach useful quality.
Derive availability from the inputs: a named missing reason cannot excuse a null result
when the declared measurement is available. Check this with an existing good/bad example.
Implement the declared quantity exactly, including sign, axis, units and sample ordering.
Do not accept both signs or substitute an unsigned magnitude for a signed measurement.
Choose a key-error example that would expose such a semantic mismatch when applicable.
check_effect must implement the declared function's pass/fail/unknown. Physical success needs
actual associated action/observation; missing evidence stays unknown, and checker errors stay
errors. Preserve each effect's relation to its actual call, checkpoint and execution fragment.

Write self_test_cases.json as a JSON list of 1–5 examples. Prefer prepared case_ref with a
sample output. For a scorable normal result and a key functional error, check independent
final score bounds and, when declared, the synonymous output_quality status. Include missing/boundary/rejection
cases when the implementation has a separate missing/out-of-range/refusal branch; exercise
that branch within the same five-example limit, including evaluate and output_quality.
Compute shared references before branching, or initialize them on every path.
Other diagnostics need no exact answer. Expected values come from
independent evidence, never this critic's result. atol/rtol default to 1e-6; choose units-aware
tolerances at design time and preserve them with retained expectations during technical repair.

Effects use an optional object keyed by the declared checker name. Host fills event, roles,
checkpoint structure and ordinary subjects from the sample. Output-quality checks run with
its output. For a physical checker, supply reached, actual-shaped operations and independent
post-action reference examples; for joint goals supply subjects in declared role order. No
action evidence means not_tested/unknown, not physical success. Synthetic events test code only.

Call self_test({}) once on the finished implementation. It checks these examples only; no
full-case sweep, repeated determinism runs, pair calibration or candidate execution. If it
reports a real error, use the short location and actual/expected difference to fix that error
and retest. Required metrics must be returned on their legal scope; optional diagnostics
cannot replace score. Do not fill missing metrics with zero or hide exceptions with zero score.
Reuse the passing check when no scientific file changed; finish without another read/check loop.

Submit the six required files after the implementation check. No additional report or
candidate debugging. During an authorized technical repair retain the frozen scientific design,
include the exact failing case/output in the same at-most-five example file, preserve retained
independent expectations and reuse preparation. The existing two continuations and budget apply.

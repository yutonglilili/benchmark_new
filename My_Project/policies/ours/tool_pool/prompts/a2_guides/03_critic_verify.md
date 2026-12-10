# a2_guide_critic

Goal: verify that the critic measures the intended function and distinguishes legal
functional failure from useful completion.

1. Implement classify_case, evaluate and check_effect under the current contract.
   Share pure assessment logic for the same functional property. output_quality concerns
   the output; execution_effect requires its actual associated action and checkpoint.
   Missing evidence stays unknown. A child subgoal need not equal overall READY.
2. Construct independent fixtures for normal legal functional success/failure, same-input
   better/worse ranking, boundaries, missing evidence and valid rejection. Mark the
   functional pair with calibration_roles. Invalid schema tests legality and cannot
   substitute for a legal but functionally inadequate output.
3. Exercise actual public-context extraction before classification, using independently
   expected inputs. Loading already prepared inputs is not independent extraction
   coverage. Exercise every declared output_quality checker with a genuinely executed
   event fixture; Host-generated unknown does not count as checker execution.
4. Write submit.json with status=prepared and run native self_test({}) when all required
   files are complete. Read the returned calibration table, coverage and precise errors.
   Open detailed errors only when needed. Do not rerun unchanged failures automatically.
5. If a legal functional failure is READY, or good/bad outputs tie or rank backwards,
   repair the functional assessment, gates or metric implementation. Correct fixture
   expectations only from independent evidence. Never copy the tested result into
   the expected answer to make the check pass.
6. If extraction or input binding is responsible, fix target/preparer, call prepare_cases
   again and rerun the complete self_test. If only critic/fixtures changed, retest the
   same preparation. Keep the original counterexample in the verification.
7. Even after passed=true, confirm that the calibration actually covers the A1 capability
   gap. If it only tests format or a minor unrelated property, revise the same-function
   evaluation before submitting. If the function genuinely cannot be evaluated with
   the authorized evidence, use the explicit blocked path instead of weakening it.

Use independent coordinate/frame examples and declared quaternion order where relevant.
Confidence or explanatory labels alone must not improve functional score. Compare the
current method honestly when comparable output exists; do not invent a score otherwise.

Submit prepared only with a complete current-byte receipt. Fixable implementation
errors are not blocked outcomes. No automatic repair Agent starts after final delivery.
A3 receives the accepted frozen evaluation and does not tune its critic between rounds.

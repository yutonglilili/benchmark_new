Implement and test the evaluation that Host will freeze on acceptance.
1. Implement classify_case, evaluate and applicable check_effect using the exact
   supplied interfaces. evaluate returns only score and measurements. Host aggregates
   formal quality scores and derives READY from the frozen ready_threshold.
2. Preserve quality, expected_rejection and unscorable distinctions. Missing evidence
   is not success; candidate errors are not ordinary zero scores.
3. Provide at least one same-input pair: exactly one adequate better output and one
   inadequate worse output, both valid normal outputs, with independent expectations.
   Use ordinary examples for current-method or optional boundary observations.
   Do not copy the tested critic's result into its expected answer.
4. Keep the required actual input-extraction checks and applicable event checks.
   Offline score and online pass/fail/unknown use their respective evidence; do not
   generate an online verdict solely from the offline READY threshold.
5. Write submit.json as prepared, then call native self_test on all final files.
   The self-test checks independent values, pair ordering and whether the aggregate
   bad/good examples distinguish the chosen threshold. This does not score an A3 tool.
6. Repair the reported defect, reuse unchanged prepared inputs, and recheck the final
   bytes. Finish only with a passing current-byte receipt. Host-requested repairs
   continue this same conversation within the original budget.

Do not lower the threshold, remove difficult cases or invent answers merely to pass.
Do not return a separate ready boolean or create an extra calibration report.

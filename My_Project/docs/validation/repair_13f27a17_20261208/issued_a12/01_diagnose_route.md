# a12_guide_diagnose

Goal: choose the smallest useful change at the actual failure boundary.

1. Identify the earliest unmet condition in the complete task execution using
   the current program, execution facts, and public observations. Separate task
   failure, API execution failure, unavailable evidence, and tool rejection.
2. Check the exact current consumer and tool version before asserting that a
   field, behavior, or capability is absent. Batch-read only the relevant code,
   contract, and record fragments; do not repeat a broad repository survey.
3. Ask whether existing outputs already support the required decision. If the
   error is in invocation, branching, state refresh, stopping, or fallback,
   route it to program integration. If the capability exists but its output
   quality or coverage is inadequate, revise that tool. Create a new capability
   only when an actual consumer needs something existing tools cannot provide.
4. A4 being able to reimplement an algorithm does not prove the tool pool is
   sufficient. A substantial reusable estimator/planner belongs in the tool
   decision; a small control-flow repair does not need a new tool.
5. Select zero to three problems by expected relevance to the measured failure.
   Reuse a correct deterministic capability. Do not fill a quota or use READY
   as proof of physical task sufficiency.

For each selected problem, retain the observed failure, exact consumer, missing
capability, and expected decision change in the existing problem/use_plan fields.
For zero problems, record the known evidence, a supported integration change
if any, why no tool problem is currently justified, and unresolved uncertainty
in integration_note. Do not claim capability sufficiency without evidence.
Then submit directly for Host manifest validation. Do not invoke a per-problem
scientific self-test without a problem, create dummy artifacts, or load the
remaining capability-design guides. Do not erase an already-prepared problem
to bypass a later critic defect; frozen-problem consistency still applies.

If the previous round chose integration-only but the same failure remains,
recheck whether the change was correctly applied and whether capability
sufficiency was supported. This is a reassessment, not an automatic tool quota.
Next: a12_guide_design for each selected problem.

## Authoritative format reference

```json
{
  "manifest": {
    "file": "problems.json",
    "min_problems": 0,
    "max_problems": 3,
    "fields": [
      "id",
      "Q",
      "problem",
      "use_plan"
    ],
    "ids": "consecutive p01..p03 when nonempty",
    "directions": [
      "perception",
      "navigation",
      "manipulation",
      "motion",
      "recovery"
    ],
    "text_max_characters": 4000,
    "integration_note": {
      "type": "string",
      "required_when": "problems is empty",
      "nonempty_when": "problems is empty",
      "max_characters": 4000
    },
    "zero_problem_route": "Submit the manifest and short integration_note directly for Host acceptance; no per-problem files or scientific self_test."
  },
  "lifecycle": "Zero problems: submit the manifest and short integration_note for Host acceptance; no critic self_test. Actual problems: first successful prepare freezes problem/use_plan,target,preparer and full real cases; then critic/independent fixtures; native self_test must pass current bytes, original accept_critic freezes epoch. stage_status.manifest_valid reports current format only; checked_current_bytes is per problem, not final A12 acceptance. Unfinished other declarations do not invalidate this problem's receipt. No automatic unfreezing or deletion of already-prepared problems."
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a12_guide_design"]}
```

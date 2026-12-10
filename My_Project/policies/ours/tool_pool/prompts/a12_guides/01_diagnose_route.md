# a12_guide_diagnose

Goal: identify the most useful capability or integration change from actual
execution evidence. Low task success requires renewed diagnosis, not a tool quota.

1. Locate the earliest unmet condition that prevents the intended task. Separate
   task outcome, API return status, tool rejection, missing evidence, measured
   current state, predicted state, and historical best state.
2. Match each inspected trace to its executed source program and exact tool
   versions. Use the supplied actual-call counts. A flag in the current reference
   program does not describe every sampled program. Cached executions are old
   evidence, not independent retests. Batch-read only the relevant source,
   contract and fragments using their direct entries.
3. Check the previous integration hypothesis against newly executed evidence:
   was the proposed change actually implemented, and did the same bottleneck
   remain? Do not repeat an old diagnosis as a newly measured fact.
4. Distinguish a local integration defect from an inadequate reusable decision
   capability. A wrong argument, omitted return check or isolated call-order bug
   belongs in A4. Repeated state estimation, ranking, target selection, planning
   or recovery decisions may justify a tool revision or a new tool, even when
   all underlying APIs exist or similar code is already inside the policy.
   Honest API failure signals do not establish sufficient decision capability.
5. Inspect the existing capability's actual use and limits. Local READY is not
   proof of task sufficiency. Repeated consumer overrides, corrections, rejection
   or poor associated outcomes require reassessment; they do not alone prove
   that the tool caused the task failure.
6. For a plausible capability change, identify the consumer decision it changes,
   the public inputs available at that decision, and a feasible independent
   evaluation. Then select zero to three useful problems. Prefer one well-grounded
   bottleneck over several weak proxies; reuse an already-correct exact function.

Use the existing problem/use_plan fields for selected problems. Reuse an old tool
as the revision target when appropriate; a different name is not a new capability.

For zero problems, use integration_note to distinguish: a supported integration
repair with sufficient existing capability; a capability gap blocked by specified
input/evaluation evidence; or insufficient evidence for a useful problem. Include
the relevant previous change and fresh result when available. The latter two
reasons do not establish that the tool pool is sufficient. No new report is needed.

Submit a zero-problem manifest directly for Host acceptance. Do not load later
guides, create dummy artifacts or invoke per-problem self_test without a problem.
Never remove an already-prepared problem to bypass a later defect.
Next: a12_guide_design for each selected problem.

First identify the failed consumer decision from actual execution and source.
Separate a local call/control-flow bug from a reusable decision problem. State the
current method, actual public input acquisition, applicable domain and failure
boundary; distinguish exact computation from an optimizable method space. Confirm
independent comparable evidence and what legal output would still be insufficient
before choosing the target. Consumer interface constraints matter, but an editable
consumer's accidental static preference is not scientific truth. Keep zero problems
when a defensible offline objective is unavailable; explain the evidence limit and
A4 integration work in integration_note. Do not manufacture weak proxies to fill slots.

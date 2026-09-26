---
name: lift2-evosearch-iteration
description: End-to-end ASPIRE K-candidate evolutionary repair mechanics for Lift2.
upstream_source: .claude/libero/evosearch/skills/evosearch-iteration.md
---

# Lift2 Evolutionary Search Iteration Guide

## Fixed Loop

```text
task analysis from permitted evidence
  -> K=8 hypothesis-diverse frozen programs
  -> execute all K on identical development instances
  -> inspect complete success and failure evidence
  -> rank and retain top three mechanisms
  -> update hypotheses and generate K=8 descendants
  -> complete exactly the manifest's fixed iteration count
```

Never write candidates before `task-analysis.md`, select from incomplete
results, change development IDs between iterations, or inspect another
partition.

## Candidate Diversity

Candidate A in iteration zero is the Fix Loop policy verbatim. Candidates B-H
must test distinct hypotheses. Useful variation axes include perception prompt
and verification, candidate grasp choice, arm choice, base/lift staging,
approach geometry, transport waypoints, retry conditions, and structured
failure recovery. Varying only numeric constants without a different predicted
failure signature is not diversity.

For later iterations:

- seed from top three survivors across all completed iterations;
- retain mechanisms with positive evidence;
- make one primary causal change per child;
- include at least one structurally novel candidate during a plateau;
- never hard-code instance IDs, pixel/mask order, or observed world positions;
- keep policy code within the selected Tool API.
- call selected Tool API functions as direct globals and ensure module
  execution reaches the policy; never depend on a `tools` object or leave only
  uncalled function definitions.

Each candidate docstring must make its hypothesis falsifiable from Agent Evidence operation records
or structured returns.

## Evaluation Directory

```text
iter_NN/
  candidate_A/code.py
  candidate_A/eval/<native-run-artifacts>/
  ...
  candidate_H/code.py
  candidate_H/eval/<native-run-artifacts>/
  iter_summary.json
  trace-analysis.md
```

The Controller dispatches independent candidate/seed jobs across the manifest's
persistent Isaac workers. It records code hashes, requested instance order,
actual `instance_map.json`, task completion, reward, execution status, log, and
artifact paths. A nonzero command or missing trial remains an error; never
remove it from the denominator.

## Reading Results

Rank only after all eight candidates have one terminal record for every
development instance. Use:

1. task-completion rate;
2. mean reward;
3. fewer execution/infrastructure errors;
4. stable candidate name.

Reward alone is insufficient. Read representative success and failure traces
for every candidate, and all failures whose phase differs from the dominant
cluster.

Record for each hypothesis:

- supported, contradicted, or inconclusive;
- instances and artifact paths;
- earliest divergent Tool call/phase;
- whether failure is perception, planning, execution, contact, verification,
  policy logic, or infrastructure;
- mechanism to retain or eliminate.

## Iteration Log Template

```markdown
### iter_NN

| Candidate | Parent | Success | Mean reward | Errors | Hypothesis verdict |
|---|---|---:|---:|---:|---|

Top-three surviving mechanisms:
1. ...
2. ...
3. ...

Eliminated:
- ... because ... at <evidence path>

Open questions:
- ...

Next population hypotheses:
- candidate_A: ...
...
- candidate_H: ...
```

## Generalization

Development instances are evidence, not a lookup table. Prefer policies that
work for mechanistic reasons across varying geometry. Do not fit thresholds to
one observed instance, assume the first segmentation, infer hidden object
identity, read asset geometry, or treat command issuance as physical success.

When a candidate succeeds, identify which verification proves success and
whether that signal exists across all successful instances. When it fails,
identify the earliest causal divergence, not only the final reward.

## Promotion Boundary

Actors can propose skills only from development evidence. A proposal includes
trigger, exact reusable code/procedure, why it works, evidence, limitations,
and counterexamples. The Coordinator decides promote/reject and records hashes.
Validation and evaluation outcomes never modify skills.

## Validation And Held-Out Boundary

The EvoSearch Actor ends after `evosearch_best_code.py` and `findings.md`. The
Coordinator evaluates frozen Fix and Evo candidates on validation, selects by
the predetermined rule, and evaluates the read-only winner on held-out IDs.
No candidate regeneration or debugging occurs after development.

## Completion Checklist

- `task-analysis.md` existed before candidates.
- Every iteration contains exactly K=8 distinct candidate programs.
- Candidate A in iteration zero exactly hashes to the Fix Loop policy.
- Every candidate used the same ordered development IDs.
- All results and failures remain in the denominator.
- Each next population follows documented evidence and parents.
- Every configured iteration completed; success thresholds are metrics only.
- Best policy and findings contain source paths and hashes.
- No validation/evaluation artifact was accessed.
- No backend or unselected Tool API was used.

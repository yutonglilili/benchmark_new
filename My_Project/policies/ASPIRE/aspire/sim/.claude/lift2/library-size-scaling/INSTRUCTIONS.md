---
name: lift2/library-size-scaling/INSTRUCTIONS
description: Evaluate ASPIRE with isolated frozen Lift2 skill snapshots.
upstream_source: .claude/libero/library-size-scaling/INSTRUCTIONS.md
---

# Lift2 Library-Size Scaling

Select and freeze the snapshot series before evaluation. Every snapshot needs
promotion provenance, content hash, source-task boundary, API/config hashes,
and an exact skill count. Snapshot construction may use only declared source
development evidence.

Evaluate each snapshot on the same target tasks, ordered instance lists, model,
prompts, budgets, Tool API, and simulator config. Use fresh actors and isolated
output roots. Evaluation is read-only: no skill extraction, promotion,
reordering, or snapshot mutation. Record invalid jobs and actual snapshot
visibility alongside outcomes and resource use.

Do not infer a scaling result from file size or raw extracted-function count;
the independent variable is the reviewed, visible frozen skill set.

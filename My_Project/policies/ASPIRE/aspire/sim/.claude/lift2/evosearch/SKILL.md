---
name: lift2-evosearch
description: Run complete ASPIRE Evolutionary Search, validation selection, and held-out Lift2 evaluation.
---

# Lift2 Fix Loop Plus Evolutionary Search

Read `../CLAUDE.md`, the run workspace's generated `inputs/api-reference.md`, this directory's
`INSTRUCTIONS.md`, `clean-task-slate.md`, `subagent-prompt.md`, and every
companion module listed by `skills/README.md`.

Run order:

1. Preflight, approval, manifest validation, and fresh campaign.
2. Confirm the frozen Fix Loop baseline.
3. Dispatch isolated per-task EvoSearch Actors.
4. Generate and evaluate K=8 diverse candidates per iteration only on
   development instances.
5. Evolve from top survivors using trace evidence for up to five iterations.
6. Let only the Coordinator review development findings for promotion.
7. Freeze best EvoSearch and Fix Loop candidates plus the contract.
8. Select one winner on validation instances without adaptation.
9. Evaluate the frozen winner on held-out instances.

The Python Controller owns the fixed sequence, replay execution, aggregation,
hashing, and deterministic winner rule. It must not replace the Actor's task
analysis, candidate generation, trace diagnosis, evolution, or findings, nor
the promotion reviewer's semantic judgment.

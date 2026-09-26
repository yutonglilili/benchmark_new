---
name: lift2/inference-time-scaling/INSTRUCTIONS
description: ASPIRE inference-compute scaling on RoboLab Lift2.
upstream_source: .claude/libero/inference-time-scaling/INSTRUCTIONS.md
---

# Lift2 Inference-Time Scaling

Hold the task/instance partition, Tool API, model family, frozen skill snapshot,
prompt templates, simulator config, and scoring rule fixed. Define the compute
levels before seeing evaluation results. A level may vary only its declared
inference resource, such as candidate count, actor steps, replay allowance, or
token budget.

Run every level in an isolated output root with fresh actors and identical
instance ordering. Do not let a higher level read lower-level policies or
detailed evaluation artifacts unless the upstream protocol explicitly defines
that information as part of the measured resource. Record actual tokens,
replays, wall time, valid/invalid jobs, success, and snapshot/config hashes.

The project launcher and helpers execute individual ASPIRE jobs; they do not
choose levels, adapt budgets, or stop early based on comparative performance.

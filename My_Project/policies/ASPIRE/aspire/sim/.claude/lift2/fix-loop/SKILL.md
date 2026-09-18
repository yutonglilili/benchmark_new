---
name: lift2-fix-loop
description: Run the complete original ASPIRE Coordinator/Actor Fix Loop on project RoboLab Lift2 tasks.
---

# Lift2 ASPIRE Fix Loop

Read, in order:

1. `../../../../AGENTS.md`
2. `../../CLAUDE.md`
3. `../CLAUDE.md`
4. the run workspace's generated `inputs/api-reference.md`
5. `INSTRUCTIONS.md`
6. `clean-task-slate.md`

The protocol is fixed:

1. The Python Controller validates the manifest and creates a fresh campaign.
2. It dispatches Stage 1 Actors only on development instances.
3. A separate promotion reviewer reasons over development evidence and authors
   reusable skill changes; the Controller validates and applies them.
4. The Controller freezes skills and the full experimental contract.
5. Native replay validates and evaluates the frozen winner without an Agent.
6. The Controller preserves and reports every outcome.

Use only `scripts/lift2/run_frozen_program.py` for Controller-owned replays.
Preserve ASPIRE's Actor and promotion reasoning; the native baseline
`REGENERATE/FINISH` loop is not a substitute for the Fix Loop.

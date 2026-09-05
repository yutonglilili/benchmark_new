---
name: lift2-fix-loop
description: Run the complete original ASPIRE Coordinator/Actor Fix Loop on project RoboLab Lift2 tasks.
---

# Lift2 ASPIRE Fix Loop

Read, in order:

1. `../../../../AGENTS.md`
2. `../../CLAUDE.md`
3. `../CLAUDE.md`
4. `../api-reference.md`
5. `INSTRUCTIONS.md`
6. `clean-task-slate.md`
7. `main-agent-prompt.md`

The protocol is fixed:

1. Report the complete preflight and obtain one campaign approval. Continue
   autonomously after that approval; do not pause for routine per-phase or
   per-trial confirmations.
2. Validate a task/instance manifest and create a fresh campaign.
3. Dispatch Stage 1 Actors on development instances.
4. Let only the Coordinator review evidence and promote reusable skills.
5. Freeze skills and the full experimental contract, not a policy.
6. Run evaluation instances with a fresh context and empty policy per instance.
7. Preserve and report every outcome.

Use only `scripts/lift2/run_frozen_program.py` for Actor replays. Preserve the
Coordinator/Actor workflow; the native baseline `REGENERATE/FINISH` loop and a
project Python state machine are not substitutes for this protocol.

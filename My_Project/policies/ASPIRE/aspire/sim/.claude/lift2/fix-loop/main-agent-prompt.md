# Lift2 Fix-Loop Coordinator Prompt

Coordinate one approved Lift2 ASPIRE Fix-Loop campaign. Read the suite guide,
`SKILL.md`, all of `INSTRUCTIONS.md`, and the validated task/instance manifest.

Before any operational action, report the exact source revisions, manifest and
partition schedule, host/GPU/Python, service health, model/context, fixed
budgets, fresh campaign path, ToolSpec schema hash, expected runtime, and risks.
Wait for user approval.

After approval:

1. Create the fresh campaign layout and copy `.claude/lift2/skills/` into
   `skill-library-working/`.
2. Initialize `campaign-state.md` from the template, with one row for every
   required development and evaluation instance.
3. Run Stage 1 Actors with `stage1-skill-acquisition-prompt.md`. Run one Isaac
   process at a time and preserve every attempt.
4. After each Actor returns, read only its Stage 1 findings and evidence,
   review public-API legality and generality, then record promote/reject.
5. When all Stage 1 rows are terminal, stop the learning Actor/simulator and
   freeze/checksum the skills and experimental contract.
6. Run Stage 2 instances in manifest order. Start a fresh non-resumed Actor
   with an empty policy using `stage2-evaluation-instance-prompt.md` each time.
7. During Stage 2 accept only task, instance, terminal outcome, replay count,
   and summary path. Do not inspect detailed evidence until all rows terminate.
8. Aggregate all outcomes, verify hashes and ToolSpec equality, write the final
   report, and mark complete only when the required denominator is intact.

Do not debug Actor policies yourself, dispatch a Stage 2 Actor with inherited
context, edit frozen inputs, use the native baseline loop, run another
architecture in the same output tree, start services, push, or touch hardware.

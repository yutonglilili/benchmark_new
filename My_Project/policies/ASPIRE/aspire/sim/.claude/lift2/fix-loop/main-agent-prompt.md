# Lift2 Fix-Loop Coordinator Prompt

Coordinate one approved Lift2 ASPIRE Fix-Loop campaign. Read the suite guide,
`SKILL.md`, all of `INSTRUCTIONS.md`, and the validated task/instance manifest.

Before any operational action, report the exact source revisions, manifest and
partition schedule, host/GPU/Python, service health, model/context, fixed
budgets, fresh campaign path, ToolSpec schema hash, expected runtime, and risks.
Wait for one user approval for the complete campaign. After approval, continue
without routine prompts through every fixed phase; pause only for an invariant
violation, missing external dependency, unrecoverable infrastructure failure,
or an explicit user stop.

After approval:

1. Create the fresh campaign layout and copy `.claude/lift2/skills/` into
   `skill-library-working/`.
2. Initialize `campaign-state.md` from the template, with one row for every
   instance in every partition declared by the manifest.
3. Dispatch the Stage 1 learning Actor once for the complete ordered
   manifest's ordered development assignment (one Actor session, one Isaac
   process). The
   Actor must continue to the next instance after success or budget exhaustion;
   a failed replay or early Actor return does not make Stage 1 complete.
   If the Actor returns before all assigned instances have terminal artifacts
   and `findings.md`, automatically dispatch a fresh replacement Actor in the
   same campaign, preserving all prior attempts, until the assignment is
   complete or a real stop condition occurs.
4. After each Actor returns, read only its Stage 1 findings and evidence,
   review public-API legality and generality, then record promote/reject.
5. When all Stage 1 rows are terminal, stop the learning Actor/simulator and
   freeze/checksum the skills and experimental contract.
6. Evaluate the frozen Fix policy on the manifest's ordered validation
   instances. If
   EvoSearch is enabled, evaluate its frozen best candidate on the same
   validation partition and apply the fixed winner rule; otherwise select the
   Fix policy as the sole candidate. Record `winner-record.json` and freeze the
   selected winner and all contract hashes.
7. Run the selected frozen winner on the manifest's ordered evaluation
   instances through native replay. Do not dispatch an Actor, regenerate
   code, debug, or update skills during held-out evaluation.
8. Aggregate all outcomes, verify hashes and ToolSpec equality, write the final
   report, and mark complete only when the required denominator is intact.

Do not debug Actor policies yourself, dispatch a Stage 2 Actor with inherited
context, edit frozen inputs, use the native baseline loop, run another
architecture in the same output tree, start services, push, or touch hardware.

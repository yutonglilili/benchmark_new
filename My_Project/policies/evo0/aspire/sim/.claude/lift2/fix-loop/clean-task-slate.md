# Lift2 Fix-Loop Clean Slate

Before a campaign:

- Confirm approved manifest, commit, model, budgets, GPU, service config, and
  a fresh path that does not contain prior results.
- Use `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python` and confirm no stale
  Isaac process owns the selected GPU.
- Validate external service health without starting or stopping user-owned
  services. Record managed services that are not yet listening as
  `pending-native-start`; the native Lift2 tool session starts and health-checks
  them when an approved trial is created.
- Validate all instance partitions are disjoint.
- Resolve and hash the task-selected project ToolSpec set.
- Copy repository Lift2 skills into the campaign working library.

Before each Stage 1 instance:

- Confirm the instance belongs to `development` and no validation/evaluation
  artifact has been accessed.
- Use the Actor's current development policy and a new attempt directory.
- Preserve older attempts and permit shared-library proposals only through
  `findings.md`.

Before freeze:

- Confirm every development row is terminal and every proposed promotion has
  an auditable decision.
- Stop the Stage 1 Actor and simulator before hashing.
- Freeze skills, config, prompts, budgets, ToolSpec schema, model, manifest, and
  protocol together.

Before each Stage 2 instance:

- Verify frozen hashes and evaluation membership.
- Terminate the previous Actor and simulator.
- Create an empty policy and start a non-resumed context.
- Expose only frozen inputs and the new instance's private directory.
- Confirm no Stage 1 policy or earlier Stage 2 detail is visible.

If a check fails, stop and record it. Never manufacture a clean slate by
deleting, moving, renaming, or overwriting evidence.

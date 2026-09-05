# Lift2 Stage 2 Frozen Evaluation Protocol

This is a frozen held-out execution for instance `<INSTANCE_ID>` of task
`<TASK_ID>` at `<TASK_FILE>`. Use the selected winner code at `<WINNER_CODE>`,
frozen skills at `<FROZEN_SKILLS>`, frozen manifest `<FROZEN_MANIFEST>`,
private directory `<INSTANCE_DIR>`, service config `<SERVICE_CONFIG>`, and
fixed limits `<BUDGETS>`.

Follow all of `INSTRUCTIONS.md` and `../api-reference.md`. Verify frozen hashes
and the run-local project ToolSpec schema before replay.

Read only fixed suite/API docs, frozen skills, the task instruction/config, and
your private instance directory. Never read Stage 1 artifacts, another
evaluation instance, Coordinator diagnostics, mutable skills, or a prior
policy/transcript.

Do not start Claude, construct a policy, edit the winner, or run a fix loop.
Execute only `<WINNER_CODE>` on `<INSTANCE_ID>` through
`scripts/lift2/run_frozen_program.py`, preserving the native summary, trace,
video, and structured result in a new attempt directory.

Write `instance-summary.md`. Return only:

```text
TASK: <TASK_ID>
INSTANCE: <INSTANCE_ID>
OUTCOME: <success|budget-exhausted|infrastructure-failed|invalid>
REPLAYS: <count>
SUMMARY: <path>
```

Do not return policy details, diagnoses, images, traces, or lessons. This is a
runtime execution record, not an Actor episode.

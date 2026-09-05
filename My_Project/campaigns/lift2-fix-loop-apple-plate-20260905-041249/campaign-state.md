# Lift2 ASPIRE Fix-Loop Campaign State

Only the Coordinator updates this append-preserving file.

## Manifest

- Campaign ID: `lift2-fix-loop-apple-plate-20260905-041249`
- Task/instance manifest: `campaigns/aspire_apple_plate.yaml` / `ba19c33cc308b74952eb9d5b7541567fbb419dbf20d818bfdff529b9fe1ccaad`
- Vendored ASPIRE baseline: `5e33c3c09203f9f69317ddf7d15346261e882a3f`
- Project commit/dirty state: `5e33c3c09203f9f69317ddf7d15346261e882a3f` (11 dirty files)
- Model/context: `haiku` (Claude Haiku 4.5), max_tokens: 20480, reasoning_effort: medium, temperature: 0.2
- Stage 1 / per-instance budgets: 20480 tokens per Actor call, 1800s timeout, 0 retries
- Host/GPU/Python: Linux, GPU [0], `/home/lyt/miniconda3/envs/lyt_isaac50/bin/python`, Isaac processes: 1
- Service config: `configs/agent_tools/services_remote_models.yaml`
- Project ToolSpec schema: `3d852f4dac637ea04707c36004c9a2dda174d404b10879e40366d631a466cbf3`
- Approval reference: User explicit approval
- Status: `stopped` (superseded before Actor/Isaac/trial dispatch; do not resume)

## Instances

Append or update one row per assigned instance. Never replace terminal Stage 2 rows.

| Stage | Task | Partition | Instance | Status | Outcome | Replays | Actor/session | Summary |
|---|---|---|---:|---|---|---:|---|---|
| 1 | apple_plate | development | 1 | pending | | | | |
| 1 | apple_plate | development | 2 | pending | | | | |
| 1 | apple_plate | development | 3 | pending | | | | |
| 1 | apple_plate | development | 4 | pending | | | | |
| 1 | apple_plate | development | 5 | pending | | | | |
| 1 | apple_plate | development | 6 | pending | | | | |
| 1 | apple_plate | development | 7 | pending | | | | |
| 1 | apple_plate | development | 8 | pending | | | | |
| 1 | apple_plate | validation | 9 | pending | | | coordinator | |
| 1 | apple_plate | validation | 10 | pending | | | coordinator | |
| 1 | apple_plate | validation | 11 | pending | | | coordinator | |
| 1 | apple_plate | validation | 12 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 13 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 14 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 15 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 16 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 17 | pending | | | coordinator | |
| 2 | apple_plate | evaluation | 18 | pending | | | coordinator | |

Allowed states: `pending`, `running`, `success`, `budget-exhausted`, `infrastructure-failed`, `invalid`, `stopped`.

## Promotions

| Task | Instance | Decision | Skill path | Evidence | Record |
|---|---:|---|---|---|---|

## Freeze

- Frozen manifest: (pending Stage 1 completion)
- Frozen library: (pending Stage 1 completion)
- Config/API/prompt/protocol hashes: (pending Stage 1 completion)
- Stage 1 Actor and simulator stopped: `no`
- Frozen tree read-only and verified: `no`

## Deviations

(none yet)

## Completion

- Held-out terminal episodes: `0/6`
- Held-out successes: `0/6`
- Final report: (pending)
- Backend/privileged API used: `no`
- Real hardware used: `no`

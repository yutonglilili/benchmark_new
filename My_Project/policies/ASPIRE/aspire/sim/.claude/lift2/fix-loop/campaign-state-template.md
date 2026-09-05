# Lift2 ASPIRE Fix-Loop Campaign State

Only the Coordinator updates this append-preserving file.

## Manifest

- Campaign ID: `<id>`
- Task/instance manifest: `<path / sha256>`
- Vendored ASPIRE baseline: `<commit>`
- Project commit/dirty state: `<value>`
- Model/context: `<value>`
- Stage 1 / per-instance budgets: `<values>`
- Host/GPU/Python: `<values>`
- Service config: `<path / sha256>`
- Project ToolSpec schema: `<sha256>`
- Approval reference: `<value>`
- Status: `preflight|stage1|freeze|stage2|reporting|complete|stopped`

## Instances

Append or update one row per assigned instance. Never replace terminal Stage 2
rows.

| Stage | Task | Partition | Instance | Status | Outcome | Replays | Actor/session | Summary |
|---|---|---|---:|---|---|---:|---|---|
| 1 | `<task>` | development | `<id>` | pending | | | | |
| 1 | `<task>` | validation | `<id>` | pending | | | coordinator | |
| 2 | `<task>` | evaluation | `<id>` | pending | | | coordinator | |

Allowed states: `pending`, `running`, `success`, `budget-exhausted`,
`infrastructure-failed`, `invalid`, `stopped`.

## Promotions

| Task | Instance | Decision | Skill path | Evidence | Record |
|---|---:|---|---|---|---|

## Freeze

- Frozen manifest: `<path / sha256>`
- Frozen library: `<path / sha256>`
- Config/API/prompt/protocol hashes: `<values>`
- Stage 1 Actor and simulator stopped: `no`
- Frozen tree read-only and verified: `no`

## Deviations

Append timestamp, phase/task/instance, evidence path, validity impact, and
action. Never erase an event.

## Completion

- Held-out terminal episodes: `<done>/<required>`
- Held-out successes: `<success>/<required>`
- Final report: `reports/final-report.md`
- Backend/privileged API used: `no`
- Real hardware used: `no`

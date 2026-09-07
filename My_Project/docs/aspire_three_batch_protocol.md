# ASPIRE Lift2 Three-Batch Protocol

This document defines the executable relationship between the source-task
campaigns and frozen zero-shot transfer. It does not define the benchmark task
inventory; task IDs, assets, success predicates, and seed files must already be
complete before a real experiment manifest is created.

## Batch Semantics

The only valid order is:

```text
single_skill (Fix/Evo source tasks)
  -> frozen final snapshot
multi_skill (Fix/Evo composite source tasks)
  -> frozen final snapshot
zero_shot (held-out tasks, one code generation per task)
```

The first two batches use `scripts/start_aspire_campaign.sh`. Their Task,
EvoSearch, findings, promotion, and report Agents retain the same responsibilities
as a normal ASPIRE campaign. The second batch starts from the exact final
snapshot of the first batch.

The final batch uses `scripts/start_aspire_transfer.sh`. For each task it:

1. copies and verifies the frozen source snapshot;
2. creates an isolated workspace containing only task instruction, allowed Tool
   API, and the frozen skills;
3. invokes the code-generation Agent exactly once;
4. freezes that first executable policy;
5. executes the same policy bytes on every evaluation seed;
6. writes a structured report, then invokes a report-only Agent;
7. never creates development, validation, findings, promotion, or library-update
   phases.

## Snapshot Reference

Every cross-campaign snapshot reference contains all three fields:

```yaml
path: /absolute/path/to/library_012
snapshot_manifest_sha256: <sha256-of-snapshot-manifest.json>
content_tree_sha256: <snapshot content hash recorded by the manifest>
```

The loader verifies both hashes before any Agent or Isaac process starts. A
normal Fix/Evo campaign may consume one through top-level
`initial_skill_snapshot`. The snapshot manifest is retained as provenance but is
not copied into the mutable working library.

## Direct Zero-Shot Manifest

```yaml
schema_version: 1
suite: lift2
campaign_type: zero_shot_transfer
source_snapshot:
  path: /absolute/path/to/library_016
  snapshot_manifest_sha256: <sha256>
  content_tree_sha256: <sha256>
tasks:
  - task_id: held_out_task
    task_file: robolab/tasks/held_out_task.py
    scene_usd: assets/optimized_tasks/held_out_task/scene.usda
    seed_file: configs/benchmark/seeds/held_out_task.json
    instances:
      evaluation: [1, 2, 3]
execution:
  gpu_ids: [0]
  isaac_processes: 1
  envs_per_process: 1
  max_parallel_jobs: 1
  timeout_seconds: 1800
  retries: 0
protocol:
  mode: zero_shot_transfer
  model: gpt-5.5
  max_tokens: 20480
  reasoning_effort: medium
```

`protocol.max_tokens` 固定为单次 Controller Agent invocation 的累计 output token
预算。Controller 保存 GPT-5.5 Responses Agent 的结构化 result，在
`invocation.json` 中记录 usage，并在实测累计 output token 超限时 fail closed。
任务结构化报告中的 `agent_usage` 从所有 invocation records 重算；API 未报告金额
时 cost 保持 unavailable/`null`，不会按 0 处理。

`instances` may contain only `evaluation`. `scene_usd` and `seed_file` are
mandatory, every requested seed must exist, and the seed contract's scene hash
must match the selected USD.

Launch only after preflight passes:

```bash
bash scripts/start_aspire_transfer.sh <transfer-manifest.yaml> --preflight-only
bash scripts/start_aspire_transfer.sh <transfer-manifest.yaml>
```

## Three-Batch Manifest

The experiment-level manifest references three child templates:

```yaml
schema_version: 1
suite: lift2
experiment_type: aspire_skill_evolution
batches:
  single_skill: campaigns/aspire_single_skill.yaml
  multi_skill: campaigns/aspire_multi_skill.yaml
  zero_shot: campaigns/aspire_zero_shot.yaml
```

The two source templates are ordinary Fix/Evo manifests and must not contain
`initial_skill_snapshot`. The zero-shot template uses this deferred marker:

```yaml
source_snapshot: previous_batch
```

The experiment Controller replaces these deferred inputs with the prior batch's
verified snapshot reference and writes immutable `resolved-manifest.yaml` files.
It refuses changed templates, changed resolved manifests, changed snapshots, a
different batch order, or duplicate task IDs across batches.

```bash
bash scripts/start_aspire_experiment.sh <experiment-manifest.yaml> --preflight-only
bash scripts/start_aspire_experiment.sh <experiment-manifest.yaml>
```

Resume always uses the same root:

```bash
bash scripts/start_aspire_experiment.sh <experiment-manifest.yaml> \
  --experiment-root <existing-root> --resume
```

## Readiness Boundary

The protocol implementation has fake end-to-end, failure-injection, resume, and
single-task transfer smoke coverage. A formal three-batch run remains blocked
until the benchmark supplies the complete source/composite/held-out task files,
optimized scenes, success predicates, and frozen seed manifests. Placeholder
task names or repeated fixed scenes are not valid experiment inputs.

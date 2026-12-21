# ASPIRE Lift2 Bootstrap

The adapter in `policies/aspire_family/` is the project bootstrap for the complete vendored ASPIRE source
at `policies/ASPIRE`. It starts Isaac, resolves the task's project Tool API,
configures the vendored Lift2 suite, and then calls ASPIRE's native
`launch -> runner -> trial` path.

The method in `robolab/benchmark/aspire.py` owns stages and research prompts.
`aspire_execution.py` owns native trial resources and completed seed recovery.
The composed-task preset starts three tasks with four workers each. Independent
Fix reads the same frozen single-skill library for every task and skips promotion.
Evo starts only after the full Fix queue completes. The Coordinator promotes
development findings during Evo. Fix/Evo findings remain Agent
research summaries; comparison reports are deterministic measured results.

```text
policies/ASPIRE/aspire/sim/.claude/lift2/
```

## Native Lift2 Trial

以下为独立冻结程序回放示例；替换为实际冻结代码路径，不在此命令选择研究模型。正式模型选择走根目录 README 的 profile 配置。

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/evaluate.py \
  --architecture aspire \
  --task-file robolab/tasks/single_skill_tasks/task_01_nav2_microwave.py \
  --replay-code /data-training/lyt/outputs/frozen_program/code.py \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --instance-ids 25 26 \
  --protocol aspire_native \
  --output-dir /data-training/lyt/outputs/aspire_native_acceptance \
  --evaluation-mode fast \
  --record-video \
  --headless
```

The canonical ASPIRE YAML is:

```text
policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml
```

The bootstrap always enforces:

```text
task.agent_tools
  -> BoundToolPool
  -> Lift2ToolSession
  -> aspire.sim.cap.integrations.lift2.Lift2ToolPoolApi
  -> generated Python functions
```

The sole human-maintained description of those functions is the
[Tool API](../runtime/AGENT_TOOL_API.md). Run-local API files are generated from the selected
registry entries and are immutable task-scoped snapshots, not another API
declaration.

Generated code does not receive `env` or `APIS`, and the Lift2 low-level env
does not forward arbitrary backend attributes. Each ASPIRE trial is mapped to
the corresponding configured instance ID and recorded in `instance_map.json`.

The registry resolves the selected tools and validates them when creating the
actual `BoundToolPool`. `agent_tool_manifest.json` records the tools, schema,
and implementation version used in that run. Formal ASPIRE evaluation does not
run the separate CaP-X/ASPIRE comparison check or write `preflight_report.json`
and `tool_contract_validation.json` for each seed.

## Frozen Program Replay

`--replay-code` writes the program into `cfg.env.cfg.oracle_code` and sets
ASPIRE's existing `use_oracle_code` path. No `LaunchArgs` extension or custom
trial loop is used.

Each replay has independent writable `outputs`. Its `inputs` and `evidence`
are two fixed directory links to the frozen version, so a seed does not
recreate the accumulated evidence tree. Development publication grants the
Actor read-only access to those exact targets. Evaluation temporary directories
preserve these two links and copy other dependencies by value; evaluation
outputs do not write back to development. Removing an interrupted temporary
copy must not follow the links when changing directory permissions.

Every completed or failed native run also writes schema-v2
`benchmark_results.json`. ASPIRE results carry an explicit protocol label and
the aggregate path is `architecture -> protocol -> task`; Fix Loop,
EvoSearch-development, validation, and held-out outcomes are never flattened
into one task bucket.

## Full Protocols

The formal entry is `scripts/benchmark.py`; `robolab/benchmark/aspire.py`
implements Fix/Evo scheduling and dispatches the current phase prompts from
`.claude/lift2`. The original multi-stage runbooks are reference sources,
not a second runtime controller.

ASPIRE ranks Fix parents, Evo candidates and frozen validation submissions by
whole-task success rate first and mean progress second.
[Ours](../ours/accounting.md) ranks by validation success alone.
Both favor the final policy on an exact tie under their respective rules. Only
the winner runs held-out. Missing validation is incomplete, never selected by held-out.
Evo targets eight candidates but accepts partial populations; actual counts and
partial delivery are recorded per generation.

Candidate/validation scoring uses `--evaluation-mode fast --no-record-video`;
held-out evaluation uses `fast --record-video` and retains the head, left-wrist,
and right-wrist streams for humans. Independently, every Tool call writes the
same mode-invariant `agent_evidence/` protocol. Only development evidence is
published to reasoning Agents, including public native keyframes when captured;
operator videos and private debug images are excluded. `run_frozen_program.py` routes through the same unified
evaluator and fixes the actual Isaac process to `ROBOLAB_EVAL_PYTHON` (host
default: `lyt_isaac50`, Python 3.11).

## Formal output retention

Formal runs retain scores and seed results, candidate/executed code, frozen
input dependencies, prompts and Agent history, skill promotions, source/config
provenance, execution evidence, stage timing, and failure logs. Development
replay workspaces remain available because subsequent Agent code may depend on
them. Evaluation temporary files remain isolated from the Actor.

The formal `fast` configuration does not render private grasp/SAM3/Molmo/navigation
debug images. Explicit public API images and normal observation evidence are
still recorded. Internal USD-versus-physics frame comparison dumps are removed.
Repair test logs, storage audits, model probes, and verification reports are not
part of the formal entry's output; maintenance checks must not be written into
an experiment directory. Existing experiment records are not rewritten.

Policy timeouts retain the stdout/stderr collected before interruption and save
the same public API trace as normally completed trials. Timeout summaries count
the code block that actually started, remain failed, and reset the trace before
the next episode. This does not change the policy execution budget.

# ASPIRE Lift2 Bootstrap

This package is the project bootstrap for the complete vendored ASPIRE source
at `policies/ASPIRE`. It starts Isaac, resolves the task's project Tool API,
configures the vendored Lift2 suite, and then calls ASPIRE's native
`launch -> runner -> trial` path.

The campaign controller in `scripts/run_aspire_campaign.py` owns fixed phase
order, seeds, retries, artifacts, promotion application, and recovery. The
vendored ASPIRE code remains responsible for the native trial semantics. Tasks
inside a wave publish findings and development evidence without independently
editing the shared library. The campaign-long Skill Curator uses the same
restricted workspace API adapter as the code-generation Actors. The Curator keeps one
conversation across waves and is the sole semantic owner of the cumulative
shared skill snapshot. Final reports are rendered deterministically from audited
JSON and do not consume an Agent turn.

```text
policies/ASPIRE/aspire/sim/.claude/lift2/
```

## Native Lift2 Trial

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/evaluate.py \
  --architecture aspire \
  --task-file robolab/tasks/apple_plate.py \
  --model gpt-5.5 \
  --server-url http://127.0.0.1:8110/chat/completions \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --instance-ids 7 42 105 \
  --protocol aspire_native \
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

The sole human-maintained description of those functions is the project-root
`AGENT_TOOL_API.md`. Run-local API files are generated from the selected
registry entries and are immutable task-scoped snapshots, not another API
declaration.

Generated code does not receive `env` or `APIS`, and the Lift2 low-level env
does not forward arbitrary backend attributes. Each ASPIRE trial is mapped to
the corresponding configured instance ID and recorded in `instance_map.json`.

Before Isaac starts, the bootstrap writes `preflight_report.json` after
resolving both CaP-X and ASPIRE against the same task ToolSpec registry. When
the actual ASPIRE `BoundToolPool` is created, its `agent_tool_manifest.json`
must match that report before the Agent can use any tool; the successful second
check is recorded in `tool_contract_validation.json`.

## Frozen Program Replay

`--replay-code` writes the program into `cfg.env.cfg.oracle_code` and sets
ASPIRE's existing `use_oracle_code` path. No `LaunchArgs` extension or custom
trial loop is used.

Every completed or failed native run also writes schema-v2
`benchmark_results.json`. ASPIRE results carry an explicit protocol label and
the aggregate path is `architecture -> protocol -> task`; Fix Loop,
EvoSearch-development, validation, and held-out outcomes are never flattened
into one task bucket.

## Full Protocols

Validate a task/instance manifest, complete the runbook preflight, and follow
the selected experiment under `.claude/lift2`. This vendored runbook is the
only Fix Loop and EvoSearch protocol implementation.

Formal Fix Loop and EvoSearch phases are driven by the manifest controller.
Candidate/validation scoring uses `--evaluation-mode fast --no-record-video`;
held-out evaluation uses `fast --record-video` and retains the head, left-wrist,
and right-wrist streams for humans. Independently, every Tool call writes the
same mode-invariant `agent_evidence/` protocol. Only development evidence is
published to reasoning Agents; operator videos and legacy mode-dependent
keyframes are never published. `run_frozen_program.py` routes through the same unified
evaluator and fixes the actual Isaac process to `ROBOLAB_EVAL_PYTHON` (host
default: `lyt_isaac50`, Python 3.11).

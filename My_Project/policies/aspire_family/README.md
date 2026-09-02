# ASPIRE Lift2 Bootstrap

This package is the project bootstrap for the complete vendored ASPIRE source
at `policies/ASPIRE`. It starts Isaac, resolves the task's project Tool API,
configures the vendored Lift2 suite, and then calls ASPIRE's native
`launch -> runner -> trial` path.

It does not implement Coordinator/Actor, Fix Loop, EvoSearch, skill promotion,
or transfer semantics. Those remain ASPIRE runbook responsibilities under:

```text
policies/ASPIRE/aspire/sim/.claude/lift2/
```

## Native Lift2 Trial

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python scripts/evaluate.py \
  --architecture aspire \
  --task-file robolab/tasks/apple_plate.py \
  --model gpt-5.4 \
  --server-url http://127.0.0.1:8110/chat/completions \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --instance-ids 7 42 105 \
  --protocol aspire_native \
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

Formal Fix Loop and EvoSearch commands are defined in their respective
`INSTRUCTIONS.md` files. They use `run_frozen_program.py`, which in turn routes
through the same unified evaluator and fixes the actual Isaac process to
`ROBOLAB_EVAL_PYTHON` (host default: `lyt_isaac50`, Python 3.11).

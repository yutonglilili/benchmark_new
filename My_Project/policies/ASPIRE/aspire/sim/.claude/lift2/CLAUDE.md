# RoboLab Lift2 Suite Guide

This suite runs the vendored ASPIRE architecture on project-owned RoboLab
Lift2 tasks. Read this file, `api-reference.md`, and the selected experiment's
`INSTRUCTIONS.md` and `SKILL.md` before starting services, actors, or trials.

Use `policies/ASPIRE/aspire/sim` as the ASPIRE protocol/runbook working root.
The Lift2 launcher is a My_Project module, so execute each approved launcher
command from `/home/lyt/benchmark_new/My_Project` (or set that directory as the
subprocess cwd) while keeping runbook state under the vendored suite workflow.

## Provenance

The Lift2 suite is an environment delta over these original ASPIRE protocols:

- suite-level Coordinator/Actor and single-Isaac-process constraints:
  `.claude/behavior/CLAUDE.md` and `.claude/behavior/fix-loop/INSTRUCTIONS.md`;
- Fix Loop responsibilities and evidence isolation:
  `.claude/behavior/fix-loop/INSTRUCTIONS.md`;
- Evolutionary Search generation/candidate/selection semantics:
  `.claude/libero/evosearch/INSTRUCTIONS.md`;
- zero-shot transfer, library-size scaling, and inference-time scaling:
  the corresponding `.claude/libero/<experiment>/INSTRUCTIONS.md` files.

Only the suite name, task/instance manifest, launcher command, Tool API,
artifact paths, and simulator constraints are changed here. Do not import
fixed seeds, task names, camera assumptions, or robot APIs from those suites.

## Non-Negotiable Boundary

```text
ASPIRE Coordinator/Actor runbook
  -> native aspire.sim.cap.envs.launch/runner/trial
  -> Lift2CodeEnv and RoboLabLift2LowLevel
  -> Lift2ToolPoolApi
  -> task.agent_tools / BoundToolPool / Lift2ToolSession
  -> IsaacLift2Runtime / RoboLab Lift2 environment
```

- Generated programs receive only the task-selected project functions.
- `env`, `APIS`, simulator objects, scene state, and backend control methods are
  not part of the Lift2 execution namespace.
- Franka, R1Pro, LIBERO, Robosuite, and BEHAVIOR APIs are forbidden.
- The project bootstrap may adapt reset, observation, camera, artifact, and
  tool transport behavior. It must not implement ASPIRE protocol decisions.
- Fix Loop and EvoSearch orchestration exists only in this vendored runbook.

## Manifest

The manifest is data, not a protocol state machine:

```yaml
schema_version: 1
suite: lift2
tasks:
  - task_id: example
    task_file: robolab/tasks/example.py
    instances:
      development: [7, 42]
      validation: [105]
      evaluation: [901, 902]
```

Validate it without starting Isaac:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/validate_manifest.py \
  campaigns/<manifest>.yaml
```

Instance partitions must remain disjoint. The selected runbook decides which
partition is visible in each phase. ASPIRE trial `N` maps to the `N-1` element
of the selected instance list, and the low-level adapter records the actual
mapping in `instance_map.json`.

## Preflight And Approval

Before any operational action, report the complete campaign preflight and wait
for one explicit campaign approval:

- vendored ASPIRE baseline commit and current Lift2 additive-delta status;
- host, GPU mapping, Isaac/RoboLab environment, EULA state, and service health;
- task manifest and which instance partitions each phase may read;
- model, context, candidate/replay/token/time budgets, concurrency, and expected runtime;
- fresh output root, frozen snapshot paths, and resume point;
- credentials/gated weights availability without printing secrets.

Never silently choose an experiment, model, partition, budget, or task subset.
Once that approval is received, continue through the manifest-fixed campaign
without routine approval prompts between initialization, Actors, trials,
promotion, freeze, validation, and held-out evaluation. Pause only for a real
invariant violation, missing external dependency, unrecoverable infrastructure
failure, or an explicit user stop.

Managed project services (SAM3 on 8114 and the Molmo gateway on 8122) are
started and health-checked by the native `Lift2ToolSession`/`ServiceSupervisor`
when an approved replay creates its tool session. Do not start them during
Coordinator preflight. The external ContactGraspNet service on 8115 must be
already reachable before replay. A managed endpoint that is not listening
during preflight is therefore recorded as `pending-native-start`, not treated
as a port/configuration error; the native supervisor remains responsible for
its startup and health check at trial time.

Use SHA-256 (`sha256sum`) for all campaign/provenance hashes; do not report
MD5 as the contract hash. Record the configured model name exactly (this
campaign uses `haiku`) rather than inventing a dated revision. Service health
URLs are formed from each service's `base_url` and `health_path`; for the
configured Molmo gateway this is `http://127.0.0.1:8122/v1/health`.

For every approved task and partition, run the shared Tool contract preflight
before dispatching an Actor:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  scripts/preflight_agent_architectures.py \
  --task-file <task-file> \
  --service-config <service-config> \
  --model <model> \
  --evaluation-mode <mode> \
  --instance-ids <ordered-instance-ids> \
  --output <fresh-run-root>/preflight_report.json
```

The family evaluator repeats this automatically and the Lift2 adapter checks
the actual runtime manifest before exposing functions. Preserve
`preflight_report.json`, `agent_tool_manifest.json`, and
`tool_contract_validation.json` together.

## Experiment Registry

| Experiment | Entrypoint |
| --- | --- |
| Native baseline | [run-baseline.md](run-baseline.md) |
| Coordinator/Actor Fix Loop | [fix-loop/INSTRUCTIONS.md](fix-loop/INSTRUCTIONS.md) |
| Evolutionary Search | [evosearch/INSTRUCTIONS.md](evosearch/INSTRUCTIONS.md) |
| Zero-shot transfer | [zeroshot-transfer/INSTRUCTIONS.md](zeroshot-transfer/INSTRUCTIONS.md) |
| Inference-time scaling | [inference-time-scaling/INSTRUCTIONS.md](inference-time-scaling/INSTRUCTIONS.md) |
| Library-size scaling | [library-size-scaling/INSTRUCTIONS.md](library-size-scaling/INSTRUCTIONS.md) |

Run one Isaac simulation process at a time unless the host has been explicitly
validated for isolated multi-process Isaac jobs. Every invocation needs a fresh
output path. Preserve all failures and do not overwrite prior artifacts.

Structured results use schema v2 and remain separated as
`architecture -> protocol -> task`. Never combine development, validation, or
held-out records into a flat task result.

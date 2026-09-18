---
name: lift2/fix-loop/INSTRUCTIONS
description: Canonical two-stage ASPIRE Fix Loop on project RoboLab Lift2 tasks.
upstream_protocol:
  - .claude/behavior/fix-loop/INSTRUCTIONS.md
  - .claude/libero/fix-loop/INSTRUCTIONS.md
---

# Lift2 ASPIRE Fix Loop

This is the source of truth for the Lift2 Fix Loop port. The measured system is:

```text
working skill library + fixed model/prompts/budgets/protocol
  -> development-instance Actor repair
  -> Coordinator evidence review and promotion
  -> frozen skill/config/API/prompt contract
  -> validation of frozen candidates and winner selection
  -> frozen held-out execution
```

The original ASPIRE Coordinator/Actor split, evidence-driven repair, skill
promotion, freeze barrier, and held-out isolation are unchanged. Only the suite,
robot, task/instance manifest, project Tool API, replay command, and artifact
paths differ from the upstream BEHAVIOR protocol.

## Inputs

The coordinator must receive, and must not invent:

- one validated `schema_version: 1`, `suite: lift2` manifest;
- the selected task IDs and their disjoint `development`, `validation`, and
  `evaluation` instance lists;
- model/context and fixed per-Actor token, replay, wall-time, and attempt limits;
- service config, device/GPU, evaluation mode, and a fresh campaign root;
- explicit approval after the preflight report.

The `validation` partition is reserved for EvoSearch winner selection. Fix Loop
must not inspect it unless the selected experiment explicitly includes that
separate protocol.

## Invariants

- Stage 1 can inspect only the selected task's `development` instances.
- Stage 1 builds transferable skills. Its final policy is not an evaluation
  policy and must never be copied into a held-out Actor workspace.
- Only the Coordinator reviews Actor findings and edits
  `skill-library/working/`. Actors cannot edit the shared library.
- After Stage 1, freeze the skill library, task config, project Tool API schema,
  prompts, budgets, model, and protocol. The Fix policy is frozen after
  validation/winner selection.
- The `validation` partition is evaluated by the Coordinator on immutable
  candidates. With `evolutionary_search: false`, the Fix policy is the sole
  candidate; no candidate is regenerated.
- Stage 2 uses only `evaluation` instances and executes the frozen winner. No
  Agent regeneration, debugging, skill update, or fresh policy construction
  is permitted during held-out evaluation.
- Every simulator execution uses `scripts/lift2/run_frozen_program.py`, which
  enters ASPIRE's native launch/runner/trial recorder in replay mode and the
  project `BoundToolPool`. The built-in native baseline loop is not used by
  Fix Loop Actors.
- Generated policy code can call only the task-selected project Tool API. It
  cannot access `env`, `APIS`, RoboLab/Isaac objects, backend globals, task
  success predicates, or original Franka/R1Pro APIs.
- Native replay executes the complete policy with `exec()` and injects selected
  Tool API functions as direct globals. There is no `tools` object. Every P0
  and revised policy must invoke a selected Tool API from its module execution
  path; definitions without a called entry point are invalid before replay.
  Policies return normally and never terminate the executor with `exit`,
  `quit`, `sys.exit`, `os._exit`, or `SystemExit`.
- The Controller may use the manifest's isolated persistent Isaac workers for
  independent baseline/verification jobs. Fix learning itself remains ordered:
  one long-lived task Actor advances through failed development seeds.
  Preserve every success, failure, timeout, and infrastructure error.

## Preflight

Before any operational action, report the complete campaign preflight once and
wait for one explicit campaign approval. That approval covers setup changes,
service startup performed by native trials, Actor dispatch, Isaac launches,
validation, and held-out evaluation. Do not request routine approval again
between phases:

- vendored ASPIRE baseline and Lift2 additive-delta hashes;
- manifest path, task selection, and exact partition visibility by phase;
- host/GPU, `lyt_isaac50` Python, Isaac/RoboLab imports, and service health;
- model/context and fixed Stage 1/per-instance budgets;
- expected replay count/runtime and concurrency (`1` by default);
- fresh campaign root and all working/frozen/output paths;
- project ToolSpec schema hash expected for both CaP-X and ASPIRE;
- unresolved validity or infrastructure risks.

All provenance hashes in preflight and campaign artifacts must use SHA-256
(`sha256sum`), never MD5. Record the configured model identifier (`gpt-5.4` for
this campaign) exactly as supplied; do not synthesize a dated model revision.
For service health, resolve each URL as `base_url + health_path` from the
service manifest (Molmo therefore uses `/v1/health` because its base URL is
`http://127.0.0.1:8122/v1`). Classify services by the manifest's `mode`:

- `external` services are user-owned and must be reachable before an approved
  native trial. The selected service config may designate SAM3, Molmo, and
  ContactGraspNet as remote external services.
- `managed` services are project-owned and are started, health-checked, and
  stopped by the native `Lift2ToolSession`/`ServiceSupervisor` when the
  approved trial constructs its tool session. Never infer a service mode from
  its port; use the selected service config.

Coordinator preflight must not start or stop any service. A managed endpoint
that is not listening during preflight is recorded as `pending-native-start`,
not as a preflight failure; the native supervisor owns its startup check at
trial time. An external health failure still stops the campaign before Isaac
launch.

## Campaign Layout

The campaign controller owns one canonical `tasks/<task-id>/` tree. Native ASPIRE attempt directories remain underneath the current phase and are never copied into a second `stage1/` or `stage2/` result tree.

```text
<campaign-root>/tasks/<task-id>/
  development/
  validation/
  frozen/
  evaluation/
  final-report.md
```

## Per-Instance Inner Loop

Build `policy.py` in small `# Code block N` sections. Before every replay create
a new attempt directory and run exactly one allowed instance:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py \
  --task-file <task-file> \
  --replay-code <instance-dir>/policy.py \
  --instance-ids <instance-id> \
  --output-dir <instance-dir>/attempts/attempt_<NNN> \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --protocol aspire_fix_loop \
  --evaluation-mode diagnostic \
  --headless
```

Inspect only allowed evidence from that attempt. Start with the deterministic
mode-invariant `trial-summary.json`, compact `trace.json`, and bounded keyframes.
Read operation manifests, synchronized head/left-wrist/right-wrist RGB-D, or
referenced public arrays only when compact evidence leaves a concrete question
unresolved. Operator videos remain human-facing artifacts. Diagnose the failure
before modifying the next code block. An externally interrupted Tool is sealed
as an `interrupted` failed operation; it never blocks the campaign merely
because it could not return normally.

## Stage 1: Development And Skill Acquisition

For each selected task, dispatch one isolated, long-lived Fix Actor with
`stage1-skill-acquisition-prompt.md`. The same provider conversation and
workspace perform Stage-0 scene analysis, generate the initial policy, observe
the immutable baseline on every development seed, and debug only failed seeds
in manifest order. Each failed seed receives at most
`fix_attempts_per_seed` revisions (three in the formal campaign); successful
repairs become the shared policy carried to later seeds. Seed-specific branches
and fixed scene coordinates are forbidden. The same Actor writes `findings.md`
containing:

- root causes and eliminated hypotheses;
- exact code patterns supported by named attempt evidence;
- instances affected and replay count;
- public Tool API legality;
- limits and counterexamples;
- proposed target skill file, or an explicit `no promotion` decision.

After each Actor returns, the Coordinator reviews the findings and source code.
Use `record_skill_promotion.py` to record promote/reject decisions and evidence
hashes. Promotion requires a reusable pattern, public APIs only, and positive
development evidence. Never promote held-out evidence or instance coordinates.

## Freeze Barrier

After all Stage 1 rows are terminal:

1. Stop the Stage 1 Actor context and simulator.
2. Verify every development instance has terminal artifacts and every proposed
   skill has a promotion or rejection record.
3. Run `freeze_snapshot.py` to copy the working library to the frozen directory
   and hash the library, task config, Tool API contract, prompts, budgets,
   manifest, model identity, and protocol files.
4. Make the frozen library read-only and re-verify the manifest hash.
5. Record the barrier in `controller-state.json` before validation.

Any changed frozen input requires a new campaign. Never repair the frozen
library in place.

## Validation And Winner Freeze

After the skill/config freeze, run the frozen Fix policy on the manifest's
validation IDs through the native replay entry point. If EvoSearch is enabled,
run its frozen best policy on the same IDs and compare using the fixed winner
rule. Record `winner-record.json`, then freeze the selected winner and all
contract hashes. With `evolutionary_search: false`, select the Fix policy as
the sole candidate without inventing an EvoSearch result.

## Stage 2: Held-Out Evaluation

For each evaluation instance in manifest order:

1. Execute the frozen winner on each instance in the manifest's ordered
   `evaluation` partition through the native frozen-program replay entry point,
   preserving success, failure, timeout, and infrastructure artifacts.
2. Do not create a policy, invoke an Agent, debug, update skills, or modify any
   frozen input. Keep every manifest-declared evaluation ID in the final
   denominator.

An infrastructure restart may continue the same instance only when artifacts,
remaining budget, frozen hashes, and context isolation are preserved. It does
not authorize a replacement result or removal from the denominator.

## Report And Stop Conditions

The final report records provenance, partitions, frozen hashes, promotions,
all held-out outcomes, success rate over the complete denominator, replay
counts, invalid/infrastructure failures, and confirmation of fresh policies,
fresh contexts, project-only Tool APIs, and no physical hardware use.

Stop immediately and record a deviation if a partition boundary is crossed,
frozen hash changes, a task receives a different ToolSpec schema, multiple
Isaac processes overlap, required evidence is absent, credentials enter an
artifact, a generated program reaches backend state, or protocol semantics
must change.

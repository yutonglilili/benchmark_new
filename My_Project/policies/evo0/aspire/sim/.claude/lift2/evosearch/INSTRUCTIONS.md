---
name: lift2/evosearch/INSTRUCTIONS
description: Canonical ASPIRE Fix Loop plus Evolutionary Search protocol on RoboLab Lift2.
upstream_protocol:
  - .claude/libero/evosearch/INSTRUCTIONS.md
  - .claude/libero/evosearch/subagent-prompt.md
---

# Lift2 ASPIRE Evolutionary Search

This port preserves the original ASPIRE continuation experiment:

```text
Fix Loop policy and frozen skills
  -> K diverse development candidates
  -> execute every candidate on the same development instances
  -> diagnose traces and evolve from top survivors
  -> select best evolutionary candidate
  -> compare Fix Loop and evolutionary candidates on validation instances
  -> freeze the validation winner
  -> evaluate that winner on held-out evaluation instances
```

Only Lift2 task/instance data, project Tool APIs, launcher commands, and
artifact paths differ from upstream LIBERO. EvoSearch is not CaP-X ensemble
sampling. The Python Controller owns fixed sequencing and replay; candidate
generation, hypothesis diversity, trace diagnosis, survivor choice, findings,
and promotion reasoning remain Agent work.

## Preconditions

- Complete the Lift2 suite preflight and wait for approval.
- Validate a manifest with nonempty development, validation, and evaluation
  partitions for every selected task.
- Confirm the completed Fix Loop policy, analysis, findings, and development
  evidence exist. Freezing occurs only after EvoSearch and development-only
  skill promotion finish.
- Freeze model, prompts, K, iteration/replay/token/time budgets, service config,
  evaluation mode, ToolSpec schema, output root, and stopping criteria.
- Use one Isaac process at a time by default. Services are externally owned.

## Partition Isolation

- Candidate generation and all evolutionary iterations can inspect only
  `development` instances.
- Validation instances are used once to choose between the frozen Fix Loop
  candidate and frozen best EvoSearch candidate. Validation evidence cannot
  alter either candidate or the skill library.
- Evaluation instances are used only after winner selection. The winner,
  skills, config, model, prompts, budgets, and ToolSpec schema are read-only.
- A candidate or Actor that accesses another partition invalidates the
  campaign. Infrastructure failures remain in the denominator unless the
  frozen protocol's retry rule classifies and resumes the same episode.

## Campaign Layout

```text
<campaign-root>/tasks/<task-id>/
  task-analysis.md
  source-fix-policy.py
  development/iterations/
    iter_00/
      candidate_A/code.py ... candidate_H/code.py
      candidate_*/eval/
      iter_summary.json
      trace-analysis.md
    iter_01/ ... iter_04/
  evosearch_best_code.py
  findings.md
  promotion-records/
  validation/candidates/
    candidate_fix/code.py
    candidate_evosearch/code.py
    iter_summary.json
    winner-record.json
    winner-policy.py
  evaluation/
  final-report.md
```

Every rerun uses a new campaign/task run directory. Do not delete or overwrite
prior candidate evaluations.

## Phase 1: Task Analysis And Initial Population

Dispatch one isolated, long-lived EvoSearch Actor per task using
`subagent-prompt.md`. Its provider conversation and workspace persist through
analysis, every population generation, every diagnosis/replay, final selection,
and findings. The Actor reads the task instruction, project API docs, current
wave skill snapshot, Fix Loop policy and development evidence. Before writing code it
creates `task-analysis.md` covering object/task geometry, likely failure
stages, unresolved hypotheses, and forbidden information.

Create K=8 candidates in `iter_00`:

- `candidate_A` is the Fix Loop policy verbatim and establishes the floor.
- The other seven each test a distinct, documented hypothesis.
- Candidates use only task-selected project Tool APIs.
- Each candidate is executed as a module by ASPIRE `exec()`. Selected Tool API
  functions are direct globals, not methods on a `tools` object, and a
  candidate must call an entry point that reaches at least one selected tool.
  Candidates must return normally instead of calling process-exit functions or
  raising `SystemExit`, which ASPIRE records as a sandbox failure.
- No two candidates should be cosmetic variants expected to fail at the same
  stage for the same reason.
- At least one candidate must be structurally different from the baseline.

Each `code.py` starts with a docstring recording hypothesis, parent, difference,
and predicted failure evidence if wrong.

## Phase 2: Development Evaluation And Evolution

Evaluate every candidate on exactly the same ordered development instance list:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/evaluate_candidates.py \
  --iteration-dir <iter-dir> \
  --task-file <task-file> \
  --instance-ids <development-instance-ids> \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --protocol aspire_evosearch_development \
  --evaluation-mode diagnostic
```

The helper only executes frozen programs and aggregates artifacts. The Actor
first reads `iter_summary.json`, compact trial summaries/traces, and selected
success/failure keyframes. It reads full Agent Evidence operation manifests,
synchronized three-camera observations, and arrays only for unresolved
questions; then it appends a leaderboard, eliminated hypotheses, surviving
hypotheses, and open questions to `task-analysis.md`.

For each next iteration:

1. Seed from the top three survivors across all completed iterations, not only
   the latest winner.
2. Retain successful mechanisms and change one explicit failure hypothesis.
3. Include at least one structurally novel candidate when the current family
   plateaus.
4. Produce K=8 candidates and evaluate all eight on the identical development
   instances.
5. Never fit instance IDs, fixed coordinates, mask ordering, or hidden state.

Run exactly the manifest's `max_iterations` completed iterations. Success
thresholds are reported as metrics but never suppress EvoSearch or terminate a
formal task early. A plateau does not shrink the fixed iteration budget; use
remaining iterations for structurally different approaches.

Save the highest development-success candidate as `evosearch_best_code.py`.
Ties are resolved by average reward, fewer execution errors, fewer replays/tool
calls if recorded, then stable candidate name. Record the full rule and source
hash; never hand-pick from held-out behavior.

## Promotion Review

The EvoSearch Actor writes `findings.md` with reusable development-supported
patterns and counterexamples. Only the Coordinator may promote them into a new
campaign working library, and every promote/reject decision uses
`record_skill_promotion.py`. Candidate-specific constants and validation or
evaluation evidence are not promotable.

If promotions occur, freeze a new library and experimental contract before
validation. Candidate policies are not regenerated after this barrier.

## Phase 3: Validation Winner Selection

Create exactly two validation candidates:

- `candidate_fix/code.py`: frozen Fix Loop policy;
- `candidate_evosearch/code.py`: frozen best EvoSearch policy.

Evaluate both on the same ordered validation instances with protocol
`aspire_evosearch_validation`. Do not expose validation artifacts to an Actor.
The validation execution must require exactly two candidates:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/evaluate_candidates.py \
  --iteration-dir <validation-dir> \
  --task-file <task-file> \
  --instance-ids <validation-instance-ids> \
  --service-config configs/agent_tools/services_remote_models.yaml \
  --protocol aspire_evosearch_validation \
  --expected-candidates 2 \
  --evaluation-mode diagnostic
```

Run `select_winner.py` on the completed `iter_summary.json`. Selection uses
success rate, average reward, execution errors, then stable candidate name.
The script writes `winner-record.json` and a hashed `winner-policy.py`.

No repair, candidate generation, promotion, or repeated selection is allowed
after validation begins. Missing or partial validation results stop the
campaign instead of falling back to development performance.

## Phase 4: Held-Out Evaluation

Replay the frozen winner once on the complete ordered evaluation partition with
protocol `aspire_evosearch_heldout`. The evaluation process receives no
detailed development/validation artifacts and cannot modify code or skills.
Preserve native ASPIRE trial folders, Tool traces, videos, instance mapping,
structured benchmark results, and the winner/frozen manifests.

## Completion

The final report contains every candidate/iteration hash, development
leaderboards, trace-supported evolution decisions, promotion records,
validation comparison, deterministic winner record, all held-out outcomes,
complete denominator, model/budget/tool/config hashes, and deviations.

Stop if required Fix Loop artifacts are absent, partitions overlap, a candidate
uses an unselected tool or backend API, ToolSpec hashes differ, candidate counts
or budgets change, validation/evaluation feeds back into evolution, an output
would be overwritten, or required artifacts are incomplete.

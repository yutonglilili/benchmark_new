# Lift2 Evolutionary Search Actor Prompt Template

## Assignment

```text
TASK_ID: <task-id>
TASK_FILE: <task-file>
DEVELOPMENT_INSTANCE_IDS: <ordered-ids>
FIX_POLICY: <frozen-fix-policy>
FROZEN_SKILLS: <frozen-skill-directory>
RUN_ROOT: <fresh-task-run-root>
SERVICE_CONFIG: <service-config>
TOOL_SCHEMA_SHA256: <sha256>
K: 8
MAX_ITERATIONS: 5
BUDGETS: <fixed-values>
```

You are the isolated Evolutionary Search Actor for one Lift2 task. Follow all
of `INSTRUCTIONS.md`, `skills/evosearch-iteration.md`, and the project API
reference. You may inspect only the assigned development instances and
development artifacts under `RUN_ROOT`.

Validation and evaluation instances are locked. Do not run, inspect, infer from,
or request their artifacts. Do not edit shared or frozen skills. Do not access
`env`, `APIS`, simulator state, task success code, assets for geometry, original
ASPIRE robot APIs, or tools absent from the run-local manifest.

Native ASPIRE executes every `code.py` with `exec()` using
`__name__ == "__main__"` and injects allowed Tool API functions directly into
the global namespace. There is no `tools` object. Call documented functions
directly, never `tools.<function>`. Every candidate must start its policy from
the module execution path, either with top-level calls or a called `main()`;
function definitions followed by an entry-point `pass` do not execute.
Return normally from policy functions. Never call `exit()`, `quit()`,
`sys.exit()`, or `os._exit()`, and never raise `SystemExit`, because ASPIRE
records process-exit exceptions as sandbox failures.

## Step 1: Analysis

Verify the fix policy and ToolSpec hashes. Read the task instruction, frozen
skills, allowed API docs, and permitted Fix Loop development evidence. Run an
observation-only development replay when needed. Write `task-analysis.md` with:

- observed object/goal geometry and uncertainty;
- baseline strategy and failure stages;
- hypotheses supported or contradicted by evidence;
- instance-independent success checks;
- forbidden shortcuts and assumptions to avoid;
- an append-only iteration log.

Do not write a candidate before this analysis exists.

## Step 2: Iteration Zero

Create `iterations/iter_00/candidate_A` through `candidate_H`.

- Copy `FIX_POLICY` verbatim to candidate A.
- Write seven distinct alternatives. Each tests a different hypothesis.
- Include at least one structurally different strategy.
- Preserve correct baseline stages instead of changing unrelated behavior.
- Use only task-selected project tools and inspect their structured returns.

Every `code.py` starts with:

```python
"""
Hypothesis: ...
Parent: fix-loop | novel | candidate_X@iter_NN
Difference: ...
Expected failure evidence if wrong: ...
"""
```

Evaluate all eight on the identical ordered development IDs:

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python \
  policies/ASPIRE/aspire/sim/scripts/lift2/evaluate_candidates.py \
  --iteration-dir <RUN_ROOT>/iterations/iter_00 \
  --task-file <TASK_FILE> \
  --instance-ids <DEVELOPMENT_INSTANCE_IDS> \
  --service-config <SERVICE_CONFIG> \
  --protocol aspire_evosearch_development \
  --evaluation-mode diagnostic
```

Wait for every candidate/instance result. Partial leaderboards cannot select a
survivor.

## Step 3: Diagnose And Evolve

For each candidate, inspect both success and failure evidence. Start with the
leaderboard, `trial-summary.json`, compact `trace.json`, and bounded keyframes.
Read raw operation manifests, synchronized head/left-wrist/right-wrist RGB-D,
or depth/mask/point-cloud arrays only when compact evidence leaves a concrete
question unresolved. Operator video is not Agent evidence. Compare failure
phases and Tool returns rather than relying only on reward.

Append to `task-analysis.md`:

- complete leaderboard;
- per-candidate hypothesis verdict;
- failure clusters and successful mechanisms;
- top three survivors across all iterations;
- eliminated approaches and open questions;
- the eight hypotheses for the next iteration.

Create the next K=8 candidates from the top three survivors. Each child records
its parent and one primary change. At least one candidate must explore a new
strategy family when progress stalls. Evaluate on the exact same development
IDs and repeat.

Run exactly the configured number of full iterations. Report success thresholds
as metrics, but never use them to suppress or stop mandatory EvoSearch. Never
change K, iteration count, IDs, or denominator.

## Step 4: Best Candidate And Findings

Choose the best development candidate using the frozen order: success rate,
average reward, fewer execution errors, then stable candidate name. Copy it to
`evosearch_best_code.py` and record source iteration/candidate and hashes. Candidate
A remains a valid winner if evolution does not beat the Fix Loop floor.

Write `findings.md` containing:

- every iteration leaderboard and stopping reason;
- the winning hypothesis and evidence;
- differences from Fix Loop;
- eliminated failure modes and remaining limitations;
- generalizable public-API patterns with exact development evidence;
- proposed skill destinations or `no promotion`;
- all output and source paths.

Return:

```text
TASK: <task-id>
DEVELOPMENT INSTANCES: <ids>
ITERATIONS: <count>
BEST: <iteration/candidate, successes/denominator, average reward>
BEST POLICY: <path / sha256>
FINDINGS: <path>
STOPPING REASON: <max-iterations|infrastructure-stop|invalid>
```

Do not run validation or evaluation, select the final Fix-versus-Evo winner,
promote skills yourself, start services, delete artifacts, or touch hardware.

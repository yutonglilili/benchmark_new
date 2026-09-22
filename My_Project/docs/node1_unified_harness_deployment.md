# Node1 unified Harness deployment — 2026-09-21

**Historical placement, stopped and archived at user request.** The active
deployment is documented in [harness_clean_layout.md](harness_clean_layout.md).

## Scope and current placement

Both architectures now execute model work through pinned official
`@deepseek-ai/dsh@0.1.5-rc.2`, using the shared Python adapter and JavaScript
runtime. CAP-X retains its completion contract, nine candidate temperatures,
synthesis, feedback and trial loop. ASPIRE retains its workspace tools, role
sessions, Fix/EvoSearch, eight candidates and native budgets. Sharing the runtime
does not add ASPIRE's tool permissions or hidden cross-candidate memory to CAP-X.

| Component | Location |
|---|---|
| Controller access | SSH from node4 to node1 |
| CAP-X simulation | node1 GPU1, 8 workers, seeds 9–16 |
| CAP-X model endpoints | node1 GPU2:8102 / GPU5:8103, node3 GPU3:8000 / GPU7:8002 |
| ASPIRE simulation | node1 GPU0, 8 native queue workers / simulation slots |
| ASPIRE model endpoint | node1 GPU6:8104 |
| Molmo2-8B | node4 GPU6, gateway 8122 / inference 8123 |
| SAM3 | node4 GPU0:8114 |
| Contact-GraspNet | node4 GPU0:8115 |

ASPIRE does not keep eight Isaac processes busy during global-agent generation.
Its candidate/held-out replay phases consume simulation concurrency. Eight
queue workers are **not evidence of eight simultaneous simulation executions**.

Tasks: banana-to-plate, bowl-to-basket, navigation-to-microwave. ASPIRE uses
development seed1, validation seed5 and evaluation seeds9–16. Native experiment
settings remain Fix attempts3, candidates8, iterations3, smoke=false; seed
timeout300s, role deadlines and budgets unchanged. CAP-X retains1500s/attempt,
three attempts, medium thinking,20480 output cap and200s query timeout.

## Evidence and controls

Node1 project `/home/lyt/benchmark_new/My_Project`, branch
`feat/code-development`, same base HEAD561dc2b2 as node4, with synchronized
uncommitted project changes. Original node1 `code-development` branch and its
four unrelated untracked deployment scripts are retained. No commits or resets
were performed.

- CAP-X: `outputs/harness_node1/capx_w8_run01/launch.json`, `controller.log`,
  `harness-requests/*/{response.json,response.events.jsonl,harness/sessions/}`.
- ASPIRE: `outputs/harness_node1/aspire_w8_run01/launch.json`,
  `campaign/preflight-report.json`, task `agent-invocations/` and role histories.
- Inspect from node4: `python scripts/monitor_node1_harness.py`. This read-only
  command saves timestamped local evidence under `outputs/harness_node1/monitor`.
- Perception tunnel control socket on node4:
  `/home/lyt/.ssh/harness-node1-perception.sock`; remote loopback ports18114,
  18115,18122 forward to node4. No externally exposed service listener added.
- Remote real perception probe:
  `outputs/harness_node1/perception_probe_corrected.json` on node1.

Two owned, idle Qwen services on node1 GPU0/1 were stopped after identity and
request-queue checks, leaving four node1 and four node3 Qwen deployments.
Original command/environment snapshots are private under node1
`pre_unified_harness_20260921_5pZqQa/released-models/`. Other users' processes
were not signalled. Node4's obsolete non-Harness CAP-X experiment was stopped;
its artifacts remain historical evidence, not a Harness result.

## Validation and limitations

-152 local regression tests passed; real pinned-runtime CAP-X prompt/image/
 temperature/output-cap contract also tested on node1.
- Explicit test proves all nine candidates **and synthesis** use Harness; a
 direct HTTP bypass fails the test. Context/identity isolation and native
 protocol-budget preservation are tested.
- Real node1 Qwen workspace/image/read-write/durable-resume probe passed.
- Single-worker CAP-X completed generation/execution/feedback/regeneration;
 two-worker CAP-X completed concurrent generation and entered execution.
- ASPIRE initial policy and task-analysis artifacts generated and validated;
 its native scene replay and policy execution were exercised in small stages.
- Small stages were intentionally interrupted for transitions; do not count
 them as completed scored trials. Full three-task or eight-simulation-slot
 ASPIRE capacity acceptance is **not yet established**.
- A152846Z snapshot showed eight live CAP-X Isaac workers and eight ASPIRE
 queue workers,81 CAP-X and6 ASPIRE completed API calls, no recorded API errors.
 CAP-X GPU1 total memory was66977MiB. This is an early observation, not a
 long-duration stability or success-rate claim.

## Diagnostic incident (excluded from acceptance)

A separate hand-written GraspNet probe incorrectly sent saved H×W×1 depth
instead of H×W, causing a large host-memory allocation and a120s timeout.
This was a probe error, not a Harness model output or an architecture change.
Affected small stages were stopped and retained as interrupted diagnostics.
Only the owned GraspNet service was restarted with identical argv/environment;
old PID2016795, new PID3281775. Recovery evidence is on node4 under
`outputs/harness_node1/grasp_probe_recovery/` (private environment snapshot).
The corrected probe validates/squeezes only its input; production perception
implementation was not modified. Real remote SAM3/Molmo/GraspNet then returned
normally in0.39/0.49/1.60s; GraspNet returned six candidates.

The CAP-X pilot launcher also had a cancellation issue: queued trials could
start while its thread pool drained on SIGTERM. A stop flag now prevents new
trial dispatch after cancellation. This affects shutdown only, not evaluation
logic, task selection or model behavior during normal runs.

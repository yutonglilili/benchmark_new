# Harness dynamic model-pool pressure test

Initial run: `outputs/harness_pool_pressure/pool4_run01` on node4.
Stopped on user request to restore model reasoning on 2026-09-22 (Asia/Shanghai).
Its results describe the old 2048-token thinking cap and top_p=0.8, **not**
official-medium-equivalent reasoning. Original records are retained unchanged.
Replacement run directory: `outputs/harness_pool_pressure/pool4_medium16k_run01`;
check its launch records before assuming it has started.
This replaces the fixed-task model routing in `harness_clean_layout.md`.

| Architecture | Evaluation placement | Independent model pool |
|---|---|---|
| ASPIRE | GPU2 banana, GPU3 bowl, GPU4 navigation, GPU5 air fryer; 8 simulation slots each | node1 GPU6:8104, node3 GPU6:8001, node1 GPU7:8105, node3 GPU5:8003 |
| CAP-X | GPU6 banana, GPU7 bowl; 8 trial workers each, seeds 9–16 | node1 GPU2:8102, node3 GPU3:8000, node1 GPU5:8103, node3 GPU7:8002 |

Molmo remains on node4 GPU0; SAM3 and GraspNet remain on GPU1.
No extra task types are queued behind these selected tasks. Native architecture
phase dependencies still apply: ASPIRE's 32 simulation slots are not a claim
that 32 simulations or 32 agent requests are active throughout development.

## Routing ownership and evidence

The official `@deepseek-ai/dsh@0.1.5-rc.2` runtime still executes agents, tools,
sessions and compaction. `harness_transport.mjs` is our integration hook, not an
official built-in pool feature. Before each model HTTP call it obtains a lease
from `harness_model_pool.py`, then sends the request directly to that backend.
The coordinator neither stores conversations nor implements an agent loop.
Each agent retains its own session/workspace; only the backend URL/model alias
changes. Requests are not bound to a task-specific backend.

Each backend allows 32 in-flight requests, matching deployed `max-num-seqs=32`.
Each four-backend architecture pool therefore admits up to 128 requests. This
is a configured limit, not demonstrated capacity for 128 long-context requests
within 200 seconds. Waiting inside vLLM is distinct from coordinator admission.

- `pools.json`, `plan.json`, `coordinator.json`: configuration and owned PID.
- `routing.events.jsonl`: per-request acquisition/release evidence.
- `experiments/*/launch.json`: exact controller command and environment.
- `response.events.jsonl`: backend routes and actual model call outcomes.
- `response.json`: agent/completion outcomes, distinct from task success.
- `monitor/*.json`: timestamped process, GPU, API and pool snapshots.

Read-only repeated monitoring:

```sh
python scripts/monitor_harness_clean_layout.py \
  --root outputs/harness_pool_pressure/pool4_run01 \
  --pool-url http://127.0.0.1:18880 --interval 45
```

The monitor stops when all recorded controllers exit; it does not automatically
modify policies or restart evaluation jobs. ASPIRE history copies are excluded
from invocation counts. Generation errors in task policies must remain in the
evaluation and be handled by the framework's native feedback loop, not manually
patched to improve the score.

## Validation and next comparison

Pool routing and Harness integration regression: 23 tests passed before this
run. Synthetic official-runtime tests verify backend switching with resumed
tool history; they do not replace real model concurrency measurements.
Real pool4 evaluation remains in progress, not a completed success-rate report.

## Medium restoration (2026-09-22)

All eight owned services are being restarted with thinking budget 16384 and
sampling defaults temperature=1.0, top_p=0.95, top_k=20, min_p=0,
presence_penalty=0, repetition_penalty=1. These match the published medium
budget and model-card thinking sampling recommendation, but do not establish
numerical equivalence to the hosted API. CAP-X's native per-candidate and
synthesis temperatures still override the service temperature, as required
to preserve the evaluated framework. Thinking and preserve_thinking remain on.

Context stays 131072; max-num-seqs stays32; model allocation stays0.90. The
existing 20480 total-output budget, 200-second request timeout and architecture
budgets are unchanged. A long reasoning response can therefore leave less room
for code or exceed the deadline; monitor and report that rather than silently
lowering reasoning again. No claim is made that Harness eliminates inference
cost by managing context.

Exact old/new commands and private rollback environments are recorded on both
model nodes under `/home/lyt/.local/share/qwen-medium-restore-20260922/`.
Only validated, owned Qwen process trees are restarted by
`scripts/restore_qwen_medium.py`; other GPU occupants are not selected.

The launcher accepts `--models-per-pool 2` for a later isolated comparison with
the same task and worker layout. Use a fresh output directory and release the
old evaluation groups/coordinator first; do not shrink a live session's pool or
mix samples from different configurations. Unused Qwen services need not be
terminated. Do not change native framework budgets, algorithms or other users'
processes for this test.

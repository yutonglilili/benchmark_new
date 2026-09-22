# DeepSeek Harness integration (opt-in, staged validation)

## Preservation boundary

Before implementation: HEAD `561dc2b2d1466d77cc653d307564027af320561e` plus
`/home/lyt/benchmark_new/pre_harness_snapshot_20260921_7IdK4t/`.
That snapshot preserves 15 modified tracked files and 35 untracked project files.
It is not a backup of ignored datasets/results or remote servers.

The `deepseek_harness` provider now supports both ASPIRE's workspace-agent
contract and CAP-X's completion contract. Native Fix/EvoSearch, persistent role grouping, candidate counts,
phase budgets, evaluators, score computation, seed split rules and retry
decisions remain in the existing controller. Existing default provider selection
is unchanged. CAP-X's client has an explicit opt-in Harness branch; its
candidate generation/selection and evaluation implementations are unchanged.

CAP-X now runs actual official Agent create/followup/whenIdle/session-flush
through the same runtime as ASPIRE. Each independent completion has a distinct
durable session. Its original system prompt, text/image order, temperature and
output cap are preserved. It remains tool-free because granting workspace or
simulation tools to its candidate generation would change the architecture.
Unsupported message shapes fail closed rather than flattening history. CAP-X
still owns feedback/history construction; no hidden memory is added between
its nine candidates. Shared infrastructure does not imply identical algorithms
or identical role permissions.

The earlier `capx_stage3_run01` is a **native, non-Harness** historical run and
must never be used as evidence of CAP-X Harness integration. New node1 runs
are under `outputs/harness_node1/`, with `CAPX_AGENT_PROVIDER=deepseek_harness`
and per-call official session/event/response records under `harness-requests/`.

## Node1 migration stage (2026-09-21)

- Pre-change node4 snapshot: `pre_unified_harness_20260921_vYdfJY`.
- Node1 snapshot: `pre_unified_harness_20260921_5pZqQa`, including original
  deployment scripts and backups of overwritten project files.
- Same base commit on both nodes; node1's original `code-development` branch
  retained, new `feat/code-development` branch created; dirty project changes
  copied without deleting node1's unrelated files.
- Only node1 API PIDs 4045945/4047978 (GPU0:8100, GPU1:8101) gracefully stopped
  after owner/command/GPU/idle checks. Private restart snapshots retained.
- Node1 loopback 18114/18115/18122 forward to node4 SAM3/GraspNet/Molmo.
  SSH control socket on node4: `/home/lyt/.ssh/harness-node1-perception.sock`.
- `run_node1_harness_stage.py` records isolated deployment manifests and starts
  native controllers, with GPU0 ASPIRE and GPU1 CAP-X, stages 1/2/8 workers.
- Initial suite: 123 tests passed locally; actual pinned-runtime CAP-X contract
  test passed again on node1. Real Qwen workspace/image/durable-resume probe
  passed on node1. These are not yet 8-worker capacity acceptance.

## Runtime

- Isolated installation: `/home/lyt/.local/share/qwen-harness-20260921`.
- Pinned official npm `@deepseek-ai/dsh@0.1.5-rc.2`; npm package-lock retained.
- Python SDK package was not found on PyPI during this setup. We use the pinned
  runtime's native Agent create/resume, tool registry, session log, compaction,
  and model-adapter services through a small launcher plugin. No agent loop or
  summarizer is reimplemented in Python.
- `sdk-minimal` composition: disable SDK server, both shells and shell execution
  infrastructure; mount only the original workspace tools plus exact archived
  tool-result retrieval. Refuse unexpected builtin tools at startup.
- Runtime does not need a GPU. It runs by the project files on node4 and sends
  model requests to node3 or node1. node1 port8102 has been migrated and passed
  real tools/images/resume and two-concurrent-session probes; its other four
  original endpoints have not been migrated (see below).

## Context and authority

- 131072 context, thinking `medium`, 20480 per-response cap; original per-role
  budget stays authoritative. Native output/length termination is a failure,
  never a successful truncated artifact.
- Native summary trigger 0.68 of the declared window; retain 16000 recent tokens;
  summary cap 8192. This uses Harness's approximate meter, not an exact tokenizer
  guarantee. Native overflow recovery remains available and auditable.
- The auxiliary summary instruction adds a 900-word target, preserving the
  original eight headings, current state, constraints and exact source paths;
  full code and raw traces are read again through existing tools. Real initial
  testing found the default template could exhaust 8192 output tokens; the
  native compactor correctly rejected that incomplete checkpoint.
- The pi-ai client also estimates context independently and can silently shrink
  a requested 20480 output cap to 1 despite a valid ~101K-token Qwen input.
  A request-scoped fetch shim preserves the explicit native Agent/compactor cap
  on the wire. It changes no messages or response parsing; vLLM remains the
  authority on actual context fit. Every corrected cap is logged. No fabricated
  context size or lowered benchmark output budget is used.
- Summaries are lossy. Original session events remain in JSONL. No hidden
  cross-task memory or unrestricted history-search plugin is mounted.
- Text tool results over 16000 characters are archived verbatim in a private
  per-actor store; `read_tool_output(id, offset, limit)` retrieves exact ranges.
  The original file and native workspace tool implementation are unchanged.
  Native tool limits (including any pre-existing truncation) still apply.
- Existing read/write path checks remain in the Python controller. No shell,
  browser, arbitrary network tool, subagent or autonomous workflow plugin is
  exposed. This is an application tool boundary, not a claim that Harness itself
  is an OS security sandbox.
- Every actor has a separate Harness home, bound to workspace/session/model/URL;
  a filesystem lock rejects simultaneous ownership. Missing history cannot
  silently become a fresh session. Different invocations restore the same log.
- Every model call, including summaries, has a 200-second deadline. Cancellation
  stops the active turn and preserves the session for the native continuation
  policy. Adapter-owned automatic HTTP retries are disabled. Whole Agent turn
  deadlines remain separate and are unchanged.
- A missing/zero usage report cannot be accepted as a successful zero-cost
  completion. Separately unavailable thinking-token counts are labelled as such;
  their absence is not evidence that thinking was disabled.

## Activation

Set `ASPIRE_AGENT_PROVIDER=deepseek_harness`, `ASPIRE_DSH_BIN` to the isolated
`node_modules/.bin/dsh`, and the existing `ASPIRE_OPENAI_BASE_URL` /
`ASPIRE_OPENAI_API_KEY`. Existing model/role budgets stay in the manifest.
Do not reuse an old Responses/Codex output directory as a Harness session.

Stage utilities:

- `scripts/probe_deepseek_harness.py`: real two-process, two-turn Qwen file and
  memory test, no simulator.
- `tests/test_harness_runtime_integration.py`: real pinned runtime with scripted
  SSE responses; covers tools, exact roster, reasoning replay, durable resume,
  images, denied traversal, output truncation, deadlines, native compaction.
  Opt in via `ASPIRE_DSH_BIN`.
- `scripts/prepare_harness_stage.py`: creates a separate three-task manifest,
  verifies protocol/experiment equality with the medium/128K baseline, reduces
  only task/seed/resource scope and isolates the queue.
- `scripts/run_harness_stage.py`: admits one simulation slot with free-memory
  checks; launches only an owned campaign and records its PID/log/exit status.

## Node1 incompatibility and isolated pilot migration

Before migration the five user services at ports 8100..8104 ran
`scripts/qwen_openai_server.py` with Transformers, not the node3 vLLM serving
stack. Source inspection found: messages accept only string content, request
schema has no tools/stream/reasoning fields, output is capped to 4096 tokens,
no structured tool parser or usage accounting, and finish_reason is always
`stop`. A real `stream=true` request to 8100 returned application/json with
thinking text mixed into content. Listing the model or declaring 128K in
`/health` does not establish Agent protocol or 128K capacity support.

Do not count these five endpoints as equivalent capacity yet, and do not hide
this with a fake SSE wrapper: it would not restore missing tool/image support.
Only the user's GPU2/port8102 process (old PID3967297) was stopped after ownership,
command, process-start identity, GPU exclusivity and idle-connection checks.
Backups, original environment, launch records and rollback helper are under
`/home/lyt/.local/share/qwen-harness-node1-20260921/` on node1 (private permissions).
At that initial pilot checkpoint the other four original model PIDs remained.
Subsequent authorized migrations are recorded separately below; other users'
processes are never selected for termination.
node3's four original services are left running unchanged.

The original node1 environment could import vLLM but had incompatible/missing
dependencies. A separate `runtime` venv inherits its unchanged base packages;
matching distributions from the working node3 environment were copied into the
venv, not installed over the original environment. The instance-local launcher
selects the existing conda C++ runtime rather than changing system libraries.
`export_installed_distributions.py` copies only selected RECORD-listed package
files; it is a same-Python/OS/architecture deployment utility, not an Agent tool.

Pilot service: vLLM0.29.0, GPU2 TP1, port8102, original served name
`Qwen3.8-27B-FP8`, 128K, max sequences32, batch8192, memory utilization0.90,
prefix cache, image16/video0, medium thinking with the same2048 native thinking
budget and20480 response cap as node3, temperature1/top_p0.8/top_k20, no MTP.
vLLM reported 28.9GiB model load, 40.07GiB KV, 630501 KV tokens and an estimated
4.81 concurrent full-128K sequences. That estimate is not a32-worker experiment.

## Current acceptance

Real node3 and node1 two-turn tool/session probes passed; node1 also passed real
image and two-concurrent-session probes. 118 adapter/controller/tool tests
passed before the three-task run; additional regression cases were added during
validation. These are not 32-worker capacity acceptance,
not completed three-task results, and not a numerical quality guarantee.
Live stage results are under `outputs/harness_integration/`.

## Uniform deployment and isolated simultaneous evaluation (September 21)

The user subsequently authorized approximately72GiB per Qwen and simultaneous
CAP-X/ASPIRE testing with isolation. The initial conservative64/65% allocations
on node1 GPU0/1 are superseded by90%. GPU5/6 legacy services and GPU7's80%
service are also targeted for sequential90% migration. `migrate_node1_legacy_endpoint.py`
requires exact PID/start identity, user ownership, GPU/port match, no active
TCP clients, and sufficient peer headroom; it backs up each process before
SIGTERM, never force-kills, verifies peer GPU membership, and starts the same
vLLM0.29/128K/thinking2048/response20480 configuration. Per-slot evidence is in
node1's private `uniform90-<port>` directories. This is a deployment plan until
each service has completed startup and its probe; do not infer completion from
this document. node3 already uses90% and is not restarted during ASPIRE calls.

`scripts/run_capx_isolated_stage.py` launches the existing native CAP-X pilot:
node4 GPU2, one worker, banana/bowl/navigation, held-out seed9, node1 GPU2:8102.
ASPIRE remains node4 GPU1 -> node3 GPU6:8001, with a separate queue and output.
CAP-X uses its original model client and candidate/code-generation loop, not
a substituted Harness agent loop. The new launcher changes placement and stage
scope only; its record includes all explicit inference settings. Results are
under `outputs/harness_integration/capx_stage3_run01`, separate from ASPIRE's
`stage3_run01`. Existing perception services are not modified.

At21:35 all ten model endpoints were serving, with90% memory allocation on all
ten. The inventory evidence is `outputs/harness_integration/inventory_20260921T133542Z`.
node1's fresh engines occupied about70.1GiB each at idle; its active GPU2 engine
occupied71.9GiB. node3's engines occupied72.4–73.1GiB. Actual process residency
is not identical to a configured memory budget and changes during warmup/work.
All previously observed other-user GPU PIDs remained present.

One GPU0 two-turn probe (`probe_09_node1_gpu0_uniform90`) failed: after writing
the correct file, the model repeated the successful write until the64-tool-round
guard stopped it. A fresh-session repeat (`probe_12_node1_gpu0_uniform90_repeat`)
passed without configuration changes. Both records are retained; the passing
repeat does not establish that the repetition issue is solved. GPU1/5/6 probes
passed, and GPU7's post-migration probe was still running at this checkpoint.

### Subsequent monitoring findings

GPU7's post-migration probe14 passed. The original repeated-write input was
tested again on GPU0/GPU1: standalone probes15/16 passed, but the following
eight-session baseline batch (`repetition_audit_01`) had one repeated-write
failure and seven passes. Thus the repetition problem was reproduced, not
resolved by the earlier successful retry. Tools returned matching call IDs and
successful results in the actual wire trace; installed vLLM maps the `reasoning`
field to the template's `reasoning_content`, so that field-name difference alone
is not evidence of lost reasoning.

An opt-in, probe-only `DSH_QWEN_REPETITION_PENALTY=1.05` trial passed8/8 short
sessions and a~100K-input exact-marker/durable-resume probe18. An additional
20-session batch is in progress. No deployment or running benchmark sampling
default was changed by this experiment, and these samples cannot establish
zero recurrence or general code-generation quality. Optional diagnostic request
tracing records only synthetic request bodies locally, never HTTP credentials.

The additional20-session penalty1.05 batch subsequently passed20/20 (28/28
combined short probes). Long-code probes19/20 compared baseline and1.05 using
the same22683-byte Fix policy: both completed, parsed as Python, and reproduced
the file byte-for-byte. This supports retaining1.05 as a candidate for a later
actual-evaluation run; it is not applied mid-run to the current campaigns.

ASPIRE reached Evo generation. Its first population-generation invocation hit
the200s single-request deadline while generating long code; existing controller
recovery retained files and continued in the same session. It did not exhaust
the1800s role deadline. The audit now includes nested development/Evo invocation
directories, and cancelled request records no longer remain labelled running.
These fixes affect monitoring accuracy only. CAP-X's first1500s attempt timed
out, archived recordings, and began its second native attempt. Neither event
constitutes32-worker capacity acceptance.

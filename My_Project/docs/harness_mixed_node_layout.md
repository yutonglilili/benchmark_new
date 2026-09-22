# Active mixed-node Harness evaluation (2026-09-22)

## Citation-prompt retest

User approved stronger evidence-citation prompt constraints after ASPIRE run02
GPU0/GPU4 findings failed provenance validation even after the existing repair
turn. Those stopped runs and their generated reports remain unchanged.
Fresh ASPIRE runs are under node1
`outputs/harness_mixed_node_20260922/citation_prompt_run01`, GPU0 banana and
GPU4 air fryer, each with8 configured simulation slots and coordinator18881.
The same full native manifests/budgets are used; this is a separate retest, not
an additional repair credited to run02. Other running groups were not restarted.

Only Fix/EvoSearch findings-generation and findings-repair prompts now require
complete, verified file paths on every citation, prohibit abbreviated or
placeholder citations, and instruct the model to audit the entire report.
The provenance validator, repair counts, tools, policies, and model parameters
are unchanged. Local controller regression suite:99 passed. Runtime improvement
remains to be measured when the new runs reach findings generation.

## Current timeout exception

User approved a longer deadline specifically for CAP-X synthesis. CAP-X now
runs under `outputs/harness_mixed_node_20260922/capx_synthesis400_run01` on
node4, with a separate loopback coordinator18882 using the same four CAP-X
backends. Its run02 groups were stopped with preserved transition records.
ASPIRE continues the existing run02 on node1 through coordinator18881;
neither its run nor its200-second request deadline was changed.

CAP-X candidate queries stay200 seconds. Only explicitly tagged synthesis
queries get400 seconds (outer invocation, inner request and stream-idle
deadline). The coordinator allows the corresponding lease to last415 seconds,
preventing premature reuse of an in-flight synthesis slot. All other settings,
including9 candidates, synthesis temperature0.2, thinking16384, context128K,
output20480 and trial1500 seconds/3 attempts, remain unchanged. The trial
deadline still bounds the whole attempt;400 seconds is not an additional
extension of that trial deadline. No automatic query retry was introduced.

User-authorized placement superseding node4-only evaluation:

| Node / GPU | Work |
|---|---|
| node4 GPU0 | Molmo; unchanged |
| node4 GPU3 | SAM3:8114 and GraspNet:8115; moved from GPU1 |
| node4 GPU6/7 | CAP-X banana/bowl; 8 workers/card |
| node1 GPU0/1/3/4 | ASPIRE banana/bowl/navigation/air fryer; 8 simulation slots/card |
| node1 GPU2/5/6/7 | Four Qwen services; unchanged |
| node3 GPU3/6/7/5 | Four Qwen services; unchanged |

Node1 GPUs3/4 retain other users' allocations of about10/11GiB. They passed
the existing free-memory check at launch; they are not exclusively reserved.
No other user processes were stopped. No algorithm, native task budget or
worker count was changed. Model configuration remains medium/16384 thinking,
128K context, official thinking sampling defaults; native CAP-X temperatures
remain intact.

Active ASPIRE results: `outputs/harness_mixed_node_20260922/run02` on node1.
Active CAP-X results: `outputs/harness_mixed_node_20260922/capx_synthesis400_run01`
on node4. Node4's run02 CAP-X groups are stopped historical results; its
coordinator18881 remains active for ASPIRE. CAP-X uses coordinator18882.
`run01` records an aborted preflight while the shared Molmo service was busy
with the migration probe, not an evaluation result. No worker launched there.
Earlier results and stop records remain under `outputs/harness_pool_pressure/`.

The shared coordinator listens on node4 loopback18881. An owned SSH connection
forwards node1 loopback18881 back to it, and node1 ports18114/18115/18122 to
node4's8114/8115/8122. Its control socket is
`/home/lyt/.ssh/harness-node1-mixed-20260922.sock` on node4. It does not expose
these services on public interfaces. Actual Qwen calls go directly from each
Harness process to the backend selected by the architecture-specific pool.
The ASPIRE and CAP-X pools are unchanged from `harness_pool_pressure.md`.

Evidence:

- node4 `outputs/harness_mixed_node_20260922/perception/*/launch.json`: migration
  changed CUDA placement only; exact previous process identity and environment
  preserved privately beside the logs.
- node1 `outputs/harness_mixed_node_20260922/perception-probe.json`: real remote
  inference succeeded for all three services, including34 grasp candidates.
- each active result root's `experiments/*/launch.json`: owned PID, physical GPU,
  request pool and unmodified evaluation budgets.
- each active result root's `monitor/`:45-second read-only snapshots. Configured
  ASPIRE slots are not claims of continuously active simulations.

Launch tooling supports `launch_harness_pool_stress.py --layout mixed`; its
prerequisite is the healthy SSH forwarding connection. Never rerun a launcher
over a live output directory, copy remote launch records into a local live
monitor's experiment folder, or recycle stale PIDs for stopping processes.

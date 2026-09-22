# Active clean Harness layout

> Superseded for evaluation routing by `harness_pool_pressure.md`. The perception
> placement and recovery archives below remain valid; the fixed-route experiment
> controllers below have been stopped. Do not treat these old experiments as live.

This supersedes the node1 evaluation placement and all earlier Harness stages.
User requested stopping the old tests, clearing their records, moving Molmo
to node4 GPU0 and SAM3/GraspNet to GPU1, then starting directly at8 workers/card.

| node4 GPU | Workload | Model route |
|---|---|---|
|0|Molmo2-8B, port8123 / gateway8122|local perception|
|1|SAM3:8114, Contact-GraspNet:8115|local perception|
|2|ASPIRE,8 native simulation slots|node1 GPU6:8104|
|3|ASPIRE,8 native simulation slots|node1 GPU7:8105|
|4|ASPIRE,8 native simulation slots|node3 GPU6:8001|
|5|ASPIRE,8 native simulation slots|node3 GPU5:8003|
|6|CAP-X,8 Isaac workers|shared four-model CAP-X pool|
|7|CAP-X,8 Isaac workers|shared four-model CAP-X pool|

The CAP-X pool is node1 GPU2:8102/GPU5:8103 and node3 GPU3:8000/GPU7:8002.
All eight Qwen endpoints advertise the expected model and131072-token context.
Both architectures use actual official Harness Agent/session execution. No
framework protocol, candidate count, tool implementation or evaluation budget
was changed for this layout. ASPIRE's generation phases do not continuously
occupy all simulation slots;32 configured queue workers must not be described
as32 simultaneous active simulations before observing the replay phase.

Every group runs the same three-task subset (banana, bowl, navigation).
CAP-X uses evaluation seeds9–16; ASPIRE uses development1, validation5 and
evaluation9–16. Groups are isolated capacity replicas: do not aggregate their
results as independent distinct tasks or claim a completed success rate early.

## Records and control

- Current root: `outputs/harness_clean_layout_20260921/`.
- `layout.json`: placement and eight endpoints.
- `perception/*/launch.json`: exact service migration, unchanged argv/model
  settings; only physical GPU environment changed.
- `experiments/{aspire_gpu2,...,capx_gpu7}/launch.json`: controller PID,
  environment, queue/workspace and command.
- `python scripts/monitor_harness_clean_layout.py`: read-only current status
  and timestamped evidence under `monitor/`.
- New stages launch using `scripts/launch_clean_harness_layout.py`; refuses to
  overwrite an existing experiment directory. Do not rerun over live output.

Old tests on both nodes were stopped before the new launch. Records and their
identified SQLite queues were moved, not permanently deleted:

- node4: `outputs/archived_harness_20260921T153530Z/`.
- node1: `outputs/archived_harness_20260921T153531Z/`.

Each archive has `archive-manifest.json` with original paths for recovery.
Old node1 perception SSH forwards were closed. Node1 is now model-serving only
for this evaluation; other users' processes and historical non-Harness results
were not changed. The prior152-test regression result remains historical
validation evidence, not a result of this newly started load test.

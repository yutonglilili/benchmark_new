# CaP-X / ASPIRE Source Provenance

Recorded: 2026-09-01 (Asia/Shanghai)

The external repositories are read-only calibration sources. Formal benchmark
execution always imports and runs the vendored sources under `My_Project/policies`.

| Architecture | Calibration source | Formal benchmark source |
| --- | --- | --- |
| CaP-X | `/home/lyt/benchmark_new/cap-x` | `policies/cap-x` |
| ASPIRE | `/home/lyt/benchmark_new/ASPIRE` | `policies/ASPIRE` |

The ASPIRE calibration checkout used for restoration was commit
`7ba73d3bcac8f6b6d4a7d67ed4040988f768d282`. Lift2 support is an environment,
robot, Tool API, task partition, result, and launcher adaptation around the
vendored native architecture. It must not replace ASPIRE's Coordinator/Actor,
Fix Loop, or EvoSearch protocol.

CaP-X architecture comparisons concern the native inference path. RL, Web UI,
and skill accumulation are outside this benchmark scope. Known parameter
differences are recorded, without automatic restoration, in
`audits/capx_parameter_deltas.yaml`.

The authoritative current runtime and acceptance boundaries are defined in
`ASPIRE_AGENT_BENCHMARK_PLUGIN_ARCHITECTURE.md`; historical file-count and
aggregate-tree hashes are intentionally not maintained as a second source of
truth.

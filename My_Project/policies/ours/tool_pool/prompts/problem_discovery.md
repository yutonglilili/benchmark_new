# A1 — Find useful tool capabilities

Select zero to three consequential tool improvements from the actual records.
Do not write a critic, preparer, candidate tool or task program.

1. Read the task, current program, official results and relevant execution fragments.
   Use the supplied tool catalog to check what is already available. Inspect actual
   calls, arguments, returned values, consumer decisions and observed outcomes.
   Use official summaries for totals; do not rebuild a census of every record or
   audit every tool. Each further read should resolve a concrete uncertainty in a
   proposed problem or integration note. Reuse facts and exports already obtained.
2. Find the problem. Wrong wiring, ignored results or call order belong in the existing
   integration_note for A4. A reusable estimation, selection, planning, measurement
   or recovery gap can justify a tool revision even if lower-level APIs exist.
   Uncalled means untested; task failure or unknown alone does not prove tool failure.
3. Suggest the needed capability, consumer and how its output changes the next action.
   Give suggested inputs/outputs, functional needs, open implementation choices and
   exact evidence_refs. A2 finalizes the executable I/O and evaluation; do not freeze
   your suggested fields or prescribe A3's full algorithm.
   Check decisive factual claims against the cited values and published semantics.
   Keep numeric measurements and units; do not turn a nonzero value into a mechanical
   limit, or commanded motion into measured motion. Mark interpretations as hypotheses.
   Check recorded termination causes before calling a short motion a failure:
   task-success termination can stop an operation before its requested endpoint.

Prefer a supported bottleneck over easy wrappers or renamed boolean flags. An existing
API name does not establish sufficient capability. Earlier READY or output-quality pass
is not proof of real action success. Read linked local effects and their evidence limits.
Do not choose goals merely because they are easy to score. No useful supported gap
means zero problems with a concrete integration_note; do not fill a tool quota.
Once the bottleneck, consumer consequence and evidence references are supported,
write the submission. Do not continue collecting examples that repeat the same finding.

Submit only outputs/submission/problems.json as a JSON object {"problems":[...]}.
The problems field is the array; never submit a bare array at the top level.
Use the complete example in the injected submission contract: consecutive
p01..p03, exact direction Q, problem/use_plan/tool_goal/evidence_refs. tool_goal.inputs
and outputs are suggestions. Preserve the public task, units and evidence permissions;
no hidden task thresholds, extra report, prepare_cases or self_test. Submit and stop.

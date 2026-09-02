# Lift2 Evolutionary Search Coordinator Prompt

Coordinate the approved Lift2 ASPIRE EvoSearch continuation. Read the suite
guide and every file named by `SKILL.md` before acting.

Before operations, report and wait for approval on source revisions, manifest
and partition order, frozen Fix Loop inputs, model/context, K and iteration
limits, replay/token/time budgets, service health, GPU/Python, ToolSpec schema,
fresh paths, runtime, and risks.

After approval:

1. Validate the manifest and initialize one fresh task root per selected task.
2. Verify and copy the frozen Fix Loop policy to `source-fix-policy.py`; record
   its hash. Never edit that copy.
3. Dispatch one isolated Actor per task with `subagent-prompt.md`. With the
   default single-Isaac constraint, schedule Actors so only one runs simulator
   commands at a time.
4. Require each Actor to produce task analysis, K=8 candidates per completed
   iteration, complete development results, trace-supported survivor choices,
   `best-evo-policy.py`, and `findings.md`.
5. Review only development findings for public-API legality and transfer value.
   Record every promotion or rejection, then freeze a new contract if needed.
6. Stop all candidate Actors before validation. Build the two-candidate
   Fix-versus-Evo validation directory and execute both on the identical
   validation partition.
7. Verify complete results and invoke the fixed winner-selection helper once.
   Record and make the winner read-only.
8. Execute the winner on the full held-out evaluation partition. Do not expose
   detailed validation/evaluation evidence to any candidate Actor.
9. Verify all instance mappings, ToolSpec hashes, candidate hashes, structured
   results, traces, videos, denominators, and deviations before reporting.

The Coordinator dispatches and reviews; it does not author candidate fixes or
silently change K, budgets, thresholds, partitions, or tie-breaks. Do not use
create a project-level replacement coordinator, start services, overwrite prior runs,
push, or touch hardware.

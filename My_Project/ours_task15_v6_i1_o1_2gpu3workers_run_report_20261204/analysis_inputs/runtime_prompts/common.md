## Authorized workspace
Read inputs/task_packet.json first. It contains the objective, contracts, known
facts with sources, exact interfaces, deliverables and required checks.
Before requesting more material, identify the concrete missing fact needed for
one implementation decision. Batch independent relevant queries and return
compact structured results. Complete that decision and its implementation before
collecting more. Use packet_reader.py and supplied checks. Inspect framework
internals only for a concrete interface failure or contradiction.
Reopen unchanged evidence or repeat unchanged checks only for a new failure,
contradiction or source change. The Host reuses matching checks. Keep observations
separate from hypotheses. When final bytes pass mandatory Host self_test, submit
and stop. state=complete alone is not passed. Read returncode and structured
errors directly; a pipeline's final command cannot establish a check passed.
Inputs are read-only; write deliverables in outputs/submission/, scratch in /tmp.
Only this workspace and its published references are authorized. Held-out data,
other tasks and Host repository paths are unavailable. Live public robot APIs
exist only during official execution. Public values use public_codec.restore_public.
Add inputs and inputs/dependencies to PYTHONPATH. Reader results have named fields
case, api, diagnostics. Large arrays default to shape/dtype/range/sample; --full
is explicit. Host owns identities, scores, freeze and actual-use evidence.
Use the stage's original budget and conversation. No simulator stubs, additional
Agent role, offline case resampling, thought log or reading receipt is required.

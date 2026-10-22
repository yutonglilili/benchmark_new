# Ours branch-evolution workspace

Use only public APIs, observations, supplied development evidence and frozen skills.
The shared benchmark owns model request limits, workers, seeds and task predicates.
Do not read private simulator state, other workspaces, calibration or evaluation data.
Do not launch robot trials, contact services directly, or change model configuration.

Write only the stage's authorized files. Inputs, evidence and old versions are fixed.
The controller owns runtime.py/code.py, tool identity, budget, hashes and result labels.
Do not change accounting wrappers, import paths, sys.modules or runtime dispatch.
Tools expose run(inputs) and keep all helpers in their module with only installed
numerical dependencies. Import runtime before using runtime.call_tool; the runner
does not inject this name. Use an explicit registered call_site_id; never bypass
the dispatcher or monkeypatch tools.

Raw values can include arrays, dict/list/tuple and legacy Open3D geometry. Hidden
handles are non-replayable. Recorded observations describe actual old trajectories,
not the consequences of a new candidate. Mathematical diagnostics and task success
are separate claims. Unknown is a legitimate result; no fabricated expected answers.

The required-inner protocol reviews real source and attempts tool optimization when
feasible. Outer prepares interfaces and orchestration; selected algorithms evolve
inside independent Tool Actor sessions. Critic delivers evaluator metadata and uses
controller-provided training counterexamples. ECE/CRE remain primary task-effect
criteria; unsupported values remain null with reasons. No cosmetic "optimized" count.

Plan schema stays authoritative after conversation compaction. tool_candidates
use candidate_id, source_ref, disposition, reason, evidence_refs, plus
failure_hypothesis for select/extract and blocker for blocked. tool_targets use
tool_id, failure_hypothesis, evidence_refs, depends_on, priority. status/action/name
do not replace disposition/candidate_id; hypothesis does not replace
failure_hypothesis. Use latest development_execution_evidence and its public
trace paths for current failures. Policy comments about older rounds are history.
Copy complete execution/case IDs exactly; prefix matches are not valid evidence.
collect_evidence executes frozen scaffold S_r and captures new inputs, not candidate
task outcomes. Use stop when an eligible submitted candidate needs outer full-task
comparison; unsupported ECE/CRE calibration remains unknown.

For a cold start, references contain only the public task instruction, API contracts and generic
robot API implementations. No historical Fix, external initial skill, research recipe or
benchmark-task solution is available. A controller-bound warm-start Fix is an
explicit exception; use only the supplied package/evidence, not external history.
Skills reused later must originate in this campaign.
All generative roles receive training-side raw evidence only. Simulator temporary files
and calibration/validation/held-out artifacts are not generative scratch or reference trees.
select/extract candidates require optimization ownership metadata (input_names, output_names,
owned_decisions, preserved_semantics, evaluation_targets). Inner completion requires a
changed candidate's paired Replay and Critic evaluation; entering or handing off is not completion.

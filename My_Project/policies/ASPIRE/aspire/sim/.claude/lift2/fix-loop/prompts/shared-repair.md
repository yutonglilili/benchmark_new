# Current task: one shared Fix revision

The supplied parent is the historical best version with that exact version's complete development
results. Read its code, outputs/task_analysis.md and the supplied result/evidence paths.
For a composed task, compare whole-task success rate first. Use mean progress
only to break ties. The per-seed progress_score gives no hidden stage identity. Use
public observations and traces to diagnose the physical change.
Address runtime errors and strategy failures in the same revision, even if every
seed failed to execute. There is no separate retry for a broken program.
Triage passed and failed seeds. Read failed traces, stdout/stderr, summaries and keyframes;
inspect relevant successful evidence to preserve behavior other seeds rely on.
Read inputs/research/trace-diagnosis.md for the Lift2 trace fields and recorded evidence formats.
The native trace.json is a list: iterate its entries and select entry["function"].
entry["result"] is a tool-specific summary; generic returns such as get_room_context
are under entry["result"]["result"]. Numeric arguments/results can be simplified there.
For the full public record, follow the manifest path in agent_evidence/evidence-index.jsonl:
manifest["result"] is the return, alongside arguments, exception and state_before/state_after.
Recorded array/image paths are relative to agent_evidence/; load array references with
NumPy rather than treating their JSON references or type placeholders as numeric values.
Distinguish physical obstruction, perception/localization, grasp/transport errors and code
errors. Check gripper width/contact, segmentation masks, IK/planner results, actual versus
target motion, retained object and release behavior using the corresponding public signals.
Resolve contradictions between your initial geometry assumptions and observed outcomes.
Use real evidence; mark uncertain explanations as hypotheses. Read existing traces,
images and logs and use offline calculations to diagnose them. Do not fit hidden seed
state or special-case seeds.
Write ONE complete generalizable revision at the requested output path, and update the
current analysis with mechanism, what changed and what hypothesis the revision tests.
Return the saved path, root cause and change after saving. The program runs this same revision on all bound development_seeds, including
round two. The initial program and two shared revisions are the only versions tested.
Every new-code robot replay, including a diagnostic probe or live inspection, belongs
to this two-revision budget and must use all bound development_seeds. There is no separate Fix
replay/REPL endpoint. Submit the requested revision and return; do not launch a robot
experiment from Bash. Reading existing evidence and offline computation use no rounds.
Record unresolved physical, perception or algorithmic causes without claiming success.
Update your analysis if evidence disproves it.

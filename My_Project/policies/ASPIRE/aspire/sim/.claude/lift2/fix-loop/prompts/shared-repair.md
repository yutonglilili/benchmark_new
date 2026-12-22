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
Ground each diagnosis in the supplied records. Mark uncertain explanations
as hypotheses. Do not fit hidden state or special-case seeds.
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

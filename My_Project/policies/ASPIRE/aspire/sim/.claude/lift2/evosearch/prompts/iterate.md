# Current task: diagnose the evaluated generation and continue research

When paired with generation instructions, the bound generation is the next
population to write. Diagnose and label the iteration log for the completed
iteration named by evaluated_directory and previous_results, not that next
population. For example, generation 3 writes outputs/iter_02 after diagnosing
evidence/iter_01 (generation 2). For final_diagnosis, the bound generation names the last completed population,
which may be earlier than generation 5; there is no next population.

Read the bound completed-generation summary and candidate code. Diagnose across all
candidates with the supplied analyzer, then inspect the relevant full traces and
success/failure keyframes for each failure mechanism. Use gripper width/contact, segmentation output, IK/motion errors,
object retention, goal geometry and blocked approach directions to explain mechanisms.
Rank candidates by whole-task success rate. Use mean_progress_score only for ties.
Do not infer
the identity of a completed hidden stage from that number alone.
Run `python inputs/analyze_evosearch_traces.py --iter-dir <evaluated_directory> --summary <summary_path>`
using the bound evaluated_directory and previous_results (or results for final_diagnosis).
Use --candidate candidate_X for one candidate
or --summary-only for the leaderboard. Follow its record paths for detailed evidence.
Read inputs/research/trace-diagnosis.md for evidence fields and
inputs/research/development-replay.md for one-shot observation and candidate replay
commands when bulk evaluation lacks a needed view. Necessary diagnostic calls return
to this same session; there is no separate diagnostic-report handoff.
These are post-evaluation investigations of the supplied generation: replay an
evaluated policy or inspect a specific unresolved observation. Put new strategy
variants in the next population; test them through its scheduled evaluation, not
through a preliminary candidate smoke run during generation.
Update task_analysis sections 1–5 with new evidence. Append one iteration-log entry containing
the leaderboard, eliminated hypotheses, remaining questions and what evidence changed the
analysis. Do not rewrite the full history or produce an additional verdict/manifest document.
If another generation is requested, continue directly with the accompanying generation
instructions. Search runs at most five generations. A candidate completing all
development seeds ends evolution after that population; the Coordinator controls
stopping. A plateau alone does not stop search. Never alter evaluated policies.
For final_diagnosis, finish the last completed generation’s analysis and write
outputs/development-findings.md for the Coordinator, using only development evidence.
Summarize the evaluated changes, reusable findings, their development evidence and
remaining uncertainties. The bound final_code has already been selected by the
program; do not modify it. Use only development observations in this handoff; the baseline_report is also
development-only. Validation and held-out feedback cannot guide code changes. Return the same
summary and its path. The program promotes it and then executes Stage 2. For earlier generations, continue directly to the
accompanying generate instructions, then return the population for program evaluation.

Diagnose across all candidates after evaluation completes. Group failures by their earliest causal divergence, then inspect the relevant skill/companion files for each mechanism.
Distinguish: empty or wrong segmentation; no grasp candidates; empty/marginal/solid grasp; IK failure or out-of-workspace target; arm obstruction; transport loss; excessive release height; and runtime errors in stdout/stderr.
A commanded move is not proof of motion. Compare the requested pose with the following observed pose. Little motion can mean an obstacle, an unreachable target or the wrong perception target; use images and tool returns to distinguish them. Check wrist views after lifting to verify object retention, and the goal view after release.
The original LIBERO numerical gripper thresholds are robot-specific. Use the Lift2 gripper/contact values and their documented units, rather than assuming the Franka widths apply here.
Bulk trials keep traces and summaries; targeted development replay supplies extra images/video when needed. Inspect masks against RGB, grasp transforms and actual arm/object motion. A failed command is not a completed physical interaction.
When a new reconfiguration technique succeeds, revisit previously blocked approaches that have not yet been tested with it; they are not definitively eliminated until that combination has been tried.

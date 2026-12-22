# Programmatic Lift2 Fix Loop

The method owns scheduling; the task Actor receives only the current prompt.

1. `prompts/initial.md`: task language, real wide/close-up scene images, selected API/source and relevant skills → task analysis plus initial program.
2. Run that one program on all configured development seeds in parallel using the available workers. Wait for the full cohort before returning feedback. Initial observation and the baseline evaluation are outside the revision budget.
3. Use `prompts/shared-repair.md` for up to two revisions after the initial program. Runtime errors and unsuccessful strategies share these rounds. Supply the historical best program, its complete results and the latest evidence. Run each revision on the full cohort, including revision two. Stop after any complete 12-seed evaluation with at least 8 successes. Other cohort sizes require full success. Rank parents by whole-task success rate, then mean progress. Exact ties favor newer versions.
   Fix has no additional replay or REPL service. Reading saved evidence and doing offline calculations do not consume a round.
4. Freeze the last completed revision or the initial code if no revision was completed. Save the matching development results. No Fix findings or skill promotion runs.
5. All configured tasks must finish independent Fix before Evo starts. Evaluation follows development selection.

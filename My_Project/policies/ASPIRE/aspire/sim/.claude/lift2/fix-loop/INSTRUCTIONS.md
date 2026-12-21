# Programmatic Lift2 Fix Loop

The method owns scheduling; the task Actor receives only the current prompt.

1. `prompts/initial.md`: task language, real wide/close-up scene images, selected API/source and relevant skills → task analysis plus initial program.
2. Run that one program on all configured development seeds in parallel using the available workers. Wait for the full cohort before returning feedback. Initial observation and the baseline evaluation are outside the revision budget.
3. Use `prompts/shared-repair.md` for up to two revisions after the initial program. Runtime errors and unsuccessful strategies share these rounds. Supply the historical best program, its complete results and the latest evidence. Run each revision on the full cohort, including revision two. Stop after any complete 12-seed evaluation with at least 8 successes. Other cohort sizes require full success. Rank parents by whole-task success rate, then mean progress. Exact ties favor newer versions.
   Fix has no additional replay or REPL service. Reading saved evidence and doing offline calculations do not consume a round.
4. Freeze the last revision, or initial code if no revision was necessary. No synthesis and no extra final test. `prompts/findings.md` summarizes existing development evidence without changing that code.
5. Publish the frozen Fix and its complete development results for reuse by independent ASPIRE/Ours evolution experiments. Independent Fix skips findings and promotion. All tasks must finish Fix before Evo starts. In shared Fix mode, the Coordinator promotes development findings, or the Actor return summary if findings is missing, using `../skill-promotion.md` and original begin/finish/verify records before the next Fix task is dispatched on that slot. Do not execute held-out here: the shared final Benchmark protocol first selects between initial and final submissions on validation, then measures only its winner on the evaluation partition.

The Coordinator is the shared skill owner. No AST execution gate, candidate metadata repair, model deadline mode or mandatory report re-generation is part of this method.

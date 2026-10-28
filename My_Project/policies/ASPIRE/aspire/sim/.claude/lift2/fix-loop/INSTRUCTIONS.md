# Programmatic Lift2 Fix Loop

The method owns scheduling; the task Actor receives only the current prompt.

1. `prompts/initial.md`: task language, real wide/close-up scene images, selected API/source and relevant skills → task analysis plus initial program.
2. `prompts/runtime-repair.md`: repair actual smoke-test crashes in the same Fix session, before baseline development and the shared revision budget.
3. Replay the initial program on the configured development_seeds. Up to three times, supply `prompts/shared-repair.md`, the historical best code and that version's complete development results; execute each revision on the entire configured development cohort, including revision three. Parent scores compare mean progress, whole-task success count, reward sum, then execution success count; exact ties favor newer versions.
   Every new-code live replay counts against these three shared rounds. Fix has no additional replay/REPL service: the Actor submits a revision and the method executes the entire configured development cohort. Reading existing traces, images and logs or doing offline calculations does not consume a round. Initial observation, crash smoke tests and the initial full-cohort baseline remain outside the revision budget.
4. Freeze the last revision, or initial code if no revision was necessary. No synthesis and no extra final test. `prompts/findings.md` summarizes existing development evidence without changing that code.
5. Publish the frozen Fix and its complete development results for reuse by independent ASPIRE/Ours evolution experiments. The Coordinator promotes development findings, or the Actor return summary if findings is missing, using `../skill-promotion.md` and original begin/finish/verify records before the next Fix task is dispatched on that slot. Do not execute held-out here: the shared final Benchmark protocol first selects between initial and final submissions on validation, then measures only its winner on the evaluation partition.

The Coordinator is the shared skill owner. No wave barrier, AST execution gate, candidate metadata repair, model deadline mode or mandatory report re-generation is part of this method.

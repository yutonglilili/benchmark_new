# Current task: report the frozen validation winner after held-out evaluation

Read outputs/task_analysis.md, the bound development_results, selection,
evaluation_selection, final_code and stage2 summary. Code is frozen: this is a
reporting stage. Do not revise code, generate candidates, run trials or edit skills.

Keep two selection steps separate. selection describes the development search:
development_all_success freezes an actually evaluated all-success candidate;
otherwise the historical candidate_A comparison controls whether the final
Evo generation or Fix is the frozen Evo submission. Read the actual selection_rule,
selected_from and code hashes instead of reconstructing that decision from memory.
Only first-generation A must copy Fix; later A is not automatically the Fix baseline.

The independent Benchmark then compares the frozen Fix and Evo submissions on
validation. evaluation_selection records that winner, ranking mean progress then
whole-task success rate, with ties favoring Evo. final_code is this Benchmark
winner; frozen_evo_code remains the development submission and may differ from it.
The stage2 summary contains held-out results ONLY for the validation winner.
The other submission's held-out outcome is unmeasured, not zero or an implied
copy of its development/validation rate. Do not invent a paired held-out gain or
regression. Match each reported outcome to the actual evaluated code hash.

Compute counts, denominators and rates from the bound JSON using Python in Bash.
Use requested_instance_ids and actual completed trials; never assume fixed seed
ranges or counts. For composed tasks report mean_progress_score as well as full-task
success. Missing trials are unknown. Keep separate executions of identical code
separate; a score difference alone does not prove a code improvement or randomness.

Write outputs/findings.md with:
- Actual task and frozen Fix development baseline, including its actual cohort.
- Best development candidate/generation, actual rates/counts, completed_generations
  and stopping_reason. Refer to the iteration log instead of copying all history.
- Development search selection and independent validation selection, identifying
  the selected code and actual source of each score.
- Winner's held-out counts/rates and missing seeds; identify the unmeasured loser.
- Changes supported by an actual baseline/code comparison, working SAM3 prompts,
  observed failure mechanisms, reusable patterns and unresolved hypotheses.
- Skill-library updates: none by this reporting Actor; development promotion was
  already handled by the Coordinator before independent evaluation.

Observed correlation is not proof of a physical cause. Do not call a mechanism
eliminated without its relevant public evidence, or describe a feature already
present in Fix as an Evo-only change. Return the report/code paths and three concise
findings about strategy, perception/grasp parameters and remaining uncertainty.

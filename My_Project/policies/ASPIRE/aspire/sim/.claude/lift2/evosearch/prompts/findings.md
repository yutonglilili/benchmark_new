# Current task: report the frozen Evo strategy after Stage 2


Read outputs/task_analysis.md, the bound selection, final_code, stage2 summary and
inputs/fix-stage2.json. The program has selected and evaluated the frozen code.
Do not use held-out results to revise code, develop another candidate, or edit skills.

Use the bound development_results files for generation/candidate counts and rates;
the analysis and iteration log are your interpretations, not authoritative scores.
For a composed task, report mean_progress_score alongside whole-task success rate.
Compute combined counts and rates once from those JSON files with Python in Bash;
do not sum them mentally or copy totals from earlier prose. Use the same computed
values in the report and returned summary. Attribute observations taken only from
earlier analysis to that analysis; correlation alone is not causal evidence.
Selection occurs during development, before Stage 2. Explain it from selection.json,
not from the later held-out scores. The historical candidate_A comparison rate is
not necessarily the actual Fix rate: only first-generation A must copy Fix.
Quote selection_rule exactly: compare cross_generation_best_progress_score and
comparison_baseline_progress_score, breaking equal progress with their whole-task
success rates. The final candidate's score must not replace the historical
best in that comparison. Only when that historical comparison succeeds does the
final generation supply the selected code.
Match selected_code_sha256 to the evaluated code_sha256 in stage2. Only that code
was evaluated by Evo Stage 2. Match code hashes, not candidate labels: a development
candidate may be identical to Fix or the selected code. Held-out performance is
unknown for code without a matching held-out record; never assume all candidate
hashes differ. Keep separate runs of identical code separate in the report.
If selected_code_is_fix is true, report a replay of the Fix code; differing held-out
scores do not demonstrate a code improvement. Equal code hashes do not establish
equal runtime, sensor or deployment settings: without evidence for the difference,
its cause is unknown, not established randomness or run-to-run variance.
Distinguish observed failures from
causal hypotheses and do not claim an untested alternative would succeed or fail.
When describing changes, compare the actual baseline and frozen code. A feature
discussed during evolution may already exist in Fix; do not call it an Evo-only
change without checking that difference.

Write outputs/findings.md with the original report fields:
- Actual task; Fix baseline rate with its seed split and denominator.
- Best development candidate and generation; rate and actual counts; selected code
  and selection source (including a fallback to Fix if the selection record says so).
- Stage 2 results with the actual denominator and missing seeds, if any.
- Run/search directory, actual completed_generations and stopping_reason from the supplied search state (development_all_success or max_generations).
- What fixed it versus baseline.
- SAM3 prompts that worked: object, prompt and notes.
- Failure modes eliminated: approach and causal evidence.
  Where only a correlation or an earlier interpretation is available, label it as
  such rather than claiming the mechanism or its elimination has been proved.
- Generalizable patterns and remaining failures.
- Skill-library updates: none by this Actor; promotion belongs to the Coordinator.

Refer to the existing iteration log instead of copying its full history. Return the
development and Stage 2 results, selected code/findings paths, and three key findings
covering strategy, perception/grasp parameters where relevant, and reusable patterns.

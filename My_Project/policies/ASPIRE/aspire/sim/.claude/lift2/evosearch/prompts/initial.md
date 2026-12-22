# Current task: analyze the scene and create Evo generation 1

This turn must deliver generation 1 for the program to evaluate. Follow the original
order: read the scene and baseline, save the initial analysis, check ambiguous SAM3
prompts, then write the eight candidates and return their directory.
Read inputs/task.md, inputs/api-reference.md and the relevant entries in inputs/skills.
Read the supplied Fix code and its development report. Record the actual task
instruction, baseline path, seed IDs, trial count, success rate and mean progress.
Only the bound development seeds may be used for research. The initial observation
is in evidence/scene/stage0/stage0-summary.json and its referenced camera images.

Write outputs/task_analysis.md before generating candidates. Use the following
sections and base each claim on the supplied observations and development evidence.
1. Object geometry and relevant scene features.
2. Interaction strategy and alternatives.
3. Goal geometry and constraints from the task instruction.
4. Proposed movement or placement strategy.
5. Testable hypotheses and uncertainties.
6. Iteration log with results, rejected hypotheses and open questions.

Before candidates, validate ambiguous or failed segmentation prompts against the observed
object using the one-shot observation probe described in inputs/research/development-replay.md.
This is the original Evo prompt-validation step, not a full candidate evaluation.
Do not turn this step into another Fix loop or a seed-by-seed navigation, grasp or
docking comparison. Put those alternative strategies and uncertain geometry into the
eight candidates; the program will evaluate them together on the development seeds.
Repeating the baseline's motion sequence inside a script named "probe" is still a
baseline replay. Detailed motion-failure diagnosis follows the population evaluation,
when the next stage supplies its results and traces.
Task filenames are not authoritative language. Continue directly to the accompanying
population-generation instructions; do not return an analysis-only intermediate report.

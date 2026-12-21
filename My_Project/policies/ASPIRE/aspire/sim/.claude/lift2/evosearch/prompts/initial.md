# Current task: analyze the scene and create Evo generation 1

This turn must deliver generation 1 for the program to evaluate. Follow the original
order: read the scene and baseline, save the initial analysis, check ambiguous SAM3
prompts, then write the eight candidates and return their directory.
Read inputs/task.md and inputs/api-reference.md, inputs/skills/localize.md,
inputs/skills/grasp.md, inputs/skills/transport.md and inputs/skills/manipulation.md
(also inputs/skills/navigation.md for base motion), the bound Fix baseline and baseline
report. Record the baseline code path, whole-task success rate and mean progress score with
their seed partition. This is the
Fix development aggregate for the exact frozen baseline code. Read its
requested_instance_ids and trial_count from baseline_report; report that cohort
explicitly, without assuming it has the same size as a historical run.
Validation and held-out results are unavailable during candidate generation. Use only the bound
development_seeds for candidate evaluation and research. The program has
already captured the scene: read evidence/scene/stage0/stage0-summary.json and its wide
and wrist images. Do not recapture the initial snapshot or rerun the Fix baseline.
Write outputs/task_analysis.md: (1) object shape, (2) grasp/approach strategy,
(3) goal geometry, (4) placement/movement strategy, (5) testable hypotheses and uncertain
geometry, (6) iteration log. Actual task language overrides names. Save this initial
analysis from the supplied images before exploratory tool calls. If uncertain, mark
the explanation as a hypothesis to test in generation 1, as the original iteration
guide requires. Unanswered motion questions do not block candidate generation.

Populate the analysis from the actual wide scene and wrist/close-up images before writing candidates:
1. Object shape: shape class, approximate dimensions, contactable edges/rims/handles, and known shape-related failures.
2. Grasp/approach: centroid, geometry-guided or grasp-planner strategy; approach direction; obstructing shelves/walls/clutter; wrist orientation, grasp height and lift clearance.
3. Goal geometry: surface/container/slot/constrained site, orientation, placement tolerance and the physical pose constraint required by the instruction.
4. Placement/movement: drop/slide/lower/press, transport obstacles, release orientation, approach vector, height/offset and post-release collision risk.
5. Hypotheses: explicitly name blocked approach directions and uncertain dimensions, depth, angle and placement tolerances. Record the actual task language and Fix baseline path.
6. Iteration log: open questions, candidate/strategy/pass-rate/status, eliminated mechanisms, blocked approaches still awaiting a different arm configuration, geometry updates with evidence, next questions.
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

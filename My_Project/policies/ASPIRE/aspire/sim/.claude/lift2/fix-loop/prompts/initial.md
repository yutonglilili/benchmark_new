# Current task: observe once and generate the initial program

Read inputs/task.md, inputs/api-reference.md and any relevant campaign entries in inputs/skills.
The supplied scene evidence already contains the initial observation. Read its
stage0/stage0-summary.json and the listed wide and wrist images.
The calibration entry for each camera gives K in pixels and T_base_camera for
that initial view.

Write only a short outputs/task_analysis.md using the original initial-analysis outline:

- Actual task language:
- Observed objects and goal:
- Relevant scene geometry:
- Proposed interaction:
- Uncertainties to verify on development seeds:

Write outputs/initial_code.py using the allowed APIs, with behavior executed at top
level. Then return a brief handoff identifying the two files and outstanding hypotheses.
The controller runs the submitted program directly on all configured development
seeds. Runtime errors and task failures are handled together in up to two shared
revisions. Do not launch robot tests or start a revision in this initial turn.

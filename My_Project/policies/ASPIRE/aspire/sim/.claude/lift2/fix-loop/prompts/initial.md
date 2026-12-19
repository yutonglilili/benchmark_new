# Current task: observe once and generate the initial program

Read inputs/task.md, inputs/api-reference.md and the relevant inputs/skills files.
The supplied scene evidence already contains the initial observation. Read its
stage0/stage0-summary.json and the listed wide and wrist images.
The calibration entry for each camera gives K in pixels and T_base_camera for
that initial view. Request fresh calibration with get_env_observation after motion.

Write only a short outputs/task_analysis.md using the original initial-analysis outline:

- Actual task language:
- Manipulated object and likely prompts:
- Goal/handle and likely prompts:
- Visible obstacles and plausible approach:
- Interaction type: pick/place | push/contact | articulated | multi-stage
- Uncertainties to verify from later seeds:

For a navigation-only task, identify the destination and approach instead of a grasp.
This is a provisional scene analysis, not an Evo research report. Leave uncertain
geometry and strategy as hypotheses to revise after development results.

Write outputs/initial_code.py using the allowed APIs, with behavior executed at top
level. Then return a brief handoff identifying the two files and outstanding hypotheses.
The program owns the next steps: smoke-test the first development seed, return any
crash to this same session for repair, then run the full configured development baseline. Do not perform
those tests, a probe/replay research loop, or a shared revision in this initial turn.

# Lift2 EvoSearch Trace Diagnosis

Use the run-local Tool trace and structured returns. Tool names are
task-selected; do not assume every entry below is present.

| Signal | Interpretation to test |
|---|---|
| SAM3 result empty or below threshold | prompt/visibility/localization failure |
| `sample_grasp_pose` returns no aligned pair | perception or grasp-service failure |
| `solve_ik` fails | target/frame/orientation/workspace hypothesis is wrong |
| motion returns `false` | planner or trajectory execution did not reach target |
| `grasp_object.failure_phase` | earliest structured grasp failure |
| contact at close but not after lift | object was not retained |
| navigation candidate differs from requested goal | fallback reached, requested docking not proven |
| task incomplete after successful commands | policy omitted goal verification or final interaction |

Compare state and artifacts immediately before and after the earliest divergent
Tool call. Separate infrastructure errors from policy failures, but preserve
both records. Never infer success from stdout, a nonempty grasp, or a planned
trajectory alone.

# Actual Isaac tool validation — 2026-09-17

后续用户指定动作的修改与复测见 [USER_ACTIONS_VALIDATION_20260917.md](USER_ACTIONS_VALIDATION_20260917.md)。下文保留早期 5 fps 测试的历史结论；新测试为 15 fps，47 的显式房间迁移 fixture 仅验证局部导航。

The 24 manual entries use simulator ground truth to construct action targets.
All physical movement still uses public motion tools. These tests do not use
SAM3, Molmo or sample_grasp_pose, and do not evaluate agent intelligence.

## Results

| Run under outputs/ | Trials | Actual task successes |
|---|---:|---:|
| manual24_oracle_20260917_full | 24 | 6 |
| manual24_oracle_20260917_recheck | 7 | 3 |
| manual24_oracle_20260917_motion_fix | 4 | 0 |

All use frozen development seed 1. These are different debugging versions, not
repeatability estimates; do not pool them into a benchmark success rate.
Each directory has INDEX.md, per-trial report.json, tool_trace/ and videos/.
Manual source snapshots record the executed policy. No formal agent evaluation
or skill-library injection was started. Changes remain local and uncommitted.

Verified complete examples include task05 grasp/lift/place/release into the box,
task21 drawer opening, task26 and task28 drawer closing, task40 microwave closing,
and navigation tasks41,42,43,48. Task48 in the initial full run met the task
predicate but subsequently hit the diagnostic time budget; see its report.

## Implementation

`bash manual_codes/single_skill/run_all.sh` selects the active 24 campaign tasks.
It uses one Isaac process per GPU on GPUs0–5. `SEED_IDS="1 2" GPU_IDS="0 1"`
overrides seeds/GPUs; positional arguments select individual task IDs.

Each task has an entry point and task parameters. Shared oracle geometry reads
true object meshes, container bounds, handle meshes, drawer axes and door hinges.
Top-down, forward-down and horizontal grasps each have two wrist rolls. Bowl
grasps target rim material; banana grasps target its curved middle section.
Navigation validates a real route before executing it. Placement accounts for
the held-object/TCP offset and selects a near interior region.

There is no teleportation, unconditional attachment or relaxed success test.
The 180-second diagnostic budget stops new calls; an in-flight tool may exceed
it. This does not modify the formal campaign timeout. Videos sample the complete
execution at 5 fps; video playback duration is not wall-clock execution time.

## Confirmed corrections

- Fixed manual quaternion conversions, world-axis rotations, void gripper return
  handling, navigation outcome checks, pose refresh and placement offsets.
- Stable grasp ordering prevents floating-point noise from reordering equivalent
  wrist rolls and repeatedly trying the same candidate.
- USD joint axes now respect Gf row vectors and remove scale. Task26 previously
  closed physically but was falsely rejected; it passes after this correction.
- Navigation brakes inside the final yaw band before its unchanged stability
  confirmation, correcting a demonstrated 5.016-degree endpoint miss.
- Successful Cartesian lifts now have a successful planner diagnostic outcome.
- Retention is attempted only with bilateral pre-lift contact and the same
  post-lift object. A unilateral close becoming a bilateral physical grasp no
  longer requests attachment without a baseline. It remains un-attached; the
  existing physical-contact success semantics are unchanged. Eligible retention
  still requires the runtime's measured lift/slip checks. The regression is
  covered by a test; the latest physical cup rerun failed earlier in motion, so
  it does not establish an end-to-end cup success after this fix.

19 relevant manual/capability regression tests passed after the last correction.

## Outstanding issues

- Banana: forward-down grasps can reach, close with bilateral contact and then
  lose contact during lifting. Other poses fail planning. This is an observed
  manipulation/contact failure with privileged geometry, not a perception miss.
- Cup and bowl: some pregrasps execute, but final grasp motion can fail tracking
  or IK. Repeated attempts disturb state and can make later attempts worse.
  Complete pick/place did not pass in the latest rerun.
- Task47: no sampled docking pose yielded a collision-free route. This does not
  prove every possible route is impossible. Exact bounds/start pose and the
  failed sampling outcome are recorded in the latest report's oracle_events.
- Other failed drawer/door tasks need handle-contact and trajectory validation.
  Passing task21 does not validate every articulated asset.

The tools are not yet demonstrated robust across all 24 tasks. Further debugging
should isolate pregrasp/final approach, unassisted lift contact and feasible
docking separately, using these privileged fixtures rather than perception.

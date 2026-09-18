# Current 24-task manual validation plan

Current results and remaining failures: [VALIDATION_RESULTS_24.md](VALIDATION_RESULTS_24.md).
The source-defect list and observation-only plan below are historical; the
current run uses the privileged geometry explicitly requested by the user.

Status (2026-09-17): all 24 entries have completed an actual Isaac seed-1 run.
The user's latest instruction explicitly permits simulator privileged geometry
and prioritizes testing motion tools, without SAM3/Molmo/GraspNet. The active
launcher now defaults to the oracle fixture in `oracle.py`. This supersedes
the observation-only restriction below; that older plan describes the initial
perception-based diagnostic, not the current requested scope.

Results and full video index: `outputs/manual24_oracle_20260917_full/INDEX.md`.
Initial oracle pass: 6/24 actual task successes. This is not a robustness claim;
targeted reruns are recorded separately under `outputs/manual24_oracle_20260917_recheck`.
Each task has its own entry point and parameters, sharing geometry/motion
primitives. Campaign selection remains `campaigns/aspire_single_skill_24_waves.yaml`.

Run all 24 with `bash manual_codes/single_skill/run_all.sh`.
Use `SEED_IDS="1 2" GPU_IDS="0 1 2 3 4 5"` to select real frozen scenes and GPUs.
The diagnostic runner stops issuing calls after 180 wall seconds; an in-flight
tool may exceed that time. This is independent of, and does not change, the
formal campaign's hard execution timeout.

Implemented corrections include explicit quaternion conversion, void gripper
return handling, measured motion/actual-task verdict separation, current-pose
resampling, world-axis door rotations, source-object placement offsets, source
snapshots, frozen scene selection, and unconditional success/failure video
preservation. Oracle geometry additionally supplies exact object meshes,
target bounds, joint axes/hinges and deterministic grasp directions.

Confirmed small tool/predicate corrections: successful Cartesian lifts now
have planner outcome `success`; navigation brakes inside the yaw tolerance
before its unchanged 5-step/3-stable-step confirmation; USD joint axes use Gf's
row-vector convention with scale removed. The latter corrects a demonstrated
false-negative close-drawer verdict without changing the 2 cm tolerance.

## Source defects to fix before testing old programs

1. `_execute_grasp` passes sampler xyzw quaternions through `_grasp_with_pair`
   directly to `solve_ik`, whose input is wxyz. Convert explicitly at the boundary.
2. Candidate index 1 is assumed to be top-down; sampler screening changes the
   list. Classify the TCP approach vector geometrically, not by list index.
3. `navigate_to` returns True even when all attempts miss the requested goal.
   It must return the actual tool outcome; manipulation must check it.
4. Old pick/place routines omit initial navigation and directly use IK for
   free-space moves. Use navigation first and `move_hand` for free-space motion.
5. Low-level grasp routines bypass the currently tested `grasp_object` sequence
   and verified retention. `_open_top_grasp` also assumes a successful grasp
   when the contact query raises. Do not convert sensor exceptions into success.
6. Placement ignores held-object bottom/TCP offset and container interior.
   `grasp_out_and_place_on` even derives release clearance from the **table's**
   height rather than the held object's geometry.
7. Door hinge estimation uses the farthest point of the queried handle cloud,
   which does not identify a door hinge. Observe door panel and handle separately.
8. `swing_door` points the approach toward the robot, not into the handle.
   Its quaternion helper claims world-axis rotation but multiplies on the right
   (local-axis rotation). Use world-axis left multiplication.
9. Drawer pull direction is assumed to be the robot-to-handle direction and
   all door openings share one rotation sign. Estimate drawer normal and hinge
   side; handle current opening on each seed rather than a fixed start angle.
10. Local `ok=True` means commanded waypoints ran; it is not the benchmark
    success predicate. Record execution outcome and task outcome separately.

## Per-task coverage

Each selected task keeps a separate entry point, with common geometry and
motion helpers. Source grasp and destination insertion are separate settings.

| Tasks | Required manual behavior |
|---|---|
| 01 banana → plate | Table docking; top-down/front grasp selected from object geometry; lift, approach plate, lower, release, retreat |
| 05 can → basket | Table grasp; carry object above basket rim including object-bottom clearance; lower into interior, release, withdraw upward |
| 07 orange cup → cabinet | Table grasp; align with cabinet opening; horizontal insertion, lower onto shelf, release, withdraw horizontally |
| 15 can out of basket | Top-down extraction; clear basket rim; set on a free, reachable part of table |
| 16 bowl out of basket | Top-down access to exposed bowl rim, not an empty bowl-centre pinch; extract and place on table |
| 19 cup out of drawer | Top-down access through opening; lift clear of drawer; place on table |
| 21 / 26 drawer A open / close | Observe handle and drawer face; approach, close fingers, linear pull/push along slide direction, release |
| 23 / 28 drawer B open / close | Same primitives with this drawer's handle/slide geometry |
| 25 / 30 air fryer open / close | Handle grasp; horizontal basket extraction/insertion; no automatic upward grasp lift |
| 31 / 36 door A open / close | Separate handle point and hinge-line estimate; coordinated TCP arc and orientation rotation |
| 33 / 38 door B open / close | Same primitives with observed hinge side, actual current door pose, and correct swing sign |
| 35 / 40 microwave open / close | Handle/door-edge contact; hinge-centred arc; reverse to close |
| 41, 42, 43, 44, 47, 48 navigation | Room route if needed, local target perception, docking, actual requested-goal verification |

The selected set includes no **source** cabinet extraction task and no
**destination** drawer insertion task. Those strategies belong in shared
helpers, but this 24-task set alone cannot validate them; add separate tool
regressions later without altering campaign membership.

## Implementation and verification order

1. Fix interface/coordinate/outcome bugs in shared manual helpers. Keep motion
   logic in manual code, not a new all-in-one autonomous manipulation tool.
2. Debug one representative case from each family: 41, 01, 05, 07, 16, 21,
   26, 31, 36. First resolve a representative's failure rather than replaying
   a known-broken helper across all seeds.
3. Extend to all 24 entries, initially one actual frozen development seed per
   task. Load scene USD from the seed manifest before constructing the env.
4. Run three distinct development scenes per task (72 trials) after the first
   pass. Keep the campaign split and seed quantities unchanged. Failed samples
   remain in the report; no tuning only to the easiest scene.
5. For transport, add a grasp → longer base travel/turn → placement regression;
   for articulation, test an open/close round-trip separately from the scored
   open-only and close-only tasks. Do not let an open-task terminal freeze
   masquerade as a valid closing test.

Use only public tool observations/actions in manual policies. Asset joints and
ground-truth object state may diagnose failures and verify predicates, but must
not silently supply hidden geometry to an agent-equivalent policy. If observed
hinge geometry is ambiguous, report it rather than guessing a hinge from a
handle mask or changing the asset state directly.

Keep 120 Hz physics, normal control tolerances, actual contacts, and the existing
180 s code budget. Report timeouts rather than raising the campaign budget to
make a manual policy pass. No manual policy auto-injection into the skill library.

## Artifacts per trial

- Task, frozen seed/scene path, source revision, action settings and timings.
- Full external video (proposed 720p with measured capture timing); ego and wrist
  frames for failure inspection; video clock tied to simulation time.
- Original observations and chosen grasp/pregrasp poses; insertion points;
  drawer axis or door hinge estimate; executed trajectories and raw tool results.
- Separate failures: perception, navigation, IK, planning, trajectory tracking,
  contact, lift/retention, transport, release, and final task predicate.

Do not claim general robustness from a successful source-table return. Placement
must satisfy the task's actual plate, basket, drawer, or cabinet predicate after
release. Unresolved Task05 box insertion from the previous manual regression
is the first placement case to investigate.

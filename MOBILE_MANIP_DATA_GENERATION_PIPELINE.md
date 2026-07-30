# Mobile Manipulation Data Generation Pipeline Notes

This note summarizes how the local benchmark code handles mobile manipulation
data generation and turns those observations into a reusable pipeline design.

The motivating task form is:

```text
Navigate to a source area -> grasp an object -> navigate to a destination area
-> place the object -> optionally run more skills, e.g. open cabinet, close door,
toggle appliance, pull drawer.
```

The key design problem is not pick-and-place itself. A PnP skill can usually
derive `pre_pick`, `pick`, `post_pick`, `pre_place`, `place`, and `post_place`
from object/receptacle poses, then use cuRobo for collision-aware arm motion.
The harder part is selecting feasible base goals and generating long-distance
base motion that is both navigable and useful for the next arm skill.

## Executive Takeaways

- cuRobo can be used for arm planning and for local whole-body planning if the
  base `x/y/yaw` and arm joints are modeled as active DOFs. It is not a full
  navigation stack by itself.
- For long-horizon mobile manipulation, separate global navigation from local
  manipulation stance selection.
- The strongest pattern across Habitat and OmniGibson is: derive a target
  object/receptacle position, sample nearby base stances, filter by navigation
  validity, filter by robot footprint collision, filter by arm reachability and
  collision-aware IK/planning, then execute and validate.
- Do not require every task file to specify concrete robot `xyzrpy`. Let task
  files specify semantic targets such as `apple`, `stove_counter`, `plate`, or
  `cabinet_handle`; the pipeline should infer robot stances from scene geometry.
- For different scenes, hard-coded offsets should be replaced by robot- and
  target-normalized sampling rules: navmesh distance bands, target AABB faces,
  receptacle affordance frames, reachability checks, and retry/score filtering.
- Execution-time filtering is not just a fallback. It should be a first-class
  part of the dataset generator.

## Benchmarks Inspected

The local code and public docs indicate several different approaches:

- Habitat-Lab: navmesh, `PathFinder`, shortest-path waypoints, oracle nav
  actions, object/receptacle accessibility heuristics.
- BEHAVIOR-1K / OmniGibson: human teleoperation for challenge demos; example
  semantic action primitives that use cuRobo for arm/base/whole-body local
  planning and collision checking.
- EBench / GenManip: YAML-driven skill sequences with scripted base moves and
  cuRobo arm planning in Isaac Sim.
- ManiSkill2: mobile tasks exist, but older MS1 mobile tasks mostly initialize
  robot poses around objects; demonstration replay filters by success. ManiSkill
  motion-planning demos are mainly `mplib` / OMPL-style arm planning rather than
  a general long-horizon mobile navigation pipeline.

Public references:

- Habitat-Lab repository and docs: https://github.com/facebookresearch/habitat-lab
- Habitat-Sim `GreedyGeodesicFollower`: https://aihabitat.org/docs/habitat-sim/habitat_sim.nav.GreedyGeodesicFollower.html
- OmniGibson cuRobo reference: https://behavior.stanford.edu/reference/action_primitives/curobo.html
- BEHAVIOR challenge dataset: https://behavior.stanford.edu/challenge/index.html
- EBench docs: https://internrobotics.github.io/EBench-doc/
- EBench dataset: https://huggingface.co/datasets/InternRobotics/EBench-Dataset
- ManiSkill motion planning docs: https://maniskill.readthedocs.io/en/latest/user_guide/data_collection/motionplanning.html
- MPLib docs: https://motion-planning-lib.readthedocs.io/stable/tutorials/plan_a_path.html

## Habitat-Lab Pattern

Habitat is the cleanest reference for generic navigation target selection and
navmesh-based validity checks.

### What It Generates

Habitat often generates evaluation episodes rather than expert demonstrations.
For navigation and rearrangement, an episode contains scene, start, target object
or target position, and success measurements. Oracle navigation actions can then
generate the actual base-control trajectory online.

Useful files:

- `habitat-lab/habitat-lab/habitat/tasks/rearrange/actions/oracle_nav_action.py`
- `habitat-lab/habitat-lab/habitat/tasks/rearrange/utils.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/navmesh_utils.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/samplers/object_sampler.py`
- `habitat-lab/habitat-lab/habitat/datasets/rearrange/samplers/receptacle.py`

### How Navigation Targets Are Chosen

The target is semantic first, robot pose second.

`OracleNavAction._get_target_for_idx` gets a PDDL entity, queries its world
position, then calls `place_agent_at_dist_from_pos(...)` to find a valid base
stance near that entity:

```text
PDDL entity -> object/receptacle position -> nearby navmesh point -> face target
```

Local code reference:

- `oracle_nav_action.py:115-138`
- `utils.py:375-407`

For standalone navigation subtasks, `NavToObjTask` samples a target object or
goal, then samples the robot's starting position randomly on the navmesh with a
minimum start distance:

- `nav_to_obj_task.py:74-118`

### How Base Motion Avoids Obstacles

Habitat uses navmesh and step filtering, not cuRobo.

The oracle nav action computes a shortest path using:

```python
path = habitat_sim.ShortestPath()
path.requested_start = agent_pos
path.requested_end = point
found_path = self._sim.pathfinder.find_path(path)
```

It then turns toward the next path waypoint, moves forward, and repeats.

Local code reference:

- `oracle_nav_action.py:140-155`
- `oracle_nav_action.py:171-221`

Base velocity execution is constrained by `step_filter`, which projects motion
onto the navmesh and prevents invalid movement:

- `actions.py:479-539`

For non-cylinder/mobile-manipulator footprints, `BaseVelNonCylinderAction` uses
multiple navmesh offset points to approximate the robot footprint:

- `actions.py:542-635`

### How Reachable Stances Are Sampled

Habitat has two especially useful functions:

1. `unoccluded_navmesh_snap(...)`
2. `embodied_unoccluded_navmesh_snap(...)`

These functions:

- start from a target position that may not be on the navmesh;
- sample nearby navigable points;
- raycast from candidate base positions to the target to reject occluded views;
- optionally use a robot embodiment footprint, represented by 2D offsets;
- optionally run simulator collision checks with the actual agent embodiment;
- return `(base_position, base_yaw, success)`.

Local code reference:

- `navmesh_utils.py:95-188`
- `navmesh_utils.py:191-401`

The key idea to reuse is:

```text
candidate base stance = navmesh sample near semantic target
valid base stance =
  same navmesh island
  target is unoccluded from robot eye/interaction height
  robot footprint offsets remain navigable
  optional full simulator collision check passes
```

### How Object and Receptacle Sampling Is Filtered

Habitat does not only sample robot poses. It also rejects object placements that
are not reachable from navigation.

Object placement uses `is_accessible(...)` after sampling an object on a
receptacle:

- `object_sampler.py:314-345`

Receptacle selection rejects receptacles whose AABB corners are not reachable
from the navmesh:

- `receptacle.py:1226-1290`

This is important for data generation: the scene sampler should not create
episodes where the apple is placed on an unreachable counter corner unless the
task is intentionally impossible.

### What To Borrow

Borrow these pieces almost directly:

- Build or import a navmesh / 2D occupancy map for the scene.
- Use target object/receptacle pose as the seed, not a manually specified robot
  pose.
- Sample candidate stances near the target.
- Score/filter by distance, visibility, footprint, and optional collision.
- Use shortest-path or A* for long-distance base motion.
- Use success metrics and final task predicates as filters.

### What Not To Borrow Blindly

Habitat's navmesh abstracts the robot as cylinders/offsets. It is excellent for
gross navigation, but insufficient for arm-table interaction. For manipulation
stance validity, add cuRobo IK/planning checks on top.

## BEHAVIOR-1K / OmniGibson Pattern

BEHAVIOR challenge data is mostly human teleoperation with JoyLo, but
OmniGibson's starter semantic action primitives contain a valuable reference for
automated stance sampling and cuRobo validation.

### Data Collection Route

BEHAVIOR challenge demos are collected by humans with JoyLo. The data collection
system records whole-body actions and later uses QA metrics to accept/reject
episodes.

Useful local files:

- `BEHAVIOR-1K/joylo/README.md`
- `BEHAVIOR-1K/joylo/gello/robots/og_robot.py`
- `BEHAVIOR-1K/joylo/gello/utils/qa_utils.py`

### cuRobo Motion Generator

OmniGibson wraps cuRobo in `CuRoboMotionGenerator`.

It loads robot configs, uses USD kinematics, supports multiple embodiment
selections, creates a mesh collision world, enables self-collision checking, and
updates obstacles from the current simulation scene.

Local code reference:

- `curobo.py:64-210`
- `curobo.py:268-315`
- `curobo.py:546-850`

Key settings in the wrapper include:

```text
collision_checker_type = MESH
num_ik_seeds = 128
num_trajopt_seeds = 4
num_graph_seeds = 4
self_collision_check = True
collision_activation_distance = configurable
```

`update_obstacles(...)` collects floor and object collision meshes, transforms
them into the robot frame, creates a cuRobo `WorldConfig`, and updates the motion
generator world.

### Arm Planning

`_move_hand(...)` takes a target end-effector pose, builds target dictionaries
for the active EEF link, and calls `_plan_joint_motion(...)`.

The comment is exactly the right mental model:

```text
curobo motion generator takes a pose but outputs joint positions
```

Local code reference:

- `starter_semantic_action_primitives.py:842-903`

`_plan_joint_motion(...)`:

- attaches the grasped object to the EEF when needed;
- updates obstacles;
- calls `compute_trajectories(...)`;
- enables trajectory optimization and IK world collision checking;
- converts the returned cuRobo path into an ordered full joint trajectory.

Local code reference:

- `starter_semantic_action_primitives.py:905-963`

### Base and Whole-Body Navigation

The starter primitive has two navigation modes:

1. Planned base motion using cuRobo:

   ```text
   target base footprint pose -> cuRobo BASE embodiment -> joint trajectory
   ```

   Local code:

   - `starter_semantic_action_primitives.py:1524-1547`

2. Direct base control without planning:

   ```text
   rotate toward target -> drive forward or holonomic x/y -> final rotate
   ```

   Local code:

   - `starter_semantic_action_primitives.py:1615-1677`

The cuRobo base planning route requires the mobile base DOFs to exist in the
robot/curobo model. It can output base `x/y/yaw` as part of the joint trajectory
when the base is modeled as active joints.

However, this should be treated as local motion planning. It is not a global
navigation stack for long-range movement through rooms.

### How OmniGibson Chooses Base Stances

This is highly relevant to the desired pipeline.

`_navigate_if_needed(...)` first samples or receives an EEF target pose. It tests
whether the robot can reach that target directly. If yes, no base motion is
needed. If not, it calls `_navigate_to_obj(...)`, which samples a nearby base
pose.

Local code reference:

- `starter_semantic_action_primitives.py:1573-1613`

`_sample_pose_near_object(...)`:

- samples a distance in `[BASE_POSE_SAMPLING_LOWER_BOUND, BASE_POSE_SAMPLING_UPPER_BOUND]`;
- samples a yaw around the target;
- computes a candidate 2D base pose around the EEF/object target;
- keeps candidates in the same room as the object;
- validates candidates in batches.

Local code reference:

- `starter_semantic_action_primitives.py:1730-1808`

The default constants in this file are:

```text
MAX_ATTEMPTS_FOR_SAMPLING_POSE_NEAR_OBJECT = 200
MAX_ATTEMPTS_FOR_SAMPLING_POSE_FOR_CORRECT_ROOM = 20
BASE_POSE_SAMPLING_LOWER_BOUND = 0.0
BASE_POSE_SAMPLING_UPPER_BOUND = 1.5
DEFAULT_COLLISION_ACTIVATION_DISTANCE = 0.02
```

`_validate_poses(...)` is the key stance validation function:

- constructs full robot joint states by replacing base control indices with the
  candidate pose;
- calls cuRobo collision checking for those full states;
- if an EEF pose is provided, calls cuRobo IK/planning reachability using that
  candidate base pose as the initial joint state;
- returns a boolean validity mask.

Local code reference:

- `starter_semantic_action_primitives.py:1922-1977`

This gives a strong general recipe:

```text
for candidate base pose around target:
  put base x/y/yaw into full robot q
  collision-check whole robot at that stance
  solve collision-aware IK / short plan from that stance to EEF target
  accept only if both pass
```

### Placement Targets

For placing, OmniGibson samples an object pose satisfying a predicate such as
`OnTop` or `Inside`, then derives a hand pose from the held object pose. If that
hand pose is not reachable, it samples a valid navigation pose near the target
object and retries.

Local code reference:

- `starter_semantic_action_primitives.py:691-718`
- `starter_semantic_action_primitives.py:1859-1920`

This maps well to:

```text
task: put apple in plate
sample apple final pose relative to plate
derive hand pose for placing apple
sample base stance that can reach that hand pose
```

### Execution Filtering / QA

BEHAVIOR's QA framework aggregates per-step metrics into per-episode checks.

Active metric categories include:

```text
motion
collision
task_success
ghost_hand_appearance
prolonged_pause
failed_grasp
task_relevant_obj_vel
gripper_in_fov
head_camera_upright_during_navigation
```

Local code reference:

- `qa_utils.py:33-43`
- `qa_utils.py:60-116`

Collision checks include:

- robot self-collision;
- robot base/non-arm links colliding with non-kinematic objects;
- robot non-arm links colliding with non-ground scene objects.

Local code reference:

- `qa_utils.py:263-355`
- `qa_utils.py:985-1124`

This is a good template for your final dataset filter.

### What To Borrow

Borrow:

- cuRobo world updates from live scene meshes.
- stance validation by replacing base DOFs in full robot joint state.
- arm reachability check from candidate base pose.
- attached-object planning while carrying an object.
- episode-level QA with hard/soft metric modes.

Be cautious with:

- using cuRobo for long-distance base navigation. It may work for local
  holonomic base motion, but it is not a map-level planner.
- nonholonomic bases. If the real robot is differential drive, free `x/y/yaw`
  trajectories need post-processing or a base trajectory follower that respects
  nonholonomic constraints.

## EBench / GenManip Pattern

The local EBench tasks in GenManip are useful as a practical Isaac Sim data
generation pipeline, but their mobile motion is mostly scripted.

Useful files:

- `GenManip/configs/tasks/ebench/mobile_manip/...`
- `GenManip/genmanip/extensions/skills/default/move_to/move_to.py`
- `GenManip/genmanip/extensions/skills/default/pick_and_place/pick_and_place.py`
- `GenManip/genmanip/utils/planner/curobo/base.py`
- `GenManip/genmanip/demogen/workflow/demogen.py`

### High-Level Flow

`DemogenWorkflow` initializes scenes, creates a `PlanningRecorder`, executes a
sequence of skills from `task_path`, saves success trajectories, and logs failed
runs.

Local code reference:

- `demogen.py:143-236`
- `demogen.py:300-399`

The key loop:

```text
initialize scene
settle physics
execute skills
if any skill raises planning/execution error -> failed
settle physics
compute goal score
if score == 1 -> save trajectory
else -> failed
```

### Base Motion

`move_to` supports:

- `delta`: apply a relative base delta;
- `align`: align the robot relative to an object or specified position;
- variants `deltav2` / `alignv2` with sign changes.

Local code reference:

- `move_to.py:25-108`

Base movement is executed as many 1 cm increments:

```text
x_step = dx / max(abs(dx), abs(dy)) * 0.01
y_step = dy / max(abs(dx), abs(dy)) * 0.01
delta_move_to(x_step, y_step, yaw_step)
record base_motion
```

Local code reference:

- `move_to.py:134-217`

`pick_and_place` also allows `base_motion_list` inserted before specific arm
targets. These operations are `align` or `delta`, possibly with randomized
ranges.

Local code reference:

- `pick_and_place.py:389-469`
- `pick_and_place.py:505-608`

Example task config:

- `GenManip/configs/tasks/ebench/mobile_manip/test_mini/teacup_to_saucer_teapot_to_tray.yml`

The config has:

```yaml
generation_config:
  action_path:
    mode: manual
    actions:
      - type: pick_and_place
        base_motion_list:
          0:
            - type: align
              x: null
              y: [-0.05, 0.05]
              yaw: null
            - type: delta
              x: 0.2
              y: 0.0
              yaw: 0.0
  planner: curobo
```

### Arm Planning

`pick_and_place` derives target EEF poses, calls `embodiment.plan_pose(...)`, and
then writes the returned joint trajectory as actions.

Local code reference:

- `pick_and_place.py:609-628`

`BaseEmbodiment.plan_pose(...)` converts world-frame target EEF pose to the
robot frame and delegates to the robot-specific planner.

Local code reference:

- `base.py:287-324`

The cuRobo wrapper:

- creates a `MotionPlanner` with self-collision checking, OBB/mesh cache, IK
  seeds, and trajopt seeds;
- extracts obstacles from the current USD stage;
- updates both motion planner and IK solver;
- calls `plan_pose(...)`;
- returns interpolated joint positions.

Local code reference:

- `GenManip/genmanip/utils/planner/curobo/base.py:96-271`

### Filtering

GenManip filters mostly by:

- planner exceptions;
- skill execution exceptions;
- final goal score;
- optional saved failure frames;
- success/failure logs.

Local code reference:

- `demogen.py:344-376`
- `demogen.py:378-399`

This works for scripted generation but misses several dataset-quality metrics
that BEHAVIOR tracks, such as collision counts, velocity/jerk statistics, pauses,
and failed grasps. Those should be added if the goal is a high-quality training
dataset.

### What To Borrow

Borrow:

- skill DAG / skill sequence abstraction;
- split planning and rendering passes;
- HDF5/trajectory recording;
- retry loop with per-task success targets;
- cuRobo arm planning from current USD scene.

Do not rely solely on:

- hard-coded base deltas;
- align rules that assume a fixed table/counter geometry;
- final binary goal score as the only quality filter.

## ManiSkill2 Pattern

ManiSkill2 includes mobile Panda tasks from ManiSkill1-style environments, but
they are less suitable as a general long-horizon mobile manipulation data
generation reference.

Examples:

- `MoveBucket`: samples base position near the bucket center at a random radius
  and orientation.
- `OpenCabinetDoor/Drawer`: samples mobile Panda base around a cabinet.
- `PushChair`: samples object/robot setup around target.

Local references:

- `move_bucket.py:176-198`
- `open_cabinet_door_drawer.py:200-229`
- `push_chair.py:158-185`

This is useful as a simple stance prior:

```text
base_pos = target_center + polar_offset(radius_range, theta_range)
base_yaw = face target + noise
```

However, older ManiSkill2 mobile task code does not show a general navmesh /
long-range mobile navigation pipeline. Demonstration replay filters by success:

- `trajectory/replay_trajectory.py:468-483`

ManiSkill's newer motion-planning docs point to `mplib`, which wraps OMPL-style
sampling-based planners for manipulation. This is valuable for arm trajectory
generation, but not the primary answer for long-range navigation.

## Answers To The Four Design Questions

### 1. How Should Mobile Motion Avoid Collisions? Can cuRobo Do It?

Use two layers.

#### Global / Long-Range Base Collision Avoidance

For long-range moves, use a navigation map:

- navmesh if your simulator supports it;
- 2D occupancy grid from USD/collision geometry;
- A*, Dijkstra, RRT, or Nav2-style planner;
- optionally a local controller for path tracking.

This layer handles:

```text
from current room/counter to target counter/table/cabinet
```

It should produce a base path:

```text
[(x0, y0, yaw0), ..., (xN, yN, yawN)]
```

Collision checks should use:

- inflated obstacles based on robot footprint;
- robot-specific footprint approximation: circle, rectangle, or multiple
  circles/offset points;
- path validation by forward-simulating the base controller;
- optional physics contact checks after replay.

Habitat's `path_is_navigable_given_robot(...)` is a strong reference: it uses a
stricter navmesh radius, shortest path, velocity-control rollout, and footprint
offset collision ratio.

#### Local / Final-Meter Whole-Body Collision Avoidance

Use cuRobo for:

- final stance validation;
- arm reaching from a candidate stance;
- whole-body local motion if base `x/y/yaw` is modeled as active joints;
- carrying an object with attached-object collision representation;
- opening doors/drawers with constrained EEF motion.

cuRobo can plan base `x/y/yaw` and arm joints if the robot model includes them.
The output is a joint trajectory, not primarily an EEF trajectory. The target can
be an EEF pose, base link pose, or multiple link poses.

Recommended split:

```text
Long distance:
  navmesh / occupancy planner

Last 0.5-2.0 meters and manipulation:
  candidate stance sampling + cuRobo validation
```

Do not use cuRobo as the only long-range navigation planner unless scenes are
small, holonomic, and the base is configured as an active planar joint system.

### 2. How To Get The Mobile Goal Position Without Hard-Coding Robot xyzrpy?

Generate robot goal poses from semantic targets.

For `go to stove counter and pick apple`:

```text
semantic target = apple
interaction target = apple grasp EEF pose or apple AABB side / top affordance
candidate base stances = samples around that interaction target
valid stance = navigable + collision-free + arm can reach pre-pick/pick
```

For `go to dining table and place apple in plate`:

```text
semantic target = plate
interaction target = sampled final apple pose relative to plate
place hand pose = derived from apple final pose and grasp transform
candidate base stances = samples around place hand pose / plate AABB
valid stance = navigable + collision-free + arm can reach pre-place/place
```

The task file should specify:

```yaml
skills:
  - type: pick
    object: apple
    source: stove_counter
  - type: place
    object: apple
    target: plate
    relation: inside_or_on_top
```

The generator should compute:

```text
apple pose
apple grasp candidates
pre-pick/pick/post-pick EEF poses
plate/receptacle affordance
sampled apple final pose
pre-place/place/post-place EEF poses
candidate robot base stances for each manipulation phase
```

Candidate stance generation should combine four priors:

1. Navmesh prior:

   ```text
   sample navigable points near target position
   ```

2. AABB / affordance prior:

   ```text
   sample points facing exposed sides of object/receptacle AABB
   avoid sampling behind counters/walls if semantic support surface has a front
   ```

3. Reachability prior:

   ```text
   distance band = robot arm reach radius minus margin
   yaw = face target plus optional offset based on active arm
   ```

4. Scene prior:

   ```text
   same room / same nav island / near target support region / visible target
   ```

Validation should be staged:

```text
for candidate in candidate_base_poses:
  if not on_navmesh(candidate): reject
  if not same_nav_island(current, candidate): reject
  if footprint_collision(candidate): reject
  if target_occluded(candidate, target): reject, optional
  if not curobo_ik(pre_skill_eef, base=candidate): reject
  if not curobo_plan(pre_skill_eef -> skill_eef, base=candidate): reject
  if carrying object and attached collision fails: reject
  score candidate
choose best or random among top-k
```

Candidate scoring can use:

```text
score =
  + navigation path success
  - path length
  - distance outside preferred reach band
  - yaw error to target
  - arm IK condition / joint limit proximity
  - predicted collision margin penalty
  - occlusion penalty
```

### 3. Can Distance and Parameters Be Universal Across Scenes?

The exact numbers should not be universal. The rules can be universal.

Use robot-normalized parameters:

```text
preferred_standoff_min = max(base_radius + safety_margin, arm_min_reach)
preferred_standoff_max = arm_max_reach - grasp_margin
nav_inflation = base_radius + safety_margin
target_visibility_height = camera_height or manipulator shoulder height
sampling_radius = preferred_standoff_max + scene_margin
```

For object/receptacle-specific parameters, derive from geometry:

```text
target_center = object AABB center or affordance point
target_extent = object/receptacle AABB
front_direction = receptacle/cabinet semantic frame if available
side_candidates = visible/exposed AABB side faces
handle_pose = articulated object handle/link pose
```

For manipulation, derive from skill:

```text
pick:
  must reach pre_pick, pick, post_pick

place:
  must reach pre_place, place, post_place while carrying attached object

open_cabinet:
  must reach handle pre-grasp, handle grasp, and a constrained pull arc/line
```

Keep broad defaults but make them auto-scaled:

```yaml
stance_sampling:
  attempts: 200
  top_k: 5
  distance_min: auto  # base radius + 0.1
  distance_max: auto  # arm reach max - 0.1
  yaw_noise: 15deg
  same_room_required: true
  visibility_check: true
  footprint_collision_check: true
  curobo_ik_check: true
  curobo_short_plan_check: true
```

The important point: do not tune one magic distance like `0.7m` for every scene.
Use `0.7m` only as a fallback prior for one robot family.

### 4. How Should Execution-Time Filtering Work?

Use three layers of filtering.

#### Pre-Execution Filtering

Reject before running physics:

- missing semantic target;
- object/receptacle placement inaccessible from navmesh;
- no path to target stance;
- candidate stance footprint collision;
- cuRobo IK failure for required EEF poses;
- cuRobo motion plan failure;
- predicted attached-object collision while carrying.

#### During-Execution Filtering

Record and fail early on:

- base path tracking timeout;
- excessive contact on base/torso;
- arm collision outside allowed contacts;
- object dropped after grasp;
- grasp failed;
- cabinet/drawer joint moved in wrong direction;
- object velocity explosion;
- robot joint limit saturation;
- no progress for too many steps.

#### Post-Execution Filtering

Accept only if:

- final task predicates pass;
- subtask predicates passed in the expected order;
- collision counts below thresholds;
- base path length and episode duration within reasonable limits;
- arm and base velocity/acceleration/jerk below thresholds;
- object not lost or teleported;
- observations are valid and not blank;
- optional: replay from saved states reproduces success.

BEHAVIOR's QA style is a good template:

```text
metric_name::step_metric -> aggregate episode metrics -> hard/soft validation
```

Recommended hard metrics:

```text
task_success == true
no robot self-collision
base/torso non-ground collision count <= threshold
target object not dropped after grasp
episode not timed out
no NaN state/action/observation
replay succeeds
```

Recommended soft metrics:

```text
arm jerk high
base path inefficient
long pause
excessive corrective retries
camera target not visible
near-collision margin too small
```

## Proposed Generic Pipeline

### Inputs

Each task should provide semantic skill specs, not robot poses:

```yaml
task: apple_stove_to_plate
scene: kitchen_dining_001
robot: mobile_dual_arm
skills:
  - type: navigate_for_pick
    object: apple
    source_hint: stove_counter
  - type: pick
    object: apple
    grasp_policy: fixed_or_sampled
  - type: navigate_for_place
    object: apple
    target: plate
    relation: on_top
  - type: place
    object: apple
    target: plate
    relation: on_top
```

The generator owns:

- scene query APIs;
- navmesh / occupancy map;
- object/receptacle affordance extraction;
- base stance sampler;
- cuRobo arm/whole-body planner;
- executor;
- recorder;
- QA filters.

### Stage 0: Scene and Nav Data Preparation

For each scene:

1. Load static geometry and movable objects.
2. Build navmesh or 2D occupancy grid.
3. Inflate obstacles by robot base footprint.
4. Compute nav islands/components.
5. Cache receptacle and support-surface affordances.
6. Cache object AABBs, handles, articulated links, and semantic frames.
7. Optionally precompute reachability maps for common surfaces.

Recommended data:

```text
scene_nav:
  navmesh or occupancy grid
  island_id per navigable point
  room labels if available
  traversability distance transform

robot:
  base footprint
  base_radius / footprint offsets
  arm reach min/max
  camera/eye height
  cuRobo robot config

objects:
  world pose
  AABB / OBB
  support surface
  affordance frame
  target grasp/handle candidates
```

### Stage 1: Task Instance Sampling

Sample object and receptacle states, but reject impossible initial layouts:

```text
for each target object:
  place on valid support
  reject if object is not accessible from navmesh

for each target receptacle:
  reject if receptacle is not accessible from navmesh
```

Borrow Habitat's idea:

```text
at least some target/receptacle points must be near an unoccluded navigable point
```

### Stage 2: Skill Expansion

Convert semantic skills to motion constraints.

For pick:

```text
object pose -> grasp candidates -> pre_pick/pick/post_pick EEF poses
```

For place:

```text
target receptacle -> sampled final object pose -> hand pose from grasp transform
-> pre_place/place/post_place EEF poses
```

For open cabinet/drawer:

```text
handle link pose -> pre_handle/handle_grasp -> constrained pull trajectory
```

For each manipulation skill, define:

```text
required_base_stance_for:
  first required EEF pose, usually pre_pick/pre_place/pre_handle
validation_poses:
  all critical EEF poses in the skill
allowed_contacts:
  gripper-target object, held-object-target receptacle, handle contact, etc.
```

### Stage 3: Candidate Base Stance Sampling

Given a target interaction pose, sample base candidates:

```text
target_point = EEF target position or object/receptacle affordance point
for i in attempts:
  p = sample_navmesh_point_near(target_point, radius_range)
  yaw = face(target_point - p) + yaw_noise + arm_bias
  candidate = (p.x, p.y, yaw)
```

Better candidate distributions:

- polar ring around target;
- target AABB side faces;
- front side of counter/cabinet if semantic frame exists;
- same-room points;
- navmesh nearest visible points;
- previous successful stances in similar scenes.

### Stage 4: Candidate Base Stance Filtering

Fast filters first:

```text
on_navmesh(candidate)
same_nav_island(candidate, current_base)
same_room(candidate, target), if required
base_footprint_free(candidate)
target_visible(candidate, target), optional
path_exists(current_base, candidate)
```

Then robot-aware filters:

```text
set robot base to candidate in cloned/planner state
check whole-body static collision
for each critical EEF pose:
  cuRobo IK with world collision
for short pre-skill motion:
  cuRobo plan_pose
if carrying object:
  attach object to EEF in planner
  collision-check attached object
```

Then score candidates and select one:

```text
valid_candidates.sort(score)
choose best or sample from top-k for diversity
```

### Stage 5: Global Base Path Planning

For the selected stance:

```text
path = plan_base_path(current_base, target_base_stance)
```

Use one of:

- simulator navmesh `PathFinder.find_path`;
- A* on occupancy grid;
- RRT/RRTConnect in SE(2);
- Nav2-like global planner if targeting real robot conventions.

For data generation, a navmesh/A* path is usually enough.

Convert path to executable base actions:

```text
for waypoint in path:
  rotate toward waypoint
  drive/holonomic move to waypoint
final rotate to manipulation yaw
```

For holonomic bases, actions can be:

```text
vx, vy, wz
```

For differential bases:

```text
v, wz
```

If your simulator supports direct base joint position control, still record both:

```text
base target pose trajectory
base velocity/action trajectory
```

The action trajectory is useful for policy learning; the pose trajectory is
useful for debugging and replay.

### Stage 6: Local Whole-Body / Arm Skill Planning

After reaching the stance, re-query current scene state and re-plan the arm:

```text
update cuRobo obstacles
plan current -> pre_pick
plan pre_pick -> pick
close gripper
plan pick -> post_pick with attached object
```

For place:

```text
update cuRobo obstacles
attach held object
plan current -> pre_place
plan pre_place -> place
open gripper
plan place -> post_place
```

For articulated interactions:

```text
plan current -> pre_handle
plan pre_handle -> handle
close gripper / attach handle if needed
execute constrained EEF path for pull/push
validate joint state changed enough
```

Use cuRobo for:

- collision-aware IK;
- pose-to-joint trajectory;
- constrained motion if supported by your wrapper;
- attached-object collision.

Keep the base fixed during most arm planning unless you intentionally want
whole-body local motion. This reduces failure modes and produces cleaner
training data.

### Stage 7: Execution and Recording

Record at every step:

```text
obs:
  rgb/depth/segmentation/proprio
actions:
  base action
  arm action
  gripper action
states:
  robot base pose
  robot joint state
  EEF pose
  object poses
  articulated object qpos
metadata:
  skill id
  subgoal id
  target object id
  target receptacle id
  selected stance
  planner success/failure diagnostics
```

Recommended annotation:

```text
skill_phase:
  nav_to_pick
  pre_pick
  pick
  post_pick
  nav_to_place
  pre_place
  place
  post_place
```

This makes later training easier. Models can learn long-horizon actions while
you can still debug skill-level failures.

### Stage 8: Validation, Replay, and Dataset Acceptance

At the end of every generated episode:

1. Evaluate final task predicates.
2. Evaluate subtask predicates and order.
3. Aggregate collision metrics.
4. Aggregate motion smoothness metrics.
5. Check object-grasp/place stability after settling.
6. Check no timeouts or planner fallbacks exceeded limits.
7. Optionally replay the saved action trajectory from initial state.
8. Save only accepted episodes to training split; keep rejected metadata for
   debugging.

Suggested acceptance policy:

```yaml
hard:
  task_success: true
  replay_success: true
  robot_self_collision_count: 0
  base_non_ground_collision_count: 0
  target_object_dropped_after_grasp: false
  timeout: false
  nan_or_invalid_obs: false
soft:
  arm_jerk_percentile:
    max_warning: ...
  base_path_efficiency:
    max_warning: ...
  near_collision_margin:
    min_warning: ...
  retries_used:
    max_warning: ...
```

## Recommended Architecture

Use a modular generator:

```text
TaskSpec
  semantic skill sequence

SceneQuery
  object pose, AABB, receptacle affordance, handle pose, room label

NavMap
  navmesh/occupancy, path planning, footprint collision

StanceSampler
  target -> candidate base poses

StanceValidator
  nav checks + cuRobo reachability + static collision

BasePlanner
  current base -> target stance path/actions

SkillPlanner
  skill target EEF poses -> cuRobo arm/whole-body trajectories

Executor
  applies actions in sim, records data

QA
  filters/accepts/rejects trajectories
```

Minimal interface sketch:

```python
class MobileManipPipeline:
    def generate_episode(self, task_spec, scene):
        self.scene_query.refresh(scene)
        self.nav_map.build_or_load(scene)

        expanded_skills = self.skill_expander.expand(task_spec, scene)

        for skill in expanded_skills:
            if skill.requires_navigation:
                stance = self.find_stance_for_skill(skill, scene)
                base_traj = self.base_planner.plan(scene.robot.base_pose, stance)
                self.executor.execute_and_record(base_traj, phase=skill.nav_phase)

            arm_traj = self.skill_planner.plan(skill, scene)
            self.executor.execute_and_record(arm_traj, phase=skill.name)

            if not self.online_monitor.skill_ok(skill):
                raise EpisodeRejected(...)

        metrics = self.qa.evaluate(scene, self.recorder)
        if not metrics.accepted:
            raise EpisodeRejected(metrics)

        self.recorder.save()
```

Stance search sketch:

```python
def find_stance_for_skill(skill, scene):
    target_pose = skill.first_critical_eef_pose
    candidates = stance_sampler.sample(
        target_point=target_pose.position,
        target_object=skill.target_object,
        receptacle=skill.target_receptacle,
        attempts=200,
    )

    valid = []
    for cand in candidates:
        if not nav_map.path_exists(scene.robot.base_pose, cand):
            continue
        if nav_map.footprint_collision(cand):
            continue
        if not scene_query.visible_or_unoccluded(cand, skill.interaction_point):
            continue
        if not curobo.static_collision_free(robot_q_with_base(cand)):
            continue
        if not curobo.can_reach(skill.critical_eef_poses, base_pose=cand):
            continue
        valid.append(cand)

    if not valid:
        raise NoFeasibleStance(skill)
    return choose_top_k(valid, score_fn=stance_score)
```

## Recommended Strategy For Your Current Setup

Given that your arm PnP generation is already clear, implement mobile support in
this order:

1. Add a `NavMap` abstraction.
   - Start with 2D occupancy or navmesh.
   - Inflate obstacles by base footprint.
   - Provide `sample_near`, `path_exists`, `plan_path`, and
     `footprint_collision`.

2. Add a `StanceSampler`.
   - Inputs: target object/receptacle/EEF pose.
   - Outputs: candidate base `xyyaw`.
   - Use polar/AABB/front-side priors, not task-specific hard-coded poses.

3. Add a `StanceValidator`.
   - Fast nav checks.
   - Static base collision.
   - cuRobo IK and short plan for critical EEF poses.
   - Attached-object validation for place/navigation while carrying.

4. Add `NavigateSkill`.
   - Takes semantic target and next manipulation skill.
   - Finds stance.
   - Plans base path.
   - Executes base actions.
   - Records selected stance and path.

5. Keep PnP skill mostly as-is.
   - Re-plan after navigation using actual final base state.
   - Use cuRobo for arm motion.

6. Add QA acceptance.
   - Port BEHAVIOR-like collision and motion metrics.
   - Always replay/settle before accepting data.

## Concrete Recommendation On cuRobo Usage

Use cuRobo for:

- arm collision avoidance;
- stance reachability checks;
- short local whole-body refinement;
- moving while holding an object if the attached object is represented;
- constrained handle motions.

Use a navmesh/A*/occupancy planner for:

- room-to-room or counter-to-table navigation;
- gross base collision avoidance;
- long base path generation;
- nonholonomic path constraints, if relevant.

Do not let cuRobo be the only mechanism for long-distance navigation unless the
environment is small and the base is holonomic.

## Open Implementation Decisions

Before coding the full pipeline, decide:

- Is the base holonomic or differential?
- Does the simulator expose a navmesh? If not, should we build occupancy from
  USD collision meshes?
- Should data actions be base velocity commands, base pose deltas, or absolute
  base `xyyaw` targets?
- Should navigation while holding objects include attached-object collision in
  the base planner, or only in local validation?
- Should failed generated attempts be saved as negative data or only as debug
  traces?

## Suggested Default Acceptance Thresholds

Initial conservative defaults:

```yaml
generation:
  max_episode_attempts: 100
  max_stance_attempts_per_skill: 200
  max_nav_path_length_ratio: 3.0
  max_base_collision_count: 0
  max_robot_self_collision_count: 0
  max_arm_world_collision_count: 0
  max_object_drop_count: 0
  require_replay_success: true

stance:
  require_same_nav_island: true
  require_visibility: true
  require_curobo_ik_for_all_critical_poses: true
  require_curobo_plan_to_first_pose: true
  top_k_randomization: 5

navigation:
  obstacle_inflation: robot_base_radius + 0.05
  waypoint_pos_tolerance: 0.05
  final_pos_tolerance: 0.08
  final_yaw_tolerance_deg: 10

manipulation:
  curobo_collision_activation_distance: 0.005_to_0.02
  attached_object_collision: true
  settle_steps_after_grasp: 10_to_30
  settle_steps_after_place: 30_to_50
```

Tune these per robot, but keep the same structure across scenes.

## Final Design Summary

The general mobile manipulation data generator should be a semantic-to-geometric
compiler:

```text
Task language:
  "take apple from stove counter to plate on dining table"

Semantic expansion:
  target object = apple
  source support = stove counter
  destination receptacle = plate

Geometric expansion:
  pick EEF poses
  place object pose
  place EEF poses

Stance planning:
  sample base poses near apple and plate
  validate with navmesh, footprint, visibility, cuRobo reachability

Motion planning:
  navmesh/A* base path for long movement
  cuRobo arm/whole-body for local manipulation

Execution:
  simulate, record actions/states/observations

Filtering:
  task predicates + collision + smoothness + replay
```

This structure is more robust than asking task files for robot `xyzrpy`, and it
is more scalable than writing per-scene base offsets. It combines the strongest
parts of Habitat's navmesh accessibility, OmniGibson's cuRobo stance validation,
GenManip's skill/recording workflow, and BEHAVIOR's QA filtering.

---
name: lift2-push-contact-tasks
description: Candidate patterns for Lift2 push, slide, wipe, press, and other contact tasks.
upstream_source: .claude/libero/evosearch/skills/push-contact-tasks.md
---

# Lift2 Push And Contact Task Patterns

This is the Lift2 adaptation of the upstream non-prehensile candidate skill.
It retains collision-corridor, contact-geometry, blocking-diagnosis, and
reconfiguration mechanics while using only task-selected project Tools.

## 1. Analyze The Approach Corridor First

The intuitive standoff ray opposite the desired object motion may pass through
clutter, shelving, the mobile base, the other arm, or the target receptacle.
Before writing candidates, use allowed development observations and artifacts
to document at least one collision-reduced approach corridor.

When a lateral sweep at contact height is blocked, test a vertical approach:

```python
# Pseudocode; only legal when move_hand is selected for the task.
above_contact = (contact_xyz + np.array([0.0, 0.0, clearance]), quat_xyzw)
at_contact = (contact_xyz, quat_xyzw)
assert move_hand(above_contact, arm=arm)
assert move_hand(at_contact, arm=arm)
assert move_hand((arm_target_xyz, quat_xyzw), arm=arm)
```

Do not copy coordinates from another task or held-out instance. Derive contact,
clearance, and target poses from the current task's selected perception/state
Tools and document the frame/quaternion convention.

## 2. Arm Target Is Not Object Target

The TCP contacts an object surface, so the object center is offset from the TCP
by object extent, contact geometry, and compression. Each candidate must state
its object-motion model explicitly:

```text
desired object displacement
  -> normalized push direction
  -> selected contact point on the object
  -> TCP terminal point behind the desired object center
  -> public post-motion verification
```

For a roughly circular footprint, the upstream radius-offset relation is a
useful hypothesis, not hidden truth:

```python
tcp_terminal_xy = desired_object_xy - push_direction_xy * estimated_radius
```

Estimate extent only through selected project perception Tools. A short desired
object displacement must not be implemented as interpolation toward a distant
landmark that overshoots the goal.

## 3. Detect Physical Blocking From Public Evidence

A successful IK result is not proof that execution reached the target. Use the
earliest applicable evidence:

- boolean/structured return from the motion Tool;
- Agent Evidence operation target, reached status, terminal position/orientation error, and
  start/final TCP state;
- `get_current_eef_pose` after motion when selected;
- before/after segmentation, pose, or saved-observation artifacts when selected;
- absence of expected object displacement despite nominal motion completion;
- consistent elapsed-time anomalies across the same development IDs.

Actors may inspect run artifacts after a development replay. Generated code
must not read private simulator state or assume a particular debug file exists
in `fast` mode.

## 4. When Blocking Is Detected

When a contact approach is blocked, create candidates that change a structural
hypothesis rather than only scalar offsets:

Read the blocked target and relevant technique files to identify the obstacle.
Change the approach direction or arm configuration; consider vertical descent
instead of a contact-height sweep, the Lift2-valid reconfiguration described in
wrist-rotation-blocking.md, or a two-phase movement that first clears the obstacle.
These are hypotheses to select from the evidence, not a checklist of candidates
that must be generated for every task.

Do not mark an approach family eliminated until at least one relevant
reconfiguration has been tested or the Agent Evidence operation record proves the public API cannot
reach it. Record every tested corridor and counterexample in `task_analysis.md`.

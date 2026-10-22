---
name: lift2-wrist-rotation-blocking
description: Reconfigure a Lift2 arm when IK succeeds but arm-body geometry blocks the commanded TCP motion.
upstream_source: .claude/libero/evosearch/skills/wrist-rotation-blocking.md
---

# Lift2 Wrist And Arm-Body Blocking

This module preserves the upstream EvoSearch requirement to test an arm
reconfiguration before declaring a geometrically sensible approach impossible.
The original Franka-specific `j[6] += pi/2` recipe is not copied: Lift2 has two
6-DoF arms in one 20D articulation vector, and changing one joint does not by
itself guarantee that the TCP pose is preserved.

## Symptom

Suspect arm-body blocking when:

- `solve_ik` succeeds but `move_to_joint_positions` returns false;
- `move_hand` reports planner/execution failure for a reachable-looking TCP;
- Agent Evidence operation state shows final TCP differs materially from its target, especially in Z;
- the gripper path appears clear but a forearm, wrist base, other arm, mobile
  base, shelf, wall, or clutter occupies the approach corridor;
- the object remains uncontacted after nominal approach motion.

Separate these signals from a wrong object pose, wrong quaternion order,
unavailable planner, or gripper-tip collision before generating candidates.

## Reconfiguration Candidates

There is no demonstrated Lift2 equivalent of adding pi/2 to the Franka's j[6]
while preserving its TCP pose. Use the public Lift2 IK/motion interface to test
a different valid wrist/TCP orientation for the blocked contact position, and
verify the actual resulting pose. Do not treat this adaptation as a proven fix.
If using a documented alternative full 20D joint target, preserve the base,
other arm and gripper entries, account for any shared-lift change, and respect
joint order and limits. Never reuse the original Franka joint index.

Any direct-joint candidate must be a falsifiable alternative configuration,
not an assertion that a wrist delta preserves TCP pose. Reject it if the
resulting public trace shows pose drift or joint-execution failure.

## When Not To Use It

- the Agent Evidence operation record says perception/frame/quaternion input is wrong;
- the obstacle is directly in the gripper/TCP path;
- the task's Tool allow-list does not include the required state/motion Tools;
- the only supporting evidence came from validation or held-out evaluation.

## Cross-Reference Rule

When development trace evidence shows successful IK followed by blocked or
off-target execution, add the approach to `task_analysis.md` under
`Blocked, untested reconfiguration`. Before eliminating it, test one relevant
candidate above and record the exact instance, target, Tool return, terminal
error, and artifact paths. Only development evidence may influence the next
candidate generation.

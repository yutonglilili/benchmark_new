---
name: lift2-motion-efficiency
description: Preserve the upstream EvoSearch motion-budget discipline with project Lift2 tools.
upstream_source: .claude/libero/evosearch/skills/motion-efficiency.md
---

# Lift2 Motion Efficiency Patterns

Every project robot-motion Tool is synchronous from the generated program's
point of view. Excessive `move_hand`, `move_to_joint_positions`, navigation,
lift, or gripper calls consume simulator and Actor budgets and create more
failure surfaces. Candidate efficiency must therefore be measured from the
run-local Agent Evidence operation index, not inferred from source line count
or stdout.

## Reference Arm-Motion Budget

Retain the upstream starting discipline for ordinary pick/transport/place
candidates unless the approved task analysis justifies another fixed budget:

| Phase | Target blocking arm motions |
|---|---:|
| Pre-grasp approach | 1 |
| Grasp descent or structured `grasp_object` | 1 |
| Lift | 1 |
| Transport | 2–3 |
| Placement descent | 1–2 |
| Total | no more than 10 |

Count a structured Tool such as `grasp_object` as one public call while still
reading its internal phase trace when diagnosing failure. Do not compare its
cost as though it were identical to a single joint command.

## Anti-Patterns

- Fine-grained Cartesian or joint waypoint loops in which every iteration is
  a full blocking call.
- Long grasp retries that repeat the same pose hypothesis without new
  perception or trace evidence.
- Many tiny placement descents when two well-separated, verified poses express
  the same hypothesis.
- Repeated navigation or lift changes used to compensate for an unexamined
  frame or reachability error.
- Calling Tools absent from the task allow-list merely to collect more state.

## Preferred Candidate Structure

1. Localize and choose an arm before motion.
2. Use one collision-aware `move_hand` for each meaningful Cartesian stage, or
   one complete `solve_ik`/`move_to_joint_positions` pair when the task exposes
   those Tools and the candidate specifically tests direct joint execution.
3. Re-observe only at decision boundaries or after a failed/reached-status
   signal; do not poll in an unbounded loop.
4. Cap every retry loop in source and record what evidence permits the retry.
5. Verify success using the task's public observations/Tool returns, never
   hidden environment state.

## EvoSearch Use

For every iteration, record per candidate:

- total public Tool calls and blocking motion calls;
- repeated calls with equivalent targets;
- success/failure phase and elapsed time;
- whether reducing calls changes the hypothesis rather than only formatting.

Efficiency is a secondary analysis signal. Do not override the frozen
leaderboard/winner rule or choose an incomplete candidate because it is fast.
When performance is otherwise tied under the approved protocol, preserve the
upstream preference for the candidate that proves the task with fewer blocking
motions.

"""Lift2 arm-motion tools aligned to the frozen public behavior contract.

Cartesian TCP planning checks robot self-collision and joint limits, not external
scene obstacles. IK and full-joint
motion remain independent direct-control capabilities by contract.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def solve_ik(
    ctx: ToolContext,
    position: np.ndarray,
    quaternion_wxyz: np.ndarray,
    arm: int = 0,
    offset_translation: np.ndarray | tuple[float, float, float] = (0.0, 0.0, 0.0),
    include_lift: bool = True,
) -> np.ndarray:
    return ctx.motion.solve_ik(
        position,
        quaternion_wxyz,
        arm,
        offset_translation,
        include_lift,
    )


def move_to_joint_positions(
    ctx: ToolContext,
    target_joint_positions: np.ndarray,
    max_steps: int = 20,
    settle_steps: int = 10,
) -> bool:
    """Execute joint4 and arm entries from a complete 20D IK target.

    Base and gripper entries are state placeholders and remain under their
    dedicated navigation and gripper tools. The gripper command is preserved;
    neither contact force nor continued object holding is guaranteed.
    """
    return bool(
        ctx.motion.move_to_joint_positions(
            target_joint_positions, max_steps=max_steps, settle_steps=settle_steps
        )
    )


def goto_home_joint_position(
    ctx: ToolContext, arm: int = 0, max_steps: int = 300, settle_steps: int = 10
) -> bool:
    """Return the selected Lift2 arm to its configured initial joint pose."""
    return bool(
        ctx.motion.goto_home_joint_position(
            arm=arm, max_steps=max_steps, settle_steps=settle_steps
        )
    )


def move_hand(
    ctx: ToolContext,
    target_pose: tuple[np.ndarray, np.ndarray],
    arm: int = 0,
    allow_lift: bool = True,
) -> bool:
    """Plan and execute one world-frame XYZ/XYZW TCP target."""

    success = bool(ctx.motion.move_hand(target_pose, arm, allow_lift))
    ctx.runtime.settle_robot()
    return success


def lift_arm(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.motion.lift_arm(arm))


DEFINITIONS = (
    definition(
        "lift2.solve_ik@1",
        solve_ik,
        summary=(
            "Solve one arm IK with current-state warm start and deterministic "
            "multi-start recovery, then return a complete 20D target. This is "
            "a read-only IK query: it does not plan a trajectory or move the robot. "
            "include_lift=True jointly solves the selected arm and joint4 while "
            "keeping the mobile base fixed."
        ),
        side_effect="read",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.solve_ik",
        required_capabilities=("lift2_ik",),
    ),
    definition(
        "lift2.move_to_joint_positions@1",
        move_to_joint_positions,
        summary=(
            "Directly execute the lift and arm entries of a complete 20D Lift2 "
            "joint target. Wheel changes are rejected and finger entries ignored. "
            "True reports joint-target completion within tolerance, not a "
            "collision-free path or continued object holding."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_to_joint_positions",
        required_capabilities=("joint_execution",),
    ),
    definition(
        "lift2.goto_home_joint_position@1",
        goto_home_joint_position,
        summary=(
            "Return the selected Lift2 arm to its configured initial joint pose. "
            "Base joints, shared lift, the other arm, and grippers are preserved."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.goto_home_joint_position",
        extension=True,
        required_capabilities=("joint_execution",),
    ),
    definition(
        "lift2.move_hand@1",
        move_hand,
        summary=(
            "Collision-aware motion to a world XYZ/XYZW TCP target. By default "
            "CuRobo may coordinate joint4 with the selected arm while the base "
            "and other arm remain fixed; set allow_lift=False to lock joint4. "
            "Collision checks cover robot self-collision and joint limits only; "
            "external scene obstacles are ignored. True reports motion completion, "
            "not object retention or task success."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_hand",
        required_capabilities=("curobo_arm_planner", "trajectory_execution"),
        timeout_s=60.0,
    ),
    definition(
        "lift2.lift_arm@1",
        lift_arm,
        summary=(
            "Attempt a 10 cm TCP lift along robot-base +Z, preserving orientation: "
            "use joint4 travel first, then fixed-lift CuRobo arm c-space planning "
            "for any remainder. True reports robot-motion completion, not object "
            "elevation or stable holding; external scene obstacles are not checked "
            "by the arm planner."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.lift_arm",
        required_capabilities=(
            "base_state",
            "curobo_arm_planner",
            "tcp_state",
            "trajectory_execution",
        ),
        timeout_s=60.0,
    ),
)

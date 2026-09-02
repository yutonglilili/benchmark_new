"""Lift2 arm-motion tools aligned to the frozen public behavior contract.

Cartesian TCP motion delegates to collision-aware planning. IK and full-joint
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
    offset_translation: np.ndarray = np.array([0.02, 0.0, -0.05]),
) -> np.ndarray:
    return ctx.motion.solve_ik(position, quaternion_wxyz, arm, offset_translation)


def move_to_joint_positions(
    ctx: ToolContext,
    target_joint_positions: np.ndarray,
    max_steps: int = 20,
    settle_steps: int = 10,
) -> bool:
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
    ctx: ToolContext, target_pose: tuple[np.ndarray, np.ndarray], arm: int = 0
) -> bool:
    """Plan and execute one world-frame XYZ/XYZW TCP target."""

    success = bool(ctx.motion.move_hand(target_pose, arm))
    ctx.runtime.settle_robot()
    return success


def lift_arm(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.motion.lift_arm(arm))


DEFINITIONS = (
    definition(
        "lift2.solve_ik@1",
        solve_ik,
        summary="Solve one arm IK and return a complete 20D target.",
        side_effect="read",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.solve_ik",
        required_capabilities=("lift2_ik",),
    ),
    definition(
        "lift2.move_to_joint_positions@1",
        move_to_joint_positions,
        summary="Directly execute a complete Lift2 joint target.",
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
        summary="Collision-aware motion to a world XYZ/XYZW TCP target.",
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_hand",
        required_capabilities=("curobo_arm_planner", "trajectory_execution"),
        timeout_s=60.0,
    ),
    definition(
        "lift2.lift_arm@1",
        lift_arm,
        summary=(
            "Lift the selected TCP 10 cm along robot-base +Z with CuRobo while "
            "preserving its orientation."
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

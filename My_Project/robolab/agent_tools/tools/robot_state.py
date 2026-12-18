"""Lift2 robot-state queries."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def get_current_joint_positions(ctx: ToolContext) -> np.ndarray:
    return ctx.motion.get_current_joint_positions()


def get_robot_relative_eef_pose(
    ctx: ToolContext, arm: int = 0, *, reference: str = "eef"
) -> tuple[np.ndarray, np.ndarray]:
    return ctx.motion.get_robot_relative_eef_pose(arm, reference=reference)


DEFINITIONS = (
    definition(
        "lift2.get_current_joint_positions@1",
        get_current_joint_positions,
        summary=(
            "Return 20 measured positions in fixed order: wheel joint1/2/3 [0:3] rad, lift joint4 [3] "
            "m, left_joint11..16 [4:10] and right_joint21..26 [10:16] rad, left_joint17/18 [16:18] "
            "and right_joint27/28 [18:20] m per finger (0 closed, 0.044 open)."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_current_joint_positions",
        required_capabilities=("joint_state",),
    ),
    definition(
        "lift2.get_robot_relative_eef_pose@1",
        get_robot_relative_eef_pose,
        summary=(
            "Return base-frame (XYZ, XYZW). Default reference='eef' reads the wrist flange "
            "(left_link16/right_link26). Use reference='tcp' for the gripper center, 0.145 m "
            "along flange +X with the same rotation. Use TCP for move_hand, solve_ik and grasp_object."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_robot_relative_eef_pose",
        required_capabilities=("tcp_state",),
    ),
)

"""Lift2 robot-state queries."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def get_current_joint_positions(ctx: ToolContext) -> np.ndarray:
    return ctx.motion.get_current_joint_positions()


def get_current_eef_pose(
    ctx: ToolContext, arm: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    return ctx.motion.get_current_eef_pose(arm)


def get_robot_relative_eef_pose(
    ctx: ToolContext, arm: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    return ctx.motion.get_robot_relative_eef_pose(arm)


DEFINITIONS = (
    definition(
        "lift2.get_current_joint_positions@1",
        get_current_joint_positions,
        summary="Return the complete fixed-order 20D Lift2 joint state.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_current_joint_positions",
        required_capabilities=("joint_state",),
    ),
    definition(
        "lift2.get_current_eef_pose@1",
        get_current_eef_pose,
        summary="Return selected TCP world XYZ and XYZW quaternion.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_current_eef_pose",
        required_capabilities=("tcp_state",),
    ),
    definition(
        "lift2.get_robot_relative_eef_pose@1",
        get_robot_relative_eef_pose,
        summary="Return selected base-relative TCP XYZ and XYZW quaternion.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_robot_relative_eef_pose",
        required_capabilities=("tcp_state",),
    ),
)

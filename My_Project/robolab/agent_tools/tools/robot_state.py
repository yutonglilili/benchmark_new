"""Lift2 robot-state queries."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import ToolDescription, definition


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
        summary=ToolDescription(
            use="Read measured joints before editing a target or comparing finger travel.",
            output=(
                "NumPy vector (20,). Wheels joint1–3 [0:3] rad, lift joint4 [3] m, "
                "left_joint11–16 [4:10] and right_joint21–26 [10:16] rad, left_joint17–18 "
                "[16:18] and right_joint27–28 [18:20] m per finger (0 closed, 0.044 open)."
            ),
            steps=(
                "Read joint positions and reorder by name. Finger travel alone cannot confirm "
                "holding."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_current_joint_positions",
        required_capabilities=("joint_state",),
    ),
    definition(
        "lift2.get_robot_relative_eef_pose@1",
        get_robot_relative_eef_pose,
        summary=ToolDescription(
            use=(
                "Read the wrist flange (EEF) or gripper center (TCP) before defining an arm "
                "target."
            ),
            inputs={
                "arm": "0 for left or 1 for right.",
                "reference": (
                    "'eef' selects the flange. Use 'tcp' for move_hand, grasp_object and "
                    "solve_ik."
                ),
            },
            output=(
                "Tuple (XYZ metres, XYZW quaternion) in the current base. Reorder to WXYZ for "
                "solve_ik."
            ),
            steps=(
                "Read the selected frame relative to the base. TCP is 0.145 m along flange-local "
                "+X with the same rotation."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_robot_relative_eef_pose",
        required_capabilities=("tcp_state",),
    ),
)

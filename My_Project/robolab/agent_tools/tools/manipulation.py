"""Lift2 grasp and gripper tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def grasp_object(
    ctx: ToolContext,
    pregrasp_pose: tuple[np.ndarray, np.ndarray],
    grasp_pose: tuple[np.ndarray, np.ndarray],
    object_name: str,
    arm: int = 0,
) -> bool | None:
    result = ctx.manipulation.grasp_object(
        pregrasp_pose, grasp_pose, object_name, arm
    )
    return result


def open_gripper(ctx: ToolContext, arm: int = 0) -> None:
    ctx.manipulation.open_gripper(arm)


def close_gripper(ctx: ToolContext, arm: int = 0) -> None:
    ctx.manipulation.close_gripper(arm)


def check_object_in_hand(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.manipulation.check_object_in_hand(arm))


DEFINITIONS = (
    definition(
        "lift2.grasp_object@1",
        grasp_object,
        summary=(
            "Execute one explicitly selected pregrasp/grasp pose pair with the "
            "selected arm: open the gripper, move to pregrasp, move to grasp, "
            "close the gripper, then automatically perform a collision-aware "
            "CuRobo post-grasp lift of 10 cm along robot-base +Z while preserving "
            "TCP orientation. After this call the TCP is already at the lifted "
            "post-grasp pose; when check_object_in_hand(arm) is True, proceed "
            "directly to transport or placement rather than calling lift_arm() "
            "again unless additional clearance is explicitly required. Return "
            "False only when an input pose is missing; otherwise return None. "
            "Use check_object_in_hand(arm) to verify that an object is retained."
        ),
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#grasp_object",
        required_capabilities=("lift2_ik", "joint_execution", "gripper"),
    ),
    definition(
        "lift2.open_gripper@1",
        open_gripper,
        summary="Open the selected gripper.",
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#open_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.close_gripper@1",
        close_gripper,
        summary="Close the selected gripper.",
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#close_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.check_object_in_hand@1",
        check_object_in_hand,
        summary="Return whether the selected gripper holds an object.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#check_object_in_hand",
        required_capabilities=("contact_state",),
    ),
)

"""Lift2 grasp and gripper tools."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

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
) -> dict[str, Any]:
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
            "post-grasp lift of 10 cm along robot-base +Z while preserving TCP "
            "orientation. Return a result dictionary containing success, phase "
            "flags, object_name, failure_phase, and failure_code. success is "
            "True only when pregrasp and grasp are reached, bilateral contact "
            "is detected at grasp and after lift, and the post-grasp lift reaches "
            "its target. Contact alone does not prove that the object was lifted. "
            "When success is False, do not transport or place the object; inspect "
            "failure_phase and failure_code."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.grasp_object",
        required_capabilities=("lift2_ik", "joint_execution", "gripper"),
    ),
    definition(
        "lift2.open_gripper@1",
        open_gripper,
        summary="Open the selected gripper.",
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.open_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.close_gripper@1",
        close_gripper,
        summary="Close the selected gripper.",
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.close_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.check_object_in_hand@1",
        check_object_in_hand,
        summary=(
            "Read the current gripper contact sensors and return whether both "
            "fingers currently contact the same object. This is a fresh check "
            "and does not use a previous contact result; it returns only a "
            "boolean and does not identify the object. Contact does not prove "
            "that the object has been lifted from a surface."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.check_object_in_hand",
        required_capabilities=("contact_state",),
    ),
)

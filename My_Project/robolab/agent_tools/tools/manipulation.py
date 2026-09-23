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


def close_gripper(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.manipulation.close_gripper(arm))


def check_object_in_hand(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.manipulation.check_object_in_hand(arm))


DEFINITIONS = (
    definition(
        "lift2.grasp_object@1",
        grasp_object,
        summary=(
            "Execute one explicitly selected pregrasp/grasp pose pair with the "
            "selected arm: open the gripper, use CuRobo with joint4 enabled to "
            "move to pregrasp, use fixed-lift IK for the short grasp approach, "
            "close the gripper, then automatically lift 10 cm along robot-base "
            "+Z using joint4 first so the closed arm configuration stays fixed; "
            "any distance beyond joint4 travel uses an exact CuRobo c-space "
            "arm plan. Return a result dictionary containing success, phase "
            "flags, object_name, failure_phase, and failure_code. success is "
            "True only when pregrasp and grasp are reached, target contact is "
            "retained after the post-grasp lift, and that lift reaches its target. "
            "When success is False, do not transport or place the object; inspect "
            "failure_phase and failure_code."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.grasp_object",
        required_capabilities=(
            "lift2_ik",
            "joint_execution",
            "curobo_arm_planner",
            "trajectory_execution",
            "gripper",
        ),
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
        summary=(
            "Close the selected gripper and return whether closure produced "
            "a stable valid contact (or reached the empty closed position); "
            "false means the contact was released as invalid."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.close_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.check_object_in_hand@1",
        check_object_in_hand,
        summary=(
            "Return whether the selected gripper is commanded closed and has "
            "an active verified grasp hold or current contact with a task object "
            "on at least one finger. Queries current state; contact alone does "
            "not prove stable holding or a successful lift."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.check_object_in_hand",
        required_capabilities=("contact_state",),
    ),
)

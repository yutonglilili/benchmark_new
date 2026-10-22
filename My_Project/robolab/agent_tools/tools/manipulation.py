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
            "any distance beyond joint4 travel uses a CuRobo c-space "
            "arm plan. Return a result dictionary containing success, phase "
            "flags, object_name, failure_phase, and failure_code. success is "
            "True when pregrasp, grasp and lift motion criteria are met and the "
            "post-lift sample reports finger contact with a task object. "
            "This does not verify bilateral contact, the same object before/after "
            "lifting, object elevation, semantic identity or continued holding. "
            "object_retained aliases that contact sample; gripper_closed reports "
            "the close command, not measured finger closure. No synthetic attachment "
            "is created. The input object_name is a descriptive label; the returned "
            "name can instead be a contacted object's runtime identifier. "
            "Inspect phase flags, failure_phase/failure_code and subsequent public "
            "observations when deciding how to continue or recover."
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
        summary=(
            "Command the selected gripper open for a bounded control interval. "
            "When its prior command and measured aperture are already fully "
            "open, maintain opening and confirm it over three control steps; "
            "otherwise use the normal interval of up to 32 steps. "
            "Returns None, without confirming measured opening or object release."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.open_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.close_gripper@1",
        close_gripper,
        summary=(
            "Command the selected gripper closed. Return True when current "
            "contact with a task object is detected or both fingers reach the "
            "empty closed position. This does not prove bilateral contact, "
            "stable holding or target identity. False means neither condition "
            "was observed; the close command remains active. Verify grasp "
            "retention during subsequent motion using public feedback."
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
            "runtime retention bookkeeping or currently detected contact with a "
            "task object on at least one finger. The formal grasp_object path "
            "creates no retention attachment. True does not verify semantic "
            "identity, bilateral contact, stable holding or successful lifting; "
            "False means the reported condition is absent, not proof of an empty hand."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.check_object_in_hand",
        required_capabilities=("contact_state",),
    ),
)

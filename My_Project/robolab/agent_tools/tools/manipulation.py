"""Lift2 grasp and gripper tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def grasp_object(
    ctx: ToolContext,
    grasp_pose: tuple[np.ndarray, np.ndarray],
    *,
    arm: int = 0,
    pregrasp_pose: tuple[np.ndarray, np.ndarray] | None = None,
    lift_height_m: float = 0.10,
    approach_offset: tuple[float, float, float, float, float, float] | None = None,
    planning_scope: str = "upper_body",
) -> bool:
    return ctx.manipulation.grasp_object(
        grasp_pose, arm=arm, pregrasp_pose=pregrasp_pose, lift_height_m=lift_height_m,
        approach_offset=approach_offset, planning_scope=planning_scope,
    )


def open_gripper(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.manipulation.open_gripper(arm))


def close_gripper(ctx: ToolContext, arm: int = 0) -> bool:
    return bool(ctx.manipulation.close_gripper(arm))


DEFINITIONS = (
    definition(
        "lift2.grasp_object@1",
        grasp_object,
        summary=(
            "Supply the gripper-center TCP grasp_pose=(XYZ, XYZW) in the current base and optionally "
            "a TCP pregrasp_pose. Default pregrasp offset is -0.06 m along TCP X. Alternatively use "
            "approach_offset=(dx,dy,dz,roll,pitch,yaw) in base axes, metres and radians, applied to "
            "the grasp. Open, plan to pregrasp, approach, close and lift by lift_height_m (0.10 by "
            "default, 0 skips). planning_scope selects pregrasp: 'arm' fixes lift, 'upper_body' "
            "allows lift, 'whole_body' can move base and both arms. Approach and lift use "
            "fixed-carriage IK. CuRobo checks self-collision only. True means every requested motion "
            "completed. False stops at the first unsuccessful motion. Invalid inputs and execution "
            "errors raise. Verify the object visually."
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
            "Command full opening and keep it active. True when both fingers open within 0.5 mm of "
            "target. False on timeout (2 s simulated at default speed) or interruption. Invalid arm or runtime errors "
            "raise exceptions."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.open_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.close_gripper@1",
        close_gripper,
        summary=(
            "Command full closure and keep it active. True when closed or the aperture stabilizes, "
            "even if obstructed. False on timeout (2 s simulated at default speed) or interruption. This does not "
            "verify a grasp. Invalid arm or runtime errors raise exceptions."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.close_gripper",
        required_capabilities=("gripper",),
    ),
)

"""Lift2 grasp and gripper tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import ToolDescription, definition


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
        summary=ToolDescription(
            use="Execute one grasp sequence at a chosen gripper-center (TCP) pose.",
            inputs={
                "grasp_pose": (
                    "Pair (XYZ metres, XYZW unit quaternion) in the current base at call "
                    "time."
                ),
                "arm": "0 for left or 1 for right.",
                "pregrasp_pose": (
                    "TCP pose in the same format. By default retreat 0.06 m along TCP "
                    "−X with unchanged orientation."
                ),
                "lift_height_m": "Nonnegative post-grasp rise in metres. Zero skips it.",
                "approach_offset": (
                    "Instead of pregrasp_pose, add (dx, dy, dz, roll, pitch, yaw) "
                    "to the grasp in base axes, metres and radians. Rotation is Rz "
                    "@ Ry @ Rx @ R_grasp."
                ),
                "planning_scope": (
                    "Pregrasp only. 'arm' fixes lift, 'upper_body' allows lift, "
                    "'whole_body' allows base, lift and both arms."
                ),
            },
            output=(
                "Bool. True when every requested motion completes. False stops at the first "
                "failed motion. Invalid inputs and execution errors can raise. Verify pickup "
                "separately."
            ),
            steps=(
                "Open, plan to pregrasp, approach, close and optionally lift. CuRobo checks "
                "self-collision and limits only. Reproject after base motion. Approach and lift "
                "use fixed-platform arm IK."
            ),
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
        summary=ToolDescription(
            use="Open one gripper fully to prepare for grasping or release an object.",
            inputs={
                "arm": "0 for left or 1 for right.",
            },
            output=(
                "Bool. True when both fingers are within 0.5 mm of full opening. Timeout or "
                "interruption returns False. Invalid arm or runtime errors raise."
            ),
            steps=(
                "Command 0.044 m per finger and sample travel every three control steps for up "
                "to 2 simulated seconds at default speed. Keep the target active until another "
                "command or reset."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.open_gripper",
        required_capabilities=("gripper",),
    ),
    definition(
        "lift2.close_gripper@1",
        close_gripper,
        summary=ToolDescription(
            use="Close one gripper and maintain the closing command during later motions.",
            inputs={
                "arm": "0 for left or 1 for right.",
            },
            output=(
                "Bool. True when closed within 0.5 mm per finger or when travel stabilizes, "
                "even if blocked. Timeout or interruption returns False. This cannot verify a "
                "grasp."
            ),
            steps=(
                "Drive toward zero and sample every three control steps for up to 2 simulated "
                "seconds at default speed. Two successive changes below 0.25 mm in summed travel "
                "count as stable. Keep closing until commanded otherwise or reset."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.close_gripper",
        required_capabilities=("gripper",),
    ),
)

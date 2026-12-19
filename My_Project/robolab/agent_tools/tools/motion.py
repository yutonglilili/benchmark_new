"""Lift2 arm-motion tools aligned to the frozen public behavior contract.

Cartesian TCP planning checks robot self-collision and joint limits, not external
scene obstacles. IK and full-joint
motion remain independent direct-control capabilities by contract.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import ToolDescription, definition


def solve_ik(
    ctx: ToolContext,
    position: np.ndarray,
    quaternion_wxyz: np.ndarray,
    arm: int = 0,
    offset_translation: np.ndarray | tuple[float, float, float] = (0.0, 0.0, 0.0),
    include_lift: bool = True,
) -> np.ndarray:
    return ctx.motion.solve_ik(
        position,
        quaternion_wxyz,
        arm,
        offset_translation,
        include_lift,
    )


def move_to_joint_positions(
    ctx: ToolContext,
    target_joint_positions: np.ndarray,
    max_steps: int = 20,
    settle_steps: int = 10,
) -> bool:
    """Execute joint4 and arm entries from a complete 20D IK target.

    Base and gripper entries are state placeholders and remain under their
    dedicated navigation and gripper tools. The gripper command is preserved;
    neither contact force nor continued object holding is guaranteed.
    """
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
    ctx: ToolContext,
    target_pose: tuple[np.ndarray, np.ndarray],
    arm: int = 0,
    allow_lift: bool = True,
) -> bool:
    """Plan and execute one base-frame XYZ/XYZW TCP target."""

    success = bool(ctx.motion.move_hand(target_pose, arm, allow_lift))
    ctx.runtime.settle_robot()
    return success


def lift_arm(ctx: ToolContext, arm: int = 0, height_m: float = 0.10) -> bool:
    return bool(ctx.motion.lift_arm(arm, height_m=height_m))


DEFINITIONS = (
    definition(
        "lift2.solve_ik@1",
        solve_ik,
        summary=ToolDescription(
            use="Compute a joint target for the gripper center (TCP) without moving.",
            inputs={
                "position": "TCP XYZ vector (3,) in the current base, metres.",
                "quaternion_wxyz": (
                    "TCP unit quaternion (4,) in WXYZ order. Reorder XYZW pose "
                    "readings first."
                ),
                "arm": "0 for left or 1 for right.",
                "offset_translation": (
                    "TCP-local XYZ correction in metres. Target position is "
                    "position − R @ offset_translation."
                ),
                "include_lift": "Allow joint4 to change. False keeps the platform fixed.",
            },
            output=(
                "NumPy vector (20,) in get_current_joint_positions order for "
                "move_to_joint_positions. Invalid or unreachable targets can raise."
            ),
            steps=(
                "Apply the offset, solve from measured joints under URDF limits and retain "
                "unaffected entries. No collision or path check."
            ),
        ),
        side_effect="read",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.solve_ik",
        required_capabilities=("lift2_ik",),
    ),
    definition(
        "lift2.move_to_joint_positions@1",
        move_to_joint_positions,
        summary=ToolDescription(
            use=(
                "Execute a joint target from IK or a fresh state vector directly, without path "
                "planning."
            ),
            inputs={
                "target_joint_positions": (
                    "Finite (20,) array in get_current_joint_positions "
                    "order. Keep wheel angles [0:3] unchanged. Set lift [3] "
                    "in metres and arms [4:16] in radians. Finger entries "
                    "[16:20] are ignored."
                ),
                "max_steps": "Positive integer control-step budget.",
                "settle_steps": "Positive integer settling steps before final verification.",
            },
            output=(
                "Bool. True if lift and arms reach and settle within 0.005 m and 0.005 rad "
                "respectively, False otherwise. Invalid limits or wheel changes raise."
            ),
            steps=(
                "Validate the target, drive joint4 and both arms, then recheck measured errors. "
                "Preserve gripper commands."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_to_joint_positions",
        required_capabilities=("joint_execution",),
    ),
    definition(
        "lift2.goto_home_joint_position@1",
        goto_home_joint_position,
        summary=ToolDescription(
            use="Reset one arm to its configured home posture after a maneuver.",
            inputs={
                "arm": "0 for left or 1 for right.",
                "max_steps": "Positive integer control-step budget.",
                "settle_steps": "Positive integer settling steps before final verification.",
            },
            output=(
                "Bool. True when the selected six joints settle within tolerance, False "
                "otherwise."
            ),
            steps=(
                "Load and validate that arm's initial joint values, drive directly and check "
                "errors. Keep the base, lift, other arm and gripper commands unchanged."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.goto_home_joint_position",
        extension=True,
        required_capabilities=("joint_execution",),
    ),
    definition(
        "lift2.move_hand@1",
        move_hand,
        summary=ToolDescription(
            use="Move one gripper center (TCP) to a specified pose for reaching or placing.",
            inputs={
                "target_pose": (
                    "TCP pair (XYZ metres, XYZW unit quaternion) in the current base. "
                    "For a measured start pose request reference='tcp'."
                ),
                "arm": "0 for left or 1 for right.",
                "allow_lift": (
                    "Allow joint4 motion. False locks the shared platform. Lift motion "
                    "also changes the other arm's height."
                ),
            },
            output=(
                "Bool. True for completed motion, False for unsuccessful motion. Invalid "
                "targets or planner errors can raise."
            ),
            steps=(
                "Convert the target, plan with CuRobo, execute and settle. Keep base and "
                "opposite arm joints fixed. Check joint limits and self-collision only."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_hand",
        required_capabilities=("curobo_arm_planner", "trajectory_execution"),
        timeout_s=60.0,
    ),
    definition(
        "lift2.lift_arm@1",
        lift_arm,
        summary=ToolDescription(
            use="Raise one TCP vertically while keeping the shared platform fixed.",
            inputs={
                "arm": "0 for left or 1 for right.",
                "height_m": (
                    "Finite nonnegative vertical displacement in metres along base +Z. "
                    "Zero skips motion."
                ),
            },
            output=(
                "Bool. True for a completed lift or zero height, False if motion fails. Invalid "
                "height or unreachable IK can raise."
            ),
            steps=(
                "Read the current TCP, preserve orientation, solve selected-arm IK, plan the "
                "joint path with CuRobo and verify the TCP endpoint."
            ),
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

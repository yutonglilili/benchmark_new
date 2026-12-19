"""Lift2-specific platform extension tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import ToolDescription, definition


def move_lift(
    ctx: ToolContext, target_position: float, max_steps: int = 240
) -> bool:
    """Move the shared dual-arm platform to an absolute joint4 position.

    Args:
        target_position: Absolute ``joint4`` position in meters. This is not a
            world Z coordinate and not a TCP/end-effector height. The current
            Lift2 model accepts values from 0.0 through 0.46 m inclusive.
        max_steps: Maximum number of simulation control steps allowed for the
            motion; this is not a duration in seconds.

    Returns:
        ``True`` only if measured ``joint4`` reaches the requested position
        within tolerance before ``max_steps``; otherwise ``False``. Invalid or
        out-of-range targets raise ``ValueError``.
    """

    return bool(ctx.platform.move_lift(target_position, max_steps=max_steps))


DEFINITIONS = (
    definition(
        "lift2.move_lift@1",
        move_lift,
        summary=ToolDescription(
            use="Set the absolute height of the shared platform to raise or lower both arms.",
            inputs={
                "target_position": (
                    "Absolute joint4 travel from 0 to 0.46 m inclusive. This is "
                    "independent of TCP or world Z."
                ),
                "max_steps": "Positive integer control-step budget.",
            },
            output=(
                "Bool. True when measured joint4 reaches tolerance, False otherwise. "
                "Out-of-range targets raise ValueError."
            ),
            steps=(
                "Validate against platform limits, command joint4 and monitor measured travel "
                "until arrival or timeout."
            ),
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_lift",
        extension=True,
        required_capabilities=("lift_platform",),
    ),
)

"""Lift2-specific platform extension tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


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
        summary=(
            "Move the shared dual-arm platform to an absolute joint4 position "
            "within [0.0, 0.46] meters. target_position is not a world Z "
            "coordinate or TCP/end-effector height. max_steps is a simulation "
            "control-step budget, not seconds. Returns True only when measured "
            "joint4 reaches the target within tolerance; otherwise False. Invalid "
            "or out-of-range values raise ValueError."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.move_lift",
        extension=True,
        required_capabilities=("lift_platform",),
    ),
)

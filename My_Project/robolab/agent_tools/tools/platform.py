"""Lift2-specific platform extension tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def move_lift(
    ctx: ToolContext, target_position: float, max_steps: int = 240
) -> bool:
    return bool(ctx.platform.move_lift(target_position, max_steps=max_steps))


DEFINITIONS = (
    definition(
        "lift2.move_lift@1",
        move_lift,
        summary="Move the Lift2 shared arm platform joint.",
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#move_lift",
        extension=True,
        required_capabilities=("lift_platform",),
    ),
)

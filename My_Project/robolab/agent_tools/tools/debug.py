"""Lift2 observation artifact tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import ToolDescription, definition


def save_current_observation(ctx: ToolContext, name: str) -> None:
    ctx.runtime.save_current_observation(name)


def write_video(ctx: ToolContext, name: str) -> None:
    ctx.runtime.write_video(name)


DEFINITIONS = (
    definition(
        "lift2.save_current_observation@1",
        save_current_observation,
        summary=ToolDescription(
            use="Save a still image of the current head view for later inspection.",
            inputs={
                "name": "String filename stem. Use a distinct name for each snapshot.",
            },
            output="None. The public image path is printed. No image array is returned.",
            steps=(
                "Sanitize the stem and save head RGB as `observations/<name>_rgb.png`. Any "
                "external view is operator-only."
            ),
        ),
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.save_current_observation",
        required_capabilities=("artifacts",),
    ),
    definition(
        "lift2.write_video@1",
        write_video,
        summary=ToolDescription(
            use="Export previously recorded RGB frames for reviewing a motion.",
            inputs={
                "name": "String identifying the video export.",
            },
            output=(
                "None. Only available streams produce files. With recording disabled there may "
                "be no frames."
            ),
            steps=(
                "Write buffered frames for enabled cameras and skip empty streams. Head and "
                "wrist views are public. This call never starts recording."
            ),
        ),
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.write_video",
        required_capabilities=("artifacts",),
    ),
)

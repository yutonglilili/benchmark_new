"""Lift2 observation artifact tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def save_current_observation(ctx: ToolContext, name: str) -> None:
    ctx.runtime.save_current_observation(name)


def write_video(ctx: ToolContext, name: str) -> None:
    ctx.runtime.write_video(name)


DEFINITIONS = (
    definition(
        "lift2.save_current_observation@1",
        save_current_observation,
        summary="Save the active head observation and, in full mode, the external view.",
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.save_current_observation",
        required_capabilities=("artifacts",),
    ),
    definition(
        "lift2.write_video@1",
        write_video,
        summary="Write the RGB video streams enabled by the evaluation mode.",
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.write_video",
        required_capabilities=("artifacts",),
    ),
)

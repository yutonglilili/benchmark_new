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
        summary="Save current ego and external observations.",
        side_effect="artifact",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#save_current_observation",
        required_capabilities=("artifacts",),
    ),
    definition(
        "lift2.write_video@1",
        write_video,
        summary="Write external, ego, and wrist-camera videos.",
        side_effect="artifact",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#write_video",
        required_capabilities=("artifacts",),
    ),
)

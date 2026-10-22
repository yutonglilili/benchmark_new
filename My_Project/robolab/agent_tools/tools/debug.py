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
        summary=(
            "Save the active head RGB observation as public evidence. In full "
            "mode an external view is also saved for the operator only; it is "
            "not a public robot observation. Returns None."
        ),
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.save_current_observation",
        required_capabilities=("artifacts",),
    ),
    definition(
        "lift2.write_video@1",
        write_video,
        summary=(
            "Write available previously recorded RGB frames for streams enabled "
            "by the evaluation mode; this does not start a new recording. Ego "
            "and wrist videos are public; shoulder RGB and external views are "
            "operator-only. A saved video does not imply complete episode coverage."
        ),
        side_effect="artifact",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.write_video",
        required_capabilities=("artifacts",),
    ),
)

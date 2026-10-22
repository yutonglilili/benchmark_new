"""Lift2 environment-observation tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def get_env_observation(ctx: ToolContext) -> tuple[np.ndarray, np.ndarray]:
    """Return native 160x120 head-camera RGB and metric depth images.

    RGB has shape (120, 160, 3); depth has shape (120, 160), in metres.
    Pixel coordinates refer to these images. Use their matching camera
    intrinsics for geometry; do not reuse coordinates from older observations.
    """

    return ctx.runtime.get_env_observation()


DEFINITIONS = (
    definition(
        "lift2.get_env_observation@1",
        get_env_observation,
        summary="Return native 160x120 ego RGB and metric depth images in metres.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_env_observation",
        required_capabilities=("camera",),
    ),
)

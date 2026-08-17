"""Lift2 environment-observation tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def get_env_observation(ctx: ToolContext) -> tuple[np.ndarray, np.ndarray]:
    """Return the head-camera RGB image and metric depth image."""

    return ctx.runtime.get_env_observation()


DEFINITIONS = (
    definition(
        "lift2.get_env_observation@1",
        get_env_observation,
        summary="Return ego RGB and metric depth images.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#get_env_observation",
        required_capabilities=("camera",),
    ),
)

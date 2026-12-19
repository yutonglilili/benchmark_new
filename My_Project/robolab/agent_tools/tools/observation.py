"""Lift2 environment-observation tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import ToolDescription, definition


def get_env_observation(
    ctx: ToolContext, camera: str = "head_camera", *, include_calibration: bool = False,
) -> tuple[np.ndarray, np.ndarray] | tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Read one public RGB-D view and optionally its optical-to-base calibration."""
    return ctx.runtime.get_env_observation(camera, include_calibration=include_calibration)


DEFINITIONS = (
    definition(
        "lift2.get_env_observation@1",
        get_env_observation,
        summary=ToolDescription(
            use="Inspect the scene from the head or check fingers and nearby objects from either wrist.",
            inputs={
                "camera": "Choose 'head_camera', 'left_wrist_camera' or 'right_wrist_camera'.",
                "include_calibration": "True appends the matching intrinsics and camera-to-base transform.",
            },
            output=(
                "(rgb, depth) or (rgb, depth, K, T_base_camera). RGB is uint8 (120, 160, 3). "
                "Depth is float32 (120, 160) optical Z in metres. K is 3x3 in pixels. "
                "T_base_camera is 4x4 with translation in metres. Unknown cameras raise ValueError.\n"
                "  - All three cameras at 160x120 have fx = fy ≈ 83.333 px and (cx, cy) = (80, 60).\n"
                "  - Head optical frame to base uses q = joint4 in metres and approximate [R | t] "
                "`[[0,-0.7431,0.6691,0.244118],[-1,0,0,0.001007],[0,-0.6691,-0.7431,0.82+q]]`.\n"
                "  - Each wrist optical frame maps to its EEF flange with approximate [R | t] "
                "`[[0,-0.7441,0.6681,0.0835],[-1,0,0,0],[0,-0.6681,-0.7441,0.0685]]`. "
                "The returned T_base_camera already includes the live flange pose."
            ),
            steps=(
                "Read one aligned RGB-D frame. Positive infinity is clipped to the largest finite "
                "depth when available. For pixel (u, v), use finite positive z = depth[v, u] and "
                "p = z * np.linalg.solve(K, [u, v, 1]) in optical axes (+X right, +Y down, +Z forward). "
                "Base XYZ = T_base_camera[:3, :3] @ p + T_base_camera[:3, 3]. "
                "Refresh after motion. Only head masks work with get_object_pose and sample_grasp_pose."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_env_observation",
        required_capabilities=("camera",),
    ),
)

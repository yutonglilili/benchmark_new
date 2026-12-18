"""Lift2 segmentation, pointing, and geometry tools."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import definition


def segment_sam3_text_prompt(
    ctx: ToolContext, rgb: np.ndarray, text_prompt: str
) -> list[dict[str, Any]]:
    return ctx.perception.segment_sam3_text_prompt(rgb, text_prompt)


def segment_sam3_point_prompt(
    ctx: ToolContext, rgb: np.ndarray, point_coords: tuple[float, float]
) -> list[dict[str, Any]]:
    return ctx.perception.segment_sam3_point_prompt(rgb, point_coords)


def point_prompt_molmo(
    ctx: ToolContext, image: np.ndarray, text_prompt: str
) -> dict[str, tuple[int | None, int | None]]:
    return ctx.perception.point_prompt_molmo(image, text_prompt)


def get_sam3_mask(ctx: ToolContext, object_name: str) -> np.integer:
    return ctx.perception.get_sam3_mask(object_name)


def get_object_pose(
    ctx: ToolContext,
    object_name: str | None = None,
    *,
    min_score: float | None = None,
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, Any] | tuple[
    None, None, None, None, None
]:
    """Reconstruct visible geometry from a text prompt or a current head-camera mask."""
    return ctx.perception.get_object_pose(
        object_name, min_score=min_score, mask=mask
    )


def sample_grasp_pose(
    ctx: ToolContext,
    object_name: str | None = None,
    pregrasp_distance_m: float = 0.06,
    graspnet_top_k: int = 3,
    grasp_depth_adjustment_m: float = 0.0,
    *,
    arm: int = 0,
    allow_lift: bool = True,
    min_score: float = 0.1,
    mask: np.ndarray | None = None,
) -> tuple[
    list[tuple[np.ndarray, np.ndarray]],
    list[tuple[np.ndarray, np.ndarray]],
] | tuple[None, None]:
    return ctx.perception.sample_grasp_pose(
        object_name,
        pregrasp_distance_m=pregrasp_distance_m,
        graspnet_top_k=graspnet_top_k,
        grasp_depth_adjustment_m=grasp_depth_adjustment_m,
        arm=arm, allow_lift=allow_lift, min_score=min_score, mask=mask,
    )


DEFINITIONS = (
    definition(
        "lift2.segment_sam3_text_prompt@1",
        segment_sam3_text_prompt,
        summary="Return SAM3 candidate image masks and model scores for a text prompt; these do not verify object identity.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.segment_sam3_text_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.segment_sam3_point_prompt@1",
        segment_sam3_point_prompt,
        summary="Return SAM3 candidate masks from one image point; masks and scores are model estimates, not verified object boundaries.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.segment_sam3_point_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.point_prompt_molmo@1",
        point_prompt_molmo,
        summary="Request Molmo's estimated pixel location for a described object; the optional coordinates do not verify identity or visibility.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.point_prompt_molmo",
        required_services=("molmo",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.get_sam3_mask@1",
        get_sam3_mask,
        summary="Return the pixel count of the highest-score SAM3 mask.",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_sam3_mask",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.get_object_pose@1",
        get_object_pose,
        summary=(
            "Project the current head RGB-D text segmentation or supplied aligned binary mask into "
            "robot base coordinates. Returns (OBB center XYZ, quaternion WXYZ, extent, points "
            "Nx3, OBB). Use points at index 3 for docking. With mask, omit object_name. "
            "min_score 0.05..0.50 applies only to text, default 0.1. Low score gives five None "
            "values. No detection raises ValueError. This is visible geometry."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_object_pose",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.sample_grasp_pose@1",
        sample_grasp_pose,
        summary=(
            "Return aligned lists of (XYZ, XYZW) TCP pregrasp and grasp poses in the current base. "
            "Use arm=0/1 and allow_lift for pregrasp IK screening. Text min_score 0.05..0.50 or pass "
            "mask alone without object_name or min_score. pregrasp_distance_m=0.03..0.18 "
            "along negative TCP X. grasp_depth_adjustment_m=-0.02..0.04 shifts the grasp along TCP X. Positive values reach deeper. Check clearance to the support. "
            "graspnet_top_k=1..5 limits the learned prefix only. Geometric candidates can follow. No "
            "valid proposals may return (None, None). Check execution separately."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.sample_grasp_pose",
        required_services=("sam3", "contact_graspnet"),
        required_capabilities=("camera", "perception"),
    ),
)

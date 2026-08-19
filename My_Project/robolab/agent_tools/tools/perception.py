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
    ctx: ToolContext, object_name: str, return_bbox_extent: bool = False
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[
    None, None, None, None, None
]:
    return ctx.perception.get_object_pose(object_name, return_bbox_extent)


def sample_grasp_pose(
    ctx: ToolContext, object_name: str
) -> tuple[
    list[tuple[np.ndarray, np.ndarray]],
    list[tuple[np.ndarray, np.ndarray]],
] | tuple[None, None]:
    return ctx.perception.sample_grasp_pose(object_name)


DEFINITIONS = (
    definition(
        "lift2.segment_sam3_text_prompt@1",
        segment_sam3_text_prompt,
        summary="Segment image objects from a text prompt.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#segment_sam3_text_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.segment_sam3_point_prompt@1",
        segment_sam3_point_prompt,
        summary="Segment the object at one image point.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#segment_sam3_point_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.point_prompt_molmo@1",
        point_prompt_molmo,
        summary="Locate one described object in an image with Molmo.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#point_prompt_molmo",
        required_services=("molmo",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.get_sam3_mask@1",
        get_sam3_mask,
        summary="Return the pixel count of the highest-score SAM3 mask.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#get_sam3_mask",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.get_object_pose@1",
        get_object_pose,
        summary=(
            "Estimate object OBB pose and segmented world geometry; the returned "
            "OBB quaternion is WXYZ, unlike hand/grasp poses which are XYZW."
        ),
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#get_object_pose",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.sample_grasp_pose@1",
        sample_grasp_pose,
        summary=(
            "Return paired pregrasp/grasp candidate lists; select the same index "
            "from both lists before calling grasp_object."
        ),
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#sample_grasp_pose",
        required_services=("sam3", "contact_graspnet"),
        required_capabilities=("camera", "perception"),
    ),
)

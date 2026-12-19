"""Lift2 segmentation, pointing, and geometry tools."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

    from ..context import ToolContext

from ..contracts import ToolDescription, definition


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
        summary=ToolDescription(
            use="Locate candidate regions by description when you have an RGB image.",
            inputs={
                "rgb": "RGB image, uint8 array (H, W, 3).",
                "text_prompt": "String naming the target or describing its appearance.",
            },
            output=(
                "List of candidate dicts, possibly empty. Keys are mask (boolean H by W), "
                "score (number), box (pixel coordinates) and label (prompt). Multiple instances can match."
            ),
            steps=(
                "Run SAM3 on the supplied image and text. Return the candidates without choosing "
                "an identity."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.segment_sam3_text_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.segment_sam3_point_prompt@1",
        segment_sam3_point_prompt,
        summary=ToolDescription(
            use="Isolate a visible region by pixel when text could match several objects.",
            inputs={
                "rgb": "RGB image, uint8 array (H, W, 3).",
                "point_coords": (
                    "One (x, y) pixel in rgb, column then row from the top left. Use "
                    "pixel units."
                ),
            },
            output=(
                "List of candidate dicts with a binary mask (H, W) and numeric score. Check for "
                "an empty list."
            ),
            steps=(
                "Prompt SAM3 with the supplied image and point. Return its mask proposals in the "
                "image grid."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.segment_sam3_point_prompt",
        required_services=("sam3",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.point_prompt_molmo@1",
        point_prompt_molmo,
        summary=ToolDescription(
            use="Estimate a pixel for a described target before point-based segmentation.",
            inputs={
                "image": "RGB image, uint8 array (H, W, 3).",
                "text_prompt": "String describing one target.",
            },
            output=(
                "Dict keyed by the prompt with (x, y) pixel coordinates. Check for missing "
                "values, None and image bounds before reuse."
            ),
            steps=(
                "Convert the image to a PIL image and query Molmo. The point is a visual "
                "estimate in that image."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.point_prompt_molmo",
        required_services=("molmo",),
        required_capabilities=("perception",),
    ),
    definition(
        "lift2.get_sam3_mask@1",
        get_sam3_mask,
        summary=ToolDescription(
            use=(
                "Measure apparent target area in the current view when only the pixel count is "
                "needed."
            ),
            inputs={
                "object_name": "Text describing the target.",
            },
            output=(
                "NumPy integer counting foreground pixels. No detections raise ValueError. Use "
                "a segmentation tool for mask arrays."
            ),
            steps=(
                "Read head RGB, run SAM3 text segmentation, select the highest score and sum the "
                "binary mask."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_sam3_mask",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.get_object_pose@1",
        get_object_pose,
        summary=ToolDescription(
            use=(
                "Estimate visible 3D geometry for docking or manipulation from the current head "
                "RGB-D frame."
            ),
            one_of=('object_name', 'mask'),
            inputs={
                "object_name": "Nonempty text describing the target in the current head image.",
                "mask": (
                    "Binary array (120, 160) aligned to the current head image. Omit "
                    "object_name and min_score."
                ),
                "min_score": "Text only. None uses 0.1. Allowed range 0.05 to 0.50.",
            },
            output=(
                "Tuple (center XYZ, quaternion WXYZ, extent XYZ, points (N, 3), oriented box) "
                "in the current base, metres. Low text score returns five None values. "
                "No detection raises ValueError. Insufficient valid points raise RuntimeError."
            ),
            steps=(
                "Select the top text mask or use the supplied mask. Back-project depth, "
                "transform to base, filter outliers and fit a box to the visible surface."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_object_pose",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.sample_grasp_pose@1",
        sample_grasp_pose,
        summary=ToolDescription(
            use="Propose paired gripper-center (TCP) poses before executing a grasp. No motion.",
            one_of=('object_name', 'mask'),
            inputs={
                "object_name": "Nonempty text describing the target in the current head image.",
                "mask": (
                    "Binary array (120, 160) aligned to the current head image. Omit "
                    "object_name and min_score."
                ),
                "arm": "0 for left or 1 for right.",
                "allow_lift": "Allow the shared lift during pregrasp IK screening.",
                "min_score": "Text score threshold from 0.05 to 0.50. Leave at default with mask.",
                "pregrasp_distance_m": (
                    "Retreat 0.03 to 0.18 m along TCP −X from grasp to "
                    "pregrasp."
                ),
                "graspnet_top_k": (
                    "Integer 1 to 5 limiting learned proposals only. Geometry can "
                    "add more."
                ),
                "grasp_depth_adjustment_m": (
                    "Shift along TCP +X by −0.02 to +0.04 m. Positive goes "
                    "deeper. Check support clearance."
                ),
            },
            output=(
                "Tuple (pregrasps, grasps) of aligned lists. Pair entries at the same index. "
                "Each pose is (XYZ metres, XYZW quaternion) in the current base. Low score or "
                "no feasible candidates return (None, None). No text detection raises ValueError."
            ),
            steps=(
                "Segment or use mask, combine Contact-GraspNet with box-based poses and screen "
                "pregrasp IK. Approach, lift and retention remain unverified."
            ),
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.sample_grasp_pose",
        required_services=("sam3", "contact_graspnet"),
        required_capabilities=("camera", "perception"),
    ),
)

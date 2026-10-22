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
    object_name: str,
    return_bbox_extent: bool = False,
    min_score: float | None = None,
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[
    None, None, None, None, None
]:
    """Estimate an object's pose and segmented geometry from the current RGB-D view.

    Args:
        object_name: Text prompt passed to SAM3, for example ``"apple"`` or
            ``"kitchen counter"``.
        return_bbox_extent: When true, include the oriented bounding-box extent
            in element 2. When false, element 2 is ``None``.
        min_score: Optional SAM3 acceptance threshold in ``[0.05, 0.50]``.
            Leave unset for the benchmark default. Lower it only when the
            segmented region has been visually verified.
        mask: Optional boolean or binary 0/1 mask shaped exactly like the
            current head-camera depth image. Obtain RGB-D, select a mask using
            public segmentation/pointing tools, and call this tool before any
            robot motion. With mask supplied, object_name is only a label:
            this projects the selected pixels through that same current RGB-D
            camera, without rerunning text segmentation or querying object
            truth. Omit min_score with mask. Masks from older camera poses or
            differently sized images are invalid; stale semantics cannot be
            detected from an unlabelled array, so the caller must keep frames
            aligned.

    Returns:
        A five-element tuple ``(position, quaternion_wxyz, extent, points,
        obb)``. ``position`` is the world-frame OBB center with shape ``(3,)``;
        ``quaternion_wxyz`` is the world-frame OBB orientation with shape
        ``(4,)`` in WXYZ order; ``extent`` is shape ``(3,)`` or ``None``;
        ``points`` is the segmented world-frame point cloud with shape
        ``(N, 3)``; and ``obb`` is the full oriented bounding-box object. If the
        best detection is below min_score, every tuple element is ``None``.

    Raises:
        ValueError: No SAM3 detections, invalid min_score, non-binary or
            incorrectly sized mask, or both mask and min_score supplied.
        RuntimeError: Fewer than four inlier 3D points or unavailable geometry
            dependency. Other service and geometry errors also propagate;
            they are not converted to the low-confidence five-None return.

        To compute a docking pose, pass element 3 from both results to
        ``get_navigation_pose``. Do not pass element 0, which is only one OBB
        center point. Example::

            table = get_object_pose("kitchen counter")
            apple = get_object_pose("apple")
            if table[3] is not None and apple[3] is not None:
                goal = get_navigation_pose(table[3], apple[3])
    """

    return ctx.perception.get_object_pose(
        object_name, return_bbox_extent, min_score=min_score, mask=mask
    )


def sample_grasp_pose(
    ctx: ToolContext,
    object_name: str,
    pregrasp_distance_m: float = 0.06,
    graspnet_top_k: int = 3,
    grasp_depth_adjustment_m: float = 0.0,
) -> tuple[
    list[tuple[np.ndarray, np.ndarray]],
    list[tuple[np.ndarray, np.ndarray]],
] | tuple[None, None]:
    return ctx.perception.sample_grasp_pose(
        object_name,
        pregrasp_distance_m=pregrasp_distance_m,
        graspnet_top_k=graspnet_top_k,
        grasp_depth_adjustment_m=grasp_depth_adjustment_m,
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
            "Estimate visible segmented geometry from the current RGB-D view "
            "using SAM3 or the supplied mask. "
            "Returns (position, quaternion_wxyz, extent, points, obb): position "
            "is the world OBB center (3,), quaternion is WXYZ (4,), extent is "
            "(3,) only when return_bbox_extent=True, and points is the segmented "
            "world point cloud (N, 3). This partial-view OBB is not the physical "
            "object origin, center of mass or ground-truth orientation. "
            "A low-score detection returns five None values; "
            "no detections raises ValueError. Service/geometry errors propagate. For "
            "surfaces whose region you have checked in public images, min_score "
            "may be set within [0.05, 0.50]. For docking, call "
            "table=get_object_pose('kitchen counter') and "
            "apple=get_object_pose('apple'), then "
            "get_navigation_pose(table[3], apple[3]); never pass the single OBB "
            "center at index 0. To lift your own selected segmentation, call "
            "get_object_pose('label', mask=selected_mask). The binary mask "
            "must match the current RGB-D view; do not move between observing, "
            "segmenting and projecting. This uses public depth only, with no "
            "object truth query. Omit min_score when supplying mask."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_object_pose",
        required_services=("sam3",),
        required_capabilities=("camera", "perception"),
    ),
    definition(
        "lift2.sample_grasp_pose@1",
        sample_grasp_pose,
        summary=(
            "Call sample_grasp_pose(object_name, pregrasp_distance_m=0.06, "
            "graspnet_top_k=3, grasp_depth_adjustment_m=0.0). It returns "
            "(pregrasp_candidates, grasp_candidates), two aligned lists of "
            "world-frame Lift2 TCP (position, quaternion_xyzw) pairs. Up to "
            "graspnet_top_k direction-filtered, diverse GraspNet proposals come "
            "first; hard-rejected proposals are not backfilled. These are followed "
            "by a pregrasp-IK-screened subset of fourteen geometric templates "
            "when the planner supports screening: "
            "robot-relative 44-, 60-, and 72-degree front-down, object-OBB-width-aligned "
            "top-down, forward-horizontal, left-side, right-side, and two OBB-long-axis "
            "diagonal-down geometric candidates, then front-down, top-down, "
            "forward-horizontal, clearance left-side, and clearance right-side variants "
            "shifted 15 mm away from the camera to compensate single-view near-surface "
            "center bias; corrected side poses also add 20-25 mm of OBB-scaled table "
            "clearance. Standoff is bounded to 0.03-0.18 m, GraspNet top_k to 1-5, "
            "and the optional signed grasp-depth adjustment to -0.02 through +0.04 m "
            "along each candidate's approach axis. Select the same index from both "
            "lists before calling grasp_object. The normal CuRobo screen checks "
            "left-arm (arm=0) pregrasp IK with a requested 10 cm joint4 reserve. "
            "It does not validate the grasp pose, full approach/lift trajectory, "
            "external scene obstacles or physical grasp stability. Backends without "
            "that screen may return unscreened geometric proposals. Candidates "
            "rejected by the available screen are omitted, so indices are local; "
            "do not assume fixed negative indices. A low-score detection returns "
            "(None, None); no detections raises ValueError."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.sample_grasp_pose",
        required_services=("sam3", "contact_graspnet"),
        required_capabilities=("camera", "perception"),
    ),
)

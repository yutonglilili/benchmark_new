"""Lift2 geometry and base-state tools."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def _closest_point_on_segment(point: np.ndarray, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    segment = end - start
    fraction = np.dot(point - start, segment) / (np.dot(segment, segment) + 1.0e-8)
    return start + np.clip(fraction, 0.0, 1.0) * segment


def _debug_output_dir(ctx: ToolContext, name: str) -> Path | None:
    runtime = None if ctx is None else getattr(ctx, "runtime", None)
    if runtime is None or not bool(getattr(runtime, "debug_enabled", False)):
        return None
    # ToolContext.runtime is the capability pool, whose facade is available
    # as ``runtime.runtime``.  Resolve that facade before choosing an output
    # path; otherwise standalone/debug navigation calls fall back to the
    # process CWD and create a directory in the source tree.
    output_root = getattr(runtime, "output_dir", None)
    if output_root is None:
        facade = getattr(runtime, "runtime", None)
        output_root = getattr(facade, "output_dir", None)
    if output_root is None:
        output_root = Path(__file__).resolve().parents[3] / "outputs"
    output_dir = Path(output_root).expanduser() / name
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def _navigation_debug_path(ctx: ToolContext) -> Path | None:
    output_dir = _debug_output_dir(ctx, "navigation_pose_debug")
    if output_dir is None:
        return None
    runtime = ctx.runtime
    index = int(getattr(runtime, "_navigation_pose_debug_index", 0))
    setattr(runtime, "_navigation_pose_debug_index", index + 1)
    return output_dir / f"navigation_pose_{index:03d}_xy.png"


def _save_navigation_pose_debug(
    ctx: ToolContext,
    table_xy: np.ndarray,
    object_xy_points: np.ndarray,
    polygon: np.ndarray,
    best_edge_index: int,
    best_edge_point: np.ndarray,
    base_xy: np.ndarray,
    object_xy: np.ndarray,
) -> Path | None:
    """Draw the exact XY geometry used by the R1Pro docking calculation."""

    path = _navigation_debug_path(ctx)
    if path is None:
        return None

    all_points = np.vstack((table_xy, object_xy_points, polygon, base_xy[None], object_xy[None]))
    lower = np.min(all_points, axis=0)
    upper = np.max(all_points, axis=0)
    span = np.maximum(upper - lower, 1.0e-6)
    padding = max(float(np.max(span)) * 0.15, 0.15)
    lower -= padding
    upper += padding
    span = np.maximum(upper - lower, 1.0e-6)

    width, height = 900, 900
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)

    def pixel(point: np.ndarray) -> tuple[int, int]:
        normalized = (np.asarray(point, dtype=np.float64) - lower) / span
        return (
            int(np.clip(normalized[0] * (width - 1), 0, width - 1)),
            int(np.clip((1.0 - normalized[1]) * (height - 1), 0, height - 1)),
        )

    def draw_points(points: np.ndarray, color: tuple[int, int, int]) -> None:
        if len(points) > 12000:
            indices = np.linspace(0, len(points) - 1, 12000, dtype=np.int64)
            points = points[indices]
        for point in points:
            x, y = pixel(point)
            draw.point((x, y), fill=color)

    draw_points(table_xy, (145, 145, 145))
    draw_points(object_xy_points, (220, 55, 55))
    for index in range(len(polygon)):
        start = polygon[index]
        end = polygon[(index + 1) % len(polygon)]
        draw.line((pixel(start), pixel(end)), fill=(85, 85, 85), width=2)
    selected_start = polygon[best_edge_index]
    selected_end = polygon[(best_edge_index + 1) % len(polygon)]
    draw.line((pixel(selected_start), pixel(selected_end)), fill=(255, 150, 0), width=6)
    draw.line((pixel(best_edge_point), pixel(base_xy)), fill=(50, 130, 235), width=4)
    draw.line((pixel(base_xy), pixel(object_xy)), fill=(30, 160, 80), width=3)

    def marker(point: np.ndarray, color: tuple[int, int, int], radius: int) -> None:
        x, y = pixel(point)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    marker(object_xy, (200, 0, 0), 8)
    marker(best_edge_point, (255, 150, 0), 8)
    marker(base_xy, (30, 105, 230), 9)
    image.save(path)
    print(f"[RoboLab/Lift2Tools] Saved navigation-pose XY debug: {path}")
    return path


def get_navigation_pose(
    ctx: ToolContext, P_table: np.ndarray, P_object: np.ndarray
) -> tuple[float, float, float]:
    """Compute a world-frame base docking pose from two segmented point clouds.

    Args:
        P_table: Table or support-surface points in world coordinates, shape
            ``(N, 3)``. Use ``get_object_pose(table_name)[3]``.
        P_object: Target-object points in world coordinates, shape ``(M, 3)``.
            Use ``get_object_pose(object_name)[3]``.

    Returns:
        ``(x, y, yaw)`` for the mobile base in world coordinates. The algorithm
        takes the median target-object center, computes the table point cloud's
        XY convex hull, selects the hull edge nearest the object, offsets 0.3 m
        outward from that edge, and orients the base toward the object.

    Notes:
        Pass the segmented point clouds at tuple index 3, not the OBB centers at
        index 0. Both point clouds should describe the intended object/support
        pair from the current scene; this function does not verify semantic
        association between independently segmented objects.

        Example::

            table = get_object_pose("kitchen counter")
            apple = get_object_pose("apple")
            goal = get_navigation_pose(table[3], apple[3])
    """

    from scipy.spatial import ConvexHull

    object_center = np.median(P_object, axis=0)
    table_xy = P_table[:, :2]
    table_polygon = table_xy[ConvexHull(table_xy).vertices]
    table_center_xy = table_polygon.mean(axis=0)
    object_xy = object_center[:2]

    minimum_distance = np.inf
    best_edge_index = None
    best_edge_point = None
    for index in range(len(table_polygon)):
        start = table_polygon[index]
        end = table_polygon[(index + 1) % len(table_polygon)]
        closest_point = _closest_point_on_segment(object_xy, start, end)
        distance = np.linalg.norm(closest_point - object_xy)
        if distance < minimum_distance:
            minimum_distance = distance
            best_edge_index = index
            best_edge_point = closest_point

    start = table_polygon[best_edge_index]
    end = table_polygon[(best_edge_index + 1) % len(table_polygon)]
    edge = end - start
    edge = edge / (np.linalg.norm(edge) + 1e-8)
    normal_one = np.array([-edge[1], edge[0]])
    normal_two = -normal_one
    if np.dot(normal_one, table_center_xy - best_edge_point) < 0:
        outward = normal_one
    else:
        outward = normal_two

    base_xy = best_edge_point + outward * 0.3
    delta_x, delta_y = object_xy - base_xy
    yaw = np.arctan2(delta_y, delta_x)
    _save_navigation_pose_debug(
        ctx,
        table_xy,
        np.asarray(P_object, dtype=np.float64)[:, :2],
        table_polygon,
        int(best_edge_index),
        best_edge_point,
        base_xy,
        object_xy,
    )
    return float(base_xy[0]), float(base_xy[1]), yaw


def get_robot_position(
    ctx: ToolContext,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return ctx.navigation.get_robot_position()


def find_object_base_rotate(ctx: ToolContext, object_name: str) -> bool:
    return bool(ctx.navigation.find_object_base_rotate(object_name))


def navigate_to_pose(ctx: ToolContext, pose_2d):
    """Navigate toward a requested world-frame base pose with A* planning.

    Args:
        pose_2d: Requested mobile-base goal ``(x, y, yaw)`` in world
            coordinates.

    Returns:
        A diagnostic mapping. The tool constructs five candidate goals from the
        requested pose back toward the current robot pose, tries them in order,
        and sets ``success=True`` when any one candidate is physically reached.
        Therefore ``success=True`` does not by itself mean the original
        ``pose_2d`` was reached. Inspect ``candidate_number``,
        ``waypoint_xyyaw``, and especially ``requested_goal_reached`` before
        assuming the robot reached the requested docking pose.

        ``candidate_attempts`` records planning and execution results for every
        attempted candidate. If all five candidates fail, ``success=False``.
        Candidate 5 can equal the current robot pose, so it may report success
        with zero navigation progress while ``requested_goal_reached=False``.
    """

    return ctx.navigation.navigate_to_pose(pose_2d)


DEFINITIONS = (
    definition(
        "lift2.get_navigation_pose@1",
        get_navigation_pose,
        summary=(
            "Inputs P_table and P_object must be segmented world-frame point "
            "clouds shaped (N, 3), obtained from get_object_pose(...)[3]; never "
            "pass the OBB center at [0]. Example: table=get_object_pose('kitchen "
            "counter'); apple=get_object_pose('apple'); goal="
            "get_navigation_pose(table[3], apple[3]). Returns world-frame "
            "(x, y, yaw). It uses the median object center, table XY convex hull, "
            "nearest hull edge, a 0.3 m outward offset, and yaw toward the object."
        ),
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#get_navigation_pose",
    ),
    definition(
        "lift2.get_robot_position@1",
        get_robot_position,
        summary="Return base world XYZ, XYZW quaternion, and yaw.",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#get_robot_position",
        required_capabilities=("base_state",),
    ),
    definition(
        "lift2.find_object_base_rotate@1",
        find_object_base_rotate,
        summary="Rotate the base until SAM3 detects the requested object.",
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#find_object_base_rotate",
        required_services=("sam3",),
        required_capabilities=(
            "base_motion",
            "camera",
            "perception",
        ),
    ),
    definition(
        "lift2.navigate_to_pose@1",
        navigate_to_pose,
        summary=(
            "Navigate toward a requested world-frame (x, y, yaw) with "
            "clearance-aware A*. Tries five candidates from the requested goal "
            "back toward the current pose. success=True means one candidate was "
            "physically reached, not necessarily the requested goal. Always "
            "inspect candidate_number, waypoint_xyyaw, requested_goal_reached, "
            "and candidate_attempts. Candidate 5 can equal the current pose and "
            "therefore succeed with zero progress. success=False means all five "
            "planning/execution attempts failed."
        ),
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#navigate_to_pose",
        required_capabilities=(
            "base_motion",
            "base_state",
        ),
    ),
)

"""Lift2 geometry and base-state tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def _closest_point_on_segment(point: np.ndarray, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    segment = end - start
    fraction = np.dot(point - start, segment) / np.dot(segment, segment)
    return start + np.clip(fraction, 0.0, 1.0) * segment


def get_navigation_pose(
    ctx: ToolContext, P_table: np.ndarray, P_object: np.ndarray
) -> tuple[float, float, float]:
    """Run the R1Pro hull-edge docking-pose calculation."""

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
    return float(base_xy[0]), float(base_xy[1]), yaw


def get_robot_position(
    ctx: ToolContext,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return ctx.navigation.get_robot_position()


def find_object_base_rotate(ctx: ToolContext, object_name: str) -> bool:
    return bool(ctx.navigation.find_object_base_rotate(object_name))


def navigate_to_pose(ctx: ToolContext, pose_2d):
    """Navigate to an absolute world-frame ``(x, y, yaw)`` pose."""

    return ctx.navigation.navigate_to_pose(pose_2d)


DEFINITIONS = (
    definition(
        "lift2.get_navigation_pose@1",
        get_navigation_pose,
        summary="Compute a base goal outside the nearest table edge.",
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
            "curobo_base_planner",
        ),
    ),
    definition(
        "lift2.navigate_to_pose@1",
        navigate_to_pose,
        summary=(
            "Navigate to a world-frame XY-yaw pose with Cap-X CuRobo BASE "
            "planning and R1Pro waypoint fallback."
        ),
        side_effect="robot_motion",
        conformance_ref="CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md#navigate_to_pose",
        required_capabilities=(
            "base_motion",
            "base_state",
            "curobo_base_planner",
        ),
    ),
)

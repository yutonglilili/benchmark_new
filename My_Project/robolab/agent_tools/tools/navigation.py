"""Lift2 geometry and base-state tools.

``navigate_to_pose`` is intentionally absent from this registry revision.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


def get_navigation_pose(
    ctx: ToolContext, P_table: np.ndarray, P_object: np.ndarray
) -> tuple[float, float, float]:
    """Run the original hull-edge algorithm with its natural failure behavior."""

    from scipy.spatial import ConvexHull

    table_xy = np.asarray(P_table)[:, :2]
    polygon = table_xy[ConvexHull(table_xy).vertices]
    table_center = polygon.mean(axis=0)
    object_xy = np.median(np.asarray(P_object)[:, :2], axis=0)

    distances: list[float] = []
    points: list[np.ndarray] = []
    edges: list[np.ndarray] = []
    for index, start in enumerate(polygon):
        end = polygon[(index + 1) % len(polygon)]
        edge = end - start
        fraction = np.clip(
            np.dot(object_xy - start, edge) / np.dot(edge, edge), 0.0, 1.0
        )
        point = start + fraction * edge
        distances.append(float(np.linalg.norm(point - object_xy)))
        points.append(point)
        edges.append(edge)
    best = int(np.argmin(distances))
    best_point = points[best]
    edge_unit = edges[best] / np.linalg.norm(edges[best])
    normal = np.array([-edge_unit[1], edge_unit[0]])
    if np.dot(normal, table_center - best_point) >= 0.0:
        normal = -normal
    base_xy = best_point + 0.30 * normal
    yaw = float(np.arctan2(*(object_xy - base_xy)[::-1]))
    return float(base_xy[0]), float(base_xy[1]), yaw


def get_robot_position(
    ctx: ToolContext,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    return ctx.navigation.get_robot_position()


def find_object_base_rotate(ctx: ToolContext, object_name: str) -> bool:
    return bool(ctx.navigation.find_object_base_rotate(object_name))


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
        required_capabilities=("base_motion", "camera", "perception"),
    ),
)

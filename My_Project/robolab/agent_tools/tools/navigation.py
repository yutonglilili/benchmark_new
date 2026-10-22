"""Lift2 geometry and base-state tools."""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image, ImageDraw

from robolab.core.navigation.constants import (
    DOCKING_MAX_SEARCH_DISTANCE,
    NAVIGATION_GRID_RESOLUTION,
)

if TYPE_CHECKING:
    from ..context import ToolContext

from ..contracts import definition


_footprint_model = None


def _lift2_footprint_model(check_execution=None):
    from robolab.core.navigation.agent_tool.footprint import Lift2FootprintModel

    global _footprint_model
    if check_execution is not None:
        check_execution()
    if _footprint_model is None:
        _footprint_model = Lift2FootprintModel(check_execution=check_execution)
    return _footprint_model


def _current_lift2_footprint(ctx: ToolContext):
    from robolab.core.motion.lift2_model import FULL_JOINT_NAMES

    joints = np.zeros(len(FULL_JOINT_NAMES), dtype=np.float64)
    navigation = None if ctx is None else getattr(ctx, "navigation", None)
    get_joints = getattr(navigation, "get_current_joint_positions", None)
    if get_joints is not None:
        joints = np.asarray(get_joints(), dtype=np.float64).reshape(
            len(FULL_JOINT_NAMES)
        )
    return _lift2_footprint_model(
        None if ctx is None else ctx.execution_check,
    ).build(joints)


def _current_lift2_body_footprint(ctx: ToolContext, *, include_payload=False):
    """Chassis/torso geometry for measurement and shared navigation planning.

    The compatibility flag selects the runtime planning builder, which uses
    robot geometry only. Free manipulation props never enlarge this footprint.
    """

    from robolab.core.motion.lift2_model import FULL_JOINT_NAMES

    joints = np.zeros(len(FULL_JOINT_NAMES), dtype=np.float64)
    navigation = None if ctx is None else getattr(ctx, "navigation", None)
    if include_payload:
        builder = getattr(navigation, 'navigation_planning_footprint', None)
        if builder is not None:
            footprint = builder(body_only=True)
            if footprint is not None:
                return footprint
    get_joints = getattr(navigation, "get_current_joint_positions", None)
    if get_joints is not None:
        joints = np.asarray(get_joints(), dtype=np.float64).reshape(
            len(FULL_JOINT_NAMES)
        )
    return _lift2_footprint_model(
        None if ctx is None else ctx.execution_check,
    ).build_body(joints)


def _nearest_point_cloud_docking_pose(
    table_polygon: np.ndarray,
    best_edge_point: np.ndarray,
    outward: np.ndarray,
    object_xy: np.ndarray,
    footprint,
    *,
    resolution: float = NAVIGATION_GRID_RESOLUTION,
    max_search_distance: float = DOCKING_MAX_SEARCH_DISTANCE,
    full_map_pose_is_free=None,
) -> tuple[np.ndarray, float]:
    """Find the closest pose free in both support and navigation maps."""

    from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid

    padding = footprint.radius + max_search_distance + resolution
    lower = np.min(table_polygon, axis=0) - padding
    upper = np.max(table_polygon, axis=0) + padding
    origin = np.floor(lower / resolution) * resolution
    size = np.maximum(np.ceil((upper - origin) / resolution).astype(int), 1)
    grid = OccupancyGrid(
        resolution=resolution,
        origin_xy=(float(origin[0]), float(origin[1])),
        occupied=np.zeros((int(size[1]), int(size[0])), dtype=bool),
    )
    grid.rasterize_polygon(
        [(float(point[0]), float(point[1])) for point in table_polygon]
    )
    grid.inflated = grid.occupied.copy()

    steps = int(math.ceil(max_search_distance / resolution))
    for index in range(steps + 1):
        base_xy = best_edge_point + outward * (index * resolution)
        delta_x, delta_y = object_xy - base_xy
        yaw = float(np.arctan2(delta_y, delta_x))
        pose = (float(base_xy[0]), float(base_xy[1]), yaw)
        support_free = not footprint.collides(grid, pose)
        navigation_free = bool(
            support_free
            and (
                full_map_pose_is_free is None
                or full_map_pose_is_free(pose)
            )
        )
        if support_free and navigation_free:
            return base_xy, yaw
    raise ValueError(
        "No point-cloud-derived Lift2 docking pose is footprint-free within "
        f"{max_search_distance:.2f}m of the selected support edge"
    )


def _target_radial_docking_pose(
    object_xy: np.ndarray,
    reference_base_xy: np.ndarray,
    full_map_pose_is_free,
    *,
    resolution: float = NAVIGATION_GRID_RESOLUTION,
    minimum_radius: float = 0.28,
    max_search_distance: float = DOCKING_MAX_SEARCH_DISTANCE,
) -> tuple[np.ndarray, float]:
    """Find a reachable object-facing pose without convexifying the support.

    A convex hull is a useful fast path for ordinary rectangular tables, but
    it erases the accessible inner boundary of L/U-shaped counters.  This
    fallback samples a small, deterministic set of rays around the target and
    delegates planar footprint collision and route checks to the grid navigator.
    The ray facing the robot's current side is preferred, followed by left,
    right, opposite, and the four diagonals.
    """

    object_xy = np.asarray(object_xy, dtype=np.float64).reshape(2)
    toward_base = np.asarray(reference_base_xy, dtype=np.float64).reshape(2) - object_xy
    norm = float(np.linalg.norm(toward_base))
    if norm < 1.0e-8:
        toward_base = np.array([1.0, 0.0], dtype=np.float64)
    else:
        toward_base /= norm
    left = np.array([-toward_base[1], toward_base[0]], dtype=np.float64)
    raw_directions = (
        toward_base,
        left,
        -left,
        -toward_base,
        toward_base + left,
        toward_base - left,
        -toward_base + left,
        -toward_base - left,
    )
    directions = tuple(direction / np.linalg.norm(direction) for direction in raw_directions)
    radius = float(minimum_radius)
    while radius <= float(max_search_distance) + 1.0e-9:
        for direction in directions:
            base_xy = object_xy + direction * radius
            yaw = float(np.arctan2(object_xy[1] - base_xy[1], object_xy[0] - base_xy[0]))
            pose = (float(base_xy[0]), float(base_xy[1]), yaw)
            if bool(full_map_pose_is_free(pose)):
                return base_xy, yaw
        radius += float(resolution)
    raise ValueError(
        "No target-radial Lift2 docking pose is reachable within "
        f"{max_search_distance:.2f}m of the target"
    )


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
    """Draw the exact XY geometry used by the project docking calculation."""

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
        XY convex hull, selects the hull edge nearest the object, and searches
        outward on a 0.02 m grid, up to 0.80 m from that edge, for the closest
        pose whose Lift2 chassis/torso footprint overlaps neither the support
        point-cloud grid nor the navigator's full scene occupancy grid. If a
        concave or partial support observation makes that hull-derived pose
        unreachable, a bounded target-radial search checks robot-facing, side,
        opposite, and diagonal approaches with the same grid planner. Arms
        and grippers are excluded from docking clearance.

    Raises:
        ValueError: Neither the support-edge search nor the target-radial
            search finds a footprint-free reachable pose within its 0.80 m
            search bounds.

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

    # Docking is defined by chassis/torso clearance.  Using the complete
    # instantaneous arm projection makes this geometric primitive depend on
    # whether an arm happens to be carrying an object above the tabletop.
    # Manipulation plans arm motion separately, so use the stable body
    # footprint, and carry that exact
    # collision model into navigate_to_pose.
    footprint = _current_lift2_body_footprint(ctx, include_payload=True)
    # A bound benchmark tool must never silently fall back to the local
    # support-only map: that is precisely how get_navigation_pose could return
    # a pose which navigate_to_pose immediately rejected.  ``ctx=None`` is
    # retained only for the pure geometry/unit-test entry point.
    full_map_check_count = 0

    def full_map_pose_is_free(pose):
        nonlocal full_map_check_count
        full_map_check_count += 1
        return ctx.navigation.navigation_pose_is_reachable(
            pose, footprint_scope="body"
        )

    full_map_checker = None if ctx is None else full_map_pose_is_free
    docking_mode = "support_hull_edge"
    try:
        base_xy, yaw = _nearest_point_cloud_docking_pose(
            table_polygon,
            best_edge_point,
            outward,
            object_xy,
            footprint,
            full_map_pose_is_free=full_map_checker,
        )
    except ValueError as hull_error:
        if full_map_checker is None:
            raise
        base_position, _, _ = ctx.navigation.get_robot_position()
        try:
            base_xy, yaw = _target_radial_docking_pose(
                object_xy,
                np.asarray(base_position, dtype=np.float64)[:2],
                full_map_checker,
            )
        except ValueError as radial_error:
            raise ValueError(
                f"{hull_error}; radial fallback also failed: {radial_error}"
            ) from radial_error
        docking_mode = "target_radial_fallback"
    if ctx is not None and full_map_check_count == 0:
        raise RuntimeError("Full navigation map was not consulted for docking pose")
    if ctx is not None:
        remember = getattr(
            ctx.navigation, "remember_navigation_pose_footprint", None
        )
        if remember is not None:
            remember((float(base_xy[0]), float(base_xy[1]), yaw))
        report = getattr(ctx.navigation, "_report", None)
        if callable(report):
            report(
                "navigation_pose_selection",
                docking_mode=docking_mode,
                full_map_check_count=full_map_check_count,
                selected_pose_xyyaw=[float(base_xy[0]), float(base_xy[1]), float(yaw)],
            )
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
    return float(base_xy[0]), float(base_xy[1]), float(yaw)


def get_robot_position(
    ctx: ToolContext,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return base world XYZ, its XYZW quaternion, and yaw in radians.

    The quaternion maps base-local vectors into world coordinates. Yaw is the
    base +X heading, measured from world +X about world +Z. For a level base,
    base +X points along (cos(yaw), sin(yaw), 0) in world coordinates.
    """
    return ctx.navigation.get_robot_position()


def get_room_context(ctx: ToolContext) -> dict:
    """Identify the current room and save the runtime occupancy-grid floorplan."""

    return ctx.navigation.get_room_context()


def get_room_navigation_route(ctx: ToolContext, destination: str) -> dict:
    """Plan a route to a fixed room transfer or observation point."""

    return ctx.navigation.get_room_navigation_route(destination)


def measure_surface_clearance(
    ctx: ToolContext,
    P_surface: np.ndarray,
    surface_kind: str = "tabletop_edge",
) -> dict:
    """Measure body clearance to a segmented support or vertical obstacle.

    This is an observation-only geometry primitive.  It does not move the
    lift, base, head, or arms and it does not invoke a perception service.
    The caller supplies the current world-frame segmented point cloud.
    """

    from scipy.spatial import ConvexHull, QhullError

    kind = str(surface_kind).strip().lower()
    if kind not in {"tabletop_edge", "vertical_front"}:
        raise ValueError(
            "surface_kind must be 'tabletop_edge' or 'vertical_front'"
        )
    points = np.asarray(P_surface, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError(
            f"P_surface must be a world-frame array shaped (N, 3), got {points.shape}"
        )
    points = points[np.all(np.isfinite(points), axis=1)]
    if len(points) < 3:
        raise ValueError("P_surface needs at least three finite points")
    xy = points[:, :2]
    try:
        polygon = xy[ConvexHull(xy).vertices]
    except QhullError as exc:
        raise ValueError("P_surface has no stable XY boundary") from exc

    position, _, yaw = ctx.navigation.get_robot_position()
    base_xy = np.asarray(position[:2], dtype=np.float64)
    best_distance = np.inf
    best_edge_index = -1
    best_edge_point = None
    for index in range(len(polygon)):
        edge_point = _closest_point_on_segment(
            base_xy, polygon[index], polygon[(index + 1) % len(polygon)]
        )
        distance = float(np.linalg.norm(base_xy - edge_point))
        if distance < best_distance:
            best_distance = distance
            best_edge_index = index
            best_edge_point = edge_point
    if best_edge_point is None or best_distance <= 1.0e-6:
        raise ValueError("Robot base is on or inside an ambiguous surface boundary")

    outward = (base_xy - best_edge_point) / best_distance
    toward_surface = -outward
    body_footprint = _current_lift2_body_footprint(ctx)
    body_extent = body_footprint.support_distance(toward_surface, yaw=float(yaw))
    body_clearance = best_distance - body_extent
    edge_start = polygon[best_edge_index]
    edge_end = polygon[(best_edge_index + 1) % len(polygon)]
    return {
        "success": True,
        "surface_kind": kind,
        "body_clearance_m": float(body_clearance),
        "base_center_to_surface_boundary_m": float(best_distance),
        "body_extent_toward_surface_m": float(body_extent),
        "surface_boundary_point_world_xy": best_edge_point.tolist(),
        "surface_edge_world_xy": [edge_start.tolist(), edge_end.tolist()],
        "outward_normal_world_xy": outward.tolist(),
        "recommended_forward_direction_world_xy": toward_surface.tolist(),
        "base_pose_world_xyyaw": [
            float(base_xy[0]),
            float(base_xy[1]),
            float(yaw),
        ],
        "point_count": int(len(points)),
        "measurement_model": "segmented_xy_convex_hull_to_chassis_torso_footprint",
        "arms_and_grippers_excluded": True,
    }


def navigate_relative(
    ctx: ToolContext,
    forward_m: float = 0.0,
    lateral_m: float = 0.0,
    delta_yaw: float = 0.0,
    *,
    final_xy_tolerance: float = 0.01,
    final_yaw_tolerance: float = math.radians(3.0),
) -> dict:
    """Execute one robot-local base goal within tolerance, without fallback poses."""

    return ctx.navigation.navigate_relative(
        forward_m=forward_m,
        lateral_m=lateral_m,
        delta_yaw=delta_yaw,
        final_xy_tolerance=final_xy_tolerance,
        final_yaw_tolerance=final_yaw_tolerance,
    )


def find_object_base_rotate(ctx: ToolContext, object_name: str) -> bool:
    return bool(ctx.navigation.find_object_base_rotate(object_name))


def navigate_to_pose(ctx: ToolContext, pose_2d):
    """Navigate toward a requested world-frame base pose with A* planning.

    Args:
        pose_2d: Requested mobile-base goal ``(x, y, yaw)`` in world
            coordinates.

    Returns:
        A diagnostic mapping. The tool first tries the requested pose, then
        nearby poses 10 cm left, right, back, and forward in the requested
        pose frame. ``success=True`` only when the original ``pose_2d`` is
        reached. Reaching a nearby pose is reported with ``success=False`` and
        ``alternative_candidate_reached=True`` so the caller retains control
        over whether to continue from that pose.

        ``candidate_attempts`` records planning and execution results for every
        attempted candidate. If all five candidates fail, ``success=False``.
        ``selected_candidate_is_requested_goal`` is true only for candidate 1.
        ``next_action_allowed`` remains a recommendation, not a runtime gate;
        the calling agent makes the final decision.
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
            "(x, y, yaw). It combines those point clouds and the Lift2 body "
            "model with the runtime occupancy-grid route planner: median object "
            "center and a 0.02 m docking search. It first "
            "tries the nearest convex-hull edge; for concave/partial supports "
            "it falls back to a bounded target-radial search over robot-facing, "
            "side, opposite, and diagonal approaches. Every returned pose is "
            "checked by navigate_to_pose's planar occupancy-grid planner within "
            "the 0.80 m search bounds. Arms and grippers are excluded; current "
            "free manipulation props are excluded from both environment occupancy "
            "and robot footprint, regardless of grasp state. Furniture, appliances, "
            "walls and articulated doors/drawers remain obstacles. Raises "
            "ValueError when neither search finds a footprint-free reachable "
            "pose within its 0.80 m search bounds. A returned pose does not "
            "verify arm reachability, manipulation success or full 3D clearance."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_navigation_pose",
    ),
    definition(
        "lift2.get_robot_position@1",
        get_robot_position,
        summary=(
            "Return base world XYZ, its XYZW quaternion, and yaw in radians. "
            "The quaternion maps base-local vectors into world coordinates. "
            "Yaw is the base +X heading about world +Z; for a level base, "
            "base +X points along (cos(yaw), sin(yaw), 0) in world coordinates."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_robot_position",
        required_capabilities=("base_state",),
    ),
    definition(
        "lift2.get_room_context@1",
        get_room_context,
        summary=(
            "Return the current semantic room (kitchen, living_room, "
            "dining_room, or bedroom), all named fixed destinations, and a "
            "saved floorplan image made from navigate_to_pose's 2 cm "
            "occupancy grid with the robot marked. The grid approximates scene "
            "geometry; it is not a live full-3D collision guarantee. This tool "
            "only observes. Read current_room, which can be None."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_room_context",
        required_capabilities=("base_state",),
    ),
    definition(
        "lift2.get_room_navigation_route@1",
        get_room_navigation_route,
        summary=(
            "Plan a planar footprint/grid-checked route from the current base pose to a "
            "named fixed destination such as 'kitchen.transfer' or "
            "'living_room.observation_1'. Returns the world-frame goal, route "
            "waypoints, distance, and route map but performs no motion. Pass "
            "a successful returned mapping directly to navigate_to_pose to execute "
            "it. Planning and execution use the chassis/torso, excluding arm/gripper "
            "projections and free manipulation props. Read "
            "success explicitly. The route does not prove completed navigation, "
            "future contact retention or full 3D clearance."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.get_room_navigation_route",
        required_capabilities=("base_state",),
    ),
    definition(
        "lift2.measure_surface_clearance@1",
        measure_surface_clearance,
        summary=(
            "Observation-only fine-docking primitive. Given a segmented "
            "world-frame surface point cloud P_surface shaped (N,3), report "
            "the signed clearance from its nearest XY boundary to the Lift2 "
            "chassis/torso collision footprint; arms and grippers are excluded. "
            "surface_kind is 'tabletop_edge' or 'vertical_front'. The tool "
            "does not move any joint and does not call a vision model. This "
            "estimate depends on the supplied partial surface and body model; "
            "it does not verify full-scene clearance or a safe next movement."
        ),
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.measure_surface_clearance",
        required_capabilities=("base_state",),
    ),
    definition(
        "lift2.navigate_relative@1",
        navigate_relative,
        summary=(
            "Attempt one bounded base adjustment in the robot's current "
            "local frame: +forward_m is forward, +lateral_m is left, and "
            "+delta_yaw turns left. Translation is limited to 1 m and yaw "
            "to 45 degrees per call. It uses the same full-scene 2 cm "
            "occupancy map and Lift2 footprint as navigate_to_pose, tries no "
            "fallback candidates, and reports success only within 0.01 m and "
            "3 degrees by default. Optional final_xy_tolerance (0.002..0.01 m) "
            "and final_yaw_tolerance (0.25..3 degrees, in radians) can tighten "
            "the goal. Intermediate path is not guaranteed to be a hinge arc. "
            "Read the result's success field."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.navigate_relative",
        required_capabilities=("base_motion", "base_state"),
    ),
    definition(
        "lift2.find_object_base_rotate@1",
        find_object_base_rotate,
        summary=(
            "Search up to five base headings for a SAM3 text-prompt detection "
            "with score >0.1, stopping at the first reported detection. May reuse "
            "a positive or negative cached result within 0.03 m/5 degrees of the "
            "cached base pose without scanning. True is a model detection, not "
            "verified identity; False does not prove the object is absent."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.find_object_base_rotate",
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
            "Navigate toward a requested world-frame (x, y, yaw) using five "
            "candidates: the requested goal followed by poses 10 cm left, "
            "right, back, and forward in its local frame. "
            "Each candidate route is checked once before execution by sweeping "
            "the selected current Lift2 body/full footprint over the furniture/appliance/"
            "wall obstacle grid, including articulated doors/drawers. Free manipulation "
            "props are excluded from both occupancy and robot footprint in every grasp state. "
            "Execution monitors bilateral contact; loss stops motion, refreshes "
            "state and returns PAYLOAD_CONTACT_LOST without another candidate. "
            "It performs no online collision replanning. "
            "Read the explicit success field, not bool(result). success=True "
            "only when the requested goal is reached within its tolerances. "
            "Grid/footprint checks are not full-3D or future collision guarantees. A reached "
            "nearby pose returns success=False and "
            "alternative_candidate_reached=True; inspect candidate_number, "
            "selected_candidate_pose, requested_goal_reached, movement_performed, "
            "and candidate_attempts, then let the calling agent decide what to "
            "do next."
        ),
        side_effect="robot_motion",
        conformance_ref="configs/agent_tools/contracts/lift2_tool_contract.json#tools.navigate_to_pose",
        required_capabilities=(
            "base_motion",
            "base_state",
        ),
    ),
)

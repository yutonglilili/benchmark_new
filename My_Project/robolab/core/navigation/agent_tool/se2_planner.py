# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Lift2-footprint-aware planar pose planning."""

from __future__ import annotations

import heapq
import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from robolab.core.navigation.agent_tool.footprint import (
    PlanarFootprint,
    SweepResult,
    interpolate_pose_segment,
    validate_swept_path,
)
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid


@dataclass(frozen=True)
class FootprintPlanningConfig:
    yaw_bins: int = 36
    allow_diagonal: bool = True
    prevent_corner_cutting: bool = True
    allow_start_overlap_escape: bool = False


@dataclass(frozen=True)
class FootprintPlannedPath:
    start_xy: tuple[float, float]
    start_yaw: float
    goal_xy: tuple[float, float]
    goal_yaw: float
    start_cell: tuple[int, int]
    goal_cell: tuple[int, int]
    snapped_start: bool
    snapped_goal: bool
    cells: list[tuple[int, int]]
    path_xy: list[tuple[float, float]]
    waypoints_xy: list[tuple[float, float]]
    waypoints_xyyaw: list[tuple[float, float, float]]
    length: float
    cost: float
    planning_time_s: float
    sweep: SweepResult


def plan_footprint_path(
    grid: OccupancyGrid,
    footprint: PlanarFootprint,
    start_xyyaw: tuple[float, float, float],
    goal_xyyaw: tuple[float, float, float],
    config: FootprintPlanningConfig | None = None,
    *,
    check_execution: Callable[[], None] | None = None,
) -> FootprintPlannedPath:
    """Plan translations and in-place rotations against the exact grid mask."""

    started = time.perf_counter()
    if check_execution is not None:
        check_execution()
    config = config or FootprintPlanningConfig()
    if config.yaw_bins < 8:
        raise ValueError("Footprint planning requires at least eight yaw bins")
    start = np.asarray(start_xyyaw, dtype=np.float64).reshape(3)
    goal = np.asarray(goal_xyyaw, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(start)) or not np.all(np.isfinite(goal)):
        raise ValueError("Footprint path poses must be finite")
    start_cell = grid.world_to_grid(start[:2], clamp=False)
    goal_cell = grid.world_to_grid(goal[:2], clamp=False)
    if not grid.in_bounds(start_cell):
        raise ValueError(f"Start pose is outside the navigation map: {start_cell}")
    if not grid.in_bounds(goal_cell):
        raise ValueError(f"Goal pose is outside the navigation map: {goal_cell}")
    planning_grid = grid
    start_overlap_cells, start_outside_count = footprint.overlap_cells(grid, start)
    if start_outside_count:
        raise ValueError("Start footprint extends outside the navigation map")
    if start_overlap_cells:
        if not config.allow_start_overlap_escape:
            raise ValueError("Start footprint overlaps the obstacle grid")
        # A robot that docked legally beside furniture can be a false positive
        # in the conservative 2-D projection when an elevated arm extends over
        # a table.  Permit it to leave only the cells already covered at the
        # measured start pose.  Every other obstacle remains active.
        planning_grid = OccupancyGrid(
            resolution=grid.resolution,
            origin_xy=grid.origin_xy,
            occupied=grid.occupied.copy(),
            inflated=None if grid.inflated is None else grid.inflated.copy(),
            ignored=None if grid.ignored is None else grid.ignored.copy(),
            metadata=dict(grid.metadata),
        )
        for row, col in start_overlap_cells:
            planning_grid.occupied[row, col] = False
            if planning_grid.inflated is not None:
                planning_grid.inflated[row, col] = False
    if footprint.collides(grid, goal):
        raise ValueError("Goal footprint overlaps the obstacle grid")
    if not _raw_grid_path_exists(
        planning_grid,
        start_cell,
        goal_cell,
        allow_diagonal=config.allow_diagonal,
        prevent_corner_cutting=config.prevent_corner_cutting,
        check_execution=check_execution,
    ):
        raise ValueError(
            f"No footprint-safe path found from {start_cell} to {goal_cell}"
        )

    yaw_step = 2.0 * math.pi / config.yaw_bins
    footprint_radius = footprint.radius
    if check_execution is not None:
        check_execution()
    # Preserve the requested heading for fine docking. Rounding a safe
    # continuous pose to a ten-degree bin can put it inside nearby furniture.
    # The original full-footprint sweep, including intermediate poses, remains
    # authoritative; endpoint clearance alone never admits a movement.
    if not start_overlap_cells and math.dist(start[:2], goal[:2]) <= 1.0:
        direct_route = [tuple(float(v) for v in start), tuple(float(v) for v in goal)]
        direct_sweep = validate_swept_path(planning_grid, footprint, direct_route,
                                         yaw_step=yaw_step * 0.5)
        if check_execution is not None:
            check_execution()
        if direct_sweep.collision_free:
            samples = interpolate_pose_segment(start, goal,
                translation_step=grid.resolution * 0.5, yaw_step=yaw_step * 0.5)
            cells = list(dict.fromkeys(grid.world_to_grid(p[:2]) for p in samples))
            xy = [(p[0], p[1]) for p in direct_route]
            length = math.dist(start[:2], goal[:2])
            yaw_delta = abs(math.atan2(math.sin(goal[2] - start[2]),
                                      math.cos(goal[2] - start[2])))
            return FootprintPlannedPath(
                start_xy=tuple(start[:2]), start_yaw=float(start[2]),
                goal_xy=tuple(goal[:2]), goal_yaw=float(goal[2]),
                start_cell=start_cell, goal_cell=goal_cell,
                snapped_start=False, snapped_goal=False, cells=cells,
                path_xy=xy, waypoints_xy=xy, waypoints_xyyaw=direct_route,
                length=length, cost=length + footprint_radius * yaw_delta,
                planning_time_s=time.perf_counter() - started, sweep=direct_sweep)

    def yaw_index(yaw: float) -> int:
        return int(round((float(yaw) % (2.0 * math.pi)) / yaw_step)) % config.yaw_bins

    def yaw_value(index: int) -> float:
        value = (int(index) % config.yaw_bins) * yaw_step
        return math.atan2(math.sin(value), math.cos(value))

    start_state = (*start_cell, yaw_index(float(start[2])))
    goal_state = (*goal_cell, yaw_index(float(goal[2])))
    yaw_values = [yaw_value(index) for index in range(config.yaw_bins)]
    free_cache: dict[tuple[int, int, int], bool] = {}
    collision_maps: dict[float, np.ndarray] = {}
    transition_cache: dict[
        tuple[tuple[int, int, int], tuple[int, int, int]], bool
    ] = {}

    def state_pose(state: tuple[int, int, int]) -> tuple[float, float, float]:
        x, y = grid.grid_to_world((state[0], state[1]))
        return x, y, yaw_values[state[2]]

    def pose_free(pose: tuple[float, float, float]) -> bool:
        # The map and footprint are fixed for this search. Compute each yaw's
        # exact raster collision map once instead of checking all footprint
        # offsets separately for every expanded pose. Use the same yaw key as
        # occupied_offsets, including intermediate transition-sweep angles.
        row, col = planning_grid.world_to_grid(pose[:2], clamp=False)
        yaw = math.atan2(math.sin(pose[2]), math.cos(pose[2]))
        key = round(yaw, 8)
        blocked = collision_maps.get(key)
        if blocked is None:
            blocked = footprint.collision_map(planning_grid, pose[2])
            collision_maps[key] = blocked
        return not bool(blocked[row, col])

    def state_free(state: tuple[int, int, int]) -> bool:
        cached = free_cache.get(state)
        if cached is not None:
            return cached
        row, col, _ = state
        free = planning_grid.in_bounds((row, col)) and pose_free(state_pose(state))
        free_cache[state] = free
        return free

    def endpoint_states(exact, nearest, *, departing=False):
        if state_free(nearest):
            return {nearest: 0.0}
        # A colliding rounded goal can never be inserted into the search.
        # Connect nearby free lattice states to the actual continuous endpoint
        # instead of exhaustively searching for an impossible representation.
        connected = {}
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                for dyaw in (-1, 0, 1):
                    if check_execution is not None:
                        check_execution()
                    state = (nearest[0] + dr, nearest[1] + dc,
                             (nearest[2] + dyaw) % config.yaw_bins)
                    if not state_free(state):
                        continue
                    pose = state_pose(state)
                    route = [exact, pose] if departing else [pose, exact]
                    if validate_swept_path(planning_grid, footprint, route,
                                          yaw_step=yaw_step * 0.5).collision_free:
                        yaw_delta = abs(math.atan2(math.sin(pose[2] - exact[2]),
                                                  math.cos(pose[2] - exact[2])))
                        connected[state] = math.dist(pose[:2], exact[:2]) + footprint_radius * yaw_delta
        if not connected:
            raise ValueError('No collision-free lattice connector for continuous navigation endpoint')
        return connected

    starts = ({start_state: 0.0} if start_overlap_cells else
              endpoint_states(tuple(start), start_state, departing=True))
    goals = endpoint_states(tuple(goal), goal_state)
    endpoint_connector_used = set(starts) != {start_state} or set(goals) != {goal_state}

    def transition_free(
        current: tuple[int, int, int], neighbor: tuple[int, int, int]
    ) -> bool:
        key = tuple(sorted((current, neighbor)))
        cached = transition_cache.get(key)
        if cached is not None:
            return cached
        if not state_free(neighbor):
            transition_cache[key] = False
            return False
        samples = interpolate_pose_segment(
            state_pose(current), state_pose(neighbor),
            translation_step=planning_grid.resolution * 0.5,
            yaw_step=yaw_step * 0.5,
        )
        collision_free = all(pose_free(pose) for pose in samples)
        transition_cache[key] = collision_free
        return collision_free

    moves = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    if config.allow_diagonal:
        moves.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])

    def neighbors(state: tuple[int, int, int]):
        row, col, yaw_bin = state
        for yaw_delta in (-1, 1):
            neighbor = (row, col, (yaw_bin + yaw_delta) % config.yaw_bins)
            if neighbor in closed:
                continue
            if transition_free(state, neighbor):
                yield neighbor, footprint_radius * yaw_step
        for dr, dc in moves:
            neighbor = (row + dr, col + dc, yaw_bin)
            # The search never reopens closed states. Skip their geometric
            # transitions here instead of computing them and discarding below.
            if neighbor in closed:
                continue
            if not grid.in_bounds((neighbor[0], neighbor[1])):
                continue
            if dr and dc and config.prevent_corner_cutting:
                if not state_free((row + dr, col, yaw_bin)) or not state_free(
                    (row, col + dc, yaw_bin)
                ):
                    continue
            if transition_free(state, neighbor):
                yield neighbor, math.hypot(dr, dc) * grid.resolution

    def heuristic(state: tuple[int, int, int]) -> float:
        xy_cost = math.hypot(state[0] - goal_state[0], state[1] - goal_state[1]) * grid.resolution
        bin_delta = abs(state[2] - goal_state[2])
        bin_delta = min(bin_delta, config.yaw_bins - bin_delta)
        return xy_cost + footprint_radius * bin_delta * yaw_step

    came_from: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    g_score = dict(starts)
    open_heap = [(cost + heuristic(state), cost, state) for state, cost in starts.items()]
    heapq.heapify(open_heap)
    closed: set[tuple[int, int, int]] = set()
    reached_state = None
    while open_heap:
        if check_execution is not None:
            check_execution()
        _, current_cost, current = heapq.heappop(open_heap)
        if current in closed:
            continue
        if current in goals:
            reached_state = current
            break
        closed.add(current)
        for neighbor, step_cost in neighbors(current):
            if neighbor in closed:
                continue
            tentative = current_cost + step_cost
            if tentative < g_score.get(neighbor, math.inf):
                came_from[neighbor] = current
                g_score[neighbor] = tentative
                heapq.heappush(
                    open_heap,
                    (tentative + heuristic(neighbor), tentative, neighbor),
                )
    if reached_state is None:
        raise ValueError(
            f"No footprint-safe path found from {start_cell} to {goal_cell}"
        )

    states = [reached_state]
    while states[-1] in came_from:
        states.append(came_from[states[-1]])
    states.reverse()
    discrete_poses = [state_pose(state) for state in states]
    route = [tuple(float(value) for value in start)]
    route.extend(discrete_poses if endpoint_connector_used else discrete_poses[1:-1])
    route.append(tuple(float(value) for value in goal))
    if len(states) == 1 and not endpoint_connector_used:
        route = [tuple(float(value) for value in start), tuple(float(value) for value in goal)]
    route = _deduplicate_poses(route)
    sweep = validate_swept_path(
        planning_grid,
        footprint,
        route,
        yaw_step=yaw_step * 0.5,
    )
    if not sweep.collision_free:
        raise ValueError(
            "Planned footprint sweep overlaps the obstacle grid at "
            f"{sweep.first_collision_pose}"
        )
    if start_overlap_cells:
        # Once the conservative footprint has fully left the initial overlap,
        # it may not enter those temporarily cleared cells again.  This makes
        # the exception an escape prefix, not a permanent hole in the map.
        sampled_route: list[tuple[float, float, float]] = []
        for lhs, rhs in zip(route, route[1:], strict=False):
            segment = interpolate_pose_segment(
                lhs,
                rhs,
                translation_step=grid.resolution * 0.5,
                yaw_step=yaw_step * 0.5,
            )
            sampled_route.extend(segment if not sampled_route else segment[1:])
        escaped = False
        for pose in sampled_route:
            overlap_cells, outside_count = footprint.overlap_cells(grid, pose)
            if outside_count or not overlap_cells.issubset(start_overlap_cells):
                raise ValueError(
                    "Start-overlap escape entered a new obstacle cell"
                )
            if not overlap_cells:
                escaped = True
            elif escaped:
                raise ValueError(
                    "Start-overlap escape re-entered the initial obstacle cells"
                )

    cells = [(state[0], state[1]) for state in states]
    path_xy = [grid.grid_to_world(cell) for cell in cells]
    waypoints_xy = [(pose[0], pose[1]) for pose in route]
    return FootprintPlannedPath(
        start_xy=(float(start[0]), float(start[1])),
        start_yaw=float(start[2]),
        goal_xy=(float(goal[0]), float(goal[1])),
        goal_yaw=float(goal[2]),
        start_cell=start_cell,
        goal_cell=goal_cell,
        snapped_start=False,
        snapped_goal=False,
        cells=cells,
        path_xy=path_xy,
        waypoints_xy=waypoints_xy,
        waypoints_xyyaw=route,
        length=_polyline_length(path_xy),
        cost=float(g_score[reached_state] + goals[reached_state]),
        planning_time_s=time.perf_counter() - started,
        sweep=sweep,
    )


def _deduplicate_poses(
    poses: list[tuple[float, float, float]],
) -> list[tuple[float, float, float]]:
    result = []
    for pose in poses:
        normalized = (
            float(pose[0]),
            float(pose[1]),
            math.atan2(math.sin(float(pose[2])), math.cos(float(pose[2]))),
        )
        if result:
            previous = result[-1]
            yaw_error = math.atan2(
                math.sin(normalized[2] - previous[2]),
                math.cos(normalized[2] - previous[2]),
            )
            if math.dist(normalized[:2], previous[:2]) < 1.0e-9 and abs(yaw_error) < 1.0e-9:
                continue
        result.append(normalized)
    return result


def _polyline_length(points: list[tuple[float, float]]) -> float:
    return float(sum(math.dist(lhs, rhs) for lhs, rhs in zip(points, points[1:])))


def _raw_grid_path_exists(
    grid: OccupancyGrid,
    start: tuple[int, int],
    goal: tuple[int, int],
    *,
    allow_diagonal: bool,
    prevent_corner_cutting: bool,
    check_execution: Callable[[], None] | None = None,
) -> bool:
    """Reject obstacle-disconnected goals before expanding SE(2) states.

    This is only a necessary-condition check against the raw obstacle grid.
    It never accepts a route and does not replace detailed footprint sweeps.
    """

    if start == goal:
        return True
    moves = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    if allow_diagonal:
        moves.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])
    queue = deque([start])
    visited = {start}
    while queue:
        if check_execution is not None:
            check_execution()
        row, col = queue.popleft()
        for dr, dc in moves:
            neighbor = row + dr, col + dc
            if neighbor in visited or not grid.in_bounds(neighbor):
                continue
            if grid.occupied[neighbor]:
                continue
            if dr and dc and prevent_corner_cutting:
                if grid.occupied[row + dr, col] or grid.occupied[row, col + dc]:
                    continue
            if neighbor == goal:
                return True
            visited.add(neighbor)
            queue.append(neighbor)
    return False

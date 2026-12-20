# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Lift2-footprint-aware planar pose planning."""

from __future__ import annotations

import heapq
import math
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from scipy import ndimage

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


@dataclass
class ReachabilityCache:
    """Owned by one immutable map, footprint, start pose and planner configuration."""
    collision_maps: dict = field(default_factory=dict)
    rotations: dict = field(default_factory=dict)
    raw_components: np.ndarray | None = None
    reachable: np.ndarray | None = None
    exhausted: set | None = None
    snapshot: tuple | None = None


def plan_footprint_path(
    grid: OccupancyGrid,
    footprint: PlanarFootprint,
    start_xyyaw: tuple[float, float, float],
    goal_xyyaw: tuple[float, float, float],
    config: FootprintPlanningConfig | None = None,
    *,
    check_execution: Callable[[], None] | None = None,
    cache: ReachabilityCache | None = None,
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
    cache = cache if cache is not None else ReachabilityCache()
    snapshot = (id(grid), id(footprint), tuple(start), config)
    if cache.snapshot is not None and cache.snapshot != snapshot:
        raise ValueError("A navigation cache cannot span different planning snapshots")
    cache.snapshot = snapshot
    diagonal = config.allow_diagonal and not config.prevent_corner_cutting
    # Without corner cutting every allowed diagonal also has a two-edge
    # cardinal path. Label the raw grid once for all docking candidates.
    if cache.raw_components is None:
        cache.raw_components = ndimage.label(
            ~planning_grid.occupied, ndimage.generate_binary_structure(2, 2 if diagonal else 1))[0]
    if (start_cell != goal_cell and cache.raw_components[start_cell]
            != cache.raw_components[goal_cell]):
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
    def collision_map(yaw):
        key = round(math.atan2(math.sin(yaw), math.cos(yaw)), 8)
        if key not in cache.collision_maps:
            cache.collision_maps[key] = footprint.collision_map(planning_grid, yaw)
        return cache.collision_maps[key]

    def state_pose(state: tuple[int, int, int]) -> tuple[float, float, float]:
        x, y = grid.grid_to_world((state[0], state[1]))
        return x, y, yaw_values[state[2]]

    masks = {}

    def state_free(state):
        row, col, angle = state
        if not grid.in_bounds((row, col)):
            return False
        if angle not in masks:
            masks[angle] = collision_map(yaw_values[angle])
        return not masks[angle][row, col]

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

    def rotation_free(current, neighbor):
        # An in-place turn visits the same intermediate angles at every cell.
        key = current[2], neighbor[2]
        if key not in cache.rotations:
            samples = interpolate_pose_segment(
                (0., 0., yaw_values[key[0]]), (0., 0., yaw_values[key[1]]),
                translation_step=grid.resolution * 0.5, yaw_step=yaw_step * 0.5)
            cache.rotations[key] = np.logical_or.reduce([collision_map(p[2]) for p in samples])
        return not cache.rotations[key][current[:2]]

    def connected_region():
        # Conservative SE(2) flood fill. It permits every adjacent yaw
        # transition with free endpoints, so only disconnection proves failure.
        # Continuous sweeps and the exact A* below still certify every path.
        free = np.stack([~collision_map(yaw) for yaw in yaw_values])
        seed = np.zeros_like(free)
        for row, col, angle in starts:
            seed[angle, row, col] = True
        structure = ndimage.generate_binary_structure(3, 1)
        if diagonal:
            structure[1] = True
        while True:
            if check_execution is not None:
                check_execution()
            region = ndimage.binary_propagation(seed, structure=structure, mask=free)
            # Connect yaw bin zero to the final bin across the wrap boundary.
            wrap = (region[0] ^ region[-1]) & free[0] & free[-1]
            if not wrap.any():
                return region
            seed = region
            seed[0] |= wrap
            seed[-1] |= wrap

    def disconnected():
        if cache.exhausted is not None:
            return cache.exhausted.isdisjoint(goals)
        return cache.reachable is not None and not any(
            cache.reachable[k, i, j] for i, j, k in goals)

    if disconnected():
        raise ValueError(f"No footprint-safe path found from {start_cell} to {goal_cell}")

    moves = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    if config.allow_diagonal:
        moves.extend([(-1, -1), (-1, 1), (1, -1), (1, 1)])

    def neighbors(state: tuple[int, int, int]):
        row, col, yaw_bin = state
        for yaw_delta in (-1, 1):
            neighbor = (row, col, (yaw_bin + yaw_delta) % config.yaw_bins)
            if neighbor in closed:
                continue
            if rotation_free(state, neighbor):
                yield neighbor, footprint_radius * yaw_step
        if not state_free(state):
            return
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
            # A straight segment between adjacent cell centres can only
            # sample the endpoints or one of the two checked corner cells.
            if not state_free(neighbor):
                continue
            if dr and dc and not config.prevent_corner_cutting:
                samples = interpolate_pose_segment(state_pose(state), state_pose(neighbor),
                    translation_step=grid.resolution * 0.5, yaw_step=yaw_step * 0.5)
                if any(collision_map(p[2])[grid.world_to_grid(p[:2])] for p in samples):
                    continue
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
        if len(closed) == 512 and cache.reachable is None:
            cache.reachable = connected_region()
            if disconnected():
                raise ValueError(f"No footprint-safe path found from {start_cell} to {goal_cell}")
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
        cache.exhausted = closed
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

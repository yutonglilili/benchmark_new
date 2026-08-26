# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import heapq
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid


@dataclass(frozen=True)
class PathPlanningConfig:
    allow_diagonal: bool = True
    prevent_corner_cutting: bool = True
    snap_start_goal: bool = True
    max_snap_distance: float = 1.0
    simplify: bool = True
    clearance_weight: float = 2.0
    clearance_decay: float = 0.20


@dataclass(frozen=True)
class PlannedPath:
    start_xy: tuple[float, float]
    start_yaw: float | None
    goal_xy: tuple[float, float]
    goal_yaw: float | None
    start_cell: tuple[int, int]
    goal_cell: tuple[int, int]
    snapped_start: bool
    snapped_goal: bool
    cells: list[tuple[int, int]]
    path_xy: list[tuple[float, float]]
    waypoints_xy: list[tuple[float, float]]
    length: float
    cost: float
    planning_time_s: float


def plan_grid_path(
    grid: OccupancyGrid,
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    config: PathPlanningConfig,
    *,
    start_yaw: float | None = None,
    goal_yaw: float | None = None,
) -> PlannedPath:
    planning_started = time.perf_counter()
    if not math.isfinite(config.clearance_weight) or config.clearance_weight < 0.0:
        raise ValueError("clearance_weight must be non-negative")
    if not math.isfinite(config.clearance_decay) or config.clearance_decay <= 0.0:
        raise ValueError("clearance_decay must be positive")
    start_cell = grid.world_to_grid(start_xy, clamp=False)
    goal_cell = grid.world_to_grid(goal_xy, clamp=False)
    snapped_start = False
    snapped_goal = False

    if not grid.is_free(start_cell, inflated=True):
        if not config.snap_start_goal:
            raise ValueError(f"Start cell is not free: {start_cell}")
        snapped = _nearest_free_cell(grid, start_cell, config.max_snap_distance)
        if snapped is None:
            raise ValueError(f"No free start cell within {config.max_snap_distance:.3f}m of {start_cell}")
        start_cell = snapped
        snapped_start = True

    if not grid.is_free(goal_cell, inflated=True):
        if not config.snap_start_goal:
            raise ValueError(f"Goal cell is not free: {goal_cell}")
        snapped = _nearest_free_cell(grid, goal_cell, config.max_snap_distance)
        if snapped is None:
            raise ValueError(f"No free goal cell within {config.max_snap_distance:.3f}m of {goal_cell}")
        goal_cell = snapped
        snapped_goal = True

    clearance = _compute_clearance_map(grid)
    cells, cost = _astar(grid, start_cell, goal_cell, config, clearance)
    if not cells:
        raise ValueError(f"No path found from {start_cell} to {goal_cell}")

    path_xy = [grid.grid_to_world(cell) for cell in cells]
    waypoint_cells = _simplify_cells(grid, cells, config) if config.simplify else cells
    waypoints_xy = [grid.grid_to_world(cell) for cell in waypoint_cells]
    if waypoints_xy:
        if not snapped_start:
            waypoints_xy[0] = tuple(float(v) for v in start_xy)
        if not snapped_goal:
            waypoints_xy[-1] = tuple(float(v) for v in goal_xy)

    return PlannedPath(
        start_xy=tuple(float(v) for v in start_xy),
        start_yaw=start_yaw,
        goal_xy=tuple(float(v) for v in goal_xy),
        goal_yaw=goal_yaw,
        start_cell=start_cell,
        goal_cell=goal_cell,
        snapped_start=snapped_start,
        snapped_goal=snapped_goal,
        cells=cells,
        path_xy=path_xy,
        waypoints_xy=waypoints_xy,
        length=_polyline_length(path_xy),
        cost=float(cost),
        planning_time_s=time.perf_counter() - planning_started,
    )


def load_goal_from_dock(path: str | Path) -> tuple[tuple[float, float], float | None]:
    payload = json.loads(Path(path).read_text())
    best = payload.get("best")
    if not best:
        raise ValueError(f"Docking result has no best pose: {path}")
    xy = best.get("xy")
    if xy is None or len(xy) != 2:
        raise ValueError(f"Docking result best pose has invalid xy: {path}")
    yaw = best.get("yaw")
    return (float(xy[0]), float(xy[1])), float(yaw) if yaw is not None else None


def write_path_result(
    path: str | Path,
    *,
    map_path: str | Path,
    dock_path: str | Path | None,
    config: PathPlanningConfig,
    result: PlannedPath,
    final_goal_xy: tuple[float, float] | None = None,
    final_goal_yaw: float | None = None,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "map": str(map_path),
        "dock": str(dock_path) if dock_path is not None else None,
        "config": asdict(config),
        "path": _path_to_json(result),
    }
    if final_goal_xy is not None:
        payload["route"] = {
            "pre_dock_xy": list(result.goal_xy),
            "dock_xy": list(final_goal_xy),
            "dock_yaw": final_goal_yaw,
            "approach_length": math.dist(result.goal_xy, final_goal_xy),
        }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def render_path_debug(
    grid: OccupancyGrid,
    path: str | Path,
    *,
    result: PlannedPath,
    final_goal_xy: tuple[float, float] | None = None,
    final_goal_yaw: float | None = None,
    max_pixels: int = 2200,
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = np.full((grid.height, grid.width, 3), 255, dtype=np.uint8)
    if grid.inflated is not None:
        image[grid.inflated] = (185, 185, 185)
    image[grid.occupied] = (20, 20, 20)
    if grid.ignored is not None:
        image[grid.ignored & ~grid.occupied] = (220, 190, 120)
    image = np.flipud(image)

    scale = max(1, int(math.floor(max_pixels / max(grid.width, grid.height))))
    pil = Image.fromarray(image, mode="RGB")
    if scale > 1:
        pil = pil.resize((grid.width * scale, grid.height * scale), resample=Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(pil)

    raw_points = [_world_to_image(grid, xy, scale) for xy in result.path_xy]
    if len(raw_points) >= 2:
        draw.line(raw_points, fill=(240, 170, 40), width=max(1, scale))

    waypoint_points = [_world_to_image(grid, xy, scale) for xy in result.waypoints_xy]
    if len(waypoint_points) >= 2:
        draw.line(waypoint_points, fill=(30, 90, 230), width=max(2, scale * 2))
    for x, y in waypoint_points:
        radius = max(3, scale * 2)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(30, 90, 230))

    sx, sy = _world_to_image(grid, result.start_xy, scale)
    gx, gy = _world_to_image(grid, result.goal_xy, scale)
    marker_radius = max(5, scale * 3)
    draw.ellipse((sx - marker_radius, sy - marker_radius, sx + marker_radius, sy + marker_radius), fill=(40, 170, 90))
    draw.text((sx + marker_radius + 3, sy - marker_radius), "start", fill=(0, 110, 40))
    goal_label = "pre-dock" if final_goal_xy is not None else "goal"
    goal_color = (30, 90, 230) if final_goal_xy is not None else (220, 40, 40)
    draw.ellipse((gx - marker_radius, gy - marker_radius, gx + marker_radius, gy + marker_radius), fill=goal_color)
    draw.text((gx + marker_radius + 3, gy - marker_radius), goal_label, fill=goal_color)
    if final_goal_xy is not None:
        dx, dy = _world_to_image(grid, final_goal_xy, scale)
        draw.line((gx, gy, dx, dy), fill=(35, 170, 90), width=max(3, scale * 3))
        draw.ellipse((dx - marker_radius, dy - marker_radius, dx + marker_radius, dy + marker_radius), fill=(220, 40, 40))
        draw.text((dx + marker_radius + 3, dy - marker_radius), "dock", fill=(160, 0, 0))
        gx, gy = dx, dy
    display_goal_yaw = final_goal_yaw if final_goal_xy is not None else result.goal_yaw
    if display_goal_yaw is not None:
        arrow_len = max(14, scale * 8)
        draw.line((gx, gy, gx + math.cos(display_goal_yaw) * arrow_len, gy - math.sin(display_goal_yaw) * arrow_len), fill=(160, 0, 0), width=max(2, scale))

    _draw_path_legend(draw)
    pil.save(path)


def _astar(
    grid: OccupancyGrid,
    start: tuple[int, int],
    goal: tuple[int, int],
    config: PathPlanningConfig,
    clearance: np.ndarray,
) -> tuple[list[tuple[int, int]], float]:
    g_score = np.full((grid.height, grid.width), np.inf, dtype=float)
    closed = np.zeros((grid.height, grid.width), dtype=bool)
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    g_score[start] = 0.0
    open_heap: list[tuple[float, float, tuple[int, int]]] = []
    heapq.heappush(open_heap, (_heuristic(start, goal, grid.resolution), 0.0, start))

    while open_heap:
        _, current_cost, current = heapq.heappop(open_heap)
        if closed[current]:
            continue
        if current == goal:
            return _reconstruct_path(came_from, current), current_cost
        closed[current] = True

        for neighbor, step_cost in _neighbors(grid, current, config):
            if closed[neighbor]:
                continue
            mean_clearance = 0.5 * (float(clearance[current]) + float(clearance[neighbor]))
            clearance_penalty = 1.0 + config.clearance_weight * math.exp(
                -mean_clearance / config.clearance_decay
            )
            tentative = current_cost + step_cost * clearance_penalty
            if tentative < g_score[neighbor]:
                came_from[neighbor] = current
                g_score[neighbor] = tentative
                priority = tentative + _heuristic(neighbor, goal, grid.resolution)
                heapq.heappush(open_heap, (priority, tentative, neighbor))
    return [], math.inf


def _neighbors(grid: OccupancyGrid, cell: tuple[int, int], config: PathPlanningConfig):
    moves = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0)]
    if config.allow_diagonal:
        diagonal_cost = math.sqrt(2.0)
        moves.extend([(-1, -1, diagonal_cost), (-1, 1, diagonal_cost), (1, -1, diagonal_cost), (1, 1, diagonal_cost)])
    row, col = cell
    for dr, dc, cost in moves:
        neighbor = (row + dr, col + dc)
        if not grid.is_free(neighbor, inflated=True):
            continue
        if dr != 0 and dc != 0 and config.prevent_corner_cutting:
            if not grid.is_free((row + dr, col), inflated=True) or not grid.is_free((row, col + dc), inflated=True):
                continue
        yield neighbor, cost * grid.resolution


def _nearest_free_cell(grid: OccupancyGrid, cell: tuple[int, int], max_distance_m: float) -> tuple[int, int] | None:
    max_radius = int(math.ceil(max_distance_m / grid.resolution))
    best: tuple[float, tuple[int, int]] | None = None
    row0, col0 = cell
    for radius in range(max_radius + 1):
        for row in range(row0 - radius, row0 + radius + 1):
            for col in range(col0 - radius, col0 + radius + 1):
                if max(abs(row - row0), abs(col - col0)) != radius:
                    continue
                candidate = (row, col)
                if not grid.is_free(candidate, inflated=True):
                    continue
                distance = math.hypot(row - row0, col - col0) * grid.resolution
                if distance <= max_distance_m and (best is None or distance < best[0]):
                    best = (distance, candidate)
        if best is not None:
            return best[1]
    return None


def _simplify_cells(grid: OccupancyGrid, cells: list[tuple[int, int]], config: PathPlanningConfig) -> list[tuple[int, int]]:
    if len(cells) <= 2:
        return list(cells)
    simplified = [cells[0]]
    previous_direction = _cell_direction(cells[0], cells[1])
    for index in range(1, len(cells) - 1):
        next_direction = _cell_direction(cells[index], cells[index + 1])
        if next_direction != previous_direction:
            simplified.append(cells[index])
        previous_direction = next_direction
    simplified.append(cells[-1])
    return simplified


def line_is_free(
    grid: OccupancyGrid,
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    *,
    prevent_corner_cutting: bool = True,
) -> bool:
    start = grid.world_to_grid(start_xy, clamp=False)
    goal = grid.world_to_grid(goal_xy, clamp=False)
    config = PathPlanningConfig(prevent_corner_cutting=prevent_corner_cutting)
    return _line_is_free(grid, start, goal, config)


def _line_is_free(grid: OccupancyGrid, start: tuple[int, int], goal: tuple[int, int], config: PathPlanningConfig) -> bool:
    previous = None
    for cell in _bresenham(start, goal):
        if not grid.is_free(cell, inflated=True):
            return False
        if previous is not None and config.prevent_corner_cutting:
            dr = cell[0] - previous[0]
            dc = cell[1] - previous[1]
            if dr != 0 and dc != 0:
                if not grid.is_free((previous[0] + dr, previous[1]), inflated=True) or not grid.is_free((previous[0], previous[1] + dc), inflated=True):
                    return False
        previous = cell
    return True


def _bresenham(start: tuple[int, int], goal: tuple[int, int]):
    row0, col0 = start
    row1, col1 = goal
    d_col = abs(col1 - col0)
    d_row = -abs(row1 - row0)
    step_col = 1 if col0 < col1 else -1
    step_row = 1 if row0 < row1 else -1
    error = d_col + d_row
    row, col = row0, col0
    while True:
        yield row, col
        if row == row1 and col == col1:
            break
        twice_error = 2 * error
        if twice_error >= d_row:
            error += d_row
            col += step_col
        if twice_error <= d_col:
            error += d_col
            row += step_row


def _cell_direction(start: tuple[int, int], goal: tuple[int, int]) -> tuple[int, int]:
    return goal[0] - start[0], goal[1] - start[1]


def _compute_clearance_map(grid: OccupancyGrid) -> np.ndarray:
    if not math.isfinite(grid.resolution):
        raise ValueError("Grid resolution must be finite to compute obstacle clearance.")
    blocked = grid.inflated if grid.inflated is not None else grid.occupied
    free = ~blocked
    try:
        from scipy import ndimage

        return ndimage.distance_transform_edt(free) * grid.resolution
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "Clearance-aware path planning requires scipy.ndimage.distance_transform_edt."
        ) from exc


def _heuristic(a: tuple[int, int], b: tuple[int, int], resolution: float) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1]) * resolution


def _reconstruct_path(came_from: dict[tuple[int, int], tuple[int, int]], current: tuple[int, int]) -> list[tuple[int, int]]:
    path = [current]
    while current in came_from:
        current = came_from[current]
        path.append(current)
    path.reverse()
    return path


def _polyline_length(points: list[tuple[float, float]]) -> float:
    return float(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:])))


def _path_to_json(result: PlannedPath) -> dict[str, Any]:
    return {
        "start_xy": list(result.start_xy),
        "start_yaw": result.start_yaw,
        "start_yaw_degrees": math.degrees(result.start_yaw) if result.start_yaw is not None else None,
        "goal_xy": list(result.goal_xy),
        "goal_yaw": result.goal_yaw,
        "goal_yaw_degrees": math.degrees(result.goal_yaw) if result.goal_yaw is not None else None,
        "start_cell": list(result.start_cell),
        "goal_cell": list(result.goal_cell),
        "snapped_start": result.snapped_start,
        "snapped_goal": result.snapped_goal,
        "num_cells": len(result.cells),
        "num_waypoints": len(result.waypoints_xy),
        "length": result.length,
        "cost": result.cost,
        "planning_time_s": result.planning_time_s,
        "cells": [list(cell) for cell in result.cells],
        "path_xy": [list(xy) for xy in result.path_xy],
        "waypoints_xy": [list(xy) for xy in result.waypoints_xy],
    }


def _world_to_image(grid: OccupancyGrid, xy: tuple[float, float], scale: int) -> tuple[float, float]:
    row, col = grid.world_to_grid(xy, clamp=True)
    return (col + 0.5) * scale, (grid.height - row - 0.5) * scale


def _draw_path_legend(draw: ImageDraw.ImageDraw) -> None:
    items = [
        ((40, 170, 90), "start"),
        ((220, 40, 40), "goal"),
        ((240, 170, 40), "raw path"),
        ((30, 90, 230), "waypoints"),
    ]
    x0, y0 = 10, 82
    for index, (color, label) in enumerate(items):
        y = y0 + index * 18
        draw.rectangle((x0, y, x0 + 12, y + 12), fill=color, outline=(80, 80, 80))
        draw.text((x0 + 18, y - 1), label, fill=(20, 20, 20))

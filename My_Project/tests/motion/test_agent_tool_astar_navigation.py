from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from robolab.core.navigation.agent_tool.controller import (
    WaypointFollowerConfig,
    WaypointFollowerState,
    compute_waypoint_command,
)
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.agent_tool.planner import (
    PathPlanningConfig,
    plan_grid_path,
)


ROOT = Path(__file__).resolve().parents[2]


def test_thin_multipart_wall_preserves_doorway_in_navigation_map():
    from robolab.core.navigation.agent_tool.map_builder import (
        NavigationMapBuildConfig, _classify_record, build_navigation_grid_from_records,
    )
    config = NavigationMapBuildConfig(
        scene='test', resolution=.02, robot_footprint_radius=.20,
        safety_margin=0., map_padding=.50,
    )
    faces = [
        [(0., 0.), (.06, 0.), (.06, 1.8), (0., 1.8)],
        [(0., 2.6), (.06, 2.6), (.06, 4.88), (0., 4.88)],
    ]
    wall = _classify_record('wall', '/wall', (0., 0., .03),
                            (.06, 4.88, 4.27), config, footprint_xy=faces)
    grid = build_navigation_grid_from_records([wall], config)
    path = plan_grid_path(grid, (-.30, 2.2), (.36, 2.2),
                          PathPlanningConfig(snap_start_goal=False))
    assert path.cells
    assert grid.occupied[grid.world_to_grid((.03, 1.))]
    assert not grid.occupied[grid.world_to_grid((.03, 2.2))]


def test_compact_furniture_remains_conservative_in_navigation_map():
    from robolab.core.navigation.agent_tool.map_builder import (
        NavigationMapBuildConfig, _classify_record, build_navigation_grid_from_records,
    )
    config = NavigationMapBuildConfig(scene='test', resolution=.02)
    furniture = _classify_record('cabinet', '/cabinet', (0., 0., .1),
                                (.8, .6, 1.), config,
                                footprint_xy=[[(0., 0.), (.1, 0.), (.1, .6), (0., .6)]])
    grid = build_navigation_grid_from_records([furniture], config)
    assert grid.occupied[grid.world_to_grid((.4, .3))]


def _grid(occupied: np.ndarray) -> OccupancyGrid:
    grid = OccupancyGrid(
        resolution=1.0,
        origin_xy=(0.0, 0.0),
        occupied=np.asarray(occupied, dtype=bool),
    )
    grid.inflated = grid.occupied.copy()
    return grid


def test_agent_tool_navigation_has_no_data_collection_navigation_imports():
    package = ROOT / "robolab/core/navigation/agent_tool"
    forbidden = (
        "robolab.core.navigation.planner",
        "robolab.core.navigation.controller",
        "robolab.core.navigation.occupancy_grid",
        "robolab.core.navigation.map_builder",
        "robolab.core.navigation.runtime_map",
    )
    for path in package.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for module in forbidden:
            assert module not in source, f"{path} imports shared module {module}"


def test_agent_tool_astar_prevents_diagonal_corner_cutting():
    grid = _grid(np.array([[False, True], [True, False]], dtype=bool))
    with pytest.raises(ValueError, match="No path found"):
        plan_grid_path(
            grid,
            (0.5, 0.5),
            (1.5, 1.5),
            PathPlanningConfig(
                allow_diagonal=True,
                prevent_corner_cutting=True,
                snap_start_goal=False,
            ),
        )


def test_agent_tool_astar_reports_goal_snap_instead_of_hiding_it():
    grid = _grid(np.array([[False, False, False], [False, True, False]], dtype=bool))
    result = plan_grid_path(
        grid,
        (0.5, 0.5),
        (1.5, 1.5),
        PathPlanningConfig(max_snap_distance=1.1),
    )
    assert result.snapped_goal
    assert result.goal_cell != grid.world_to_grid((1.5, 1.5))


def test_agent_tool_astar_clearance_penalty_prefers_the_wider_route():
    grid = _grid(np.zeros((9, 9), dtype=bool))
    grid.occupied[0, :] = True
    grid.occupied[2:5, 3:6] = True
    grid.inflated = grid.occupied.copy()
    start = (1.5, 3.5)
    goal = (7.5, 3.5)
    unweighted = plan_grid_path(
        grid,
        start,
        goal,
        PathPlanningConfig(clearance_weight=0.0, simplify=False),
    )
    weighted = plan_grid_path(
        grid,
        start,
        goal,
        PathPlanningConfig(clearance_weight=2.0, clearance_decay=0.20, simplify=False),
    )
    assert min(row for row, _ in unweighted.cells) == 1
    assert max(row for row, _ in weighted.cells) >= 5
    assert weighted.cost > unweighted.cost


def test_agent_tool_controller_requires_final_xy_yaw_hold_and_stop():
    config = WaypointFollowerConfig(
        step_dt=0.1,
        final_xy_tolerance=0.08,
        final_yaw_tolerance=math.radians(8.0),
    )
    state = WaypointFollowerState()
    command = None
    for _ in range(8):
        command = compute_waypoint_command(
            (1.0, 2.0),
            0.4,
            [(1.0, 2.0)],
            0.4,
            state,
            config,
            arrive_hold_steps=5,
        )
    assert command is not None
    assert command.done
    assert command.xyyaw == (0.0, 0.0, 0.0)

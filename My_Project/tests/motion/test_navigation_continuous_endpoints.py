"""Free continuous docking poses must not become impossible rounded goals."""
import math

import numpy as np
import pytest

from robolab.core.navigation.agent_tool.footprint import (
    PlanarFootprint, interpolate_pose_segment, validate_swept_path,
)
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.agent_tool.se2_planner import plan_footprint_path


def request(distance):
    grid = OccupancyGrid(.02, (0., 0.), np.zeros((220, 220), dtype=bool))
    footprint = PlanarFootprint((np.array([[-.3, -.05], [.3, -.05], [.3, .05], [-.3, .05]]),))
    yaw = math.radians(-145.85)
    goal = (3.01, 2.01, yaw)
    start = (goal[0] - distance, goal[1], yaw)
    cells = set()
    for pose in interpolate_pose_segment(start, goal, translation_step=.01, yaw_step=.01):
        row, col = grid.world_to_grid(pose[:2])
        cells.update((row + int(a), col + int(b)) for a, b in footprint.occupied_offsets(.02, yaw))
    row, col = grid.world_to_grid(goal[:2])
    rounded = {(row + int(a), col + int(b)) for a, b in footprint.occupied_offsets(.02, math.radians(-150))}
    obstacle = sorted(rounded - cells)[0]
    grid.occupied[obstacle] = True
    assert not footprint.collides(grid, start)
    assert not footprint.collides(grid, goal)
    assert footprint.collides(grid, (goal[0], goal[1], math.radians(-150)))
    assert validate_swept_path(grid, footprint, [start, goal]).collision_free
    return grid, footprint, start, goal


@pytest.mark.parametrize('distance', [.12, 1.4])
def test_short_sweep_or_lattice_connector_avoids_impossible_goal_search(distance):
    grid, footprint, start, goal = request(distance)
    checks = 0
    def check():
        nonlocal checks
        checks += 1
        if checks > 100000:
            raise AssertionError('search is exhausting the map for a colliding rounded endpoint')
    result = plan_footprint_path(grid, footprint, start, goal, check_execution=check)
    assert result.sweep.collision_free
    assert result.waypoints_xyyaw[0] == start
    assert result.waypoints_xyyaw[-1] == goal
    assert validate_swept_path(grid, footprint, result.waypoints_xyyaw).collision_free


def test_direct_motion_still_rejects_an_intermediate_collision():
    grid = OccupancyGrid(.02, (0., 0.), np.zeros((100, 100), dtype=bool))
    footprint = PlanarFootprint((np.array([[-.03, -.03], [.03, -.03], [.03, .03], [-.03, .03]]),))
    start, goal = (.4, .8, 0.), (1.2, .8, 0.)
    grid.occupied[:, 40] = True
    assert not footprint.collides(grid, start) and not footprint.collides(grid, goal)
    with pytest.raises(ValueError, match='No footprint-safe path'):
        plan_footprint_path(grid, footprint, start, goal)

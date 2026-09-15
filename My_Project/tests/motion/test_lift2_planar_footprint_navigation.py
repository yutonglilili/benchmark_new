from __future__ import annotations

import ast
import math
from pathlib import Path

import numpy as np
import pytest

from robolab.core.motion.lift2_model import (
    FULL_JOINT_NAMES,
    LIFT2_NAVIGATION_ARM_HOME,
)
from robolab.core.navigation.agent_tool.footprint import (
    Lift2FootprintModel,
    PlanarFootprint,
    validate_swept_path,
)
from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.navigation.agent_tool.se2_planner import (
    FootprintPlanningConfig,
    plan_footprint_path,
)


ROOT = Path(__file__).resolve().parents[2]


def _grid(size: int = 15, resolution: float = 0.1) -> OccupancyGrid:
    grid = OccupancyGrid(
        resolution=resolution,
        origin_xy=(0.0, 0.0),
        occupied=np.zeros((size, size), dtype=bool),
    )
    grid.inflated = grid.occupied.copy()
    return grid


def _bar_footprint() -> PlanarFootprint:
    return PlanarFootprint(
        (
            np.array(
                [
                    [-0.30, -0.05],
                    [0.30, -0.05],
                    [0.30, 0.05],
                    [-0.30, 0.05],
                ],
                dtype=np.float64,
            ),
        )
    )


def test_lift2_model_is_not_the_old_point_or_022m_circle():
    footprint = Lift2FootprintModel().build(
        np.zeros(len(FULL_JOINT_NAMES), dtype=np.float64)
    )
    points = np.vstack(footprint.polygons_xy)

    assert footprint.radius > 0.35
    assert float(points[:, 0].max()) > 0.30
    assert float(points[:, 0].min()) < -0.30
    assert float(points[:, 1].max()) > 0.30
    assert float(points[:, 1].min()) < -0.30


def test_navigation_home_retracts_the_forward_planar_footprint():
    joints = np.zeros(len(FULL_JOINT_NAMES), dtype=np.float64)
    joints[3] = 0.45
    joints[4:10] = LIFT2_NAVIGATION_ARM_HOME
    joints[10:16] = LIFT2_NAVIGATION_ARM_HOME
    joints[16:20] = 0.04

    footprint = Lift2FootprintModel().build(joints)
    points = np.vstack(footprint.polygons_xy)

    assert float(points[:, 0].max()) < 0.31
    assert footprint.radius < 0.43


def test_navigation_reserves_a_separate_stop_confirmation_budget():
    source = (
        ROOT / "robolab/core/runtime/isaac_lift2.py"
    ).read_text(encoding="utf-8")

    assert "movement_max_steps = max(48, path_steps + yaw_steps + 12)" in source
    assert "stop_confirmation_max_steps = 5" in source
    assert "stop_confirmation_required_steps = 3" in source
    assert "for step_index in range(movement_max_steps):" in source
    assert "for confirmation_step in range(stop_confirmation_max_steps):" in source
    assert '"phase": "stop_confirmation"' in source
    assert 'failure_reason = "stop_confirmation_timeout"' in source


def test_planar_collision_depends_on_current_footprint_yaw():
    grid = _grid()
    footprint = _bar_footprint()
    pose_xy = (0.75, 0.75)
    center_row, center_col = grid.world_to_grid(pose_xy)
    grid.occupied[center_row + 3, center_col] = True

    assert not footprint.collides(grid, (*pose_xy, 0.0))
    assert footprint.collides(grid, (*pose_xy, math.pi / 2.0))


def test_sweep_rejects_collision_between_free_rotation_endpoints():
    grid = _grid()
    footprint = _bar_footprint()
    pose_xy = (0.75, 0.75)
    center_row, center_col = grid.world_to_grid(pose_xy)
    grid.occupied[center_row + 3, center_col] = True
    start = (*pose_xy, 0.0)
    end = (*pose_xy, math.pi)

    assert not footprint.collides(grid, start)
    assert not footprint.collides(grid, end)
    sweep = validate_swept_path(
        grid,
        footprint,
        [start, end],
        yaw_step=math.radians(5.0),
    )

    assert not sweep.collision_free
    assert sweep.first_collision_pose is not None
    assert sweep.sampled_pose_count > 2


def test_se2_planner_finds_a_complete_footprint_safe_route_around_wall():
    grid = _grid(size=12)
    grid.occupied[3:9, 6] = True
    footprint = PlanarFootprint(
        (
            np.array(
                [
                    [-0.11, -0.06],
                    [0.11, -0.06],
                    [0.11, 0.06],
                    [-0.11, 0.06],
                ],
                dtype=np.float64,
            ),
        )
    )

    result = plan_footprint_path(
        grid,
        footprint,
        (0.25, 0.65, 0.0),
        (0.95, 0.65, 0.0),
        FootprintPlanningConfig(yaw_bins=12),
    )

    assert result.sweep.collision_free
    assert any(row < 3 or row >= 9 for row, _ in result.cells)
    assert result.length > 0.70


def test_se2_planner_can_escape_only_the_measured_start_overlap():
    grid = _grid(size=12)
    footprint = PlanarFootprint(
        (
            np.array(
                [
                    [-0.04, -0.04],
                    [0.04, -0.04],
                    [0.04, 0.04],
                    [-0.04, 0.04],
                ],
                dtype=np.float64,
            ),
        )
    )
    start = (0.25, 0.55, 0.0)
    goal = (0.85, 0.55, 0.0)
    grid.occupied[grid.world_to_grid(start)] = True

    with pytest.raises(ValueError, match="Start footprint overlaps"):
        plan_footprint_path(grid, footprint, start, goal)

    result = plan_footprint_path(
        grid,
        footprint,
        start,
        goal,
        FootprintPlanningConfig(
            yaw_bins=12,
            allow_start_overlap_escape=True,
        ),
    )

    assert result.sweep.collision_free
    assert result.start_cell == grid.world_to_grid(start)
    assert result.goal_cell == grid.world_to_grid(goal)


def test_se2_planner_rejects_raw_grid_disconnection_before_pose_expansion(
    monkeypatch,
):
    grid = _grid(size=20)
    grid.occupied[:, 10] = True
    footprint = PlanarFootprint(
        (
            np.array(
                [
                    [-0.05, -0.05],
                    [0.05, -0.05],
                    [0.05, 0.05],
                    [-0.05, 0.05],
                ]
            ),
        )
    )

    def unexpected_sweep(*args, **kwargs):
        raise AssertionError("SE(2) transition sweep should not start")

    monkeypatch.setattr(
        "robolab.core.navigation.agent_tool.se2_planner.validate_swept_path",
        unexpected_sweep,
    )
    with pytest.raises(ValueError, match="No footprint-safe path found"):
        plan_footprint_path(
            grid,
            footprint,
            (0.25, 0.95, 0.0),
            (1.75, 0.95, 0.0),
        )


def test_navigation_execution_loop_does_not_replan_or_recheck_collisions():
    source_path = ROOT / "robolab/core/runtime/isaac_lift2.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    runtime = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "IsaacLift2Runtime"
    )
    method = next(
        node
        for node in runtime.body
        if isinstance(node, ast.FunctionDef) and node.name == "navigate_to_pose"
    )
    execution_loop = next(
        node for node in ast.walk(method) if isinstance(node, ast.For)
    )
    calls = {
        node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
        for node in ast.walk(execution_loop)
        if isinstance(node, ast.Call)
        and isinstance(node.func, (ast.Attribute, ast.Name))
    }

    assert "compute_pose_waypoint_command" in calls
    assert calls.isdisjoint(
        {
            "_agent_navigation_map",
            "_agent_navigation_footprint",
            "build_runtime_navigation_map",
            "plan_footprint_path",
            "validate_swept_path",
            "collides",
            "overlap_cell_count",
        }
    )


@pytest.mark.parametrize("yaw", [0.0, math.pi / 2.0, math.pi])
def test_footprint_collision_uses_raw_obstacles_not_inflated_layer(yaw: float):
    grid = _grid()
    footprint = _bar_footprint()
    grid.inflated[:] = True

    assert not footprint.collides(grid, (0.75, 0.75, yaw))

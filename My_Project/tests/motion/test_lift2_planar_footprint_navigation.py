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


@pytest.mark.parametrize("loaded_before_cancel", [1, 37])
def test_footprint_loading_observes_cancellation_between_real_meshes(
    monkeypatch, loaded_before_cancel
):
    import trimesh

    original = trimesh.load
    loaded = 0

    def load(*args, **kwargs):
        nonlocal loaded
        result = original(*args, **kwargs)
        loaded += 1
        return result

    def check():
        if loaded >= loaded_before_cancel:
            raise KeyboardInterrupt("policy deadline")

    monkeypatch.setattr(trimesh, "load", load)
    with pytest.raises(KeyboardInterrupt, match="policy deadline"):
        Lift2FootprintModel(check_execution=check)
    assert loaded == loaded_before_cancel


def test_footprint_cancellation_preserves_geometry_and_releases_runtime():
    import gc
    import weakref
    from yourdfpy import URDF

    class Runtime:
        def check(self):
            pass

    runtime = Runtime()
    reference = weakref.ref(runtime)
    model = Lift2FootprintModel(check_execution=runtime.check)
    legacy = URDF.load(
        str(model.urdf_path), load_meshes=False, load_collision_meshes=True,
        build_scene_graph=False, build_collision_scene_graph=True,
    )
    for node, vertices in model._convex_vertices.items():
        _, name = legacy.collision_scene.graph.get(node)
        np.testing.assert_array_equal(
            vertices, legacy.collision_scene.geometry[name].convex_hull.vertices,
        )
    del runtime
    gc.collect()
    assert reference() is None


def test_footprint_loading_observes_cancellation_between_convex_hulls(monkeypatch):
    import trimesh

    original = trimesh.Trimesh.convex_hull.fget
    completed = 0

    def convex_hull(mesh):
        nonlocal completed
        result = original(mesh)
        completed += 1
        return result

    def check():
        if completed:
            raise KeyboardInterrupt("policy deadline")

    monkeypatch.setattr(trimesh.Trimesh, "convex_hull", property(convex_hull))
    with pytest.raises(KeyboardInterrupt, match="policy deadline"):
        Lift2FootprintModel(check_execution=check)
    assert completed == 1


def test_tool_footprint_cache_does_not_publish_cancelled_construction(monkeypatch):
    from robolab.agent_tools.tools import navigation

    monkeypatch.setattr(navigation, "_footprint_model", None)

    def cancelled():
        raise KeyboardInterrupt("policy deadline")

    with pytest.raises(KeyboardInterrupt, match="policy deadline"):
        navigation._lift2_footprint_model(cancelled)
    assert navigation._footprint_model is None
    model = navigation._lift2_footprint_model()
    with pytest.raises(KeyboardInterrupt, match="policy deadline"):
        navigation._lift2_footprint_model(cancelled)
    assert navigation._lift2_footprint_model() is model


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


def test_collision_maps_match_direct_raster_checks_at_every_cell():
    grid = _grid(size=19)
    grid.origin_xy = (-1.37, 2.43)
    rng = np.random.default_rng(36)
    grid.occupied[:] = rng.random(grid.occupied.shape) < 0.08
    # Inflated occupancy must not replace the full footprint collision model.
    grid.inflated[:] = True
    footprint = PlanarFootprint((
        np.array([[-0.23, -0.07], [0.31, -0.07], [0.31, 0.16], [-0.23, 0.16]]),
        np.array([[0.39, -0.21], [0.49, -0.21], [0.49, -0.12], [0.39, -0.12]]),
    ))
    for yaw in [0.0, math.pi / 36, -math.pi / 2, math.pi, -math.pi, 0.371]:
        blocked = footprint.collision_map(grid, yaw)
        expected = np.array([
            [footprint.collides(grid, (*grid.grid_to_world((row, col)), yaw))
             for col in range(grid.width)]
            for row in range(grid.height)
        ])
        np.testing.assert_array_equal(blocked, expected)


def test_collision_map_preserves_footprint_offset_from_base_origin():
    grid = _grid(size=9)
    footprint = PlanarFootprint((
        np.array([[0.21, 0.11], [0.31, 0.11], [0.31, 0.21], [0.21, 0.21]]),
    ))
    grid.occupied[4, 5] = True
    for yaw in [0.0, math.pi]:
        blocked = footprint.collision_map(grid, yaw)
        for row in range(grid.height):
            for col in range(grid.width):
                assert blocked[row, col] == footprint.collides(
                    grid, (*grid.grid_to_world((row, col)), yaw)
                )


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


@pytest.mark.parametrize("phase", ["grid", "se2"])
def test_planning_can_be_interrupted_inside_search_and_reused(phase, monkeypatch):
    import threading
    from robolab.core.navigation.agent_tool import se2_planner

    grid = _grid(size=20)
    footprint = _bar_footprint()
    start, goal = (0.55, 0.55, 0.0), (1.45, 1.45, 0.0)
    interrupted = threading.Event()
    raw_search = se2_planner._raw_grid_path_exists
    in_raw_search = False
    raw_checks = 0

    def raw(*args, **kwargs):
        nonlocal in_raw_search
        in_raw_search = True
        try:
            result = raw_search(*args, **kwargs)
        finally:
            in_raw_search = False
        if phase == "se2":
            interrupted.set()
        return result

    def check():
        nonlocal raw_checks
        if in_raw_search:
            raw_checks += 1
            if phase == "grid" and raw_checks == 3:
                interrupted.set()
        if interrupted.is_set():
            raise KeyboardInterrupt("Policy execution budget exhausted")

    monkeypatch.setattr(se2_planner, "_raw_grid_path_exists", raw)
    with pytest.raises(KeyboardInterrupt, match="budget exhausted"):
        plan_footprint_path(grid, footprint, start, goal, check_execution=check)
    assert raw_checks >= 3
    monkeypatch.setattr(se2_planner, "_raw_grid_path_exists", raw_search)
    interrupted.clear()
    # Reusing the same map after cancellation must retain the original route.
    actual = plan_footprint_path(grid, footprint, start, goal, check_execution=check)
    expected = plan_footprint_path(grid, footprint, start, goal)
    assert actual.waypoints_xyyaw == expected.waypoints_xyyaw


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
        node for node in ast.walk(method)
        if isinstance(node, ast.For)
        and isinstance(node.target, ast.Name) and node.target.id == "step_index"
        and isinstance(node.iter, ast.Call)
        and isinstance(node.iter.func, ast.Name) and node.iter.func.id == "range"
        and any(isinstance(arg, ast.Name) and arg.id == "movement_max_steps"
                for arg in node.iter.args)
    )
    calls = {
        node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
        for node in ast.walk(execution_loop)
        if isinstance(node, ast.Call)
        and isinstance(node.func, (ast.Attribute, ast.Name))
    }

    assert "get_base_pose_world" in calls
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


@pytest.mark.parametrize("resolution", [0.02, 0.1])
def test_boolean_collision_matches_overlap_diagnostics_at_map_boundaries(resolution):
    grid = _grid(size=31, resolution=resolution)
    rng = np.random.default_rng(47)
    grid.occupied[:] = rng.random(grid.occupied.shape) < 0.04
    grid.inflated[:] = True
    footprint = _bar_footprint()
    poses = [
        (x, y, yaw)
        for x in (-0.5, 0.0, grid.max_xy[0] / 2, grid.max_xy[0], grid.max_xy[0] + 0.5)
        for y in (-0.5, 0.0, grid.max_xy[1] / 2, grid.max_xy[1], grid.max_xy[1] + 0.5)
        for yaw in (0.0, 0.37, math.pi / 2, math.pi, -math.pi)
    ]
    poses.extend(
        (rng.uniform(-0.5, grid.max_xy[0] + 0.5),
         rng.uniform(-0.5, grid.max_xy[1] + 0.5),
         rng.uniform(-math.pi, math.pi))
        for _ in range(200)
    )

    for pose in poses:
        assert footprint.collides(grid, pose) == (
            footprint.overlap_cell_count(grid, pose) > 0
        )

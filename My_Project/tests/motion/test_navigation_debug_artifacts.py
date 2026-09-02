from __future__ import annotations

from types import SimpleNamespace

import numpy as np
from PIL import Image

from robolab.core.navigation.agent_tool.occupancy_grid import OccupancyGrid
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


def _grid() -> OccupancyGrid:
    occupied = np.zeros((50, 50), dtype=bool)
    occupied[18:22, 20:34] = True
    return OccupancyGrid(
        resolution=0.1,
        origin_xy=(-1.0, -1.0),
        occupied=occupied,
    )


def test_navigation_call_overview_contains_all_candidates_and_routes(tmp_path):
    runtime = object.__new__(IsaacLift2Runtime)
    grid = _grid()
    runtime._agent_navigation_map = lambda: (grid, None, False)
    runtime._agent_navigation_origin = lambda: np.zeros(2, dtype=np.float64)
    candidates = np.linspace(
        np.array([2.8, 2.6, 1.2]),
        np.array([0.2, 0.2, 0.0]),
        5,
    )
    attempts = [
        {
            "candidate_number": 1,
            "planned": True,
            "executed": True,
            "reached": False,
            "failure_code": "NAVIGATION_EXECUTION_FAILED",
            "path_waypoints_xy": [[0.2, 0.2], [0.8, 0.5], [1.5, 1.1]],
        },
        {
            "candidate_number": 2,
            "planned": False,
            "executed": False,
            "reached": False,
            "failure_code": "GOAL_IN_COLLISION",
        },
    ]
    output = tmp_path / "navigate_to_pose_call_007_overview.png"

    saved = runtime.save_navigation_call_overview(
        output,
        requested_goal_pose=candidates[0],
        candidate_waypoints=candidates,
        candidate_attempts=attempts,
        final_pose=[1.5, 1.1, 0.5],
        debug_call_number=7,
    )

    assert saved == output
    assert output.is_file()
    with Image.open(output) as image:
        assert image.width > image.height
        assert np.asarray(image).std() > 10.0


def test_navigation_execution_image_records_move_and_candidate(tmp_path):
    runtime = object.__new__(IsaacLift2Runtime)
    grid = _grid()
    planned = SimpleNamespace(
        waypoints_xy=[(0.2, 0.2), (0.8, 0.5), (1.4, 1.0)]
    )
    output = (
        tmp_path
        / "navigate_to_pose_call_007_move_02_candidate_04_execution_trace.png"
    )

    runtime._render_agent_navigation_trace(
        grid,
        output,
        [(0.2, 0.2), (0.6, 0.4), (1.1, 0.8)],
        planned,
        diagnostics={
            "candidate_number": 4,
            "candidate_goal_pose": [1.4, 1.0, 0.8],
            "start_pose": [0.2, 0.2, 0.0],
            "final_pose": [1.1, 0.8, 0.6],
            "reached": False,
            "failure_code": "NAVIGATION_EXECUTION_FAILED",
            "execution_steps": 42,
        },
        origin_xy=np.zeros(2, dtype=np.float64),
        debug_call_number=7,
        debug_movement_number=2,
    )

    assert output.is_file()
    with Image.open(output) as image:
        assert image.width > image.height
        assert np.asarray(image).std() > 10.0

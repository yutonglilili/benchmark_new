from __future__ import annotations

import json

from robolab.agent_tools.diagnostics import ToolTraceWriter
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime


def _event(*, failed: bool = False):
    return {
        "schema_version": 1,
        "operation_id": "move_hand_000001",
        "tool_id": "lift2.move_hand@1",
        "public_name": "move_hand",
        "side_effect": "robot_motion",
        "started_at": "2026-08-28T00:00:00+00:00",
        "duration_s": 1.0,
        "status": "trajectory_execution_failed" if failed else "completed",
        "failure_code": "TRAJECTORY_EXECUTION_FAILED" if failed else None,
        "arguments": {"arm": 0},
        "state_before": {"joint_positions_rad": [0.0]},
        "state_after": {"joint_positions_rad": [0.1]},
        "result": not failed,
        "capability_events": [{"phase": "cartesian_motion_result"}],
        "planner": {
            "outcome": "trajectory_execution_failed" if failed else "success",
            "trajectory": {"waypoint_count": 74},
            "attempts": [{"seed_cost": [123.0]}],
        },
        "exception": None,
    }


def test_fast_operator_trace_keeps_success_minimal_and_failure_diagnostics(tmp_path):
    writer = ToolTraceWriter(tmp_path, level="fast")
    success_path = writer.write(_event())
    success = json.loads(success_path.read_text())
    assert "state_before" not in success
    assert "planner" not in success

    failed_event = _event(failed=True)
    failed_event["operation_id"] = "move_hand_000002"
    failure_path = writer.write(failed_event)
    failure = json.loads(failure_path.read_text())
    assert failure["state_before"] == {"joint_positions_rad": [0.0]}
    assert failure["planner"]["trajectory"]["waypoint_count"] == 74
    assert "attempts" not in failure["planner"]


def test_diagnostic_operator_trace_is_condensed_and_full_trace_is_complete(tmp_path):
    diagnostic = ToolTraceWriter(tmp_path / "diagnostic", level="diagnostic")
    diagnostic_event = json.loads(diagnostic.write(_event()).read_text())
    assert "state_before" in diagnostic_event
    assert "attempts" not in diagnostic_event["planner"]

    full = ToolTraceWriter(tmp_path / "full", level="full")
    full_event = json.loads(full.write(_event()).read_text())
    assert full_event["planner"]["attempts"] == [{"seed_cost": [123.0]}]


def test_video_recording_modes_do_not_change_robot_observation_cameras():
    camera_values = {
        "over_shoulder_left_camera": 1,
        "egocentric_mirrored_camera": 5,
        "head_camera": 2,
        "left_wrist_camera": 3,
        "right_wrist_camera": 4,
    }
    for mode, expected_nonempty in (
        ("fast", {"ego", "left_wrist", "right_wrist"}),
        ("diagnostic", {"ego", "left_wrist", "right_wrist"}),
        (
            "full",
            {"rgb", "external_ego", "ego", "left_wrist", "right_wrist"},
        ),
    ):
        runtime = object.__new__(IsaacLift2Runtime)
        runtime.evaluation_mode = mode
        runtime._video_frame_buffers = {
            "rgb": [],
            "ego": [],
            "left_wrist": [],
            "right_wrist": [],
        }
        if mode == "full":
            runtime._video_frame_buffers["external_ego"] = []
        runtime._camera_observation = lambda name: {
            "images": {"rgb": [[camera_values[name]]]}
        }
        runtime._record_frame()
        assert {
            key for key, frames in runtime._video_frame_buffers.items() if frames
        } == expected_nonempty

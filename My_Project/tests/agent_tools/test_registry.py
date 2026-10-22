from __future__ import annotations

import inspect
import json

import numpy as np
import pytest

from robolab.agent_tools import (
    AgentToolProfile,
    ToolContext,
    ToolContextExpiredError,
    ToolNotBoundError,
    ToolRegistry,
    UnknownToolError,
    create_default_registry,
    resolve_tool_selection,
)
from robolab.agent_tools.contracts import definition


EXPECTED_TOOL_IDS = {
    "lift2.get_env_observation@1",
    "lift2.segment_sam3_text_prompt@1",
    "lift2.segment_sam3_point_prompt@1",
    "lift2.point_prompt_molmo@1",
    "lift2.navigate_to_pose@1",
    "lift2.get_navigation_pose@1",
    "lift2.get_sam3_mask@1",
    "lift2.get_object_pose@1",
    "lift2.sample_grasp_pose@1",
    "lift2.grasp_object@1",
    "lift2.get_current_joint_positions@1",
    "lift2.get_current_eef_pose@1",
    "lift2.get_robot_relative_eef_pose@1",
    "lift2.solve_ik@1",
    "lift2.move_to_joint_positions@1",
    "lift2.goto_home_joint_position@1",
    "lift2.move_hand@1",
    "lift2.lift_arm@1",
    "lift2.open_gripper@1",
    "lift2.close_gripper@1",
    "lift2.check_object_in_hand@1",
    "lift2.get_robot_position@1",
    "lift2.measure_surface_clearance@1",
    "lift2.navigate_relative@1",
    "lift2.find_object_base_rotate@1",
    "lift2.save_current_observation@1",
    "lift2.write_video@1",
    "lift2.move_lift@1",
    "lift2.get_room_context@1",
    "lift2.get_room_navigation_route@1",
}


class _Capability:
    def __init__(self) -> None:
        self.settle_calls = 0
        self.move_result = True
        self.move_error: Exception | None = None

    def move_hand(self, target_pose, arm=0, allow_lift=True):
        if self.move_error is not None:
            raise self.move_error
        return self.move_result

    def settle_robot(self):
        self.settle_calls += 1

    def check_object_in_hand(self, arm=0):
        return False


def _context(capability: _Capability | None = None) -> ToolContext:
    capability = capability or _Capability()
    return ToolContext(
        runtime=capability,
        perception=capability,
        motion=capability,
        manipulation=capability,
        navigation=capability,
        platform=capability,
    )


def test_default_registry_is_the_exact_planned_catalogue():
    registry = create_default_registry()
    assert registry.ids == EXPECTED_TOOL_IDS
    assert all(item["conformance_ref"] for item in registry.manifest())
    assert "lift2.navigate_to_pose@1" in registry.ids


def test_lift_arm_registry_describes_cartesian_curobo_motion():
    spec = create_default_registry().definition("lift2.lift_arm@1").spec

    assert "10 cm TCP lift along robot-base +Z" in spec.summary
    assert "joint4 travel first" in spec.summary
    assert "not object elevation or stable holding" in spec.summary
    assert spec.required_capabilities == (
        "base_state",
        "curobo_arm_planner",
        "tcp_state",
        "trajectory_execution",
    )
    assert spec.timeout_s == 60.0


def test_registry_rejects_duplicate_id_and_public_name():
    def alpha(ctx):
        return None

    def beta(ctx):
        return None

    first = definition(
        "test.alpha@1", alpha, summary="a", conformance_ref="test.alpha"
    )
    duplicate_id = definition(
        "test.alpha@1", beta, summary="b", conformance_ref="test.beta"
    )
    with pytest.raises(ValueError, match="Duplicate tool ID"):
        ToolRegistry((first, duplicate_id))

    second_name = definition(
        "test.alpha@2", alpha, summary="a2", conformance_ref="test.alpha2"
    )
    with pytest.raises(ValueError, match="Duplicate public tool name"):
        ToolRegistry((first, second_name))


def test_registry_and_bound_pool_fail_closed():
    registry = create_default_registry()
    pool = registry.bind(("lift2.move_hand@1",), _context())
    with pytest.raises(UnknownToolError):
        registry.definition("lift2.not_real@1")
    with pytest.raises(UnknownToolError):
        registry.bind(("lift2.not_real@1",), _context())
    with pytest.raises(ToolNotBoundError):
        pool.invoke("lift2.open_gripper@1", {"arm": 0})


def test_bound_callable_preserves_public_signature_and_name():
    registry = create_default_registry()
    function = registry.bind(("lift2.move_hand@1",), _context()).functions()[
        "move_hand"
    ]
    assert function.__name__ == "move_hand"
    assert tuple(inspect.signature(function).parameters) == (
        "target_pose", "arm", "allow_lift"
    )
    assert inspect.signature(function).parameters["arm"].default == 0


def test_profile_selection_is_exact_and_fails_when_unsupported():
    registry = create_default_registry()
    selected = ("lift2.get_env_observation@1", "lift2.move_hand@1")
    profile = AgentToolProfile(
        "test", frozenset(selected), transport="python_callable"
    )
    assert resolve_tool_selection(selected, profile, registry) == selected
    with pytest.raises(ValueError, match="does not support"):
        resolve_tool_selection(selected + ("lift2.open_gripper@1",), profile, registry)
    with pytest.raises(ValueError, match="unknown"):
        resolve_tool_selection(("lift2.unknown@1",), profile, registry)
    with pytest.raises(ValueError, match="explicitly"):
        resolve_tool_selection(None, profile, registry)


def test_context_revocation_and_termination_are_enforced():
    context = _context()
    pool = create_default_registry().bind(("lift2.move_hand@1",), context)
    context.episode.mark_terminated()
    with pytest.raises(ToolContextExpiredError, match="after termination"):
        pool.invoke("lift2.move_hand@1", {"target_pose": (np.zeros(3), np.zeros(4))})
    context = _context()
    pool = create_default_registry().bind(("lift2.move_hand@1",), context)
    pool.close()
    with pytest.raises(ToolContextExpiredError, match="closed episode"):
        pool.invoke("lift2.move_hand@1", {"target_pose": (np.zeros(3), np.zeros(4))})


@pytest.mark.parametrize("result", [True, False])
def test_move_hand_settles_after_each_normal_low_level_result(result):
    capability = _Capability()
    capability.move_result = result
    pool = create_default_registry().bind(("lift2.move_hand@1",), _context(capability))
    actual = pool.functions()["move_hand"]((np.zeros(3), np.zeros(4)))
    assert actual is result
    assert capability.settle_calls == 1


def test_move_hand_propagates_general_error_without_settle():
    capability = _Capability()
    capability.move_error = RuntimeError("planning failed")
    pool = create_default_registry().bind(("lift2.move_hand@1",), _context(capability))
    with pytest.raises(RuntimeError, match="planning failed"):
        pool.functions()["move_hand"]((np.zeros(3), np.zeros(4)))
    assert capability.settle_calls == 0


def test_move_hand_propagates_timeout_without_settle():
    capability = _Capability()
    capability.move_error = TimeoutError("planning timeout")
    pool = create_default_registry().bind(("lift2.move_hand@1",), _context(capability))
    with pytest.raises(TimeoutError, match="planning timeout"):
        pool.functions()["move_hand"]((np.zeros(3), np.zeros(4)))
    assert capability.settle_calls == 0


def test_sidecar_trace_preserves_false_return_and_writes_failure(tmp_path, capsys):
    capability = _Capability()
    capability.move_result = False
    context = _context(capability)
    context.diagnostic_output_dir = tmp_path
    pool = create_default_registry().bind(("lift2.move_hand@1",), context)

    result = pool.functions()["move_hand"](
        (np.array([1.0, 2.0, 3.0]), np.array([0.0, 0.0, 0.0, 1.0]))
    )

    assert result is False
    summaries = [
        json.loads(line)
        for line in (tmp_path / "tool_trace.jsonl").read_text().splitlines()
    ]
    assert summaries[0]["status"] == "returned_false"
    assert summaries[0]["failure_code"] == "TOOL_RETURNED_FALSE"
    detail = json.loads((tmp_path / summaries[0]["artifact"]).read_text())
    assert detail["arguments"]["target_pose"][0] == [1.0, 2.0, 3.0]
    assert detail["result"] is False
    assert "ToolTraceFailure" in capsys.readouterr().out


def test_sidecar_trace_treats_empty_gripper_as_valid_observation(tmp_path, capsys):
    capability = _Capability()
    context = _context(capability)
    context.diagnostic_output_dir = tmp_path
    pool = create_default_registry().bind(
        ("lift2.check_object_in_hand@1",), context
    )

    assert pool.functions()["check_object_in_hand"](0) is False

    summary = json.loads((tmp_path / "tool_trace.jsonl").read_text().splitlines()[0])
    detail = json.loads((tmp_path / summary["artifact"]).read_text())
    assert summary["status"] == "completed"
    assert summary["failure_code"] is None
    assert detail["result"] is False
    assert "ToolTraceFailure" not in capsys.readouterr().out


def test_grasp_trace_preserves_final_success_after_initial_contact_absence(tmp_path, capsys):
    capability = _Capability()
    phases = [
        {"phase": "grasp_phase", "phase_name": "close_gripper", "object_in_hand": False},
        {"phase": "grasp_phase", "phase_name": "postgrasp_lift", "object_in_hand": True},
    ]
    capability.diagnostic_cursor = lambda: 0
    capability.diagnostic_events_since = lambda cursor: phases
    capability.grasp_object = lambda *args: {
        "success": True, "contact_at_grasp": False, "contact_after_lift": True,
        "object_retained": True, "failure_code": None,
    }
    context = _context(capability)
    context.diagnostic_output_dir = tmp_path
    pool = create_default_registry().bind(("lift2.grasp_object@1",), context)
    pose = (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))

    result = pool.functions()["grasp_object"](pose, pose, "red apple", 0)

    summary = json.loads((tmp_path / "tool_trace.jsonl").read_text().splitlines()[0])
    assert result["success"] is True
    assert result["contact_at_grasp"] is False
    assert summary["status"] == "completed"
    assert summary["failure_code"] is None
    assert "ToolTraceFailure" not in capsys.readouterr().out


@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_sidecar_trace_preserves_tool_exception(tmp_path, error_type, capsys):
    capability = _Capability()
    capability.move_error = error_type("planning failed for test")
    capability.diagnostic_cursor = lambda: 0
    capability.diagnostic_events_since = lambda cursor: [
        {"phase": "joint_motion_result", "status": "success"}
    ]
    context = _context(capability)
    context.diagnostic_output_dir = tmp_path
    pool = create_default_registry().bind(("lift2.move_hand@1",), context)

    with pytest.raises(error_type, match="planning failed for test"):
        pool.functions()["move_hand"]((np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0])))

    summary = json.loads((tmp_path / "tool_trace.jsonl").read_text().splitlines()[0])
    detail = json.loads((tmp_path / summary["artifact"]).read_text())
    assert summary["status"] == "exception"
    assert detail["exception"]["type"] == error_type.__name__
    assert detail["exception"]["message"] == "planning failed for test"
    failure_line = next(
        line for line in capsys.readouterr().out.splitlines()
        if line.startswith("[RoboLab/ToolTraceFailure] ")
    )
    failure = json.loads(failure_line.split("] ", 1)[1].rsplit(" artifact=", 1)[0])
    assert failure["status"] == "exception"
    assert failure["failure_code"] == "TOOL_EXCEPTION"
    assert failure["diagnostic_phase"] == "joint_motion_result"
    assert failure["diagnostic_status"] == "success"

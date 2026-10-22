from __future__ import annotations

import json

import numpy as np

from robolab.agent_tools import ToolContextExpiredError
from robolab.eval.tool_session import Lift2ToolSession
from robolab.services import ServiceHandle


class _Backend:
    output_dir = "."

    def get_camera_observation(self, name):
        return {
            "images": {
                "rgb": np.zeros((2, 3, 4), dtype=np.uint8),
                "depth": np.ones((2, 3, 1), dtype=np.float32),
            }
        }

    def _settle_robot(self, steps=5):
        return None

    def navigate_to_pose(self, target, **kwargs):
        return {
            "planned": True,
            "executed": True,
            "reached": True,
            "candidate_goal_pose": list(target),
        }


class _Supervisor:
    instances = []

    def __init__(self, specs, log_dir):
        self.specs = tuple(specs)
        self.log_dir = log_dir
        self.required = None
        self.stopped = False
        self.instances.append(self)

    def start(self, required):
        self.required = tuple(required)
        return {
            service_id: ServiceHandle(
                service_id,
                f"http://{service_id}",
                10.0,
                "1",
                f"{service_id}-revision",
            )
            for service_id in self.required
        }

    def stop(self):
        self.stopped = True


class _Planner:
    def __init__(self):
        self.calls = []
        self.destroyed = False

    def plan_and_execute(self, target, arm=0, allow_lift=True):
        self.calls.append((target, arm, allow_lift))
        return True

    def destroy(self):
        self.destroyed = True

    def begin_episode(self):
        self.calls.clear()


def test_session_derives_closure_writes_manifest_and_revokes(tmp_path):
    _Supervisor.instances.clear()
    planner = _Planner()
    selected = (
        "lift2.get_env_observation@1",
        "lift2.segment_sam3_text_prompt@1",
        "lift2.point_prompt_molmo@1",
        "lift2.move_hand@1",
    )
    session = Lift2ToolSession.create(
        _Backend(),
        selected,
        output_dir=tmp_path,
        supervisor_factory=_Supervisor,
        planner_factory=lambda runtime, device: planner,
    )

    supervisor = _Supervisor.instances[-1]
    assert supervisor.required == ("molmo", "sam3")
    assert session.selected_tool_ids == selected
    assert tuple(session.bound_tools.functions()) == (
        "get_env_observation",
        "segment_sam3_text_prompt",
        "point_prompt_molmo",
        "move_hand",
    )
    rgb, depth = session.bound_tools.functions()["get_env_observation"]()
    assert rgb.shape == (2, 3, 3)
    assert depth.shape == (2, 3)
    assert session.bound_tools.functions()["move_hand"](
        (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
    )
    assert len(planner.calls) == 1

    manifest = json.loads(session.manifest_path.read_text(encoding="utf-8"))
    assert manifest["tool_ids"] == list(selected)
    assert manifest["manifest_version"] == 2
    assert len(manifest["tool_schema_sha256"]) == 64
    assert len(manifest["lift2_tool_implementation_sha256"]) == 64
    assert manifest["tool_contract_path"] == (
        "configs/agent_tools/contracts/lift2_tool_contract.json"
    )
    assert len(manifest["tool_contract_sha256"]) == 64
    assert "profile_id" not in manifest
    assert "transport" not in manifest
    assert len(manifest["curobo_config_sha256"]) == 64
    assert set(manifest["service_models"]) == {"sam3", "molmo"}

    function = session.bound_tools.functions()["move_hand"]
    session.close()
    assert planner.destroyed
    assert supervisor.stopped
    try:
        function((np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0])))
    except ToolContextExpiredError:
        pass
    else:
        raise AssertionError("closed tool pool accepted a motion call")


def test_session_begin_episode_preserves_bound_function_identity(tmp_path):
    session = Lift2ToolSession.create(
        _Backend(),
        ("lift2.get_env_observation@1",),
        output_dir=tmp_path,
        supervisor_factory=_Supervisor,
    )
    function = session.bound_tools.functions()["get_env_observation"]
    session.mark_terminated()
    session.begin_episode()
    assert session.bound_tools.functions()["get_env_observation"] is function
    session.close()


def test_session_can_disable_aspire_agent_evidence_without_disabling_trace(tmp_path):
    session = Lift2ToolSession.create(
        _Backend(),
        ("lift2.get_env_observation@1",),
        output_dir=tmp_path,
        record_agent_evidence=False,
        supervisor_factory=_Supervisor,
    )
    session.bound_tools.functions()["get_env_observation"]()

    manifest = json.loads(session.manifest_path.read_text(encoding="utf-8"))
    assert manifest["record_agent_evidence"] is False
    assert not (tmp_path / "agent_evidence").exists()
    assert list((tmp_path / "tool_trace").glob("*.json"))
    session.close()


def test_navigation_tool_does_not_require_curobo_base_planner(tmp_path):
    planner = _Planner()
    planner.last_plan_diagnostics = {"outcome": "not_called"}
    session = Lift2ToolSession.create(
        _Backend(),
        ("lift2.navigate_to_pose@1",),
        output_dir=tmp_path,
        supervisor_factory=_Supervisor,
        navigation_planner_factory=lambda runtime, device: planner,
    )

    assert session.navigation_planner is None
    result = session.runtime.navigate_to_pose((1.0, 2.0, 0.3))
    assert result["reached"]
    assert planner.calls == []

    session.close()
    assert not planner.destroyed

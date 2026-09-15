from __future__ import annotations

import inspect
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[2]
CAPX_ROOT = ROOT / "policies/cap-x"
if str(CAPX_ROOT) not in sys.path:
    sys.path.insert(0, str(CAPX_ROOT))
for package_name, package_path in {
    "capx.envs.simulators": CAPX_ROOT / "capx/envs/simulators",
    "capx.integrations": CAPX_ROOT / "capx/integrations",
}.items():
    if package_name not in sys.modules:
        package = types.ModuleType(package_name)
        package.__package__ = package_name
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package

import capx.integrations.lift2.control as capx_lift2_control
from capx.integrations.lift2.control import Lift2ToolPoolApi
from capx.envs.tasks.base import CodeExecutionEnvBase
from robolab.agent_tools import AgentToolProfile, ToolContext, create_default_registry
from robolab.agent_tools.adapters import PythonFunctionAdapter, render_bound_tool_docs


class _Capabilities:
    def __init__(self):
        self.motion_calls = []

    def get_env_observation(self):
        return np.zeros((2, 2, 3), dtype=np.uint8), np.ones((2, 2), dtype=np.float32)

    def segment_sam3_text_prompt(self, rgb, text_prompt):
        return [{"label": text_prompt, "mask": np.ones((2, 2), dtype=bool)}]

    def move_hand(self, target_pose, arm=0, allow_lift=True):
        self.motion_calls.append((target_pose, arm, allow_lift))
        return True

    def settle_robot(self):
        return None


def _pool():
    capability = _Capabilities()
    context = ToolContext(
        runtime=capability,
        perception=capability,
        motion=capability,
        manipulation=capability,
        navigation=capability,
        platform=capability,
    )
    pool = create_default_registry().bind(
        (
            "lift2.get_env_observation@1",
            "lift2.segment_sam3_text_prompt@1",
            "lift2.move_hand@1",
        ),
        context,
    )
    return pool, capability


def test_capx_and_plain_python_adapters_expose_same_callables_and_results():
    pool, capability = _pool()
    session = SimpleNamespace(bound_tools=pool)
    capx = Lift2ToolPoolApi(SimpleNamespace(get_tool_session=lambda: session))
    plain = PythonFunctionAdapter(pool)

    assert tuple(capx.functions()) == tuple(plain.functions()) == (
        "get_env_observation",
        "segment_sam3_text_prompt",
        "move_hand",
    )
    for name in capx.functions():
        assert inspect.signature(capx.functions()[name]) == inspect.signature(
            plain.functions()[name]
        )
    capx_result = capx.functions()["segment_sam3_text_prompt"](
        np.zeros((2, 2, 3), dtype=np.uint8), "apple"
    )
    plain_result = plain.call(
        "segment_sam3_text_prompt",
        np.zeros((2, 2, 3), dtype=np.uint8),
        "apple",
    )
    assert capx_result[0]["label"] == plain_result[0]["label"] == "apple"

    target = (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
    assert capx.functions()["move_hand"](target, arm=1)
    assert plain.call("move_hand", target, arm=1)
    assert capability.motion_calls == [(target, 1, True), (target, 1, True)]


def test_adapters_fail_closed_for_unselected_tool():
    pool, _ = _pool()
    adapter = PythonFunctionAdapter(pool)
    try:
        adapter.call("solve_ik", np.zeros(3), np.array([1.0, 0.0, 0.0, 0.0]))
    except PermissionError as error:
        assert "not exposed" in str(error)
    else:
        raise AssertionError("adapter accepted an unbound tool")


def test_capx_adapter_fails_when_profile_cannot_preserve_task_pool(monkeypatch):
    pool, _ = _pool()
    restricted = AgentToolProfile(
        "restricted-capx",
        frozenset({"lift2.get_env_observation@1"}),
        transport="python_callable",
    )
    monkeypatch.setattr(capx_lift2_control, "CAPX_LIFT2_PROFILE", restricted)
    with pytest.raises(ValueError, match="does not support"):
        Lift2ToolPoolApi(
            SimpleNamespace(
                get_tool_session=lambda: SimpleNamespace(bound_tools=pool)
            )
        )


def test_capx_docs_are_derived_from_project_specs():
    pool, _ = _pool()
    api = Lift2ToolPoolApi(
        SimpleNamespace(
            get_tool_session=lambda: SimpleNamespace(bound_tools=pool)
        )
    )
    docs = api.combined_doc()
    assert docs == render_bound_tool_docs(pool)
    assert "move_hand(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True)" in docs
    assert "Collision-aware motion" in docs


def test_capx_docs_explain_navigation_data_and_success_contracts():
    capability = _Capabilities()
    context = ToolContext(
        runtime=capability,
        perception=capability,
        motion=capability,
        manipulation=capability,
        navigation=capability,
        platform=capability,
    )
    pool = create_default_registry().bind(
        (
            "lift2.get_object_pose@1",
            "lift2.get_navigation_pose@1",
            "lift2.navigate_to_pose@1",
            "lift2.move_lift@1",
        ),
        context,
    )
    api = Lift2ToolPoolApi(
        SimpleNamespace(
            get_tool_session=lambda: SimpleNamespace(bound_tools=pool)
        )
    )

    docs = api.combined_doc()
    assert "get_object_pose" in docs
    assert "get_navigation_pose(table[3], apple[3])" in docs
    assert "shaped (N, 3)" in docs
    assert "using five candidates" in docs
    assert "requested_goal_reached" in docs
    assert "success=True only when the requested goal is reached" in docs
    assert "alternative_candidate_reached=True" in docs
    assert "not a world Z coordinate" in docs
    assert "within [0.0, 0.46] meters" in docs


def test_capx_lift2_generated_namespace_omits_backend_and_api_objects():
    environment = object.__new__(CodeExecutionEnvBase)
    environment.cfg = SimpleNamespace(expose_backend_globals=False)
    environment.low_level_env = SimpleNamespace(secret_backend=True)
    environment._apis = {
        "tools": SimpleNamespace(
            functions=lambda: {"visible_tool": lambda: "ok"}
        )
    }
    environment._init_exec_globals()
    assert "env" not in environment._exec_globals
    assert "APIS" not in environment._exec_globals
    assert environment._exec_globals["visible_tool"]() == "ok"


def test_code_execution_env_close_delegates_to_low_level_environment():
    calls = []
    environment = object.__new__(CodeExecutionEnvBase)
    environment.low_level_env = SimpleNamespace(close=lambda: calls.append("closed"))

    environment.close()

    assert calls == ["closed"]

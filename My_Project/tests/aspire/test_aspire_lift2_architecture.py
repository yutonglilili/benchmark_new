from __future__ import annotations

import ast
import inspect
import json
import sys
import types
import threading
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from omegaconf import OmegaConf


ROOT = Path(__file__).resolve().parents[2]
ASPIRE_ROOT = ROOT / "policies/ASPIRE"
for path in (ROOT, ASPIRE_ROOT, ROOT / "policies/cap-x"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
for package_name, package_path in {
    "capx.envs.simulators": ROOT / "policies/cap-x/capx/envs/simulators",
    "capx.integrations": ROOT / "policies/cap-x/capx/integrations",
}.items():
    if package_name not in sys.modules:
        package = types.ModuleType(package_name)
        package.__package__ = package_name
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package

from aspire.sim.cap.envs.simulators.lift2_robolab import (  # noqa: E402
    Lift2SuiteConfig,
    RoboLabLift2LowLevel,
)
from aspire.sim.cap.envs.tasks.base import (  # noqa: E402
    CodeExecEnvConfig,
    CodeExecutionEnvBase,
)
from aspire.sim.cap.integrations.lift2.control import (  # noqa: E402
    Lift2ToolPoolApi as AspireLift2ToolPoolApi,
)
from capx.envs.simulators.lift2_robolab import (  # noqa: E402
    RoboLabLift2LowLevel as CapxRoboLabLift2LowLevel,
    _ToolSessionConfig as CapxToolSessionConfig,
)
from policies.aspire_family.evaluate import (  # noqa: E402
    _app_launcher_namespace,
    _prepare_config,
    _resolve_output_dirs,
)
from capx.integrations.lift2.control import (  # noqa: E402
    Lift2ToolPoolApi as CapxLift2ToolPoolApi,
)
from robolab.agent_tools import ToolContext, create_default_registry  # noqa: E402


class _Capabilities:
    def get_env_observation(self):
        return np.zeros((2, 2, 3), dtype=np.uint8), np.ones((2, 2), dtype=np.float32)

    def move_hand(self, target_pose, arm=0):
        return True

    def settle_robot(self):
        return None


def _pool():
    capabilities = _Capabilities()
    context = ToolContext(
        runtime=capabilities,
        perception=capabilities,
        motion=capabilities,
        manipulation=capabilities,
        navigation=capabilities,
        platform=capabilities,
    )
    return create_default_registry().bind(
        ("lift2.get_env_observation@1", "lift2.move_hand@1"),
        context,
    )


def _namespace(expose_backend_globals: bool) -> dict[str, object]:
    environment = object.__new__(CodeExecutionEnvBase)
    environment.cfg = SimpleNamespace(
        expose_backend_globals=expose_backend_globals,
    )
    environment.low_level_env = SimpleNamespace(secret_backend=True)
    environment._apis = {
        "tools": SimpleNamespace(
            functions=lambda: {"visible_tool": lambda: "ok"}
        )
    }
    environment._init_exec_globals()
    return environment._exec_globals


def test_upstream_namespace_default_is_preserved():
    cfg = CodeExecEnvConfig(low_level="placeholder", apis=[])
    assert cfg.expose_backend_globals is True
    namespace = _namespace(True)
    assert namespace["env"].secret_backend is True
    assert "APIS" in namespace
    assert namespace["visible_tool"]() == "ok"


def test_lift2_namespace_exposes_only_bound_functions():
    namespace = _namespace(False)
    assert "env" not in namespace
    assert "APIS" not in namespace
    assert namespace["visible_tool"]() == "ok"


@pytest.mark.parametrize("policy_catches_interrupt", [False, True])
def test_swallowed_callback_timeout_stops_policy_and_next_trial_can_run(policy_catches_interrupt):
    environment = object.__new__(CodeExecutionEnvBase)
    environment.cfg = SimpleNamespace(expose_backend_globals=False)
    environment._get_observation = lambda: {}
    environment.policy_timeout_event = threading.Event()
    calls = []

    def callback_tool():
        calls.append("callback")
        try:
            environment.policy_timeout_event.set()
            raise KeyboardInterrupt()
        except KeyboardInterrupt:
            pass  # Isaac's async callback can swallow the watchdog interrupt.

    environment._apis = {"tools": SimpleNamespace(functions=lambda: {
        "callback_tool": callback_tool,
        "next_tool": lambda: calls.append("next"),
    })}
    environment._init_exec_globals()
    code = "callback_tool()\nnext_tool()\nRESULT=True"
    if policy_catches_interrupt:
        code = "try:\n    callback_tool()\nexcept BaseException:\n    pass\nnext_tool()\nRESULT=True"
    with pytest.raises(KeyboardInterrupt, match="budget exhausted"):
        environment._exec_user_code(code)
    assert calls == ["callback"]
    assert environment._exec_globals["RESULT"] is None

    # Runner clears its per-trial event; the resident process remains usable.
    environment.policy_timeout_event = None
    environment._init_exec_globals()
    assert environment._exec_user_code("next_tool()\nRESULT=True")["ok"]
    assert calls == ["callback", "next"]


def test_policy_interrupt_propagates_but_regular_code_error_is_reported():
    environment = object.__new__(CodeExecutionEnvBase)
    environment.cfg = SimpleNamespace(expose_backend_globals=False)
    environment._get_observation = lambda: {}
    environment._apis = {}
    environment._init_exec_globals()
    with pytest.raises(KeyboardInterrupt):
        environment._exec_user_code("raise KeyboardInterrupt()")
    result = environment._exec_user_code("raise ValueError('policy failed')")
    assert not result["ok"]
    assert "ValueError: policy failed" in result["stderr"]


def test_lift2_timeout_exits_physics_loop_without_async_interrupt(monkeypatch):
    import time
    import _thread
    from aspire.sim.cap.envs import runner
    from aspire.sim.cap.envs.tasks.lift2.lift2_behavior import Lift2CodeEnv
    from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime

    environment = object.__new__(Lift2CodeEnv)
    runtime = object.__new__(IsaacLift2Runtime)
    runtime._action = SimpleNamespace(clone=lambda: None)
    runtime._hold_fixed_base = lambda: None
    runtime._hold_fixed_lift = lambda: None
    runtime._capture_joint_control_trace = lambda: None
    runtime._update_step_result = lambda result: None
    steps = []

    def physics_step(action):
        # Kit runs callbacks inside this boundary. Cancellation must propagate
        # outside it, even when that callback runner catches BaseException.
        try:
            time.sleep(0.005)
            steps.append(1)
        except BaseException:
            pass

    runtime.env = SimpleNamespace(step=physics_step)
    runtime.set_execution_check(environment._raise_if_policy_timed_out)
    signals = []
    monkeypatch.setattr(_thread, 'interrupt_main', lambda: signals.append(1))

    def trial(env, *args, partial_artifacts):
        partial_artifacts['execution_active_event'].set()
        while True:
            runtime._step_once()

    saved = []
    monkeypatch.setattr(runner, '_run_single_trial', trial)
    monkeypatch.setattr(runner, '_build_timeout_summary',
                        lambda *args: saved.append(args) or 'timeout summary')
    assert runner._run_single_trial_with_timeout(
        environment, 1, None, {}, None, 1) == 'timeout summary'
    assert steps and saved and not signals
    assert environment.policy_timeout_event is None
    previous = len(steps)
    runtime._step_once()
    assert len(steps) == previous + 1


def test_aspire_and_capx_use_the_same_bound_tool_contract():
    pool = _pool()
    provider = SimpleNamespace(
        get_tool_session=lambda: SimpleNamespace(bound_tools=pool)
    )
    aspire = AspireLift2ToolPoolApi(provider)
    capx = CapxLift2ToolPoolApi(provider)

    assert tuple(aspire.functions()) == tuple(capx.functions())
    assert aspire.combined_doc() == capx.combined_doc()
    for name in aspire.functions():
        assert inspect.signature(aspire.functions()[name]) == inspect.signature(
            capx.functions()[name]
        )


def test_lift2_low_level_has_no_arbitrary_backend_forwarding():
    assert "__getattr__" not in RoboLabLift2LowLevel.__dict__
    required = {
        "reset",
        "step",
        "get_observation",
        "compute_reward",
        "task_completed",
        "render",
        "enable_video_capture",
        "get_video_frames",
        "close",
    }
    assert required <= set(RoboLabLift2LowLevel.__dict__)


def test_non_contiguous_instance_ids_reach_backend_reset(tmp_path):
    reset_calls = []

    class Backend:
        def reset(self, *, seed=None, options=None):
            reset_calls.append((seed, dict(options or {})))
            return {}, {"backend": True}

    episodes = []
    environment = object.__new__(RoboLabLift2LowLevel)
    environment._config = Lift2SuiteConfig(
        tool_ids=("lift2.get_env_observation@1",),
        service_config="unused.yaml",
        output_dir=str(tmp_path),
        device="cpu",
        evaluation_mode="fast",
        instance_ids=(7, 42, 105),
    )
    environment._backend = Backend()
    environment._tool_session = SimpleNamespace(
        begin_episode=lambda: episodes.append("begin")
    )
    environment._instance_map = {}

    for trial in (1, 2, 3):
        _, info = environment.reset(seed=trial, options={"trial": trial})
        assert info["trial"] == trial

    assert [item[0] for item in reset_calls] == [7, 42, 105]
    assert [item[1]["instance_id"] for item in reset_calls] == [7, 42, 105]
    assert episodes == ["begin", "begin", "begin"]
    payload = json.loads((tmp_path / "instance_map.json").read_text())
    assert payload["trials"] == [
        {"instance_id": 7, "trial": 1},
        {"instance_id": 42, "trial": 2},
        {"instance_id": 105, "trial": 3},
    ]


def test_capx_uses_the_same_non_contiguous_instance_mapping(tmp_path):
    reset_calls = []

    class Backend:
        def reset(self, *, seed=None, options=None):
            reset_calls.append((seed, dict(options or {})))
            return {}, {"backend": True}

    episodes = []
    environment = object.__new__(CapxRoboLabLift2LowLevel)
    environment._config = CapxToolSessionConfig(
        tool_ids=("lift2.get_env_observation@1",),
        service_config="unused.yaml",
        output_dir=str(tmp_path),
        device="cpu",
        evaluation_mode="fast",
        record_agent_evidence=True,
        instance_ids=(7, 42, 105),
    )
    environment._backend = Backend()
    environment._tool_session = SimpleNamespace(
        begin_episode=lambda: episodes.append("begin")
    )
    environment._instance_map = {}

    for trial in (1, 2, 3):
        _, info = environment.reset(seed=trial, options={"trial": trial})
        assert info == {
            "backend": True,
            "trial": trial,
            "instance_id": (7, 42, 105)[trial - 1],
        }

    assert [item[0] for item in reset_calls] == [7, 42, 105]
    assert [item[1]["instance_id"] for item in reset_calls] == [7, 42, 105]
    assert episodes == ["begin", "begin", "begin"]
    payload = json.loads((tmp_path / "instance_map.json").read_text())
    assert payload["architecture"] == "capx"
    assert payload["trials"] == [
        {"instance_id": 7, "trial": 1},
        {"instance_id": 42, "trial": 2},
        {"instance_id": 105, "trial": 3},
    ]


def test_prepare_config_forces_lift2_tool_boundary_and_instance_count(tmp_path):
    source = ASPIRE_ROOT / "aspire/sim/env_configs/lift2/lift2_agent.yaml"
    args = Namespace(
        config_path=source,
        instance_ids=[7, 42, 105],
        total_trials=None,
        output_dir=None,
        evolve_skill_library=False,
        skill_library_path=None,
        replay_code=None,
        prompt_context_file=None,
    )
    generated = _prepare_config(
        args,
        ("lift2.get_env_observation@1",),
        tmp_path,
    )
    cfg = OmegaConf.load(generated)
    assert cfg.trials == 3
    assert cfg.env._target_.endswith("Lift2CodeEnv")
    assert cfg.env.cfg.low_level == "robolab_lift2"
    assert cfg.env.cfg.apis == ["Lift2ToolPoolApi"]
    assert cfg.env.cfg.expose_backend_globals is False
    assert "api_servers" not in cfg


def test_evaluator_uses_upstream_oracle_flag_without_extending_launch_args():
    source_path = ROOT / "policies/aspire_family/evaluate.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    launch_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "LaunchArgs"
    ]
    assert len(launch_calls) == 1
    keywords = {keyword.arg for keyword in launch_calls[0].keywords}
    assert "replay_code" not in keywords
    assert "use_oracle_code" in keywords


def test_lift2_api_uses_original_aspire_trace_wrapper():
    from aspire.sim.cap.integrations.trace_logger import TracedApiMixin
    from aspire.sim.cap.integrations.lift2.control import TracedLift2ToolPoolApi

    assert issubclass(TracedLift2ToolPoolApi, TracedApiMixin)
    assert hasattr(TracedLift2ToolPoolApi, "get_trace_logger")


def test_replay_output_path_matches_native_oracle_model_insertion(tmp_path):
    args = Namespace(
        output_dir=str(tmp_path / "campaign/run_001"),
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        model="ignored-for-native-oracle",
        replay_code=tmp_path / "program.py",
    )
    base, final = _resolve_output_dirs(args)
    assert final == base.parent / "oracle" / base.name


def test_runtime_forwards_reset_options_to_robolab_environment():
    source = (ROOT / "robolab/core/runtime/isaac_lift2.py").read_text(
        encoding="utf-8"
    )
    assert "self.env.reset(seed=seed, options=options)" in source


def test_obsolete_architecture_paths_are_absent():
    obsolete = (
        "policies/aspire_family/coordinator.py",
        "policies/aspire_family/bridge.py",
        "policies/aspire_family/tool_adapter.py",
        "policies/aspire_family/aspire_lift2.yaml",
        "policies/capx_family/bridge.py",
        "policies/capx_family/grasp_debug.py",
        "policies/capx_family/tool_adapter.py",
        "policies/cap-x/capx/integrations/lift2/frames.py",
        "policies/cap-x/capx/integrations/lift2/kinematics.py",
        "configs/agent_tools/contracts/r1pro_alignment_contract_v1.json",
        "configs/agent_tools/contracts/lift2_tool_contract_v2.json",
        "AGENT_TOOL_POOL_ARCHITECTURE_PLAN.md",
        "CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT.md",
        "CAPX_LIFT2_R1PRO_SOURCE_LEVEL_AUDIT.md",
        "CAPX_LIFT2_INTEGRATION_PLAN.md",
        "CAPX_ASPIRE_LIFT2_FULL_ARCHITECTURE_MODIFICATION_PLAN.md",
        "paper/aspire_original_vs_myr_project_gap_analysis.md",
        "audits/ASPIRE_LIFT2_ADDITIVE_DELTA.md",
        "audits/CAPX_ARCHITECTURE_REACHABILITY.md",
    )
    assert [relative for relative in obsolete if (ROOT / relative).exists()] == []
    contracts = sorted(
        path.name
        for path in (ROOT / "configs/agent_tools/contracts").glob("*.json")
    )
    assert contracts == ["lift2_tool_contract.json"]


def test_formal_sources_do_not_reference_obsolete_architecture_paths():
    forbidden = (
        "r1pro_alignment_contract_v1",
        "CAPX_LIFT2_R1PRO_API_ALIGNMENT_REPORT",
        "aspire_family.coordinator",
        "ASPIRE_CAMPAIGN_FILE",
        "aspire_family.bridge",
        "aspire_family.tool_adapter",
        "aspire_family/aspire_lift2.yaml",
        "lift2_tool_contract_v2",
        "alignment_reference_name",
        "alignment_reference_sha256",
    )
    paths = [
        *(ROOT / "policies").rglob("*.py"),
        *(ROOT / "policies").rglob("*.md"),
        *(ROOT / "robolab").rglob("*.py"),
        *(ROOT / "scripts").rglob("*.py"),
        *(ROOT / "scripts").rglob("*.sh"),
        *(ROOT / "configs").rglob("*.json"),
        *(ROOT / "configs").rglob("*.yaml"),
        *ROOT.glob("*.md"),
    ]
    violations = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        for token in forbidden:
            if token in source:
                violations.append(f"{path.relative_to(ROOT)}: {token}")
    assert violations == []


def test_unified_shell_contains_no_obsolete_aspire_dispatch():
    shell = (ROOT / "scripts/run_evaluation.sh").read_text(encoding="utf-8")
    assert "ASPIRE_CAMPAIGN_FILE" not in shell
    assert "aspire_family.coordinator" not in shell


def test_unified_shell_uses_formal_python_and_symmetric_lift2_inputs():
    shell = (ROOT / "scripts/run_evaluation.sh").read_text(encoding="utf-8")
    assert "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python" in shell
    assert '"${EVAL_PYTHON}" scripts/evaluate.py' in shell
    assert shell.count('--service-config "${SERVICE_CONFIG:-configs/agent_tools/services_remote_models.yaml}"') == 2
    assert "CAPX_INSTANCE_ARGS" in shell
    assert "ASPIRE_INSTANCE_ARGS" in shell
    assert shell.count("--instance-ids") == 2
    assert shell.count('--evaluation-mode "${EVALUATION_MODE:-fast}"') == 2
    assert '--protocol "${ASPIRE_PROTOCOL:-aspire_native}"' in shell



def test_app_launcher_namespace_does_not_require_internal_device_flag():
    args = Namespace(headless=True, enable_cameras=True, device="cuda:0")
    launcher_args = _app_launcher_namespace(args)
    assert launcher_args.headless is True
    assert launcher_args.enable_cameras is True
    assert launcher_args.device == "cuda:0"
    assert not hasattr(launcher_args, "device_explicit")


def test_lift2_canonical_config_contains_no_upstream_robot_api():
    source = (
        ASPIRE_ROOT / "aspire/sim/env_configs/lift2/lift2_agent.yaml"
    ).read_text(encoding="utf-8")
    for forbidden in ("R1Pro", "Franka", "LIBERO", "Robosuite", "BEHAVIOR"):
        assert forbidden not in source
    assert "Lift2ToolPoolApi" in source
    assert "expose_backend_globals: false" in source

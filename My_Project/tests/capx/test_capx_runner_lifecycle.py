from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
CAPX_ROOT = ROOT / "policies/cap-x"
if str(CAPX_ROOT) not in sys.path:
    sys.path.insert(0, str(CAPX_ROOT))

# Runner lifecycle tests need only the abstract task/API packages. CaP-X's
# package initializers eagerly import every optional simulator, real-robot,
# Robosuite, LIBERO, JAX, and PyRoKi integration; the formal Lift2 evaluator
# deliberately installs the same minimal namespaces before importing runner.
for package_name, package_path in {
    "capx.envs.simulators": CAPX_ROOT / "capx/envs/simulators",
    "capx.envs.tasks": CAPX_ROOT / "capx/envs/tasks",
    "capx.integrations": CAPX_ROOT / "capx/integrations",
}.items():
    if package_name not in sys.modules:
        package = ModuleType(package_name)
        package.__package__ = package_name
        package.__path__ = [str(package_path)]
        sys.modules[package_name] = package

from capx.envs import runner
from capx.envs.tasks.base import CodeExecutionEnvBase, SimpleExecutor, _guard_trial_timeout
from capx.envs.timeouts import (
    TrialTimeout,
    clear_trial_timeout,
    mark_trial_timed_out,
)
from capx.utils.parallel_eval import run_parallel_with_setup


class _FakeEnv:
    def __init__(self) -> None:
        self.close_calls = 0
        self.frame_reads = 0

    def close(self) -> None:
        self.close_calls += 1

    def get_video_frames(self, *, clear: bool = False):
        self.frame_reads += 1
        return [object()]


def _raise_trial_timeout() -> None:
    raise TrialTimeout("budget expired")


def test_trial_timeout_bypasses_generated_exception_handler():
    executor = SimpleExecutor(env=object(), apis={"timeout": _raise_trial_timeout})

    with pytest.raises(TrialTimeout, match="budget expired"):
        executor.run(
            "try:\n"
            "    APIS['timeout']()\n"
            "except Exception:\n"
            "    RESULT = 'swallowed'\n"
        )


def test_code_execution_boundary_propagates_trial_timeout():
    env = object.__new__(CodeExecutionEnvBase)
    env.cfg = SimpleNamespace(expose_backend_globals=False)
    env._apis = {}
    env._exec_globals = {"raise_trial_timeout": _raise_trial_timeout}
    env._get_observation = lambda: {}

    with pytest.raises(TrialTimeout, match="budget expired"):
        env._exec_user_code("raise_trial_timeout()")


def test_tool_boundary_reraises_timeout_swallowed_by_simulator():
    def simulator_callback() -> str:
        mark_trial_timed_out("budget expired in simulator")
        try:
            raise TrialTimeout("caught by internal callback")
        except BaseException:
            return "incorrectly continued"

    try:
        with pytest.raises(TrialTimeout, match="budget expired in simulator"):
            _guard_trial_timeout(simulator_callback)()
    finally:
        clear_trial_timeout()


def test_signal_timeout_escapes_generated_exception_handler(monkeypatch):
    def generated_program(*_args, **_kwargs):
        try:
            while True:
                pass
        except Exception:
            return SimpleNamespace(trial=1)

    monkeypatch.setattr(runner, "_run_single_trial", generated_program)

    with pytest.raises(TrialTimeout, match="Trial 1 timed out"):
        runner._run_single_trial_with_timeout(
            env=_FakeEnv(),
            trial=1,
            args=SimpleNamespace(),
            config={"record_video": False},
            multi_turn_prompt=None,
            timeout_s=1,
            raise_on_timeout=True,
        )


def test_timeout_cannot_be_accepted_after_baseexception_handler(monkeypatch):
    def generated_program(*_args, **_kwargs):
        try:
            while True:
                pass
        except BaseException:
            return SimpleNamespace(trial=1)

    monkeypatch.setattr(runner, "_run_single_trial", generated_program)

    with pytest.raises(TrialTimeout, match="Trial 1 timed out"):
        runner._run_single_trial_with_timeout(
            env=_FakeEnv(),
            trial=1,
            args=SimpleNamespace(),
            config={"record_video": False},
            multi_turn_prompt=None,
            timeout_s=1,
            raise_on_timeout=True,
        )


def test_completed_trial_video_skips_fallback_frame_read(monkeypatch, tmp_path):
    env = _FakeEnv()
    writes = []
    monkeypatch.setattr(runner, "_write_video", lambda *args, **kwargs: writes.append(args))

    runner._save_buffered_trial_video(
        env,
        trial=1,
        config={"record_video": True, "output_dir": str(tmp_path)},
        partial_artifacts={"trial_video_saved": True},
    )

    assert env.frame_reads == 0
    assert writes == []


def test_timeout_fallback_finalizes_stream_without_reading_frames(tmp_path):
    class StreamingEnv(_FakeEnv):
        def __init__(self) -> None:
            super().__init__()
            self.finalized_to = None

        def has_streaming_video_capture(self) -> bool:
            return True

        def finalize_streaming_video_capture(self, output_dir):
            self.finalized_to = Path(output_dir)
            return {"cameras": {}, "errors": []}

    env = StreamingEnv()
    partial_artifacts = {
        "info_step": {
            "sandbox_rc": 0,
            "task_completed": False,
        },
        "reward": 0.0,
    }

    runner._save_buffered_trial_video(
        env,
        trial=1,
        config={"record_video": True, "output_dir": str(tmp_path)},
        partial_artifacts=partial_artifacts,
    )

    assert env.frame_reads == 0
    assert env.finalized_to == (
        tmp_path / "trial_01_sandboxrc_0_reward_0.000_taskcompleted_0"
    )
    assert partial_artifacts["trial_video_saved"] is True


def test_sequential_trial_batch_closes_environment_after_success(monkeypatch):
    env = _FakeEnv()
    monkeypatch.setattr(runner, "instantiate", lambda _factory: env)
    monkeypatch.setattr(
        runner,
        "_run_trial_with_retries",
        lambda *_args, **_kwargs: SimpleNamespace(trial=1),
    )

    summaries = runner._run_trial_batch(
        [1],
        args=SimpleNamespace(),
        env_factory={"cfg": {}},
        config={},
    )

    assert [summary.trial for summary in summaries] == [1]
    assert env.close_calls == 1


def test_sequential_trial_batch_closes_environment_after_error(monkeypatch):
    env = _FakeEnv()
    monkeypatch.setattr(runner, "instantiate", lambda _factory: env)

    def fail(*_args, **_kwargs):
        raise RuntimeError("trial failed")

    monkeypatch.setattr(runner, "_run_trial_with_retries", fail)

    with pytest.raises(RuntimeError, match="trial failed"):
        runner._run_trial_batch(
            [1],
            args=SimpleNamespace(),
            env_factory={"cfg": {}},
            config={},
        )

    assert env.close_calls == 1


def test_parallel_setup_helper_runs_teardown_in_single_worker_mode():
    state = SimpleNamespace(closed=False)

    results = run_parallel_with_setup(
        [1, 2],
        num_workers=1,
        setup_fn=lambda: state,
        trial_fn=lambda worker_state, trial: (worker_state.closed, trial),
        teardown_fn=lambda worker_state: setattr(worker_state, "closed", True),
    )

    assert results == [(False, 1), (False, 2)]
    assert state.closed

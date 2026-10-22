from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest


ASPIRE_ROOT = Path(__file__).resolve().parents[2] / "policies" / "ASPIRE"
if str(ASPIRE_ROOT) not in sys.path:
    sys.path.insert(0, str(ASPIRE_ROOT))

from aspire.sim.cap.integrations.trace_logger import TraceLogger, _wrap_function


@pytest.mark.parametrize("error_type", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_native_trace_records_and_propagates_interruptions(tmp_path, error_type):
    logger = TraceLogger()
    error = error_type("execution interrupted")

    def interrupted():
        raise error

    with pytest.raises(error_type) as caught:
        _wrap_function(interrupted, "navigate_to_pose", logger)()
    assert caught.value is error
    logger.save(tmp_path)
    entry = json.loads((tmp_path / "trace.json").read_text())[0]
    assert entry["error"] == f"{error_type.__name__}: execution interrupted"
    assert "result" not in entry


def test_trace_logger_can_keep_trace_without_keyframes(tmp_path, monkeypatch):
    monkeypatch.setenv("ASPIRE_CAPTURE_KEYFRAMES", "0")
    logger = TraceLogger()
    logger.log_call(
        "get_env_observation",
        (),
        {},
        (
            np.zeros((8, 8, 3), dtype=np.uint8),
            np.zeros((8, 8), dtype=np.float32),
        ),
        1.0,
    )
    logger.save(tmp_path)

    assert (tmp_path / "trace.json").is_file()
    assert not (tmp_path / "keyframes").exists()


def test_trace_logger_saves_terminal_frame_without_video(tmp_path, monkeypatch):
    monkeypatch.setenv("ASPIRE_CAPTURE_KEYFRAMES", "1")
    logger = TraceLogger()
    logger.set_env(
        SimpleNamespace(
            get_observation=lambda: {
                "agentview": {
                    "images": {
                        "rgb": np.zeros((8, 8, 3), dtype=np.uint8)
                    }
                }
            }
        )
    )

    logger.save(tmp_path)

    assert (tmp_path / "keyframes/final_obs_agentview.jpg").is_file()


def test_capture_setting_changes_between_resident_trials(tmp_path, monkeypatch):
    monkeypatch.setenv('ASPIRE_CAPTURE_KEYFRAMES', '0')
    logger = TraceLogger()
    monkeypatch.setenv('ASPIRE_CAPTURE_KEYFRAMES', '1')
    logger.reset()
    logger.log_call('get_env_observation', (), {}, (np.zeros((8,8,3), dtype=np.uint8), np.zeros((8,8))), 1.)
    logger.save(tmp_path)
    assert list((tmp_path / 'keyframes').glob('*.jpg'))


def test_lift2_trace_never_substitutes_operator_render_for_missing_public_camera(tmp_path, monkeypatch):
    from aspire.sim.cap.integrations.lift2.control import TracedLift2ToolPoolApi
    monkeypatch.setenv('ASPIRE_CAPTURE_KEYFRAMES', '1')
    def missing_camera():
        raise RuntimeError('public camera unavailable')
    render_calls = []
    def forbidden_render(*args, **kwargs):
        render_calls.append(True)
        return np.ones((8, 8, 3), dtype=np.uint8)
    env = SimpleNamespace(get_observation=missing_camera, render=forbidden_render,
        get_tool_session=lambda: SimpleNamespace(bound_tools=SimpleNamespace(tool_ids=(), functions=lambda: {})))
    api = TracedLift2ToolPoolApi(env)
    logger = api.get_trace_logger()
    logger.save(tmp_path)
    assert not render_calls
    assert (tmp_path / 'trace.json').exists()
    assert not (tmp_path / 'keyframes').exists()

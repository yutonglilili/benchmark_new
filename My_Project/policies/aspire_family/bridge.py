"""Compatibility names for the project-owned Isaac Lift2 runtime.

ASPIRE's low-level environment is Gymnasium-compatible, so the existing
RoboLab runtime can be used without importing CaP-X.
"""
from dataclasses import dataclass
from typing import Any
from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime

@dataclass(frozen=True)
class _ToolSessionConfig:
    tool_ids: tuple[str, ...]
    service_config: str
    output_dir: str
    device: str
    evaluation_mode: str

_TOOL_SESSION_CONFIG: _ToolSessionConfig | None = None

def configure_tool_session(tool_ids: tuple[str, ...], *, service_config: str,
                           output_dir: str, device: str,
                           evaluation_mode: str = "full") -> None:
    global _TOOL_SESSION_CONFIG
    _TOOL_SESSION_CONFIG = _ToolSessionConfig(tuple(tool_ids), service_config,
                                               output_dir, device, evaluation_mode)

class RoboLabLift2Env:
    """ASPIRE low-level wrapper owning one RoboLab Lift2 tool session."""
    def __init__(self, **kwargs: Any) -> None:
        if _TOOL_SESSION_CONFIG is None:
            raise RuntimeError("ASPIRE Lift2 tool session is not configured")
        from robolab.eval.tool_session import Lift2ToolSession
        self._backend = IsaacLift2Runtime(**kwargs)
        try:
            c = _TOOL_SESSION_CONFIG
            self._tool_session = Lift2ToolSession.create(
                self._backend, c.tool_ids, output_dir=c.output_dir,
                service_config=c.service_config, device=c.device,
                evaluation_mode=c.evaluation_mode)
        except Exception:
            self._backend.close()
            raise
        self._backend.set_termination_callback(self._tool_session.mark_terminated)

    def get_tool_session(self): return self._tool_session
    def reset(self, *, seed=None, options=None):
        result = self._backend.reset(seed=seed, options=options)
        self._tool_session.begin_episode()
        return result
    def step(self, action): return self._backend.step(action)
    def get_observation(self): return self._backend.get_observation()
    def compute_reward(self): return self._backend.compute_reward()
    def task_completed(self) -> bool: return self._backend.task_completed()
    def render(self, mode="rgb_array"): return self._backend.render(mode)
    # ASPIRE's trial recorder expects the same multi-camera dictionary exposed
    # by RoboLab's ToolSession/runtime.  Do not fall through to the backend's
    # legacy single-stream get_video_frames() method (which caused empty or
    # one-frame ASPIRE videos).
    def get_video_frames(self, *, clear: bool = False):
        return self._backend.get_video_frames_by_camera(clear=clear)
    def get_video_frame_count(self) -> int:
        return self._backend.get_video_frame_count()
    def get_video_frames_range(self, start: int, end: int):
        return self._backend.get_video_frames_range(start, end)
    def get_wrist_video_frames(self, *, clear: bool = False):
        return self._backend.get_wrist_video_frames(clear=clear)
    def get_wrist_video_frames_range(self, start: int, end: int):
        return self._backend.get_wrist_video_frames_range(start, end)
    @property
    def max_steps(self): return self._backend.max_steps
    def __getattr__(self, name): return getattr(self._backend, name)

configure_bridge = configure_lift2_runtime

__all__ = ["RoboLabLift2Env", "configure_bridge", "configure_tool_session"]

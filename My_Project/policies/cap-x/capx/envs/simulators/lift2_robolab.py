"""Lazy CaP-X low-level entry point for the RoboLab ARX Lift2 backend."""

from __future__ import annotations

from typing import Any
from dataclasses import dataclass

from capx.envs.base import BaseEnv


@dataclass(frozen=True)
class _ToolSessionConfig:
    tool_ids: tuple[str, ...]
    service_config: str
    output_dir: str
    device: str
    evaluation_mode: str


_TOOL_SESSION_CONFIG: _ToolSessionConfig | None = None


def configure_tool_session(
    tool_ids: tuple[str, ...],
    *,
    service_config: str,
    output_dir: str,
    device: str,
    evaluation_mode: str = "full",
) -> None:
    global _TOOL_SESSION_CONFIG
    _TOOL_SESSION_CONFIG = _ToolSessionConfig(
        tuple(tool_ids), service_config, output_dir, device, evaluation_mode
    )


class RoboLabLift2LowLevel(BaseEnv):
    """Expose the project RoboLab backend without importing IsaacSim at module load."""

    def __init__(self, **kwargs: Any) -> None:
        if _TOOL_SESSION_CONFIG is None:
            raise RuntimeError("CaP-X Lift2 tool session is not configured")
        from robolab.core.runtime import IsaacLift2Runtime
        from robolab.eval.tool_session import Lift2ToolSession

        self._backend = IsaacLift2Runtime(**kwargs)
        try:
            self._tool_session = Lift2ToolSession.create(
                self._backend,
                _TOOL_SESSION_CONFIG.tool_ids,
                output_dir=_TOOL_SESSION_CONFIG.output_dir,
                service_config=_TOOL_SESSION_CONFIG.service_config,
                device=_TOOL_SESSION_CONFIG.device,
                evaluation_mode=_TOOL_SESSION_CONFIG.evaluation_mode,
            )
        except Exception:
            self._backend.close()
            raise
        self._backend.set_termination_callback(self._tool_session.mark_terminated)

    def get_tool_session(self):
        return self._tool_session

    def reset(self, *, seed=None, options=None):
        result = self._backend.reset(seed=seed, options=options)
        self._tool_session.begin_episode()
        return result

    def step(self, action):
        return self._backend.step(action)

    def get_observation(self):
        return self._backend.get_observation()

    def compute_reward(self):
        return self._backend.compute_reward()

    def task_completed(self) -> bool:
        return self._backend.task_completed()

    def render(self, mode: str = "rgb_array"):
        return self._backend.render(mode=mode)

    @property
    def max_steps(self) -> int:
        return self._backend.max_steps

    @property
    def _sim_step_count(self) -> int:
        return self._backend._sim_step_count

    def render_wrist(self):
        return self._backend.render_wrist()

    def enable_video_capture(
        self, enabled: bool = True, *, clear: bool = True, wrist_camera: bool = False
    ) -> None:
        self._backend.enable_video_capture(
            enabled, clear=clear, wrist_camera=wrist_camera
        )

    def get_video_frames(self, *, clear: bool = False):
        return self._backend.get_video_frames(clear=clear)

    def get_video_frames_by_camera(self, *, clear: bool = False):
        return self._backend.get_video_frames_by_camera(clear=clear)

    def get_video_frame_count(self) -> int:
        return self._backend.get_video_frame_count()

    def get_video_frames_range(self, start: int, end: int):
        return self._backend.get_video_frames_range(start, end)

    def get_wrist_video_frames(self, *, clear: bool = False):
        return self._backend.get_wrist_video_frames(clear=clear)

    def get_wrist_video_frames_range(self, start: int, end: int):
        return self._backend.get_wrist_video_frames_range(start, end)

    def close(self) -> None:
        try:
            self._tool_session.close()
        finally:
            self._backend.close()


__all__ = ["RoboLabLift2LowLevel", "configure_tool_session"]

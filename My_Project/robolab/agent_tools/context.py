"""Episode-scoped dependencies for project-owned agent tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol


class EpisodeState:
    """Revocable state shared by every tool bound to one episode."""

    def __init__(self) -> None:
        self._active = True
        self._terminated = False

    @property
    def active(self) -> bool:
        return self._active

    @property
    def terminated(self) -> bool:
        return self._terminated

    def mark_terminated(self) -> None:
        self._terminated = True

    def reset(self) -> None:
        if not self._active:
            raise RuntimeError("Cannot reset a revoked tool episode")
        self._terminated = False

    def revoke(self) -> None:
        self._active = False


class RuntimeCapability(Protocol):
    def get_env_observation(self, camera: str = "head_camera", *, include_calibration: bool = False) -> Any: ...
    def capture_public_observation(
        self, camera_payloads: dict[str, str] | None = None
    ) -> dict[str, Any]: ...
    def settle_robot(self) -> None: ...
    def save_current_observation(self, name: str) -> None: ...
    def write_video(self, name: str) -> None: ...


@dataclass
class ToolContext:
    """Only project-owned capability objects may be exposed to tool code."""

    runtime: RuntimeCapability
    perception: Any
    motion: Any
    manipulation: Any
    navigation: Any
    platform: Any
    episode: EpisodeState = field(default_factory=EpisodeState)
    diagnostic_output_dir: Path | None = None
    diagnostic_level: str = "full"
    record_agent_evidence: bool = True
    execution_check: Callable[[], None] | None = None

    def revoke(self) -> None:
        self.episode.revoke()

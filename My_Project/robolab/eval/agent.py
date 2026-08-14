# SPDX-License-Identifier: Apache-2.0

"""Agent interface consumed by the RoboLab evaluation runtime."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Agent(ABC):
    """Minimal policy boundary between an environment and an action source.

    Implementations may be remote models, local neural policies, planners, or
    hand-written controllers. Returned actions must already match the active
    environment action schema.
    """

    @abstractmethod
    def act(self, observation: Any, instruction: str, *, env_id: int = 0) -> dict:
        """Return ``{"action": array_like, "viz": optional_rgb_image}``."""

    def act_batch(
        self,
        observation: Any,
        instruction: str,
        *,
        env_ids: list[int],
    ) -> dict[int, dict]:
        """Return one action result for every requested environment."""

        return {
            env_id: self.act(observation, instruction, env_id=env_id)
            for env_id in env_ids
        }

    def reset(self, *, env_id: int | None = None) -> None:
        """Clear episode state for one environment or all environments."""

        return None

    def close(self) -> None:
        """Release model or transport resources."""

        return None

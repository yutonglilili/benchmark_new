"""Lazy CaP-X low-level entry point for the RoboLab ARX Lift2 backend."""

from __future__ import annotations

from typing import Any

from capx.envs.base import BaseEnv


class RoboLabLift2LowLevel(BaseEnv):
    """Expose the project RoboLab backend without importing IsaacSim at module load."""

    def __init__(self, **kwargs: Any) -> None:
        from policies.capx_family.bridge import RoboLabLift2Env

        self._backend = RoboLabLift2Env(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._backend, name)

    def reset(self, *, seed=None, options=None):
        return self._backend.reset(seed=seed, options=options)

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

    def close(self) -> None:
        self._backend.close()


__all__ = ["RoboLabLift2LowLevel"]

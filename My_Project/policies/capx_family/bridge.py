"""Compatibility names for the project-owned Isaac Lift2 runtime."""

from robolab.core.runtime import IsaacLift2Runtime, configure_lift2_runtime

RoboLabLift2Env = IsaacLift2Runtime
configure_bridge = configure_lift2_runtime

__all__ = ["RoboLabLift2Env", "configure_bridge"]

"""ASPIRE agent-family integration for the RoboLab benchmark.

Keep package import side-effect free: ``python -m policies.aspire_family.evaluate``
imports this module before the evaluator can start Isaac Sim.  Importing the
tool profile eagerly also imported the complete RoboLab tool stack (including
CUDA/Omniverse consumers), which can corrupt Kit's device initialization.
"""

from __future__ import annotations

from typing import Any

__all__ = ["ASPIRE_LIFT2_PROFILE"]


def __getattr__(name: str) -> Any:
    """Lazily preserve the public package-level tool-profile export."""
    if name == "ASPIRE_LIFT2_PROFILE":
        from .tool_profile import ASPIRE_LIFT2_PROFILE

        return ASPIRE_LIFT2_PROFILE
    raise AttributeError(name)

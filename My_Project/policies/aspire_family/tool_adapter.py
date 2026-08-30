"""Thin ASPIRE ``ApiBase`` adapter over RoboLab's bound tool pool."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any

_ASPIRE_SIM = Path(__file__).resolve().parents[1] / "ASPIRE" / "aspire" / "sim"
if str(_ASPIRE_SIM) not in sys.path:
    sys.path.insert(0, str(_ASPIRE_SIM))

from aspire.sim.cap.integrations.base_api import ApiBase  # noqa: E402
from robolab.agent_tools import validate_profile_support  # noqa: E402
from .tool_profile import ASPIRE_LIFT2_PROFILE  # noqa: E402


class Lift2ToolPoolApi(ApiBase):
    """Expose exactly the task-selected RoboLab tools to ASPIRE code."""

    def __init__(self, env) -> None:
        super().__init__(env)
        provider = env
        if not hasattr(provider, "get_tool_session"):
            provider = getattr(env, "low_level_env", env)
        getter = getattr(provider, "get_tool_session", None)
        if getter is None:
            raise TypeError("ASPIRE environment must provide get_tool_session()")
        self._pool = getter().bound_tools
        validate_profile_support(tuple(self._pool.tool_ids), ASPIRE_LIFT2_PROFILE)

    def functions(self) -> dict[str, Any]:
        return dict(self._pool.functions())

    def combined_doc(self) -> str:
        return "\n\n".join(
            f"{spec.public_name}{inspect.signature(self.functions()[spec.public_name])}\n"
            f"  Doc:\n    {spec.summary}"
            for spec in self._pool.specs
        )


__all__ = ["Lift2ToolPoolApi"]

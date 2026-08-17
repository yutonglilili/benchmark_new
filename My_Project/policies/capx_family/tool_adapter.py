"""Thin CaP-X transport over a project-owned BoundToolPool."""

from __future__ import annotations

import inspect
from typing import Any

from capx.integrations.base_api import ApiBase
from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
from robolab.agent_tools import validate_profile_support


class Lift2ToolPoolApi(ApiBase):
    """Expose exactly the callables selected by the benchmark session."""

    def __init__(self, env) -> None:
        super().__init__(env)
        self._pool = env.get_tool_session().bound_tools
        validate_profile_support(self._pool.tool_ids, CAPX_LIFT2_PROFILE)

    def functions(self) -> dict[str, Any]:
        return dict(self._pool.functions())

    def combined_doc(self) -> str:
        functions = self._pool.functions()
        sections = []
        for spec in self._pool.specs:
            function = functions[spec.public_name]
            sections.append(
                f"{spec.public_name}{inspect.signature(function)}\n"
                f"  Doc:\n    {spec.summary}"
            )
        return "\n\n".join(sections)


__all__ = ["Lift2ToolPoolApi"]

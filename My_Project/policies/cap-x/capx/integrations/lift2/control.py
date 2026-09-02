"""CaP-X transport for the project-owned Lift2 BoundToolPool."""

from __future__ import annotations

from typing import Any

from capx.integrations.base_api import ApiBase
from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
from robolab.agent_tools import render_bound_tool_docs, validate_profile_support


class Lift2ToolPoolApi(ApiBase):
    """Expose exactly the project Tool callables selected for this task."""

    def __init__(self, env) -> None:
        super().__init__(env)
        self._pool = env.get_tool_session().bound_tools
        validate_profile_support(self._pool.tool_ids, CAPX_LIFT2_PROFILE)

    def functions(self) -> dict[str, Any]:
        return dict(self._pool.functions())

    def combined_doc(self) -> str:
        return render_bound_tool_docs(self._pool)

__all__ = ["Lift2ToolPoolApi"]

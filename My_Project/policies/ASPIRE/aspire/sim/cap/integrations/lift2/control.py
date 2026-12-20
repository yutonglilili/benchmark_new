"""Thin ASPIRE ``ApiBase`` adapter over a project-owned bound tool pool."""

from __future__ import annotations

from typing import Any

from aspire.sim.cap.integrations.base_api import ApiBase
from aspire.sim.cap.integrations.trace_logger import make_traced_api
from policies.aspire_family.tool_profile import ASPIRE_LIFT2_PROFILE
from robolab.agent_tools import render_bound_tool_docs, validate_profile_support


# The resident and RPC dispatcher own the callable set. Probe programs cannot
# add a motion tool by importing a helper or constructing a call by name.
PROBE_TOOLS = frozenset({
    "get_env_observation", "segment_sam3_text_prompt", "segment_sam3_point_prompt",
    "point_prompt_molmo", "get_sam3_mask", "get_object_pose",
    "get_current_joint_positions", "get_robot_relative_eef_pose",
})


class Lift2ToolPoolApi(ApiBase):
    """Expose exactly the task-selected RoboLab tools to generated code."""

    # Isaac render() is the operator's shoulder camera in full mode. Public
    # trace images must come from get_observation's head/wrist camera records.
    render_is_public = False

    def __init__(self, env) -> None:
        super().__init__(env)
        getter = getattr(env, "get_tool_session", None)
        if not callable(getter):
            raise TypeError("ASPIRE Lift2 environment must provide get_tool_session()")
        self._pool = getter().bound_tools
        validate_profile_support(self._pool.tool_ids, ASPIRE_LIFT2_PROFILE)

    def functions(self) -> dict[str, Any]:
        functions = dict(self._pool.functions())
        if getattr(self._env, "observation_only", False):
            return {name: fn for name, fn in functions.items() if name in PROBE_TOOLS}
        return functions

    def combined_doc(self) -> str:
        return render_bound_tool_docs(self._pool)


TracedLift2ToolPoolApi = make_traced_api(Lift2ToolPoolApi)


__all__ = ["Lift2ToolPoolApi", "TracedLift2ToolPoolApi"]

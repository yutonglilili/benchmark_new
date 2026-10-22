"""Framework-neutral Python-callable adapter for a bound tool pool."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Mapping

from ..contracts import ToolSpec
from ..registry import BoundToolPool

PUBLIC_API_EVIDENCE_GUIDANCE = (
    "Interpret each tool's return by its documented condition. A command "
    "acknowledgment, detected contact, IK solution or proposed pose does not "
    "establish stable holding, intended-object identity, a collision-free full "
    "trajectory or task success. Recheck relevant public feedback after motion. "
    "Motion tools have different collision-check scopes; arm self-collision "
    "checks exclude external scene obstacles, and planar navigation grids "
    "approximate only the stated footprint. For diagnostic mappings inspect "
    "the explicit success field; a nonempty mapping can contain success=False."
)


def render_tool_spec_docs(specs: Iterable[ToolSpec]) -> str:
    """Render public API documentation from canonical static ToolSpecs."""
    return PUBLIC_API_EVIDENCE_GUIDANCE + "\n\n" + "\n\n".join(
        f"{spec.public_name}{spec.python_signature}\n"
        f"  Doc:\n    {spec.summary}"
        for spec in specs
    )


def render_bound_tool_docs(tools: BoundToolPool) -> str:
    """Render the canonical prompt documentation for one bound tool pool.

    Agent-family adapters must describe the project contract rather than
    deriving independent documentation from framework wrappers. The bound
    callables are checked here so a transport cannot silently rename or omit a
    selected tool while still presenting the canonical spec.
    """

    functions = tools.functions()
    expected_names = tuple(spec.public_name for spec in tools.specs)
    actual_names = tuple(functions)
    if actual_names != expected_names:
        raise ValueError(
            "Bound tool callable/spec order mismatch: "
            f"specs={expected_names!r}, functions={actual_names!r}"
        )
    return render_tool_spec_docs(tools.specs)


class PythonFunctionAdapter:
    def __init__(self, tools: BoundToolPool) -> None:
        self._tools = tools

    def functions(self) -> Mapping[str, Any]:
        return self._tools.functions()

    def call(self, public_name: str, /, *args: Any, **kwargs: Any) -> Any:
        try:
            function = self._tools.functions()[public_name]
        except KeyError as error:
            raise PermissionError(f"Tool is not exposed: {public_name}") from error
        return function(*args, **kwargs)


__all__ = ["PUBLIC_API_EVIDENCE_GUIDANCE", "PythonFunctionAdapter", "render_bound_tool_docs", "render_tool_spec_docs"]

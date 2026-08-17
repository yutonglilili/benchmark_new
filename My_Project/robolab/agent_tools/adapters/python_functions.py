"""Framework-neutral Python-callable adapter for a bound tool pool."""

from __future__ import annotations

from typing import Any, Mapping

from ..registry import BoundToolPool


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


__all__ = ["PythonFunctionAdapter"]

"""Fail-closed tool registry and episode-bound dispatcher."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import update_wrapper
from hashlib import sha256
import inspect
import json
import logging
from types import MappingProxyType
from typing import Any

from .context import ToolContext
from .contracts import ToolDefinition, ToolSpec


logger = logging.getLogger("robolab.tools")


class UnknownToolError(KeyError):
    pass


class ToolNotBoundError(PermissionError):
    pass


class ToolContextExpiredError(RuntimeError):
    pass


class ToolRegistry:
    """Immutable catalogue of all tool contracts supported by the benchmark."""

    def __init__(self, definitions: Iterable[ToolDefinition]) -> None:
        by_id: dict[str, ToolDefinition] = {}
        by_name: dict[str, ToolDefinition] = {}
        for item in definitions:
            if item.spec.tool_id in by_id:
                raise ValueError(f"Duplicate tool ID: {item.spec.tool_id}")
            if item.spec.public_name in by_name:
                raise ValueError(f"Duplicate public tool name: {item.spec.public_name}")
            by_id[item.spec.tool_id] = item
            by_name[item.spec.public_name] = item
        self._by_id = MappingProxyType(by_id)
        self._by_name = MappingProxyType(by_name)

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(self._by_id)

    def definition(self, tool_id: str) -> ToolDefinition:
        try:
            return self._by_id[tool_id]
        except KeyError as error:
            raise UnknownToolError(tool_id) from error

    def manifest(self, tool_ids: Iterable[str] | None = None) -> list[dict[str, object]]:
        selected = sorted(self._by_id if tool_ids is None else tuple(tool_ids))
        return [self.definition(tool_id).spec.manifest() for tool_id in selected]

    def schema_hash(self, tool_ids: Iterable[str] | None = None) -> str:
        payload = json.dumps(
            self.manifest(tool_ids), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return sha256(payload).hexdigest()

    def bind(self, tool_ids: Iterable[str], context: ToolContext) -> "BoundToolPool":
        selected = tuple(tool_ids)
        if not selected:
            raise ValueError("A bound tool pool cannot be empty")
        if len(set(selected)) != len(selected):
            raise ValueError(f"Tool selection contains duplicates: {selected}")
        for tool_id in selected:
            self.definition(tool_id)
        return BoundToolPool(self, selected, context)


class _BoundCallable:
    def __init__(self, pool: "BoundToolPool", definition: ToolDefinition) -> None:
        self._pool = pool
        self._definition = definition
        update_wrapper(self, definition.implementation)
        self.__name__ = definition.spec.public_name
        self.__qualname__ = definition.spec.public_name
        self.__signature__ = definition.signature

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        bound = self.__signature__.bind(*args, **kwargs)
        bound.apply_defaults()
        return self._pool.invoke(self._definition.spec.tool_id, bound.arguments)


class BoundToolPool:
    """The exact allowlisted tools and context for one evaluation episode."""

    def __init__(
        self,
        registry: ToolRegistry,
        tool_ids: tuple[str, ...],
        context: ToolContext,
    ) -> None:
        self._registry = registry
        self._tool_ids = tool_ids
        self._allowed = frozenset(tool_ids)
        self._context = context
        self._callables = MappingProxyType(
            {
                registry.definition(tool_id).spec.public_name: _BoundCallable(
                    self, registry.definition(tool_id)
                )
                for tool_id in tool_ids
            }
        )

    @property
    def tool_ids(self) -> tuple[str, ...]:
        return self._tool_ids

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        return tuple(self._registry.definition(item).spec for item in self._tool_ids)

    def functions(self) -> Mapping[str, Any]:
        return self._callables

    def invoke(self, tool_id: str, arguments: Mapping[str, Any]) -> Any:
        if tool_id not in self._allowed:
            raise ToolNotBoundError(f"Tool is not bound for this task: {tool_id}")
        if not self._context.episode.active:
            raise ToolContextExpiredError("Tool context belongs to a closed episode")
        definition = self._registry.definition(tool_id)
        if (
            self._context.episode.terminated
            and definition.spec.side_effect == "robot_motion"
        ):
            raise ToolContextExpiredError("Robot motion is disabled after termination")
        try:
            bound = definition.signature.bind(**dict(arguments))
        except TypeError as error:
            raise TypeError(f"Invalid arguments for {tool_id}: {error}") from error
        bound.apply_defaults()
        try:
            result = definition.implementation(self._context, *bound.args, **bound.kwargs)
        except Exception:
            logger.exception("Tool failed: %s", tool_id)
            raise
        if result is False and definition.spec.side_effect == "robot_motion":
            logger.warning("Tool returned failure: %s", tool_id)
        return result

    def begin_episode(self) -> None:
        self._context.episode.reset()

    def mark_terminated(self) -> None:
        self._context.episode.mark_terminated()

    def close(self) -> None:
        self._context.revoke()


def create_default_registry() -> ToolRegistry:
    """Load lightweight project tool modules and construct the full catalogue."""

    from .tools import DEFINITIONS

    return ToolRegistry(DEFINITIONS)

"""Agent-family support bounds and fail-closed task selection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .registry import ToolRegistry


@dataclass(frozen=True)
class AgentToolProfile:
    profile_id: str
    supported_tool_ids: frozenset[str]
    transport: Literal["python_callable", "function_calling", "mcp"]
    preserve_public_contract: bool = True

    def __post_init__(self) -> None:
        if not self.preserve_public_contract:
            raise ValueError("Agent profiles must preserve the public tool contract")
        if not self.supported_tool_ids:
            raise ValueError("Agent profiles must support at least one tool")


def resolve_tool_selection(
    requested: tuple[str, ...] | None,
    profile: AgentToolProfile,
    registry: ToolRegistry,
) -> tuple[str, ...]:
    """Validate task tools against registry and profile without intersecting."""

    selected = validate_tool_selection(requested, registry)
    validate_profile_support(selected, profile)
    return selected


def validate_profile_support(
    selected: tuple[str, ...], profile: AgentToolProfile
) -> None:
    """Fail when one adapter cannot preserve the complete task tool set."""

    unsupported = sorted(set(selected) - profile.supported_tool_ids)
    if unsupported:
        raise ValueError(
            f"Agent profile {profile.profile_id!r} does not support required tools: "
            f"{unsupported}"
        )


def validate_tool_selection(
    requested: tuple[str, ...] | None,
    registry: ToolRegistry,
) -> tuple[str, ...]:
    """Validate a task-owned selection without consulting any agent profile."""

    if requested is None:
        raise ValueError("Task must explicitly declare agent_tools")
    if isinstance(requested, str):
        raise TypeError("task agent_tools must be a sequence, not one string")
    selected = tuple(requested)
    if not selected:
        raise ValueError("task agent_tools cannot be empty")
    if len(set(selected)) != len(selected):
        raise ValueError(f"task agent_tools contains duplicates: {selected}")
    unknown = sorted(set(selected) - registry.ids)
    if unknown:
        raise ValueError(f"Task requests unknown tools: {unknown}")
    return selected

"""Static contracts for agent-visible benchmark tools.

This module deliberately depends only on the Python standard library.  Tool
catalogue validation must be possible before Isaac Lab, model services, or an
agent framework are imported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from inspect import Parameter, Signature, signature
from types import MappingProxyType
from typing import Any, Callable, Literal, Mapping


SideEffect = Literal["read", "artifact", "robot_motion"]


def public_signature(implementation: Callable[..., Any]) -> Signature:
    """Return an implementation signature with its hidden context removed."""

    parameters = tuple(signature(implementation).parameters.values())
    if not parameters or parameters[0].name != "ctx":
        raise TypeError(
            f"Tool implementation {implementation.__qualname__} must start with ctx"
        )
    return signature(implementation).replace(parameters=parameters[1:])


@dataclass(frozen=True)
class ToolSpec:
    """Immutable, agent-independent public contract for one tool version."""

    tool_id: str
    public_name: str
    python_signature: str
    summary: str
    input_schema: Mapping[str, object] = field(default_factory=dict)
    output_schema: Mapping[str, object] | None = None
    side_effect: SideEffect = "read"
    conformance_ref: str = ""
    extension: bool = False
    required_services: tuple[str, ...] = ()
    required_capabilities: tuple[str, ...] = ()
    timeout_s: float | None = None

    def __post_init__(self) -> None:
        namespace, separator, version = self.tool_id.partition("@")
        if not separator or not namespace or not version.isdigit():
            raise ValueError(
                f"tool_id must be a versioned canonical ID, got {self.tool_id!r}"
            )
        if not self.public_name.isidentifier():
            raise ValueError(f"Invalid public tool name: {self.public_name!r}")
        if not self.conformance_ref:
            raise ValueError(f"{self.tool_id} has no conformance reference")
        object.__setattr__(self, "input_schema", MappingProxyType(dict(self.input_schema)))
        if self.output_schema is not None:
            object.__setattr__(
                self, "output_schema", MappingProxyType(dict(self.output_schema))
            )

    def manifest(self) -> dict[str, object]:
        """Return a deterministic, serialization-ready contract record."""

        return {
            "tool_id": self.tool_id,
            "public_name": self.public_name,
            "python_signature": self.python_signature,
            "summary": self.summary,
            "input_schema": dict(self.input_schema),
            "output_schema": (
                None if self.output_schema is None else dict(self.output_schema)
            ),
            "side_effect": self.side_effect,
            "conformance_ref": self.conformance_ref,
            "extension": self.extension,
            "required_services": list(self.required_services),
            "required_capabilities": list(self.required_capabilities),
            "timeout_s": self.timeout_s,
        }


@dataclass(frozen=True)
class ToolDefinition:
    """A static public contract paired with a project-owned implementation."""

    spec: ToolSpec
    implementation: Callable[..., Any]

    def __post_init__(self) -> None:
        actual = public_signature(self.implementation)
        if str(actual) != self.spec.python_signature:
            raise ValueError(
                f"{self.spec.tool_id} signature drift: contract "
                f"{self.spec.python_signature}, implementation {actual}"
            )

    @property
    def signature(self) -> Signature:
        return public_signature(self.implementation)


def definition(
    tool_id: str,
    implementation: Callable[..., Any],
    *,
    summary: str,
    side_effect: SideEffect = "read",
    conformance_ref: str,
    extension: bool = False,
    required_services: tuple[str, ...] = (),
    required_capabilities: tuple[str, ...] = (),
    timeout_s: float | None = None,
) -> ToolDefinition:
    """Build a definition while deriving non-semantic schema from its signature."""

    tool_signature = public_signature(implementation)
    properties: dict[str, object] = {}
    required: list[str] = []
    for parameter in tool_signature.parameters.values():
        properties[parameter.name] = {
            "annotation": (
                "Any"
                if parameter.annotation is Parameter.empty
                else str(parameter.annotation)
            ),
            "default": (
                None
                if parameter.default is Parameter.empty
                else repr(parameter.default)
            ),
        }
        if parameter.default is Parameter.empty:
            required.append(parameter.name)
    input_schema = {"properties": properties, "required": required}
    output_schema = {
        "annotation": (
            "Any"
            if tool_signature.return_annotation is Signature.empty
            else str(tool_signature.return_annotation)
        )
    }
    return ToolDefinition(
        spec=ToolSpec(
            tool_id=tool_id,
            public_name=implementation.__name__,
            python_signature=str(tool_signature),
            summary=summary,
            input_schema=input_schema,
            output_schema=output_schema,
            side_effect=side_effect,
            conformance_ref=conformance_ref,
            extension=extension,
            required_services=required_services,
            required_capabilities=required_capabilities,
            timeout_s=timeout_s,
        ),
        implementation=implementation,
    )

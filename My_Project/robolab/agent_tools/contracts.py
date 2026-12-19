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
from copy import deepcopy
import json
from pathlib import Path


PUBLIC_CONTRACT_PATH = Path(__file__).resolve().parents[2] / "configs/agent_tools/contracts/lift2_tool_contract.json"


def resolve_coordinates(value, definitions):
    """Resolve one selected metadata object and its explicit definition chain.

    Schema and business fields are copied without inspecting their contents.
    Only load_public_contract chooses which tool objects are metadata.
    """
    def visit(item, chain=()):
        if not isinstance(item, dict):
            return deepcopy(item)
        result = deepcopy(item)
        if "coordinate_ref" in item:
            name = item["coordinate_ref"]
            if not isinstance(name, str) or name not in definitions:
                raise ValueError("unknown coordinate reference: " + str(name))
            if name in chain:
                raise ValueError("cyclic coordinate reference: " + " -> ".join((*chain, name)))
            definition = visit(definitions[name], (*chain, name))
            if "coordinate_definition" in item and item["coordinate_definition"] != definition:
                raise ValueError("coordinate definition conflicts with its reference: " + name)
            result["coordinate_definition"] = definition
        return result
    return visit(value)


def load_public_contract(path=None):
    document = json.loads(Path(path or PUBLIC_CONTRACT_PATH).read_text())
    definitions = document.get("coordinate_definitions", {})
    document["tools"] = {name:resolve_coordinates(metadata, definitions)
                         for name,metadata in document["tools"].items()}
    return document


def coordinate_guidance(document=None, tool_names=None):
    """Render actual interface conventions, without adding callable APIs or policy."""
    document = load_public_contract() if document is None else deepcopy(document)
    selected = document["tools"] if tool_names is None else {name: document["tools"][name] for name in tool_names}
    definitions = {tool["coordinate_ref"]: tool["coordinate_definition"]
                   for tool in selected.values() if "coordinate_ref" in tool}
    rows = ["Coordinate definitions (robot-specific, not task strategy):"]
    rows.extend(name + ": " + json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                for name, value in sorted(definitions.items()))
    for name, tool in selected.items():
        fields = {k: tool[k] for k in ("frame", "quaternion", "units", "reference_point", "coordinate_ref", "offset_translation") if k in tool}
        if fields:
            rows.append(name + ": " + json.dumps(fields, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(rows)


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
class ToolDescription:
    """Describe semantics here. The public signature supplies names and defaults."""

    use: str
    output: str
    steps: str
    inputs: Mapping[str, str] = field(default_factory=dict)
    one_of: tuple[str, ...] = ()

    def render(self, sig: Signature) -> str:
        params = sig.parameters
        mismatch = set(params) ^ set(self.inputs)
        if mismatch:
            raise ValueError(f"Tool description does not match parameters: {sorted(mismatch)}")
        required = [p.name for p in params.values() if p.default is Parameter.empty]
        if self.one_of:
            if required or not set(self.one_of) <= set(params):
                raise ValueError("Expected alternative inputs with optional Python defaults")
            required = list(self.one_of)
        lines = [f"- **Use** {self.use}"]
        for label, names in (("Required", required), ("Optional", [n for n in params if n not in required])):
            header = f"- **{label}**"
            if not names:
                lines.append(header + " None.")
                continue
            lines.append(header + (" Choose one." if label == "Required" and self.one_of else ""))
            for name in names:
                arg = name if name in required else f"{name}={params[name].default!r}"
                lines.append(f"  - `{arg}` {self.inputs[name]}")
        lines.extend((f"- **Output** {self.output}", f"- **Steps** {self.steps}"))
        return "\n".join(lines)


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
    summary: str | ToolDescription,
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
            summary=summary.render(tool_signature) if isinstance(summary, ToolDescription) else summary,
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

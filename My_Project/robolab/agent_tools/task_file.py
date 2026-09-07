"""Isaac-free static extraction of agent-visible task declarations."""

from __future__ import annotations

import ast
from pathlib import Path


def read_literal_agent_tools(task_file: str | Path) -> tuple[str, ...]:
    source = Path(task_file).expanduser().resolve()
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    selections = []
    for class_node in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        for node in class_node.body:
            targets = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            if not any(
                isinstance(target, ast.Name) and target.id == "agent_tools"
                for target in targets
            ):
                continue
            try:
                value = ast.literal_eval(node.value)
            except Exception as error:
                raise ValueError(
                    f"{source} agent_tools must be a literal tuple of canonical IDs"
                ) from error
            if isinstance(value, str):
                raise TypeError(f"{source} agent_tools must be a sequence, not a string")
            selections.append(tuple(value))
    if len(selections) != 1:
        raise ValueError(
            f"{source} must contain exactly one literal task agent_tools declaration"
        )
    return selections[0]


def read_literal_task_instruction(
    task_file: str | Path, instruction_type: str = "default"
) -> str:
    """Read one public instruction without importing the task or Isaac."""
    source = Path(task_file).expanduser().resolve()
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    declarations: list[object] = []
    for class_node in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        for node in class_node.body:
            targets: list[ast.expr] = []
            value_node: ast.expr | None = None
            if isinstance(node, ast.Assign):
                targets = node.targets
                value_node = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value_node = node.value
            if not any(
                isinstance(target, ast.Name) and target.id == "instruction"
                for target in targets
            ):
                continue
            if value_node is None:
                raise ValueError(f"{source} instruction has no literal value")
            try:
                declarations.append(ast.literal_eval(value_node))
            except Exception as error:
                raise ValueError(
                    f"{source} instruction must be a literal string or mapping"
                ) from error
    if len(declarations) != 1:
        raise ValueError(
            f"{source} must contain exactly one literal task instruction declaration"
        )
    declaration = declarations[0]
    if isinstance(declaration, str):
        if instruction_type != "default":
            raise KeyError(f"instruction type is unavailable: {instruction_type}")
        instruction = declaration
    elif isinstance(declaration, dict):
        try:
            instruction = declaration[instruction_type]
        except KeyError as error:
            raise KeyError(f"instruction type is unavailable: {instruction_type}") from error
    else:
        raise TypeError(f"{source} instruction must be a string or mapping")
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError(f"{source} instruction {instruction_type!r} must be non-empty")
    return instruction.strip()


__all__ = ["read_literal_agent_tools", "read_literal_task_instruction"]

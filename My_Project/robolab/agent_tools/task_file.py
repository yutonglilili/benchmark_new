"""Isaac-free static extraction of literal task tool allowlists."""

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


__all__ = ["read_literal_agent_tools"]

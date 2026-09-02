"""Isaac-free consistency checks for CaP-X and ASPIRE Lift2 tool contracts."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from policies.aspire_family.tool_profile import ASPIRE_LIFT2_PROFILE
from policies.capx_family.tool_profile import CAPX_LIFT2_PROFILE
from robolab.agent_tools import (
    create_default_registry,
    read_literal_agent_tools,
    resolve_tool_selection,
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _render_docs(registry, tool_ids: tuple[str, ...]) -> str:
    specs = tuple(registry.definition(tool_id).spec for tool_id in tool_ids)
    return "\n\n".join(
        f"{spec.public_name}{spec.python_signature}\n"
        f"  Doc:\n    {spec.summary}"
        for spec in specs
    )


def _agent_contract(registry, tool_ids: tuple[str, ...], profile) -> dict[str, Any]:
    docs = _render_docs(registry, tool_ids)
    return {
        "profile_id": profile.profile_id,
        "transport": profile.transport,
        "preserve_public_contract": profile.preserve_public_contract,
        "tool_ids": list(tool_ids),
        "tool_specs": registry.manifest(tool_ids),
        "tool_schema_sha256": registry.schema_hash(tool_ids),
        "rendered_tool_docs_sha256": hashlib.sha256(
            docs.encode("utf-8")
        ).hexdigest(),
        "public_functions": [
            {
                "name": registry.definition(tool_id).spec.public_name,
                "python_signature": (
                    registry.definition(tool_id).spec.python_signature
                ),
            }
            for tool_id in tool_ids
        ],
    }


def build_agent_preflight_report(
    *,
    task_file: str | Path,
    service_config: str | Path,
    model: str,
    evaluation_mode: str,
    instance_ids: list[int] | tuple[int, ...] | None,
) -> dict[str, Any]:
    """Resolve both agent profiles against one project registry and compare them."""

    task_path = Path(task_file).expanduser().resolve()
    service_path = Path(service_config).expanduser().resolve()
    for required in (task_path, service_path):
        if not required.is_file():
            raise FileNotFoundError(required)
    if sys.version_info[:2] != (3, 11):
        raise RuntimeError(
            "Formal Lift2 evaluation requires Python 3.11; "
            f"got {sys.version.split()[0]} from {sys.executable}"
        )
    normalized_instances = (
        None if instance_ids is None else [int(item) for item in instance_ids]
    )
    if normalized_instances is not None:
        if not normalized_instances:
            raise ValueError("instance_ids cannot be empty")
        if len(set(normalized_instances)) != len(normalized_instances):
            raise ValueError("instance_ids must not contain duplicates")

    registry = create_default_registry()
    requested = read_literal_agent_tools(task_path)
    capx_ids = resolve_tool_selection(
        requested,
        CAPX_LIFT2_PROFILE,
        registry,
    )
    aspire_ids = resolve_tool_selection(
        requested,
        ASPIRE_LIFT2_PROFILE,
        registry,
    )
    capx_contract = _agent_contract(registry, capx_ids, CAPX_LIFT2_PROFILE)
    aspire_contract = _agent_contract(registry, aspire_ids, ASPIRE_LIFT2_PROFILE)
    comparable_keys = (
        "tool_ids",
        "tool_specs",
        "tool_schema_sha256",
        "rendered_tool_docs_sha256",
        "public_functions",
    )
    mismatches = [
        key
        for key in comparable_keys
        if capx_contract[key] != aspire_contract[key]
    ]
    if mismatches:
        raise ValueError(
            "CaP-X and ASPIRE do not expose the same project Tool API: "
            + ", ".join(mismatches)
        )

    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "passed",
        "task_file": str(task_path),
        "task_file_sha256": _sha256(task_path),
        "service_config": str(service_path),
        "service_config_sha256": _sha256(service_path),
        "evaluation_context": {
            "model": str(model),
            "evaluation_mode": str(evaluation_mode),
            "instance_ids": normalized_instances,
        },
        "python": {
            "executable": str(Path(sys.executable).resolve()),
            "version": sys.version.split()[0],
            "conda_environment": os.environ.get("CONDA_DEFAULT_ENV"),
        },
        "common_contract": {
            "tool_ids": capx_contract["tool_ids"],
            "tool_specs": capx_contract["tool_specs"],
            "tool_schema_sha256": capx_contract["tool_schema_sha256"],
            "rendered_tool_docs_sha256": capx_contract[
                "rendered_tool_docs_sha256"
            ],
            "public_functions": capx_contract["public_functions"],
        },
        "agents": {
            "capx": capx_contract,
            "aspire": aspire_contract,
        },
        "checks": {
            "same_ordered_tool_ids": True,
            "same_tool_specs": True,
            "same_schema_hash": True,
            "same_rendered_docs": True,
            "same_public_function_signatures": True,
        },
    }


def write_agent_preflight_report(
    output_path: str | Path,
    **kwargs: Any,
) -> Path:
    output = Path(output_path).expanduser().resolve()
    report = build_agent_preflight_report(**kwargs)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output)
    return output


__all__ = ["build_agent_preflight_report", "write_agent_preflight_report"]

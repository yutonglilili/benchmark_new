"""Agent-independent validation of one runtime Lift2 tool manifest."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def validate_runtime_tool_manifest(
    *,
    architecture: str,
    preflight_report: str | Path,
    runtime_manifest: str | Path,
) -> dict[str, Any]:
    """Verify the pool actually bound at runtime before an agent can use it."""

    if architecture not in {"capx", "aspire"}:
        raise ValueError(f"unsupported architecture: {architecture}")
    report_path = Path(preflight_report).expanduser().resolve()
    manifest_path = Path(runtime_manifest).expanduser().resolve()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = report["agents"][architecture]
    checks = {
        "tool_ids": manifest.get("tool_ids") == expected["tool_ids"],
        "tool_specs": manifest.get("tool_contracts") == expected["tool_specs"],
        "tool_schema_sha256": (
            manifest.get("tool_schema_sha256")
            == expected["tool_schema_sha256"]
        ),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise ValueError(
            f"{architecture} runtime Tool API differs from preflight: "
            + ", ".join(failed)
        )
    validation = {
        "schema_version": 1,
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "architecture": architecture,
        "status": "passed",
        "preflight_report": str(report_path),
        "runtime_manifest": str(manifest_path),
        "tool_schema_sha256": expected["tool_schema_sha256"],
        "checks": checks,
    }
    validation_path = manifest_path.with_name("tool_contract_validation.json")
    validation_path.write_text(
        json.dumps(validation, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return validation


__all__ = ["validate_runtime_tool_manifest"]

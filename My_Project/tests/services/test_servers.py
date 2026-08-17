from __future__ import annotations

import ast
from pathlib import Path

from robolab.services.servers.common import health_payload


def test_health_contract_records_protocol_and_model_revision():
    assert health_payload("revision") == {
        "status": "ok",
        "protocol_version": "1",
        "model_revision": "revision",
    }


def test_project_servers_have_no_capx_imports():
    root = Path("robolab/services/servers")
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(not alias.name.startswith("capx") for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("capx")

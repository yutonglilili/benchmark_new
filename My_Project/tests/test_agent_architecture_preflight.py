from __future__ import annotations

import json
from pathlib import Path

import pytest

from policies.agent_tool_preflight import (
    build_agent_preflight_report,
    write_agent_preflight_report,
)
from robolab.eval.agent_preflight import validate_runtime_tool_manifest


ROOT = Path(__file__).resolve().parents[1]
TASK_FILE = ROOT / "robolab/tasks/apple_plate.py"
SERVICE_CONFIG = ROOT / "configs/agent_tools/services_remote_models.yaml"


def _report(tmp_path: Path) -> tuple[Path, dict]:
    output = tmp_path / "preflight_report.json"
    write_agent_preflight_report(
        output,
        task_file=TASK_FILE,
        service_config=SERVICE_CONFIG,
        model="gpt-5.4",
        evaluation_mode="fast",
        instance_ids=[7, 42, 105],
    )
    return output, json.loads(output.read_text(encoding="utf-8"))


def test_preflight_proves_both_agents_receive_one_project_contract(tmp_path):
    output, report = _report(tmp_path)

    assert output.is_file()
    assert report["status"] == "passed"
    assert report["evaluation_context"]["instance_ids"] == [7, 42, 105]
    assert report["python"]["version"].startswith("3.11.")
    capx = report["agents"]["capx"]
    aspire = report["agents"]["aspire"]
    for key in (
        "tool_ids",
        "tool_specs",
        "tool_schema_sha256",
        "rendered_tool_docs_sha256",
        "public_functions",
    ):
        assert capx[key] == aspire[key]
    assert capx["tool_ids"] == report["common_contract"]["tool_ids"]
    assert all(report["checks"].values())


def test_preflight_builder_rejects_duplicate_instance_ids():
    with pytest.raises(ValueError, match="must not contain duplicates"):
        build_agent_preflight_report(
            task_file=TASK_FILE,
            service_config=SERVICE_CONFIG,
            model="gpt-5.4",
            evaluation_mode="fast",
            instance_ids=[7, 7],
        )


@pytest.mark.parametrize("architecture", ["capx", "aspire"])
def test_runtime_manifest_is_checked_against_preflight(tmp_path, architecture):
    report_path, report = _report(tmp_path)
    contract = report["agents"][architecture]
    manifest_path = tmp_path / architecture / "agent_tool_manifest.json"
    manifest_path.parent.mkdir()
    manifest_path.write_text(
        json.dumps(
            {
                "tool_ids": contract["tool_ids"],
                "tool_contracts": contract["tool_specs"],
                "tool_schema_sha256": contract["tool_schema_sha256"],
            }
        ),
        encoding="utf-8",
    )

    validation = validate_runtime_tool_manifest(
        architecture=architecture,
        preflight_report=report_path,
        runtime_manifest=manifest_path,
    )

    assert validation["status"] == "passed"
    assert all(validation["checks"].values())
    assert (manifest_path.parent / "tool_contract_validation.json").is_file()


def test_runtime_manifest_validation_fails_closed_on_schema_drift(tmp_path):
    report_path, report = _report(tmp_path)
    contract = report["agents"]["capx"]
    manifest_path = tmp_path / "agent_tool_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "tool_ids": contract["tool_ids"],
                "tool_contracts": contract["tool_specs"],
                "tool_schema_sha256": "drifted",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="tool_schema_sha256"):
        validate_runtime_tool_manifest(
            architecture="capx",
            preflight_report=report_path,
            runtime_manifest=manifest_path,
        )

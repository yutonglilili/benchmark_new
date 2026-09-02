from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

from policies.aspire_family.evaluate import _write_benchmark_results


ROOT = Path(__file__).resolve().parents[1]


def test_aspire_writes_protocol_scoped_structured_results(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    trial = run / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
    trial.mkdir()
    (trial / "code.py").write_text("pass\n", encoding="utf-8")
    (run / "instance_map.json").write_text(
        json.dumps(
            {
                "architecture": "aspire",
                "trials": [{"trial": 1, "instance_id": 42}],
            }
        ),
        encoding="utf-8",
    )
    (run / "agent_tool_manifest.json").write_text(
        json.dumps(
            {
                "tool_schema_sha256": "schema-hash",
                "lift2_tool_implementation_sha256": "implementation-hash",
            }
        ),
        encoding="utf-8",
    )
    (run / "tool_contract_validation.json").write_text(
        '{"status": "passed"}\n', encoding="utf-8"
    )
    (run / "evaluation_profile.json").write_text(
        '{"evaluation_mode": "diagnostic"}\n', encoding="utf-8"
    )
    generated_config = run / "aspire_task_config.yaml"
    generated_config.write_text("trials: 1\n", encoding="utf-8")
    preflight = run / "preflight_report.json"
    preflight.write_text('{"status": "passed"}\n', encoding="utf-8")
    args = Namespace(
        model="gpt-5.4",
        protocol="aspire_fix_loop",
        evaluation_mode="diagnostic",
        instance_ids=[42],
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        service_config=(
            ROOT / "configs/agent_tools/services_remote_models.yaml"
        ),
    )

    result_path = _write_benchmark_results(
        args=args,
        task_name="apple_plate",
        run_output_dir=run,
        generated_config=generated_config,
        preflight_report=preflight,
        elapsed_time_s=3.5,
        run_error=None,
    )
    result = json.loads(result_path.read_text(encoding="utf-8"))

    assert result["schema_version"] == 2
    assert result["architecture"] == "aspire"
    assert result["protocol"] == "aspire_fix_loop"
    assert result["run_status"] == "complete"
    assert result["tool_schema_sha256"] == "schema-hash"
    task = result["architectures"]["aspire"]["protocols"][
        "aspire_fix_loop"
    ]["tasks"]["apple_plate"]
    assert task["success_rate"] == 1.0
    assert task["trials"][0]["instance_id"] == 42
    assert task["trials"][0]["artifact_dir"] == str(trial)
    assert result["artifacts"]["preflight_report"]["path"] == str(
        preflight
    )


def test_aspire_failed_run_marks_missing_trials_without_fabricating_success(tmp_path):
    run = tmp_path / "failed-run"
    run.mkdir()
    generated_config = run / "aspire_task_config.yaml"
    generated_config.write_text("trials: 2\n", encoding="utf-8")
    preflight = run / "preflight_report.json"
    preflight.write_text('{"status": "passed"}\n', encoding="utf-8")
    args = Namespace(
        model="gpt-5.4",
        protocol="aspire_evosearch_development",
        evaluation_mode="diagnostic",
        instance_ids=[7, 42],
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        service_config=(
            ROOT / "configs/agent_tools/services_remote_models.yaml"
        ),
    )

    result_path = _write_benchmark_results(
        args=args,
        task_name="apple_plate",
        run_output_dir=run,
        generated_config=generated_config,
        preflight_report=preflight,
        elapsed_time_s=1.0,
        run_error=RuntimeError("runner stopped"),
    )
    result = json.loads(result_path.read_text(encoding="utf-8"))

    assert result["run_status"] == "failed"
    assert result["error"] == {
        "type": "RuntimeError",
        "message": "runner stopped",
    }
    assert result["success_count"] == 0
    trials = result["tasks"]["apple_plate"]["trials"]
    assert [item["instance_id"] for item in trials] == [7, 42]
    assert all(item["missing_result"] for item in trials)

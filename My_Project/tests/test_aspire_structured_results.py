from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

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


def test_replay_result_records_exact_executed_policy(tmp_path):
    run = tmp_path / "oracle/run"
    run.mkdir(parents=True)
    trial = run / "trial_01_sandboxrc_0_reward_0.000_taskcompleted_0"
    trial.mkdir()
    (trial / "code.py").write_text(
        "# Code block 0\nRESULT = False\n", encoding="utf-8"
    )
    replay_code = tmp_path / "policy.py"
    replay_code.write_text("RESULT = False\n", encoding="utf-8")
    (run / "oracle_code.py").write_bytes(replay_code.read_bytes())
    (run / "instance_map.json").write_text(
        json.dumps({"trials": [{"trial": 1, "instance_id": 1}]}),
        encoding="utf-8",
    )
    generated_config = run / "aspire_task_config.yaml"
    generated_config.write_text("trials: 1\n", encoding="utf-8")
    preflight = run / "preflight_report.json"
    preflight.write_text('{"status": "passed"}\n', encoding="utf-8")
    args = Namespace(
        model="frozen-replay",
        protocol="aspire_fix_loop",
        evaluation_mode="diagnostic",
        instance_ids=[1],
        replay_code=replay_code,
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        service_config=ROOT / "configs/agent_tools/services_remote_models.yaml",
    )

    result_path = _write_benchmark_results(
        args=args,
        task_name="apple_plate",
        run_output_dir=run,
        generated_config=generated_config,
        preflight_report=preflight,
        elapsed_time_s=1.0,
        run_error=None,
    )
    result = json.loads(result_path.read_text(encoding="utf-8"))
    recorded = result["tasks"]["apple_plate"]["trials"][0]
    executed = trial / "executed_code.py"

    assert recorded["code_path"] == str(executed)
    assert executed.read_bytes() == replay_code.read_bytes()
    assert recorded["executed_code_sha256"] == (
        "e35b959d84fa290b0aab5f571fcb997025ff9edc0399383fe3866712439c9cff"
    )


def test_replay_result_rejects_runtime_policy_mismatch(tmp_path):
    run = tmp_path / "oracle/run"
    run.mkdir(parents=True)
    replay_code = tmp_path / "policy.py"
    replay_code.write_text("RESULT = True\n", encoding="utf-8")
    (run / "oracle_code.py").write_text("RESULT = False\n", encoding="utf-8")
    generated_config = run / "aspire_task_config.yaml"
    generated_config.write_text("trials: 1\n", encoding="utf-8")
    preflight = run / "preflight_report.json"
    preflight.write_text('{"status": "passed"}\n', encoding="utf-8")
    args = Namespace(
        model="frozen-replay",
        protocol="aspire_fix_loop",
        evaluation_mode="diagnostic",
        instance_ids=[1],
        replay_code=replay_code,
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        service_config=ROOT / "configs/agent_tools/services_remote_models.yaml",
    )

    with pytest.raises(RuntimeError, match="does not match the requested replay"):
        _write_benchmark_results(
            args=args,
            task_name="apple_plate",
            run_output_dir=run,
            generated_config=generated_config,
            preflight_report=preflight,
            elapsed_time_s=1.0,
            run_error=None,
        )

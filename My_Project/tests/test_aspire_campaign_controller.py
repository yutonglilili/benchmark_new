from __future__ import annotations

from argparse import Namespace
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
from types import SimpleNamespace
import sys

import pytest
import yaml

from robolab.services.contracts import ServiceSpec
from robolab.benchmark.aspire_protocol import (
    ASPIRE_PROTOCOL_CHOICES,
    heldout_protocol,
    validation_protocol,
)
from robolab.benchmark.aspire_workspace import (
    prepare_task_agent_workspace,
    publish_development_evidence,
)


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "run_aspire_campaign", ROOT / "scripts" / "run_aspire_campaign.py"
)
assert SPEC is not None and SPEC.loader is not None
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)

EXECUTABLE_POLICY = "get_env_observation()\nRESULT = True\n"


def _write_native_result(
    run: Path, code: Path, instance_id: int, protocol: str
) -> dict:
    trial = run / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
    trial.mkdir(parents=True)
    (trial / "summary.txt").write_text("success\n", encoding="utf-8")
    (trial / "video_combined.mp4").write_bytes(b"video")
    (trial / "code.py").write_bytes(code.read_bytes())
    (trial / "trace.json").write_text("[]\n", encoding="utf-8")
    keyframes = trial / "keyframes"
    keyframes.mkdir()
    (keyframes / "frame.jpg").write_bytes(b"frame")
    (run / "tool_trace.jsonl").write_text("{}\n", encoding="utf-8")
    (run / "agent_tool_manifest.json").write_text(
        '{"tool_schema_sha256":"tools"}\n', encoding="utf-8"
    )
    (run / "tool_contract_validation.json").write_text(
        '{"status":"passed","tool_schema_sha256":"tools"}\n',
        encoding="utf-8",
    )
    (run / "instance_map.json").write_text(
        json.dumps(
            {
                "configured_instance_ids": [instance_id],
                "trials": [{"trial": 1, "instance_id": instance_id}],
            }
        ),
        encoding="utf-8",
    )
    attempt = next(
        parent for parent in run.parents if parent.name.startswith("attempt_")
    )
    (attempt / "runner.log").write_text("native output\n", encoding="utf-8")
    result = {
        "protocol": protocol,
        "run_status": "complete",
        "requested_instance_ids": [instance_id],
        "artifacts": {
            name: {
                "path": str((run / f"{name}.json").resolve()),
                "sha256": controller.digest(run / f"{name}.json"),
            }
            for name in (
                "agent_tool_manifest",
                "tool_contract_validation",
                "instance_map",
            )
        },
        "tasks": {
            "task": {
                "trials": [
                    {
                        "trial": 1,
                        "instance_id": instance_id,
                        "task_completed": True,
                        "execution_success": True,
                        "reward": 1.0,
                        "sandbox_rc": 0,
                        "artifact_dir": str(trial),
                        "code_path": str(trial / "code.py"),
                    }
                ]
            }
        },
    }
    (run / "benchmark_results.json").write_text(
        json.dumps(result), encoding="utf-8"
    )
    return result["tasks"]["task"]["trials"][0]


def _write_candidate_evaluation(
    candidate: Path,
    code: Path,
    name: str,
    instance_id: int,
    protocol: str,
) -> dict:
    attempt = candidate / "evaluation_attempts" / "attempt_001"
    run = attempt / "oracle" / "run"
    trial = _write_native_result(run, code, instance_id, protocol)
    attempt_manifest = attempt / "attempt-manifest.json"
    input_record = {
        "candidate": name,
        "code_sha256": controller.digest(code),
        "instance_ids": [instance_id],
        "protocol": protocol,
    }
    candidate_result = {
        "candidate": name,
        "code_path": str(code),
        "code_sha256": controller.digest(code),
        "command_returncode": 0,
        "evaluation_output_dir": str(run),
        "trial_count": 1,
        "success_count": 1,
        "success_rate": 1.0,
        "average_reward": 1.0,
        "execution_error_count": 0,
        "trials": [trial],
        "input": input_record,
        "attempt_manifest": str(attempt_manifest.resolve()),
    }
    result_path = candidate / "candidate_result.json"
    result_path.write_text(json.dumps(candidate_result), encoding="utf-8")
    attempt_manifest.write_text(
        json.dumps(
            {
                "status": "complete",
                "input": input_record,
                "result_sha256": controller.digest(result_path),
            }
        ),
        encoding="utf-8",
    )
    return candidate_result


def test_protocol_labels_are_canonical_for_fix_and_evosearch():
    assert validation_protocol(False) == "aspire_validation"
    assert validation_protocol(True) == "aspire_evosearch_validation"
    assert heldout_protocol(False) == "aspire_heldout"
    assert heldout_protocol(True) == "aspire_evosearch_heldout"
    assert len(ASPIRE_PROTOCOL_CHOICES) == len(set(ASPIRE_PROTOCOL_CHOICES))


def test_explicit_responses_provider_overrides_codex_oauth(monkeypatch):
    monkeypatch.setattr(
        controller,
        "inspect_codex_configuration",
        lambda _environment=None: {"auth_source": "auth.json_chatgpt"},
    )
    environment = {
        "ASPIRE_AGENT_PROVIDER": "openai_responses",
        "ASPIRE_OPENAI_API_KEY": "secret",
        "ASPIRE_OPENAI_BASE_URL": "https://api.deepseek.com",
    }

    assert controller._use_codex_cli("fix-development", environment) is False
    assert controller._use_codex_cli("promotion-review", environment) is False


def test_explicit_codex_provider_overrides_responses_credentials():
    environment = {
        "ASPIRE_AGENT_PROVIDER": "codex_cli",
        "ASPIRE_OPENAI_API_KEY": "secret",
        "ASPIRE_OPENAI_BASE_URL": "https://api.deepseek.com",
    }

    assert controller._use_codex_cli("fix-development", environment) is True


def test_resume_contract_ignores_model_probe_usage():
    first = {
        "agent_backend": {
            "provider": "openai_responses",
            "model_probe": {
                "status": "passed",
                "requested_model": "deepseek-v4-flash",
                "resolved_model": "deepseek-flash",
                "usage": {"output_tokens": 15},
            },
        }
    }
    second = {
        "agent_backend": {
            "provider": "openai_responses",
            "model_probe": {
                "status": "passed",
                "requested_model": "deepseek-v4-flash",
                "resolved_model": "deepseek-flash",
                "usage": {"output_tokens": 18},
            },
        }
    }

    assert controller._preflight_resume_contract(first) == controller._preflight_resume_contract(second)


def test_resume_contract_ignores_only_controller_source_digest():
    first = {
        "source_sha256": {
            "campaign_controller": "before",
            "campaign_preparer": "before-preparer",
            "candidate_evaluator": "frozen-evaluator",
        }
    }
    controller_repaired = {
        "source_sha256": {
            "campaign_controller": "after",
            "campaign_preparer": "after-preparer",
            "candidate_evaluator": "frozen-evaluator",
        }
    }
    evaluator_changed = {
        "source_sha256": {
            "campaign_controller": "after",
            "campaign_preparer": "after-preparer",
            "candidate_evaluator": "changed-evaluator",
        }
    }

    assert controller._preflight_resume_contract(first) == controller._preflight_resume_contract(controller_repaired)
    assert controller._preflight_resume_contract(first) != controller._preflight_resume_contract(evaluator_changed)


def test_explicit_repair_projection_allows_only_source_hash_changes():
    first = {
        "protocol": {"model": "deepseek-v4-flash"},
        "task_contracts": [{"task_id": "task", "task_file_sha256": "task"}],
        "source_sha256": {"frozen_replay": "before"},
    }
    repaired = {
        **first,
        "source_sha256": {"frozen_replay": "after"},
        "resume_source_change": {"accepted_at": "later"},
    }
    changed_task = {
        **repaired,
        "task_contracts": [{"task_id": "task", "task_file_sha256": "changed"}],
    }

    assert (
        controller._preflight_without_source_hashes(first)
        == controller._preflight_without_source_hashes(repaired)
    )
    assert (
        controller._preflight_without_source_hashes(first)
        != controller._preflight_without_source_hashes(changed_task)
    )


def test_mark_controller_resumed_preserves_prior_terminal_status():
    state = {
        "status": "blocked",
        "finished_at": "old-finish",
        "tasks": {"task": {"status": "development_running"}},
    }

    controller._mark_controller_resumed(state)

    assert state["status"] == "running"
    assert "finished_at" not in state
    assert state["resumed_at"]
    assert state["resume_history"][-1] == {
        "previous_status": "blocked",
        "previous_finished_at": "old-finish",
        "resumed_at": state["resume_history"][-1]["resumed_at"],
    }


def test_policy_execution_contract_accepts_direct_and_called_main(tmp_path):
    direct = tmp_path / "direct.py"
    direct.write_text("get_env_observation()\n", encoding="utf-8")
    called_main = tmp_path / "called_main.py"
    called_main.write_text(
        "def main():\n"
        "    get_env_observation()\n\n"
        "if __name__ == '__main__':\n"
        "    main()\n",
        encoding="utf-8",
    )

    controller._require_executable_policy(direct, {"get_env_observation"})
    controller._require_executable_policy(called_main, {"get_env_observation"})


def test_policy_execution_contract_accepts_reachable_safe_wrapper(tmp_path):
    policy = tmp_path / "wrapped.py"
    policy.write_text(
        "def safe(fn):\n"
        "    return fn()\n\n"
        "def main():\n"
        "    return safe(get_env_observation)\n\n"
        "main()\n",
        encoding="utf-8",
    )

    controller._require_executable_policy(policy, {"get_env_observation"})


def test_native_gate_accepts_missing_tool_trace_for_sandbox_failure(tmp_path):
    policy = tmp_path / "policy.py"
    policy.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    attempt = tmp_path / "attempts" / "attempt_001"
    run = attempt / "oracle" / "run"
    _write_native_result(run, policy, 1, "aspire_fix_loop")
    (run / "tool_trace.jsonl").unlink()
    result_path = run / "benchmark_results.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    trial = next(
        item
        for task_payload in result["tasks"].values()
        for item in task_payload["trials"]
    )
    trial.update(
        sandbox_rc=1,
        execution_success=False,
        task_completed=False,
        reward=0.0,
    )
    result_path.write_text(json.dumps(result), encoding="utf-8")

    issues, _ = controller._native_run_gate(
        run,
        attempt,
        (1,),
        "aspire_fix_loop",
        controller.digest(policy),
        "sandbox failure",
    )

    assert not any("tool_trace.jsonl" in issue for issue in issues)


def test_native_gate_rejects_invalid_declared_agent_evidence(monkeypatch, tmp_path):
    policy = tmp_path / "policy.py"
    policy.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    attempt = tmp_path / "attempts" / "attempt_001"
    run = attempt / "oracle" / "run"
    _write_native_result(run, policy, 1, "aspire_fix_loop")
    (run / "evaluation_profile.json").write_text(
        json.dumps(
            {
                "evaluation_mode": "fast",
                "record_video": False,
                "debug_artifacts": False,
                "agent_evidence_schema_version": 1,
                "agent_evidence_mode_invariant": True,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        controller,
        "validate_agent_evidence",
        lambda _root: ["unindexed operation manifest"],
    )

    issues, _ = controller._native_run_gate(
        run,
        attempt,
        (1,),
        "aspire_fix_loop",
        controller.digest(policy),
        "marked run",
    )

    assert any("invalid Agent evidence: unindexed operation" in issue for issue in issues)


@pytest.mark.parametrize(
    "source,error",
    [
        (
            "def run_policy(tools):\n"
            "    return tools.get_env_observation()\n\n"
            "if __name__ == '__main__':\n"
            "    pass\n",
            "nonexistent tools object",
        ),
        (
            "def main():\n"
            "    get_env_observation()\n\n"
            "if __name__ == '__main__':\n"
            "    pass\n",
            "no module execution path",
        ),
        (
            "get_env_observation()\n"
            "exit(0)\n",
            "raises SystemExit",
        ),
        (
            "import sys\n"
            "get_env_observation()\n"
            "sys.exit(0)\n",
            "terminates the executor",
        ),
    ],
)
def test_policy_execution_contract_rejects_nonexecuting_policy(
    tmp_path, source, error
):
    policy = tmp_path / "policy.py"
    policy.write_text(source, encoding="utf-8")

    with pytest.raises(RuntimeError, match=error):
        controller._require_executable_policy(policy, {"get_env_observation"})


def test_fix_gate_stops_evosearch_before_candidate_generation(monkeypatch, tmp_path):
    evo_called = False

    monkeypatch.setattr(controller, "run_fix_development", lambda *_args: None)
    monkeypatch.setattr(
        controller,
        "fix_loop_development_gate",
        lambda *_args, **_kwargs: ["missing final fix verification"],
    )

    def fake_evosearch(*_args):
        nonlocal evo_called
        evo_called = True

    monkeypatch.setattr(controller, "run_evosearch_development", fake_evosearch)
    manifest = SimpleNamespace(protocol={"evolutionary_search": True})

    with pytest.raises(RuntimeError, match="Fix development gate"):
        controller._run_development_phases(
            Namespace(), manifest, SimpleNamespace(), tmp_path, tmp_path, {}, {}, {},
            tmp_path / "state.json",
        )

    assert evo_called is False


def test_controller_environment_applies_gpu_timeout_and_retry_manifest(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("CLAUDE_CODE_MAX_OUTPUT_TOKENS", raising=False)
    args = Namespace(service_config=tmp_path / "services.yaml")
    manifest = SimpleNamespace(
        path=tmp_path / "manifest.yaml",
        execution={"gpu_ids": [2], "timeout_seconds": 77, "retries": 3},
        protocol={"max_tokens": 12345},
    )

    environment = controller.env_for(args, manifest, tmp_path)

    assert environment["CUDA_VISIBLE_DEVICES"] == "2"
    assert environment["ASPIRE_TRIAL_TIMEOUT_SECONDS"] == "77"
    assert environment["ASPIRE_MAX_TRIAL_ATTEMPTS"] == "4"
    assert environment["OMNI_KIT_ACCEPT_EULA"] == "YES"
    assert environment["ACCEPT_EULA"] == "Y"
    assert environment["PRIVACY_CONSENT"] == "Y"
    assert "CLAUDE_CODE_MAX_OUTPUT_TOKENS" not in environment


def test_parallel_diagnostic_merge_preserves_all_seed_outcomes(tmp_path):
    policy = tmp_path / "policy.py"
    policy.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    output = tmp_path / "attempt_001" / "run"
    successful = output / "oracle" / "seed_0001"
    _write_native_result(
        successful, policy, 1, "aspire_evosearch_development"
    )
    timed_out = output / "oracle" / "seed_0002"
    timed_out.mkdir(parents=True)
    (timed_out / "terminal_status.json").write_text(
        json.dumps({"status": "policy_timeout", "error": "600s"}),
        encoding="utf-8",
    )
    aggregate = tmp_path / "attempt_001" / "oracle" / "run"

    controller._merge_diagnostic_seed_results(
        output=output,
        native_output=aggregate,
        instance_ids=(1, 2),
        protocol="aspire_evosearch_development",
    )

    payload = json.loads((aggregate / "benchmark_results.json").read_text())
    trials = payload["tasks"]["task"]["trials"]
    assert [trial["instance_id"] for trial in trials] == [1, 2]
    assert trials[1]["terminal_status"] == "policy_timeout"
    assert payload["isolated_schema_v2_replays"] is True


def test_agent_turn_records_usage_and_fails_closed_over_budget(monkeypatch, tmp_path):
    payload = {
        "type": "result",
        "is_error": False,
        "terminal_reason": "completed",
        "total_cost_usd": 0.25,
        "usage": {
            "input_tokens": 100,
            "cache_creation_input_tokens": 20,
            "cache_read_input_tokens": 30,
            "output_tokens": 11,
            "output_tokens_details": {"thinking_tokens": 4},
        },
        "modelUsage": {"test-model": {"outputTokens": 11}},
    }

    def fake_run_openai_workspace_agent(*_args, response_path, **_kwargs):
        response_path.write_text(json.dumps(payload), encoding="utf-8")
        return 0, payload

    monkeypatch.setattr(
        controller,
        "run_openai_workspace_agent",
        fake_run_openai_workspace_agent,
    )
    manifest = SimpleNamespace(
        protocol={"max_tokens": 10, "reasoning_effort": "medium"},
        execution={"timeout_seconds": 30},
    )
    state = {"tasks": {"task": {}}}
    entry = state["tasks"]["task"]
    state_path = tmp_path / "state.json"

    with pytest.raises(RuntimeError, match="exceeding invocation budget 10"):
        controller._agent_turn(
            prompt="test",
            role="actor",
            log=tmp_path / "actor.log",
            workspace=tmp_path,
            model="gpt-5.5",
            manifest=manifest,
            env={"ASPIRE_AGENT_PROVIDER": "openai_responses"},
            entry=entry,
            state=state,
            state_path=state_path,
        )

    invocation_path = (
        tmp_path / "agent-invocations/actor/turn_001/invocation.json"
    )
    invocation = json.loads(invocation_path.read_text(encoding="utf-8"))
    assert invocation["schema_version"] == 3
    assert invocation["status"] == "budget_exceeded"
    assert invocation["budget_status"] == "exceeded"
    assert invocation["agent_result"]["usage"]["output_tokens"] == 11
    assert invocation["response"]["sha256"] == controller.digest(
        invocation_path.with_name("response.json")
    )
    assert controller.agent_invocation_gate(tmp_path, 10)


@pytest.mark.parametrize("mode", ["native", "checkpoint"])
def test_formal_agent_turn_continues_incomplete_response(monkeypatch, tmp_path, mode):
    prompts = []
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence/agent-evidence-catalog.json").write_text("{}")
    payloads = [
        {
            "type": "result",
            "is_error": True,
            "terminal_reason": "incomplete_response",
            "result": "Responses API ended with status incomplete",
            "session_id": "session",
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
        {
            "type": "result",
            "is_error": False,
            "terminal_reason": "completed",
            "result": "completed on continuation",
            "session_id": "session",
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    ]

    def fake_run_openai_workspace_agent(*_args, response_path, **_kwargs):
        prompts.append(_kwargs["prompt"])
        payload = payloads.pop(0)
        response_path.write_text(json.dumps(payload), encoding="utf-8")
        return (1 if payload["is_error"] else 0), payload

    monkeypatch.setattr(
        controller,
        "run_openai_workspace_agent",
        fake_run_openai_workspace_agent,
    )
    manifest = SimpleNamespace(
        protocol={"max_tokens": 32768, "reasoning_effort": "medium"},
        execution={"timeout_seconds": 30},
        experiment={"smoke_run": False},
    )
    state = {"tasks": {"task": {}}}
    entry = state["tasks"]["task"]

    controller._agent_turn(
        prompt="write the artifact",
        role="findings-analysis",
        log=tmp_path / "actor.log",
        workspace=tmp_path,
        model="deepseek-v4-flash",
        manifest=manifest,
        env={"ASPIRE_AGENT_PROVIDER": "openai_responses", "ASPIRE_HARNESS_RECOVERY_MODE": mode},
        entry=entry,
        state=state,
        state_path=tmp_path / "state.json",
    )

    assert payloads == []
    assert "Agent-evidence protocol" in prompts[0]
    assert "Agent-evidence protocol" not in prompts[1]
    assert prompts[1].count("write the artifact") == 0
    assert entry["agent_sessions"]["findings-analysis"]["turns"] == 2
    assert entry["agent_sessions"]["findings-analysis"]["status"] == "complete"
    first = json.loads(
        (tmp_path / "agent-invocations/findings-analysis/turn_001/invocation.json").read_text()
    )
    assert first["status"] == "failed"
    assert first["superseded_by"].endswith("turn_002/invocation.json")


def test_fix_and_findings_roles_share_one_persistent_actor_session(
    monkeypatch, tmp_path
):
    calls = []

    def fake_run_openai_workspace_agent(
        *_args, response_path, role_root, session_id, turn, **_kwargs
    ):
        calls.append((role_root, session_id, turn))
        payload = {
            "type": "result",
            "is_error": False,
            "terminal_reason": "completed",
            "result": "done",
            "session_id": session_id,
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "session_history": [],
        }
        response_path.parent.mkdir(parents=True, exist_ok=True)
        response_path.write_text(json.dumps(payload), encoding="utf-8")
        return 0, payload

    monkeypatch.setattr(
        controller, "run_openai_workspace_agent", fake_run_openai_workspace_agent
    )
    manifest = SimpleNamespace(
        protocol={"max_tokens": 32768, "reasoning_effort": "low"},
        execution={"timeout_seconds": 30},
        experiment={"smoke_run": False},
    )
    state = {"tasks": {"task": {}}}
    entry = state["tasks"]["task"]
    for role in ("fix-development", "findings-analysis"):
        controller._agent_turn(
            prompt="continue actor work",
            role=role,
            log=tmp_path / f"{role}.log",
            workspace=tmp_path,
            model="gpt-5.5",
            manifest=manifest,
            env={"ASPIRE_AGENT_PROVIDER": "openai_responses"},
            entry=entry,
            state=state,
            state_path=tmp_path / "state.json",
        )

    assert calls[0][0] == calls[1][0] == tmp_path / "agent-session-history/fix-actor"
    assert calls[0][1] == calls[1][1]
    assert [call[2] for call in calls] == [1, 2]
    assert (
        entry["agent_sessions"]["fix-development"]
        is entry["agent_sessions"]["findings-analysis"]
    )


def test_agent_turn_snapshots_workspace_outputs(monkeypatch, tmp_path):
    payload = {
        "type": "result",
        "is_error": False,
        "terminal_reason": "completed",
        "result": "done",
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }

    def fake_run_openai_workspace_agent(*_args, response_path, workspace, **_kwargs):
        output = workspace / "outputs" / "nested" / "answer.md"
        output.parent.mkdir(parents=True)
        output.write_text("answer\n", encoding="utf-8")
        response_path.write_text(json.dumps(payload), encoding="utf-8")
        return 0, payload

    monkeypatch.setattr(
        controller,
        "run_openai_workspace_agent",
        fake_run_openai_workspace_agent,
    )
    manifest = SimpleNamespace(
        protocol={"max_tokens": 100, "reasoning_effort": "medium"},
        execution={"timeout_seconds": 30},
        experiment={"smoke_run": True},
    )
    state = {"tasks": {"task": {}}}
    controller._agent_turn(
        prompt="write",
        role="actor",
        log=tmp_path / "actor.log",
        workspace=tmp_path,
        model="deepseek-v4-flash",
        manifest=manifest,
        env={"ASPIRE_AGENT_PROVIDER": "openai_responses"},
        entry=state["tasks"]["task"],
        state=state,
        state_path=tmp_path / "state.json",
    )

    invocation_dir = tmp_path / "agent-invocations" / "actor" / "turn_001"
    assert (invocation_dir / "workspace-outputs/nested/answer.md").read_text() == "answer\n"
    manifest_payload = json.loads(
        (invocation_dir / "workspace-output-manifest.json").read_text()
    )
    assert manifest_payload["files"][0]["path"] == "nested/answer.md"
    invocation = json.loads((invocation_dir / "invocation.json").read_text())
    assert invocation["workspace_output_snapshot"]["file_count"] == 1


def test_agent_usage_summary_is_recomputed_from_invocations(tmp_path):
    invocation = tmp_path / "agent-invocations/actor/turn_001/invocation.json"
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "status": "complete",
                "budget_status": "within_budget",
                "agent_result": {
                    "total_cost_usd": 0.125,
                    "usage": {
                        "input_tokens": 100,
                        "cache_creation_input_tokens": 20,
                        "cache_read_input_tokens": 30,
                        "output_tokens": 40,
                        "output_tokens_details": {"thinking_tokens": 5},
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    summary = controller.summarize_agent_usage(tmp_path, 50)

    assert summary["invocation_count"] == 1
    assert summary["measured_invocation_count"] == 1
    assert summary["input_tokens"] == 100
    assert summary["output_tokens"] == 40
    assert summary["thinking_tokens"] == 5
    assert summary["total_cost_usd"] == 0.125
    assert summary["budget_exceeded_invocations"] == []
    assert controller.agent_invocation_gate(tmp_path, 50) == []


def test_running_agent_invocation_without_response_is_preserved_and_retried(tmp_path):
    invocation = tmp_path / "agent-invocations/actor/turn_001/invocation.json"
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "actor",
                "turn": 1,
                "status": "running",
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "actor": {"started_once": True, "turns": 0, "status": "running"}
        }
    }

    assert controller.recover_finished_agent_invocations(tmp_path, entry, 50) == []

    recovered = json.loads(invocation.read_text(encoding="utf-8"))
    assert recovered["status"] == "controller_interrupted"
    assert recovered["superseded_by"].endswith("turn_002/invocation.json")
    assert entry["agent_sessions"]["actor"]["turns"] == 1
    assert entry["agent_sessions"]["actor"]["status"] == "recoverable_interruption"
    assert controller.agent_invocation_gate(tmp_path, 50) == []


def test_running_agent_invocation_adopts_atomic_complete_response(tmp_path):
    invocation = tmp_path / "agent-invocations/actor/turn_001/invocation.json"
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "actor",
                "turn": 1,
                "status": "running",
            }
        ),
        encoding="utf-8",
    )
    response = invocation.with_name("response.json")
    response.write_text(
        json.dumps(
            {
                "type": "result",
                "is_error": False,
                "usage": {"output_tokens": 40},
                "total_cost_usd": 0.1,
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "actor": {"started_once": True, "turns": 0, "status": "running"}
        }
    }

    assert controller.recover_finished_agent_invocations(tmp_path, entry, 50) == []

    recovered = json.loads(invocation.read_text(encoding="utf-8"))
    assert recovered["status"] == "recovered_from_output"
    assert recovered["agent_result"]["usage"]["output_tokens"] == 40
    assert entry["agent_sessions"]["actor"]["turns"] == 1
    assert controller.agent_invocation_gate(tmp_path, 50) == []

    invocation_bytes = invocation.read_bytes()
    entry["agent_sessions"]["actor"].update({"turns": 0, "status": "running"})
    assert controller.recover_finished_agent_invocations(tmp_path, entry, 50) == []
    assert entry["agent_sessions"]["actor"]["turns"] == 1
    assert invocation.read_bytes() == invocation_bytes


def test_resume_recovers_incomplete_evosearch_generation_for_continuation(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/evosearch-generation/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "evosearch-generation",
                "turn": 1,
                "status": "failed",
                "agent_result": {
                    "is_error": True,
                    "terminal_reason": "incomplete_response",
                    "usage": {"output_tokens": 920},
                },
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "evosearch-generation": {"started_once": True, "turns": 1, "status": "failed"}
        }
    }

    assert controller.recover_finished_agent_invocations(tmp_path, entry, 65536) == []
    recovered = json.loads(invocation.read_text(encoding="utf-8"))
    assert recovered["status"] == "recoverable_interruption"
    assert recovered["agent_result"]["terminal_reason"] == "incomplete_response"
    assert controller.agent_invocation_gate(tmp_path, 65536) == []


def test_resume_continues_formal_fix_after_first_incomplete_response(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/fix-development/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "fix-development",
                "turn": 1,
                "status": "failed",
                "agent_result": {
                    "is_error": True,
                    "terminal_reason": "incomplete_response",
                    "usage": {"output_tokens": 32768},
                },
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "fix-development": {
                "started_once": True,
                "turns": 1,
                "status": "failed",
            }
        }
    }

    assert controller.recover_finished_agent_invocations(
        tmp_path,
        entry,
        20480,
        role_budgets={"fix-development": 32768},
    ) == []
    recovered = json.loads(invocation.read_text())
    assert recovered["status"] == "recoverable_interruption"
    assert recovered["superseded_by"] == "continuation_pending"
    assert entry["agent_sessions"]["fix-development"]["recovery_attempts"] == 1
    assert controller.agent_invocation_gate(
        tmp_path,
        20480,
        role_budgets={"fix-development": 32768},
    ) == []


def test_resume_recovers_provider_account_403_without_live_retry(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/fix-development/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "fix-development",
                "turn": 1,
                "status": "failed",
                "agent_result": {
                    "is_error": True,
                    "terminal_reason": "cli_error",
                    "usage": {"output_tokens": 0},
                },
            }
        ),
        encoding="utf-8",
    )
    invocation.with_name("response.json").write_text(
        json.dumps(
            {
                "result": (
                    "Codex app-server turn ended with status failed: "
                    "unexpected status 403 Forbidden: 余额不足"
                )
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "fix-development": {
                "started_once": True,
                "turns": 1,
                "status": "failed",
            }
        }
    }

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 65536
    ) == []
    recovered = json.loads(invocation.read_text())
    assert recovered["status"] == "recoverable_interruption"
    assert recovered["superseded_by"] == "continuation_pending"
    assert entry["agent_sessions"]["fix-development"]["recovery_attempts"] == 1
    assert controller.agent_invocation_gate(tmp_path, 65536) == []


def test_resume_recovers_provider_503_transport_failure(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/fix-development/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps(
            {
                "schema_version": 3,
                "role": "fix-development",
                "turn": 1,
                "status": "failed",
                "agent_result": {
                    "is_error": True,
                    "terminal_reason": "cli_error",
                    "usage": {"output_tokens": 0},
                },
            }
        ),
        encoding="utf-8",
    )
    invocation.with_name("response.json").write_text(
        json.dumps(
            {
                "result": (
                    "Codex app-server turn ended with status failed: "
                    "unexpected status 503 Service Unavailable"
                )
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "agent_sessions": {
            "fix-development": {
                "started_once": True,
                "turns": 1,
                "status": "failed",
            }
        }
    }

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 65536
    ) == []
    recovered = json.loads(invocation.read_text())
    assert recovered["status"] == "recoverable_interruption"
    assert recovered["superseded_by"] == "continuation_pending"
    assert entry["agent_sessions"]["fix-development"]["recovery_attempts"] == 1
    assert controller.agent_invocation_gate(tmp_path, 65536) == []


def test_evosearch_generation_treats_provider_429_as_recoverable():
    assert controller._is_recoverable_evosearch_generation_result({
        "terminal_reason": "cli_error",
        "result": (
            "Codex app-server turn ended with status failed: exceeded retry "
            "limit, last status: 429 Too Many Requests"
        ),
    })
    assert not controller._is_recoverable_evosearch_generation_result({
        "terminal_reason": "cli_error",
        "result": "invalid request: malformed tool schema",
    })


def test_resume_keeps_transport_429_recoverable_after_two_continuations(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/evosearch-analysis/turn_003/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(json.dumps({
        "schema_version": 3,
        "role": "evosearch-analysis",
        "turn": 3,
        "status": "failed",
        "agent_result": {
            "is_error": True,
            "terminal_reason": "cli_error",
            "usage": {"output_tokens": 0},
        },
    }), encoding="utf-8")
    invocation.with_name("response.json").write_text(json.dumps({
        "result": "exceeded retry limit, last status: 429 Too Many Requests",
    }), encoding="utf-8")
    entry = {"agent_sessions": {"evosearch-analysis": {
        "started_once": True,
        "turns": 3,
        "status": "failed",
        "recovery_attempts": 2,
    }}}

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 16384
    ) == []
    assert json.loads(invocation.read_text())["status"] == "recoverable_interruption"
    assert entry["agent_sessions"]["evosearch-analysis"]["recovery_attempts"] == 3


def test_resume_recovers_missing_relay_thread_record(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/fix-development/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps({
            "schema_version": 3,
            "role": "fix-development",
            "turn": 1,
            "status": "failed",
            "agent_result": {
                "is_error": True,
                "terminal_reason": "cli_error",
                "usage": {"output_tokens": 0},
            },
        }),
        encoding="utf-8",
    )
    invocation.with_name("response.json").write_text(
        json.dumps({
            "result": (
                "Codex app-server thread/resume failed: no rollout found "
                "for thread id expired"
            )
        }),
        encoding="utf-8",
    )
    entry = {"agent_sessions": {"fix-development": {
        "started_once": True,
        "turns": 1,
        "status": "failed",
        "recovery_attempts": 1,
    }}}

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 65536
    ) == []
    recovered = json.loads(invocation.read_text())
    assert recovered["status"] == "recoverable_interruption"
    assert recovered["superseded_by"] == "continuation_pending"
    assert entry["agent_sessions"]["fix-development"]["recovery_attempts"] == 2


def test_resume_recovers_missing_private_codex_home(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/evosearch-generation/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps({
            "schema_version": 3,
            "role": "evosearch-generation",
            "turn": 1,
            "status": "failed",
            "agent_result": {
                "is_error": True,
                "terminal_reason": "cli_error",
                "usage": {"output_tokens": 0},
            },
        }),
        encoding="utf-8",
    )
    invocation.with_name("response.json").write_text(
        json.dumps({
            "result": (
                'Codex app-server exited unexpectedly: CODEX_HOME points to '
                '"/tmp/missing", but that path does not exist'
            )
        }),
        encoding="utf-8",
    )
    entry = {"agent_sessions": {"evosearch-generation": {
        "started_once": True, "turns": 1, "status": "failed",
    }}}

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 65536
    ) == []
    recovered = json.loads(invocation.read_text())
    assert recovered["status"] == "recoverable_interruption"
    assert controller.agent_invocation_gate(tmp_path, 65536) == []


def test_smoke_resume_recovers_generation_budget_stop_until_artifacts_validate(tmp_path):
    invocation = (
        tmp_path / "agent-invocations/evosearch-generation/turn_001/invocation.json"
    )
    invocation.parent.mkdir(parents=True)
    invocation.write_text(
        json.dumps({
            "schema_version": 3,
            "role": "evosearch-generation",
            "turn": 1,
            "status": "failed",
            "agent_result": {
                "is_error": True,
                "terminal_reason": "budget_exceeded",
                "usage": {"output_tokens": 65536},
            },
        }),
        encoding="utf-8",
    )
    entry = {"agent_sessions": {"evosearch-generation": {
        "started_once": True, "turns": 1, "status": "failed",
    }}}

    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 65536, allow_generation_recovery=True
    ) == []
    assert json.loads(invocation.read_text())["status"] == "recoverable_interruption"
    assert controller.agent_invocation_gate(tmp_path, 65536) == []

    log = tmp_path / "evosearch-actor.log"
    controller._accept_agent_generation_artifacts(
        log, "evosearch-generation", 1
    )
    accepted = json.loads(invocation.read_text())
    assert accepted["status"] == "recovered_from_artifacts"
    assert accepted["agent_result"]["terminal_reason"] == "budget_exceeded"


def test_accepted_generation_supersedes_failure_before_controller_restart(tmp_path):
    role_root = tmp_path / "agent-invocations/evosearch-generation"
    failed = role_root / "turn_001/invocation.json"
    accepted = role_root / "turn_002/invocation.json"
    failed.parent.mkdir(parents=True)
    accepted.parent.mkdir(parents=True)
    failed.write_text(json.dumps({
        "schema_version": 3,
        "role": "evosearch-generation",
        "turn": 1,
        "status": "failed",
        "agent_result": {
            "terminal_reason": "api_error",
            "usage": {"output_tokens": 10},
        },
    }), encoding="utf-8")
    accepted.write_text(json.dumps({
        "schema_version": 3,
        "role": "evosearch-generation",
        "turn": 2,
        "status": "recovered_from_artifacts",
        "agent_result": {
            "terminal_reason": "api_error",
            "usage": {"output_tokens": 10},
        },
    }), encoding="utf-8")

    entry = {"agent_sessions": {"evosearch-generation": {
        "started_once": True, "turns": 2, "status": "complete",
    }}}
    assert controller.recover_finished_agent_invocations(
        tmp_path, entry, 50
    ) == []
    controller._accept_agent_generation_artifacts(
        tmp_path / "evosearch-actor.log", "evosearch-generation", 2
    )

    recovered_failure = json.loads(failed.read_text(encoding="utf-8"))
    assert recovered_failure["superseded_by"] == str(accepted)
    assert controller.agent_invocation_gate(tmp_path, 50) == []


def test_evosearch_resume_uses_latest_completed_diagnosis_hash():
    progress = {
        "initial_analysis_sha256": "initial",
        "iterations": {
            "1": {
                "diagnosis_status": "complete",
                "analysis_sha256": "round-one",
            },
            "0": {
                "diagnosis_status": "complete",
                "analysis_sha256": "round-zero",
            },
            "2": {"diagnosis_status": "planned"},
        },
    }

    assert controller._expected_evosearch_analysis_sha256(progress) == "round-one"


def test_preflight_probes_external_services_once_and_records_failure(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("ASPIRE_AGENT_PROVIDER", "openai_responses")
    service_config = tmp_path / "services.yaml"
    service_config.write_text("services: []\n", encoding="utf-8")
    specs = (
        ServiceSpec(
            "managed",
            "managed",
            "http://127.0.0.1:9000",
            command=("service",),
        ),
        ServiceSpec(
            "sam3",
            "external",
            "http://remote:8114",
            protocol_version="1",
            model_revision="expected",
        ),
    )
    probes = []

    def fake_probe(spec, *, timeout_s):
        probes.append((spec.service_id, timeout_s))
        raise ConnectionError("connection refused")

    def fake_check_output(command, **_kwargs):
        assert command[0] == "nvidia-smi"
        return "0, Test GPU, 1024\n"

    monkeypatch.setattr(controller, "load_service_specs", lambda _path: specs)
    monkeypatch.setattr(controller, "probe_service_health", fake_probe)
    monkeypatch.setattr(
        controller,
        "probe_openai_responses",
        lambda **_kwargs: {
            "status": "passed",
            "requested_model": "gpt-5.5",
            "resolved_model": "gpt-5.5",
            "usage": {"output_tokens": 1},
        },
    )
    monkeypatch.setattr(controller.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(
        controller.importlib.util,
        "find_spec",
        lambda _name: SimpleNamespace(origin="/opt/isaacsim/__init__.py"),
    )
    manifest = SimpleNamespace(
        execution={"gpu_ids": [0], "timeout_seconds": 1800},
        protocol={
            "instruction_type": "default",
            "model": "gpt-5.5",
            "reasoning_effort": "medium",
        },
        tasks=(
            SimpleNamespace(
                task_id="apple_plate",
                task_file=ROOT / "robolab/tasks/apple_plate.py",
                scene_usd=None,
                seed_file=None,
            ),
        ),
    )

    report = controller.build_preflight_report(
        Namespace(service_config=service_config), manifest
    )

    assert probes == [("sam3", 2.0)]
    assert report["status"] == "failed"
    assert report["service_contracts"][0]["probe"] == {"status": "deferred"}
    assert report["service_contracts"][1]["probe"]["status"] == "failed"
    assert report["required_service_ids"] == ["contact_graspnet", "molmo", "sam3"]
    assert report["agent_backend"]["provider"] == "openai_responses"
    assert report["agent_backend"]["model_probe"]["status"] == "passed"
    assert (
        report["agent_backend"]["model_probe"]["requested_model"]
        == "gpt-5.5"
    )
    assert report["agent_filesystem_boundary"]["cwd_only"] is True
    assert report["agent_filesystem_boundary"]["shell"] is False
    assert {
        "lift2_api_adapter",
        "cap_trace_logger",
        "cap_runner",
        "agent_tool_registry",
        "service_contracts",
        "service_supervisor",
    } <= set(report["source_sha256"])
    assert any("external service 'sam3' failed health check" in issue
               for issue in report["issues"])
    assert any("missing ToolSpec-required services" in issue
               for issue in report["issues"])


def test_preflight_fails_when_authenticated_openai_model_is_unavailable(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("ASPIRE_AGENT_PROVIDER", "openai_responses")
    service_config = tmp_path / "services.yaml"
    service_config.write_text("services: []\n", encoding="utf-8")

    def fake_check_output(command, **_kwargs):
        assert command[0] == "nvidia-smi"
        return "0, Test GPU, 1024\n"

    monkeypatch.setattr(controller, "load_service_specs", lambda _path: ())
    monkeypatch.setattr(
        controller,
        "probe_openai_responses",
        lambda **_kwargs: {
            "status": "failed",
            "requested_model": "gpt-5.5",
            "error": "selected model is unavailable",
        },
    )
    monkeypatch.setattr(controller.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(
        controller.importlib.util,
        "find_spec",
        lambda _name: SimpleNamespace(origin="/opt/isaacsim/__init__.py"),
    )
    manifest = SimpleNamespace(
        execution={"gpu_ids": [0], "timeout_seconds": 1800},
        protocol={"model": "gpt-5.5", "reasoning_effort": "medium"},
        tasks=(
            SimpleNamespace(
                task_id="apple_plate",
                task_file=ROOT / "robolab/tasks/apple_plate.py",
                scene_usd=None,
                seed_file=None,
            ),
        ),
    )

    report = controller.build_preflight_report(
        Namespace(service_config=service_config, model=None), manifest
    )

    assert report["status"] == "failed"
    assert report["agent_backend"]["model_probe"] == {
        "status": "failed",
        "requested_model": "gpt-5.5",
        "error": "selected model is unavailable",
    }
    assert any(
        "OpenAI Responses model 'gpt-5.5' failed availability probe" in issue
        for issue in report["issues"]
    )


def test_empty_evaluation_seed_directory_is_incomplete(tmp_path):
    task_dir = tmp_path / "task"
    (task_dir / "evaluation" / "seed_13").mkdir(parents=True)
    task = SimpleNamespace(evaluation=(13,))

    assert controller.evaluation_gate(task_dir, task) == [
        "evaluation seed 13 must have exactly one complete attempt, found 0"
    ]


def test_nonempty_but_unstructured_artifact_does_not_complete_evaluation_seed(tmp_path):
    task_dir = tmp_path / "task"
    artifact = task_dir / "evaluation" / "seed_13" / "attempts" / "benchmark_results.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("{}\n", encoding="utf-8")
    task = SimpleNamespace(evaluation=(13,))

    assert controller.evaluation_gate(task_dir, task)


def test_complete_native_evaluation_seed_passes_gate(tmp_path):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen" / "winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text("RESULT = True\n", encoding="utf-8")
    record = task_dir / "validation" / "winner-record.json"
    record.parent.mkdir(parents=True)
    record.write_text('{"winner":"candidate_fix"}\n', encoding="utf-8")
    attempt = task_dir / "evaluation" / "seed_13" / "attempts" / "attempt_001"
    run = attempt / "run" / "oracle" / "run"
    _write_native_result(run, winner, 13, "aspire_heldout")
    (attempt / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "complete",
                "instance_id": 13,
                "policy_sha256": controller.digest(winner),
                "protocol": "aspire_heldout",
            }
        ),
        encoding="utf-8",
    )
    task = SimpleNamespace(evaluation=(13,))

    assert controller.evaluation_gate(task_dir, task) == []


def test_evaluation_resume_recovers_completed_running_attempt(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen" / "winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text("RESULT = True\n", encoding="utf-8")
    attempt = task_dir / "evaluation" / "seed_13" / "attempts" / "attempt_001"
    run = attempt / "run" / "oracle" / "run"
    _write_native_result(run, winner, 13, "aspire_heldout")
    (attempt / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "running",
                "instance_id": 13,
                "policy_sha256": controller.digest(winner),
                "protocol": "aspire_heldout",
            }
        ),
        encoding="utf-8",
    )
    args = Namespace(service_config=tmp_path / "services.yaml")
    manifest = SimpleNamespace(
        protocol={"evolutionary_search": False}, execution={"timeout_seconds": 10}
    )
    task = SimpleNamespace(
        evaluation=(13,), task_file=tmp_path / "task.py", seed_file=None
    )
    monkeypatch.setattr(
        controller, "run_native", lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("recovered attempt must not be replayed")
        )
    )

    controller.run_evaluation(
        args, manifest, task, tmp_path, task_dir, {}, winner
    )

    recovered = json.loads(
        (attempt / "attempt-manifest.json").read_text(encoding="utf-8")
    )
    assert recovered["status"] == "complete"
    assert recovered["outcome"]["task_completed"] is True


def test_evaluation_resume_gates_running_attempt_before_adoption(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen" / "winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    attempt = task_dir / "evaluation" / "seed_13" / "attempts" / "attempt_001"
    run = attempt / "run" / "oracle" / "run"
    trial = _write_native_result(run, winner, 13, "aspire_heldout")
    (run / "tool_trace.jsonl").unlink()
    (attempt / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "running",
                "instance_id": 13,
                "policy_sha256": controller.digest(winner),
                "protocol": "aspire_heldout",
                "retry_index": 0,
            }
        ),
        encoding="utf-8",
    )
    calls = 0

    def fake_run(command, _log, _env, **_kwargs):
        nonlocal calls
        calls += 1
        base = Path(command[command.index("--output-dir") + 1])
        _write_native_result(base.parent / "oracle" / base.name, winner, 13, "aspire_heldout")

    monkeypatch.setattr(controller, "run_native", fake_run)
    controller.run_evaluation(
        Namespace(service_config=tmp_path / "services.yaml"),
        SimpleNamespace(
            protocol={"evolutionary_search": False},
            execution={"retries": 1, "timeout_seconds": 10},
        ),
        SimpleNamespace(
            evaluation=(13,), task_file=tmp_path / "task.py", seed_file=None
        ),
        tmp_path,
        task_dir,
        {},
        winner,
    )

    assert calls == 1
    assert json.loads((attempt / "attempt-manifest.json").read_text())["status"] == "abandoned"
    retry = task_dir / "evaluation/seed_13/attempts/attempt_002"
    assert json.loads((retry / "attempt-manifest.json").read_text())["status"] == "complete"


def test_development_resume_recovers_completed_running_attempt(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    attempt = task_dir / "development/seed_01/attempts/attempt_001"
    _write_native_result(
        attempt / "oracle/run", policy, 1, "aspire_fix_loop"
    )
    (attempt / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "running",
                "purpose": "p0-initial",
                "instance_id": 1,
                "policy_sha256": controller.digest(policy),
                "protocol": "aspire_fix_loop",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        controller, "run_native", lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("recovered development attempt must not replay")
        )
    )
    result = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(execution={"retries": 0, "timeout_seconds": 10}),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir,
        env={},
        policy=policy,
        instance_id=1,
        purpose="p0-initial",
    )

    record = json.loads(
        (attempt / "attempt-manifest.json").read_text(encoding="utf-8")
    )
    assert result[0] == attempt
    assert record["status"] == "complete"
    assert record["outcome"]["task_completed"] is True


def test_development_resume_adopts_complete_result_after_outer_timeout(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    attempt = task_dir / "development/seed_01/attempts/attempt_001"
    _write_native_result(attempt / "oracle/run", policy, 1, "aspire_fix_loop")
    (attempt / "attempt-manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "status": "infrastructure_failed",
            "purpose": "p0-initial",
            "instance_id": 1,
            "policy_sha256": controller.digest(policy),
            "protocol": "aspire_fix_loop",
            "retry_index": 0,
        }),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        controller, "run_simulation_native",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("complete native output must be adopted")
        ),
    )

    recovered, outcome = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={"retries": 0, "timeout_seconds": 1800,
                       "seed_timeout_seconds": 600}
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir, env={}, policy=policy, instance_id=1,
        purpose="p0-initial",
    )

    record = json.loads((attempt / "attempt-manifest.json").read_text())
    assert recovered == attempt
    assert outcome["task_completed"] is True
    assert record["status"] == "complete"


@pytest.mark.parametrize("purpose,expected", [("p0-initial", "600"), ("stage0-exploration", "180")])
def test_development_replay_separates_seed_deadline_from_outer_liveness_guard(
    monkeypatch, tmp_path, purpose, expected
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    observed = {}

    def fake_run(command, log, _env, *, timeout_seconds):
        observed["outer_timeout"] = timeout_seconds
        observed["command"] = command
        _write_native_result(log.parent / "oracle/run", policy, 1, "aspire_fix_loop")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={"retries": 0, "timeout_seconds": 1800,
                       "seed_timeout_seconds": 600}
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir, env={}, policy=policy, instance_id=1,
        purpose=purpose,
    )

    command = observed["command"]
    assert observed["outer_timeout"] == 1800
    assert command[command.index("--seed-timeout-seconds") + 1] == expected


def test_development_replay_records_policy_timeout_as_failed_trial(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")

    def fake_run(_command, log, _env, **_kwargs):
        terminal = log.parent / "oracle/run/terminal_status.json"
        terminal.parent.mkdir(parents=True)
        terminal.write_text(
            '{"status":"policy_timeout","error":"timed out after 600s"}\n',
            encoding="utf-8",
        )
        raise RuntimeError("native command failed (124)")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    attempt, outcome = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={"retries": 0, "timeout_seconds": 1800,
                       "seed_timeout_seconds": 600}
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir, env={}, policy=policy, instance_id=1,
        purpose="p0-initial",
    )

    record = json.loads((attempt / "attempt-manifest.json").read_text())
    assert record["status"] == "complete"
    assert outcome["terminal_status"] == "policy_timeout"
    assert outcome["task_completed"] is False
    assert outcome["reward"] == 0.0


def test_development_replay_materializes_queue_timeout_as_failed_trial(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")

    def fake_run(_command, log, _env, **_kwargs):
        controller.write_json(
            log.parent / "run/worker_result.json",
            {
                "schema_version": 1,
                "status": "timed_out",
                "error": "policy execution soft timeout after 300s",
            },
        )
        raise RuntimeError("queued simulation ended as timed_out")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    attempt, outcome = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={
                "retries": 0,
                "timeout_seconds": 1800,
                "seed_timeout_seconds": 300,
            }
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir,
        env={},
        policy=policy,
        instance_id=1,
        purpose="p0-initial",
    )

    record = json.loads((attempt / "attempt-manifest.json").read_text())
    terminal = json.loads((attempt / "terminal_status.json").read_text())
    assert record["status"] == "complete"
    assert outcome["terminal_status"] == "policy_timeout"
    assert outcome["task_completed"] is False
    assert terminal["status"] == "policy_timeout"


def test_development_resume_materializes_existing_queue_timeout(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    attempt = task_dir / "development/seed_01/attempts/attempt_001"
    controller.write_json(
        attempt / "attempt-manifest.json",
        {
            "schema_version": 1,
            "status": "infrastructure_failed",
            "purpose": "p0-initial",
            "instance_id": 1,
            "policy_sha256": controller.digest(policy),
            "protocol": "aspire_fix_loop",
            "retry_index": 0,
        },
    )
    controller.write_json(
        attempt / "run/worker_result.json",
        {
            "schema_version": 1,
            "status": "timed_out",
            "error": "policy execution soft timeout after 300s",
        },
    )
    monkeypatch.setattr(
        controller,
        "run_simulation_native",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("existing policy timeout must not replay")
        ),
    )

    recovered, outcome = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={
                "retries": 0,
                "timeout_seconds": 1800,
                "seed_timeout_seconds": 300,
            }
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir,
        env={},
        policy=policy,
        instance_id=1,
        purpose="p0-initial",
    )

    record = json.loads((attempt / "attempt-manifest.json").read_text())
    assert recovered == attempt
    assert record["status"] == "complete"
    assert outcome["terminal_status"] == "policy_timeout"


def test_development_resume_does_not_charge_fixed_predicate_reset_bug(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    broken = task_dir / "development/seed_01/attempts/attempt_001"
    controller.write_json(
        broken / "attempt-manifest.json",
        {
            "schema_version": 1,
            "status": "infrastructure_failed",
            "error": "queued simulation ended as failed: NameError",
            "purpose": "p0-initial",
            "instance_id": 1,
            "policy_sha256": controller.digest(policy),
            "protocol": "aspire_fix_loop",
            "retry_index": 0,
        },
    )
    (broken / "runner.log").write_text(
        "reset_predicate_state(env_ids)\n"
        "  File '/workspace/robolab/tasks/single_skill_tasks/common.py', "
        "line 421, in reset\n"
        "NameError: name 'state' is not defined\n",
        encoding="utf-8",
    )
    calls = 0

    def fake_run(_command, log, _env, **_kwargs):
        nonlocal calls
        calls += 1
        _write_native_result(
            log.parent / "oracle/run", policy, 1, "aspire_fix_loop"
        )

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    recovered, outcome = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={
                "retries": 0,
                "timeout_seconds": 1800,
                "seed_timeout_seconds": 300,
            }
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir,
        env={},
        policy=policy,
        instance_id=1,
        purpose="p0-initial",
    )

    assert calls == 1
    assert recovered.name == "attempt_002"
    assert outcome["task_completed"] is True
    assert json.loads((broken / "attempt-manifest.json").read_text())["status"] == "interrupted"


def test_development_resume_does_not_reset_retry_budget_after_failed_attempt(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    policy = task_dir / "development" / "initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    attempt = task_dir / "development/seed_01/attempts/attempt_001"
    attempt.mkdir(parents=True)
    (attempt / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "infrastructure_failed",
                "purpose": "p0-initial",
                "instance_id": 1,
                "policy_sha256": controller.digest(policy),
                "protocol": "aspire_fix_loop",
                "retry_index": 0,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        controller,
        "run_native",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("retry=0 must not launch a second replay")
        ),
    )

    with pytest.raises(RuntimeError, match="retry budget exhausted"):
        controller.run_development_replay(
            args=Namespace(service_config=tmp_path / "services.yaml"),
            manifest=SimpleNamespace(execution={"retries": 0, "timeout_seconds": 10}),
            task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
            td=task_dir,
            env={},
            policy=policy,
            instance_id=1,
            purpose="p0-initial",
        )


def test_attempt_outcome_rejects_failed_structured_run(tmp_path):
    attempt = tmp_path / "attempt_001"
    result = attempt / "oracle/run/benchmark_results.json"
    result.parent.mkdir(parents=True)
    result.write_text(
        json.dumps(
            {
                "run_status": "failed",
                "error": {
                    "type": "TimeoutError",
                    "message": "service health check timed out",
                },
                "tasks": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="native replay did not complete: TimeoutError: service health check timed out",
    ):
        controller._read_attempt_outcome(attempt, 1)


def test_attempt_outcome_rejects_missing_trial_result(tmp_path):
    attempt = tmp_path / "attempt_001"
    result = attempt / "oracle/run/benchmark_results.json"
    result.parent.mkdir(parents=True)
    result.write_text(
        json.dumps(
            {
                "run_status": "complete",
                "tasks": {
                    "task": {
                        "trials": [
                            {
                                "instance_id": 1,
                                "missing_result": True,
                                "task_completed": False,
                                "execution_success": False,
                            }
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="missing result for development instance 1"):
        controller._read_attempt_outcome(attempt, 1)


def test_development_resume_abandons_partial_attempt_and_appends(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    first = task_dir / "development/seed_01/attempts/attempt_001"
    first.mkdir(parents=True)
    (first / "attempt-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "status": "running",
                "purpose": "p0-initial",
                "instance_id": 1,
                "policy_sha256": controller.digest(policy),
                "protocol": "aspire_fix_loop",
            }
        ),
        encoding="utf-8",
    )

    def fake_run(command, _log, _env, **_kwargs):
        base = Path(command[command.index("--output-dir") + 1])
        _write_native_result(base.parent / "oracle" / base.name, policy, 1,
                             "aspire_fix_loop")

    monkeypatch.setattr(controller, "run_native", fake_run)
    result = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(execution={"retries": 1, "timeout_seconds": 10}),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir,
        env={},
        policy=policy,
        instance_id=1,
        purpose="p0-initial",
    )

    assert json.loads(
        (first / "attempt-manifest.json").read_text(encoding="utf-8")
    )["status"] == "abandoned"
    assert result[0].name == "attempt_002"
    assert json.loads(
        (result[0] / "attempt-manifest.json").read_text(encoding="utf-8")
    )["status"] == "complete"


def test_development_resume_refunds_worker_shutdown_attempt(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    policy = task_dir / "development/initial_code.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("RESULT = True\n", encoding="utf-8")
    first = task_dir / "development/seed_01/attempts/attempt_001"
    (first / "run").mkdir(parents=True)
    (first / "attempt-manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "status": "running",
            "purpose": "p0-initial",
            "instance_id": 1,
            "policy_sha256": controller.digest(policy),
            "protocol": "aspire_fix_loop",
            "retry_index": 0,
        }), encoding="utf-8",
    )
    (first / "run/worker_result.json").write_text(
        json.dumps({
            "status": "interrupted",
            "error": "worker shutdown interrupted simulation",
        }), encoding="utf-8",
    )

    def fake_run(command, _log, _env, **_kwargs):
        base = Path(command[command.index("--output-dir") + 1])
        _write_native_result(base.parent / "oracle" / base.name, policy, 1,
                             "aspire_fix_loop")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    result = controller.run_development_replay(
        args=Namespace(service_config=tmp_path / "services.yaml"),
        manifest=SimpleNamespace(
            execution={"retries": 0, "timeout_seconds": 10,
                       "seed_timeout_seconds": 600}
        ),
        task=SimpleNamespace(task_file=tmp_path / "task.py", seed_file=None),
        td=task_dir, env={}, policy=policy, instance_id=1,
        purpose="p0-initial",
    )

    first_record = json.loads((first / "attempt-manifest.json").read_text())
    retry_record = json.loads((result[0] / "attempt-manifest.json").read_text())
    assert first_record["status"] == "interrupted"
    assert first_record["recovery"] == "resumed without consuming replay retry budget"
    assert retry_record["status"] == "complete"
    assert retry_record["retry_index"] == 0


@pytest.mark.parametrize(
    "message",
    [
        "worker shutdown interrupted simulation",
        "resident Isaac executor closed stdout before its result",
        "resident Isaac executor exited with status -15",
    ],
)
def test_resident_executor_lifecycle_failures_are_retryable(message):
    assert controller._retryable_lifecycle_error(message)


def test_native_gate_rejects_failed_tool_contract_and_missing_keyframes(tmp_path):
    code = tmp_path / "code.py"
    code.write_text("RESULT = True\n", encoding="utf-8")
    attempt = tmp_path / "attempt_001"
    run = attempt / "oracle" / "run"
    trial = _write_native_result(run, code, 7, "aspire_validation")
    (run / "tool_contract_validation.json").write_text(
        '{"status":"failed","tool_schema_sha256":"tools"}\n',
        encoding="utf-8",
    )
    for path in (Path(trial["artifact_dir"]) / "keyframes").iterdir():
        path.unlink()

    issues, _ = controller._native_run_gate(
        run, attempt, (7,), "aspire_validation", controller.digest(code),
        "candidate_A",
    )

    assert any("Tool contract validation did not pass" in issue for issue in issues)
    assert any("missing keyframe evidence" in issue for issue in issues)
    assert any("tool_contract_validation artifact hash mismatch" in issue for issue in issues)


def test_run_evaluation_accepts_already_frozen_winner(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen" / "winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text("pass\n", encoding="utf-8")
    task = SimpleNamespace(evaluation=(), task_file=tmp_path / "task.py", seed_file=None)
    manifest = SimpleNamespace(protocol={"evolutionary_search": False})
    args = Namespace(service_config=tmp_path / "services.yaml")

    def fail_copy(*_args, **_kwargs):
        raise AssertionError("same-file winner must not be copied")

    monkeypatch.setattr(controller.shutil, "copy2", fail_copy)
    controller.run_evaluation(args, manifest, task, tmp_path, task_dir, {}, winner)

    assert winner.read_text(encoding="utf-8") == "pass\n"


def test_evaluation_uses_manifest_retry_budget_and_preserves_failed_attempt(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen/winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    task = SimpleNamespace(
        evaluation=(7,), task_file=tmp_path / "task.py", seed_file=None
    )
    manifest = SimpleNamespace(
        protocol={"evolutionary_search": False},
        execution={"retries": 1, "timeout_seconds": 10},
    )
    calls = 0

    def fake_run(command, _log, _env, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("injected infrastructure failure")
        output = Path(command[command.index("--output-dir") + 1])
        _write_native_result(output, winner, 7, "aspire_heldout")

    monkeypatch.setattr(controller, "run_native", fake_run)
    controller.run_evaluation(
        Namespace(service_config=tmp_path / "services.yaml"),
        manifest,
        task,
        tmp_path,
        task_dir,
        {},
        winner,
    )

    attempts = sorted((task_dir / "evaluation/seed_07/attempts").glob("attempt_*"))
    assert calls == 2
    assert [
        json.loads((attempt / "attempt-manifest.json").read_text())["status"]
        for attempt in attempts
    ] == ["infrastructure_failed", "complete"]


def test_evaluation_worker_lifecycle_failure_does_not_consume_retry_budget(
    monkeypatch, tmp_path
):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen/winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    task = SimpleNamespace(
        evaluation=(7,), task_file=tmp_path / "task.py", seed_file=None
    )
    manifest = SimpleNamespace(
        protocol={"evolutionary_search": False},
        execution={"retries": 0, "timeout_seconds": 10},
    )
    calls = 0

    def fake_run(command, _log, _env, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError(
                "queued simulation abc ended as failed: "
                "resident Isaac executor closed stdout before its result"
            )
        output = Path(command[command.index("--output-dir") + 1])
        _write_native_result(output, winner, 7, "aspire_heldout")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    controller.run_evaluation(
        Namespace(service_config=tmp_path / "services.yaml"),
        manifest,
        task,
        tmp_path,
        task_dir,
        {},
        winner,
    )

    attempts = sorted((task_dir / "evaluation/seed_07/attempts").glob("attempt_*"))
    records = [
        json.loads((attempt / "attempt-manifest.json").read_text())
        for attempt in attempts
    ]
    assert calls == 2
    assert [record["status"] for record in records] == ["interrupted", "complete"]
    assert [record["retry_index"] for record in records] == [0, 0]


def test_evaluation_records_queue_timeout_as_terminal_trial(monkeypatch, tmp_path):
    task_dir = tmp_path / "task"
    winner = task_dir / "frozen/winner-policy.py"
    winner.parent.mkdir(parents=True)
    winner.write_text(EXECUTABLE_POLICY, encoding="utf-8")

    def fake_run(command, log, _env, **_kwargs):
        output = Path(command[command.index("--output-dir") + 1])
        controller.write_json(
            output / "worker_result.json",
            {"schema_version": 1, "status": "timed_out", "error": "600s"},
        )
        log.write_text("policy reached watchdog\n", encoding="utf-8")
        raise RuntimeError("queued simulation ended as timed_out")

    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    task = SimpleNamespace(
        evaluation=(7,), task_file=tmp_path / "task.py", seed_file=None
    )
    manifest = SimpleNamespace(
        protocol={"evolutionary_search": False},
        execution={"retries": 0, "timeout_seconds": 1800, "seed_timeout_seconds": 600},
    )
    controller.run_evaluation(
        Namespace(service_config=tmp_path / "services.yaml"),
        manifest, task, tmp_path, task_dir, {}, winner,
    )

    attempt = task_dir / "evaluation/seed_07/attempts/attempt_001"
    record = json.loads((attempt / "attempt-manifest.json").read_text())
    assert record["status"] == "complete"
    assert record["outcome"]["terminal_status"] == "policy_timeout"
    assert controller.evaluation_gate(task_dir, task) == []


def test_run_native_timeout_writes_terminal_status_and_kills_process(tmp_path):
    log = tmp_path / "phase" / "native.log"
    with pytest.raises(RuntimeError, match="timed out after 1s"):
        controller.run_native(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            log,
            {},
            timeout_seconds=1,
        )

    terminal = json.loads(
        (tmp_path / "phase" / "terminal_status.json").read_text(encoding="utf-8")
    )
    assert terminal["status"] == "timeout"
    assert "timed out after 1s" in terminal["error"]


def test_native_phase_retry_journal_records_failure_and_success(monkeypatch, tmp_path):
    calls = 0

    def fake_native(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("injected native failure")

    monkeypatch.setattr(controller, "run_native", fake_native)
    journal = tmp_path / "phase" / "attempt.json"
    controller.run_native_with_retries(
        ["native"],
        tmp_path / "phase" / "run.log",
        {},
        timeout_seconds=10,
        retries=1,
        journal=journal,
    )

    payload = json.loads(journal.read_text(encoding="utf-8"))
    assert [item["status"] for item in payload["attempts"]] == [
        "infrastructure_failed",
        "complete",
    ]
    assert calls == 2


def test_native_phase_resume_does_not_charge_interruption_to_retry_budget(
    monkeypatch, tmp_path
):
    calls = 0

    def fake_native(*_args, **_kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(controller, "run_native", fake_native)
    journal = tmp_path / "phase" / "attempt.json"
    journal.parent.mkdir(parents=True)
    journal.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "command": ["native"],
                "timeout_seconds": 10,
                "attempts": [
                    {
                        "schema_version": 1,
                        "retry_index": 0,
                        "attempts_allowed": 1,
                        "command": ["native"],
                        "timeout_seconds": 10,
                        "status": "running",
                        "started_at": "before-controller-stop",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    controller.run_native_with_retries(
        ["native"],
        tmp_path / "phase" / "run.log",
        {},
        timeout_seconds=10,
        retries=0,
        journal=journal,
    )

    payload = json.loads(journal.read_text(encoding="utf-8"))
    assert [item["status"] for item in payload["attempts"]] == [
        "interrupted",
        "complete",
    ]
    assert payload["attempts"][1]["retry_index"] == 0
    assert calls == 1


def test_native_phase_worker_shutdown_retries_without_failure_budget(
    monkeypatch, tmp_path
):
    calls = 0

    def fake_simulation(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError(
                "queued simulation job ended as failed: "
                "worker shutdown interrupted simulation"
            )

    monkeypatch.setattr(controller, "run_simulation_native", fake_simulation)
    journal = tmp_path / "phase" / "attempt.json"
    controller.run_native_with_retries(
        ["native"],
        tmp_path / "phase" / "run.log",
        {},
        timeout_seconds=10,
        retries=0,
        journal=journal,
        simulation=True,
    )

    payload = json.loads(journal.read_text(encoding="utf-8"))
    assert [item["status"] for item in payload["attempts"]] == [
        "interrupted",
        "complete",
    ]
    assert [item["retry_index"] for item in payload["attempts"]] == [0, 0]
    assert calls == 2


def test_native_phase_database_lock_retries_without_failure_budget(
    monkeypatch, tmp_path
):
    calls = 0

    def fake_simulation(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError(
                "queued simulation job ended as failed: database is locked"
            )

    monkeypatch.setattr(controller, "run_simulation_native", fake_simulation)
    journal = tmp_path / "phase" / "attempt.json"
    controller.run_native_with_retries(
        ["native"],
        tmp_path / "phase" / "run.log",
        {},
        timeout_seconds=10,
        retries=0,
        journal=journal,
        simulation=True,
    )

    payload = json.loads(journal.read_text(encoding="utf-8"))
    assert [item["status"] for item in payload["attempts"]] == [
        "interrupted",
        "complete",
    ]
    assert [item["retry_index"] for item in payload["attempts"]] == [0, 0]
    assert calls == 2


def test_native_phase_resume_refunds_recorded_database_lock(
    monkeypatch, tmp_path
):
    calls = 0

    def fake_simulation(*_args, **_kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(controller, "run_simulation_native", fake_simulation)
    journal = tmp_path / "phase" / "attempt.json"
    journal.parent.mkdir(parents=True)
    journal.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "command": ["native"],
                "timeout_seconds": 10,
                "attempts": [
                    {
                        "schema_version": 1,
                        "retry_index": 0,
                        "attempts_allowed": 1,
                        "command": ["native"],
                        "timeout_seconds": 10,
                        "status": "infrastructure_failed",
                        "error": "queued simulation failed: database is locked",
                        "started_at": "before-lock",
                        "finished_at": "after-lock",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    controller.run_native_with_retries(
        ["native"],
        tmp_path / "phase" / "run.log",
        {},
        timeout_seconds=10,
        retries=0,
        journal=journal,
        simulation=True,
    )

    payload = json.loads(journal.read_text(encoding="utf-8"))
    assert [item["status"] for item in payload["attempts"]] == [
        "interrupted",
        "complete",
    ]
    assert payload["attempts"][1]["retry_index"] == 0
    assert calls == 1


def test_evaluation_refuses_to_overwrite_a_different_frozen_winner(tmp_path):
    task_dir = tmp_path / "task"
    winner = task_dir / "selected.py"
    task_dir.mkdir(parents=True)
    winner.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    frozen = task_dir / "frozen" / "winner-policy.py"
    frozen.parent.mkdir(parents=True)
    frozen.write_text("get_env_observation()\nRESULT = False\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="differs from the requested winner"):
        controller.run_evaluation(
            Namespace(service_config=tmp_path / "services.yaml"),
            SimpleNamespace(
                protocol={"evolutionary_search": False},
                execution={"retries": 0, "timeout_seconds": 10},
            ),
            SimpleNamespace(evaluation=(), task_file=tmp_path / "task.py", seed_file=None),
            tmp_path,
            task_dir,
            {},
            winner,
        )


@pytest.mark.parametrize("workers,expected_workers", [(3,3),(4,4),(8,8)])
def test_evosearch_restarts_when_summary_is_malformed(monkeypatch, tmp_path, workers, expected_workers):
    iteration = tmp_path / "iterations" / "iter_00"
    iteration.mkdir(parents=True)
    (iteration / "iter_summary.json").write_text("{not-json", encoding="utf-8")
    calls = 0

    def fake_wrapper(command, _log, _env, **_kwargs):
        nonlocal calls
        calls += 1
        assert command[command.index("--parallel-workers") + 1] == str(expected_workers)
        index = command.index("--gpu-ids")
        assert command[index + 1:index + 4] == ["5", "6", "7"]
        names = controller._candidate_names(8)
        payload = {
            "schema_version": 1,
            "protocol": "aspire_evosearch_development",
            "instance_ids": [1],
            "candidate_count": 8,
            "candidates": [
                {
                    "candidate": name,
                    "trial_count": 1,
                    "trials": [{"instance_id": 1, "missing_result": False}],
                }
                for name in names
            ],
        }
        (iteration / "iter_summary.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    monkeypatch.setattr(controller, "run_native_with_retries", fake_wrapper)
    monkeypatch.setattr(controller, "validation_gate", lambda *_args, **_kwargs: [])
    result = controller._evaluate_evo_iteration(
        Namespace(service_config=tmp_path / "services.yaml"),
        SimpleNamespace(
            experiment={"candidates": 8},
            execution={"timeout_seconds": 10, "retries": 1, "gpu_ids": [5, 6, 7], "isaac_processes": workers},
        ),
        SimpleNamespace(task_file=tmp_path / "task.py", development=(1,), seed_file=None),
        iteration,
        {},
    )
    assert calls == 1
    assert result["candidate_count"] == 8


def test_schema_v2_evosearch_gate_collects_isolated_runtime_tool_hashes(tmp_path):
    validation_dir = tmp_path / "development" / "iterations" / "iter_00"
    candidate_dir = validation_dir / "candidate_A"
    candidate_dir.mkdir(parents=True)
    code = candidate_dir / "code.py"
    code.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    expected_hash = "frozen-tool-schema"
    trials = []
    for instance_id, terminal in ((1, None), (2, "policy_timeout")):
        output = (
            candidate_dir
            / "evaluation_attempts"
            / f"seed_{instance_id:04d}"
            / "attempt_001"
            / "oracle"
            / "run"
        )
        output.mkdir(parents=True)
        controller.write_json(
            output / "agent_tool_manifest.json",
            {"tool_schema_sha256": expected_hash},
        )
        if terminal is None:
            controller.write_json(
                output / "tool_contract_validation.json",
                {"status": "passed", "tool_schema_sha256": expected_hash},
            )
        trial = {
            "instance_id": instance_id,
            "missing_result": False,
            "evaluation_output_dir": str(output),
        }
        if terminal is not None:
            trial["terminal_status"] = terminal
        trials.append(trial)
    candidate = {
        "schema_version": 2,
        "candidate": "candidate_A",
        "code_sha256": controller.digest(code),
        "command_returncode": 1,
        "trial_count": 2,
        "trials": trials,
        "input": {"evaluation_schema": 2},
    }
    controller.write_json(candidate_dir / "candidate_result.json", candidate)
    controller.write_json(
        validation_dir / "iter_summary.json",
        {
            "protocol": "aspire_evosearch_development",
            "instance_ids": [1, 2],
            "candidates": [candidate],
        },
    )
    workspace_manifest = tmp_path / "workspace-manifest.json"
    controller.write_json(
        workspace_manifest, {"tool_schema_sha256": expected_hash}
    )

    assert controller.validation_gate(
        validation_dir,
        ["candidate_A"],
        (1, 2),
        expected_protocol="aspire_evosearch_development",
        workspace_manifest=workspace_manifest,
        allow_policy_terminal_trials=True,
    ) == []

    controller.write_json(
        Path(trials[1]["evaluation_output_dir"]) / "agent_tool_manifest.json",
        {"tool_schema_sha256": "changed-tool-schema"},
    )
    issues = controller.validation_gate(
        validation_dir,
        ["candidate_A"],
        (1, 2),
        expected_protocol="aspire_evosearch_development",
        workspace_manifest=workspace_manifest,
        allow_policy_terminal_trials=True,
    )
    assert "validation ToolSpec hash differs from development contract" in issues


def test_schema_v2_evosearch_gate_accepts_all_terminal_trials_without_runtime_tools(
    tmp_path,
):
    validation_dir = tmp_path / "development" / "iterations" / "iter_00"
    candidate_dir = validation_dir / "candidate_A"
    candidate_dir.mkdir(parents=True)
    code = candidate_dir / "code.py"
    code.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    output = (
        candidate_dir
        / "evaluation_attempts"
        / "seed_0001"
        / "attempt_001"
        / "oracle"
        / "run"
    )
    output.mkdir(parents=True)
    trial = {
        "instance_id": 1,
        "missing_result": False,
        "evaluation_output_dir": str(output),
        "terminal_status": "policy_timeout",
    }
    candidate = {
        "schema_version": 2,
        "candidate": "candidate_A",
        "code_sha256": controller.digest(code),
        "command_returncode": 1,
        "trial_count": 1,
        "trials": [trial],
        "input": {"evaluation_schema": 2},
    }
    controller.write_json(candidate_dir / "candidate_result.json", candidate)
    controller.write_json(
        validation_dir / "iter_summary.json",
        {
            "protocol": "aspire_evosearch_development",
            "instance_ids": [1],
            "candidates": [candidate],
        },
    )
    workspace_manifest = tmp_path / "workspace-manifest.json"
    controller.write_json(
        workspace_manifest, {"tool_schema_sha256": "frozen-tool-schema"}
    )

    assert controller.validation_gate(
        validation_dir,
        ["candidate_A"],
        (1,),
        expected_protocol="aspire_evosearch_development",
        workspace_manifest=workspace_manifest,
        allow_policy_terminal_trials=True,
    ) == []


def test_blocked_resume_status_preserves_completed_phase():
    entry = {"status": "validation_complete"}
    controller._block(entry, "injected failure")

    assert entry["status"] == "blocked"
    assert entry["resume_status"] == "validation_complete"
    assert controller._status_at_least(entry, "development_complete")
    assert controller._status_at_least(entry, "validation_complete")
    assert not controller._status_at_least(entry, "winner_frozen")


def test_task_workspace_contains_only_public_task_inputs(tmp_path):
    skill_library = tmp_path / "library"
    skill_library.mkdir()
    (skill_library / "public-skill.md").write_text("Public skill.\n", encoding="utf-8")
    workspace = tmp_path / "workspace"
    (workspace / "inputs").mkdir(parents=True)
    (workspace / "inputs/old-secret.txt").write_text(
        "validation_ids and success predicate\n", encoding="utf-8"
    )
    (workspace / "evidence").mkdir()
    (workspace / "evidence/validation-result.json").write_text(
        '{"validation": true}\n', encoding="utf-8"
    )

    manifest = prepare_task_agent_workspace(
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        skill_library=skill_library,
        workspace=workspace,
    )

    paths = {path.relative_to(workspace).as_posix() for path in workspace.rglob("*")}
    assert "inputs/task.md" in paths
    assert "inputs/api-reference.md" in paths
    assert "inputs/tool-spec.json" in paths
    assert "inputs/skills/public-skill.md" in paths
    assert not any(path.endswith("apple_plate.py") for path in paths)
    assert not any(path.endswith((".usd", ".usda")) for path in paths)
    contents = "\n".join(
        path.read_text(encoding="utf-8")
        for path in workspace.rglob("*")
        if path.is_file()
    )
    assert "OBJECT_PRIM_PATHS" not in contents
    assert "apple_on_plate_success" not in contents
    assert "services_remote_models" not in contents
    assert "validation" not in contents.lower()
    assert '"evaluation_ids"' not in contents
    assert '"validation_ids"' not in contents
    assert not (workspace / "inputs/old-secret.txt").exists()
    assert not (workspace / "evidence/validation-result.json").exists()
    assert manifest["selected_tool_ids"]


def test_development_evidence_is_allowlisted_and_paths_are_sanitized(tmp_path):
    source = tmp_path / "native"
    source.mkdir()
    (source / "benchmark_results.json").write_text(
        '{"task_file":"/secret/task.py","service_config":"/secret/services.yaml",'
        '"tasks":{"task":{"trials":[{"artifact_dir":"/secret/run","reward":1}]}}}\n',
        encoding="utf-8",
    )
    (source / "tool_trace.jsonl").write_text(
        '{"tool_id":"lift2.open_gripper@1","status":"completed"}\n',
        encoding="utf-8",
    )
    (source / "aspire_task_config.yaml").write_text(
        "forbidden: ground-truth\n", encoding="utf-8"
    )
    (source / "video.mp4").write_bytes(b"video")
    destination = tmp_path / "workspace-evidence"

    assert publish_development_evidence(source, destination) == 1
    rendered = (destination / "benchmark_results.json").read_text(encoding="utf-8")
    assert "/secret" not in rendered
    assert "task_file" not in rendered
    assert "service_config" not in rendered
    assert not (destination / "aspire_task_config.yaml").exists()
    assert not (destination / "tool_trace.jsonl").exists()
    assert not (destination / "video.mp4").exists()
    assert destination.stat().st_mode & 0o222 == 0
    assert (destination / "benchmark_results.json").stat().st_mode & 0o222 == 0


def test_semantic_evidence_can_exclude_binary_media(tmp_path):
    source = tmp_path / "development"
    source.mkdir()
    (source / "summary.txt").write_text("trace summary\n", encoding="utf-8")
    (source / "tool_trace.jsonl").write_text("{}\n", encoding="utf-8")
    (source / "video.mp4").write_bytes(b"video")
    destination = tmp_path / "workspace-evidence"
    assert publish_development_evidence(source, destination, include_media=False) == 1
    assert (destination / "summary.txt").is_file()
    assert not (destination / "tool_trace.jsonl").exists()
    assert not (destination / "video.mp4").exists()
    assert destination.stat().st_mode & 0o222 == 0


@pytest.mark.parametrize("scope_statement", [
    "No validation/evaluation or controller-absolute paths are\ncited.\n",
    "No\nvalidation/evaluation or controller paths are cited.\n",
    "No validation/evaluation evidence is cited here.\n",
    "No validation/evaluation\nartifacts are cited.\n",
    "No held-out/evaluation data exists in this workspace; all claims are development-only.\n",
    "No validation/evaluation evidence is cited; every cited evidence path is a workspace-relative file path.\n",
])
def test_findings_provenance_records_development_evidence_and_rejects_drift(tmp_path, scope_statement):
    td = tmp_path / "tasks" / "apple_plate"
    workspace = td / "reasoning" / "development"
    evidence = workspace / "evidence" / "native"
    evidence.mkdir(parents=True)
    (evidence / "summary.txt").write_text("development trace\n", encoding="utf-8")
    inputs = workspace / "inputs"
    inputs.mkdir(parents=True)
    (inputs / "workspace-manifest.json").write_text(
        '{"tool_schema_sha256":"tools"}\n', encoding="utf-8"
    )
    invocation = td / "agent-invocations" / "findings-analysis" / "turn_001"
    invocation.mkdir(parents=True)
    (invocation / "invocation.json").write_text(
        '{"schema_version":3,"status":"complete"}\n', encoding="utf-8"
    )
    findings = td / "development" / "findings.md"
    findings.parent.mkdir(parents=True)
    findings.write_text(
        "Root cause is documented in evidence/native/summary.txt.\n"
        + scope_statement,
        encoding="utf-8",
    )

    provenance = controller._write_findings_provenance(
        td, workspace, findings, role="findings-analysis"
    )
    assert provenance is not None and provenance.is_file()
    # Stronger prompting must not turn shorthand into accepted evidence or
    # permit one valid citation to mask another invalid citation.
    original_findings = findings.read_text(encoding="utf-8")
    for shorthand in (
        "evidence/native/.../summary.txt",
        "evidence/native/nonexistent.txt",
    ):
        findings.write_text(original_findings + f"Also see `{shorthand}`.\n", encoding="utf-8")
        with pytest.raises(RuntimeError, match="missing workspace evidence"):
            controller._write_findings_provenance(
                td, workspace, findings, role="findings-analysis"
            )
    findings.write_text(original_findings, encoding="utf-8")
    assert controller._findings_provenance_gate(
        td, findings, expected_roles={"findings-analysis"},
        expected_workspace="reasoning/development",
    ) == []

    (evidence / "summary.txt").write_text("tampered\n", encoding="utf-8")
    assert any(
        "development evidence changed" in issue
        for issue in controller._findings_provenance_gate(
            td, findings, expected_roles={"findings-analysis"},
            expected_workspace="reasoning/development",
        )
    )


def test_findings_provenance_ignores_directory_range_but_keeps_file_citation(tmp_path):
    td = tmp_path / "tasks" / "apple_plate"
    workspace = td / "reasoning" / "development"
    evidence = workspace / "evidence" / "seed_01"
    evidence.mkdir(parents=True)
    artifact = evidence / "result.json"
    artifact.write_text('{"reward": 0}\n', encoding="utf-8")
    inputs = workspace / "inputs"
    inputs.mkdir(parents=True)
    (inputs / "workspace-manifest.json").write_text("{}\n", encoding="utf-8")
    invocation = td / "agent-invocations" / "findings-analysis" / "turn_001"
    invocation.mkdir(parents=True)
    (invocation / "invocation.json").write_text('{"status":"complete"}\n', encoding="utf-8")
    findings = td / "development" / "findings.md"
    findings.parent.mkdir(parents=True)
    findings.write_text(
        "All runs under evidence/seed_01 failed; see "
        "evidence/seed_01/result.json.\n",
        encoding="utf-8",
    )

    provenance = controller._write_findings_provenance(
        td, workspace, findings, role="findings-analysis"
    )
    payload = json.loads(provenance.read_text())
    assert [item["path"] for item in payload["cited_evidence"]] == [
        "evidence/seed_01/result.json"
    ]


def test_findings_provenance_ignores_glob_range_but_keeps_exact_citation(tmp_path):
    workspace = tmp_path / "workspace"
    artifact = workspace / "evidence/seed_01/result.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("{}\n", encoding="utf-8")
    text = (
        "All evidence/seed_*/attempts/attempt_00*/ runs failed; exact witness "
        "evidence/seed_01/result.json."
    )

    assert controller._findings_references(text, workspace=workspace) == [
        "evidence/seed_01/result.json"
    ]


def test_findings_provenance_ignores_brace_range(tmp_path):
    workspace = tmp_path / "workspace"
    exact = workspace / "evidence/seed_0001/result.json"
    exact.parent.mkdir(parents=True)
    exact.write_text("{}\n", encoding="utf-8")
    text = (
        "See evidence/seed_000{1..8}/summary.txt and exact witness "
        "evidence/seed_0001/result.json."
    )

    assert controller._findings_references(text, workspace=workspace) == [
        "evidence/seed_0001/result.json"
    ]


def test_findings_provenance_ignores_angle_bracket_candidate_range(tmp_path):
    workspace = tmp_path / "workspace"
    artifact = workspace / "evidence/native/iterations/iter_00/iter_summary.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text("{}\n", encoding="utf-8")
    text = (
        "Candidates evidence/native/iterations/iter_00/candidate_<A..H>/code.py "
        "were compared; see evidence/native/iterations/iter_00/iter_summary.json."
    )
    assert controller._findings_references(text, workspace=workspace) == [
        "evidence/native/iterations/iter_00/iter_summary.json"
    ]


@pytest.mark.parametrize("forbidden", [
    "validation/summary.json", "evaluation/seed_09/result.json",
    "validation/evaluation/result.json", "held-out/result.json",
])
def test_findings_provenance_rejects_validation_references(tmp_path, forbidden):
    td = tmp_path / "tasks" / "apple_plate"
    workspace = td / "reasoning" / "development"
    evidence = workspace / "evidence"
    evidence.mkdir(parents=True)
    (evidence / "native.json").write_text("{}\n", encoding="utf-8")
    (workspace / "inputs").mkdir(parents=True)
    (workspace / "inputs/workspace-manifest.json").write_text(
        '{"tool_schema_sha256":"tools"}\n', encoding="utf-8"
    )
    invocation = td / "agent-invocations/findings-analysis/turn_001"
    invocation.mkdir(parents=True)
    (invocation / "invocation.json").write_text(
        '{"schema_version":3,"status":"complete"}\n', encoding="utf-8"
    )
    findings = td / "development/findings.md"
    findings.parent.mkdir(parents=True)
    findings.write_text(
        "No validation/evaluation or controller-absolute paths are cited.\n"
        "No validation/evaluation evidence is cited; scope statement only.\n"
        f"The {forbidden} result must not be used.\n",
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="development evidence|validation/evaluation"):
        controller._write_findings_provenance(
            td, workspace, findings, role="findings-analysis"
        )


def _write_iteration_candidate(root: Path, name: str, index: int, code: str) -> None:
    candidate = root / name
    candidate.mkdir(parents=True)
    (candidate / "code.py").write_text(code, encoding="utf-8")
    (candidate / "candidate-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "candidate": name,
                "iteration": index,
                "parent": "fix_code.py" if name == "candidate_A" else "novel",
                "hypothesis": f"hypothesis {name}",
                "primary_change": f"change {name}",
            }
        ),
        encoding="utf-8",
    )


def test_evosearch_iteration_requires_verbatim_fix_candidate_a(tmp_path):
    fix = tmp_path / "fix_code.py"
    fix.write_text("RESULT = 'fix'\n", encoding="utf-8")
    iteration = tmp_path / "iter_00"
    for offset, name in enumerate(controller._candidate_names(8)):
        code = fix.read_text(encoding="utf-8") if offset == 0 else f"RESULT = {offset}\n"
        _write_iteration_candidate(iteration, name, 0, code)

    records = controller._validate_generated_iteration(
        iteration, iteration=0, expected_count=8, fix_policy=fix
    )
    assert len(records) == 8
    assert records[0]["code_sha256"] == controller.digest(fix)

    (iteration / "candidate_A" / "code.py").write_text(
        "RESULT = 'changed'\n", encoding="utf-8"
    )
    try:
        controller._validate_generated_iteration(
            iteration, iteration=0, expected_count=8, fix_policy=fix
        )
    except RuntimeError as exc:
        assert "verbatim fix_code.py" in str(exc)
    else:
        raise AssertionError("modified candidate_A was accepted")


def test_library_snapshots_record_parent_and_content_hash(tmp_path):
    library = tmp_path / "skill-library" / "working"
    library.mkdir(parents=True)
    skill = library / "skill.md"
    skill.write_text("version 1\n", encoding="utf-8")

    first, first_hash = controller.snapshot_library(
        tmp_path,
        SimpleNamespace(task_id="task_one"),
        library,
        next_task_id="task_two",
        tool_schema_sha256="tools-one",
    )
    first_manifest = json.loads(
        (first / "snapshot-manifest.json").read_text(encoding="utf-8")
    )
    assert first_manifest["content_tree_sha256"] == first_hash
    assert first_manifest["parent_snapshot_id"] is None
    assert first_manifest["next_task"] == "task_two"
    recovered, recovered_hash = controller.snapshot_library(
        tmp_path,
        SimpleNamespace(task_id="task_one"),
        library,
        next_task_id="task_two",
        tool_schema_sha256="tools-one",
    )
    assert recovered == first
    assert recovered_hash == first_hash
    assert len(list((tmp_path / "skill-library/snapshots").glob("library_*"))) == 1

    skill.write_text("version 2\n", encoding="utf-8")
    second, second_hash = controller.snapshot_library(
        tmp_path,
        SimpleNamespace(task_id="task_two"),
        library,
        next_task_id=None,
        tool_schema_sha256="tools-two",
    )
    second_manifest = json.loads(
        (second / "snapshot-manifest.json").read_text(encoding="utf-8")
    )
    assert second_manifest["content_tree_sha256"] == second_hash
    assert second_manifest["parent_snapshot_id"] == first.name
    assert second_manifest["parent_content_sha256"] == first_hash


def test_first_library_snapshot_records_cross_campaign_parent(tmp_path):
    library = tmp_path / "skill-library/working"
    library.mkdir(parents=True)
    (library / "skill.md").write_text("imported skill\n", encoding="utf-8")
    parent = {
        "snapshot_id": "upstream_library_016",
        "content_tree_sha256": controller.digest(library),
    }

    snapshot, _ = controller.snapshot_library(
        tmp_path,
        SimpleNamespace(task_id="first_composite_task"),
        library,
        next_task_id=None,
        tool_schema_sha256="tools",
        initial_parent=parent,
    )

    manifest = json.loads(
        (snapshot / "snapshot-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["parent_snapshot_id"] == "upstream_library_016"
    assert manifest["parent_content_sha256"] == parent["content_tree_sha256"]
    recovered, _ = controller.snapshot_library(
        tmp_path,
        SimpleNamespace(task_id="first_composite_task"),
        library,
        next_task_id=None,
        tool_schema_sha256="tools",
        initial_parent=parent,
    )
    assert recovered == snapshot


def test_two_task_snapshot_handoff_is_consumed_verbatim_and_resume_is_idempotent(
    tmp_path,
):
    root = tmp_path / "campaign"
    library = root / "skill-library" / "working"
    library.mkdir(parents=True)
    (library / "task_one.md").write_text("portable navigation\n", encoding="utf-8")
    task_one = SimpleNamespace(task_id="task_one")
    task_two = SimpleNamespace(task_id="task_two")

    first, first_hash = controller.snapshot_library(
        root,
        task_one,
        library,
        next_task_id=task_two.task_id,
        tool_schema_sha256="tools-v1",
    )
    first_manifest = json.loads(
        (first / "snapshot-manifest.json").read_text(encoding="utf-8")
    )

    # Task 2 starts from the exact Task 1 snapshot, then promotes an additional
    # skill.  The second snapshot must retain the parent identity and content
    # hash rather than silently pointing at the mutable working tree.
    (library / "task_two.md").write_text("portable grasp\n", encoding="utf-8")
    second, second_hash = controller.snapshot_library(
        root,
        task_two,
        library,
        next_task_id=None,
        tool_schema_sha256="tools-v1",
    )
    second_manifest = json.loads(
        (second / "snapshot-manifest.json").read_text(encoding="utf-8")
    )
    assert second_manifest["parent_snapshot_id"] == first.name
    assert second_manifest["parent_content_sha256"] == first_hash
    assert second_manifest["content_tree_sha256"] == second_hash
    assert json.loads(
        (root / "skill-library/handoff_task_two.json").read_text(encoding="utf-8")
    )["parent_snapshot_id"] == first.name

    workspace = tmp_path / "task-two-workspace"
    manifest = prepare_task_agent_workspace(
        task_file=ROOT / "robolab/tasks/open_airfryer.py",
        skill_library=first,
        workspace=workspace,
    )
    assert manifest["skill_library_sha256"] == controller.digest(workspace / "inputs/skills")
    assert (workspace / "inputs/skills/task_one.md").read_text(encoding="utf-8") == (
        "portable navigation\n"
    )
    workspace_manifest_before = (workspace / "inputs/workspace-manifest.json").read_bytes()
    manifest_again = prepare_task_agent_workspace(
        task_file=ROOT / "robolab/tasks/open_airfryer.py",
        skill_library=first,
        workspace=workspace,
    )
    assert manifest_again == manifest
    assert (workspace / "inputs/workspace-manifest.json").read_bytes() == workspace_manifest_before


def test_promotion_resume_recovers_write_before_applied_record(
    monkeypatch, tmp_path
):
    root = tmp_path / "campaign"
    task_dir = root / "tasks" / "apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    (development / "findings.md").write_text(
        "Reusable grasp sequence.\n", encoding="utf-8"
    )
    (development / "fix_code.py").write_text("RESULT = True\n", encoding="utf-8")
    library = root / "skill-library" / "working"
    library.mkdir(parents=True)
    target = library / "grasp.md"
    target.write_text("old content\n", encoding="utf-8")
    review = {
        "schema_version": 1,
        "task_id": "apple_plate",
        "decisions": [
            {
                "decision": "promote",
                "target_skill": "grasp.md",
                "content": "new reusable content\n",
                "evidence": ["evidence/handoff/findings.md"],
                "reason": "supported by development evidence",
            }
        ],
    }
    (task_dir / "promotion-review.json").write_text(
        json.dumps(review), encoding="utf-8"
    )
    args = Namespace(model=None)
    manifest = SimpleNamespace(
        protocol={
            "instruction_type": "default",
            "model": "gpt-5.5",
            "reasoning_effort": "medium",
            "max_tokens": 2048,
        },
        execution={"timeout_seconds": 10},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
    )
    state = {"tasks": {"apple_plate": {}}}
    entry = state["tasks"]["apple_plate"]
    state_path = root / "controller-state.json"
    real_write_json = controller.write_json
    decision_record = (
        root / "promotions/lift2/apple_plate/decision_000.json"
    )
    writes = 0

    def fail_after_library_write(path, value):
        nonlocal writes
        if path == decision_record:
            writes += 1
            if writes == 2:
                raise RuntimeError("injected crash after skill write")
        real_write_json(path, value)

    monkeypatch.setattr(controller, "write_json", fail_after_library_write)
    with pytest.raises(RuntimeError, match="injected crash"):
        controller.run_promotion_review(
            args, manifest, task, root, task_dir, library, {}, entry, state,
            state_path,
        )

    applying = json.loads(decision_record.read_text(encoding="utf-8"))
    assert applying["status"] == "applying"
    assert target.read_text(encoding="utf-8") == "new reusable content\n"

    monkeypatch.setattr(controller, "write_json", real_write_json)
    controller.run_promotion_review(
        args, manifest, task, root, task_dir, library, {}, entry, state,
        state_path,
    )

    applied = json.loads(decision_record.read_text(encoding="utf-8"))
    promotion_dirs = list(
        (root / "promotions/lift2/skill_promotions").glob("*/record.json")
    )
    assert applied["status"] == "applied"
    assert applied["before_sha256"] != applied["after_sha256"]
    assert len(promotion_dirs) == 1
    assert (root / "promotions/lift2/apple_plate/review-summary.json").is_file()


def test_promotion_review_retries_when_agent_completes_without_artifact(
    monkeypatch, tmp_path
):
    root = tmp_path / "campaign"
    task_dir = root / "tasks" / "apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    (development / "findings.md").write_text("No reusable finding.\n", encoding="utf-8")
    (development / "fix_code.py").write_text(EXECUTABLE_POLICY, encoding="utf-8")
    library = root / "skill-library" / "working"
    library.mkdir(parents=True)

    def fake_prepare(**kwargs):
        workspace = kwargs["workspace"]
        for name in ("inputs", "evidence", "outputs"):
            (workspace / name).mkdir(parents=True, exist_ok=True)
        return {}

    prompts = []

    def fake_agent_turn(**kwargs):
        prompts.append(kwargs["prompt"])
        if len(prompts) == 2:
            (kwargs["workspace"] / "outputs/promotion-review.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "task_id": "apple_plate",
                        "decisions": [
                            {
                                "decision": "reject",
                                "target_skill": None,
                                "content": None,
                                "evidence": [],
                                "reason": "No reusable evidence.",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

    monkeypatch.setattr(controller, "prepare_task_agent_workspace", fake_prepare)
    monkeypatch.setattr(controller, "publish_development_evidence", lambda *args, **kwargs: None)
    monkeypatch.setattr(controller, "_seal_agent_evidence", lambda *args, **kwargs: None)
    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(controller, "run_native", lambda *args, **kwargs: None)

    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        execution={"timeout_seconds": 10},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
    )
    state = {"tasks": {"apple_plate": {}}}
    payload = controller.run_promotion_review(
        Namespace(model=None), manifest, task, root, task_dir, library, {},
        state["tasks"]["apple_plate"], state, root / "controller-state.json",
    )

    assert payload["decisions"][0]["decision"] == "reject"
    assert len(prompts) == 2
    assert "still missing" in prompts[1]
    assert (task_dir / "promotion-review.json").is_file()


def test_promotion_review_retries_invalid_evidence_path(monkeypatch, tmp_path):
    root = tmp_path / "campaign"
    task_dir = root / "tasks" / "apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    (development / "findings.md").write_text("Reusable finding.\n", encoding="utf-8")
    (development / "fix_code.py").write_text(EXECUTABLE_POLICY, encoding="utf-8")
    library = root / "skill-library" / "working"
    library.mkdir(parents=True)

    def fake_prepare(**kwargs):
        workspace = kwargs["workspace"]
        for name in ("inputs", "evidence", "outputs"):
            (workspace / name).mkdir(parents=True, exist_ok=True)
        return {}

    prompts = []

    def fake_agent_turn(**kwargs):
        prompts.append(kwargs["prompt"])
        evidence = (
            "evidence/handoff/missing.md"
            if len(prompts) == 1
            else "evidence/handoff/findings.md"
        )
        (kwargs["workspace"] / "outputs/promotion-review.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "task_id": "apple_plate",
                    "decisions": [
                        {
                            "decision": "promote",
                            "target_skill": "apple.md",
                            "content": "reusable content\n",
                            "evidence": [evidence],
                            "reason": "Supported.",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

    monkeypatch.setattr(controller, "prepare_task_agent_workspace", fake_prepare)
    monkeypatch.setattr(controller, "publish_development_evidence", lambda *args, **kwargs: None)
    monkeypatch.setattr(controller, "_seal_agent_evidence", lambda *args, **kwargs: None)
    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(controller, "run_native", lambda *args, **kwargs: None)

    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        execution={"timeout_seconds": 10},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
    )
    state = {"tasks": {"apple_plate": {}}}
    payload = controller.run_promotion_review(
        Namespace(model=None), manifest, task, root, task_dir, library, {},
        state["tasks"]["apple_plate"], state, root / "controller-state.json",
    )

    assert payload["decisions"][0]["evidence"] == ["evidence/handoff/findings.md"]
    assert len(prompts) == 2
    assert "invalid promotion evidence path" in prompts[1]
    assert (library / "apple.md").read_text(encoding="utf-8") == "reusable content\n"


@pytest.mark.parametrize("failure_point", ["planned", "generated"])
def test_fix_resume_reuses_generated_revision_instead_of_reinvoking_agent(
    monkeypatch, tmp_path, failure_point
):
    task_dir = tmp_path / "tasks" / "apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    (development / "initial_code.py").write_text(
        "get_env_observation()\nRESULT = False\n", encoding="utf-8"
    )
    library = tmp_path / "skill-library" / "working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("base skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={"fix_attempts_per_seed": 2},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1,),
    )
    args = Namespace(model=None)
    state = {"tasks": {"apple_plate": {}}}
    entry = state["tasks"]["apple_plate"]
    state_path = tmp_path / "controller-state.json"
    revision_turns = 0

    def fake_agent_turn(**kwargs):
        nonlocal revision_turns
        prompt = kwargs["prompt"]
        workspace = kwargs["workspace"]
        if "outputs/findings.md" in prompt:
            (workspace / "outputs/findings.md").write_text(
                "development findings\n", encoding="utf-8"
            )
            return
        if "outputs/fix_code.py" in prompt:
            (workspace / "outputs/fix_code.py").write_text(
                EXECUTABLE_POLICY, encoding="utf-8"
            )
            return
        match = re.search(r"outputs/(revisions/[^ ]+\.py)", prompt)
        assert match is not None
        revision_turns += 1
        if failure_point == "planned" and revision_turns == 1:
            raise KeyboardInterrupt("injected crash before revision generation")
        output = workspace / "outputs" / match.group(1)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(EXECUTABLE_POLICY, encoding="utf-8")

    learning_calls = 0

    def fake_replay(**kwargs):
        nonlocal learning_calls
        purpose = kwargs["purpose"]
        if purpose == "p0-initial":
            return tmp_path, {
                "task_completed": False,
                "execution_success": True,
                "reward": 0.0,
            }
        if purpose == "failed-seed-01-attempt-01":
            learning_calls += 1
            if failure_point == "generated" and learning_calls == 1:
                raise RuntimeError("injected crash after revision generation")
            return tmp_path, {"task_completed": False, "execution_success": True, "reward": 0.0}
        return tmp_path, {
            "task_completed": True,
            "execution_success": True,
            "reward": 1.0,
        }

    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(controller, "run_development_replay", fake_replay)

    with pytest.raises((RuntimeError, KeyboardInterrupt), match="injected crash"):
        controller.run_fix_development(
            args, manifest, task, task_dir, library, {}, entry, state, state_path
        )
    progress = json.loads(
        (development / "fix-loop-progress.json").read_text(encoding="utf-8")
    )
    assert progress["debug_rounds"]["seed_01_attempt_01"]["status"] == failure_point
    assert revision_turns == 1

    controller.run_fix_development(
        args, manifest, task, task_dir, library, {}, entry, state, state_path
    )

    assert revision_turns == (3 if failure_point == "planned" else 2)
    progress = json.loads((development / "fix-loop-progress.json").read_text())
    archives = [item["archive"] for item in progress["debug_rounds"].values()]
    assert len(archives) == len(set(archives)) == 2
    assert (development / "fix_code.py").read_text(encoding="utf-8") == (
        EXECUTABLE_POLICY
    )
    assert json.loads(
        (development / "fix-loop-progress.json").read_text(encoding="utf-8")
    )["status"] == "complete"


def test_fix_resume_adopts_initial_agent_output_before_archive(monkeypatch, tmp_path):
    task_dir = tmp_path / "tasks/apple_plate"
    output = task_dir / "reasoning/development/outputs/initial_code.py"
    output.parent.mkdir(parents=True)
    output.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    (output.parent / "task_analysis.md").write_text(
        "Stage-0 analysis\n", encoding="utf-8"
    )
    library = tmp_path / "skill-library/working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={"fix_attempts_per_seed": 1},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1,),
    )
    initial_turns = 0

    def fake_agent_turn(**kwargs):
        nonlocal initial_turns
        if "initial executable policy" in kwargs["prompt"]:
            initial_turns += 1
            raise AssertionError("P0 Agent must not be called again")
        (kwargs["workspace"] / "outputs/findings.md").write_text(
            "findings\n", encoding="utf-8"
        )

    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(
        controller,
        "run_development_replay",
        lambda **_kwargs: (
            tmp_path,
            {
                "task_completed": True,
                "execution_success": True,
                "reward": 1.0,
            },
        ),
    )
    state = {"tasks": {"apple_plate": {}}}
    controller.run_fix_development(
        Namespace(model=None), manifest, task, task_dir, library, {},
        state["tasks"]["apple_plate"], state, tmp_path / "state.json",
    )

    assert initial_turns == 0
    assert (task_dir / "development/initial_code.py").read_bytes() == output.read_bytes()


def test_fix_corrects_nonexecuting_initial_policy_before_replay(monkeypatch, tmp_path):
    task_dir = tmp_path / "tasks/apple_plate"
    library = tmp_path / "skill-library/working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={"fix_attempts_per_seed": 1},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1,),
    )
    policy_turns = 0

    def fake_agent_turn(**kwargs):
        nonlocal policy_turns
        prompt = kwargs["prompt"]
        outputs = kwargs["workspace"] / "outputs"
        if "initial executable policy" in prompt:
            policy_turns += 1
            (outputs / "task_analysis.md").write_text(
                "Stage-0 analysis\n", encoding="utf-8"
            )
            (outputs / "initial_code.py").write_text(
                "def run_policy(tools):\n"
                "    return tools.get_env_observation()\n\n"
                "if __name__ == '__main__':\n"
                "    pass\n",
                encoding="utf-8",
            )
        elif "initial policy failed the mandatory pre-replay" in prompt:
            policy_turns += 1
            assert "nonexistent tools object" in prompt
            (outputs / "initial_code.py").write_text(
                EXECUTABLE_POLICY, encoding="utf-8"
            )
        elif "Finish the ASPIRE development handoff" in prompt:
            (outputs / "findings.md").write_text("findings\n", encoding="utf-8")
        else:
            raise AssertionError(prompt)

    def fake_replay(**kwargs):
        if kwargs["purpose"] == "stage0-exploration":
            return tmp_path, {
                "task_completed": False,
                "execution_success": True,
                "reward": 0.0,
            }
        assert policy_turns == 2
        assert kwargs["policy"].read_text(encoding="utf-8") == EXECUTABLE_POLICY
        return tmp_path, {
            "task_completed": True,
            "execution_success": True,
            "reward": 1.0,
        }

    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(controller, "run_development_replay", fake_replay)
    state = {"tasks": {"apple_plate": {}}}

    controller.run_fix_development(
        Namespace(model=None), manifest, task, task_dir, library, {},
        state["tasks"]["apple_plate"], state, tmp_path / "state.json",
    )

    assert policy_turns == 2
    assert (task_dir / "development/initial_code.py").read_text(
        encoding="utf-8"
    ) == EXECUTABLE_POLICY


def test_fix_uses_uniform_baseline_then_original_failed_seed_repair(monkeypatch, tmp_path):
    task_dir = tmp_path / "tasks/apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    initial = development / "initial_code.py"
    initial.write_text(EXECUTABLE_POLICY, encoding="utf-8")
    library = tmp_path / "skill-library/working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={"fix_attempts_per_seed": 3},
        execution={"isaac_processes": 3},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1, 2, 3),
    )
    calls = []

    def fake_replay(**kwargs):
        calls.append((kwargs["purpose"], kwargs["instance_id"], controller.digest(kwargs["policy"])))
        purpose = kwargs["purpose"]
        completed = purpose.startswith("failed-seed-") or purpose.startswith(
            "final-verification-"
        )
        if purpose == "p0-smoke":
            completed = False
        elif purpose == "p0-initial":
            completed = kwargs["instance_id"] == 2
        return tmp_path, {
            "task_completed": completed,
            "execution_success": True,
            "reward": float(completed),
        }

    def fake_agent_turn(**kwargs):
        prompt = kwargs["prompt"]
        outputs = kwargs["workspace"] / "outputs"
        if "outputs/revisions/" in prompt:
            assert {
                sid for purpose, sid, _ in calls if purpose == "p0-initial"
            } == {1, 2, 3}
            relative = re.search(r"outputs/(revisions/[^ ]+\.py)", prompt).group(1)
            destination = outputs / relative
            assert destination.is_file(), "controller must prepare the editable parent copy"
            assert destination.read_text() == (outputs / "current_policy.py").read_text()
            assert "edit_file" in prompt
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(EXECUTABLE_POLICY, encoding="utf-8")
        elif "outputs/findings.md" in prompt:
            (outputs / "findings.md").write_text("findings\n", encoding="utf-8")
        elif "outputs/fix_code.py" in prompt:
            (outputs / "fix_code.py").write_text(EXECUTABLE_POLICY, encoding="utf-8")
        else:
            raise AssertionError(prompt)

    monkeypatch.setattr(controller, "run_development_replay", fake_replay)
    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    state = {"tasks": {"apple_plate": {}}}
    controller.run_fix_development(
        Namespace(model=None), manifest, task, task_dir, library, {},
        state["tasks"]["apple_plate"], state, tmp_path / "state.json",
    )

    baseline = [call for call in calls if call[0] == "p0-initial"]
    assert {sid for _, sid, _ in baseline} == {1, 2, 3}
    assert {policy_hash for _, _, policy_hash in baseline} == {controller.digest(initial)}
    repair_calls = [call for call in calls if "attempt-" in call[0]]
    assert [sid for _, sid, _ in repair_calls] == [1]
    carry_calls = [call for call in calls if call[0].endswith("carry-forward")]
    assert [sid for _, sid, _ in carry_calls] == [3]


def test_fix_stage0_smoke_repairs_only_execution_crash(monkeypatch, tmp_path):
    task_dir = tmp_path / "tasks/apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    initial = development / "initial_code.py"
    initial.write_text("get_env_observation()\nRESULT = False\n", encoding="utf-8")
    library = tmp_path / "skill-library/working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={"fix_attempts_per_seed": 3},
        execution={"isaac_processes": 1},
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1,),
    )
    smoke_calls = 0

    def fake_replay(**kwargs):
        nonlocal smoke_calls
        if kwargs["purpose"] == "p0-smoke":
            smoke_calls += 1
            healthy = kwargs["policy"].read_text(encoding="utf-8") == EXECUTABLE_POLICY
            return tmp_path, {
                "task_completed": False,
                "execution_success": healthy,
                "reward": 0.0,
            }
        assert kwargs["policy"].read_text(encoding="utf-8") == EXECUTABLE_POLICY
        return tmp_path, {
            "task_completed": True,
            "execution_success": True,
            "reward": 1.0,
        }

    def fake_agent_turn(**kwargs):
        prompt = kwargs["prompt"]
        outputs = kwargs["workspace"] / "outputs"
        if "Stage-0 smoke replay" in prompt:
            (outputs / "initial_code.py").write_text(EXECUTABLE_POLICY, encoding="utf-8")
        elif "outputs/findings.md" in prompt:
            (outputs / "findings.md").write_text("findings\n", encoding="utf-8")
        else:
            raise AssertionError(prompt)

    monkeypatch.setattr(controller, "run_development_replay", fake_replay)
    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    state = {"tasks": {"apple_plate": {}}}
    controller.run_fix_development(
        Namespace(model=None), manifest, task, task_dir, library, {},
        state["tasks"]["apple_plate"], state, tmp_path / "state.json",
    )

    assert smoke_calls == 2
    assert initial.read_text(encoding="utf-8") == EXECUTABLE_POLICY


def test_evosearch_resume_reuses_generated_iteration_after_evaluator_crash(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(controller, "_EVOSEARCH_POPULATION_TURN_LIMIT", 2)
    task_dir = tmp_path / "tasks" / "apple_plate"
    development = task_dir / "development"
    development.mkdir(parents=True)
    fix = development / "fix_code.py"
    fix.write_text("get_env_observation()\nRESULT = 'fix'\n", encoding="utf-8")
    (development / "findings.md").write_text(
        "Fix findings.\n", encoding="utf-8"
    )
    library = tmp_path / "skill-library" / "working"
    library.mkdir(parents=True)
    (library / "base.md").write_text("base skill\n", encoding="utf-8")
    manifest = SimpleNamespace(
        protocol={"instruction_type": "default", "model": "gpt-5.5"},
        experiment={
            "candidates": 8,
            "max_iterations": 5,
            "success_threshold": 0.8,
        },
    )
    task = SimpleNamespace(
        task_id="apple_plate",
        task_file=ROOT / "robolab/tasks/apple_plate.py",
        development=(1,),
    )
    args = Namespace(model=None)
    state = {"tasks": {"apple_plate": {}}}
    entry = state["tasks"]["apple_plate"]
    state_path = tmp_path / "controller-state.json"
    generation_turns = 0
    diagnosis_turns = 0

    def fake_agent_turn(**kwargs):
        nonlocal generation_turns, diagnosis_turns
        prompt = kwargs["prompt"]
        outputs = kwargs["workspace"] / "outputs"
        if "Do not create candidates yet" in prompt:
            (outputs / "task_analysis.md").write_text(
                "# Initial analysis\n", encoding="utf-8"
            )
        elif "Generate exactly 8" in prompt:
            generation_turns += 1
            iteration = outputs / "iter_00"
            if generation_turns == 1:
                for offset, name in enumerate(controller._candidate_names(8)):
                    code = fix.read_text(encoding="utf-8") if offset == 0 else (
                        f"get_env_observation()\nRESULT = {offset}\n"
                    )
                    _write_iteration_candidate(iteration, name, 0, code)
                manifest_path = iteration / "candidate_A/candidate-manifest.json"
                candidate_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                candidate_manifest["candidate"] = "A"
                manifest_path.write_text(
                    json.dumps(candidate_manifest), encoding="utf-8"
                )
            else:
                assert "candidate_A candidate identity/iteration mismatch" in prompt
                manifest_path = iteration / "candidate_A/candidate-manifest.json"
                candidate_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                candidate_manifest["candidate"] = "candidate_A"
                manifest_path.write_text(
                    json.dumps(candidate_manifest), encoding="utf-8"
                )
        elif "Diagnose completed EvoSearch iteration" in prompt:
            diagnosis_turns += 1
            assert "evidence/native/iterations/iter_00/iter_summary.json" in prompt
            assert "candidate_*/candidate_result.json" in prompt
            if diagnosis_turns == 1:
                return
            analysis = outputs / "task_analysis.md"
            analysis.write_text(
                analysis.read_text(encoding="utf-8") + "\nIteration 0 diagnosis.\n",
                encoding="utf-8",
            )
        elif "Complete the EvoSearch development handoff" in prompt:
            (outputs / "findings.md").write_text(
                "EvoSearch findings.\n", encoding="utf-8"
            )
        else:
            raise AssertionError(prompt)

    evaluation_calls = 0

    def fake_evaluate(_args, _manifest, _task, iteration, _env):
        nonlocal evaluation_calls
        evaluation_calls += 1
        if evaluation_calls == 1:
            raise RuntimeError("injected evaluator crash")
        candidates = []
        for name in controller._candidate_names(8):
            candidates.append(
                {
                    "candidate": name,
                    "success_rate": 1.0,
                    "average_reward": 1.0,
                    "execution_error_count": 0,
                    "trial_count": 1,
                    "trials": [{"instance_id": 1}],
                }
            )
        summary = {
            "protocol": "aspire_evosearch_development",
            "instance_ids": [1],
            "candidate_count": 8,
            "candidates": candidates,
        }
        (iteration / "iter_summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )
        return summary

    monkeypatch.setattr(controller, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(controller, "_evaluate_evo_iteration", fake_evaluate)

    with pytest.raises(RuntimeError, match="injected evaluator crash"):
        controller.run_evosearch_development(
            args, manifest, task, task_dir, library, {}, entry, state, state_path
        )
    assert generation_turns == 2
    assert (development / "iterations/iter_00/candidate_A/code.py").is_file()

    controller.run_evosearch_development(
        args, manifest, task, task_dir, library, {}, entry, state, state_path
    )

    assert generation_turns == 2
    assert diagnosis_turns == 2
    assert json.loads(
        (development / "evosearch-progress.json").read_text(encoding="utf-8")
    )["status"] == "complete"
    assert (development / "evosearch_best_code.py").read_bytes() == fix.read_bytes()


@pytest.mark.parametrize("evolutionary_search", [False, True])
def test_fake_campaign_runs_all_controller_phases(
    monkeypatch, tmp_path, evolutionary_search
):
    manifest_path = tmp_path / "manifest.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "suite": "lift2",
                "tasks": [
                    {
                        "task_id": "apple_plate",
                        "task_file": str(ROOT / "robolab/tasks/apple_plate.py"),
                        "instances": {
                            "development": [1],
                            "validation": [2],
                            "evaluation": [3],
                        },
                    }
                ],
                "execution": {
                    "gpu_ids": [0],
                    "isaac_processes": 1,
                    "envs_per_process": 1,
                    "max_parallel_jobs": 1,
                    "timeout_seconds": 10,
                    "retries": 0,
                },
                "protocol": {
                    "fix_loop": True,
                    "evolutionary_search": evolutionary_search,
                    "model": "gpt-5.5",
                    "max_tokens": 2048,
                    "reasoning_effort": "medium",
                },
                "experiment": {
                    "fix_attempts_per_seed": 1,
                    **(
                        {
                            "candidates": 8,
                            "max_iterations": 5,
                            "success_threshold": 0.8,
                        }
                        if evolutionary_search
                        else {}
                    ),
                },
            }
        ),
        encoding="utf-8",
    )
    campaign = tmp_path / "campaign"
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"

    def fake_fix(args, manifest, task, td, library, env, entry, state, state_path):
        development = td / "development"
        initial = development / "initial_code.py"
        fix = development / "fix_code.py"
        initial.write_text(EXECUTABLE_POLICY, encoding="utf-8")
        fix.write_bytes(initial.read_bytes())
        (development / "findings.md").write_text("No promotion.\n", encoding="utf-8")
        workspace_manifest = td / "reasoning/development/inputs/workspace-manifest.json"
        workspace_manifest.parent.mkdir(parents=True)
        workspace_manifest.write_text(
            '{"tool_schema_sha256":"tools"}\n', encoding="utf-8"
        )
        seed = development / "seed_01"
        for number, purpose in enumerate(
            ("p0-initial", f"final-verification-{controller.digest(fix)}"), start=1
        ):
            attempt = seed / "attempts" / f"attempt_{number:03d}"
            run = attempt / "oracle" / "run"
            _write_native_result(
                run, initial if number == 1 else fix, 1, "aspire_fix_loop"
            )
            (attempt / "attempt-manifest.json").write_text(
                json.dumps(
                    {
                        "status": "complete",
                        "purpose": purpose,
                        "instance_id": 1,
                        "protocol": "aspire_fix_loop",
                        "policy_sha256": controller.digest(
                            initial if number == 1 else fix
                        ),
                        "outcome": {"task_completed": True},
                    }
                ),
                encoding="utf-8",
            )

    def fake_promotion(args, manifest, task, root, td, library, env, entry, state, state_path):
        payload = {
            "schema_version": 1,
            "task_id": task.task_id,
            "decisions": [{"decision": "reject", "target_skill": None}],
        }
        (td / "promotion-review.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        out = root / "promotions" / "lift2" / task.task_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "review-summary.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )
        helper = (
            ROOT
            / "policies/ASPIRE/aspire/sim/scripts/lift2/record_skill_promotion.py"
        )
        controller.run_native(
            [
                sys.executable,
                str(helper),
                "--root",
                str(root),
                "begin",
                "--suite",
                "lift2",
                "--task",
                task.task_id,
            ],
            out / "begin.log",
            env,
            timeout_seconds=10,
        )
        controller.run_native(
            [
                sys.executable,
                str(helper),
                "--root",
                str(root),
                "finish",
                "--suite",
                "lift2",
                "--task",
                task.task_id,
                "--reason",
                "fake no-op promotion",
            ],
            out / "finish.log",
            env,
            timeout_seconds=10,
        )

    def fake_evosearch(
        args, manifest, task, td, library, env, entry, state, state_path
    ):
        development = td / "development"
        fix = development / "fix_code.py"
        (development / "task_analysis.md").write_text(
            "# Development analysis\n", encoding="utf-8"
        )
        iteration = development / "iterations" / "iter_00"
        for offset, name in enumerate(controller._candidate_names(8)):
            code_text = (
                fix.read_text(encoding="utf-8")
                if offset == 0
                else f"get_env_observation()\nRESULT = {offset}\n"
            )
            _write_iteration_candidate(iteration, name, 0, code_text)
        records = controller._validate_generated_iteration(
            iteration, iteration=0, expected_count=8, fix_policy=fix
        )
        candidate_results = []
        for name in controller._candidate_names(8):
            candidate = iteration / name
            candidate_results.append(
                _write_candidate_evaluation(
                    candidate,
                    candidate / "code.py",
                    name,
                    1,
                    "aspire_evosearch_development",
                )
            )
        summary = {
            "schema_version": 1,
            "protocol": "aspire_evosearch_development",
            "instance_ids": [1],
            "candidate_count": 8,
            "ranking_rule": [
                "success_rate_desc",
                "average_reward_desc",
                "execution_error_count_asc",
                "candidate_name_asc",
            ],
            "candidates": candidate_results,
        }
        summary_path = iteration / "iter_summary.json"
        summary_path.write_text(json.dumps(summary), encoding="utf-8")
        (iteration / "iteration-manifest.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "iteration": 0,
                    "development_ids": [1],
                    "candidates": records,
                    "summary_sha256": controller.digest(summary_path),
                }
            ),
            encoding="utf-8",
        )
        best = development / "evosearch_best_code.py"
        best.write_bytes((iteration / "candidate_A/code.py").read_bytes())
        diagnostic_attempt = (
            development / "diagnostic-replay" / "attempts" / "attempt_001"
        )
        diagnostic_run = diagnostic_attempt / "run" / "oracle" / "run"
        _write_native_result(
            diagnostic_run,
            best,
            1,
            "aspire_evosearch_development",
        )
        diagnostic_manifest = diagnostic_attempt / "attempt-manifest.json"
        diagnostic_input = {
            "schema_version": 1,
            "policy": str(iteration / "candidate_A/code.py"),
            "policy_sha256": controller.digest(best),
            "source_iteration": 0,
            "source_candidate": "candidate_A",
            "instance_ids": [1],
            "protocol": "aspire_evosearch_development",
            "evaluation_mode": "diagnostic",
            "record_video": True,
        }
        diagnostic_manifest.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "status": "complete",
                    "input": diagnostic_input,
                    "evaluation_output_dir": str(diagnostic_run.resolve()),
                }
            ),
            encoding="utf-8",
        )
        selection = {
            "schema_version": 1,
            "source_iteration": 0,
            "source_candidate": "candidate_A",
            "source_sha256": controller.digest(iteration / "candidate_A/code.py"),
            "best_policy_sha256": controller.digest(best),
            "diagnostic_replay": str(
                diagnostic_manifest.relative_to(development)
            ),
            "diagnostic_replay_sha256": controller.digest(diagnostic_manifest),
            "success_rate": 1.0,
            "average_reward": 1.0,
            "stopping_reason": "success_threshold",
        }
        (development / "evosearch-selection.json").write_text(
            json.dumps(selection), encoding="utf-8"
        )
        (development / "findings.md").write_text(
            "EvoSearch development findings.\n", encoding="utf-8"
        )
        (development / "evosearch-manifest.json").write_text(
            json.dumps({**selection, "status": "complete"}), encoding="utf-8"
        )

    def fake_freeze(args, manifest, task, root, td, library, env):
        frozen_dir = td / "frozen" / "skill-library"
        shutil.copytree(library, frozen_dir)
        rows = [
            {
                "path": path.relative_to(frozen_dir).as_posix(),
                "sha256": controller.digest(path),
            }
            for path in sorted(frozen_dir.rglob("*"))
            if path.is_file()
        ]
        tree_digest = hashlib.sha256()
        for row in rows:
            tree_digest.update(row["path"].encode("utf-8"))
            tree_digest.update(b"\0")
            tree_digest.update(row["sha256"].encode("ascii"))
            tree_digest.update(b"\0")
        result = {
            "schema_version": 1,
            "frozen_directory": str(frozen_dir),
            "frozen_files": rows,
            "frozen_tree_sha256": tree_digest.hexdigest(),
            "contract_inputs": [],
            "metadata": {"task_id": task.task_id},
        }
        controller.write_json(td / "frozen/frozen-manifest.json", result)
        for path in frozen_dir.rglob("*"):
            path.chmod(0o555 if path.is_dir() else 0o444)
        frozen_dir.chmod(0o555)
        return result

    def fake_validation(args, manifest, task, root, td, env):
        sources = {"candidate_fix": td / "development" / "fix_code.py"}
        protocol = "aspire_validation"
        if manifest.protocol["evolutionary_search"]:
            sources["candidate_evosearch"] = (
                td / "development" / "evosearch_best_code.py"
            )
            protocol = "aspire_evosearch_validation"
        candidate_results = []
        for name, source in sources.items():
            candidate = td / "validation" / "candidates" / name
            candidate.mkdir(parents=True)
            code = candidate / "code.py"
            code.write_bytes(source.read_bytes())
            candidate_results.append(
                _write_candidate_evaluation(candidate, code, name, 2, protocol)
            )
        candidates_dir = td / "validation" / "candidates"
        summary = {
            "schema_version": 1,
            "protocol": protocol,
            "instance_ids": [2],
            "candidate_count": len(sources),
            "ranking_rule": [
                "success_rate_desc",
                "average_reward_desc",
                "execution_error_count_asc",
                "candidate_name_asc",
            ],
            "candidates": candidate_results,
        }
        (candidates_dir / "iter_summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )
        return candidates_dir, list(sources)

    def fake_evaluation(args, manifest, task, root, td, env, winner):
        attempt = td / "evaluation" / "seed_03" / "attempts" / "attempt_001"
        run = attempt / "run" / "oracle" / "run"
        protocol = (
            "aspire_evosearch_heldout"
            if manifest.protocol["evolutionary_search"]
            else "aspire_heldout"
        )
        _write_native_result(run, winner, 3, protocol)
        (attempt / "attempt-manifest.json").write_text(
            json.dumps(
                {
                    "status": "complete",
                    "instance_id": 3,
                    "policy_sha256": controller.digest(winner),
                    "protocol": protocol,
                }
            ),
            encoding="utf-8",
        )

    monkeypatch.setattr(controller, "run_fix_development", fake_fix)
    monkeypatch.setattr(controller, "run_evosearch_development", fake_evosearch)
    monkeypatch.setattr(controller, "run_promotion_review", fake_promotion)
    monkeypatch.setattr(controller, "freeze_library", fake_freeze)
    monkeypatch.setattr(controller, "make_validation", fake_validation)
    monkeypatch.setattr(controller, "run_evaluation", fake_evaluation)
    monkeypatch.setattr(
        controller,
        "build_preflight_report",
        lambda _args, _manifest: {
            "schema_version": 1,
            "status": "passed",
            "issues": [],
        },
    )
    argv = [
        "run_aspire_campaign.py",
        str(manifest_path),
        "--campaign-root",
        str(campaign),
        "--service-config",
        str(service_config),
    ]
    monkeypatch.setattr(sys, "argv", argv)

    assert controller.main() == 0
    state = json.loads(
        (campaign / "controller-state.json").read_text(encoding="utf-8")
    )
    assert state["status"] == "complete"
    assert state["tasks"]["apple_plate"]["status"] == "complete"
    report = json.loads(
        (campaign / "tasks/apple_plate/final-report.json").read_text(
            encoding="utf-8"
        )
    )
    assert report["evaluation"]["success_rate"] == 1.0
    assert report["evaluation"]["trial_count"] == 1
    assert {
        "lift2_api_adapter",
        "cap_trace_logger",
        "cap_runner",
        "agent_tool_registry",
        "service_contracts",
        "service_supervisor",
    } <= set(report["provenance"]["source_files"])
    loaded_task = controller.load_campaign_manifest(manifest_path).tasks[0]
    assert controller.final_report_gate(
        campaign / "tasks/apple_plate", loaded_task, evolutionary_search
    ) == []
    working_skill = campaign / "skill-library/working/README.md"
    working_before = working_skill.read_bytes()
    assert controller.promotion_gate(
        campaign,
        campaign / "tasks/apple_plate",
        loaded_task,
        campaign / "skill-library/working",
    ) == []
    working_skill.write_text("changed\n", encoding="utf-8")
    assert "working skill library differs from promotion record" in controller.promotion_gate(
        campaign,
        campaign / "tasks/apple_plate",
        loaded_task,
        campaign / "skill-library/working",
    )
    working_skill.write_bytes(working_before)
    state_before = (campaign / "controller-state.json").read_bytes()
    report_before = (campaign / "tasks/apple_plate/final-report.json").read_bytes()
    monkeypatch.setattr(sys, "argv", [*argv, "--resume"])
    assert controller.main() == 0
    assert (campaign / "controller-state.json").read_bytes() == state_before
    assert (campaign / "tasks/apple_plate/final-report.json").read_bytes() == report_before
    keyframe = Path(report["evaluation"]["seeds"][0]["keyframes"][0]["path"])
    keyframe.write_bytes(b"tampered")
    assert any(
        "artifact changed or missing" in issue
        for issue in controller.final_report_gate(
            campaign / "tasks/apple_plate", loaded_task, evolutionary_search
        )
    )
    assert controller.main() == 2
    blocked = json.loads(
        (campaign / "controller-state.json").read_text(encoding="utf-8")
    )
    assert blocked["status"] == "blocked"
    assert blocked["tasks"]["apple_plate"]["status"] == "blocked"


def test_isolated_wave_defers_promotion_to_campaign_curator(monkeypatch, tmp_path):
    root = tmp_path / "campaign"
    td = root / "tasks/task_a"
    (td / "development").mkdir(parents=True)
    (td / "development/findings.md").write_text(
        "# Findings\nReusable navigation behavior.\n", encoding="utf-8"
    )
    library = root / "skill-library/working"
    library.mkdir(parents=True)
    (library / "navigation.md").write_text("# Navigation\n", encoding="utf-8")
    monkeypatch.setattr(
        controller,
        "_agent_turn",
        lambda **_kwargs: pytest.fail("isolated wave must not run a task promotion Agent"),
    )
    payload = controller.run_promotion_review(
        SimpleNamespace(model=None),
        SimpleNamespace(
            scheduler={"skill_sharing": "isolated"},
            execution={"timeout_seconds": 30},
            protocol={"model": "test"},
        ),
        SimpleNamespace(task_id="task_a"),
        root,
        td,
        library,
        {},
        {},
        {},
        tmp_path / "state.json",
    )

    assert payload["decisions"] == []
    assert payload["disposition"] == "deferred_to_campaign_skill_curator"
    records = list(
        (root / "promotions/lift2/skill_promotions").glob("*/record.json")
    )
    assert len(records) == 1
    assert controller.promotion_gate(
        root, td, SimpleNamespace(task_id="task_a"), library
    ) == []


def _shared_fixture(tmp_path):
    d = tmp_path / 'development'
    d.mkdir()
    (d / 'initial_code.py').write_text(EXECUTABLE_POLICY)
    failed = {'task_completed': False, 'execution_success': True, 'reward': 0.0}
    p = {'stable_policy': 'initial_code.py',
         'stable_policy_sha256': controller.digest(d / 'initial_code.py'),
         'baseline_seeds': {str(s): {'outcome': dict(failed)} for s in range(1, 5)}}
    return d, p, failed


def test_shared_fix_parallel_replay_and_no_cross_policy_success_union(tmp_path):
    import threading
    d, p, failed = _shared_fixture(tmp_path)
    barrier = threading.Barrier(4)
    repairs, calls = [], []
    successes = {1: {1, 2}, 2: {3}, 3: {3, 4}}

    def repair(parent, candidate, number, outcomes):
        repairs.append((number, parent.name))
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(EXECUTABLE_POLICY + f'\n# round {number}\n')

    def replay(policy, sid, purpose):
        barrier.wait(timeout=5)  # fails if the supposed parallel batch is serial
        number = int(purpose.rsplit('-', 1)[1])
        calls.append((number, sid, controller.digest(policy)))
        ok = sid in successes[number]
        return {**failed, 'task_completed': ok, 'reward': float(ok)}

    controller._run_shared_fix_rounds(progress=p, progress_path=d/'progress.json',
        development=d, seed_ids=(1, 2, 3, 4), max_rounds=3, workers=4,
        repair=repair, replay=replay)
    assert len(repairs) == 3
    assert repairs[2][1] == 'shared_round_01.py'  # round 2 regressed, not selected
    assert len(calls) == 12
    assert all(len({h for n, _, h in calls if n == r}) == 1 for r in (1, 2, 3))
    assert sum(o['task_completed'] for o in p['best_outcomes'].values()) == 2
    assert {k for k,v in p['debug_seeds'].items() if v['status']=='resolved'} == {'3','4'}
    assert p['stable_policy'] == 'policies/shared_round_03.py'


@pytest.mark.parametrize('tamper', [False, True])
def test_shared_fix_resume_only_missing_seed_without_regeneration(tmp_path, tamper):
    d, p, failed = _shared_fixture(tmp_path)
    repairs, calls = [], []
    crash = True

    def repair(parent, candidate, number, outcomes):
        repairs.append(number)
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(EXECUTABLE_POLICY)

    def replay(policy, sid, purpose):
        calls.append(sid)
        if crash and sid == 2:
            raise RuntimeError('injected simulator infrastructure failure')
        return {**failed, 'task_completed': True, 'reward': 1.0}

    kwargs = dict(progress=p, progress_path=d/'progress.json', development=d,
                  seed_ids=(1,2,3,4), max_rounds=3, workers=4, repair=repair, replay=replay)
    with pytest.raises(RuntimeError, match='replay incomplete'):
        controller._run_shared_fix_rounds(**kwargs)
    assert set(p['shared_rounds']['round_01']['outcomes']) == {'1','3','4'}
    crash = False
    kwargs['progress'] = json.loads((d/'progress.json').read_text())
    if tamper:
        (d/'policies/shared_round_01.py').write_text(EXECUTABLE_POLICY+'\n# changed\n')
        with pytest.raises(RuntimeError, match='candidate changed'):
            controller._run_shared_fix_rounds(**kwargs)
    else:
        controller._run_shared_fix_rounds(**kwargs)
        assert calls.count(2) == 2 and len(calls) == 5
        assert len(kwargs['progress']['shared_rounds']) == 1  # early stop at 4/4
    assert repairs == [1]


def test_shared_fix_timeout_is_recorded_without_aborting_other_seeds(tmp_path):
    d, p, failed = _shared_fixture(tmp_path)
    def repair(parent, candidate, number, outcomes):
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(EXECUTABLE_POLICY)
    def replay(policy, sid, purpose):
        if sid == 2:
            return {**failed, 'execution_success': False, 'terminal_status': 'policy_timeout'}
        return {**failed, 'task_completed': True, 'reward': 1.0}
    controller._run_shared_fix_rounds(progress=p, progress_path=d/'progress.json',
        development=d, seed_ids=(1,2,3,4), max_rounds=1, workers=4, repair=repair, replay=replay)
    assert len(p['shared_rounds']['round_01']['outcomes']) == 4
    assert p['debug_seeds']['2']['status'] == 'blocked'
    assert p['best_score'][0] == 3


def test_shared_fix_full_controller_freezes_measured_policy_and_reuses_replays(monkeypatch, tmp_path):
    td = tmp_path/'tasks/apple_plate'
    d = td/'development'
    d.mkdir(parents=True)
    (d/'initial_code.py').write_text(EXECUTABLE_POLICY)
    library = tmp_path/'skill-library/working'
    library.mkdir(parents=True)
    (library/'base.md').write_text('skill\n')
    manifest = SimpleNamespace(protocol={'instruction_type':'default','model':'gpt-5.5'},
        experiment={'fix_attempts_per_seed':3,'fix_strategy':'shared_batch','fix_rounds':3},
        execution={'isaac_processes':4})
    task = SimpleNamespace(task_id='apple_plate', task_file=ROOT/'robolab/tasks/apple_plate.py',
                           development=(1,2,3,4))
    state = {'tasks': {'apple_plate': {}}}
    repairs, actual_replays, cache = [], [], {}
    def agent(**kw):
        prompt=kw['prompt']; out=kw['workspace']/'outputs'
        if 'Shared Fix round' in prompt:
            summary=json.loads((out/'shared_fix_summary.json').read_text())
            assert len(summary['seeds']) == 4
            repairs.append(prompt)
            (out/'revisions/shared_round_01.py').write_text(EXECUTABLE_POLICY+'\n# shared repair\n')
        elif 'outputs/findings.md' in prompt:
            summary = json.loads((out/'shared_fix_summary.json').read_text())
            assert summary['phase'] == 'verified'
            assert summary['previous_rounds']['round_01']['status'] == 'complete'
            assert sum(row['task_completed'] for row in summary['baseline_seeds']) == 1
            assert sum(row['task_completed'] for row in summary['seeds']) == 4
            assert summary['final_verification']['status'] == 'complete'
            assert summary['parent_policy_sha256'] == controller.digest(d/'fix_code.py')
            (out/'findings.md').write_text('findings\n')
        else:
            raise AssertionError('unexpected synthesis/new code request: '+prompt)
    def replay(**kw):
        key=(kw['purpose'],kw['instance_id'],controller.digest(kw['policy']))
        if key not in cache:
            actual_replays.append(key)
            success=kw['purpose'].startswith('shared-round') or kw['instance_id']==2
            cache[key]=(tmp_path,{'task_completed':success,'execution_success':True,'reward':float(success)})
        return cache[key]
    monkeypatch.setattr(controller,'_agent_turn',agent)
    monkeypatch.setattr(controller,'run_development_replay',replay)
    args=(Namespace(model=None),manifest,task,td,library,{},state['tasks']['apple_plate'],state,tmp_path/'state.json')
    controller.run_fix_development(*args)
    assert len(repairs)==1
    shared=[x for x in actual_replays if x[0].startswith('shared-round')]
    assert {x[1] for x in shared}=={1,2,3,4} and len(shared)==4
    assert not any(x[0].startswith('final-verification') for x in actual_replays)
    assert (d/'fix_code.py').read_bytes()==(d/'policies/shared_round_01.py').read_bytes()
    saved=json.loads((d/'fix-loop-manifest.json').read_text())
    assert saved['verification_purpose']=='shared-round-01'
    controller.run_fix_development(*args)
    assert len(repairs)==1
    manifest.experiment['fix_strategy']='per_seed'
    with pytest.raises(RuntimeError,match='strategy changed'):
        controller.run_fix_development(*args)


def test_simulation_workers_pin_distinct_physical_gpus(monkeypatch, tmp_path):
    captured, cleanup = [], []
    def spawn(command, **kwargs):
        captured.append(kwargs['env']['CUDA_VISIBLE_DEVICES'])
        return SimpleNamespace(pid=123, poll=lambda: 0)
    monkeypatch.setattr(controller.subprocess, 'Popen', spawn)
    monkeypatch.setattr(controller.atexit, 'register', cleanup.append)
    manifest=SimpleNamespace(execution={'gpu_ids':[0,1,2,5]},
        scheduler={'backend':'sqlite','queue_path':str(tmp_path/'queue.db')})
    for index in range(4):
        controller._start_simulation_worker(manifest,tmp_path,{'CUDA_VISIBLE_DEVICES':'0,1,2,5'},worker_index=index)
    assert captured==['0','1','2','5']
    for close in cleanup:close()


def test_shared_fix_all_success_baseline_needs_no_repair(tmp_path):
    d,p,failed=_shared_fixture(tmp_path)
    for row in p['baseline_seeds'].values():
        row['outcome'].update(task_completed=True,reward=1.0)
    def forbidden(*args):raise AssertionError('already solved baseline must not run a repair')
    controller._run_shared_fix_rounds(progress=p,progress_path=d/'progress.json',
        development=d,seed_ids=(1,2,3,4),max_rounds=3,workers=4,repair=forbidden,replay=forbidden)
    assert p['stable_policy']=='initial_code.py'
    assert p['best_replay_purpose']=='p0-initial'
    assert p['shared_rounds']=={}


@pytest.mark.parametrize('purpose', ['shared-round-02', 'heldout-evaluation'])
def test_shared_fix_gate_requires_actual_selected_policy_replay(monkeypatch,tmp_path,purpose):
    td=tmp_path/'task';d=td/'development';d.mkdir(parents=True)
    for name in ['initial_code.py','fix_code.py']:(d/name).write_text(EXECUTABLE_POLICY)
    (d/'findings.md').write_text('findings')
    (d/'fix-loop-manifest.json').write_text(json.dumps({
        'strategy':controller.SHARED_FIX_STRATEGY,'verification_purpose':purpose}))
    task=SimpleNamespace(task_id='apple_plate',task_file=ROOT/'robolab/tasks/apple_plate.py',development=(1,2,3,4))
    queries=[]
    def replay_lookup(seed_dir,**kw):
        queries.append(kw)
        return None  # journal alone cannot fabricate successful replay evidence
    monkeypatch.setattr(controller,'_completed_replay',replay_lookup)
    issues=controller.fix_loop_development_gate(td,task,check_findings_provenance=False)
    if purpose=='shared-round-02':
        assert sum('missing final fix_code.py verification' in x for x in issues)==4
        selected=[q for q in queries if q['purpose']==purpose]
        assert len(selected)==4
        assert all(q['policy_sha256']==controller.digest(d/'fix_code.py') for q in selected)
    else:
        assert any('invalid shared Fix verification purpose' in x for x in issues)
        assert all(q['purpose']=='p0-initial' for q in queries)


def test_fix_timeout_hint_points_to_current_attempt_not_stage0(tmp_path):
    attempt=tmp_path/'evidence/seed_02/attempts/attempt_007'
    evidence=attempt/'oracle/run/agent_evidence';evidence.mkdir(parents=True)
    (attempt/'terminal_status.json').write_text('{"status":"policy_timeout"}')
    (evidence/'trace.json').write_text('{}')
    hint=controller._fix_evidence_hint(tmp_path,2,{'outcome':{
        'terminal_artifact':'/controller/development/seed_02/attempts/attempt_007/terminal_status.json'}})
    assert 'evidence/seed_02/attempts/attempt_007/terminal_status.json' in hint
    assert 'evidence/seed_02/attempts/attempt_007/oracle/run/agent_evidence/trace.json' in hint
    assert '/controller' not in hint


def test_shared_fix_resume_after_atomic_archive_does_not_regenerate(tmp_path):
    d,p,failed=_shared_fixture(tmp_path)
    repairs=[]
    def repair(parent,candidate,number,outcomes):
        repairs.append(number)
        candidate.parent.mkdir(exist_ok=True)
        candidate.write_text(EXECUTABLE_POLICY)
        raise KeyboardInterrupt('crash after validated archive publish')
    def replay(policy,sid,purpose):
        return {**failed,'task_completed':True,'reward':1.0}
    kwargs=dict(progress=p,progress_path=d/'progress.json',development=d,
                seed_ids=(1,2,3,4),max_rounds=3,workers=4,repair=repair,replay=replay)
    with pytest.raises(KeyboardInterrupt):controller._run_shared_fix_rounds(**kwargs)
    kwargs['progress']=json.loads((d/'progress.json').read_text())
    controller._run_shared_fix_rounds(**kwargs)
    assert repairs==[1]
    assert kwargs['progress']['best_score'][0]==4


def test_report_stage_deadline_is_shared_by_retries_and_resume(monkeypatch):
    entry = {}
    env = {'ASPIRE_REPORT_STAGE_LIMITS': '{"blocked-report": 600, "findings-analysis": 900}'}
    monkeypatch.setattr(controller.time, 'time', lambda: 1000)
    first = controller._report_stage_deadline(entry, env, 'blocked-report')
    assert first['deadline_epoch'] == 1480
    monkeypatch.setattr(controller.time, 'time', lambda: 1700)
    resumed = json.loads(json.dumps(entry))
    assert controller._report_stage_deadline(resumed, env, 'blocked-report')['deadline_epoch'] == 1480
    assert controller._report_stage_deadline(resumed, env, 'fix-development')['limit_seconds'] == 480
    assert controller._report_stage_deadline(resumed, env, 'findings-analysis')['deadline_epoch'] == 2180
    with pytest.raises(RuntimeError, match='budget changed'):
        controller._report_stage_deadline(entry, {'ASPIRE_REPORT_STAGE_LIMITS': '{"blocked-report": 400}'}, 'blocked-report')


def test_stop_after_fix_never_enters_evolution(monkeypatch, tmp_path):
    from types import SimpleNamespace
    calls = []
    monkeypatch.setattr(controller, 'run_fix_development', lambda *a: calls.append('fix'))
    monkeypatch.setattr(controller, 'fix_loop_development_gate', lambda *a, **k: [])
    monkeypatch.setattr(controller, 'run_evosearch_development', lambda *a: calls.append('evo'))
    controller._run_development_phases(None, SimpleNamespace(protocol={'evolutionary_search': True}), None,
        tmp_path, tmp_path, {'ASPIRE_STOP_AFTER_FIX': '1'}, {}, {}, tmp_path/'state.json')
    assert calls == ['fix']


def test_old_analysis_failure_does_not_consume_new_recovery_budget(tmp_path):
    root = tmp_path / 'agent-invocations/evosearch-analysis'
    for turn, status in [(2, 'failed'), (3, 'complete')]:
        p = root / f'turn_{turn:03d}' / 'invocation.json'
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({'schema_version': 3, 'role': 'evosearch-analysis',
            'turn': turn, 'status': status, 'agent_result': {'terminal_reason': 'timeout' if turn == 2 else 'completed',
            'usage': {'output_tokens': 10}}, 'max_output_tokens': 100}))
    session = {'turns': 3, 'status': 'complete'}
    entry = {'agent_sessions': {'evosearch-actor': session}}
    assert controller.recover_finished_agent_invocations(tmp_path, entry, 100) == []
    assert session.get('recovery_attempts', 0) == 0
    failed = json.loads((root/'turn_002/invocation.json').read_text())
    assert failed['superseded_by'].endswith('turn_003/invocation.json')
    assert controller.agent_invocation_gate(tmp_path, 100) == []


def test_formal_analysis_deadlines_are_per_iteration_and_phase(monkeypatch):
    monkeypatch.setattr(controller.time, "time", lambda: 1000)
    entry = {}
    env = {"ASPIRE_REPORT_STAGE_LIMITS": '{"evosearch-analysis":1200,"findings-analysis":900}'}
    stage = "evosearch-analysis:iter-00:initial"
    assert controller._report_stage_deadline(entry, env, stage)["deadline_epoch"] == 1480
    assert controller._report_stage_deadline(entry, env, "findings-analysis")["limit_seconds"] == 480
    monkeypatch.setattr(controller.time, "time", lambda: 2000)
    assert controller._report_stage_deadline(entry, env, stage)["deadline_epoch"] == 1480
    for stage in ("evosearch-analysis:iter-00:post-replay", "evosearch-analysis:iter-01:initial"):
        assert controller._report_stage_deadline(entry, env, stage)["deadline_epoch"] == 2480


def test_diagnostic_replays_parallel_frozen_and_validated(monkeypatch, tmp_path):
    import threading
    barrier = threading.Barrier(4)
    calls = []
    def replay(**kw):
        calls.append((kw["policy"].parent.name, kw["instance_id"]))
        barrier.wait(timeout=5)
        attempt = tmp_path / (kw["policy"].parent.name + "-attempt")
        attempt.mkdir(exist_ok=True)
        (attempt / "trace.json").write_text("{}")
        return attempt, {"task_completed": False}
    monkeypatch.setattr(controller, "run_development_replay", replay)
    request = tmp_path / "requests.json"
    payload = {"schema_version": 1, "requests": [
        {"candidate": "candidate_"+c, "seed": 1, "reason": "inspect"} for c in "ABCD"]}
    request.write_text(json.dumps(payload))
    kwargs = dict(args=Namespace(), manifest=SimpleNamespace(execution={"isaac_processes":4}, experiment={"candidates":8}),
                  task=SimpleNamespace(development=(1,2,3,4)), td=tmp_path, env={}, iteration=0,
                  iteration_dir=tmp_path/"iteration", request_path=request)
    result = controller._run_requested_evosearch_replays(**kwargs)
    assert len(result) == 4 and set(calls) == {(f"candidate_{c}",1) for c in "ABCD"}
    request.write_text(json.dumps({"schema_version":1,"requests":[]}))
    assert len(controller._run_requested_evosearch_replays(**kwargs)) == 4
    # Entire request is validated before starting any replay, including the cap.
    kwargs["iteration_dir"] = tmp_path/"invalid"
    payload["requests"].append({"candidate":"candidate_E", "seed":1,"reason":"extra"})
    request.write_text(json.dumps(payload)); calls.clear()
    with pytest.raises(RuntimeError, match="maximum is 4"):
        controller._run_requested_evosearch_replays(**kwargs, max_requests=99)
    assert calls == []
    payload["requests"] = payload["requests"][:3] + [{"candidate":"candidate_D","seed":99,"reason":"invalid"}]
    request.write_text(json.dumps(payload))
    with pytest.raises(RuntimeError, match="invalid EvoSearch replay seed"):
        controller._run_requested_evosearch_replays(**kwargs)
    assert calls == []


def test_concurrent_replays_same_seed_have_unique_attempts(monkeypatch, tmp_path):
    import concurrent.futures
    import threading
    barrier = threading.Barrier(4)
    policies = []
    for i in range(4):
        policy = tmp_path / f"policy{i}.py"
        policy.write_text(f"RESULT = {i}\n")
        policies.append(policy)
    def fake_run(command, log, env, **kw):
        barrier.wait(timeout=5)
        policy = Path(command[command.index("--replay-code")+1])
        _write_native_result(log.parent/"oracle/run", policy, 1, "aspire_fix_loop")
    monkeypatch.setattr(controller, "run_simulation_native", fake_run)
    def execute(i):
        return controller.run_development_replay(
            args=Namespace(service_config=tmp_path/"services.yaml"),
            manifest=SimpleNamespace(execution={"retries":0,"timeout_seconds":1800,"seed_timeout_seconds":300}),
            task=SimpleNamespace(task_file=tmp_path/"task.py", seed_file=None),
            td=tmp_path, env={}, policy=policies[i], instance_id=1, purpose=f"candidate-{i}")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(execute, range(4)))
    assert len({str(attempt) for attempt, _ in results}) == 4
    for attempt, outcome in results:
        assert outcome["task_completed"] is True
        assert json.loads((attempt/"attempt-manifest.json").read_text())["status"] == "complete"


@pytest.mark.parametrize("stage", ["evosearch-findings", "promotion-review", "skill-curator"])
def test_final_analysis_budget_includes_corrections_and_resume(monkeypatch, stage):
    monkeypatch.setattr(controller.time, "time", lambda: 1000)
    entry = {}
    env = {"ASPIRE_REPORT_STAGE_LIMITS": json.dumps({stage: 1200})}
    first = controller._report_stage_deadline(entry, env, stage)
    cap = 600 if stage == "evosearch-findings" else 900
    assert first["limit_seconds"] == cap
    assert first["deadline_epoch"] == 1000 + cap
    monkeypatch.setattr(controller.time, "time", lambda: 1800)
    resumed = json.loads(json.dumps(entry))
    assert controller._report_stage_deadline(resumed, env, stage)["deadline_epoch"] == 1000 + cap
    monkeypatch.setattr(controller.time, "time", lambda: 2100)
    assert controller._report_stage_deadline(resumed, env, stage)["deadline_epoch"] == 1000 + cap


def test_coding_budgets_are_independent_and_corrections_cannot_reset(monkeypatch):
    monkeypatch.setattr(controller.time, "time", lambda: 1000)
    entry = {}
    initial = controller._report_stage_deadline(entry, {}, "fix-development:initial")
    assert controller._agent_invocation_deadline(initial) == 1480
    monkeypatch.setattr(controller.time, "time", lambda: 1100)
    assert controller._agent_invocation_deadline(initial) == 1400
    monkeypatch.setattr(controller.time, "time", lambda: 1350)
    assert controller._agent_invocation_deadline(initial) == 1400
    round1 = controller._report_stage_deadline(entry, {}, "fix-development:shared-round-01")
    assert controller._agent_invocation_deadline(round1) == 1830
    generation = controller._report_stage_deadline(entry, {}, "evosearch-generation:iter-00")
    assert controller._agent_invocation_deadline(generation) == 1950
    monkeypatch.setattr(controller.time, "time", lambda: 2200)
    resumed = json.loads(json.dumps(generation))
    assert controller._agent_invocation_deadline(resumed) == 1950
    assert controller._report_stage_deadline(entry, {}, "evosearch-generation:iter-01")["deadline_epoch"] == 2800


@pytest.mark.parametrize("stage", [
    "fix-development:initial", "fix-development:shared-round-01",
    "evosearch-generation:iter-00", "evosearch-analysis:iter-00:initial",
    "evosearch-analysis:iter-00:post-replay", "findings-analysis",
    "evosearch-findings", "promotion-review",
])
def test_expired_stage_cannot_call_any_agent_even_after_resume(monkeypatch, tmp_path, stage):
    def forbidden(*args, **kwargs):
        raise AssertionError("Expired stage must never start or resume an Agent")
    monkeypatch.setattr(controller, "run_deepseek_harness_agent", forbidden)
    monkeypatch.setattr(controller, "run_openai_workspace_agent", forbidden)
    monkeypatch.setattr(controller, "run_codex_cli_agent", forbidden)
    monkeypatch.setattr(controller.time, "time", lambda: 1000)
    entry = {}
    record = controller._report_stage_deadline(entry, {}, stage)
    deadline = record["deadline_epoch"]
    monkeypatch.setattr(controller.time, "time", lambda: deadline + 1)
    entry = json.loads(json.dumps(entry))  # Restarted controller reads persisted state.
    state = {"tasks": {"task": entry}}
    artifact = tmp_path / "existing.py"
    artifact.write_text("RESULT = True\n")
    for _ in range(3):
        controller._agent_turn(
            prompt="Finish outputs", role=stage.split(":")[0], report_stage=stage,
            log=tmp_path/"agent.log", workspace=tmp_path, model="test",
            manifest=SimpleNamespace(protocol={}, execution={}), env={}, entry=entry,
            state=state, state_path=tmp_path/"state.json")
    assert artifact.read_text() == "RESULT = True\n"
    assert entry["report_stage_deadlines"][stage]["deadline_epoch"] == deadline
    assert entry["report_stage_deadlines"][stage]["status"] == "deadline_reached"
    assert not (tmp_path/"agent-invocations").exists()


def test_expired_correction_budget_cannot_use_remaining_parent_budget(monkeypatch, tmp_path):
    monkeypatch.setattr(controller.time, "time", lambda: 1000)
    entry = {}
    stage = "evosearch-generation:iter-00"
    record = controller._report_stage_deadline(entry, {}, stage)
    controller._agent_invocation_deadline(record)
    monkeypatch.setattr(controller.time, "time", lambda: 1050)
    assert controller._agent_invocation_deadline(record) == 1350
    monkeypatch.setattr(controller.time, "time", lambda: 1351)
    def forbidden(*a, **k):
        raise AssertionError("Correction budget expired even though stage has time left")
    monkeypatch.setattr(controller, "run_deepseek_harness_agent", forbidden)
    monkeypatch.setattr(controller, "run_openai_workspace_agent", forbidden)
    monkeypatch.setattr(controller, "run_codex_cli_agent", forbidden)
    controller._agent_turn(prompt="resume", role="evosearch-generation", report_stage=stage,
        log=tmp_path/"agent.log", workspace=tmp_path, model="test",
        manifest=SimpleNamespace(protocol={}, execution={}), env={}, entry=entry,
        state={"entry":entry}, state_path=tmp_path/"state.json")
    assert record["status"] == "deadline_reached"


def test_finalization_token_bound_is_auditable_and_not_measured():
    payload={'usage':{'output_tokens':None},'finalization':{'triggered':True},
        'output_tokens_upper_bound':20500,
        'api_calls':[{'purpose':'agent','finalization_interrupted':True,'max_tokens':20480,'usage':{}},
                     {'purpose':'agent','usage':{'outputTokens':20}}]}
    metadata=controller._agent_result_metadata(payload,65536)
    assert metadata['usage_status']=='bounded'
    assert metadata['budget_status']=='within_budget'
    assert metadata['agent_result']['usage']['output_tokens'] is None
    assert controller._agent_result_metadata(payload,20480)['budget_status']=='exceeded'
    payload['output_tokens_upper_bound']=20
    assert controller._agent_result_metadata(payload,65536)['budget_status']=='unverifiable'
    payload['output_tokens_upper_bound']=20500
    payload['api_calls'][0]['finalization_interrupted']=False
    assert controller._agent_result_metadata(payload,65536)['usage_status']=='unavailable'


def test_recovery_extension_starts_only_at_invocation_and_cannot_repeat(monkeypatch):
    stage = 'evosearch-generation:iter-01'
    monkeypatch.setattr(controller.time, 'time', lambda: 1000)
    entry = {}
    record = controller._report_stage_deadline(entry, {}, stage)
    controller._agent_invocation_deadline(record)
    monkeypatch.setattr(controller.time, 'time', lambda: 1700)
    controller.schedule_stage_recovery(entry, stage, seconds=600, authorization='operator-001')
    assert record['deadline_epoch'] == 1600
    monkeypatch.setattr(controller.time, 'time', lambda: 9000)  # slow preflight/offline pause
    resumed = json.loads(json.dumps(entry))
    record = controller._report_stage_deadline(resumed, {}, stage)
    assert record['deadline_epoch'] == 1600
    controller._activate_stage_recovery(record)
    assert controller._agent_invocation_deadline(record) == 9600
    assert record['recovery_extension']['previous_deadline_epoch'] == 1600
    monkeypatch.setattr(controller.time, 'time', lambda: 9700)
    controller.schedule_stage_recovery(resumed, stage, seconds=600, authorization='operator-001')
    controller._activate_stage_recovery(record)
    assert record['deadline_epoch'] == 9600
    with pytest.raises(RuntimeError, match='already has'):
        controller.schedule_stage_recovery(resumed, stage, seconds=600, authorization='operator-002')


def test_recovery_request_file_only_applies_to_named_task(monkeypatch, tmp_path):
    monkeypatch.setattr(controller.time, 'time', lambda: 1000)
    entry = {'report_stage_deadlines': {'evosearch-generation:iter-01':
        {'deadline_epoch': 900, 'limit_seconds':600}}}
    request = tmp_path/'request.json'
    request.write_text(json.dumps({'schema_version':1, 'requests':[
        {'task_id':'banana', 'stage':'evosearch-generation:iter-01',
         'seconds':600, 'authorization':'operator-001'}]}))
    env = {'ASPIRE_STAGE_RECOVERY_REQUEST_FILE':str(request)}
    controller._load_stage_recovery_requests(entry, 'apple', env)
    assert 'recovery_extension' not in entry['report_stage_deadlines']['evosearch-generation:iter-01']
    controller._load_stage_recovery_requests(entry, 'banana', env)
    assert entry['report_stage_deadlines']['evosearch-generation:iter-01']['recovery_extension']['status'] == 'pending'


def test_no_progress_preserves_harness_identity_and_aliases():
    session = {'session_id':'bound-id', 'turns':4, 'started_once':True}
    entry = {'agent_sessions': {'evosearch-actor':session,
                               'evosearch-generation':dict(session)}}
    action = controller._handle_generation_no_progress(entry, {'ASPIRE_AGENT_PROVIDER':'deepseek_harness'})
    assert action == 'retained_persistent_session'
    assert session == {'session_id':'bound-id', 'turns':4, 'started_once':True}
    assert entry['agent_sessions']['evosearch-generation'] is session


def test_binding_failure_does_not_consume_pending_extension(monkeypatch, tmp_path):
    stage = 'evosearch-generation:iter-01'
    record = {'deadline_epoch': 10, 'limit_seconds':600,
              'recovery_extension':{'status':'pending','seconds':600,'authorization':'operator'}}
    entry = {'report_stage_deadlines':{stage:record},
             'agent_sessions':{'evosearch-actor':{'session_id':'wrong', 'turns':3}}}
    binding = tmp_path/'agent-session-history/evosearch-actor/harness/binding.json'
    binding.parent.mkdir(parents=True)
    binding.write_text(json.dumps({'workspace':str(tmp_path), 'session_id':'bound',
                                   'model':'test','endpoint':'http://localhost'}))
    with pytest.raises(RuntimeError, match='before stage budget activation'):
        controller._agent_turn(prompt='resume', role='evosearch-generation', report_stage=stage,
            log=tmp_path/'agent.log', workspace=tmp_path, model='test',
            manifest=SimpleNamespace(protocol={},execution={}),
            env={'ASPIRE_AGENT_PROVIDER':'deepseek_harness','HARNESS_BASE_URL':'http://localhost'},
            entry=entry, state={'entry':entry},state_path=tmp_path/'state.json')
    assert record['recovery_extension']['status'] == 'pending'
    assert record['deadline_epoch'] == 10


def _complete_findings_text():
    return '\n'.join(f'## {heading}\nMeasured evidence supports this conclusion; uncertainties remain.\n'
        for heading in ['Iteration leaderboards', 'Stopping reason', 'Winning hypothesis',
                        'Differences from Fix', 'Eliminated failures', 'Limitations',
                        'Reusable public-API patterns', 'Skill promotion'])


@pytest.mark.parametrize('bad', [
    '# Findings (draft v2)\n', '## Limitations\n(placeholder)\n',
    '## Limitations\nTODO\n', '## Limitations\n',
])
def test_findings_rejects_unfinished_content_even_with_valid_other_sections(bad):
    text = _complete_findings_text() + '\n' + bad
    assert controller._findings_content_issues(text, 'evosearch-findings')


def test_findings_requires_topics_but_accepts_explicit_unknowns():
    text = _complete_findings_text()
    assert controller._findings_content_issues(text, 'evosearch-findings') == []
    assert controller._findings_content_issues('Evidence exists, but no substantive sections.', 'evosearch-findings')
    assert controller._findings_content_issues(text.replace('Measured evidence supports this conclusion; uncertainties remain.',
        'Unknown: evidence does not isolate this cause.'), 'evosearch-findings') == []


def test_report_publication_and_resume_reject_draft_with_valid_evidence(tmp_path):
    td = tmp_path/'task'
    workspace = td/'reasoning/evosearch'
    evidence = workspace/'evidence/native/result.json'
    evidence.parent.mkdir(parents=True)
    evidence.write_text('{"success": false}')
    inputs = workspace/'inputs/workspace-manifest.json'
    inputs.parent.mkdir()
    inputs.write_text('{}')
    invocation = td/'development/agent-invocations/evosearch-findings/turn_001/invocation.json'
    invocation.parent.mkdir(parents=True)
    invocation.write_text('{"status":"complete"}')
    (td/'development/evosearch-progress.json').write_text('{}')
    findings = td/'development/findings.md'
    good = _complete_findings_text() + '\nSee evidence/native/result.json.\n'
    findings.write_text(good)
    provenance = controller._write_findings_provenance(td,workspace,findings,role='evosearch-findings')
    gate = lambda: controller._findings_provenance_gate(td,findings,
        expected_roles={'evosearch-findings'},expected_workspace='reasoning/evosearch')
    assert gate() == []
    findings.write_text(good + '\n## Open questions\n(placeholder)\n')
    with pytest.raises(RuntimeError, match='placeholder'):
        controller._write_findings_provenance(td,workspace,findings,role='evosearch-findings')
    # Even a legacy certificate with matching hashes must not bless a draft on resume.
    payload = json.loads(provenance.read_text())
    payload['findings_sha256'] = controller.digest(findings)
    provenance.write_text(json.dumps(payload))
    assert any('placeholder' in issue for issue in gate())


def test_expired_generation_stops_without_empty_recovery_turns(monkeypatch, tmp_path):
    td = tmp_path/'tasks/apple_plate'
    development = td/'development'
    development.mkdir(parents=True)
    (development/'fix_code.py').write_text(EXECUTABLE_POLICY)
    (development/'findings.md').write_text('Fix findings.')
    library = tmp_path/'library'
    library.mkdir()
    (library/'base.md').write_text('skill')
    manifest = SimpleNamespace(protocol={'instruction_type':'default','model':'test'},
        experiment={'candidates':8,'max_iterations':3,'success_threshold':0.8})
    task = SimpleNamespace(task_id='apple_plate',task_file=ROOT/'robolab/tasks/apple_plate.py',development=(1,))
    entry = {'report_stage_deadlines': {'evosearch-generation:iter-00':
        {'deadline_epoch':0,'limit_seconds':600}}}
    calls = []
    def agent(**kw):
        calls.append(kw['role'])
        assert kw['role'] == 'evosearch-analysis'
        (kw['workspace']/'outputs/task_analysis.md').write_text('initial analysis')
    monkeypatch.setattr(controller,'_agent_turn',agent)
    with pytest.raises(RuntimeError,match='generation stage deadline exhausted'):
        controller.run_evosearch_development(Namespace(model=None),manifest,task,td,library,
            {},entry,{'tasks':{'apple_plate':entry}},tmp_path/'state.json')
    assert calls == ['evosearch-analysis']
    progress = json.loads((development/'evosearch-progress.json').read_text())
    blocked = progress['iterations']['0']
    assert blocked['status'] == 'blocked'
    assert len(blocked['missing_candidates']) == 8


def test_generation_resume_uses_remaining_budget_without_granting_more(monkeypatch):
    monkeypatch.setattr(controller.time,'time',lambda:1000)
    record = {'deadline_epoch':1100,'limit_seconds':600,
              'recovery_extension':{'status':'active','seconds':600}}
    entry = {'report_stage_deadlines':{'evosearch-generation:iter-01':record}}
    assert controller._generation_recovery_available(entry)
    record['correction_deadline_epoch'] = 999
    assert not controller._generation_recovery_available(entry)
    record['recovery_extension']['status'] = 'pending'
    assert controller._generation_recovery_available(entry)
    assert record['deadline_epoch'] == 1100


@pytest.mark.parametrize('stage,seconds', [
    ('findings-analysis',300),('evosearch-analysis:initial',300),
    ('evosearch-analysis:iter-00:initial',480),('evosearch-analysis:iter-03:post-replay',300),
    ('evosearch-findings',480),('promotion-review',480),('skill-curator:completion_24',480),
    ('evosearch-generation:iter-00',600),('fix-development:shared-round-01',480),
])
def test_manifest_limits_control_stage_deadline_and_resume(monkeypatch,stage,seconds):
    monkeypatch.setattr(controller.time,'time',lambda:1000)
    manifest=SimpleNamespace(protocol={'agent_timeouts':{
        'findings-analysis':300,'evosearch-analysis':480,'evosearch-analysis:initial':300,
        'evosearch-analysis:post-replay':300,'evosearch-findings':480,
        'promotion-review':480,'skill-curator':480,'evosearch-generation':600,'fix-development':480}})
    entry={}
    record=controller._report_stage_deadline(entry,{},stage,manifest)
    assert record['limit_seconds']==seconds and record['deadline_epoch']==1000+seconds
    monkeypatch.setattr(controller.time,'time',lambda:1200)
    assert controller._report_stage_deadline(entry,{},stage,manifest)['deadline_epoch']==1000+seconds


def test_declining_diagnostic_batch_cannot_append_requests_later(monkeypatch,tmp_path):
    def forbidden(**kw):raise AssertionError('No diagnostic replay was authorized')
    monkeypatch.setattr(controller,'run_development_replay',forbidden)
    request=tmp_path/'request.json'
    args=dict(args=Namespace(),manifest=SimpleNamespace(execution={'isaac_processes':4},experiment={'candidates':8}),
              task=SimpleNamespace(development=(1,2,3,4)),td=tmp_path,env={},iteration=0,
              iteration_dir=tmp_path/'iter',request_path=request)
    assert controller._run_requested_evosearch_replays(**args)==[]
    request.write_text(json.dumps({'schema_version':1,'requests':[
        {'candidate':'candidate_A','seed':1,'reason':'late request'}]}))
    assert controller._run_requested_evosearch_replays(**args)==[]
    assert json.loads((tmp_path/'iter/diagnostic_replays/requests.json').read_text())['requests']==[]


def test_shorter_manifest_timeout_reaches_actual_agent_invocation(monkeypatch,tmp_path):
    captured=[]
    payload={'is_error':False,'terminal_reason':'completed','result':'done',
             'usage':{'input_tokens':1,'output_tokens':1}}
    def agent(**kw):
        captured.append(kw)
        kw['response_path'].write_text(json.dumps(payload))
        return 0,payload
    monkeypatch.setattr(controller,'run_openai_workspace_agent',agent)
    monkeypatch.setattr(controller.time,'time',lambda:1000)
    entry={}
    controller._agent_turn(prompt='Write findings',role='findings-analysis',
        log=tmp_path/'agent.log',workspace=tmp_path,model='test',
        manifest=SimpleNamespace(protocol={'max_tokens':100,'reasoning_effort':'low',
            'agent_timeouts':{'findings-analysis':300}},execution={'timeout_seconds':14400}),
        env={'ASPIRE_AGENT_PROVIDER':'openai_responses'},entry=entry,
        state={'tasks':{'task':entry}},state_path=tmp_path/'state.json')
    assert captured[0]['timeout_seconds']==300
    assert captured[0]['environment']['ASPIRE_REPORT_DEADLINE_EPOCH']=='1300'
    assert captured[0]['environment']['HARNESS_STAGE_LIMIT_SECONDS']=='300'


def test_queued_worker_shutdown_survives_abandoned_manifest(tmp_path):
    (tmp_path / "terminal_status.json").write_text(json.dumps({
        "status": "infrastructure_failed",
        "error": "simulation worker reported stopped while job was queued"}))
    assert controller._development_attempt_lifecycle_error(tmp_path, {
        "status": "abandoned", "error": "expected one benchmark_results.json, found 0"
    }) == "simulation worker reported stopped while job was queued"
    (tmp_path / "terminal_status.json").write_text(json.dumps({
        "status": "policy_timeout", "error": "policy execution soft timeout after 300s"}))
    assert controller._development_attempt_lifecycle_error(tmp_path, {
        "status": "abandoned", "error": "missing result"
    }) is None


def test_findings_references_resolves_wrapped_extension_and_explicit_correction(tmp_path):
    from scripts.run_aspire_campaign import _findings_references
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    (evidence / 'summary.json').write_text('{}')
    text = ('evidence/wrong.json is not a\npath — correct aggregate is '
            'evidence/summary.\n json')
    assert _findings_references(text, workspace=tmp_path) == ['evidence/summary.json']
    # A nonexistent correction must not hide the original missing citation.
    (evidence / 'summary.json').unlink()
    assert 'evidence/wrong.json' in _findings_references(text, workspace=tmp_path)
    # A genuine citation to the same wrong file must still be checked.
    (evidence / 'summary.json').write_text('{}')
    assert 'evidence/wrong.json' in _findings_references(text + '\nSee evidence/wrong.json.', workspace=tmp_path)
    # No repair of arbitrary missing filenames or traversal outside the workspace.
    assert _findings_references('evidence/missing.\njson', workspace=tmp_path) == ['evidence/missing']
    assert 'evidence/wrong.json' in _findings_references(
        'evidence/wrong.json is not a path — correct aggregate is evidence/../../outside.json',
        workspace=tmp_path)


def test_candidate_artifact_error_reports_syntax_instead_of_identity(tmp_path):
    from scripts.run_aspire_campaign import _candidate_artifact_error, _candidate_artifact_complete
    candidate = tmp_path / 'candidate_H'
    candidate.mkdir()
    (candidate / 'code.py').write_text('def broken(:\n    pass\n')
    (candidate / 'candidate-manifest.json').write_text(json.dumps({
        'candidate': 'candidate_H', 'iteration': 1, 'parent': 'candidate_B@iter_00',
        'hypothesis': 'test', 'primary_change': 'test',
    }))
    kwargs = dict(iteration=1, fix_policy=tmp_path/'fix.py', allowed_tool_names=None)
    error = _candidate_artifact_error(tmp_path, 'candidate_H', **kwargs)
    assert 'SyntaxError' in error and 'line 1' in error
    assert 'identity/iteration mismatch' not in error
    assert not _candidate_artifact_complete(tmp_path, 'candidate_H', **kwargs)
    (candidate / 'code.py').write_text('RESULT = 1\n')
    assert _candidate_artifact_error(tmp_path, 'candidate_H', **kwargs) is None
    assert _candidate_artifact_complete(tmp_path, 'candidate_H', **kwargs)

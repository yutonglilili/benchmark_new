from __future__ import annotations

from argparse import Namespace
import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

from robolab.benchmark.aspire_protocol import ASPIRE_PROTOCOL_CHOICES
from robolab.benchmark.aspire_transfer_manifest import load_transfer_manifest
from robolab.benchmark.skill_snapshot import snapshot_content_sha256
from scripts import run_aspire_transfer as transfer


ROOT = Path(__file__).resolve().parents[1]
POLICY = "get_env_observation()\nRESULT = True\n"


def _snapshot(path: Path) -> dict[str, str]:
    path.mkdir()
    (path / "skill.md").write_text("# Skill\n", encoding="utf-8")
    content_hash = snapshot_content_sha256(path)
    manifest_path = path / "snapshot-manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "snapshot_id": "library_016",
                "content_tree_sha256": content_hash,
            }
        ),
        encoding="utf-8",
    )
    return {
        "path": str(path),
        "snapshot_manifest_sha256": hashlib.sha256(
            manifest_path.read_bytes()
        ).hexdigest(),
        "content_tree_sha256": content_hash,
    }


def _manifest(tmp_path: Path) -> Path:
    scene = tmp_path / "scene.usda"
    scene.write_text("#usda 1.0\n", encoding="utf-8")
    seed_file = tmp_path / "seeds.json"
    seed_file.write_text(
        json.dumps(
            {
                "scene_sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
                "seeds": [{"seed_id": 7}, {"seed_id": 9}],
            }
        ),
        encoding="utf-8",
    )
    payload = {
        "schema_version": 1,
        "suite": "lift2",
        "campaign_type": "zero_shot_transfer",
        "source_snapshot": _snapshot(tmp_path / "snapshot"),
        "tasks": [
            {
                "task_id": "transfer_task",
                "task_file": str(ROOT / "robolab/tasks/apple_plate.py"),
                "scene_usd": str(scene),
                "seed_file": str(seed_file),
                "instances": {"evaluation": [7, 9]},
            }
        ],
        "execution": {
            "gpu_ids": [0],
            "isaac_processes": 1,
            "envs_per_process": 1,
            "max_parallel_jobs": 1,
            "timeout_seconds": 30,
            "retries": 0,
        },
        "protocol": {
            "mode": "zero_shot_transfer",
            "model": "gpt-5.5",
            "max_tokens": 2048,
            "reasoning_effort": "medium",
        },
    }
    path = tmp_path / "transfer.yaml"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return path


def _write_native_result(
    run: Path, code: Path, instance_id: int, tool_schema_sha256: str
) -> None:
    trial = run / "trial_01_sandboxrc_0_reward_1.000_taskcompleted_1"
    trial.mkdir(parents=True)
    (trial / "summary.txt").write_text("success\n", encoding="utf-8")
    (trial / "video.mp4").write_bytes(b"video")
    (trial / "code.py").write_bytes(code.read_bytes())
    (trial / "trace.json").write_text("[]\n", encoding="utf-8")
    (trial / "keyframes").mkdir()
    (trial / "keyframes/frame.jpg").write_bytes(b"frame")
    (run / "tool_trace.jsonl").write_text("{}\n", encoding="utf-8")
    (run / "agent_tool_manifest.json").write_text(
        json.dumps({"tool_schema_sha256": tool_schema_sha256}) + "\n",
        encoding="utf-8",
    )
    (run / "tool_contract_validation.json").write_text(
        json.dumps(
            {"status": "passed", "tool_schema_sha256": tool_schema_sha256}
        )
        + "\n",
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
    result = {
        "protocol": "aspire_zero_shot_transfer",
        "run_status": "complete",
        "requested_instance_ids": [instance_id],
        "artifacts": {
            name: {
                "path": str(run / f"{name}.json"),
                "sha256": transfer.base.digest(run / f"{name}.json"),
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


def test_zero_shot_protocol_is_a_native_result_namespace():
    assert "aspire_zero_shot_transfer" in ASPIRE_PROTOCOL_CHOICES


def test_transfer_manifest_has_evaluation_only_and_verified_snapshot(tmp_path):
    manifest = load_transfer_manifest(_manifest(tmp_path))

    assert manifest.source_snapshot.snapshot_id == "library_016"
    assert manifest.tasks[0].development == ()
    assert manifest.tasks[0].validation == ()
    assert manifest.tasks[0].evaluation == (7, 9)


def test_transfer_manifest_rejects_development_partition(tmp_path):
    path = _manifest(tmp_path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["tasks"][0]["instances"]["development"] = [1]
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="only instances.evaluation"):
        load_transfer_manifest(path)


def test_transfer_manifest_pins_gpt_5_4(tmp_path):
    path = _manifest(tmp_path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    payload["protocol"]["model"] = "gpt-5.3"
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="protocol.model must be 'gpt-5.5'"):
        load_transfer_manifest(path)


def test_transfer_manifest_rejects_snapshot_tampering(tmp_path):
    path = _manifest(tmp_path)
    (tmp_path / "snapshot/skill.md").write_text("tampered\n", encoding="utf-8")

    with pytest.raises(ValueError, match="content hash"):
        load_transfer_manifest(path)


def test_zero_shot_codegen_cannot_retry_after_empty_agent_attempt(tmp_path):
    manifest = load_transfer_manifest(_manifest(tmp_path))
    task = manifest.tasks[0]
    task_root = tmp_path / "task"
    frozen_library = tmp_path / "snapshot"
    state = {
        "tasks": {
            task.task_id: {
                "agent_sessions": {
                    "zero-shot-codegen": {
                        "started_once": True,
                        "turns": 0,
                    }
                }
            }
        }
    }
    entry = state["tasks"][task.task_id]

    with pytest.raises(RuntimeError, match="already attempted"):
        transfer.run_zero_shot_codegen(
            Namespace(model=None),
            manifest,
            task,
            task_root,
            frozen_library,
            {},
            entry,
            state,
            tmp_path / "state.json",
        )


def test_zero_shot_codegen_adopts_first_output_after_controller_crash(tmp_path):
    manifest = load_transfer_manifest(_manifest(tmp_path))
    task = manifest.tasks[0]
    task_root = tmp_path / "task"
    output = task_root / "reasoning/zero-shot-codegen/outputs/zero_shot_code.py"
    output.parent.mkdir(parents=True)
    output.write_text(POLICY, encoding="utf-8")
    invocation = (
        task_root / "agent-invocations/zero-shot-codegen/turn_001/invocation.json"
    )
    transfer.base.write_json(
        invocation,
        {"schema_version": 1, "status": "running", "turn": 1},
    )
    state = {
        "tasks": {
            task.task_id: {
                "agent_sessions": {
                    "zero-shot-codegen": {
                        "started_once": True,
                        "turns": 0,
                        "status": "running",
                    }
                }
            }
        }
    }
    entry = state["tasks"][task.task_id]

    policy = transfer.run_zero_shot_codegen(
        Namespace(model=None),
        manifest,
        task,
        task_root,
        tmp_path / "snapshot",
        {},
        entry,
        state,
        tmp_path / "state.json",
    )

    assert policy.read_text(encoding="utf-8") == POLICY
    assert entry["agent_sessions"]["zero-shot-codegen"]["turns"] == 1
    assert json.loads(invocation.read_text(encoding="utf-8"))["status"] == (
        "recovered_from_output"
    )


def test_zero_shot_codegen_recovers_matching_partial_policy_freeze(tmp_path):
    manifest = load_transfer_manifest(_manifest(tmp_path))
    task = manifest.tasks[0]
    task_root = tmp_path / "task"
    output = task_root / "reasoning/zero-shot-codegen/outputs/zero_shot_code.py"
    output.parent.mkdir(parents=True)
    output.write_text(POLICY, encoding="utf-8")
    policy = task_root / "frozen/winner-policy.py"
    policy.parent.mkdir(parents=True)
    policy.write_text(POLICY, encoding="utf-8")
    invocation = (
        task_root / "agent-invocations/zero-shot-codegen/turn_001/invocation.json"
    )
    transfer.base.write_json(invocation, {"status": "complete", "turn": 1})
    state = {
        "tasks": {
            task.task_id: {
                "agent_sessions": {
                    "zero-shot-codegen": {"started_once": True, "turns": 1}
                }
            }
        }
    }
    entry = state["tasks"][task.task_id]

    recovered = transfer.run_zero_shot_codegen(
        Namespace(model=None),
        manifest,
        task,
        task_root,
        tmp_path / "snapshot",
        {},
        entry,
        state,
        tmp_path / "state.json",
    )

    assert recovered == policy
    assert (task_root / "frozen/zero-shot-codegen-manifest.json").is_file()


def test_zero_shot_codegen_rejects_changed_partial_policy_freeze(tmp_path):
    manifest = load_transfer_manifest(_manifest(tmp_path))
    task = manifest.tasks[0]
    task_root = tmp_path / "task"
    output = task_root / "reasoning/zero-shot-codegen/outputs/zero_shot_code.py"
    output.parent.mkdir(parents=True)
    output.write_text(POLICY, encoding="utf-8")
    policy = task_root / "frozen/winner-policy.py"
    policy.parent.mkdir(parents=True)
    policy.write_text("get_env_observation()\n# changed\n", encoding="utf-8")
    invocation = (
        task_root / "agent-invocations/zero-shot-codegen/turn_001/invocation.json"
    )
    transfer.base.write_json(invocation, {"status": "complete", "turn": 1})
    state = {
        "tasks": {
            task.task_id: {
                "agent_sessions": {
                    "zero-shot-codegen": {"started_once": True, "turns": 1}
                }
            }
        }
    }
    entry = state["tasks"][task.task_id]

    with pytest.raises(RuntimeError, match="differs from the first Agent output"):
        transfer.run_zero_shot_codegen(
            Namespace(model=None),
            manifest,
            task,
            task_root,
            tmp_path / "snapshot",
            {},
            entry,
            state,
            tmp_path / "state.json",
        )


def test_fake_zero_shot_campaign_is_complete_and_resume_is_idempotent(
    monkeypatch, tmp_path
):
    manifest_path = _manifest(tmp_path)
    campaign = tmp_path / "campaign"
    service_config = ROOT / "configs/agent_tools/services_remote_models.yaml"
    counters = {"codegen": 0, "evaluation": 0, "report": 0}

    monkeypatch.setattr(
        transfer.base,
        "build_preflight_report",
        lambda _args, _manifest: {
            "schema_version": 1,
            "status": "passed",
            "issues": [],
            "source_sha256": {},
        },
    )

    def fake_agent_turn(**kwargs):
        counters["codegen"] += 1
        output = kwargs["workspace"] / "outputs/zero_shot_code.py"
        output.write_text(POLICY, encoding="utf-8")
        invocation = (
            kwargs["workspace"].parents[1]
            / "agent-invocations/zero-shot-codegen/turn_001/invocation.json"
        )
        transfer.base.write_json(
            invocation,
            {
                "schema_version": 1,
                "role": "zero-shot-codegen",
                "turn": 1,
                "status": "complete",
            },
        )
        session = kwargs["entry"].setdefault("agent_sessions", {}).setdefault(
            kwargs["role"], {}
        )
        session.update({"started_once": True, "turns": 1, "status": "complete"})
        transfer.base.write_json(kwargs["state_path"], kwargs["state"])

    def fake_evaluation(args, manifest, task, root, task_root, env, winner, **kwargs):
        assert kwargs["protocol_override"] == "aspire_zero_shot_transfer"
        workspace_manifest = json.loads(
            (
                task_root
                / "reasoning/zero-shot-codegen/inputs/workspace-manifest.json"
            ).read_text(encoding="utf-8")
        )
        for instance_id in task.evaluation:
            counters["evaluation"] += 1
            attempt = (
                task_root
                / "evaluation"
                / f"seed_{instance_id:02d}"
                / "attempts/attempt_001"
            )
            run = attempt / "run"
            _write_native_result(
                run,
                winner,
                instance_id,
                workspace_manifest["tool_schema_sha256"],
            )
            (attempt / "runner.log").write_text("native\n", encoding="utf-8")
            transfer.base.write_json(
                attempt / "attempt-manifest.json",
                {
                    "schema_version": 1,
                    "status": "complete",
                    "instance_id": instance_id,
                    "policy_sha256": transfer.base.digest(winner),
                    "protocol": "aspire_zero_shot_transfer",
                },
            )

    def fake_report(*args):
        counters["report"] += 1
        task_root = args[3]
        (task_root / "final-report.md").write_text(
            "# Zero-shot report\n", encoding="utf-8"
        )

    monkeypatch.setattr(transfer.base, "_agent_turn", fake_agent_turn)
    monkeypatch.setattr(transfer.base, "run_evaluation", fake_evaluation)
    monkeypatch.setattr(transfer, "run_report_agent", fake_report)
    argv = [
        "run_aspire_transfer.py",
        str(manifest_path),
        "--campaign-root",
        str(campaign),
        "--service-config",
        str(service_config),
    ]
    monkeypatch.setattr(sys, "argv", argv)

    assert transfer.main() == 0
    state_before = (campaign / "controller-state.json").read_bytes()
    report_before = (campaign / "final-report.json").read_bytes()
    assert counters == {"codegen": 1, "evaluation": 2, "report": 1}
    state = json.loads(state_before)
    assert state["status"] == "complete"
    assert state["tasks"]["transfer_task"]["status"] == "complete"
    task_root = campaign / "tasks/transfer_task"
    assert transfer.transfer_report_gate(
        load_transfer_manifest(manifest_path),
        load_transfer_manifest(manifest_path).tasks[0],
        task_root,
        campaign / "skill-library/frozen-source",
        state["tasks"]["transfer_task"],
    ) == []

    monkeypatch.setattr(sys, "argv", [*argv, "--resume"])
    assert transfer.main() == 0
    assert counters == {"codegen": 1, "evaluation": 2, "report": 1}
    assert (campaign / "controller-state.json").read_bytes() == state_before
    assert (campaign / "final-report.json").read_bytes() == report_before

    campaign_report_path = campaign / "final-report.json"
    campaign_report = json.loads(campaign_report_path.read_text(encoding="utf-8"))
    campaign_report["agent_usage"]["output_tokens"] += 1
    campaign_report_path.write_text(json.dumps(campaign_report), encoding="utf-8")
    assert transfer.main() == 2
    campaign_blocked = json.loads(
        (campaign / "controller-state.json").read_text(encoding="utf-8")
    )
    assert campaign_blocked["status"] == "blocked"
    assert counters == {"codegen": 1, "evaluation": 2, "report": 1}

    campaign_report_path.write_bytes(report_before)
    (campaign / "controller-state.json").write_bytes(state_before)

    summary = next((task_root / "evaluation").rglob("summary.txt"))
    summary.write_text("changed\n", encoding="utf-8")
    assert transfer.main() == 2
    blocked = json.loads((campaign / "controller-state.json").read_text())
    assert blocked["status"] == "blocked"
    assert blocked["tasks"]["transfer_task"]["status"] == "blocked"
    assert counters == {"codegen": 1, "evaluation": 2, "report": 1}

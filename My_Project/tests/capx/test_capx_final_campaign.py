from __future__ import annotations

import json
import hashlib
from pathlib import Path

import pytest

from robolab.benchmark.seed_manifest import resolve_seed_scene
from scripts.capx import run_capx_final_campaign as campaign


MANIFEST = campaign.PROJECT_ROOT / "campaigns/archive/20260923/capx_single_skill_24_final.yaml"


@pytest.fixture(scope="module")
def loaded_manifest():
    return campaign.load_manifest(MANIFEST)


def test_final_manifest_freezes_the_complete_protocol(loaded_manifest):
    assert loaded_manifest["protocol"] == campaign.EXPECTED_PROTOCOL
    assert len(loaded_manifest["_tasks"]) == 24
    assert sum(len(task["seeds"]) for task in loaded_manifest["_tasks"]) == 192
    assert loaded_manifest["execution"]["gpu_ids"] == [4, 5]
    assert loaded_manifest["execution"]["tasks_parallel"] == 2
    assert loaded_manifest["execution"]["seed_processes_per_task"] == 8
    assert loaded_manifest["execution"]["capx_internal_workers"] == 1
    assert loaded_manifest["execution"]["waves"] is False
    assert loaded_manifest["execution"]["record_video"] is True
    assert loaded_manifest["execution"]["record_agent_evidence"] is True


def test_controller_maps_one_physical_gpu_and_all_frozen_parameters(
    loaded_manifest, tmp_path: Path
):
    controller = campaign.CampaignController(
        loaded_manifest, tmp_path, campaign._new_state(loaded_manifest)
    )
    task = loaded_manifest["_tasks"][0]
    env = controller._command_environment(task, 9, 3, tmp_path / "seed_0009")

    assert env["CUDA_VISIBLE_DEVICES"] == "3"
    assert env["INSTANCE_IDS"] == env["SEED_ID"] == "9"
    assert env["TOTAL_TRIALS"] == "1"
    assert env["GPT_MODEL"] == "gpt-5.5"
    assert env["CAPX_MODEL_PROVIDER"] == "codex_cli"
    assert env["CAPX_ACCOUNT_CHANNEL"] == "chatgpt_oauth_official"
    assert env["CAPX_CODEX_HOME"] == "/home/lyt/.codex"
    assert env["REASONING_EFFORT"] == "medium"
    assert env["MAX_TOKENS"] == "20480"
    assert env["EVALUATION_MODE"] == "fast"
    assert env["RECORD_VIDEO"] == "true"
    assert env["RECORD_AGENT_EVIDENCE"] == "true"


def test_result_validation_accepts_task_failure_but_rejects_protocol_drift(
    loaded_manifest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(campaign, "validate_agent_evidence", lambda _path: [])
    monkeypatch.setattr(
        campaign, "seal_interrupted_agent_evidence", lambda _path: None
    )
    task = loaded_manifest["_tasks"][0]
    seed_id = 9
    result_dir = tmp_path / "result"
    (result_dir / "aaa_done_flag").mkdir(parents=True)
    (result_dir / "aaa_done_flag" / "aaa_done_flag.txt").write_text(
        "1\n", encoding="utf-8"
    )
    artifact_records = {}
    for name in (
        "task_config", "preflight_report", "agent_tool_manifest",
        "tool_contract_validation", "evaluation_profile", "instance_map",
    ):
        path = result_dir / f"{name}.json"
        content = (
            {
                "evaluation_mode": "fast",
                "record_video": True,
                "agent_evidence": True,
                "visual_feedback_files": False,
                "third_person_video": False,
                "recorded_video_cameras": [
                    "head_camera", "left_wrist_camera", "right_wrist_camera"
                ],
            }
            if name == "evaluation_profile"
            else {
                "record_video": True,
                "save_visual_feedback_artifacts": False,
            }
            if name == "task_config"
            else {"record_agent_evidence": True}
            if name == "agent_tool_manifest"
            else {"name": name}
        )
        path.write_text(json.dumps(content), encoding="utf-8")
        artifact_records[name] = {
            "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    (result_dir / "trial").mkdir()
    for name in (
        "video_combined_ego.mp4",
        "video_combined_left_wrist.mp4",
        "video_combined_right_wrist.mp4",
    ):
        (result_dir / "trial" / name).write_bytes(b"video")
    (result_dir / "trial" / "ensemble_candidates.txt").write_text(
        "nine candidates", encoding="utf-8"
    )
    (result_dir / "trial" / "ensemble_synthesis.txt").write_text(
        "synthesis", encoding="utf-8"
    )
    for index, label in enumerate([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.2]):
        request_dir = result_dir / "provider_invocations" / f"request_{index:06d}"
        response_dir = request_dir / "workspace" / "outputs"
        response_dir.mkdir(parents=True)
        (request_dir / "request.json").write_text(json.dumps({
            "provider": "codex_cli",
            "account_channel": "chatgpt_oauth_official",
            "model": "gpt-5.5",
            "reasoning_effort": "medium",
            "max_output_tokens": 20480,
            "tools_enabled": False,
            "temperature_applied": False,
            "requested_temperature_label": label,
        }), encoding="utf-8")
        (response_dir / "response.json").write_text(json.dumps({
            "provider": "codex_cli", "is_error": False
        }), encoding="utf-8")
    interrupted_dir = result_dir / "provider_invocations" / "request_interrupted"
    interrupted_dir.mkdir(parents=True)
    (interrupted_dir / "request.json").write_text(json.dumps({
        "provider": "codex_cli",
        "account_channel": "chatgpt_oauth_official",
        "model": "gpt-5.5",
        "reasoning_effort": "medium",
        "max_output_tokens": 20480,
        "tools_enabled": False,
        "temperature_applied": False,
        "requested_temperature_label": 0.1,
    }), encoding="utf-8")
    payload = {
        "architecture": "capx",
        "protocol": "cap_agent0",
        "model": "gpt-5.5",
        "model_provider": "codex_cli",
        "model_account_channel": "chatgpt_oauth_official",
        "reasoning_effort": "medium",
        "max_tokens": 20480,
        "ensemble_mode": "single_model_9_sample",
        "skill_evolution": False,
        "artifacts": artifact_records,
        "benchmark_seed": {
            "seed_id": seed_id,
            "seed_file": str(task["seed_file"]),
            "seed_scene": str(resolve_seed_scene(task["seed_file"], seed_id)),
        },
        "tasks": {
            task["task_file"].stem: {
                "trials": [{
                    "instance_id": seed_id,
                    "task_completed": False,
                    "reward": 0.0,
                    "attempts": 3,
                }]
            }
        },
    }
    result_path = result_dir / "benchmark_results.json"
    result_path.write_text(json.dumps(payload), encoding="utf-8")

    validated = campaign._validate_result(
        result_dir, task, seed_id, loaded_manifest
    )
    assert validated["task_completed"] is False
    assert validated["attempts"] == 3
    assert validated["interrupted_provider_requests"] == 1

    payload["tasks"][task["task_file"].stem]["trials"][0]["attempts"] = 4
    result_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(RuntimeError, match="attempts"):
        campaign._validate_result(result_dir, task, seed_id, loaded_manifest)


def test_task_bundle_launches_all_eight_seed_processes_on_one_gpu(
    loaded_manifest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    state = campaign._new_state(loaded_manifest)
    controller = campaign.CampaignController(loaded_manifest, tmp_path, state)
    task = loaded_manifest["_tasks"][0]
    launches: list[dict] = []

    class FakeProcess:
        def __init__(self, command, **kwargs):
            self.command = command
            self.kwargs = kwargs
            self.pid = 1000 + len(launches)
            launches.append(kwargs["env"])

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    def fake_validate(result_dir, _task, seed_id, _manifest):
        if len(launches) < 8:
            raise RuntimeError("not complete before launch")
        return {
            "path": str(result_dir / "benchmark_results.json"),
            "sha256": "0" * 64,
            "task_completed": seed_id % 2 == 0,
            "reward": 0.0,
            "attempts": 1,
            "provider_requests": 10,
            "videos": 3,
            "ensemble_artifact_sets": 1,
            "provider_usage": {
                "input_tokens": 1,
                "output_tokens": 1,
                "thinking_tokens": 0,
            },
        }

    monkeypatch.setattr(campaign.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(campaign, "_validate_result", fake_validate)
    controller.run_task(task, gpu_id=4)

    assert len(launches) == 8
    assert {env["CUDA_VISIBLE_DEVICES"] for env in launches} == {"4"}
    assert {int(env["SEED_ID"]) for env in launches} == set(range(9, 17))
    assert all(env["INSTANCE_IDS"] == env["SEED_ID"] for env in launches)
    assert state["tasks"][task["task_id"]]["status"] == "complete"


def test_controller_preserves_per_gpu_mps_binding(loaded_manifest, tmp_path):
    controller = campaign.CampaignController(
        loaded_manifest, tmp_path, campaign._new_state(loaded_manifest)
    )
    controller.base_environment['ROBOLAB_MPS_GPU_MAP'] = json.dumps({
        '3': {'uuid': 'GPU-test-3', 'pipe': '/tmp/test-mps-3', 'log': '/tmp/test-log-3'},
        '5': {'uuid': 'GPU-test-5', 'pipe': '/tmp/test-mps-5', 'log': '/tmp/test-log-5'},
    })
    task = loaded_manifest['_tasks'][0]
    for gpu in [3, 5]:
        env = controller._command_environment(task, 9, gpu, tmp_path / f'gpu-{gpu}')
        assert env['CUDA_VISIBLE_DEVICES'] == f'GPU-test-{gpu}'
        assert env['CUDA_MPS_PIPE_DIRECTORY'] == f'/tmp/test-mps-{gpu}'
        assert env['CUDA_MPS_LOG_DIRECTORY'] == f'/tmp/test-log-{gpu}'

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

import scripts.run_aspire_campaign as controller

ASPIRE_ROOT = Path(__file__).resolve().parents[1] / "policies" / "ASPIRE"
if str(ASPIRE_ROOT) not in sys.path:
    sys.path.insert(0, str(ASPIRE_ROOT))

from aspire.sim.cap.integrations.trace_logger import TraceLogger


def test_trace_logger_can_keep_trace_without_keyframes(tmp_path, monkeypatch):
    monkeypatch.setenv("ASPIRE_CAPTURE_KEYFRAMES", "0")
    logger = TraceLogger()
    logger.log_call(
        "get_env_observation",
        (),
        {},
        (
            np.zeros((8, 8, 3), dtype=np.uint8),
            np.zeros((8, 8), dtype=np.float32),
        ),
        1.0,
    )
    logger.save(tmp_path)

    assert (tmp_path / "trace.json").is_file()
    assert not (tmp_path / "keyframes").exists()


def test_trace_logger_saves_terminal_frame_without_video(tmp_path, monkeypatch):
    monkeypatch.setenv("ASPIRE_CAPTURE_KEYFRAMES", "1")
    logger = TraceLogger()
    logger.set_env(
        SimpleNamespace(
            get_observation=lambda: {
                "agentview": {
                    "images": {
                        "rgb": np.zeros((8, 8, 3), dtype=np.uint8)
                    }
                }
            }
        )
    )

    logger.save(tmp_path)

    assert (tmp_path / "keyframes/final_obs_agentview.jpg").is_file()


def test_evosearch_never_publishes_mode_dependent_replay_images(tmp_path):
    task_dir = tmp_path / "task"
    development = task_dir / "development"
    workspace = task_dir / "reasoning" / "evosearch"
    (workspace / "outputs").mkdir(parents=True)
    bulk = (
        development
        / "iterations/iter_00/candidate_A/evaluation_attempts/keyframes"
    )
    bulk.mkdir(parents=True)
    (bulk.parents[1] / "code.py").write_text("RESULT = False\n", encoding="utf-8")
    (bulk / "bulk.jpg").write_bytes(b"bulk")
    selected = (
        development
        / "iterations/iter_00/diagnostic_replays/candidate_A/seed_0001/keyframes"
    )
    selected.mkdir(parents=True)
    (selected / "selected.jpg").write_bytes(b"selected")
    (selected / "selected.mp4").write_bytes(b"video")

    controller._sync_evosearch_evidence(
        task_dir, workspace, include_media=True
    )

    evidence_files = [path for path in (workspace / "evidence").rglob("*") if path.is_file()]
    assert not any(path.name == "selected.jpg" for path in evidence_files)
    assert not any(path.name == "bulk.jpg" for path in evidence_files)
    assert not any(path.suffix == ".mp4" for path in evidence_files)


def test_fix_evidence_excludes_legacy_mode_dependent_media_and_trace(tmp_path):
    task_dir = tmp_path / "task"
    development = task_dir / "development"
    workspace = task_dir / "reasoning" / "development"
    (workspace / "outputs").mkdir(parents=True)
    keyframes = development / "seed_01/attempts/attempt_001/run/keyframes"
    keyframes.mkdir(parents=True)
    (keyframes / "observation.jpg").write_bytes(b"image")
    (keyframes.parent / "video_ego.mp4").write_bytes(b"video")
    (keyframes.parent / "trace.json").write_text("[]", encoding="utf-8")

    controller._publish_task_evidence(
        task_dir, workspace, include_media=True
    )

    evidence_files = [path for path in (workspace / "evidence").rglob("*") if path.is_file()]
    assert not any(path.name == "observation.jpg" for path in evidence_files)
    assert not any(path.name == "trace.json" for path in evidence_files)
    assert not any(path.suffix == ".mp4" for path in evidence_files)


def test_evosearch_replay_requests_are_bounded_and_drop_video(
    tmp_path, monkeypatch
):
    task_dir = tmp_path / "task"
    iteration_dir = task_dir / "development/iterations/iter_00"
    for candidate in controller._candidate_names(2):
        directory = iteration_dir / candidate
        directory.mkdir(parents=True)
        (directory / "code.py").write_text(
            "get_env_observation()\n", encoding="utf-8"
        )
    attempt = tmp_path / "attempt"
    (attempt / "run/keyframes").mkdir(parents=True)
    (attempt / "run/keyframes/frame.jpg").write_bytes(b"jpg")
    (attempt / "run/video.mp4").write_bytes(b"video")
    (attempt / "run/trace.json").write_text("[]", encoding="utf-8")
    calls = []

    def fake_replay(**kwargs):
        calls.append(
            (kwargs["policy"].parent.name, kwargs["instance_id"], kwargs["purpose"])
        )
        return attempt, {
            "task_completed": False,
            "execution_success": True,
            "reward": 0.0,
        }

    monkeypatch.setattr(controller, "run_development_replay", fake_replay)
    request = tmp_path / "requests.json"
    request.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "requests": [
                    {
                        "candidate": "candidate_A",
                        "seed": 1,
                        "reason": "inspect the failed approach",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    records = controller._run_requested_evosearch_replays(
        args=SimpleNamespace(),
        manifest=SimpleNamespace(experiment={"candidates": 2}),
        task=SimpleNamespace(development=(1, 2)),
        td=task_dir,
        env={},
        iteration=0,
        iteration_dir=iteration_dir,
        request_path=request,
    )

    replay = iteration_dir / "diagnostic_replays/candidate_A/seed_0001"
    assert len(records) == 1
    assert calls == [("candidate_A", 1, "evosearch-replay-iter-00-candidate_A")]
    assert (replay / "run/keyframes/frame.jpg").is_file()
    assert (replay / "run/trace.json").is_file()
    assert not (replay / "run/video.mp4").exists()

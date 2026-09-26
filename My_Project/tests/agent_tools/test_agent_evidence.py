from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from robolab.agent_tools.agent_evidence import (
    CAMERA_NAMES,
    seal_interrupted_agent_evidence,
    validate_agent_evidence,
)
from robolab.agent_tools.context import ToolContext
from robolab.agent_tools.contracts import definition
from robolab.agent_tools.registry import ToolRegistry
from robolab.benchmark.aspire_workspace import publish_development_evidence


class _Runtime:
    def __init__(self) -> None:
        self.sim_step = 10

    def capture_public_observation(self):
        cameras = {}
        for index, name in enumerate(CAMERA_NAMES):
            cameras[name] = {
                "images": {
                    "rgb": np.full((6, 8, 3), 20 + index, dtype=np.uint8),
                    "depth": np.full((6, 8, 1), 1.0 + index, dtype=np.float32),
                },
                "intrinsics": np.eye(3, dtype=np.float64),
                "pose_mat": np.eye(4, dtype=np.float64),
                "pose_mat_base": np.eye(4, dtype=np.float64),
            }
        return {"sim_step": self.sim_step, "cameras": cameras}

    def get_public_observation_revision(self):
        return self.sim_step

    def get_gripper_diagnostic_snapshot(self, arm):
        return {
            "arm": arm,
            "sim_step": self.sim_step,
            "sensor_name": "forbidden_sensor_name",
            "contact_object_names": ["forbidden_object_truth"],
            "tracked_object_in_hand": "forbidden_object_truth",
            "finger_joint_positions_rad": [0.01, 0.01],
            "force_norms_by_finger_and_object": [[1.0], [1.1]],
            "bilateral_contact_indices": [0],
        }


class _Capability:
    def __init__(self) -> None:
        self.runtime = _Runtime()
        self._diagnostic_events = []
        self._agent_evidence_phase_callback = None
        self.raise_error = False
        self.operator_mode = "full"

    def diagnostic_cursor(self):
        return len(self._diagnostic_events)

    def diagnostic_events_since(self, cursor):
        return self._diagnostic_events[cursor:]

    def _report(self, phase, **details):
        self._diagnostic_events.append({"phase": phase, **details})
        if self._agent_evidence_phase_callback is not None:
            self._agent_evidence_phase_callback(phase, details)

    def get_current_joint_positions(self):
        return np.arange(20, dtype=np.float64) / 10.0

    def get_current_eef_pose(self, arm):
        return np.array([arm, 0.0, 1.0]), np.array([0.0, 0.0, 0.0, 1.0])

    def get_robot_relative_eef_pose(self, arm):
        return np.array([arm, 0.1, 0.2]), np.array([0.0, 0.0, 0.0, 1.0])

    def get_robot_position(self):
        return (
            np.array([0.1, 0.2, 0.0]),
            np.array([0.0, 0.0, 0.0, 1.0]),
            0.0,
        )


def _motion(ctx, target: np.ndarray, arm: int = 0):
    ctx.motion.runtime.sim_step += 1
    ctx.motion._report(
        "cartesian_motion_result",
        arm=arm,
        target=target,
        task_success_terminated=True,
        reward=1.0,
        held_object="forbidden_object_truth",
        contact_snapshot=ctx.motion.runtime.get_gripper_diagnostic_snapshot(arm),
    )
    if ctx.motion.raise_error:
        raise RuntimeError("synthetic motion failure")
    result = {"success": True, "mask": np.ones((4, 5), dtype=bool)}
    result["map_image"] = str(ctx.motion.public_artifact)
    if ctx.motion.operator_mode != "fast":
        result["debug_head_camera_video"] = "/operator-only/debug.mp4"
    return result


def _pool(tmp_path: Path, mode: str, *, raise_error: bool = False):
    capability = _Capability()
    capability.raise_error = raise_error
    capability.operator_mode = mode
    capability.public_artifact = tmp_path / "room_navigation" / "map.png"
    capability.public_artifact.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.full((4, 5, 3), 127, dtype=np.uint8)).save(
        capability.public_artifact
    )
    context = ToolContext(
        runtime=capability,
        perception=capability,
        motion=capability,
        manipulation=capability,
        navigation=capability,
        platform=capability,
        diagnostic_output_dir=tmp_path,
        diagnostic_level=mode,
    )
    registry = ToolRegistry(
        (
            definition(
                "test.motion@1",
                _motion,
                summary="test motion",
                side_effect="robot_motion",
                conformance_ref="tests/test_agent_evidence.py",
            ),
        )
    )
    return registry.bind(("test.motion@1",), context)


@pytest.mark.parametrize("mode", ["fast", "diagnostic", "full"])
def test_agent_evidence_is_complete_for_every_operator_mode(tmp_path, mode):
    output = tmp_path / mode
    pool = _pool(output, mode)
    result = pool.functions()["_motion"](np.array([1.0, 2.0, 3.0]), arm=1)
    assert result["success"] is True

    evidence = output / "agent_evidence"
    assert validate_agent_evidence(evidence) == []
    index = json.loads((evidence / "evidence-index.jsonl").read_text().strip())
    manifest = json.loads((evidence / index["manifest"]).read_text())
    assert manifest["evidence_complete"] is True
    assert manifest["observation_before"]["sim_step"] == 10
    assert manifest["observation_after"]["sim_step"] == 11
    assert len(manifest["during"]) == 1
    assert manifest["during"][0]["observation"]["sim_step"] == 11
    assert set(manifest["observation_before"]["cameras"]) == set(CAMERA_NAMES)
    assert "array" in manifest["arguments"]["target"]
    assert "array" in manifest["result"]["mask"]
    map_file = manifest["result"]["map_image"]["public_file"]
    assert (evidence / map_file["path"]).is_file()
    assert map_file["media_type"] == "image/png"
    rendered = json.dumps(manifest)
    assert "task_success_terminated" not in rendered
    assert '"reward"' not in rendered
    assert "forbidden_sensor_name" not in rendered
    assert "forbidden_object_truth" not in rendered
    gripper = manifest["during"][0]["details"]["robot_state"]["arms"]["0"]["gripper"]
    assert gripper["finger_contact_force_norm_max"] == [1.0, 1.1]
    assert gripper["bilateral_contact_count"] == 1
    assert "bilateral_contact_indices" not in rendered
    assert "force_norms_by_finger_and_object" not in rendered


def test_agent_evidence_semantics_are_byte_equivalent_across_modes(tmp_path):
    manifests = []
    for mode in ("fast", "diagnostic", "full"):
        output = tmp_path / mode
        pool = _pool(output, mode)
        pool.functions()["_motion"](np.array([1.0, 2.0, 3.0]), arm=1)
        evidence = output / "agent_evidence"
        index = json.loads((evidence / "evidence-index.jsonl").read_text().strip())
        manifests.append(json.loads((evidence / index["manifest"]).read_text()))

    def stable(value):
        if isinstance(value, dict):
            return {
                key: stable(item)
                for key, item in value.items()
                if key not in {"started_at", "captured_at", "duration_s"}
            }
        if isinstance(value, list):
            return [stable(item) for item in value]
        return value

    assert stable(manifests[0]) == stable(manifests[1]) == stable(manifests[2])


def test_agent_evidence_preserves_exception_and_final_scene(tmp_path):
    pool = _pool(tmp_path, "fast", raise_error=True)
    with pytest.raises(RuntimeError, match="synthetic motion failure"):
        pool.functions()["_motion"](np.zeros(3))
    evidence = tmp_path / "agent_evidence"
    assert validate_agent_evidence(evidence) == []
    index = json.loads((evidence / "evidence-index.jsonl").read_text().strip())
    manifest = json.loads((evidence / index["manifest"]).read_text())
    assert manifest["status"] == "exception"
    assert manifest["exception"]["type"] == "RuntimeError"
    assert manifest["observation_after"]["status"] == "reused"


def test_agent_evidence_is_published_even_when_operator_media_is_disabled(tmp_path):
    source = tmp_path / "source"
    pool = _pool(source / "attempt", "fast")
    pool.functions()["_motion"](np.ones(3))
    (source / "attempt" / "video.mp4").write_bytes(b"operator-video")
    (source / "attempt" / "attempt-manifest.json").write_text(
        json.dumps({"schema_version": 1, "purpose": "stage0-exploration"}),
        encoding="utf-8",
    )

    destination = tmp_path / "published"
    publish_development_evidence(source, destination, include_media=False)
    published = destination / "attempt" / "agent_evidence"
    assert validate_agent_evidence(published) == []
    assert list(published.rglob("rgb.png"))
    assert list(published.rglob("depth.npy"))
    assert list(published.rglob("result_map_image.png"))
    assert not (destination / "attempt" / "video.mp4").exists()
    assert not list(destination.rglob("tool_trace.jsonl"))
    assert not list(destination.rglob("tool_trace/*.json"))
    catalog = json.loads(
        (destination / "agent-evidence-catalog.json").read_text(encoding="utf-8")
    )
    assert catalog["roots"][0]["operation_count"] == 1
    assert (published / "trial-summary.json").is_file()
    trace = json.loads((published / "trace.json").read_text(encoding="utf-8"))
    assert trace[0]["tool"] == "_motion"
    assert (published / "keyframes/initial_head.png").is_file()
    assert (published / "keyframes/final_head.png").is_file()
    assert (destination / "stage0/scene_snapshot_head.jpg").is_file()
    assert (destination / "stage0/scene_snapshot_left_wrist.jpg").is_file()
    assert (destination / "stage0/scene_snapshot_right_wrist.jpg").is_file()


def test_external_timeout_is_sealed_as_terminal_failed_tool_evidence(tmp_path):
    output = tmp_path / "attempt"
    pool = _pool(output, "fast")
    pool.functions()["_motion"](np.ones(3))
    evidence = output / "agent_evidence"
    index_path = evidence / "evidence-index.jsonl"
    record = json.loads(index_path.read_text(encoding="utf-8"))
    manifest_path = evidence / record["manifest"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = "running"
    manifest["evidence_complete"] = False
    for key in (
        "duration_s", "failure_code", "result", "planner", "exception",
        "observation_after",
    ):
        manifest.pop(key, None)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    index_path.write_text("", encoding="utf-8")

    assert seal_interrupted_agent_evidence(evidence) == [record["operation_id"]]
    assert validate_agent_evidence(evidence) == []
    sealed_record = json.loads(index_path.read_text(encoding="utf-8"))
    assert sealed_record["status"] == "interrupted"
    assert sealed_record["failure_code"] == "POLICY_EXECUTION_INTERRUPTED"


def test_external_timeout_archives_unreferenced_partial_observation(tmp_path):
    output = tmp_path / "attempt"
    pool = _pool(output, "fast")
    pool.functions()["_motion"](np.ones(3))
    evidence = output / "agent_evidence"
    partial = evidence / "observations/obs_999999"
    (partial / "head_camera").mkdir(parents=True)
    (partial / "head_camera/rgb.png").write_bytes(b"partial")

    seal_interrupted_agent_evidence(evidence)

    assert not partial.exists()
    archived = (
        output
        / "agent_evidence-interrupted-partials/observations/obs_999999"
    )
    assert (archived / "head_camera/rgb.png").read_bytes() == b"partial"
    record = json.loads((archived / "partial-evidence.json").read_text())
    assert record["status"] == "interrupted_before_observation_commit"
    assert validate_agent_evidence(evidence) == []


def test_integrity_gate_rejects_missing_agent_evidence_artifact(tmp_path):
    source = tmp_path / "source"
    pool = _pool(source / "attempt", "full")
    pool.functions()["_motion"](np.ones(3))
    victim = next((source / "attempt" / "agent_evidence").rglob("rgb.png"))
    victim.unlink()
    with pytest.raises(RuntimeError, match="incomplete Agent evidence"):
        publish_development_evidence(source, tmp_path / "published")


def test_integrity_gate_does_not_trust_complete_flag_or_array_metadata(tmp_path):
    output = tmp_path / "attempt"
    pool = _pool(output, "fast")
    pool.functions()["_motion"](np.ones(3))
    evidence = output / "agent_evidence"

    observation_path = evidence / "observations" / "obs_000001" / "observation.json"
    observation = json.loads(observation_path.read_text(encoding="utf-8"))
    observation["cameras"].pop("right_wrist_camera")
    observation_path.write_text(json.dumps(observation), encoding="utf-8")

    issues = validate_agent_evidence(evidence)
    assert any("camera set is incomplete" in issue for issue in issues)
    assert any("right_wrist_camera missing" in issue for issue in issues)

    manifest_path = next((evidence / "operations").glob("*/manifest.json"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    array_record = manifest["arguments"]["target"]["array"]
    array_record["shape"] = [999]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    issues = validate_agent_evidence(evidence)
    assert any("shape mismatch" in issue for issue in issues)


def test_integrity_gate_rejects_path_escape(tmp_path):
    output = tmp_path / "attempt"
    pool = _pool(output, "full")
    pool.functions()["_motion"](np.ones(3))
    evidence = output / "agent_evidence"
    index_path = evidence / "evidence-index.jsonl"
    record = json.loads(index_path.read_text(encoding="utf-8"))
    record["manifest"] = "../../outside.json"
    index_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    assert any("unsafe manifest path" in issue for issue in validate_agent_evidence(evidence))


def test_integrity_gate_rejects_unfinished_unindexed_operation(tmp_path):
    output = tmp_path / "attempt"
    pool = _pool(output, "diagnostic")
    pool.functions()["_motion"](np.ones(3))
    evidence = output / "agent_evidence"
    unfinished = evidence / "operations" / "move_hand_999999" / "manifest.json"
    unfinished.parent.mkdir(parents=True)
    unfinished.write_text(
        json.dumps({"status": "running", "evidence_complete": False}),
        encoding="utf-8",
    )
    issues = validate_agent_evidence(evidence)
    assert any("unindexed operation manifest" in issue for issue in issues)


def test_integrity_gate_rejects_empty_operation_index(tmp_path):
    evidence = tmp_path / "agent_evidence"
    evidence.mkdir()
    (evidence / "protocol.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "mode_invariant": True,
                "cameras": list(CAMERA_NAMES),
                "camera_payload": [
                    "rgb",
                    "metric_depth",
                    "intrinsics",
                    "extrinsics_world",
                    "extrinsics_base",
                ],
            }
        ),
        encoding="utf-8",
    )
    (evidence / "evidence-index.jsonl").write_text("", encoding="utf-8")
    assert "evidence index contains no Tool operations" in validate_agent_evidence(
        evidence
    )


def test_object_array_arguments_do_not_poison_following_operation(tmp_path):
    pool = _pool(tmp_path, "fast")
    motion = pool.functions()["_motion"]
    assert motion(np.asarray(None))["success"]
    assert motion(np.array([1., 2., 3.]))["success"]
    assert validate_agent_evidence(tmp_path / "agent_evidence") == []
    manifests = sorted((tmp_path / "agent_evidence/operations").glob("*/manifest.json"))
    argument = json.loads(manifests[0].read_text())["arguments"]["target"]
    assert argument == {"object_array": {"shape": [], "values": None}}


@pytest.mark.parametrize("failure_phase", ["begin", "finish"])
def test_recording_failure_releases_active_operation(tmp_path, monkeypatch, failure_phase):
    pool = _pool(tmp_path, "fast")
    recorder = pool._agent_evidence
    original = recorder._externalize
    def fail(value, directory, stem, **kwargs):
        if stem == ("argument" if failure_phase == "begin" else "result"):
            raise OSError("synthetic evidence write failure")
        return original(value, directory, stem, **kwargs)
    monkeypatch.setattr(recorder, "_externalize", fail)
    motion = pool.functions()["_motion"]
    if failure_phase == "begin":
        with pytest.raises(OSError, match="synthetic"):
            motion(np.ones(3))
    else:
        assert motion(np.ones(3))["success"]
    assert recorder._active_operation_id is None
    monkeypatch.setattr(recorder, "_externalize", original)
    assert motion(np.ones(3))["success"]
    if failure_phase == "finish":
        assert validate_agent_evidence(tmp_path / "agent_evidence")


@pytest.mark.parametrize("status", ["running", "interrupted", "abandoned", "infrastructure_failed"])
def test_unscored_attempt_is_not_sealed_or_published(tmp_path, status):
    source = tmp_path / "development"
    attempt = source / "seed_01/attempts/attempt_001"
    native = attempt / "oracle/run"
    pool = _pool(native, "fast")
    pool.functions()["_motion"](np.ones(3))
    (attempt / "attempt-manifest.json").write_text(json.dumps({"status": status}))
    index = native / "agent_evidence/evidence-index.jsonl"
    index.write_text(index.read_text() * 2)
    original = index.read_bytes()
    destination = tmp_path / "published"
    stale = destination / attempt.relative_to(source)
    stale.mkdir(parents=True)
    (stale / "old.json").write_text('{}')
    publish_development_evidence(source, destination)
    assert not stale.exists()
    assert index.read_bytes() == original
    assert not list(destination.rglob("agent_evidence"))

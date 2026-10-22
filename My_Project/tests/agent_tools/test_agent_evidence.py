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


@pytest.fixture(autouse=True)
def configured_test_tool(monkeypatch):
    from robolab.agent_tools.evidence_profiles import PROFILES, EvidenceProfile, MANIPULATION
    monkeypatch.setitem(PROFILES, "_motion", EvidenceProfile(
        MANIPULATION, before=True, after=True, phases=("cartesian_motion_result",)))


class _Runtime:
    def __init__(self) -> None:
        self.sim_step = 10

    def capture_public_observation(self, camera_payloads=None):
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
    # Exercise the recorded document, including externalization, rather than
    # just checking the in-memory event producer's field ordering.
    keys = list(manifest)
    assert keys.index("result") < keys.index("state_before")
    assert keys.index("exception") < keys.index("state_before")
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


def test_room_destination_iteration_order_survives_recording_and_actor_read(tmp_path):
    from robolab.agent_tools import create_default_registry
    from robolab.core.navigation.agent_tool.room_graph import load_room_config, world_destinations
    from robolab.benchmark.workspace_tools import execute_workspace_tool

    destinations = world_destinations(load_room_config(), [0, 0])
    capability = _Capability()
    capability.get_room_context = lambda: {"destinations_world_xyyaw": destinations}
    source = tmp_path / "native"
    context = ToolContext(runtime=capability, perception=capability, motion=capability,
        manipulation=capability, navigation=capability, platform=capability,
        diagnostic_output_dir=source, diagnostic_level="fast")
    pool = create_default_registry().bind(("lift2.get_room_context@1",), context)
    actual = pool.functions()["get_room_context"]()["destinations_world_xyyaw"]
    assert list(actual["kitchen"])[0] == "transfer"

    workspace = tmp_path / "actor"
    for name in ("inputs", "outputs", "evidence"):
        (workspace / name).mkdir(parents=True)
    visible = workspace / "evidence" / "trial"
    publish_development_evidence(source, visible)
    manifest = next(visible.glob("agent_evidence/operations/*/manifest.json"))
    response = json.loads(execute_workspace_tool(workspace, "read_file", json.dumps({
        "path": str(manifest.relative_to(workspace)),
    })))
    assert response["ok"], response
    observed = json.loads(response["content"])["result"]["destinations_world_xyyaw"]
    assert list(observed) == list(actual)
    for room in actual:
        assert list(observed[room]) == list(actual[room])
        assert list(observed[room].values()) == list(actual[room].values())


def _inspect_in_task_tmp(root, output, body):
    """Run the fixture producer in the same namespace as a real replay worker."""
    import subprocess, sys
    script = '''import json, sys, runpy
from pathlib import Path
from robolab.benchmark.landlock_exec import enter_task_tmp
root, output = Path(sys.argv[1]), Path(sys.argv[2])
enter_task_tmp(root / 'task/tmp', {root: root})
fixtures = runpy.run_path(sys.argv[3])
''' + body
    result = subprocess.run([sys.executable, '-c', script, str(root), str(output), __file__],
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_repl_public_image_path_is_readable_through_real_workspace_cli(tmp_path):
    from robolab.benchmark.aspire import ReplayService
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    workspace = tmp_path / 'workspace'
    (workspace / 'inputs').mkdir(parents=True)
    (workspace / 'outputs').mkdir()
    task_root = tmp_path / 'task'
    task_root.mkdir()
    from robolab.benchmark.readonly_evidence import bind_task_tmp, task_host_path
    bind_task_tmp(workspace, task_root / 'tmp')

    class Executor:
        def inspect(self, code, seed, output, session, *, start, phase):
            # Use the production recorder and publisher, including image copying.
            return _inspect_in_task_tmp(tmp_path, output, '''
import os
import numpy as np
from PIL import Image
os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = '/tmp/api-public'
pool = fixtures['_pool'](output / 'run', 'fast')
public = Path('/tmp/api-public/map.png')
public.parent.mkdir()
Image.new('RGB', (5, 4)).save(public)
pool._context.motion.public_artifact = public
value = pool.functions()['_motion'](np.array([1., 2., 3.]), arm=1)
print(json.dumps({'ok': True, 'stdout': str(value['map_image']) + '\\n',
                  'stderr': 'private path: /home/private/config.yaml\\n'}))
''')

    service = ReplayService(Executor(), workspace, task_root, [1, 2, 3, 4], phase='aspire_fix_loop')
    try:
        shell = json.loads(execute_workspace_tool(workspace, 'bash', json.dumps({
            'command': "printf 'get_room_context()' | python inputs/replay.py --seed 1 --interactive"})))
        assert shell['ok'], shell
        reply = json.loads(shell['stdout'])
        image_path = reply['stdout'].strip()
        assert Path(image_path).is_absolute(), reply
        assert task_host_path(workspace, Path(image_path)).is_file()
        viewed = execute_workspace_tool(workspace, 'read_file', json.dumps({'path': image_path}))
        assert viewed[1]['image_url'].startswith('data:image/png;base64,')
        assert reply['stderr'] == 'private path: /home/private/config.yaml\n'
        manifests = list((workspace / reply['evidence']).glob('**/operations/*/manifest.json'))
        assert manifests and all('source_path' in p.read_text() for p in manifests)
        shell_read = json.loads(execute_workspace_tool(workspace, 'bash', json.dumps({'command': 'test -r ' + __import__('shlex').quote(image_path)})))
        assert shell_read['ok'], shell_read
    finally:
        service.close()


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


@pytest.mark.parametrize("status", ["unknown", "complete", "policy_timeout", "policy_execution_error"])
def test_agent_evidence_is_published_even_when_operator_media_is_disabled(tmp_path, status):
    source = tmp_path / "source"
    pool = _pool(source / "attempt", "fast")
    pool.functions()["_motion"](np.ones(3))
    (source / "attempt" / "video.mp4").write_bytes(b"operator-video")
    (source / "attempt" / "attempt-manifest.json").write_text(
        json.dumps({"schema_version": 1, "purpose": "stage0-exploration",
                    "status": status}),
        encoding="utf-8",
    )

    destination = tmp_path / "reasoning/evo/evidence"
    publish_development_evidence(source, destination, include_media=False, scene_snapshot=True)
    published = destination / "attempt" / "agent_evidence"
    assert validate_agent_evidence(published) == []
    assert list(published.rglob("rgb.png"))
    assert list(published.rglob("depth.npz"))
    for item in published.rglob("depth.npz"):
        original = source / item.relative_to(destination)
        assert item.samefile(original)
        assert item.stat().st_mode & 0o222 == 0
        assert item.read_bytes() == original.read_bytes()
    assert validate_agent_evidence(source / "attempt/agent_evidence") == []
    assert list(published.rglob("result_map_image.png"))
    assert not (destination / "attempt" / "video.mp4").exists()
    assert not list(destination.rglob("tool_trace.jsonl"))
    assert not list(destination.rglob("tool_trace/*.json"))
    index = (published / "evidence-index.jsonl").read_text()
    assert index == (source / "attempt/agent_evidence/evidence-index.jsonl").read_text()
    manifest_path = json.loads(index.strip())["manifest"]
    assert (published / manifest_path).read_bytes() == (source / "attempt/agent_evidence" / manifest_path).read_bytes()
    assert json.loads((published / manifest_path).read_text())["public_name"] == "_motion"
    assert not (published / "trace.json").exists()
    assert (destination / "stage0/scene_snapshot_head.png").is_file()
    assert (destination / "stage0/scene_snapshot_left_wrist.png").is_file()
    assert (destination / "stage0/scene_snapshot_right_wrist.png").is_file()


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


def test_publication_preserves_missing_evidence_without_inventing_artifacts(tmp_path):
    source = tmp_path / "source"
    pool = _pool(source / "attempt", "full")
    pool.functions()["_motion"](np.ones(3))
    victim = next((source / "attempt" / "agent_evidence").rglob("rgb.png"))
    victim.unlink()
    publish_development_evidence(source, tmp_path / "published")
    assert not (tmp_path / "published" / victim.relative_to(source)).exists()
    assert validate_agent_evidence(tmp_path / "published/attempt/agent_evidence")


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
def test_publication_preserves_native_interrupted_evidence_and_status(tmp_path, status):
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
    assert stale.exists()  # Publication does not delete native history.
    assert index.read_bytes() == original
    assert list(destination.rglob("agent_evidence"))


def test_every_public_tool_has_an_explicit_capture_policy():
    from robolab.agent_tools import create_default_registry
    from robolab.agent_tools.evidence_profiles import PROFILES
    names = {row['public_name'] for row in create_default_registry().manifest()}
    assert names <= PROFILES.keys()


@pytest.mark.parametrize('name,expected', [
    ('solve_ik', {}), ('get_env_observation', {}),
    ('navigate_relative', {'head_camera': 'rgb'}),
    *[(name, {'head_camera': 'rgb', 'left_wrist_camera': 'rgb', 'right_wrist_camera': 'rgb'})
      for name in ('move_hand', 'move_to_joint_positions', 'goto_home_joint_position',
                   'lift_arm', 'open_gripper', 'close_gripper')],
    ('grasp_object', {'head_camera': 'rgbd', 'left_wrist_camera': 'rgb', 'right_wrist_camera': 'rgb'}),
])
def test_capture_policy_selects_only_required_arrays(tmp_path, name, expected):
    from robolab.agent_tools.evidence_profiles import PROFILES
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    recorder = AgentEvidenceRecorder(tmp_path)
    recorder._profile = PROFILES[name]
    runtime = _Runtime()
    calls = []
    original = runtime.capture_public_observation
    def capture(camera_payloads=None):
        calls.append(camera_payloads)
        return original(camera_payloads)
    runtime.capture_public_observation = capture
    # Recorder resolves the simulator through the capability runtime.
    capability = _Capability()
    from robolab.core.runtime.lift2 import Lift2RuntimeFacade
    capability.runtime = Lift2RuntimeFacade(runtime)
    from types import SimpleNamespace
    observation = recorder._capture_observation(SimpleNamespace(runtime=capability), recorder.operations_dir)
    assert observation['complete'] is True
    if not expected:
        assert observation['status'] == 'not_requested'
        assert not calls
    else:
        assert calls == [expected]
        assert set(observation['cameras']) == set(expected)
        for camera, mode in expected.items():
            assert ('depth' in observation['cameras'][camera]) == (mode == 'rgbd')


def test_returned_rgb_is_lossless_and_does_not_render(tmp_path):
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    recorder = AgentEvidenceRecorder(tmp_path)
    rgb = np.arange(72, dtype=np.uint8).reshape(4,6,3)
    value = recorder._externalize((rgb, np.ones((4,6), np.float32)), recorder.operations_dir, 'result')
    record = value[0]['public_file']
    assert np.array_equal(np.array(Image.open(recorder.root / record['path'])), rgb)
    assert value[1]['array']['shape'] == [4,6]


def test_stage0_uses_tool_return_without_extra_camera_capture(tmp_path):
    source = tmp_path/'task/development'
    run = source/'attempt/run'
    run.mkdir(parents=True)
    (run.parent/'attempt-manifest.json').write_text(json.dumps({'status':'complete','purpose':'stage0-exploration'}))
    capability = _Capability()
    def forbidden(*args, **kwargs):
        raise AssertionError('observation Tool must not trigger another camera acquisition')
    capability.runtime.capture_public_observation = forbidden
    rgb = np.arange(72,dtype=np.uint8).reshape(4,6,3)
    def get_env_observation(ctx):
        return rgb, np.ones((4,6),np.float32)
    context = ToolContext(runtime=capability, perception=capability, motion=capability,
                          manipulation=capability, navigation=capability, platform=capability,
                          diagnostic_output_dir=run, diagnostic_level='fast')
    registry = ToolRegistry((definition('test.observe@1', get_env_observation, summary='observation', conformance_ref='test'),))
    returned = registry.bind(('test.observe@1',),context).functions()['get_env_observation']()
    assert returned[0] is rgb
    assert validate_agent_evidence(run/'agent_evidence') == []
    destination = tmp_path/'task/reasoning/actor/evidence/scene'
    for name in ('inputs','outputs'):
        (destination.parent/name).mkdir(parents=True)
    publish_development_evidence(source, destination, scene_snapshot=True)
    summary=json.loads((destination/'stage0/stage0-summary.json').read_text())
    assert list(summary['cameras']) == ['head_camera']
    assert np.array_equal(np.array(Image.open(destination/summary['cameras']['head_camera'])),rgb)


def test_archived_evidence_keeps_its_recorded_capture_policy(tmp_path, monkeypatch):
    from robolab.agent_tools.evidence_profiles import PROFILES, EvidenceProfile, MOTION_RGB
    pool = _pool(tmp_path, 'fast')
    pool.functions()['_motion'](np.ones(3))
    root = tmp_path / 'agent_evidence'
    monkeypatch.setitem(PROFILES, '_motion', EvidenceProfile(MOTION_RGB, before=True, after=True))
    assert validate_agent_evidence(root) == []


def test_validator_rejects_missing_tool_required_camera(tmp_path):
    pool = _pool(tmp_path, 'fast')
    pool.functions()['_motion'](np.array([1.0,2.0,3.0]))
    root=tmp_path/'agent_evidence'
    index=json.loads((root/'evidence-index.jsonl').read_text().strip())
    path=root/index['manifest']
    manifest=json.loads(path.read_text())
    before=manifest['observation_before']
    before['camera_payloads'].pop('right_wrist_camera')
    before['cameras'].pop('right_wrist_camera')
    path.write_text(json.dumps(manifest))
    assert any('Tool capture policy' in item for item in validate_agent_evidence(root))


def test_program_failure_before_first_tool_keeps_empty_trace_and_real_error(tmp_path):
    source=tmp_path/'native'
    _pool(source,'fast')
    (source/'stderr.txt').write_text('RuntimeError: failed before any Tool call')
    (source/'trial-result.json').write_text(json.dumps({'execution_success':False,'status':'complete'}))
    destination=tmp_path/'public'
    publish_development_evidence(source,destination)
    assert not (destination/'agent_evidence/evidence-index.jsonl').exists()
    assert (destination/'agent_evidence/protocol.json').exists()
    assert 'failed before any Tool' in (destination/'stderr.txt').read_text()
    assert not (destination/'trial-result.json').exists()
    from robolab.benchmark.aspire import public_summary
    summary=public_summary({'candidates':[{'candidate':'A','trials':[
        json.loads((source/'trial-result.json').read_text())]}]},tmp_path,destination)
    assert summary['candidates'][0]['trials'][0]['execution_success'] is False


def test_scene_views_come_from_latest_attempt_after_interrupted_capture(tmp_path):
    source=tmp_path/'native'
    _pool(source/'attempts/001','fast')
    current=_pool(source/'attempts/002','fast')
    current.functions()['_motion'](np.ones(3))
    destination=tmp_path/'public'
    publish_development_evidence(source,destination,scene_snapshot=True)
    summary=json.loads((destination/'stage0/stage0-summary.json').read_text())
    assert 'attempts/002' in summary['source_evidence_index']
    assert all((destination/path).is_file() for path in summary['cameras'].values())


def test_publication_keeps_code_and_logs_exact_and_removes_stale_views(tmp_path):
    source=tmp_path/'native';source.mkdir()
    code=b"from pathlib import Path\np=Path('/tmp/task-code.py')\n"
    (source/'code.py').write_bytes(code)
    (source/'stdout.txt').write_text('/tmp/task-code.py\n/home/public/file\n')
    (source/'summary.txt').write_text('first')
    (source/'video_combined_wrist.mp4').write_bytes(b'public camera stream')
    (source/'private-config.json').write_text('{"private": true}')
    (source/'trace.json').write_text('[{"result": {"artifact": "public.png", "source_path": "public observation"}}]')
    destination=tmp_path/'published'
    publish_development_evidence(source,destination)
    before=(destination/'code.py').stat().st_ino
    (source/'summary.txt').unlink()
    publish_development_evidence(source,destination)
    assert (destination/'code.py').read_bytes()==code
    assert (destination/'code.py').stat().st_ino==before
    assert (destination/'stdout.txt').read_bytes()==(source/'stdout.txt').read_bytes()
    assert not (destination/'summary.txt').exists()
    assert (destination/'video_combined_wrist.mp4').read_bytes()==b'public camera stream'
    assert not (destination/'private-config.json').exists()
    assert (destination/'trace.json').read_bytes()==(source/'trace.json').read_bytes()


def test_public_api_documents_arrays_and_images_are_copied_without_conversion(tmp_path):
    from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
    native=tmp_path/'native';recorder=AgentEvidenceRecorder(native)
    for filename, data in [('notes.md',b'# public API note\n'),('measurements.csv',b'x,y\n1,2\n'),('run.log',b'public log\n')]:
        source=native/filename;source.write_bytes(data)
        value=recorder._externalize(str(source),recorder.operations_dir/'data',filename,allow_public_artifacts=True)
        record=value['public_file']
        assert (recorder.root/record['path']).read_bytes()==data
    image=native/'rgba.png';Image.new('RGBA',(8,8),(12,34,56,78)).save(image)
    record=recorder._externalize(str(image),recorder.operations_dir/'data','rgba',allow_public_artifacts=True)['public_file']
    assert (recorder.root/record['path']).read_bytes()==image.read_bytes()


def test_public_observation_can_be_read_in_the_same_bash_replay(tmp_path):
    import shlex
    from robolab.benchmark.aspire import ReplayService
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    from robolab.benchmark.readonly_evidence import bind_task_tmp
    workspace=tmp_path/'workspace'
    (workspace/'inputs').mkdir(parents=True);(workspace/'outputs').mkdir()
    task=tmp_path/'task';task.mkdir()
    bind_task_tmp(workspace, task / 'tmp')
    class Executor:
        def inspect(self, code, seed, output, session, *, start, phase):
            return _inspect_in_task_tmp(tmp_path, output, '''
import contextlib, io, os
import numpy as np
from robolab.core.runtime.isaac_lift2 import IsaacLift2Runtime
from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
from robolab.agent_tools.agent_evidence import AgentEvidenceRecorder
os.environ['ROBOLAB_PUBLIC_OUTPUT_DIR'] = '/tmp/public-observation'
runtime = IsaacLift2Runtime.__new__(IsaacLift2Runtime)
runtime.output_dir = str(output / 'run')
runtime.evaluation_mode = 'fast'
runtime.get_camera_observation = lambda name: {'images': {'rgb': np.full((4, 5, 3), 127, dtype=np.uint8)}}
capability = Lift2ToolCapabilities(runtime)
stream = io.StringIO()
with contextlib.redirect_stdout(stream):
    capability.save_current_observation('scene')
recorder = AgentEvidenceRecorder(output / 'run')
event = recorder._externalize(capability.diagnostic_events_since(0), recorder.root / 'data', 'save', allow_public_artifacts=True)
assert event[0]['public_files'][0]['public_file']['source_path'].startswith('/tmp/public-observation/')
print(json.dumps({'ok': True, 'stdout': stream.getvalue(), 'stderr': ''}))
''')
    service=ReplayService(Executor(),workspace,task,[1,2,3,4],phase='aspire_fix_loop')
    try:
        # One restricted shell: the image does not exist when its policy is installed.
        command="printf 'save_current_observation(\"scene\")' | python inputs/replay.py --seed 1 --interactive > outputs/reply.json\n"
        command+='python -c '+shlex.quote("import json; from pathlib import Path; from PIL import Image; r=json.loads(Path('outputs/reply.json').read_text()); p=r['stdout'].strip().split(': ',1)[1]; print(Image.open(p).size)")
        result=json.loads(execute_workspace_tool(workspace,'bash',json.dumps({'command':command})))
        assert result['ok'],result
        assert result['stdout'].strip()=='(5, 4)'
    finally:
        service.close()


def test_upstream_trace_analyzer_reads_published_lift2_evidence(tmp_path):
    import subprocess, sys
    from robolab.benchmark.aspire_execution import ROOT
    workspace=tmp_path/'workspace';(workspace/'inputs').mkdir(parents=True)
    native=tmp_path/'native';pool=_pool(native,'fast')
    pool.functions()['_motion'](np.zeros(3))
    target=workspace/'evidence/iter_00/candidate_A/seed_01'
    publish_development_evidence(native,target)
    summary={'candidates':[{'candidate':'candidate_A','success_rate':1.,'mean_progress_score':1.,
        'success_count':1,'trial_count':1,'missing_seeds':[],
        'trials':[{'instance_id':1,'status':'complete','task_completed':True,'progress_score':1.,
                   'evidence':str(target.relative_to(workspace))}]}]}
    path=workspace/'inputs/iter_00.json';path.write_text(json.dumps(summary))
    result=subprocess.run([sys.executable,str(ROOT/'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'),
        '--iter-dir',str(target.parent.parent),'--summary',str(path)],capture_output=True,text=True,check=True)
    assert 'candidate_A: progress=1.0 task_success_rate=1.0 (1/1)' in result.stdout
    assert '_motion' in result.stdout and 'manifest.json' in result.stdout
    assert 'forbidden_object_truth' not in result.stdout

    relative=subprocess.run([sys.executable,str(ROOT/'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'),
        '--iter-dir','evidence/iter_00','--summary','inputs/iter_00.json'],cwd=workspace,
        capture_output=True,text=True,check=True)
    assert result.stdout.replace(str(workspace)+'/', '') == relative.stdout


def test_trace_analysis_distinguishes_execution_errors_from_task_failure(tmp_path):
    import subprocess, sys
    from robolab.benchmark.aspire_execution import ROOT
    workspace = tmp_path / 'workspace'
    (workspace / 'inputs').mkdir(parents=True)
    trials = []
    for seed, executed, status in [(1, False, 'complete'), (2, True, 'complete'),
                                   (3, False, 'policy_timeout')]:
        evidence = f'evidence/iter_00/candidate_A/seed_{seed:02d}'
        trial = dict(instance_id=seed, status=status, execution_success=executed,
                     task_completed=False, evidence=evidence)
        if status == 'complete':
            trial['sandbox_rc'] = 0 if executed else 1
            native = tmp_path / f'native-{seed}' / f'trial_01_sandboxrc_{trial["sandbox_rc"]}_reward_0.000_taskcompleted_0'
            native.mkdir(parents=True)
            stderr = '' if executed else 'ValueError: operands could not be broadcast together'
            (native / 'summary.txt').write_text(f'Environment response:\n  Stdout: done\n  Stderr: {stderr}\n  Reward: 0.0\n')
            publish_development_evidence(native.parent, workspace / evidence)
        else:
            trial['error'] = 'policy execution deadline exceeded'
        trials.append(trial)
    summary = {'candidates': [dict(candidate='candidate_A', success_rate=0.,
        success_count=0, trial_count=3, trials=trials)]}
    (workspace / 'inputs/iter_00.json').write_text(json.dumps(summary))
    result = subprocess.run([sys.executable, str(ROOT / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'),
        '--iter-dir', 'evidence/iter_00', '--summary', 'inputs/iter_00.json'], cwd=workspace,
        capture_output=True, text=True, check=True)
    assert 'seed=1 status=complete execution_success=False sandbox_rc=1 task_completed=False' in result.stdout
    assert 'seed=2 status=complete execution_success=True sandbox_rc=0 task_completed=False' in result.stdout
    assert 'seed=3 status=policy_timeout execution_success=False' in result.stdout
    assert 'replay_error=policy execution deadline exceeded' in result.stdout
    assert 'error=None' not in result.stdout
    paths = [line.strip().split('program_output=', 1)[1].split(' (Environment response:', 1)[0]
             for line in result.stdout.splitlines() if 'program_output=' in line]
    assert len(paths) == 2
    assert all((workspace / path).is_file() for path in paths)
    assert 'ValueError' in (workspace / paths[0]).read_text()
    assert 'ValueError' not in (workspace / paths[1]).read_text()


def test_trace_analysis_summarizes_navigation_attempts_without_changing_evidence(tmp_path):
    import subprocess, sys
    from robolab.benchmark.aspire_execution import ROOT
    workspace=tmp_path/'workspace';(workspace/'inputs').mkdir(parents=True)
    native=tmp_path/'native'
    capability=_Capability()
    attempts=[{'failure_code':'GOAL_IN_COLLISION','path_xyyaw':[[i,0,0] for i in range(200)]},
              {'failure_code':'GOAL_IN_COLLISION','path_xyyaw':[]},
              {'failure_code':'TRACKING_FAILED','path_xyyaw':[[0,0,0],[1,0,0]]}]
    returned={'success':False,'failure_code':'ALL_CANDIDATES_UNREACHABLE',
              'requested_goal_pose':[1,2,0],'final_pose':[0,0,0],'candidate_attempts':attempts}
    def navigate_to_pose(ctx):
        return returned
    context=ToolContext(runtime=capability,motion=capability,manipulation=capability,
        perception=capability,navigation=capability,platform=capability,
        diagnostic_output_dir=native,diagnostic_level='fast')
    registry=ToolRegistry((definition('test.nav@1',navigate_to_pose,summary='nav',
        side_effect='robot_motion',conformance_ref='test'),))
    assert registry.bind(('test.nav@1',),context).functions()['navigate_to_pose']()==returned
    target=workspace/'evidence/iter_00/candidate_A/seed_01'
    publish_development_evidence(native,target)
    summary={'candidates':[{'candidate':'candidate_A','success_rate':0.,'success_count':0,'trial_count':1,
        'missing_seeds':[],'trials':[{'instance_id':1,'status':'complete','task_completed':False,
        'evidence':str(target.relative_to(workspace))}]}]}
    (workspace/'inputs/iter_00.json').write_text(json.dumps(summary))
    result=subprocess.run([sys.executable,str(ROOT/'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'),
        '--iter-dir','evidence/iter_00','--summary','inputs/iter_00.json'],cwd=workspace,
        capture_output=True,text=True,check=True)
    entries=[json.loads(line) for line in result.stdout.splitlines() if line.strip().startswith('{')]
    failure=next(row for row in entries if row.get('result',{}).get('failure_code')=='ALL_CANDIDATES_UNREACHABLE')
    assert failure['candidate_attempt_count']==3
    assert failure['candidate_attempt_failures']=={'GOAL_IN_COLLISION':2,'TRACKING_FAILED':1}
    assert failure['result']['requested_goal_pose']==[1,2,0]
    assert failure['result']['final_pose']==[0,0,0]
    assert 'path_xyyaw' not in result.stdout
    # The displayed path must still give the Actor the complete unmodified return.
    record=workspace/failure['record']
    assert not Path(failure['record']).is_absolute()
    assert json.loads(record.read_text())['result']==returned


def test_trace_analysis_groups_all_seeds_and_keeps_each_evidence_entrypoint(tmp_path):
    import subprocess, sys
    from robolab.benchmark.aspire_execution import ROOT
    workspace=tmp_path/'workspace';(workspace/'inputs').mkdir(parents=True)
    trials=[]
    for seed in range(1,5):
        native=tmp_path/f'native-{seed}';pool=_pool(native,'fast')
        pool.functions()['_motion'](np.zeros(3))
        target=workspace/f'evidence/iter_00/candidate_A/seed_{seed:02d}'
        publish_development_evidence(native,target)
        trials.append({'instance_id':seed,'status':'complete','task_completed':True,
                       'evidence':str(target.relative_to(workspace))})
    summary={'candidates':[{'candidate':'candidate_A','success_rate':1.,'success_count':4,
        'trial_count':4,'missing_seeds':[],'trials':trials}]}
    (workspace/'inputs/iter_00.json').write_text(json.dumps(summary))
    result=subprocess.run([sys.executable,str(ROOT/'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'),
        '--iter-dir','evidence/iter_00','--summary','inputs/iter_00.json'],cwd=workspace,
        capture_output=True,text=True,check=True)
    assert "SUCCESS: trials=4 calls={'_motion': 4}" in result.stdout
    assert 'FAILURE: trials=0 calls={}' in result.stdout
    # One representative signal section per measured outcome group, not per seed.
    assert result.stdout.count('records=')==1
    for trial in trials:
        assert f"evidence={trial['evidence']}" in result.stdout
        assert list((workspace/trial['evidence']).rglob('manifest.json'))


def test_replay_written_files_are_readable_without_duplicate_publication(tmp_path):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    from robolab.benchmark.aspire import public_summary
    from robolab.benchmark.readonly_evidence import bind_task_tmp
    native=tmp_path/'native';native.mkdir()
    program=tmp_path/'task/tmp/program/outputs';program.mkdir(parents=True)
    result=program/'measurement.txt';result.write_text('measured by the replay')
    native_result=native/'benchmark_results.json';native_result.write_text('{}')
    workspace=tmp_path/'actor';(workspace/'inputs').mkdir(parents=True);(workspace/'outputs').mkdir()
    bind_task_tmp(workspace, tmp_path/'task/tmp')
    target=workspace/'evidence/replay'
    publish_development_evidence(native,target)
    view=public_summary({'candidates':[{'candidate':'A','trials':[{
        'native_result':str(native_result), 'program_workspace':'/tmp/program'}]}]},workspace,target,native)
    assert view['candidates'][0]['trials'][0]['program_workspace']=='/tmp/program'
    read=json.loads(execute_workspace_tool(workspace,'read_file',json.dumps({'path':'/tmp/program/outputs/measurement.txt'})))
    assert read['content']=='measured by the replay'
    assert not (target/'program_workspace').exists()
    edit=json.loads(execute_workspace_tool(workspace,'write_file',json.dumps({'path':'/tmp/program/outputs/measurement.txt','content':'changed'})))
    assert edit['ok'] is False
    assert result.read_text() == 'measured by the replay'


def test_lift2_analysis_uses_real_recorded_pose_and_gripper_feedback(tmp_path):
    import importlib.util
    from robolab.agent_tools.diagnostics import pose_record
    from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
    source = Path(__file__).resolve().parents[2] / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'
    spec = importlib.util.spec_from_file_location('trace_analysis', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    capability = _Capability()
    capability.runtime.command_gripper = lambda *args, **kwargs: False
    def open_gripper(ctx, arm: int = 0):
        # Exercise the actual capability method: None return, failure in feedback.
        return Lift2ToolCapabilities.open_gripper(ctx.motion, arm)
    context = ToolContext(runtime=capability, motion=capability, manipulation=capability,
        perception=capability, navigation=capability, platform=capability,
        diagnostic_output_dir=tmp_path, diagnostic_level='fast')
    registry = ToolRegistry((definition('test.open@1', open_gripper, summary='open',
        side_effect='robot_motion', conformance_ref='test'),))
    registry.bind(('test.open@1',), context).functions()['open_gripper']()
    signals = module.lift2_signals(tmp_path / 'agent_evidence')
    assert any(row.get('feedback', {}).get('runtime_result') is False for row in signals['failures'])
    assert signals['grippers'][0]['after']['finger_joint_positions_rad'] == [0.01, 0.01]
    # Consume the producer's actual xyz_m pose schema, not an invented test schema.
    operation = next((tmp_path / 'agent_evidence/operations').glob('*/manifest.json'))
    record = json.loads(operation.read_text())
    record['public_name'] = 'move_hand'
    record['state_before']['arms']['0']['tcp_world'] = pose_record([0, 0, 0], [0, 0, 0, 1], order='xyzw')
    record['state_after']['arms']['0']['tcp_world'] = pose_record([.1, 0, 0], [0, 0, 0, 1], order='xyzw')
    record['capability_events'] = [{'arm': 0, 'target_world': pose_record([.3, 0, 0], [0, 0, 0, 1], order='xyzw')}]
    operation.write_text(json.dumps(record))
    signals = module.lift2_signals(tmp_path / 'agent_evidence')
    assert any(row.get('displacement_m') == pytest.approx(.1) for row in signals['motions'])
    assert any(row.get('target_error_m') == pytest.approx(.2) for row in signals['motions'])


def test_lift2_analysis_counts_nested_sam3_events_and_actual_score_rejections(tmp_path):
    import importlib.util
    from robolab.agent_tools.tools.perception import get_object_pose, get_sam3_mask, segment_sam3_text_prompt, segment_sam3_point_prompt
    from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
    source = Path(__file__).resolve().parents[2] / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'
    spec = importlib.util.spec_from_file_location('trace_analysis', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    class PerceptionCapability(_Capability, Lift2ToolCapabilities):
        pass
    capability = PerceptionCapability()
    capability.runtime.get_camera_observation = lambda name: capability.runtime.capture_public_observation()['cameras'][name]
    capability.sam3_segment = lambda image, text_prompt: [] if text_prompt.startswith('empty') else [
        {'score': .07, 'mask': np.ones((6, 8), dtype=bool)}]
    capability.sam3_point_segment = lambda image, point: []
    context = ToolContext(runtime=capability, motion=capability, manipulation=capability,
        perception=capability, navigation=capability, platform=capability,
        diagnostic_output_dir=tmp_path, diagnostic_level='fast')
    functions = (get_object_pose, get_sam3_mask, segment_sam3_text_prompt, segment_sam3_point_prompt)
    definitions = tuple(definition('test.' + fn.__name__ + '@1', fn, summary=fn.__name__,
        side_effect='read', conformance_ref='test') for fn in functions)
    tools = ToolRegistry(definitions).bind(tuple(d.spec.tool_id for d in definitions), context).functions()
    assert tools['get_object_pose']('low score') == (None,) * 5
    # A low default debug-mask score is not itself a consumer rejection:
    # get_sam3_mask returns the detected mask without applying that threshold.
    assert tools['get_sam3_mask']('nonempty mask') == 48
    with pytest.raises(ValueError, match='No sam3 detections'):
        tools['get_sam3_mask']('empty nested')
    image = np.zeros((6, 8, 3), dtype=np.uint8)
    assert tools['segment_sam3_text_prompt'](image, 'empty direct') == []
    assert tools['segment_sam3_point_prompt'](image, (2., 3.)) == []
    signals = module.lift2_signals(tmp_path / 'agent_evidence')
    assert signals['segmentation_calls'] == 5
    assert signals['empty_segmentations'] == 3
    assert signals['segmentation_rejections'] == 1
    assert signals['segmentation_prompts'] == {'low score', 'nonempty mask', 'empty nested', 'empty direct'}


def test_lift2_analysis_pairs_composite_motion_with_its_phase_snapshot(tmp_path):
    import importlib.util
    from robolab.agent_tools.diagnostics import pose_record
    source = Path(__file__).resolve().parents[2] / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'
    spec = importlib.util.spec_from_file_location('trace_analysis', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    def pose(z):
        return pose_record([0, 0, z], [0, 0, 0, 1], order='xyzw')
    def state(z):
        return {'arms': {'0': {'tcp_world': pose(z)}}}
    # The robot reaches each target, then moves elsewhere later in the same
    # public grasp_object call. Its final pose cannot measure earlier phases.
    record = {
        'public_name': 'grasp_object', 'side_effect': 'robot_motion',
        'status': 'completed', 'result': {'success': True},
        'state_before': state(.8), 'state_after': state(1.101),
        'capability_events': [
            {'phase': 'cartesian_motion_request', 'arm': 0, 'target_world': pose(1.06)},
            {'phase': 'grasp_phase', 'phase_name': 'pregrasp_execute', 'arm': 0, 'reached': True},
            {'phase': 'solve_ik', 'arm': 0, 'offset_translation_m': [0., 0., 0.],
             'target_world': pose_record([0, 0, 1.], [1, 0, 0, 0], order='wxyz')},
            {'phase': 'grasp_phase', 'phase_name': 'grasp_execute', 'arm': 0, 'reached': True},
            {'phase': 'lift_target', 'arm': 0, 'target_tcp_world': pose(1.1)},
            {'phase': 'postgrasp_carriage_lift_result', 'arm': 0, 'reached': True},
            {'phase': 'solve_ik', 'arm': 0, 'offset_translation_m': [0., 0., 0.],
             'target_world': pose_record([0, 0, 1.1], [1, 0, 0, 0], order='wxyz')},
            {'phase': 'grasp_phase', 'phase_name': 'postgrasp_lift', 'arm': 0, 'reached': True},
        ],
        'during': [
            {'phase': 'grasp_phase', 'phase_name': name,
             'details': {'arm': 0, 'robot_state': state(z)}}
            for name, z in [('pregrasp_execute', 1.061), ('grasp_execute', 1.001), ('postgrasp_lift', 1.101)]
        ],
    }
    record['during'].insert(2, {
        'phase': 'postgrasp_carriage_lift_result', 'phase_name': 'postgrasp_carriage_lift_result',
        'details': {'arm': 0, 'robot_state': state(1.05)},
    })
    operation = tmp_path / 'manifest.json'
    operation.write_text(json.dumps(record))
    (tmp_path / 'evidence-index.jsonl').write_text(json.dumps({'manifest': 'manifest.json'}) + '\n')
    comparisons = [row for row in module.lift2_signals(tmp_path)['motions'] if 'target_error_m' in row]
    assert len(comparisons) == 3
    assert [row['phase'] for row in comparisons] == ['pregrasp_execute', 'grasp_execute', 'postgrasp_lift']
    assert all(row['target_error_m'] == pytest.approx(.001) for row in comparisons)
    # A failed phase capture must not silently borrow the final operation pose.
    record['during'][0]['details'].pop('robot_state')
    operation.write_text(json.dumps(record))
    comparisons = [row for row in module.lift2_signals(tmp_path)['motions'] if 'target_error_m' in row]
    assert [row['phase'] for row in comparisons] == ['grasp_execute', 'postgrasp_lift']


@pytest.mark.parametrize('with_offset', [False, True])
def test_lift2_analysis_matches_the_executed_ik_solution_not_the_latest_plan(tmp_path, with_offset):
    import importlib.util
    from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
    source = Path(__file__).resolve().parents[2] / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'
    spec = importlib.util.spec_from_file_location('trace_analysis', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    capability = _Capability()
    capability._pose_report = Lift2ToolCapabilities._pose_report
    joints = np.zeros(20)
    capability.runtime.solve_lift2_ik_world = lambda position, *args, **kwargs: np.full(20, position[2])
    capability.runtime.get_joint_positions = lambda: joints.copy()
    def execute(target, **kwargs):
        joints[:] = target
        capability.runtime.sim_step += 1
        return True
    capability.runtime.move_to_joint_positions = execute
    capability.get_current_eef_pose = lambda arm: (np.array([0., 0., joints[0]]), np.array([0., 0., 0., 1.]))
    def solve_ik(ctx, position, quaternion_wxyz, arm=0, offset_translation=(0., 0., 0.)):
        return Lift2ToolCapabilities.solve_ik(ctx.motion, position, quaternion_wxyz, arm, offset_translation)
    def move_to_joint_positions(ctx, target_joint_positions):
        return Lift2ToolCapabilities.move_to_joint_positions(ctx.motion, target_joint_positions)
    context = ToolContext(runtime=capability, motion=capability, manipulation=capability,
        perception=capability, navigation=capability, platform=capability,
        diagnostic_output_dir=tmp_path, diagnostic_level='fast')
    registry = ToolRegistry((
        definition('test.ik@1', solve_ik, summary='plan', conformance_ref='test'),
        definition('test.joints@1', move_to_joint_positions, summary='execute',
                   side_effect='robot_motion', conformance_ref='test'),
    ))
    tools = registry.bind(('test.ik@1', 'test.joints@1'), context).functions()
    # Local X at a 90-degree world yaw is world Y. This offset is not a
    # translation along the world X axis and is not the gripper-center goal.
    quaternion = np.array([2**-.5, 0., 0., 2**-.5]) if with_offset else np.array([1., 0., 0., 0.])
    offset = (.1, 0., 0.) if with_offset else (0., 0., 0.)
    y = .1 if with_offset else 0.
    first = tools['solve_ik'](np.array([0., y, 1.]), quaternion, offset_translation=offset)
    tools['solve_ik'](np.array([0., y, 2.]), quaternion, offset_translation=offset)
    tools['move_to_joint_positions'](first)
    tools['move_to_joint_positions'](np.full(20, 3.))
    comparisons = [row for row in module.lift2_signals(tmp_path / 'agent_evidence')['motions']
                   if 'target_error_m' in row]
    assert len(comparisons) == 1  # The arbitrary joint command has no known Cartesian goal.
    assert comparisons[0]['target_world'] == pytest.approx([0., 0., 1.])
    assert comparisons[0]['actual_world'] == [0., 0., 1.]
    assert comparisons[0]['target_error_m'] == pytest.approx(0., abs=1e-12)


def test_lift2_analysis_counts_ik_exception_inside_a_composite_tool(tmp_path):
    import importlib.util
    from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
    source = Path(__file__).resolve().parents[2] / 'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py'
    spec = importlib.util.spec_from_file_location('trace_analysis', source)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    capability = _Capability()
    capability._pose_report = Lift2ToolCapabilities._pose_report
    def fail(*args, **kwargs):
        raise RuntimeError('unreachable IK goal')
    capability.runtime.solve_lift2_ik_world = fail
    def grasp_object(ctx):
        return Lift2ToolCapabilities.solve_ik(ctx.motion, np.ones(3), np.array([1., 0., 0., 0.]))
    context = ToolContext(runtime=capability, motion=capability, manipulation=capability,
        perception=capability, navigation=capability, platform=capability,
        diagnostic_output_dir=tmp_path, diagnostic_level='fast')
    registry = ToolRegistry((definition('test.grasp@1', grasp_object, summary='composite grasp',
        side_effect='robot_motion', conformance_ref='test'),))
    with pytest.raises(RuntimeError, match='unreachable IK goal'):
        registry.bind(('test.grasp@1',), context).functions()['grasp_object']()
    signals = module.lift2_signals(tmp_path / 'agent_evidence')
    assert signals['ik_failures'] == 1

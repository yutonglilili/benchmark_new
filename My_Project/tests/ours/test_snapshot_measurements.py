"""Analysis stays sampled, provenance-labelled, and unavailable when unsupported."""
from dataclasses import asdict
import hashlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from policies.ours.inner import evidence
from policies.ours.inner.measurements import joint_coordinate
from policies.ours.inner.snapshot import SnapshotScene
from policies.ours.pose_api import Pose
from policies.ours.privileged.backend import IsaacBackend
from policies.ours.privileged.types import Reading, Stamp
from tests.ours.test_deferred_facts import recorder, marker, captured


def sample(root, call, stamp, position, angle=0.):
    reading = Reading(Pose.world(position, Rotation.from_rotvec([0, 0, angle]).as_quat(),
                                 reference_point='entity_origin'), stamp, 'measured_fixture')
    manifest = Path(reading.save(root)['output']['artifact']['manifest_path'])
    return {'root': str(root), 'call_id': call, 'before': {'stamp': asdict(stamp), 'queries': [{
        'method': 'get_pose', 'args': ['door'], 'kwargs': {}, 'status': 'ok',
        'manifest': str(manifest.relative_to(root)), 'files_sha256': {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (manifest, manifest.parent/'arrays.npz')}}]}}


def test_endpoint_analysis_keeps_real_clocks_and_does_not_claim_a_slip_event(tmp_path):
    root = tmp_path/'facts'
    first = SnapshotScene(sample(root, 'call1', Stamp(0, 10, 10, 1.), [1., 0, 0]), audit=False)
    last = SnapshotScene(sample(root, 'call2', Stamp(0, 30, 30, 3.), [1., .2, 0], np.pi/2), audit=False)
    result = last.analyze_pose_change(first, 'door')
    np.testing.assert_allclose(result['translation_world_m'], [0, .2, 0])
    np.testing.assert_allclose(result['mean_linear_velocity_world_m_s'], [0, .1, 0])
    assert result['rotation_magnitude_rad'] == pytest.approx(np.pi/2)
    assert result['sampling_scope'] == 'endpoints_only_no_intermediate_path_or_event_time'
    assert result['first_call_id'] == 'call1' and result['last_call_id'] == 'call2'
    assert not result['translation_world_m'].flags.writeable
    with pytest.raises(ValueError, match='reversed'):
        first.analyze_pose_change(last, 'door')
    same = first.analyze_pose_change(first, 'door')
    assert same['same_simulation_stamp'] and same['mean_linear_velocity_world_m_s'] is None
    separate = SnapshotScene(sample(tmp_path/'another_run', 'call3', Stamp(0, 30, 30, 3.), [0, 0, 0]), audit=False)
    with pytest.raises(ValueError, match='same recorded execution'):
        separate.analyze_pose_change(first, 'door')


@pytest.mark.parametrize('stamp', [Stamp(1, 30, 30, 3.), Stamp(0, 30, 0, 3.)])
def test_pose_analysis_rejects_other_environments_and_reset_clocks(tmp_path, stamp):
    first = SnapshotScene(sample(tmp_path, 'a', Stamp(0, 10, 10, 1.), [0, 0, 0]), audit=False)
    last = SnapshotScene(sample(tmp_path, 'b', stamp, [0, 0, 0]), audit=False)
    with pytest.raises(ValueError):
        last.analyze_pose_change(first, 'door')


def test_joint_schema_defaults_are_used_consistently_without_guessing_a_pose():
    joint = SimpleNamespace(GetAttribute=lambda _: SimpleNamespace(Get=lambda: None))
    np.testing.assert_array_equal(IsaacBackend._joint_local_frame(joint, 0), np.eye(4))


def test_joint_analysis_supports_noncanonical_axis_and_rejects_shear():
    axis = np.array([-1., 2., 3.]); axis /= np.linalg.norm(axis)
    frame = np.eye(4); frame[:3, :3] = Rotation.from_rotvec(axis * .4).as_matrix()
    data = {'kind': 'revolute', 'axis_local': axis, 'frame0_world': np.eye(4), 'frame1_world': frame}
    result = joint_coordinate(data, {'lower': -1., 'upper': 1.})
    assert result['position'] == pytest.approx(.4)
    assert result['measurement'] == 'geometric_analysis_not_native_joint_state'
    frame[0, 1] += .2
    with pytest.raises(ValueError, match='no fitted rotation'):
        joint_coordinate(data, {'lower': -1., 'upper': 1.})


def test_one_failed_reader_keeps_other_captured_channels(tmp_path, monkeypatch):
    rec, _ = recorder(tmp_path, monkeypatch)
    def broken(_):
        raise RuntimeError('native view unavailable')
    rec.truth.get_pose = broken
    rec.capture(marker('before')); rec.finalize()
    scene = SnapshotScene(captured(rec), audit=False)
    rows = scene.available_queries()['queries']
    failed = next(q for q in rows if q['method'] == 'get_pose')
    assert failed['status'] == 'unavailable' and failed['code'] == 'reader_error'
    with pytest.raises(LookupError, match='native view unavailable'):
        scene.get_pose('object')
    assert scene.get_surface_geometry('object').data['meshes']
    rows.clear()
    assert scene.available_queries()['queries']


def test_one_serialization_error_is_not_a_successful_zero_reading(tmp_path, monkeypatch):
    rec, _ = recorder(tmp_path, monkeypatch)
    original = Reading.save
    def save(reading, *args, **kwargs):
        if 'position' in reading.data:
            raise OSError('controlled storage error')
        return original(reading, *args, **kwargs)
    monkeypatch.setattr(Reading, 'save', save)
    rec.capture(marker('before')); rec.finalize()
    scene = SnapshotScene(captured(rec), audit=False)
    with pytest.raises(LookupError, match='serialization_error'):
        scene.get_pose('object')
    assert scene.get_surface_geometry('object').data['meshes']


def test_published_api_can_import_analysis_helper_without_simulator_access(tmp_path):
    workspace = tmp_path/'workspace'
    class Campaign:
        seeds = {'development': [1, 2, 3, 4]}
        settings = {'inner_mode': 'privileged'}
        def publish(self, workspace, name, value, *, text=False):
            import json
            p = workspace/'inputs'/name;p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(value if text else json.dumps(value))
            return str(p.relative_to(workspace))
    facts = sample(tmp_path/'source', 'a', Stamp(0, 10, 10, 1.), [0., 0., 0.])
    evidence.publish_cases(Campaign(), workspace, 'check', {'cases': [{'execution_id': 'run', 'privileged': facts}], 'executions': []})
    spec = importlib.util.spec_from_file_location('inputs.privileged_api', workspace/'inputs/privileged_api.py')
    # The real workspace uses inputs as a namespace package.
    import sys
    monkeypath = pytest.MonkeyPatch();monkeypath.syspath_prepend(str(workspace))
    try:
        module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        published = dict(facts, root='inputs/privileged/run')
        scene = module.SnapshotScene(published, audit=False)
        assert scene.analyze_pose_change(scene, 'door')['sample_interval_s'] == 0
    finally:
        monkeypath.undo()
        for name in ('inputs.privileged_measurements',):
            sys.modules.pop(name, None)

"""Sample ownership, original clocks, deferred I/O and strict archive budgets."""
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

from policies.ours.inner import evidence
from policies.ours.inner.snapshot import SnapshotScene
from policies.ours.pose_api import Pose
from policies.ours.privileged.types import Reading, Stamp, freeze, PrivilegedDataError
from policies.ours.registry import fingerprint


class SampleBackend:
    def __init__(self):
        self.step = 1
        self.position = np.array([1., 2., 3.])
        self.points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        # Immutable value objects stand in for native USD COW array values.
        self.normals = ((0., 0., 1.),) * 3

    def begin_read(self):
        pass

    def stamp(self):
        return Stamp(0, self.step, self.step, self.step / 60.)

    def surface(self, entity, *, snapshot=False):
        assert snapshot and entity == 'object'
        transform = np.eye(4);transform[:3, 3] = self.position
        return {'meshes': [{
            'prim_path': '/World/envs/env_0/object/mesh', 'transform_world': transform,
            'triangles': np.array([[0, 1, 2]]), 'face_vertex_counts': np.array([3]),
            'face_vertex_indices': np.array([0, 1, 2]), 'vertex_count': 3,
            'face_count': 1, 'triangle_count': 1, 'visibility': 'inherited',
            '_snapshot_points': self.points, '_snapshot_normals': self.normals,
            '_snapshot_holes': (),
        }]}, 'captured_native_value_fixture'


def recorder(tmp_path, monkeypatch, **kwargs):
    backend = SampleBackend()
    truth = SimpleNamespace(_backend=backend, entities={'object': '/World/envs/env_0/object'}, joints={})
    truth.get_pose = lambda _: Reading(freeze(Pose.world(backend.position, [0., 0., 0., 1.],
        reference_point='entity_origin')), backend.stamp(), 'native_pose_fixture')
    truth.get_collision_geometry = lambda **kwargs: Reading(
        freeze({'shapes': [], 'bounds_world': np.stack([backend.position, backend.position + 1])}),
        backend.stamp(), 'native_bounds_fixture')
    class Scene(evidence.PrivilegedScene):
        def __new__(cls, *args, **kwargs):
            return truth
    monkeypatch.setattr(evidence, 'PrivilegedScene', Scene)
    env = SimpleNamespace(cfg=SimpleNamespace(object_prim_paths={'object': 'object'}, contact_gripper={}),
                          scene=SimpleNamespace(sensors={}))
    return evidence.FactRecorder(env, tmp_path/'facts', **kwargs), backend


def marker(phase, call='nonce/1'):
    return {'call_id': call, 'phase': phase, 'tool_id': 't001', 'call_site_id': 'main'}


def captured(rec, call='nonce/1'):
    return {'root': str(rec.directory), **rec.index['calls'][fingerprint(call)]}


def test_after_simulation_moves_materialization_keeps_both_original_states(tmp_path, monkeypatch):
    rec, backend = recorder(tmp_path, monkeypatch)
    original = backend.points.copy() + backend.position
    rec.capture(marker('before'))
    backend.position += np.array([10., -5., 2.]);backend.step += 1
    after = backend.points.copy() + backend.position
    rec.capture(marker('after'))
    # Simulate further state and authored-value replacements before flushing.
    backend.position[:] = 999.;backend.step = 99
    backend.points = np.ones((3, 3)) * 777.
    backend.normals = ((1., 0., 0.),) * 3
    assert not rec.directory.exists(), 'capture must not compress or write snapshots'
    rec.finalize()
    facts = captured(rec)
    for phase, expected, step in [('before', original, 1), ('after', after, 2)]:
        scene = SnapshotScene(facts, phase=phase, audit=False)
        reading = scene.get_surface_geometry('object')
        mesh = reading.data['meshes'][0]
        np.testing.assert_array_equal(mesh['vertices_world'], expected)
        np.testing.assert_array_equal(mesh['normals_local'], [[0., 0., 1.]] * 3)
        assert reading.stamp['sim_step'] == step
        assert not any(k.startswith('_snapshot_') for k in mesh)
        np.testing.assert_array_equal(scene.get_pose('object').data['position'], expected[0])
    assert rec.index['collection']['geometry_deferred']
    assert not rec._pending
    rec.finalize()  # Idempotent, never samples the later state again.
    with pytest.raises(ValueError, match='after finalization'):
        rec.capture(marker('after', call='nonce/2'))


def test_equal_payload_is_shared_without_reusing_the_original_clock(tmp_path, monkeypatch):
    rec, backend = recorder(tmp_path, monkeypatch)
    rec.capture(marker('before'))
    backend.step = 20
    rec.capture(marker('after'))
    rec.finalize();facts = captured(rec)
    manifests = []
    for phase in ['before', 'after']:
        query = next(q for q in facts[phase]['queries'] if q['method'] == 'get_surface_geometry')
        manifests.append(rec.directory/query['manifest'])
        assert query['status'] == 'ok'
    assert (manifests[0].parent/'arrays.npz').stat().st_ino == (manifests[1].parent/'arrays.npz').stat().st_ino
    assert SnapshotScene(facts, audit=False).get_surface_geometry('object').stamp['sim_step'] == 1
    assert SnapshotScene(facts, phase='after', audit=False).get_surface_geometry('object').stamp['sim_step'] == 20


def test_snapshot_files_cannot_exceed_the_archive_budget(tmp_path, monkeypatch):
    rec, _ = recorder(tmp_path, monkeypatch, max_bytes=1500)
    rec.capture(marker('before'));rec.capture(marker('after'));rec.finalize()
    assert rec.saved_bytes <= 1500
    files = [p for p in rec.directory.rglob('*') if p.name in ('arrays.npz', 'reading.json')]
    assert sum(p.stat().st_size for p in files) <= 1500
    assert any(q['status'] == 'unavailable' and q['code'] == 'evidence_budget'
               for q in captured(rec)['before']['queries'])


def test_advancing_during_sampling_discards_the_whole_boundary(tmp_path, monkeypatch):
    rec, backend = recorder(tmp_path, monkeypatch)
    original = rec.truth.get_pose
    def moving(entity):
        result = original(entity);backend.step += 1;return result
    rec.truth.get_pose = moving
    with pytest.raises(PrivilegedDataError, match='state_changed'):
        rec.capture(marker('before'))
    assert not rec._pending and not rec._pending_bytes
    assert 'before' not in rec.index['calls'][fingerprint('nonce/1')]


def test_relative_output_directory_uses_one_canonical_archive_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rec, _ = recorder(Path('.'), monkeypatch)
    rec.capture(marker('before'));rec.finalize()
    assert rec.directory == tmp_path/'facts'
    reading = SnapshotScene(captured(rec),audit=False).get_surface_geometry('object')
    assert reading.data['meshes'][0]['vertex_count'] == 3

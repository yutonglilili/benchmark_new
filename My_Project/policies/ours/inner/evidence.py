"""Trusted collection and publication of immutable, same-call asset facts."""
from dataclasses import asdict
import hashlib
import inspect
import math
import json
from pathlib import Path
import shutil
import time

from ..privileged import PrivilegedScene, PrivilegedDataError
from ..privileged.types import Reading, validate_numbers
from ..tool_pool.storage import identity as fingerprint

METHODS = {'get_pose', 'get_body_velocity', 'get_surface_geometry', 'get_visible_mask', 'get_joint_axis',
           'get_joint_limits', 'get_joint_position', 'get_collision_geometry', 'get_contact',
           'get_camera_state', 'get_part_structure', 'get_robot_state'}


def normalize_query(q):
    signature = inspect.signature(getattr(PrivilegedScene, q['method']))
    bound = signature.bind(None, *q.get('args', []), **q.get('kwargs', {}))
    bound.apply_defaults()
    return {'method': q['method'], 'args': [bound.arguments[k] for k, p in signature.parameters.items()
             if k != 'self' and p.kind == p.POSITIONAL_OR_KEYWORD],
            'kwargs': {k: bound.arguments[k] for k, p in signature.parameters.items() if p.kind == p.KEYWORD_ONLY}}


def validate_queries(queries):
    if not isinstance(queries, list) or len(queries) > 16:
        raise ValueError('at most 16 explicit additional fact queries are allowed')
    for q in queries:
        if not isinstance(q, dict) or set(q) - {'method', 'args', 'kwargs'} or q.get('method') not in METHODS:
            raise ValueError('unknown privileged query')
        if not isinstance(q.get('args', []), list) or not isinstance(q.get('kwargs', {}), dict):
            raise ValueError('query args/kwargs must be JSON list/object')
        if len(json.dumps(q, allow_nan=False)) > 4096:
            raise ValueError('oversized fact query')
        try:
            normalize_query(q)
        except TypeError as exc:
            raise ValueError('invalid privileged query arguments: ' + str(exc)) from exc
    return queries


class FactRecorder:
    """Capture native values now; serialize immutable samples after the policy.

    Geometry holds sampled USD array values and native transforms, never handles
    that would fetch a later simulation state. No physics step or clock change.
    """
    def __init__(self, env, directory, *, max_bytes=256 * 1024 * 1024, queries=(), camera_reader=None):
        self.camera_reader = camera_reader
        self.truth = PrivilegedScene(env, contact_details=True)
        self.directory = Path(directory).resolve()
        self.max_bytes, self.saved_bytes = max_bytes, 0
        self._saved_inodes = set()
        self._pending, self._pending_bytes, self._array_cache = [], 0, {}
        self._finalized = False
        self.capture_seconds = 0.
        self.queries = validate_queries(list(queries))
        self.index = {'format': 'ours_call_facts', 'version': 1, 'calls': {}}
        self.env = env
        self.opening_refs = getattr(env.cfg, 'joint_opening_references', {})
        self.roots = list(getattr(env.cfg, 'object_prim_paths', {}))
        aliases = getattr(env.cfg, 'reference_entity_aliases', {})
        if any(v not in self.roots or k in self.roots for k, v in aliases.items()):
            raise ValueError('reference entity aliases must point to an explicitly registered task entity')
        self.index['entity_aliases'] = dict(aliases)
        self.fingers = list(getattr(env.cfg, 'contact_gripper', {}))
        self.cameras = []
        for name, sensor in getattr(env.scene, 'sensors', {}).items():
            data_types = tuple(getattr(getattr(sensor, 'cfg', None), 'data_types', ()) or ())
            if name in ('head_camera', 'left_wrist_camera', 'right_wrist_camera') or any(
                    token in str(item).lower() for item in data_types for token in ('rgb', 'depth', 'image', 'segmentation')):
                self.cameras.append(name)
        self.cameras.sort()
        self.robots = list(getattr(env.scene, 'articulations', {}).keys())

    def capture(self, marker):
        if self._finalized:
            raise ValueError('cannot append facts after finalization')
        began = time.monotonic()
        call_id, phase = marker['call_id'], marker['phase']
        if phase not in ('before', 'after') or type(call_id) is not str:
            raise ValueError('invalid tool boundary')
        key = fingerprint(call_id)
        row = self.index['calls'].setdefault(key, {'call_id': call_id,
            'tool_id': marker['tool_id'], 'call_site_id': marker['call_site_id']})
        if phase in row:
            raise ValueError('duplicate boundary')
        start = self.truth._backend.stamp()
        sample = {'stamp': asdict(start), 'queries': [],
                  'catalog': self.truth.scene_catalog()}
        pending, pending_bytes = [], 0
        def query(method, args=(), kwargs=None):
            nonlocal pending_bytes
            entry = normalize_query({'method': method, 'args': list(args), 'kwargs': kwargs or {}})
            if any(all(row[k] == entry[k] for k in ('method', 'args', 'kwargs')) for row in sample['queries']):
                return
            try:
                geometry = method == 'get_surface_geometry'
                if geometry:
                    self.truth._backend.begin_read()
                    data, source = self.truth._backend.surface(*args, snapshot=True)
                    raw_bytes = self._surface_size(data)
                    # The large arrays are shared values owned by the mesh
                    # cache / USD. Each boundary adds only its transform and
                    # metadata, not a world-vertex or normal-array copy.
                    memory_bytes = sum(m['transform_world'].nbytes + 2048 for m in data['meshes'])
                    reading = Reading(data, start, source)
                else:
                    reading = getattr(self.truth, method)(*args, **(kwargs or {}))
                    raw_bytes = memory_bytes = self._size(reading.data)
                if reading.stamp != start or self.truth._backend.stamp() != start:
                    raise PrivilegedDataError('state_changed', 'boundary advanced during collection')
                if raw_bytes > self.max_bytes or self._pending_bytes + pending_bytes + memory_bytes > self.max_bytes:
                    raise PrivilegedDataError('evidence_budget', 'snapshot value or pending memory byte budget exhausted')
                entry.update(status='pending', code='evidence_pending', reason='captured; serialization follows policy execution')
                pending.append((entry, key, phase, reading, geometry, raw_bytes))
                if method == 'get_camera_state' and type(reading.data['camera_frame']) is int:
                    sample.setdefault('camera_frames', {})[args[0]] = reading.data['camera_frame']
                pending_bytes += memory_bytes
            except Exception as exc:
                # One failed sensor/read must not erase the other sampled
                # channels. Unexpected backend failures remain explicit errors,
                # never zero values or successful empty-contact observations.
                entry.update(status='unavailable', code=exc.code if isinstance(exc, PrivilegedDataError)
                             else 'reader_error', reason=f'{type(exc).__name__}: {exc}')
            sample['queries'].append(entry)
        if self.opening_refs:
            from robolab.core.world.world_state import get_world
            from robolab.tasks.single_skill_tasks.joint_opening import joint_geometry
            sample['joint_openings'] = {}
            for entity, ref in self.opening_refs.items():
                geometry = joint_geometry(get_world(self.env), entity, ref, start.env_id)
                measured = dict(unit='deg' if ref['revolute'] else 'm', joint=ref['joint_path'],
                                closed_side=ref['closed_side'])
                for field, tensor in (('value', geometry.opening), ('residual', geometry.residual),
                                      ('transverse', geometry.transverse)):
                    if tensor is not None:
                        value = tensor.item()
                        measured[field] = value if math.isfinite(value) else None
                sample['joint_openings'][entity] = measured
        for entity in self.roots:
            query('get_pose', (entity,))
            query('get_body_velocity', (entity,))
            query('get_surface_geometry', (entity,))
            query('get_part_structure', (entity,))
            for camera in self.cameras:
                query('get_visible_mask', (entity, camera))
            for finger in self.fingers:
                query('get_contact', (finger, entity), {'detail': 'forces'})
                query('get_contact', (finger, entity), {'detail': 'points'})
        for joint in self.truth.joints:
            if joint.startswith('robot/'):
                continue
            for method in ('get_joint_axis', 'get_joint_limits', 'get_joint_position'):
                query(method, (joint,))
        for camera in self.cameras:
            query('get_camera_state', (camera,))
        for robot in self.robots:
            query('get_robot_state', (robot,))
        query('get_collision_geometry', (), {'detail': 'bounds'})
        for q in self.queries:
            query(q['method'], q.get('args', []), q.get('kwargs', {}))
        if self.camera_reader is not None:
            from robolab.core.capabilities.lift2 import Lift2ToolCapabilities
            images = {}
            sample['visible_geometry'] = {}
            for entry, _, _, reading, _, _ in pending:
                if entry['method'] != 'get_visible_mask':
                    continue
                entity, camera = entry['args']
                if camera != 'head_camera': continue
                mask = reading.data
                try:
                    if camera not in images: images[camera] = self.camera_reader(camera)
                    _, obb = Lift2ToolCapabilities._filtered_object_geometry(images[camera], mask['mask'])
                    sample['visible_geometry'][entity] = dict(camera=camera, frame=mask['camera_frame'],
                                                              center=obb.center.tolist())
                except (ValueError, RuntimeError):
                    continue
        if self.truth._backend.stamp() != start:
            raise PrivilegedDataError('state_changed', 'discarding non-atomic boundary')
        row[phase] = sample
        self._pending.extend(pending)
        self._pending_bytes += pending_bytes
        self.capture_seconds += time.monotonic() - began

    @staticmethod
    def _size(value):
        if hasattr(value, 'nbytes'): return value.nbytes
        if isinstance(value, dict): return sum(FactRecorder._size(v) for v in value.values())
        if isinstance(value, (list, tuple)): return sum(FactRecorder._size(v) for v in value)
        return len(str(value))

    @staticmethod
    def _surface_size(data):
        # USD normals are float3[] and holes are int[]. Read their lengths,
        # without converting their shared COW values during policy execution.
        return sum(FactRecorder._size({k:v for k,v in m.items() if not k.startswith('_snapshot_')})
                   + m['_snapshot_points'].nbytes + 48
                   + (len(m['_snapshot_normals']) * 24 if m['_snapshot_normals'] is not None else 4)
                   + (len(m['_snapshot_holes']) * 8 if m['_snapshot_holes'] is not None else 0)
                   for m in data['meshes'])

    def finalize(self):
        """Publish the original sampled values; never re-read live physics."""
        if self._finalized:
            return
        began = time.monotonic()
        from ..tool_pool.checksums import FileDigests
        digests,memo=FileDigests(),{}
        publications=[]
        def prepare(item):
            entry, key, phase, reading, geometry, raw_bytes = item
            try:
                if geometry:
                    from ..privileged.backend import IsaacBackend
                    data = IsaacBackend.detach_surface(reading.data, array_cache=self._array_cache)
                    data = IsaacBackend.materialize_surface(data, array_cache=self._array_cache)
                    validate_numbers(data)
                    reading = Reading(data, reading.stamp, reading.source)
                return (entry, key, phase, reading, geometry, raw_bytes), None
            except Exception as exc:
                return item, exc

        def serialize(prepared):
            item, error = prepared
            entry, key, phase, reading, geometry, raw_bytes = item
            if error is not None:
                return entry, reading, None, error
            try:
                summary = reading.save(self.directory / key / phase, array_cache=self._array_cache)
                path = Path(summary['output']['artifact']['manifest_path'])
                files = (path, path.parent / 'arrays.npz')
                return entry, reading, files, None
            except Exception as exc:
                return entry, reading, None, exc

        def commit(value):
            entry, reading, files, error = value
            try:
                if error is not None:
                    raise error
                path, payload = files
                stored = {(p.stat().st_dev, p.stat().st_ino): p.stat().st_size for p in files}
                count = sum(size for key, size in stored.items() if key not in self._saved_inodes)
                if self.saved_bytes + count > self.max_bytes:
                    shutil.rmtree(path.parent)
                    raise PrivilegedDataError('evidence_budget', 'serialized snapshot byte budget exhausted')
                entry.update(status='ok', manifest=str(path.relative_to(self.directory)),
                             summary=reading.to_dict(max_chars=2048, max_items=2))
                entry.pop('code', None); entry.pop('reason', None)
                self.saved_bytes += count
                self._saved_inodes.update(stored)
                # A concurrent encoder can first own a later reading's archive.
                # Pin the cache to an accepted hardlink before rejected folders
                # are removed; the byte budget still commits in capture order.
                key = self._array_cache['archive_identity_by_path'][str(payload)]
                accepted = self._array_cache.setdefault('accepted_archives', {})
                self._array_cache[key] = accepted.setdefault(key, payload)
                publications.append((entry,files))
            except Exception as exc:
                entry.update(status='unavailable', code=exc.code if isinstance(exc, PrivilegedDataError)
                             else 'serialization_error', reason=f'{type(exc).__name__}: {exc}')
        from concurrent.futures import ThreadPoolExecutor
        # Bounded batches keep temporary archives and materialized arrays small.
        # Only complete numerical readings enter file encoders. Geometry stays
        # with its original native owner, including NumPy reconstruction.
        workers = min(4, max(1, len(self._pending)))
        with ThreadPoolExecutor(max_workers=workers) as encoder:
            for start in range(0, len(self._pending), workers):
                # Prepare this same adjacent batch on the owner; workers only
                # write lossless files, never reconstruct native geometry.
                batch = [prepare(item) for item in self._pending[start:start+workers]]
                values = list(encoder.map(serialize, batch))
                for value in values:
                    commit(value)
        # Finish all archive hardlinks before hashing: no ctime exceptions or
        # cross-finalize digest cache, and each reading retains its own failure.
        for entry,files in publications:
            try:
                checksums=digests.batch(files,memo=memo)
                entry['files_sha256']={p.name:checksums[str(p)] for p in files}
            except Exception as exc:
                entry.update(status='unavailable',code='serialization_error',reason=f'{type(exc).__name__}: {exc}')
        self.index['collection'] = {'capture_seconds': self.capture_seconds,
            'materialize_save_seconds': time.monotonic() - began, 'geometry_deferred': True,
            'serialization_workers': workers,
            'pending_owned_bytes': self._pending_bytes, 'serialized_bytes': self.saved_bytes,
            'serialized_byte_accounting': 'unique_file_inodes', 'max_bytes': self.max_bytes}
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / 'index.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.index, allow_nan=False))
        temp.replace(path)
        self._pending.clear()
        self._array_cache.clear()
        self._finalized = True

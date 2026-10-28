"""Trusted collection and publication of immutable, same-call asset facts."""
from dataclasses import asdict
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
import time

from ..privileged import PrivilegedScene, PrivilegedDataError
from ..privileged.types import Reading, validate_numbers
from ..artifacts import read_json
from ..registry import fingerprint
from ..evidence import developer_seeds

BOUNDARY = '__OURS_FACT_BOUNDARY__='
METHODS = {'get_pose', 'get_surface_geometry', 'get_visible_mask', 'get_joint_axis',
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
    def __init__(self, env, directory, *, max_calls=64, max_bytes=256 * 1024 * 1024, queries=()):
        self.truth = PrivilegedScene(env, contact_details=True)
        self.directory = Path(directory).resolve()
        self.max_calls = max_calls
        self.max_bytes, self.saved_bytes = max_bytes, 0
        self._pending, self._pending_bytes, self._array_cache = [], 0, {}
        self._finalized = False
        self.capture_seconds = 0.
        self.queries = validate_queries(list(queries))
        self.index = {'format': 'ours_call_facts', 'version': 1, 'calls': {}}
        self.roots = list(getattr(env.cfg, 'object_prim_paths', {}))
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
        if call_id != '__terminal__' and key not in self.index['calls'] and len(self.index['calls']) >= self.max_calls:
            return
        row = self.index['calls'].setdefault(key, {'call_id': call_id,
            'tool_id': marker['tool_id'], 'call_site_id': marker['call_site_id']})
        if phase in row:
            raise ValueError('duplicate boundary')
        start = self.truth._backend.stamp()
        sample = {'stamp': asdict(start), 'queries': [],
                  'catalog': {'entities': self.truth.entities, 'joints': self.truth.joints,
                              'cameras': list(getattr(self.truth._backend, '_camera_ids', ())),
                              'robots': list(getattr(self.truth._backend, '_robot_ids', self.robots)),
                              'query_groups': {
                                  'identity': ['scene_catalog', 'get_part_structure'],
                                  'spatial_visual': ['get_pose', 'get_surface_geometry', 'get_visible_mask', 'get_camera_state'],
                                  'articulation_robot': ['get_joint_axis', 'get_joint_limits', 'get_joint_position', 'get_robot_state'],
                                  'contact_collision': ['get_collision_geometry', 'get_contact']}}}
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
                pending_bytes += memory_bytes
            except Exception as exc:
                # One failed sensor/read must not erase the other sampled
                # channels. Unexpected backend failures remain explicit errors,
                # never zero values or successful empty-contact observations.
                entry.update(status='unavailable', code=exc.code if isinstance(exc, PrivilegedDataError)
                             else 'reader_error', reason=f'{type(exc).__name__}: {exc}')
            sample['queries'].append(entry)
        for entity in self.roots:
            query('get_pose', (entity,))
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
        # not a NumPy buffer export that could detach the COW value here.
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
        for entry, key, phase, reading, geometry, raw_bytes in self._pending:
            try:
                if self.saved_bytes + raw_bytes > self.max_bytes:
                    raise PrivilegedDataError('evidence_budget', 'snapshot byte budget exhausted')
                if geometry:
                    from ..privileged.backend import IsaacBackend
                    data = IsaacBackend.materialize_surface(reading.data)
                    validate_numbers(data)
                    reading = Reading(data, reading.stamp, reading.source)
                summary = reading.save(self.directory / key / phase, array_cache=self._array_cache)
                path = Path(summary['output']['artifact']['manifest_path'])
                files = (path, path.parent / 'arrays.npz')
                count = sum(p.stat().st_size for p in files)
                if self.saved_bytes + count > self.max_bytes:
                    shutil.rmtree(path.parent)
                    raise PrivilegedDataError('evidence_budget', 'serialized snapshot byte budget exhausted')
                entry.update(status='ok', manifest=str(path.relative_to(self.directory)),
                             summary=reading.to_dict(max_chars=2048, max_items=2),
                             files_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
                entry.pop('code', None); entry.pop('reason', None)
                self.saved_bytes += count
            except Exception as exc:
                entry.update(status='unavailable', code=exc.code if isinstance(exc, PrivilegedDataError)
                             else 'serialization_error', reason=f'{type(exc).__name__}: {exc}')
        self.index['collection'] = {'capture_seconds': self.capture_seconds,
            'materialize_save_seconds': time.monotonic() - began, 'geometry_deferred': True,
            'pending_owned_bytes': self._pending_bytes, 'serialized_bytes': self.saved_bytes}
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / 'index.json'
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(self.index, allow_nan=False))
        temp.replace(path)
        self._pending.clear()
        self._array_cache.clear()
        self._finalized = True


def attach(cases, executions, trials):
    """Join by execution-local nonce and call ID, never by order or nearest time."""
    by_execution = {e['id']: e for e in executions}
    for case in cases:
        trial = trials[case['execution_id']]
        artifact = Path(trial['artifact_dir'])
        # Shared trials write their private data in oracle/run, then create a
        # trial_* child. Fixture/standalone evaluators can write inside the trial.
        roots = [p for p in (artifact / 'ours_privileged', artifact.parent / 'ours_privileged') if (p / 'index.json').is_file()]
        if not roots:
            case['privileged_status'] = 'missing'
            continue
        if len(roots) != 1: raise ValueError('ambiguous privileged execution archive')
        root = roots[0]
        index = root / 'index.json'
        value = read_json(index)['calls'].get(fingerprint(case['call_id']))
        if not value or value['tool_id'] != case['tool_id'] or value['call_site_id'] != case['call_site_id']:
            case['privileged_status'] = 'unmatched'
            continue
        case['privileged_status'] = 'captured' if 'before' in value else 'missing_before'
        case['privileged'] = {'root': str(root), **value}
        terminal = read_json(index)['calls'].get(fingerprint('__terminal__'), {}).get('after')
        if terminal:
            case['privileged']['terminal'] = terminal
        by_execution[case['execution_id']]['privileged_source'] = str(index)


def _copy_recorded_file(source, destination, root, expected=None):
    if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
        raise ValueError('recorded evidence escaped its published root')
    actual = hashlib.sha256(source.read_bytes()).hexdigest()
    if expected is not None and actual != expected:
        raise ValueError('recorded evidence changed')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        if source.suffix in {'.npz', '.npy'}:
            # These checksummed arrays are finalized before publication and
            # mounted read-only in the developer. Share the immutable bytes;
            # each reading retains its own manifest, stamp and file path.
            try:
                os.link(source, destination)
            except OSError:
                shutil.copyfile(source, destination)
        else:
            shutil.copyfile(source, destination)
    elif hashlib.sha256(destination.read_bytes()).hexdigest() != actual:
        raise ValueError('published recorded evidence changed')
    destination.chmod(0o444)


def _publish_execution_evidence(campaign, workspace, public_workspace, execution):
    """Publish exact training public action records into the developer read scope."""
    from ..evidence import public_execution_view
    relative = execution.get('public_evidence_dir')
    if not relative:
        return
    if execution['seed'] not in developer_seeds(campaign.seeds['development'], inner_mode=campaign.settings.get('inner_mode', 'critic')):
        raise ValueError('inner public evidence must use generatively visible training seeds')
    public_workspace = public_workspace.resolve()
    source_root = public_workspace / 'evidence'
    source = (public_workspace / relative).resolve()
    view = public_execution_view(public_workspace, execution, max_bytes=campaign.settings['max_trace_bytes'])
    target = workspace / 'inputs/public_execution' / execution['id']
    paths = {}
    for name in ('trace.json','stdout.txt','stderr.txt','summary.txt'):
        file = source / name
        if file.is_file():
            destination = target / 'trial' / name
            _copy_recorded_file(file, destination, source_root)
            paths[str(file.relative_to(public_workspace))] = str(destination.relative_to(workspace))
    pose_path = view.get('public_paths', {}).get('poses') if view else None
    if pose_path:
        destination = target / 'trial/poses.json'
        _copy_recorded_file(public_workspace / pose_path, destination, source_root)
        paths[pose_path] = str(destination.relative_to(workspace))
    api = source.parent / 'agent_evidence'
    if api.is_dir():
        if api.is_symlink() or not api.resolve().is_relative_to(source_root.resolve()):
            raise ValueError('public API recorder escaped its evidence root')
        for file in sorted(api.rglob('*')):
            if file.is_file():
                destination = target / 'agent_evidence' / file.relative_to(api)
                _copy_recorded_file(file, destination, source_root)
                paths[str(file.relative_to(public_workspace))] = str(destination.relative_to(workspace))
    if view:
        view['public_paths'] = {key:paths[path] for key,path in view['public_paths'].items() if path in paths}
        if view.get('public_api_artifacts'):
            view['public_api_artifacts']['root'] = str((target/'agent_evidence').relative_to(workspace))
        execution['execution_evidence'] = view
    execution['public_evidence_dir'] = str((target/'trial').relative_to(workspace))


def publish_cases(campaign, workspace, stage, data, *, public_workspace=None):
    """Copy only generatively visible cases into this developer workspace."""
    public = json.loads(json.dumps(data))
    for case in public['cases']:
        facts = case.get('privileged')
        if not facts:
            continue
        root = Path(facts['root'])
        target = workspace / 'inputs/privileged' / case['execution_id']
        for phase in ('before', 'after', 'terminal'):
            for entry in facts.get(phase, {}).get('queries', []):
                if entry['status'] != 'ok':
                    continue
                relative = Path(entry['manifest'])
                if not (root / relative).resolve().is_relative_to(root.resolve()):
                    raise ValueError('fact snapshot escaped its root')
                for name, expected in entry['files_sha256'].items():
                    source = root / relative.parent / name
                    dest = target / relative.parent / name
                    _copy_recorded_file(source, dest, root, expected)
                if entry['method'] == 'get_pose':
                    # Historical files stay immutable; their developer-facing
                    # summary and reader both expose the same current schema.
                    from .snapshot import SnapshotScene
                    from ..privileged.types import Reading, Stamp, freeze
                    reading = SnapshotScene(facts, phase=phase, audit=False).get_pose(entry['args'][0])
                    entry['summary'] = Reading(freeze(reading.data), Stamp(**reading.stamp), reading.source).to_dict(
                        max_chars=2048, max_items=2)
        facts['root'] = str(target.relative_to(workspace))
    for execution in public['executions']:
        execution.pop('privileged_source', None)
        if public_workspace is not None:
            _publish_execution_evidence(campaign, workspace, Path(public_workspace), execution)
    campaign.publish(workspace, 'privileged_api.py', Path(__file__).with_name('snapshot.py').read_text(), text=True)
    campaign.publish(workspace, 'privileged_measurements.py', Path(__file__).with_name('measurements.py').read_text(), text=True)
    campaign.publish(workspace, 'pose_api.py', Path(__file__).parents[1].joinpath('pose_api.py').read_text(), text=True)
    if campaign.settings.get('human_policy_enabled', False):
        ruleset = campaign.settings.get('human_policy_ruleset', 'builtin_v1')
        if not isinstance(ruleset, str) or not ruleset.isidentifier():
            raise ValueError('invalid human policy ruleset name')
        policy_source = Path(__file__).parents[1] / 'l3.py'
        rules_source = policy_source.with_name('l3_rules') / f'{ruleset}.json'
        if not rules_source.is_file() and ruleset == 'builtin_v1':
            rules_source = policy_source.with_name('l3_rules') / 'default.json'
        if not policy_source.is_file() or not rules_source.is_file():
            raise ValueError('configured human policy ruleset is unavailable: ' + ruleset)
        campaign.publish(workspace, 'human_policy.py', policy_source.read_text(), text=True)
        campaign.publish(workspace, 'human_policy_rules.json', rules_source.read_text(), text=True)
        campaign.publish(workspace, 'human_policy_manifest.json', {
            'ruleset_id': ruleset,
            'policy_sha256': hashlib.sha256(policy_source.read_bytes()).hexdigest(),
            'rules_sha256': hashlib.sha256(rules_source.read_bytes()).hexdigest(),
            'scope': 'inner_agent_reasoning_only',
            'delivery': 'never included in candidate bundle',
        })
    return campaign.publish(workspace, stage + '_cases.json', public)


def has_training_facts(data, training_seeds):
    """Use the same matched-sidecar gate in scheduling and inner execution."""
    return any(c.get('privileged_status') == 'captured' and c['seed'] in training_seeds
               for c in data['cases'])


def public_archive(data):
    """Outer discovery never receives the inner developer's teacher sidecar."""
    return {'cases': [{k: v for k, v in c.items() if k not in ('privileged', 'privileged_status')} for c in data['cases']],
            'executions': [{k: v for k, v in e.items() if k != 'privileged_source'} for e in data['executions']]}

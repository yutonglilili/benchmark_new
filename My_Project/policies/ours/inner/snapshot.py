"""Developer-only eight-query API over recorded states; copied into inputs.

No simulator handle, interpolation, hidden estimation or generated task answer.
Use SnapshotScene(case['privileged'], phase='before') in the developer workspace.
Published relative roots are anchored to the workspace containing this API's
inputs directory, independent of the caller's current working directory.
Read each getter's named data fields; a Reading is not a raw vector. Arrays are
read-only. For derived calculations use np.array(value, dtype=float, copy=True)
before in-place operations; np.asarray alone can retain the read-only array.
scene.sample['catalog'] holds ID maps under 'entities' and 'joints'. Exact
captured query arguments are listed in scene.sample['queries'] for this boundary.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import numpy as np

if __package__ and __package__.endswith('.inner'):
    from ..pose_api import Pose
elif __package__:
    from .pose_api import Pose
else:
    from pose_api import Pose


@dataclass(frozen=True)
class SnapshotReading:
    data: object
    stamp: dict
    source: str


class SnapshotScene:
    def __init__(self, facts, *, phase='before', audit=True):
        if phase not in ('before', 'after', 'terminal') or phase not in facts:
            raise LookupError('requested boundary was not captured')
        root = Path(facts['root'])
        if not root.is_absolute():
            root = Path(__file__).resolve().parent.parent / root
        self.root = root.resolve()
        self.sample = facts[phase]
        self.audit, self.call_id, self.phase = audit, facts['call_id'], phase

    def available_queries(self):
        """List captured arguments and availability; never silently fall back.

        This is an index, not another simulator query. A listed successful
        reading still undergoes the normal checksum/stamp checks on access.
        """
        fields = ('method', 'args', 'kwargs', 'status', 'code', 'reason')
        return {'stamp': dict(self.sample['stamp']), 'call_id': self.call_id,
                'phase': self.phase, 'queries': json.loads(json.dumps([
                    {k: q[k] for k in fields if k in q} for q in self.sample['queries']]))}

    @staticmethod
    def _analysis():
        if __package__ and __package__.endswith('.inner'):
            from . import measurements
        elif __package__:
            from . import privileged_measurements as measurements
        else:
            import privileged_measurements as measurements
        return measurements

    def analyze_joint_position(self, joint_id):
        """Explicit geometric analysis, including residuals and assumptions.

        The native get_joint_position endpoint is unchanged. Standalone joints
        remain unavailable there; this result is never native joint truth or a
        task completion label.
        """
        frames, limits = self.get_joint_axis(joint_id), self.get_joint_limits(joint_id)
        if frames.stamp != limits.stamp:
            raise ValueError('joint analysis requires same-state readings')
        value = self._analysis().joint_coordinate(frames.data, limits.data)
        return value | {'stamp': dict(frames.stamp), 'sources': [frames.source, limits.source]}

    def analyze_pose_change(self, earlier, entity_id):
        """Compare two real samples in the same recorded execution.

        No interpolation, slip detector, native velocity, or event timing is
        invented between endpoints. A zero time interval has unknown velocity.
        """
        if not isinstance(earlier, SnapshotScene) or earlier.root != self.root:
            raise ValueError('pose change requires the same recorded execution')
        first, last = earlier.get_pose(entity_id), self.get_pose(entity_id)
        if first.data.get('prim_path') != last.data.get('prim_path'):
            raise ValueError('pose entity identity changed')
        value = self._analysis().pose_change(first, last)
        # Derived arrays, like the original samples, do not alias live buffers.
        for item in value.values():
            if isinstance(item, np.ndarray):
                item.flags.writeable = False
        return value | {'entity_id': entity_id, 'first_call_id': earlier.call_id,
                        'last_call_id': self.call_id}

    def _read(self, method, args, kwargs):
        event = {'call_id': self.call_id, 'phase': self.phase, 'method': method,
                 'args': list(args), 'kwargs': kwargs, 'stamp': self.sample['stamp']}
        try:
            result = self._load(method, args, kwargs)
            event.update(status='ok', source=result.source)
            return result
        except Exception as exc:
            event.update(status='unavailable', reason=str(exc))
            raise
        finally:
            if self.audit:
                # AgentSession already records stdout of developer commands.
                # A small event exposes actual interface use without dumping arrays.
                print('OURS_PRIVILEGED_QUERY=' + json.dumps(event, allow_nan=False))

    def _load(self, method, args, kwargs):
        rows = [q for q in self.sample['queries'] if q['method'] == method
                and q['args'] == list(args) and q['kwargs'] == kwargs]
        if len(rows) != 1:
            raise LookupError('query was not captured at this boundary: ' + method)
        row = rows[0]
        if row['status'] != 'ok':
            raise LookupError(row['code'] + ': ' + row['reason'])
        path = (self.root / row['manifest']).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('snapshot outside evidence root')
        for name, digest in row['files_sha256'].items():
            p = path.parent / name
            if not p.resolve().is_relative_to(self.root) or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
                raise ValueError('snapshot integrity failure')
        manifest = json.loads(path.read_text())
        if manifest.get('format') != 'ours_privileged_reading' or manifest['stamp'] != self.sample['stamp']:
            raise ValueError('invalid snapshot or mismatched simulation stamp')
        with np.load(path.parent / 'arrays.npz', allow_pickle=False) as arrays:
            def decode(value):
                if isinstance(value, dict):
                    if '$array' in value:
                        result = arrays[value['$array']].copy()
                        if list(result.shape) != value['shape'] or str(result.dtype) != value['dtype']:
                            raise ValueError('invalid array metadata')
                        result.flags.writeable = False
                        return result
                    if set(value) == {'$float'}:
                        return float(value['$float'])
                    return {k: decode(v) for k, v in value.items()}
                return tuple(decode(v) for v in value) if isinstance(value, list) else value
            data = decode(manifest['data'])
        if method == 'get_pose':
            data = Pose.from_privileged(data)
        return SnapshotReading(data, manifest['stamp'], manifest['source'])

    def get_pose(self, entity_id):
        """Reading.data is a dict: data['position'] (3,),
        data['quaternion_xyzw'] (4,); use keys, not data.position attributes.
        World frame, metres/radians and an explicit reference_point.
        Historical tagged WXYZ evidence is converted once on loading.
        """
        return self._read('get_pose', (entity_id,), {})

    def get_surface_geometry(self, entity_id):
        """Reading.data['meshes'] contains native authored surface records,
        including vertices_world and topology arrays. Inspect selected portions.
        """
        return self._read('get_surface_geometry', (entity_id,), {})

    def get_visible_mask(self, entity_id, camera_id):
        return self._read('get_visible_mask', (entity_id, camera_id), {})

    def get_joint_axis(self, joint_id):
        """data: kind ('revolute'/'prismatic'), point_world (3,) in metres,
        direction_world (3,), axis_local (3,), frame0_world/frame1_world (4,4),
        plus connected bodies and authored local frames. The axis is 3D even
        for planar motion; select [:2] explicitly when comparing XY vectors.
        These are joint frames, not a grasp direction or a planned trajectory.
        """
        return self._read('get_joint_axis', (joint_id,), {})

    def get_joint_limits(self, joint_id):
        """data: lower, upper and unit ('m' or 'rad'); authored joint limits."""
        return self._read('get_joint_limits', (joint_id,), {})

    def get_joint_position(self, joint_id):
        return self._read('get_joint_position', (joint_id,), {})

    def get_collision_geometry(self, bounds_world=None, *, detail='mesh'):
        """Reading.data['shapes'] contains collider records; bounds_world is
        a (2,3) conservative world AABB when detail='bounds'. Read each record's
        approximation/representation fields before interpreting its geometry.
        """
        bounds = np.asarray(bounds_world).tolist() if bounds_world is not None else None
        return self._read('get_collision_geometry', (bounds,), {'detail': detail})

    def get_contact(self, body_a, body_b, *, detail='forces'):
        return self._read('get_contact', (body_a, body_b), {'detail': detail})

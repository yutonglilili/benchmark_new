"""Inner-loop L3 human-experience policy interfaces.

L2 exposes facts (poses, authored geometry and part structure).  L3 adds a
human-authored *construction rule* to those facts and computes a concrete
candidate target or pose.  A rule never contains a world coordinate or a task
answer; it contains choices such as ``front_axis``, ``top_surface`` and a
clearance.  The coordinates below are therefore specific to the supplied L2
reading, while the policy remains portable between scenes.

Generated grasp rotations follow the manual-code contract: TCP local ``+X`` is
the approach direction and local ``+Y`` is the finger closing axis.  A
top-down candidate therefore has local ``+X`` toward world down; it is not a
textual label or an uninstantiated orientation template.

The class accepts either a live ``PrivilegedScene`` or a recorded
``SnapshotScene`` through ``scene=``.  It only calls their read-only L2
methods.  It is published to the privileged inner workspace and is rejected
from candidate code, so these computed poses cannot become a hidden runtime
oracle in delivered code.
"""

from copy import deepcopy
import json
import math
from pathlib import Path

import numpy as np

try:
    from .pose_api import Pose
except ImportError:  # pragma: no cover - exercised by the published file loader.
    try:
        from pose_api import Pose
    except ImportError:
        class Pose:  # published L3 remains executable as a single input file
            @staticmethod
            def world(position, quaternion_xyzw, *, reference_point, yaw_radians=None):
                position = np.asarray(position, dtype=float)
                quaternion_xyzw = np.asarray(quaternion_xyzw, dtype=float)
                if position.shape != (3,) or quaternion_xyzw.shape != (4,):
                    raise ValueError('invalid computed pose')
                result = {'pose_format': 'ours.pose/v1', 'frame': 'world',
                          'position_unit': 'm', 'angle_unit': 'rad',
                          'reference_point': reference_point,
                          'position': position.tolist(),
                          'quaternion_xyzw': quaternion_xyzw.tolist()}
                if yaw_radians is not None:
                    result['yaw_radians'] = float(yaw_radians)
                return result


_FORBIDDEN_KEYS = {
    'position', 'position_world', 'world_pose', 'joint_value', 'trajectory', 'seed',
    'grasp_pose', 'place_pose', 'dock_pose', 'pregrasp_pose', 'preplace_pose',
}
_SOURCES = {'human_explicit', 'literature_derived', 'project_derived', 'model_proposed'}
_DESCRIPTOR_KEYS = {
    'asset_family', 'structure_type', 'operation', 'part_types', 'has_handle',
    'articulation_type', 'front_clearance', 'top_clearance', 'side_clearance',
    'asset_id', 'target_part_id', 'object_id', 'receiving_id', 'support_id',
    'target_id', 'joint_id', 'robot_id', 'object_family', 'target_family',
}


def _jsonable(value):
    """Detach numpy/scalar values without changing the numeric convention."""
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.floating, np.integer, np.bool_)):
        return value.item()
    if isinstance(value, dict):
        return {key: _jsonable(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(child) for child in value]
    return value


def _unit(value, *, name):
    vector = np.asarray(value, dtype=float).reshape(-1)
    if vector.shape != (3,) or not np.isfinite(vector).all():
        raise ValueError(f'{name} must be a finite 3-vector')
    norm = float(np.linalg.norm(vector))
    if norm < 1e-8:
        raise ValueError(f'{name} cannot be zero')
    return vector / norm


def _quat_matrix(quaternion):
    x, y, z, w = np.asarray(quaternion, dtype=float)
    n = math.sqrt(float(x * x + y * y + z * z + w * w))
    if not math.isfinite(n) or n < 1e-8:
        raise ValueError('invalid quaternion')
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def _matrix_quat(matrix):
    """Convert a proper 3x3 rotation to XYZW without scipy."""
    m = np.asarray(matrix, dtype=float)
    trace = float(np.trace(m))
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        w, x, y, z = .25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(max(1e-12, 1.0 + m[0, 0] - m[1, 1] - m[2, 2])) * 2.0
        w, x, y, z = (m[2, 1] - m[1, 2]) / s, .25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(max(1e-12, 1.0 + m[1, 1] - m[0, 0] - m[2, 2])) * 2.0
        w, x, y, z = (m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, .25 * s, (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(max(1e-12, 1.0 + m[2, 2] - m[0, 0] - m[1, 1])) * 2.0
        w, x, y, z = (m[1, 0] - m[0, 1]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, .25 * s
    return np.asarray([x, y, z, w], dtype=float)


def _pose_matrix(pose):
    if not isinstance(pose, dict) or 'position' not in pose or 'quaternion_xyzw' not in pose:
        raise ValueError('L2 pose must contain position and quaternion_xyzw')
    result = np.eye(4, dtype=float)
    result[:3, :3] = _quat_matrix(pose['quaternion_xyzw'])
    result[:3, 3] = np.asarray(pose['position'], dtype=float)
    if result[:3, 3].shape != (3,) or not np.isfinite(result).all():
        raise ValueError('L2 pose contains invalid values')
    return result


def _reading_data(reading):
    return getattr(reading, 'data', reading)


def _reading_meta(reading):
    source = getattr(reading, 'source', None)
    stamp = getattr(reading, 'stamp', None)
    if hasattr(stamp, '__dict__'):
        stamp = dict(stamp.__dict__)
    return {'source': source, 'stamp': _jsonable(stamp)}


class HumanPolicy:
    """Match authored experience rules and instantiate them with L2 facts."""

    def __init__(self, rules=None, ruleset_id='builtin_v1'):
        if rules is None:
            candidates = [Path(__file__).with_name('l3_rules') / f'{ruleset_id}.json',
                          Path(__file__).with_name('l3_rules') / 'default.json',
                          Path(__file__).with_name('human_policy_rules.json')]
            for path in candidates:
                if path.is_file():
                    rules = json.loads(path.read_text())
                    break
            else:
                raise ValueError(f'human policy ruleset is unavailable: {ruleset_id}')
        if isinstance(rules, list):
            rules = {'ruleset_id': ruleset_id, 'version': 1, 'rules': rules}
        if not isinstance(rules, dict) or not isinstance(rules.get('rules'), list):
            raise ValueError('human policy rules must contain a rules list')
        self.ruleset_id = str(rules.get('ruleset_id', ruleset_id))
        self.version = rules.get('version', 1)
        self.rules = deepcopy(rules['rules'])
        if not self.rules or any(not isinstance(rule, dict) or not rule.get('rule_id') for rule in self.rules):
            raise ValueError('human policy rules require nonempty rule_id entries')
        self._validate_rules()

    def _validate_rules(self):
        for rule in self.rules:
            if rule.get('source', 'human_explicit') not in _SOURCES:
                raise ValueError('unknown human policy rule source')
            confidence = float(rule.get('confidence', .75))
            if not math.isfinite(confidence) or not 0. <= confidence <= 1.:
                raise ValueError('human policy confidence must be in [0, 1]')
            self._validate_payload({key: value for key, value in rule.items() if key != 'rule_id'})

    @classmethod
    def _validate_payload(cls, value):
        if isinstance(value, dict):
            if _FORBIDDEN_KEYS.intersection(value):
                raise ValueError('human policy rules cannot contain scene-specific answers or poses')
            for child in value.values():
                cls._validate_payload(child)
        elif isinstance(value, list):
            for child in value:
                cls._validate_payload(child)

    @staticmethod
    def _values(value):
        if isinstance(value, (list, tuple, set)):
            return {str(item).lower() for item in value}
        return {str(value).lower()}

    @classmethod
    def _matches(cls, descriptor, match):
        if not isinstance(match, dict):
            return False
        for key, expected in match.items():
            actual = descriptor.get(key)
            if key.endswith('_any'):
                actual = descriptor.get(key[:-4], descriptor.get(key))
                if actual is None or not cls._values(actual).intersection(cls._values(expected)):
                    return False
            elif isinstance(expected, (list, tuple, set)):
                if actual is None or not cls._values(actual).intersection(cls._values(expected)):
                    return False
            elif isinstance(expected, bool):
                if actual is not expected:
                    return False
            elif actual is None or str(actual).lower() != str(expected).lower():
                return False
        return True

    @classmethod
    def _rank(cls, rule):
        match = rule.get('match', {})
        rank = int(rule.get('priority', 0))
        rank += 1000 if 'asset_family' in match else 0
        rank += 500 if 'structure_type' in match or 'articulation_type' in match else 0
        rank += 100 if any(key.startswith('part_types') or key in ('has_handle', 'operation') for key in match) else 0
        return rank + len(match)

    def _find(self, descriptor, kind):
        if not isinstance(descriptor, dict):
            return None
        matches = [rule for rule in self.rules
                   if self._matches(descriptor, rule.get('match', {}))
                   and isinstance(rule.get('recommendations', {}).get(kind), dict)]
        return max(matches, key=self._rank) if matches else None

    def _result(self, descriptor, kind, *, unknown_reason=None):
        descriptor = descriptor if isinstance(descriptor, dict) else {}
        rule = self._find(descriptor, kind)
        applicability = {'descriptor': {key: deepcopy(value) for key, value in descriptor.items()
                                        if key in _DESCRIPTOR_KEYS}}
        if rule is None:
            return {'status': 'unknown', 'rule_id': None, 'source': None, 'confidence': 0.,
                    'recommendation': None, 'alternatives': [], 'applicability': applicability,
                    'limitations': [unknown_reason or 'no matching human experience rule; do not invent a strategy'],
                    'ruleset_id': self.ruleset_id, 'ruleset_version': self.version}
        action = deepcopy(rule['recommendations'][kind])
        alternatives = deepcopy(action.pop('alternatives', rule.get('alternatives', [])))
        return {'status': 'strategy_only', 'rule_id': rule['rule_id'],
                'source': rule.get('source', 'human_explicit'),
                'confidence': float(rule.get('confidence', .75)), 'recommendation': action,
                'alternatives': alternatives,
                'applicability': deepcopy(rule.get('applicability', rule.get('match', {}))),
                'limitations': deepcopy(rule.get('limitations', [
                    'coordinates are computed only after L2 geometry and pose are supplied',
                    'candidate remains subject to public reach, collision and execution checks'])),
                'ruleset_id': self.ruleset_id, 'ruleset_version': self.version}

    def experience_catalog(self):
        return {'ruleset_id': self.ruleset_id, 'ruleset_version': self.version,
                'rules': [{'rule_id': r['rule_id'], 'source': r.get('source', 'unspecified'),
                           'match': deepcopy(r.get('match', {})),
                           'kinds': sorted(r.get('recommendations', {}))} for r in self.rules]}

    @staticmethod
    def _query(scene, method, *args, errors=None, **kwargs):
        if scene is None:
            return None
        fn = getattr(scene, method, None)
        if fn is None:
            if errors is not None:
                errors.append(f'L2 method unavailable: {method}')
            return None
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if errors is not None:
                errors.append(f'{method}: {exc}')
            return None

    @staticmethod
    def _entity_id(value, default=None):
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            for key in ('entity_id', 'part_id', 'target_id', 'id', 'name', 'prim_path'):
                if isinstance(value.get(key), str):
                    return value[key]
        return default

    @staticmethod
    def _surface_points(data):
        points = []
        meshes = data.get('meshes', []) if isinstance(data, dict) else []
        for mesh in meshes:
            if not isinstance(mesh, dict):
                continue
            values = mesh.get('vertices_world')
            if values is None and mesh.get('bounds_world') is not None:
                bounds = np.asarray(mesh['bounds_world'], dtype=float)
                if bounds.shape == (2, 3):
                    lo, hi = bounds
                    values = np.asarray([[x, y, z] for x in (lo[0], hi[0])
                                         for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            if values is not None:
                values = np.asarray(values, dtype=float).reshape(-1, 3)
                if len(values) and np.isfinite(values).all():
                    points.append(values)
        return np.concatenate(points, axis=0) if points else None

    def _geometry(self, scene, entity_id, errors):
        if not entity_id:
            return None
        pose_reading = self._query(scene, 'get_pose', entity_id, errors=errors)
        geometry_reading = self._query(scene, 'get_surface_geometry', entity_id, errors=errors)
        try:
            pose = _reading_data(pose_reading)
            matrix = _pose_matrix(pose)
            points = self._surface_points(_reading_data(geometry_reading))
            if points is None:
                points = np.asarray([matrix[:3, 3]], dtype=float)
            return {'entity_id': entity_id, 'pose': pose, 'matrix': matrix,
                    'points': points, 'center': points.mean(axis=0),
                    'bounds': np.asarray([points.min(axis=0), points.max(axis=0)]),
                    'source': {'pose': _reading_meta(pose_reading),
                               'geometry': _reading_meta(geometry_reading)}}
        except Exception as exc:
            errors.append(f'geometry({entity_id}): {exc}')
            return None

    @staticmethod
    def _robot_position(scene, robot_id, errors, fallback=None):
        """Read the base position once; a policy never guesses a world pose."""
        reading = HumanPolicy._query(scene, 'get_robot_state', robot_id, errors=errors)
        data = _reading_data(reading)
        pose = data.get('root_pose') if isinstance(data, dict) else None
        if isinstance(pose, dict) and pose.get('position') is not None:
            try:
                position = np.asarray(pose['position'], dtype=float).reshape(3)
                if np.isfinite(position).all():
                    return position
            except (TypeError, ValueError):
                pass
        return None if fallback is None else np.asarray(fallback, dtype=float).reshape(3)

    @staticmethod
    def _pca_xy(points):
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        if len(points) < 3:
            return np.array([1., 0.]), np.array([0., 1.]), np.zeros(2)
        xy = points[:, :2]
        center = np.median(xy, axis=0)
        covariance = np.cov(xy.T)
        values, vectors = np.linalg.eigh(np.atleast_2d(covariance))
        if values.shape != (2,) or not np.isfinite(values).all():
            return np.array([1., 0.]), np.array([0., 1.]), center
        long_axis = vectors[:, int(np.argmax(values))]
        long_axis = long_axis / max(float(np.linalg.norm(long_axis)), 1e-12)
        short_axis = np.array([-long_axis[1], long_axis[0]])
        return long_axis, short_axis, center

    @staticmethod
    def _rotation_from_approach(approach, jaw, up_hint=(0., 0., 1.)):
        """Build a wrist using the manual-code convention: TCP +X approaches."""
        x = _unit(approach, name='approach_axis')
        y = _unit(jaw, name='jaw_axis')
        # The jaw must be perpendicular to the approach.  Projecting rather
        # than silently accepting a skew vector keeps a policy result usable.
        y = y - x * float(np.dot(y, x))
        if np.linalg.norm(y) < 1e-8:
            y = np.cross(_unit(up_hint, name='up_hint'), x)
        y = _unit(y, name='jaw_axis')
        z = _unit(np.cross(x, y), name='tool_up_axis')
        # Preserve the requested world-up half-space when it is meaningful.
        up = _unit(up_hint, name='up_hint')
        if float(np.dot(z, up)) < 0.:
            y, z = -y, -z
        return np.column_stack((x, y, z))

    @staticmethod
    def _near_robot_panel(points, robot_position, height_band=(.30, .70)):
        """Return a panel contact and outward normal using relative geometry."""
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        center = np.median(points, axis=0)
        long_axis, short_axis, _ = HumanPolicy._pca_xy(points)
        # A vertical panel's outward normal is perpendicular to its long edge.
        outward_xy = short_axis.copy()
        to_robot = np.asarray(robot_position, dtype=float)[:2] - center[:2]
        if float(np.dot(outward_xy, to_robot)) < 0.:
            outward_xy = -outward_xy
        outward = np.array([outward_xy[0], outward_xy[1], 0.])
        facing = points @ outward
        near = facing >= np.percentile(facing, 85.)
        candidates = points[near] if np.count_nonzero(near) >= 3 else points
        z0, z1 = float(points[:, 2].min()), float(points[:, 2].max())
        low = z0 + float(height_band[0]) * (z1 - z0)
        high = z0 + float(height_band[1]) * (z1 - z0)
        band = candidates[(candidates[:, 2] >= low) & (candidates[:, 2] <= high)]
        if len(band) < 3:
            band = candidates
        return np.median(band, axis=0), outward, long_axis, short_axis

    @staticmethod
    def _topdown_contact(points, robot_position, *, rim=False, height_band=(.30, .70),
                         exclude_outlier=False):
        """Select a stable top contact and a jaw direction from observed PCA."""
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        zmax = float(points[:, 2].max())
        if rim:
            candidates = points[points[:, 2] >= np.percentile(points[:, 2], 92.)]
            if len(candidates) < 3:
                candidates = points
            if exclude_outlier and len(candidates) >= 5:
                # A cup handle can be higher than the body rim.  Keep the
                # compact rim cluster around the robust body centre before
                # selecting the near-robot quarter.
                centre_xy = np.median(candidates[:, :2], axis=0)
                distances = np.linalg.norm(candidates[:, :2] - centre_xy, axis=1)
                median = float(np.median(distances))
                mad = float(np.median(np.abs(distances - median)))
                inliers = distances <= median + max(2.5 * mad, .35 * max(median, 1e-3))
                if np.count_nonzero(inliers) >= 3:
                    candidates = candidates[inliers]
            distances = np.linalg.norm(candidates[:, :2] - np.asarray(robot_position)[:2], axis=1)
            candidates = candidates[distances <= np.percentile(distances, 25.)] if len(candidates) >= 4 else candidates
            contact = np.median(candidates, axis=0)
            contact[2] = zmax
            center = np.median(points[:, :2], axis=0)
            radial = contact[:2] - center
            if np.linalg.norm(radial) < 1e-8:
                _, radial_axis, _ = HumanPolicy._pca_xy(points)
                radial = radial_axis
            jaw = np.array([radial[0], radial[1], 0.])
            return contact, np.array([0., 0., 1.]), _unit(jaw, name='radial_jaw')
        z0 = float(points[:, 2].min())
        low = z0 + float(height_band[0]) * (zmax - z0)
        high = z0 + float(height_band[1]) * (zmax - z0)
        candidates = points[(points[:, 2] >= low) & (points[:, 2] <= high)]
        if len(candidates) < 3:
            candidates = points
        long_axis, short_axis, _ = HumanPolicy._pca_xy(points)
        contact = np.median(candidates, axis=0)
        # Pinch an elongated item across its narrow dimension.
        jaw = np.array([short_axis[0], short_axis[1], 0.])
        return contact, np.array([0., 0., 1.]), _unit(jaw, name='principal_jaw')

    @staticmethod
    def _support_surface(points, robot_position, *, mode='top_surface'):
        """Choose a support point from a cloud, preserving its local evidence."""
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        zmax = float(points[:, 2].max())
        tolerance = max(1e-4, .08 * max(float(np.ptp(points[:, 2])), 1e-3))
        top = points[points[:, 2] >= zmax - tolerance]
        if len(top) < 3:
            top = points
        base_xy = np.asarray(robot_position, dtype=float)[:2]
        if mode == 'interior_floor':
            floor_z = float(points[:, 2].min())
            floor = points[points[:, 2] <= floor_z + tolerance]
            if len(floor) >= 3:
                return np.median(floor, axis=0), np.array([0., 0., 1.])
        if mode in ('near_edge', 'front_edge'):
            distance = np.linalg.norm(top[:, :2] - base_xy, axis=1)
            near = top[distance <= np.percentile(distance, 20.)] if len(top) >= 5 else top
            point = np.median(near, axis=0)
        else:
            point = np.median(top, axis=0)
        return point, np.array([0., 0., 1.])

    @staticmethod
    def _surface_envelope(points, normal):
        projections = np.asarray(points, dtype=float) @ _unit(normal, name='support_normal')
        return float(projections.min()), float(projections.max()), float(np.median(projections))

    @staticmethod
    def _strategy_axis(strategy, key='outward_axis', default=(1., 0., 0.)):
        return _unit(strategy.get(key, default), name=key)

    @staticmethod
    def _basis(tool_axis, up_hint=(0., 0., 1.)):
        """Compatibility wrapper using the manual TCP +X approach convention."""
        x = _unit(tool_axis, name='tool_axis')
        up = _unit(up_hint, name='up_hint')
        if abs(float(np.dot(x, up))) > .95:
            up = np.array([1., 0., 0.]) if abs(x[0]) < .95 else np.array([0., 1., 0.])
        jaw = np.cross(up, x)
        return HumanPolicy._rotation_from_approach(x, jaw, up)

    @staticmethod
    def _face(geometry, local_axis, *, sign=1.):
        axis = _unit(geometry['matrix'][:3, :3] @ local_axis, name='world_surface_normal') * float(sign)
        projection = geometry['points'] @ axis
        threshold = float(projection.max()) - max(1e-5, .03 * float(np.ptp(projection)))
        point = geometry['points'][projection >= threshold].mean(axis=0)
        return point, axis

    def _contact(self, geometry, action, scene, *, robot_id='robot', errors=None):
        """Instantiate one of the small, reusable human construction rules."""
        errors = errors if errors is not None else []
        construction = str(action.get('construction', 'face_toward_robot')).lower()
        robot = self._robot_position(scene, robot_id, errors, fallback=geometry['center'])
        if construction in ('panel_front', 'handle_front', 'front_panel'):
            if np.linalg.norm(np.asarray(robot, dtype=float)[:2] - geometry['center'][:2]) < 1e-8:
                point, normal = self._face(
                    geometry, self._strategy_axis(action, 'outward_axis', (1, 0, 0)),
                    sign=float(action.get('outward_sign', 1.)))
                return point, normal, None, np.array([0., 1., 0.]), construction
            band = action.get('height_band', [.30, .70])
            return (*self._near_robot_panel(geometry['points'], robot, band), construction)
        if construction in ('rim_radial', 'cup_bowl_rim', 'bowl_rim'):
            contact, outward, jaw = self._topdown_contact(
                geometry['points'], robot, rim=True,
                exclude_outlier=bool(action.get('exclude_handle_outlier', False)))
            return contact, outward, None, jaw, construction
        if construction in ('topdown_principal', 'small_object_topdown', 'elongated_topdown'):
            contact, outward, jaw = self._topdown_contact(
                geometry['points'], robot, rim=False, height_band=action.get('height_band', [.30, .70]))
            return contact, outward, None, jaw, construction
        # Generic face selection uses the robot ray when available, then falls
        # back to the authored local axis.  This avoids a fixed world side.
        if construction in ('face_toward_robot', 'stable_surface', 'surface_normal'):
            to_robot = robot - geometry['center']
            if np.linalg.norm(to_robot[:2]) > 1e-8:
                axis = np.array([to_robot[0], to_robot[1], 0.])
                axis = _unit(axis, name='robot_surface_normal')
                projection = geometry['points'] @ axis
                threshold = float(projection.max()) - max(1e-5, .05 * float(np.ptp(projection)))
                points = geometry['points'][projection >= threshold]
                return (points.mean(axis=0) if len(points) else geometry['center'], axis,
                        None, np.array([0., 0., 1.]), construction)
        point, normal = self._face(geometry, self._strategy_axis(action, 'outward_axis', (1, 0, 0)),
                                   sign=float(action.get('outward_sign', 1.)))
        return point, normal, None, np.array([0., 0., 1.]), construction

    def _joint_operation(self, scene, action, *, descriptor, target_point, errors):
        """Compute a direction from an authored joint, never a fixed world ray."""
        joint_id = descriptor.get('joint_id') or action.get('joint_id')
        if not joint_id or scene is None:
            return None
        reading = self._query(scene, 'get_joint_axis', joint_id, errors=errors)
        data = _reading_data(reading)
        if not isinstance(data, dict):
            return None
        axis_value = data.get('direction_world', data.get('axis_world', data.get('axis')))
        anchor_value = data.get('point_world', data.get('anchor_world', data.get('origin_world')))
        if axis_value is None:
            return None
        try:
            axis = _unit(axis_value, name='joint_axis_world')
            anchor = np.zeros(3) if anchor_value is None else np.asarray(anchor_value, dtype=float).reshape(3)
            kind = str(data.get('kind', descriptor.get('articulation_type', ''))).lower()
            operation = str(descriptor.get('operation', '')).lower()
            if 'operation_sign' in action:
                sign = float(action['operation_sign'])
            else:
                # Human operation prior: pull/open toward the current robot
                # side; closing/pushing reverses that local direction.  The
                # joint frame still supplies the axis, so this is not a fixed
                # world direction.
                robot = self._robot_position(scene, descriptor.get('robot_id', 'robot'), errors,
                                             fallback=np.asarray(target_point, dtype=float))
                toward_robot = np.asarray(robot, dtype=float) - np.asarray(target_point, dtype=float)
                sign = 1.
                if kind not in ('revolute', 'hinge') and float(np.dot(axis, toward_robot)) < 0.:
                    sign = -1.
                if operation in ('close', 'closing', 'push', 'retract'):
                    sign *= -1.
            if kind in ('revolute', 'hinge'):
                tangent = np.cross(axis, np.asarray(target_point, dtype=float) - anchor)
                if np.linalg.norm(tangent) < 1e-8:
                    return {'status': 'underdetermined', 'joint_id': joint_id,
                            'reason': 'target point has no lever arm around joint axis'}
                if 'operation_sign' not in action:
                    robot = self._robot_position(scene, descriptor.get('robot_id', 'robot'), errors,
                                                 fallback=np.asarray(target_point, dtype=float))
                    toward_robot = np.asarray(robot, dtype=float) - np.asarray(target_point, dtype=float)
                    if float(np.dot(tangent, toward_robot)) < 0.:
                        sign *= -1.
                direction = sign * _unit(tangent, name='operation_tangent')
                mode = 'revolute_tangent'
            else:
                direction = sign * axis
                mode = 'prismatic_axis'
            return {'joint_id': joint_id, 'operation_mode': mode,
                    'joint_axis_world': _jsonable(axis),
                    'joint_anchor_world': _jsonable(anchor),
                    'operation_direction_world': _jsonable(direction),
                    'geometry_source': _reading_meta(reading)}
        except (TypeError, ValueError) as exc:
            errors.append(f'joint operation({joint_id}): {exc}')
            return None

    @staticmethod
    def _pose(position, rotation, reference_point):
        return Pose.world(np.asarray(position, dtype=float), _matrix_quat(rotation),
                          reference_point=reference_point)

    @staticmethod
    def _descriptor_with_ids(descriptor, **values):
        result = dict(descriptor or {})
        for key, value in values.items():
            if value is not None:
                result[key] = value
        return result

    def _target_from_rule(self, descriptor, scene, action, *, asset_id=None, target=None, errors=None):
        errors = errors if errors is not None else []
        target_id = self._entity_id(target)
        target_id = target_id or descriptor.get('target_part_id') or descriptor.get('object_id')
        if scene is None:
            return {'target_id': target_id or asset_id or descriptor.get('asset_id'),
                    'target_role': action.get('preferred_part'),
                    'selection_reason': action.get('selection_reason')}
        root_id = asset_id or descriptor.get('asset_id') or target_id
        structure = self._query(scene, 'get_part_structure', root_id, errors=errors)
        parts = (_reading_data(structure) or {}).get('parts', []) if structure is not None else []
        roles = [action.get('preferred_part'), action.get('backup_part')]
        tokens = {
            'front_handle': ('handle', 'pull', 'knob'), 'top_handle': ('handle', 'pull', 'knob'),
            'door_front_edge': ('door', 'front', 'edge'), 'upper_front_edge': ('drawer', 'front', 'edge'),
            'part_edge': ('edge', 'part'), 'stable_outer_surface': ('body', 'outer', 'wall'),
        }
        if target_id is None:
            for role in roles:
                wanted = tokens.get(role, (str(role).lower(),))
                for part in parts:
                    text = ' '.join(str(part.get(key, '')).lower() for key in ('name', 'prim_path', 'type_name'))
                    if any(token in text for token in wanted):
                        target_id = part.get('prim_path') or part.get('name')
                        if target_id:
                            break
                if target_id:
                    break
        target_id = target_id or asset_id or descriptor.get('asset_id')
        return {'target_id': target_id, 'target_role': roles[0] if target_id else None,
                'selection_reason': action.get('selection_reason'),
                'hierarchy_source': _reading_meta(structure)}

    def select_operable_target(self, descriptor, operation='operate', *, scene=None, asset_id=None, target=None):
        descriptor = self._descriptor_with_ids(descriptor, operation=operation, asset_id=asset_id)
        result = self._result(descriptor, 'target')
        if result['recommendation'] is None:
            return result
        errors = []
        selected = self._target_from_rule(descriptor, scene, result['recommendation'],
                                           asset_id=asset_id, target=target, errors=errors)
        result['target'] = selected
        if scene is None:
            result['limitations'].append('supply scene=SnapshotScene or PrivilegedScene to compute target point')
            return result
        geometry = self._geometry(scene, selected.get('target_id'), errors)
        if geometry is None:
            result['status'] = 'needs_l2_geometry'
            result['limitations'].extend(errors or ['target geometry is unavailable'])
            return result
        strategy = result['recommendation']
        point, normal, _, _, construction = self._contact(
            geometry, strategy, scene, robot_id=descriptor.get('robot_id', 'robot'), errors=errors)
        result['status'] = 'ok'
        result['target'].update({'point_world': _jsonable(point), 'normal_world': _jsonable(normal),
                                 'contact_construction': construction,
                                 'geometry_source': geometry['source']})
        joint = self._joint_operation(scene, strategy, descriptor=descriptor,
                                      target_point=point, errors=errors)
        if joint:
            result['target'].update(joint)
        if errors:
            result['limitations'].extend(errors)
        return _jsonable(result)

    def _computed_grasp(self, result, descriptor, scene, *, target=None, asset_id=None, errors=None):
        errors = errors if errors is not None else []
        action = result['recommendation']
        selected = self._target_from_rule(descriptor, scene, action, asset_id=asset_id, target=target, errors=errors)
        geometry = self._geometry(scene, selected.get('target_id'), errors)
        if geometry is None:
            return selected, None
        contact, outward, _, jaw, construction = self._contact(
            geometry, action, scene, robot_id=descriptor.get('robot_id', 'robot'), errors=errors)
        clearance = max(0., float(action.get('grasp_clearance_m', .02)))
        pregrasp_distance = max(clearance, float(action.get('pregrasp_distance_m', .12)))
        tilt_deg = 0.
        if construction in ('rim_radial', 'cup_bowl_rim', 'bowl_rim',
                            'topdown_principal', 'small_object_topdown', 'elongated_topdown'):
            approach = np.array([0., 0., -1.])
            if construction in ('rim_radial', 'cup_bowl_rim', 'bowl_rim'):
                tilts = action.get('tilt_candidates_deg', [])
                if isinstance(tilts, (list, tuple)) and tilts:
                    try:
                        tilt_deg = float(tilts[0])
                        tangent = _unit(np.cross(jaw, np.array([0., 0., 1.])), name='rim_tangent')
                        angle = math.radians(tilt_deg)
                        approach = math.cos(angle) * approach + math.sin(angle) * tangent
                    except (TypeError, ValueError):
                        tilt_deg = 0.
            rotation = self._rotation_from_approach(approach, jaw, action.get('up_hint', (0., 1., 0.)))
            grasp_position = contact + np.array([0., 0., clearance])
            pregrasp_position = grasp_position - approach * pregrasp_distance
        else:
            approach = -outward
            rotation = self._rotation_from_approach(approach, action.get('jaw_axis_world', (0., 1., 0.)),
                                                    action.get('up_hint', (0., 0., 1.)))
            grasp_position = contact + outward * clearance
            pregrasp_position = contact + outward * pregrasp_distance
        return selected, {'contact_point_world': contact, 'approach_normal_world': outward,
                          'contact_construction': construction,
                          'approach_vector_world': approach,
                          'tilt_deg': float(tilt_deg),
                          'grasp_pose': self._pose(grasp_position, rotation, 'eef_tool_center'),
                          'pregrasp_pose': self._pose(pregrasp_position, rotation, 'eef_tool_center'),
                          'clearance_m': clearance, 'pregrasp_distance_m': pregrasp_distance,
                          'geometry_source': geometry['source']}

    def recommend_grasp_pose(self, descriptor, target=None, *, scene=None, asset_id=None):
        descriptor = self._descriptor_with_ids(descriptor, asset_id=asset_id)
        result = self._result(descriptor, 'grasp')
        if result['recommendation'] is None:
            return result
        if scene is None:
            result['limitations'].append('supply scene=SnapshotScene or PrivilegedScene to compute grasp_pose')
            return result
        errors = []
        selected, computed = self._computed_grasp(result, descriptor, scene, target=target,
                                                   asset_id=asset_id, errors=errors)
        result['target'] = selected
        if computed is None:
            result['status'] = 'needs_l2_geometry'
            result['limitations'].extend(errors or ['target geometry is unavailable'])
            return _jsonable(result)
        result.update(computed)
        result['status'] = 'ok'
        result['validation'] = self._validate_candidate(scene, computed['grasp_pose'], errors)
        if errors:
            result['limitations'].extend(errors)
        return _jsonable(result)

    def recommend_place_pose(self, descriptor, target=None, *, scene=None, object_id=None, receiving_id=None):
        descriptor = self._descriptor_with_ids(descriptor, object_id=object_id, receiving_id=receiving_id)
        result = self._result(descriptor, 'place')
        if result['recommendation'] is None:
            return result
        if scene is None:
            result['limitations'].append('supply scene=SnapshotScene or PrivilegedScene to compute place_pose')
            return result
        errors = []
        obj_id = object_id or descriptor.get('object_id') or self._entity_id(target)
        support_id = receiving_id or descriptor.get('receiving_id')
        obj = self._geometry(scene, obj_id, errors)
        support = self._geometry(scene, support_id, errors)
        if obj is None or support is None:
            result['status'] = 'needs_l2_geometry'
            result['limitations'].extend(errors or ['object and receiving-surface geometry are required'])
            return _jsonable(result)
        action = result['recommendation']
        robot = self._robot_position(scene, descriptor.get('robot_id', 'robot'), errors,
                                     fallback=support['center'])
        support_mode = action.get('support_selection', action.get('support_mode', 'top_surface'))
        support_point, normal = self._support_surface(support['points'], robot, mode=support_mode)
        # Preserve the acquired wrist/object orientation by default.  The
        # object envelope is computed relative to its observed centre, so a
        # tilted or elongated object is not reduced to an axis-aligned box.
        object_offsets = obj['points'] - obj['center']
        projections = object_offsets @ normal
        bottom = float(projections.min())
        place_center = support_point - normal * bottom + normal * max(
            0., float(action.get('place_clearance_m', .01)))
        pose_matrix = obj['matrix'].copy()
        pose_matrix[:3, 3] = place_center
        pre_distance = max(.05, float(action.get('preplace_distance_m', .15)))
        entry_retreat = 0.
        approach_direction = normal.copy()
        if support_mode in ('interior_floor', 'inside_opening', 'container_interior'):
            # A human enters a container from its near opening: first stand
            # outside the rim, then advance by the object's leading extent.
            horizontal = robot[:2] - support_point[:2]
            if np.linalg.norm(horizontal) < 1e-8:
                horizontal = np.array([1., 0.])
            approach_direction = np.array([*(_unit(np.r_[horizontal, 0.], name='entry_direction')[:2]), 0.])
            leading = float(np.max(object_offsets @ approach_direction))
            support_front = float(np.min(support['points'] @ approach_direction))
            entry_retreat = max(pre_distance, float(np.dot(place_center, approach_direction))
                                + leading - support_front + max(.02, float(action.get('place_clearance_m', .01))))
            preplace_center = place_center + approach_direction * entry_retreat + normal * pre_distance
        else:
            preplace_center = place_center + normal * pre_distance
        pre_matrix = pose_matrix.copy()
        pre_matrix[:3, 3] = preplace_center
        result.update({'status': 'ok', 'object_id': obj_id, 'receiving_id': support_id,
                       'support_point_world': _jsonable(support_point),
                       'support_normal_world': _jsonable(normal),
                       'support_selection': support_mode,
                       'object_orientation_preserved': bool(action.get('preserve_object_orientation', True)),
                       'approach_direction_world': _jsonable(approach_direction),
                       'entry_retreat_m': float(entry_retreat),
                       'place_pose': self._pose(place_center, pose_matrix[:3, :3], 'object_obb_center'),
                       'preplace_pose': self._pose(preplace_center, pre_matrix[:3, :3], 'object_obb_center'),
                       'support_geometry_source': support['source'], 'object_geometry_source': obj['source']})
        result['validation'] = self._validate_candidate(scene, result['place_pose'], errors)
        if errors:
            result['limitations'].extend(errors)
        return _jsonable(result)

    def recommend_docking_pose(self, descriptor, operation=None, *, scene=None, asset_id=None,
                               robot_id='robot', support_id=None, target_id=None):
        descriptor = self._descriptor_with_ids(descriptor, operation=operation, asset_id=asset_id,
                                               support_id=support_id, target_id=target_id,
                                               robot_id=robot_id)
        result = self._result(descriptor, 'dock')
        if result['recommendation'] is None:
            return result
        if scene is None:
            result['limitations'].append('supply scene=SnapshotScene or PrivilegedScene to compute dock_pose')
            return result
        errors = []
        asset_id = asset_id or descriptor.get('asset_id')
        geometry = self._geometry(scene, asset_id, errors)
        action = result['recommendation']
        support_key = support_id or descriptor.get('support_id')
        target_key = target_id or descriptor.get('target_id')
        support = self._geometry(scene, support_key, errors) if support_key else None
        target_geometry = self._geometry(scene, target_key, errors) if target_key else None
        support_mode = action.get('dock_construction', action.get('construction', 'asset_front'))
        if support_mode in ('support_near_edge', 'support_then_target', 'near_support_edge'):
            if support is None:
                result['status'] = 'needs_l2_geometry'
                result['limitations'].extend(errors or ['support geometry is required for support-based docking'])
                return _jsonable(result)
        elif geometry is None:
            result['status'] = 'needs_l2_geometry'
            result['limitations'].extend(errors or ['asset geometry is unavailable'])
            return _jsonable(result)
        distance = max(.05, float(action.get('dock_distance_m', .7)))
        robot_reading = self._query(scene, 'get_robot_state', robot_id, errors=errors)
        robot = _reading_data(robot_reading)
        robot_pose = robot.get('root_pose') if isinstance(robot, dict) else None
        robot_matrix = _pose_matrix(robot_pose) if robot_pose is not None else None
        robot_position = (robot_matrix[:3, 3] if robot_matrix is not None
                          else (support['center'] if support is not None else geometry['center']))
        height = float(robot_position[2])
        support_reference = None
        if support_mode in ('support_near_edge', 'support_then_target', 'near_support_edge'):
            point, support_normal = self._support_surface(
                support['points'], robot_position, mode=action.get('support_selection', 'near_edge'))
            support_reference = point.copy()
            target_point = (target_geometry['center'] if target_geometry is not None else point)
            horizontal = robot_position[:2] - point[:2]
            if np.linalg.norm(horizontal) < 1e-8:
                horizontal = np.array([1., 0.])
            outward = _unit(np.r_[horizontal, 0.], name='support_approach_normal')
            # The support edge, rather than the object's centre, is the first
            # docking point. The target is reported so the agent can refine
            # after a new public observation.
            point = point + outward * float(action.get('edge_offset_m', 0.0))
            requires_refinement = bool(action.get('requires_refinement', True))
        else:
            point, outward, _, _, construction = self._contact(
                geometry, action, scene, robot_id=robot_id, errors=errors)
            target_point = point
            requires_refinement = False
        base = point + outward * distance
        base[2] = height
        heading = math.atan2(float(-outward[1]), float(-outward[0]))
        rotation = np.array([[math.cos(heading), -math.sin(heading), 0.],
                             [math.sin(heading), math.cos(heading), 0.], [0., 0., 1.]])
        result.update({'status': 'ok', 'asset_id': asset_id,
                       'target_point_world': _jsonable(target_point),
                       'dock_reference_point_world': _jsonable(point),
                       'target_reference_point_world': _jsonable(target_point),
                       'approach_normal_world': _jsonable(outward),
                       'dock_construction': support_mode,
                       'support_id': support_key,
                       'target_id': target_key,
                       'support_reference_point_world': _jsonable(
                           support_reference if support_reference is not None else point)
                       if support is not None else None,
                       'requires_refinement': bool(requires_refinement),
                       'dock_distance_m': distance,
                       'dock_pose': self._pose(base, rotation, 'robot_base_origin'),
                       'robot_state_source': _reading_meta(robot_reading),
                       'asset_geometry_source': geometry['source'] if geometry is not None else None,
                       'support_geometry_source': support['source'] if support is not None else None})
        result['validation'] = self._validate_candidate(scene, result['dock_pose'], errors)
        if errors:
            result['limitations'].extend(errors)
        return _jsonable(result)

    def recommend_fallback(self, descriptor, current_strategy=None, failure=None, *, scene=None,
                           target=None, asset_id=None):
        descriptor = self._descriptor_with_ids(descriptor, asset_id=asset_id)
        result = self._result(descriptor, 'fallback')
        if result['recommendation'] is None:
            return result
        result['applicability']['current_strategy'] = current_strategy
        result['applicability']['failure_observation_provided'] = failure is not None
        if scene is None:
            result['limitations'].append('supply scene=SnapshotScene or PrivilegedScene to compute fallback pose')
            return result
        errors = []
        selected, computed = self._computed_grasp(result, descriptor, scene, target=target,
                                                   asset_id=asset_id, errors=errors)
        result['target'] = selected
        if computed is None:
            result['status'] = 'needs_l2_geometry'
            result['limitations'].extend(errors or ['fallback geometry is unavailable'])
            return _jsonable(result)
        result.update({'status': 'ok', 'fallback_grasp_pose': computed['grasp_pose'],
                       'fallback_pregrasp_pose': computed['pregrasp_pose'],
                       'contact_point_world': computed['contact_point_world'],
                       'approach_normal_world': computed['approach_normal_world'],
                       'validation': self._validate_candidate(scene, computed['grasp_pose'], errors)})
        if errors:
            result['limitations'].extend(errors)
        return _jsonable(result)

    @staticmethod
    def _validate_candidate(scene, pose, errors):
        checker = getattr(scene, 'check_candidate_pose', None)
        if checker is None:
            return {'status': 'not_available', 'scope': 'L2 conservative candidate check unavailable'}
        try:
            return _jsonable(checker(pose))
        except Exception as exc:
            errors.append(f'check_candidate_pose: {exc}')
            return {'status': 'unavailable', 'scope': 'L2 conservative candidate check failed'}

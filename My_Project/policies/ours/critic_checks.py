"""Independent mathematical checks for executable critics and their scopes."""
from __future__ import annotations

import copy
import math
import numpy as np

from .runtime import decode, encode
from .replay_compare import at_path
from .critic_coverage import validate_target_bindings

REFERENCE_PROPERTIES = {'point_distance', 'point_to_cloud', 'obb_distance', 'vector_angle', 'quaternion_angle'}
PROPERTIES = {'coordinate_distance', 'quaternion_axis_component', 'finite', 'unit_norm', 'orthogonality', 'rotation_orthogonality', 'rigid_transform', 'range', 'indexed_point_distance', 'planar_halfspace_label', 'planar_obb_angle'} | REFERENCE_PROPERTIES
REFERENCES = {'mathematical', 'independent_observation', 'hypothesis'}


def validate_spec(spec, training_ids=()):
    if not isinstance(spec, dict):
        raise ValueError('evaluation_spec requires declared metrics, checks and probability scope')
    # Additional scope/shape explanations are immutable metadata, not controller
    # settings. Only the validated fields below drive numerical certification;
    # metadata cannot add hard gates, change budgets or override ECE/CRE.
    if not isinstance(spec.get('purpose'), str) or not spec['purpose'].strip():
        raise ValueError('evaluation_spec needs a purpose')
    metrics, checks = spec.get('metrics'), spec.get('checks')
    if not isinstance(metrics, dict) or not isinstance(checks, list) or len(checks) > 32:
        raise ValueError('metrics must be a mapping and checks a bounded list')
    for name, value in metrics.items():
        if (not isinstance(name, str) or not isinstance(value, dict)
                or value.get('direction') not in {'min', 'max', 'constraint', 'diagnostic'}
                or value.get('reference_kind') not in REFERENCES
                or not all(isinstance(value.get(k), str) and value[k] for k in ('meaning', 'unit'))):
            raise ValueError('each metric needs direction, meaning, unit and reference_kind')
    valid_ids = set(training_ids)
    for check in checks:
        if not isinstance(check, dict) or check.get('property') not in PROPERTIES:
            raise ValueError('checks must use supported independent mathematical properties')
        if check.get('metric') not in metrics or not isinstance(check.get('path', []), list):
            raise ValueError('check must bind a declared metric and an explicit output path')
        if any(type(k) not in (str, int) for k in check.get('path', [])):
            raise ValueError('invalid check path')
        refs = check.get('evidence_refs', [])
        if not isinstance(refs, list) or any(r not in valid_ids for r in refs):
            raise ValueError('check evidence must come from training only')
        for key in ('atol', 'minimum', 'maximum'):
            if key in check and (type(check[key]) not in (float, int) or not math.isfinite(check[key])):
                raise ValueError('check bounds must be finite')
        if check.get('atol', 1e-6) < 0:
            raise ValueError('check tolerance cannot be negative')
        if check['property'] == 'range' and not all(k in check for k in ('minimum', 'maximum')):
            raise ValueError('range check requires finite scalar minimum and maximum fields')
        if check['property'] == 'range' and check['minimum'] > check['maximum']:
            raise ValueError('range minimum exceeds maximum')
        if check['property'] == 'coordinate_distance':
            axes = check.get('coordinates')
            if (not isinstance(axes, list) or not 1 <= len(axes) <= 3
                    or any(type(a) is not int or a < 0 for a in axes)
                    or len(set(axes)) != len(axes)):
                raise ValueError('coordinate distance requires distinct explicit coordinate indices')
            reference = check.get('reference_path')
            if (check.get('reference_source') not in {'input', 'output'}
                    or not isinstance(reference, list)
                    or any(type(k) not in (str, int) for k in reference)):
                raise ValueError('coordinate distance requires explicit reference source and path')
            path = check.get('path', [])
            if check['reference_source'] == 'output' and (path[:len(reference)] == reference or reference[:len(path)] == path):
                raise ValueError('coordinate distance output paths must not overlap')
            if check.get('measure', 'distance') not in {'distance', 'range_violation'}:
                raise ValueError('unsupported coordinate distance measure')
            if check.get('measure') == 'range_violation' and (
                    not all(k in check for k in ('minimum', 'maximum'))
                    or not 0 <= check['minimum'] <= check['maximum']):
                raise ValueError('coordinate distance range requires ordered nonnegative finite bounds')
        if check['property'] == 'quaternion_axis_component':
            if check.get('quaternion_order') not in {'wxyz', 'xyzw'}:
                raise ValueError('quaternion axis requires explicit quaternion_order')
            if any(type(check.get(k)) is not int or check[k] not in (0, 1, 2)
                   for k in ('local_axis', 'world_axis')):
                raise ValueError('quaternion axis indices must be integers 0, 1 or 2')
            if type(check.get('absolute', False)) is not bool:
                raise ValueError('quaternion axis absolute must be boolean')
            if check.get('measure', 'component') not in {'component', 'range_violation'}:
                raise ValueError('unsupported quaternion axis measure')
            if check.get('measure') == 'range_violation' and (
                    not all(k in check for k in ('minimum', 'maximum'))
                    or check['minimum'] > check['maximum']):
                raise ValueError('quaternion axis range requires ordered finite bounds')
        if check['property'] == 'indexed_point_distance':
            for key in ('input_path', 'point_path', 'reference_path'):
                if key not in check or not isinstance(check[key], list) or any(type(k) not in (str, int) for k in check[key]):
                    raise ValueError(f'indexed_point_distance requires explicit {key}')
        if check['property'] == 'planar_obb_angle':
            for key in ('center_path', 'quaternion_path', 'extent_path', 'side_reference_path'):
                if key not in check or not isinstance(check[key], list) or any(type(k) not in (str, int) for k in check[key]):
                    raise ValueError(f'planar_obb_angle requires explicit {key}')
            if check.get('quaternion_order') not in ('wxyz', 'xyzw') or check.get('axis') != 'minimum_extent':
                raise ValueError('planar_obb_angle requires quaternion order and minimum_extent axis')
        if check['property'] == 'planar_halfspace_label':
            for key in ('input_path', 'center_path', 'yaw_path'):
                if key not in check or not isinstance(check[key], list) or any(type(k) not in (str, int) for k in check[key]):
                    raise ValueError(f'planar_halfspace_label requires explicit {key}')
            if type(check.get('boundary')) not in (float, int) or not math.isfinite(check['boundary']):
                raise ValueError('planar_halfspace_label requires a finite boundary')
            if any(type(check.get(k)) is not int for k in ('positive_label', 'negative_label')) or check['positive_label'] == check['negative_label']:
                raise ValueError('planar_halfspace_label requires distinct integer labels')
        if check['property'] in REFERENCE_PROPERTIES:
            required = ('center_path', 'quaternion_path', 'extent_path') if check['property'] == 'obb_distance' else ('input_path',)
            for key in required:
                if key not in check or not isinstance(check[key], list) or any(type(k) not in (str, int) for k in check[key]):
                    raise ValueError(f'{check["property"]} requires an explicit input {key}')
            if check['property'] == 'obb_distance' and check.get('quaternion_order') not in {'wxyz', 'xyzw'}:
                raise ValueError('obb_distance requires explicit quaternion_order wxyz or xyzw')
            if 'unsigned' in check and type(check['unsigned']) is not bool:
                raise ValueError('unsigned must be boolean')
    if not isinstance(spec.get('probability_model'), dict) or not isinstance(spec.get('unknown_when'), list):
        raise ValueError('declare probability_model and unknown_when even for diagnostics')
    if not isinstance(spec['probability_model'].get('kind'), str) or not spec['probability_model']['kind']:
        raise ValueError('probability_model needs a declared kind')
    if any(not isinstance(s, str) or not s.strip() for s in spec['unknown_when']):
        raise ValueError('unknown conditions must be specific strings')
    relations = spec.get('equivalences', [])
    if not isinstance(relations, list) or len(relations) > 16:
        raise ValueError('equivalences must be a bounded list')
    for relation in relations:
        if (not isinstance(relation, dict) or relation.get('transform') not in
                {'quaternion_sign', 'unsigned_axis_sign', 'point_permutation'}
                or not isinstance(relation.get('path'), list)
                or any(type(k) not in (str, int) for k in relation['path'])
                or not isinstance(relation.get('metrics'), list) or not relation['metrics']
                or any(m not in {c['metric'] for c in checks} for m in relation['metrics'])):
            raise ValueError('equivalence requires a supported transform and independently checked metrics')
    validate_target_bindings(spec)
    return spec


def reference_controls(inputs, rule):
    """Independent geometric controls derived only from explicit captured inputs."""
    prop = rule['property']
    if prop == 'obb_distance':
        center = np.asarray(at_path(inputs, rule['center_path']), dtype=float)
        extent = np.asarray(at_path(inputs, rule['extent_path']), dtype=float)
        q = np.asarray(at_path(inputs, rule['quaternion_path']), dtype=float)
        if center.shape != (3,) or extent.shape != (3,) or q.shape != (4,) or not all(np.isfinite(a).all() for a in (center, extent, q)) or (extent < 0).any() or np.linalg.norm(q) < 1e-12:
            raise ValueError('invalid captured OBB reference')
        q = q / np.linalg.norm(q)
        w, x, y, z = q if rule['quaternion_order'] == 'wxyz' else q[[3, 0, 1, 2]]
        rotation = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                             [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                             [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
        return center, center + rotation[:, 0] * (extent[0] / 2 + 1), (rotation, extent)
    reference = at_path(inputs, rule['input_path'])
    if prop == 'point_to_cloud':
        cloud = np.asarray(reference.points if hasattr(reference, 'points') else reference, dtype=float)
        if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud) or not np.isfinite(cloud).all():
            raise ValueError('invalid captured point cloud')
        positive = cloud[0]
        negative = cloud.max(axis=0) + np.linalg.norm(np.ptp(cloud, axis=0)) + 1
        return positive, negative, cloud
    reference = np.asarray(reference, dtype=float)
    shape = (4,) if prop == 'quaternion_angle' else (3,)
    if reference.shape != shape or not np.isfinite(reference).all():
        raise ValueError('invalid captured geometric reference')
    if prop == 'point_distance':
        return reference, reference + np.array([1., 0., 0.]), reference
    norm = np.linalg.norm(reference)
    if norm < 1e-12:
        raise ValueError('zero reference direction or quaternion')
    unit = reference / norm
    basis = np.eye(len(unit))[int(np.argmin(np.abs(unit)))]
    orthogonal = basis - np.dot(basis, unit) * unit
    orthogonal /= np.linalg.norm(orthogonal)
    return unit, orthogonal, unit


def indexed_point(value, rule, inputs):
    """Resolve a real output index into a captured input collection; never round it."""
    index = at_path(value, rule.get('path', []))
    points = at_path(inputs, rule['input_path'])
    if isinstance(index, (bool, np.bool_)) or not isinstance(index, (int, np.integer)):
        raise ValueError('selected index must be an integer')
    if not isinstance(points, (list, tuple, np.ndarray)) or not 0 <= index < len(points):
        raise ValueError('selected index outside captured collection')
    point = np.asarray(at_path(points[int(index)], rule['point_path']), dtype=float)
    reference = np.asarray(at_path(inputs, rule['reference_path']), dtype=float)
    if point.shape != (3,) or reference.shape != (3,) or not np.isfinite(point).all() or not np.isfinite(reference).all():
        raise ValueError('invalid selected point or captured reference')
    return point, reference, int(index), len(points)


def planar_reference(inputs, rule):
    """Declared planar frame and class convention, not a task outcome label."""
    point = np.asarray(at_path(inputs, rule['input_path']), dtype=float)
    center = np.asarray(at_path(inputs, rule['center_path']), dtype=float)
    raw_yaw = at_path(inputs, rule['yaw_path'])
    if isinstance(raw_yaw, (bool, np.bool_)) or not isinstance(raw_yaw, (int, float, np.integer, np.floating)):
        raise ValueError('yaw must be a finite scalar in radians')
    yaw = float(raw_yaw)
    if point.shape not in ((2,), (3,)) or center.shape not in ((2,), (3,)) or not np.isfinite(point).all() or not np.isfinite(center).all() or not math.isfinite(yaw):
        raise ValueError('invalid captured planar reference')
    delta = point[:2] - center[:2]
    projection = -math.sin(yaw) * delta[0] + math.cos(yaw) * delta[1]
    label = rule['positive_label'] if projection >= rule['boundary'] else rule['negative_label']
    return label, point, center, yaw


def planar_obb_reference(inputs, rule):
    """XY direction of the unique thin OBB axis, signed toward a captured point."""
    center = np.asarray(at_path(inputs, rule['center_path']), dtype=float)
    extent = np.asarray(at_path(inputs, rule['extent_path']), dtype=float)
    q = np.asarray(at_path(inputs, rule['quaternion_path']), dtype=float)
    side = np.asarray(at_path(inputs, rule['side_reference_path']), dtype=float)
    if (center.shape != (3,) or extent.shape != (3,) or q.shape != (4,)
            or side.shape not in ((2,), (3,))
            or not all(np.isfinite(a).all() for a in (center, extent, q, side))
            or (extent <= 0).any() or np.linalg.norm(q) < 1e-12):
        raise ValueError('invalid captured planar OBB reference')
    axis = int(np.argmin(extent))
    if np.count_nonzero(np.isclose(extent, extent[axis], atol=1e-12, rtol=1e-12)) != 1:
        raise ValueError('ambiguous minimum extent axis')
    q = q / np.linalg.norm(q)
    w, x, y, z = q if rule['quaternion_order'] == 'wxyz' else q[[3, 0, 1, 2]]
    rotation = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                         [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                         [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    normal = rotation[:2, axis]
    if np.linalg.norm(normal) < 1e-12:
        raise ValueError('thin axis has no planar projection')
    normal = normal / np.linalg.norm(normal)
    sign = float(np.dot(side[:2] - center[:2], normal))
    if abs(sign) < 1e-12:
        raise ValueError('captured side reference does not orient the normal')
    return center, normal if sign > 0 else -normal, q, side


def planar_obb_controls(value, inputs, rule):
    center, normal, q, side = planar_obb_reference(inputs, rule)
    pose = np.asarray(at_path(value, rule.get('path', [])), dtype=float)
    if pose.shape not in ((2,), (3,)) or not np.isfinite(pose).all():
        raise ValueError('planar output must be XY or XY-yaw')
    raw_pose = at_path(value, rule.get('path', []))
    def with_pose(array):
        replacement = tuple(array.tolist()) if isinstance(raw_pose, tuple) else array.tolist() if isinstance(raw_pose, list) else array
        return replace_path(value, rule.get('path', []), replacement)
    controls = []
    for kind, direction in [('mathematical_positive_control', normal),
                            ('mathematical_counterexample', -normal),
                            ('orthogonal_direction_control', np.array([-normal[1], normal[0]]))]:
        controlled = pose.copy(); controlled[:2] = center[:2] + direction
        controls.append((kind, with_pose(controlled), inputs))
    if len(pose) == 3:
        controlled = pose.copy(); controlled[2] += 1.234
        controls.append(('yaw_invariance_control', with_pose(controlled), inputs))
    opposite_side = side.copy(); opposite_side[:2] = center[:2] - normal
    controls.append(('opposite_side_reference_control', controls[0][1],
                     replace_path(inputs, rule['side_reference_path'], opposite_side)))
    # Rotate only the reference frame and its orientation anchor; the output is
    # held fixed. This exposes a Critic that hardcodes the original normal.
    w, x, y, z = q if rule['quaternion_order'] == 'wxyz' else q[[3, 0, 1, 2]]
    h = math.sqrt(.5)
    rotated_q = np.array([h*(w-z), h*(x-y), h*(y+x), h*(z+w)])
    if rule['quaternion_order'] == 'xyzw':
        rotated_q = rotated_q[[1, 2, 3, 0]]
    rotated_side = side.copy(); rotated_side[:2] = center[:2] + [-normal[1], normal[0]]
    controlled_inputs = replace_path(inputs, rule['quaternion_path'], rotated_q)
    controlled_inputs = replace_path(controlled_inputs, rule['side_reference_path'], rotated_side)
    controls.append(('rotated_reference_control', controls[0][1], controlled_inputs))
    axis_inputs = replace_path(inputs, rule['quaternion_path'],
                               [1., 0., 0., 0.] if rule['quaternion_order'] == 'wxyz' else [0., 0., 0., 1.])
    axis_inputs = replace_path(axis_inputs, rule['extent_path'], [3., .1, 2.])
    axis_side = side.copy(); axis_side[:2] = center[:2] + [0., 2.]
    axis_inputs = replace_path(axis_inputs, rule['side_reference_path'], axis_side)
    axis_pose = pose.copy(); axis_pose[:2] = center[:2] + [0., 1.]
    controls.append(('minimum_axis_reference_control', with_pose(axis_pose), axis_inputs))
    return controls


def quaternion_axis_value(value, rule):
    """A unit quaternion's rotated local basis component, with no task semantics."""
    q = np.asarray(at_path(value, rule.get('path', [])), dtype=float)
    if (q.shape != (4,) or not np.isfinite(q).all()
            or not np.isclose(np.linalg.norm(q), 1., atol=1e-6, rtol=0)):
        return None
    w, x, y, z = q if rule['quaternion_order'] == 'wxyz' else q[[3, 0, 1, 2]]
    rotation = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                         [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                         [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    component = float(rotation[rule['world_axis'], rule['local_axis']])
    if rule.get('absolute', False): component = abs(component)
    if rule.get('measure', 'component') == 'range_violation':
        return max(0., rule['minimum']-component)+max(0., component-rule['maximum'])
    return component


def quaternion_axis_controls(output, inputs, rule):
    # Unit rotations vary the formula's input while preserving its domain.
    # Identity, right-angle rotations and sign-equivalent quaternions exercise
    # components across axes; no preferred task orientation is selected.
    quaternions = [np.array([1., 0., 0., 0.])]
    for axis in range(3):
        for angle in (np.pi/2, -np.pi/2, np.pi):
            q = np.zeros(4); q[0] = np.cos(angle/2); q[axis+1] = np.sin(angle/2)
            quaternions.extend([q, -q])
    return [('quaternion_rotation_control',
             replace_path(output, rule.get('path', []),
                          q if rule['quaternion_order'] == 'wxyz' else q[[1,2,3,0]]), inputs)
            for q in quaternions]


def coordinate_distance_points(output, inputs, rule):
    first = np.asarray(at_path(output, rule.get('path', [])), dtype=float)
    reference_tree = inputs if rule['reference_source'] == 'input' else output
    second = np.asarray(at_path(reference_tree, rule['reference_path']), dtype=float)
    axes = rule['coordinates']
    if (first.ndim != 1 or second.ndim != 1 or max(axes) >= min(len(first), len(second))
            or not np.isfinite(first[axes]).all() or not np.isfinite(second[axes]).all()):
        raise ValueError('coordinate distance is outside the declared vector domain')
    return first, second


def coordinate_distance_value(output, inputs, rule):
    first, second = coordinate_distance_points(output, inputs, rule)
    distance = math.hypot(*(float(first[a])-float(second[a]) for a in rule['coordinates']))
    if not math.isfinite(distance):
        return None
    if rule.get('measure', 'distance') == 'range_violation':
        return max(0., rule['minimum']-distance)+max(0., distance-rule['maximum'])
    return distance


def coordinate_distance_controls(output, inputs, rule):
    first, second = coordinate_distance_points(output, inputs, rule)
    path, ref_path, axes = rule.get('path', []), rule['reference_path'], rule['coordinates']
    # Preserve containers and unused coordinates, including any angular field.
    def set_coordinates(tree, target, values):
        for axis, value in zip(axes, values):
            tree = replace_path(tree, target+[axis], float(value))
        return tree
    reference = second[axes]
    controls = []
    distances = [0., 1.]
    if rule.get('measure') == 'range_violation':
        distances += [(rule['minimum']+rule['maximum'])/2, rule['maximum']+1.]
    for coordinate in range(len(axes)):
        for distance in distances:
            for sign in (-1., 1.):
                point = reference.copy(); point[coordinate] += sign*distance
                changed = set_coordinates(output, path, point)
                controls.append(('coordinate_distance_control', changed, inputs))
                other = point.copy(); other[coordinate] += 2.
                if rule['reference_source'] == 'input':
                    controls.append(('coordinate_reference_control', changed, set_coordinates(inputs, ref_path, other)))
                else:
                    controls.append(('coordinate_reference_control', set_coordinates(changed, ref_path, other), inputs))
    # A common translation must preserve distance; excluded coordinates must
    # not enter the formula. Neither operation generates task labels.
    changed = set_coordinates(output, path, first[axes]+3.)
    if rule['reference_source'] == 'input':
        controls.append(('coordinate_translation_control', changed, set_coordinates(inputs, ref_path, reference+3.)))
    else:
        controls.append(('coordinate_translation_control', set_coordinates(changed, ref_path, reference+3.), inputs))
    for axis in set(range(len(first)))-set(axes):
        controls.append(('excluded_coordinate_control', replace_path(output, path+[axis], 17.), inputs))
    for axis in set(range(len(second)))-set(axes):
        if rule['reference_source'] == 'input':
            controls.append(('excluded_reference_coordinate_control', output, replace_path(inputs, ref_path+[axis], 17.)))
        else:
            controls.append(('excluded_reference_coordinate_control', replace_path(output, ref_path+[axis], 17.), inputs))
    return controls


def mathematical_value(value, rule, inputs=None):
    """Check only the declared property, never infer a task success label."""
    if rule['property'] == 'planar_obb_angle':
        center, normal, _, _ = planar_obb_reference(inputs, rule)
        pose = np.asarray(at_path(value, rule.get('path', [])), dtype=float)
        if pose.shape not in ((2,), (3,)) or not np.isfinite(pose).all():
            return None
        delta = pose[:2] - center[:2]
        norm = np.linalg.norm(delta)
        if norm < 1e-12:
            return None
        return float(np.arccos(np.clip(np.dot(delta / norm, normal), -1, 1)))
    if rule['property'] == 'coordinate_distance':
        return coordinate_distance_value(value, inputs, rule)
    if rule['property'] == 'quaternion_axis_component':
        return quaternion_axis_value(value, rule)
    if rule['property'] == 'indexed_point_distance':
        point, reference, _, _ = indexed_point(value, rule, inputs)
        return float(np.linalg.norm(point - reference))
    if rule['property'] == 'planar_halfspace_label':
        selected = at_path(value, rule.get('path', []))
        if isinstance(selected, (bool, np.bool_)) or not isinstance(selected, (int, np.integer)) or selected not in (rule['positive_label'], rule['negative_label']):
            raise ValueError('output class must be one of the declared integer labels')
        expected, _, _, _ = planar_reference(inputs, rule)
        return int(selected != expected)
    a = np.asarray(at_path(value, rule.get('path', [])), dtype=float)
    prop = rule['property']
    if prop in REFERENCE_PROPERTIES:
        if not np.isfinite(a).all() or a.shape != ((4,) if prop == 'quaternion_angle' else (3,)):
            return None
        positive, _, reference = reference_controls(inputs, rule)
        if prop == 'point_distance':
            return float(np.linalg.norm(a - reference))
        if prop == 'point_to_cloud':
            return float(np.min(np.linalg.norm(reference - a, axis=1)))
        if prop == 'obb_distance':
            rotation, extent = reference
            return float(np.linalg.norm(np.maximum(np.abs(rotation.T @ (a - positive)) - extent / 2, 0)))
        norm = np.linalg.norm(a)
        if norm < 1e-12:
            return None
        cosine = float(np.clip(np.dot(a / norm, reference), -1, 1))
        if prop == 'quaternion_angle':
            return float(2 * np.arccos(abs(cosine)))
        return float(np.arccos(abs(cosine) if rule.get('unsigned', False) else cosine))
    if prop == 'finite':
        return float(not np.isfinite(a).all())
    if not np.isfinite(a).all():
        return None
    if prop == 'unit_norm':
        return abs(float(np.linalg.norm(a)) - 1.)
    if prop == 'rotation_orthogonality':
        if a.shape not in {(3, 3), (4, 4)}:
            return None
        return float(np.linalg.norm(a[:3, :3].T @ a[:3, :3] - np.eye(3)))
    if prop == 'orthogonality':
        if a.ndim != 2 or a.shape[0] != a.shape[1]:
            return None
        return float(np.linalg.norm(a.T @ a - np.eye(a.shape[0])))
    if prop == 'rigid_transform':
        if a.shape != (4, 4):
            return None
        return float(np.linalg.norm(a[:3, :3].T @ a[:3, :3] - np.eye(3))
                     + abs(np.linalg.det(a[:3, :3]) - 1) + np.linalg.norm(a[3] - [0, 0, 0, 1]))
    if prop == 'range':
        return float(np.maximum(rule['minimum'] - a, 0).sum() + np.maximum(a - rule['maximum'], 0).sum())
    return None


def replace_path(value, path, new):
    if not path:
        return new
    result = copy.deepcopy(value)
    key = path[0]
    if isinstance(result, tuple):
        items = list(result); items[key] = replace_path(items[key], path[1:], new)
        return tuple(items)
    result[key] = replace_path(result[key], path[1:], new)
    return result


def positive_control(selected, rule):
    prop = rule['property']
    if prop == 'finite':
        return np.nan_to_num(selected, nan=0., posinf=0., neginf=0.)
    if prop == 'unit_norm' and selected.size:
        value = np.nan_to_num(selected, nan=0., posinf=0., neginf=0.)
        norm = np.linalg.norm(value)
        if norm > 0 and np.isfinite(norm):
            return value / norm
        value = np.zeros(selected.shape); value.flat[0] = 1.
        return value
    if prop == 'orthogonality' and selected.ndim == 2 and selected.shape[0] == selected.shape[1]:
        return np.eye(selected.shape[0])
    if prop == 'rotation_orthogonality' and selected.shape == (3, 3):
        return np.eye(3)
    if prop in {'rotation_orthogonality', 'rigid_transform'} and selected.shape == (4, 4):
        value = np.eye(4); value[:3, 3] = np.nan_to_num(selected[:3, 3], nan=0., posinf=0., neginf=0.)
        return value
    if prop == 'range':
        return np.full(selected.shape, rule['minimum'] / 2 + rule['maximum'] / 2)
    return None


def inspect_critic(source, spec, training, runner, *, training_ids=None):
    # The bounded diagnostic sample is not the full provenance whitelist.
    # References may name other real training cases in the same frozen archive.
    valid_ids = set(training_ids if training_ids is not None else (c['id'] for c in training['cases']))
    if any(c['id'] not in valid_ids for c in training['cases']):
        raise ValueError('diagnostic sample must contain training cases only')
    validate_spec(spec, valid_ids)
    errors, checks, values = [], [], []
    verified, mutated = set(), set()
    for index, case in enumerate(training['cases'][:16]):
        if not case.get('input_replayable') or not case.get('output_replayable'):
            continue
        result = runner.assess(source, case, case['output'], evaluation_spec=spec, cache=False)
        repeat = runner.assess(source, case, case['output'], evaluation_spec=spec, cache=False) if index < 2 else result
        clean = lambda x: {k: v for k, v in x.items() if k != 'cache_hit'}
        if clean(result) != clean(repeat):
            errors.append({'case_id': case['id'], 'reason': 'non-deterministic assessment'})
        if 'error' in result:
            errors.append({'case_id': case['id'], 'reason': result['error']})
        values.append(result)
        output = decode(case['output'])
        inputs = decode(case['inputs'])
        equivalent_outputs = []
        for relation in spec.get('equivalences', []):
            try:
                array = np.asarray(at_path(output, relation['path']), dtype=float)
                transform = relation['transform']
                shape_valid = (array.shape == (4,) if transform == 'quaternion_sign' else
                               array.shape == (3,) if transform == 'unsigned_axis_sign' else
                               array.ndim == 2 and array.shape[1] == 3)
                if not shape_valid or not np.isfinite(array).all():
                    continue
                transformed = array[::-1].copy() if transform == 'point_permutation' else -array
                observed = replace_path(output, relation['path'], transformed)
                assessment = runner.assess(source, case, encode(observed), evaluation_spec=spec)
                equivalent_outputs.append((relation, observed, assessment))
            except (ValueError, TypeError, KeyError, IndexError):
                continue
        for rule_index, rule in enumerate(spec['checks']):
            if result.get('metrics', {}).get(rule['metric']) is None:
                # Per-metric abstention cannot certify this real output. Other
                # supported outputs must still pass all constructed controls.
                checks.append({'case_id': case['id'], 'kind': 'outside_metric_scope',
                               'metric': rule['metric'], 'applicable': False,
                               'passed': None, 'reason': 'Critic explicitly abstained on this metric'})
                continue
            try:
                selected = np.asarray(at_path(output, rule.get('path', [])), dtype=float)
                controls = None
                indexed = rule['property'] == 'indexed_point_distance'
                classified = rule['property'] == 'planar_halfspace_label'
                planar_obb = rule['property'] == 'planar_obb_angle'
                quaternion_axis = rule['property'] == 'quaternion_axis_component'
                coordinate_distance = rule['property'] == 'coordinate_distance'
                observations = [('real', output, inputs)]
                if coordinate_distance:
                    if rule_index not in mutated:
                        observations.extend(coordinate_distance_controls(output, inputs, rule))
                        mutated.add(rule_index)
                elif quaternion_axis:
                    if rule_index not in mutated:
                        observations.extend(quaternion_axis_controls(output, inputs, rule))
                        mutated.add(rule_index)
                elif planar_obb:
                    if rule_index not in mutated:
                        observations.extend(planar_obb_controls(output, inputs, rule))
                        mutated.add(rule_index)
                elif classified:
                    label, point, center, yaw = planar_reference(inputs, rule)
                    if rule_index not in mutated:
                        other = rule['negative_label'] if label == rule['positive_label'] else rule['positive_label']
                        observations.extend([
                            ('mathematical_positive_control', replace_path(output, rule.get('path', []), label), inputs),
                            ('mathematical_counterexample', replace_path(output, rule.get('path', []), other), inputs),
                        ])
                        for angle in (yaw, yaw + math.pi):
                            for offset in (-1., 1.):
                                control_point = point.copy()
                                control_point[:2] = center[:2] + np.array([-math.sin(angle), math.cos(angle)]) * (rule['boundary'] + offset)
                                controlled = replace_path(inputs, rule['input_path'], control_point)
                                controlled = replace_path(controlled, rule['yaw_path'], angle)
                                observations.append(('planar_reference_counterexample', output, controlled))
                        mutated.add(rule_index)
                elif indexed:
                    point, _, selected_index, count = indexed_point(output, rule, inputs)
                    if rule_index not in mutated:
                        # Synthetic reference inputs test the formula, not task labels.
                        # Also vary the chosen index so an evaluator ignoring it fails.
                        observations.extend([
                            ('mathematical_positive_control', output, replace_path(inputs, rule['reference_path'], point)),
                            ('mathematical_counterexample', output, replace_path(inputs, rule['reference_path'], point + [1., 0., 0.])),
                        ])
                        if count > 1:
                            observations.append(('selected_index_counterexample',
                                replace_path(output, rule.get('path', []), (selected_index + 1) % count), inputs))
                        mutated.add(rule_index)
                elif rule['property'] in REFERENCE_PROPERTIES:
                    positive, mutant, _ = reference_controls(inputs, rule)
                    controls = positive
                elif rule['property'] == 'finite':
                    mutant = np.full(selected.shape, float('nan'))
                elif rule['property'] in {'unit_norm', 'orthogonality', 'rotation_orthogonality', 'rigid_transform'}:
                    mutant = selected * 2
                else:
                    mutant = np.full(selected.shape, rule['maximum'] + 1)
                if not indexed and not classified and not planar_obb and not quaternion_axis and not coordinate_distance and rule_index not in mutated:
                    original = at_path(output, rule.get('path', []))
                    if selected.ndim == 0 and isinstance(original, (int, float)):
                        # Preserve the numeric leaf domain for negative controls,
                        # just as for positive controls. A 0-d ndarray inserted
                        # into a Python vector changes its element type.
                        mutant = float(mutant)
                    observations.append(('mathematical_counterexample', replace_path(output, rule.get('path', []), mutant), inputs))
                    positive = controls if controls is not None else positive_control(selected, rule)
                    if positive is not None:
                        original = at_path(output, rule.get('path', []))
                        if selected.ndim == 0 and isinstance(original, (int, float)):
                            positive = float(positive)
                        observations.append(('mathematical_positive_control', replace_path(output, rule.get('path', []), positive), inputs))
                    mutated.add(rule_index)
                for kind, observed, observed_inputs in observations:
                    expected = mathematical_value(observed, rule, observed_inputs)
                    control_case = case if observed_inputs is inputs else case | {'inputs': encode(observed_inputs)}
                    assessment = (result if kind == 'real' else runner.assess(source, control_case, encode(observed), evaluation_spec=spec))
                    actual = assessment.get('metrics', {}).get(rule['metric'])
                    # An explicit abstention is allowed outside the declared
                    # scope, but cannot certify a discriminatory metric.
                    passed = expected is not None and actual is not None and bool(np.isclose(actual, expected, atol=rule.get('atol', 1e-6), rtol=1e-6))
                    checks.append({'case_id': case['id'], 'kind': kind, 'metric': rule['metric'],
                                   'expected_property_value': expected, 'observed': actual, 'passed': passed,
                                   'input_kind': 'mathematical_control' if observed_inputs is not inputs else 'captured'})
                    if actual is not None and expected is not None and not passed:
                        errors.append({'case_id': case['id'], 'reason': 'metric contradicts independent property', 'metric': rule['metric']})
                for relation, observed, assessment in equivalent_outputs:
                    if rule['metric'] not in relation['metrics']:
                        continue
                    original = mathematical_value(output, rule, inputs)
                    expected = mathematical_value(observed, rule, inputs)
                    actual = assessment.get('metrics', {}).get(rule['metric'])
                    invariant = (original is not None and expected is not None and
                                 bool(np.isclose(original, expected, atol=rule.get('atol', 1e-6), rtol=1e-6)))
                    passed = invariant and actual is not None and bool(np.isclose(actual, expected, atol=rule.get('atol', 1e-6), rtol=1e-6))
                    checks.append({'case_id': case['id'], 'kind': relation['transform'], 'metric': rule['metric'],
                                   'expected_property_value': expected, 'observed': actual, 'passed': passed})
                    if not passed:
                        errors.append({'case_id': case['id'], 'reason': 'declared equivalence failed independent check', 'metric': rule['metric']})
            except (ValueError, TypeError, KeyError, IndexError) as exc:
                checks.append({'case_id': case['id'], 'metric': rule['metric'], 'passed': False,
                               'reason': 'property not applicable: ' + str(exc)})
    for name in spec['metrics']:
        relevant = [c for c in checks if c['metric'] == name and c.get('applicable', True)]
        values_for_metric = [c.get('expected_property_value') for c in relevant]
        discriminates = (any(v is not None and abs(v) <= 1e-6 for v in values_for_metric)
                         and any(v is not None and abs(v) > 1e-6 for v in values_for_metric))
        if relevant and all(c['passed'] for c in relevant) and discriminates:
            verified.add(name)
    predictions = [v.get('probability_success') for v in values if v.get('probability_success') is not None]
    # assess and aggregate form one predictor. Cached aggregation must not hide
    # nondeterminism in a generated scene-level program. Use training scenes only.
    cases = {c['id']: c for c in training['cases']}
    aggregation_checks = []
    for execution in training.get('executions', []):
        calls = [cases[i] for i in execution['case_ids'] if i in cases]
        if (not execution.get('capture_complete') or not calls
                or len(calls) != execution.get('target_total', len(execution['case_ids']))
                or any(not c.get('input_replayable') or not c.get('output_replayable') for c in calls)):
            continue
        assessments = [runner.assess(source, c, c['output'], evaluation_spec=spec) for c in calls]
        if any(a.get('probability_success') is None for a in assessments):
            continue
        context = {'tool_id': calls[0]['tool_id'], 'spec': calls[0]['spec'],
                   'contexts': execution['tool_contexts'][calls[0]['tool_id']]}
        first = runner.aggregate(source, assessments, context, cache=False)
        second = runner.aggregate(source, assessments, context, cache=False)
        aggregation_checks.append({'execution_id': execution['id'], 'passed': first == second})
        if first != second:
            errors.append({'execution_id': execution['id'], 'reason': 'non-deterministic scene aggregation'})
        if len(aggregation_checks) >= 2:
            break
    global_errors = [e for e in errors if not e.get('metric')]
    unknown_metrics = sorted(set(spec['metrics']) - verified)
    return {'usable': not errors, 'diagnostic_usable': not global_errors and (not errors or bool(verified)),
            'partial': bool(verified and unknown_metrics), 'unknown_metrics': unknown_metrics,
            'errors': errors, 'checks': checks, 'verified_metrics': sorted(verified),
            'aggregation_checks': aggregation_checks,
            'tested_cases': len(values), 'check_pass_count': sum(c['passed'] is True for c in checks),
            'assessment_coverage': sum(v['status'] != 'unknown' for v in values),
            'constant_probability': bool(predictions and len(set(predictions)) == 1),
            'scope': 'Mathematical properties only; these counterexamples are not task labels'}

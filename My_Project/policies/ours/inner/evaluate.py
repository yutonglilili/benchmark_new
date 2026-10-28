"""Fixed factual diagnostics and public-only numerical replay. No learned critic."""
import ast
import math
from pathlib import Path
import time
import numpy as np

from ..contract_checks import check
from ..replay_compare import equivalent, at_path, missing_output_reference
from ..runtime import decode
from ..registry import fingerprint
from ..artifacts import write_json, digest
from ..pose_api import Pose
from .snapshot import SnapshotScene

KINDS = {'position', 'orientation', 'axis', 'trajectory', 'mask'}


def recorded_contract_diagnostics(data, spec):
    """Surface recorded interface defects before generation, without replay claims."""
    errors, valid, unavailable = [], 0, []
    for case in data['cases']:
        if not case.get('output_replayable') or missing_output_reference(case):
            unavailable.append({'case_id': case['id'], 'reason': 'no replayable recorded output'})
            continue
        try:
            issues = check(decode(case['output']), spec.get('output_schema', {}))
        except (KeyError, ValueError, TypeError, IndexError, OSError) as exc:
            unavailable.append({'case_id': case['id'], 'reason': f'{type(exc).__name__}: {exc}'})
            continue
        if issues:
            errors.append({'case_id': case['id'], 'errors': issues})
        else:
            valid += 1
    return {'valid_recorded_outputs': valid, 'invalid_recorded_outputs': errors,
            'unavailable_outputs': len(unavailable), 'unavailable_cases': unavailable,
            'scope': 'Recorded public outputs checked against the declared contract; '
                     'this does not establish numerical reproducibility or task success.'}


def validate_checks(checks):
    if not isinstance(checks, list):
        raise ValueError('privileged_checks must be a list')
    names = set()
    for c in checks:
        if not isinstance(c, dict) or c.get('kind') not in KINDS:
            raise ValueError('unknown factual check')
        if not isinstance(c.get('name'), str) or not c['name'] or c['name'] in names:
            raise ValueError('factual checks require unique names')
        names.add(c['name'])
        for key in ('output_path',):
            if not isinstance(c.get(key), list) or any(type(p) not in (str, int) for p in c[key]):
                raise ValueError('factual check requires explicit output_path')
        key = 'joint' if c['kind'] in ('axis', 'trajectory') else 'entity'
        if not isinstance(c.get(key), str) or not c[key]:
            raise ValueError('factual check requires explicit ' + key)
        if c['kind'] == 'orientation' and c.get('quaternion_order') != 'xyzw':
            raise ValueError('Ours pose v1 orientation outputs require quaternion_order=xyzw')
        if c['kind'] == 'trajectory' and not isinstance(c.get('start_input_path'), list):
            raise ValueError('trajectory requires a public start_input_path')
        if c['kind'] == 'mask' and not isinstance(c.get('camera'), str):
            raise ValueError('mask requires camera')
    return checks


def candidate_boundary(source):
    """Early rejection supplements process isolation; this is not a sandbox."""
    tree = ast.parse(Path(source).read_text())
    denied_roots = {'policies', 'isaacsim', 'isaaclab', 'omni', 'pxr'}
    denied_symbols = {'PrivilegedScene', 'SnapshotScene', 'privileged_api', 'HumanPolicy', 'human_policy'}
    denied_paths = ('human_policy', 'privileged_api', 'privileged_measurements', 'inputs/privileged')
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports = [node.module or '']
        else:
            imports = []
        if any(n.split('.')[0] in denied_roots or 'privileged' in n or
               n in {'l3', 'l3_rules', 'human_policy', 'human_policy_rules', 'inputs.human_policy'}
               for n in imports):
            errors.append('candidate imports privileged/simulator infrastructure')
        if isinstance(node, ast.ImportFrom) and any(alias.name in denied_symbols for alias in node.names):
            errors.append('candidate imports developer capability')
        if isinstance(node, ast.Name) and node.id in denied_symbols:
            errors.append('candidate references developer capability')
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and any(
                token in node.value for token in denied_paths):
            errors.append('candidate references developer capability path')
    return sorted(set(errors))


def diagnose(c, inputs, output, scene):
    """Every number has a stated reference meaning; never a task-success label."""
    value = np.asarray(at_path(output, c['output_path']))
    if not np.isfinite(value).all():
        raise ValueError('nonfinite candidate measurement')
    kind = c['kind']
    if kind == 'position':
        if value.shape != (3,): raise ValueError('position must be world XYZ')
        p = scene.get_pose(c['entity']).data['position']
        return {'origin_error_m': float(np.linalg.norm(value - p))}, 'entity_origin_distance'
    if kind == 'orientation':
        if value.shape != (4,) or np.linalg.norm(value) < 1e-12: raise ValueError('invalid quaternion')
        if c['quaternion_order'] != 'xyzw':
            raise ValueError('orientation outputs must use canonical XYZW')
        value = Pose.quaternion(value)
        ref = np.asarray(scene.get_pose(c['entity']).data['quaternion_xyzw'])
        cosine = abs(float(np.dot(value / np.linalg.norm(value), ref / np.linalg.norm(ref))))
        return {'orientation_error_rad': 2 * math.acos(np.clip(cosine, 0, 1))}, 'entity_orientation'
    if kind == 'mask':
        ref = scene.get_visible_mask(c['entity'], c['camera']).data
        # The input must carry the actual source camera frame, not a guessed sim timestamp.
        frame_path = c.get('camera_frame_input_path')
        if frame_path is None or int(at_path(inputs, frame_path)) != ref['camera_frame']:
            raise LookupError('camera frame alignment is unavailable or mismatched')
        mask = np.asarray(ref['mask'])
        if value.dtype != np.bool_ or value.shape != mask.shape: raise ValueError('mask must match boolean renderer dimensions')
        union = np.logical_or(mask, value).sum()
        if not union: raise LookupError('empty union does not establish segmentation correctness')
        return {'mask_error': 1 - float(np.logical_and(mask, value).sum() / union)}, 'same_camera_frame_visible_mask'
    axis = scene.get_joint_axis(c['joint']).data
    d = np.asarray(axis['direction_world'], float)
    d = d / np.linalg.norm(d)
    if kind == 'axis':
        if value.shape != (3,) or np.linalg.norm(value) < 1e-12: raise ValueError('invalid axis')
        return {'unsigned_axis_error_rad': math.acos(np.clip(abs(np.dot(d, value / np.linalg.norm(value))), 0, 1))}, 'unsigned_joint_axis'
    if value.ndim != 2 or value.shape[1] != 3 or not len(value): raise ValueError('trajectory must be N by 3 world XYZ')
    start = np.asarray(at_path(inputs, c['start_input_path']), float)
    if start.shape != (3,) or not np.isfinite(start).all(): raise ValueError('invalid public trajectory start')
    if axis['kind'] == 'prismatic':
        v = value - start
        return {'off_axis_m': float(np.linalg.norm(v - (v @ d)[:, None] * d, axis=1).max())}, 'fixed_rigid_grasp_model_only'
    origin = np.asarray(axis['point_world'])
    offset, initial = value - origin, start - origin
    h, h0 = offset @ d, initial @ d
    radius, r0 = np.linalg.norm(offset - h[:, None] * d, axis=1), np.linalg.norm(initial - h0 * d)
    return {'radial_error_m': float(np.abs(radius - r0).max()),
            'axial_error_m': float(np.abs(h - h0).max())}, 'fixed_rigid_grasp_model_only'


class FactualEvaluator:
    def __init__(self, runner):
        self.runner = runner

    def evaluate(self, base, candidate, data, checks, output):
        checks = validate_checks(checks)
        began = time.monotonic()
        errors = candidate_boundary(candidate['source'])
        rows, unavailable = [], []
        for case in data['cases']:
            if not case.get('input_replayable') or case['context_id'] not in base['contexts'].values():
                continue
            if missing_output_reference(case):
                unavailable.append({'case_id':case['id'],'reason':case['recording_error'],
                    'scope':'No serializable recorded output; numerical reproduction is unknown. Native public-policy testing is required.'})
                continue
            old = self.runner.tool(base['source'], case)
            new = self.runner.tool(candidate['source'], case) if not errors else {'status': 'error', 'error': str(errors)}
            row = {'case_id': case['id'], 'execution_id': case['execution_id'], 'seed': case['seed'],
                   'status': 'replayed' if new['status'] == 'ok' else 'error', 'diagnostics': {}, 'unknowns': []}
            output_matches = bool(old['status'] == 'ok' and case.get('output_replayable') and
                equivalent(old['output'], case['output'], base['spec']))
            error_matches = bool(old['status'] == 'error' and isinstance(case.get('tool_error'), str)
                and case['tool_error'] and old.get('error') == case['tool_error'])
            row['baseline_reproducible'] = output_matches or error_matches
            row['baseline_reproduction_kind'] = 'output' if output_matches else 'error' if error_matches else 'unmatched'
            row['baseline_execution'] = {k:old[k] for k in ('status','error') if k in old}
            row['baseline_hard_errors'] = (check(decode(old['output']), base['spec'].get('output_schema', {}))
                                           if old['status'] == 'ok' else [])
            row['baseline_contract_valid'] = not row['baseline_hard_errors'] if output_matches else None
            if old['status'] == 'ok':
                row['baseline_output'] = old['output']
            if new['status'] != 'ok':
                row['error'] = new.get('error', new['status'])
                rows.append(row); continue
            value = decode(new['output'])
            row.update(candidate_output=new['output'], contract_errors=check(value, candidate['spec'].get('output_schema', {})),
                       output_changed=error_matches or old['status'] == 'ok' and not equivalent(old['output'], new['output'], base['spec']),
                       baseline_error_repaired=error_matches)
            row['contract_repair'] = bool(output_matches and row['baseline_hard_errors'] and not row['contract_errors'])
            row['contract_regression'] = (bool(row['contract_errors']) if row['baseline_contract_valid'] is True
                                          else False if output_matches and not row['contract_errors'] else None)
            for c in checks:
                try:
                    scene = SnapshotScene(case['privileged'], audit=False)
                    inputs = decode(case['inputs'])
                    cm, scope = diagnose(c, inputs, value, scene)
                    bm, _ = diagnose(c, inputs, decode(old['output']), scene) if old['status'] == 'ok' else ({}, scope)
                    row['diagnostics'][c['name']] = {'candidate': cm, 'baseline': bm, 'scope': scope,
                        'deltas': {k: bm[k] - v for k, v in cm.items() if k in bm},
                        'can_reject_without_execution': False,
                        'binding_status': 'declared_output_semantics_not_independently_certified'}
                except (KeyError, LookupError, ValueError, TypeError, IndexError, OSError) as exc:
                    row['unknowns'].append({'check': c['name'], 'reason': str(exc)})
            if not checks: row['unknowns'].append({'reason': 'no explicit factual output bindings; use asset facts and real execution'})
            rows.append(row)
        report = {'protocol': 'privileged', 'tool_id': base['tool_id'],
                  'identity': {'tool': digest(Path(candidate['source'])), 'baseline_tool': digest(Path(base['source'])),
                               'data': fingerprint(data), 'checks': fingerprint(checks), 'contexts': base['contexts']},
                  'rows': rows, 'unavailable_cases': unavailable, 'case_count': len(rows),
                  'candidate_valid_count': sum(r['status'] == 'replayed' and not r['contract_errors'] for r in rows),
                  'baseline_hard_errors': sum(len(r.get('baseline_hard_errors', [])) for r in rows),
                  'baseline_contract_valid_count': sum(r.get('baseline_contract_valid') is True for r in rows),
                  'contract_repair_count': sum(bool(r.get('contract_repair')) for r in rows),
                  'contract_regression_count': sum(r.get('contract_regression') is True for r in rows),
                  'tool_errors': [r['case_id'] for r in rows if r['status'] != 'replayed'],
                  'hard_errors': errors + [r['case_id'] for r in rows if r.get('contract_errors')],
                  'wall_seconds': time.monotonic() - began,
                  'scope': 'Public-input replay plus factual diagnostics; no predicted task success'}
        write_json(output, report)
        return report

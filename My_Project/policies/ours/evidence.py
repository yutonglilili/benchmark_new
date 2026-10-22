"""Compact model views of immutable numerical evidence; raw values stay in files."""
import base64
import io
import json
from pathlib import Path
import numpy as np
from .pose_api import Pose


def publish_pose_records(directory, api, *, max_records=512):
    """Canonical public pose view; original API records remain provenance.

    Only pose-size arrays are loaded. No point cloud/mesh is expanded here.
    """
    import hashlib
    records = []
    api = Path(api).resolve()
    def small(value, shape):
        if isinstance(value, dict) and 'array' in value:
            meta = value['array']
            file = (api / meta['path']).resolve()
            if (not file.is_relative_to(api) or file.is_symlink() or file.stat().st_size > 4096
                    or hashlib.sha256(file.read_bytes()).hexdigest() != meta['sha256']):
                raise ValueError('public pose array integrity failure')
            array = np.load(file, allow_pickle=False)
            if list(array.shape) != meta['shape'] or str(array.dtype) != meta['dtype']:
                raise ValueError('public pose array metadata mismatch')
        else:
            array = np.asarray(value, dtype=float)
        if array.shape != shape or not np.isfinite(array).all():
            raise ValueError('public pose array shape/value mismatch')
        return array
    def serial(value):
        if isinstance(value, np.ndarray): return value.tolist()
        if isinstance(value, dict): return {k:serial(v) for k,v in value.items()}
        if isinstance(value, (list, tuple)): return [serial(v) for v in value]
        return value
    for manifest in sorted((api / 'operations').glob('*/manifest.json')):
        if len(records) >= max_records: break
        data = json.loads(manifest.read_text())
        name = data.get('public_name')
        if name not in {'get_robot_position', 'get_object_pose', 'sample_grasp_pose', 'get_current_eef_pose'}: continue
        row = {'operation_id':data['operation_id'], 'public_name':name,
               'source_manifest':str(manifest.relative_to(api)),
               'source_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}
        try:
            value = data['result']
            if name == 'get_robot_position':
                row['pose'] = Pose.robot((small(value[0], (3,)), small(value[1], (4,)), small(value[2], ())))
            elif name == 'get_current_eef_pose':
                row['pose'] = Pose.eef((small(value[0], (3,)), small(value[1], (4,))))
            elif name == 'get_object_pose':
                if value is None or all(v is None for v in value):
                    raise LookupError('public perception returned no pose')
                row['pose'] = Pose.object((small(value[0], (3,)), small(value[1], (4,)), None, None, None))['pose']
            else:
                if value is None or all(v is None for v in value):
                    raise LookupError('public grasp sampling returned no poses')
                row.update(Pose.grasps([[tuple((small(p[0], (3,)), small(p[1], (4,))))
                                       for p in group] if group is not None else None for group in value]))
            row['status'] = 'ok'
        except (ValueError, TypeError, KeyError, IndexError, LookupError, OSError) as exc:
            row.update(status='unavailable', reason=str(exc))
        records.append(serial(row))
    path = Path(directory) / 'poses.json'
    text = json.dumps({'pose_format':Pose.FORMAT, 'records':records,
                       'truncated':len(records) >= max_records}, allow_nan=False, indent=2)+'\n'
    if path.exists() and path.read_text() != text:
        raise ValueError('canonical public pose records changed')
    if not path.exists(): path.write_text(text)
    path.chmod(0o444)
    return path


def describe(value):
    if not isinstance(value, dict):
        return value if not isinstance(value, str) or len(value) < 200 else value[:200] + '...'
    kind = value.get('__ours_type__')
    if kind == 'ndarray':
        try:
            array = np.load(io.BytesIO(base64.b64decode(value['npy'])), allow_pickle=False)
            summary = {'type': 'ndarray', 'shape': list(array.shape), 'dtype': str(array.dtype)}
            if array.size <= 24:
                summary['values'] = array.tolist()
            elif np.issubdtype(array.dtype, np.number):
                finite = array[np.isfinite(array)]
                summary.update(finite_count=int(finite.size), minimum=float(finite.min()) if finite.size else None,
                               maximum=float(finite.max()) if finite.size else None)
            return summary
        except (ValueError, KeyError):
            return {'type': 'invalid ndarray'}
    if kind in ('tuple', 'list'):
        return {'type': kind, 'items': [describe(x) for x in value['items'][:12]], 'length': len(value['items'])}
    if kind == 'dict':
        return {k: describe(v) for k, v in value['items'].items()}
    return {k: describe(v) for k, v in value.items()}


def representative_rows(rows, limit):
    """Prompt sampling only: prioritize defects, balance groups, keep raw data."""
    if limit is None or len(rows) <= limit:
        return rows
    if type(limit) is not int or limit <= 0:
        raise ValueError('prompt row limit must be positive')
    def priority(row):
        return (bool(row.get('tool_error') or row.get('status') == 'tool_error' or row.get('hard_errors')),
                row.get('candidate', {}).get('status') in {'fail', 'unknown'} and row.get('baseline', {}).get('status') == 'pass',
                any(v < -1e-9 for v in row.get('metric_deltas', {}).values()),
                bool(row.get('objective_repair')), bool(row.get('output_changed')))
    groups = {}
    for index, row in enumerate(rows):
        groups.setdefault(row.get('group', 'unknown'), []).append((index, row))
    for group in groups.values():
        group.sort(key=lambda pair: (priority(pair[1]), -pair[0]), reverse=True)
    selected = []
    for depth in range(max(len(g) for g in groups.values())):
        for key in sorted(groups):
            if depth < len(groups[key]):
                selected.append(groups[key][depth])
                if len(selected) == limit:
                    return [row for _, row in sorted(selected)]
    return [row for _, row in sorted(selected)]


def archive_view(data, *, max_cases=None):
    cases = representative_rows(data['cases'], max_cases)
    return {'executions': data['executions'], 'case_count': len(data['cases']),
            'case_view_truncated': len(cases) < len(data['cases']), 'cases': [
        {k: c[k] for k in ('id', 'execution_id', 'seed', 'version', 'continuation', 'spec',
                           'tool_id', 'tool_version', 'context_id', 'call_site_id', 'source_kind',
                           'input_replayable', 'output_replayable', 'tool_error', 'caller_frames') if k in c}
        | {'inputs_summary': describe(c.get('inputs')), 'output_summary': describe(c.get('output'))}
        for c in cases]}


def latest_archive(archive, version):
    """A prompt projection only; controller calibration/replay retain the archive."""
    executions = list({e['group']: e for e in archive['executions'] if e['version'] == version}.values())
    ids = {i for e in executions for i in e['case_ids']}
    return {'executions': executions, 'cases': [c for c in archive['cases'] if c['id'] in ids]}


def public_execution_view(workspace, execution, *, max_bytes):
    """Bounded latest API evidence, read only from the published public tree."""
    relative = execution.get('public_evidence_dir')
    if not relative:
        return None
    workspace = Path(workspace).resolve()
    root = (workspace / 'evidence').resolve()
    directory = (workspace / relative).resolve()
    if not directory.is_relative_to(root):
        raise ValueError('execution evidence must remain in the published public tree')
    def compact(value, depth=0):
        if isinstance(value, str):
            return value[:240]
        if not isinstance(value, (dict, list)):
            return value
        if depth >= 4:
            return {'kind': type(value).__name__, 'length': len(value)}
        if isinstance(value, list):
            if len(value) <= 6:
                return [compact(v, depth + 1) for v in value]
            return {'kind': 'list', 'length': len(value), 'first_items': [compact(v, depth + 1) for v in value[:3]]}
        return {k: compact(v, depth + 1) for k, v in list(value.items())[:8]}
    result = {'execution_id': execution['id'], 'seed': execution['seed'],
              'execution_success': execution.get('execution_success'),
              'task_success': execution['success'], 'public_paths': {}}
    trace = directory / 'trace.json'
    if trace.is_file() and trace.resolve().is_relative_to(root):
        result['public_paths']['trace'] = str(trace.relative_to(workspace))
        if trace.stat().st_size <= max_bytes:
            try:
                rows = json.loads(trace.read_text())
                if isinstance(rows, list):
                    result['last_api_calls'] = [{k: compact(row[k]) for k in
                        ('step', 'timestamp', 'function', 'args', 'duration_ms', 'result', 'error') if k in row}
                        for row in rows[-3:] if isinstance(row, dict)]
            except (OSError, ValueError):
                result['trace_read_error'] = 'invalid public trace; inspect the published file'
    for name in ('stdout.txt', 'stderr.txt', 'summary.txt'):
        path = directory / name
        if path.is_file() and path.resolve().is_relative_to(root):
            result['public_paths'][name] = str(path.relative_to(workspace))
            # Native summaries include the entire submitted program and can
            # exceed the trace budget. Keep their bounded error tail instead
            # of silently omitting the runtime failure from model feedback.
            count = min(1600, max_bytes)
            with path.open('rb') as stream:
                stream.seek(max(0, path.stat().st_size - count))
                result[name + '_tail'] = stream.read(count).decode(errors='replace')
    # The trial trace summarizes some tuple/Open3D returns by type only. Their
    # actual public arrays are in the sibling API recorder, not the replay codec.
    api = directory.parent / 'agent_evidence'
    index = api / 'evidence-index.jsonl'
    if index.is_file() and api.resolve().is_relative_to(root) and index.resolve().is_relative_to(root):
        # The shared publisher has already sealed the native trial tree.
        # Derived Ours records belong in their own controller-owned namespace;
        # reading a public view must never reopen or mutate native evidence.
        import hashlib
        pose_directory = root / 'ours_pose_records' / hashlib.sha256(execution['id'].encode()).hexdigest()
        pose_directory.mkdir(parents=True, exist_ok=True)
        poses = publish_pose_records(pose_directory, api)
        from robolab.benchmark.readonly_evidence import register_public_files
        register_public_files(workspace, [poses])
        result['public_paths']['poses'] = str(poses.relative_to(workspace))
        result['pose_format'] = Pose.FORMAT
        result['pose_reading'] = 'Read poses.json named fields; quaternion_xyzw and yaw_radians are canonical. Raw API tuples are provenance, not the analysis interface.'
        result['public_paths']['api_evidence_index'] = str(index.relative_to(workspace))
        result['public_api_artifacts'] = {
            'root': str(api.relative_to(workspace)),
            'format': 'Index records locate operation manifests; manifest array.path is relative to this root.',
            'reading': 'Read the relevant manifest and load its selected .npy arrays with numpy.load(..., allow_pickle=False). '
                       'Trace result_type/python_type is only a summary; replay_codec.decode cannot recover a value from it.',
            'scope': 'Recorded public API returns, not privileged asset data. Missing fields remain unknown.'}
    return result


def report_view(report, *, max_rows=None, full_report=None):
    """Keep diagnostics/errors, omit base64 output payloads from default prompts."""
    def compact_row(row):
        result = {k: v for k, v in row.items() if k not in (
            'inputs', 'baseline_output', 'candidate_output', 'baseline_replay', 'execution')}
        for name in ('candidate', 'baseline'):
            if isinstance(result.get(name), dict):
                assessment = dict(result[name])
                reason = assessment.get('reason')
                if assessment.get('status') != 'fail' and isinstance(reason, str) and len(reason) > 240:
                    assessment.update(reason=reason[:240], reason_truncated=True)
                result[name] = assessment
        for name in ('execution', 'baseline_replay'):
            if isinstance(row.get(name), dict):
                # Status, timeout duration and exception details are essential
                # repair evidence. Only the potentially large output is omitted.
                result[name] = {k: v for k, v in row[name].items() if k != 'output'}
        return result
    rows = representative_rows(report['rows'], max_rows)
    counts = {side: {status: sum(r.get(side, {}).get('status') == status for r in report['rows'])
                    for status in ('pass', 'fail', 'unknown')} for side in ('baseline', 'candidate')}
    return {k: v for k, v in report.items() if k not in ('rows', 'identity')} | {
        'critic_sha256': report['identity']['critic'],
        'row_count': len(report['rows']), 'row_view_truncated': len(rows) < len(report['rows']),
        'full_report': full_report, 'assessment_status_counts': counts,
        'assessment_status_regressions': sum(r.get('baseline', {}).get('status') == 'pass'
            and r.get('candidate', {}).get('status') == 'fail' for r in report['rows']),
        'rows': [compact_row(row) for row in rows]}


def scoped_archive(archive, tool, *, version=None, latest=False, limit=None):
    """Project a multi-tool execution without deleting uncalled/unknown scenes."""
    cases = {c['id']: c for c in archive['cases']}
    executions = []
    for execution in archive['executions']:
        if version is not None and execution['version'] != version:
            continue
        if execution.get('tool_contexts', {}).get(tool['tool_id']) != tool['contexts']:
            continue
        ids = [i for i in execution['case_ids'] if i in cases and cases[i]['tool_id'] == tool['tool_id']
               and cases[i]['context_id'] in tool['contexts'].values()]
        total = execution.get('capture', {}).get('tools', {}).get(tool['tool_id'], {}).get('total', len(ids))
        executions.append(execution | {'case_ids': ids, 'target_total': total})
    if latest:
        executions = list({e['group']: e for e in executions}.values())
    ids = [i for e in executions for i in e['case_ids']]
    if limit is not None:
        # Complete executions first. Partial calls are diagnostic-only and the
        # retained executions still expose their original full denominators.
        complete, partial, remaining = [], [], limit
        grouped = {}
        for execution in executions:
            grouped.setdefault(execution['group'], []).append(execution)
        for group in grouped.values():
            group.sort(key=lambda e: (len(e['case_ids']), e['id']))
        # Cover distinct task/seed groups before repeats from any one seed.
        # Repeated probes must not consume all calibration/training slots.
        ordered = []
        for depth in range(max((len(g) for g in grouped.values()), default=0)):
            ordered.extend(sorted((g[depth] for g in grouped.values() if depth < len(g)),
                                  key=lambda e: (len(e['case_ids']), e['group'], e['id'])))
        for execution in ordered:
            calls = execution['case_ids']
            if len(calls) <= remaining:
                complete.extend(calls); remaining -= len(calls)
            else:
                partial.extend(calls)
        ids = complete + partial[:remaining]
    selected = set(ids)
    diagnostics = [c for e in executions for c in e['case_ids'] if c in selected and not set(e['case_ids']) <= selected]
    return {'cases': [cases[i] for i in ids], 'executions': executions,
            'partial_diagnostic_case_ids': diagnostics}
def split_archive(cases, executions, development_seeds):
    """Partition raw evidence once; only training records reach developers."""
    train_seeds = set(development_seeds[::2])
    def side(training):
        rows = [e for e in executions if (e['seed'] in train_seeds) == training]
        ids = {i for e in rows for i in e['case_ids']}
        return {'executions': rows, 'cases': [c for c in cases if c['id'] in ids]}
    return side(True), side(False)


def developer_seeds(development_seeds, *, inner_mode='critic'):
    """Privileged development uses the whole cohort; legacy critics keep their split."""
    return list(development_seeds if inner_mode == 'privileged' else development_seeds[::2])


def developer_archive(cases, executions, development_seeds, *, inner_mode='critic'):
    allowed = set(developer_seeds(development_seeds, inner_mode=inner_mode))
    rows = [e for e in executions if e['seed'] in allowed]
    ids = {i for e in rows for i in e['case_ids']}
    return {'executions': rows, 'cases': [c for c in cases if c['id'] in ids]}


def all_development_succeeded(trials, development_seeds):
    """Require one completed, executable, successful trial for every development seed."""
    return (len(trials) == len(development_seeds)
            and {t['instance_id'] for t in trials} == set(development_seeds)
            and all(t.get('status') == 'complete' and t.get('execution_success')
                    and t.get('task_completed') for t in trials))


def recorded_development_success(root, versions, development_seeds):
    """Find an actual successful evolution cohort; initial/scene runs do not count."""
    path = Path(root) / 'stage_index.json'
    if not path.exists():
        return None
    stages = json.loads(path.read_text())['stages']
    for stage, entry in reversed(list(stages.items())):
        if (not stage.startswith('outer_') or entry.get('kind') == 'development_reuse'
                or entry.get('phase') != 'ours_development' or entry.get('status') != 'complete'
                or set(entry['seeds']) != set(development_seeds)
                or not set(entry['candidates']) & set(versions)):
            continue
        for row in json.loads(Path(entry['summary']).read_text())['candidates']:
            if row['candidate'] in versions and row['complete'] and all_development_succeeded(row['trials'], development_seeds):
                return {'version': row['candidate'], 'source_stage': stage}
    return None


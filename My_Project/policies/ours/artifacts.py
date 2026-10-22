"""Immutable multi-tool bundles using the existing benchmark snapshot facility."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
from itertools import zip_longest
from robolab.benchmark.aspire_execution import digest, freeze, write_json
from robolab.benchmark.readonly_evidence import task_host_path, register_public_files
from .registry import validate_registry, verify_lineage, dependencies, context_ids, fingerprint

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(Path(path).read_text())


def safe_file(directory, name):
    root = Path(directory)
    path = root / name
    if root.is_symlink() or any(p.is_symlink() for p in [path, *path.parents] if p != root.parent):
        raise ValueError('package files cannot be symbolic links')
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('expected regular package file: ' + name)
    return path


def _reads_metadata(tree):
    names = {'__doc__','globals','locals','vars','eval','exec','getattr','setattr','delattr','hasattr',
             '__import__','__builtins__'}
    return any((isinstance(n, ast.Name) and n.id in names)
               or (isinstance(n, ast.Attribute) and n.attr.startswith('__'))
               or (isinstance(n, ast.Constant) and n.value == '__doc__') for n in ast.walk(tree))


def canonical_function_order(tree):
    """Order adjacent, effect-free declarations; never reorder module effects."""
    if _reads_metadata(tree):
        return tree
    names = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    def safe(node):
        if not isinstance(node, ast.FunctionDef) or names.count(node.name) != 1:
            return False
        args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs,
                *[a for a in (node.args.vararg, node.args.kwarg) if a is not None]]
        return (not node.decorator_list and node.returns is None
                and all(a.annotation is None for a in args)
                and not node.args.defaults and all(v is None for v in node.args.kw_defaults)
                and not getattr(node, 'type_params', []))
    result, block = [], []
    for node in tree.body:
        if safe(node):
            block.append(node)
        else:
            result.extend(sorted(block, key=lambda n:n.name)); block = []
            result.append(node)
    result.extend(sorted(block, key=lambda n:n.name))
    tree.body = result
    return tree


def semantic_tree(path):
    """Numerical identity ignores unobserved docs and effect-free helper order."""
    tree = ast.parse(Path(path).read_text())
    if _reads_metadata(tree):
        return tree
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value,str):
                del body[0]
    return canonical_function_order(tree)


def semantic_digest(path):
    return hashlib.sha256(ast.dump(semantic_tree(path), include_attributes=False).encode()).hexdigest()


def verify_bundle(bundle):
    for name, expected in bundle['hashes'].items():
        if digest(Path(bundle['files'][name])) != expected:
            raise ValueError('frozen bundle changed: ' + name)
    return bundle


def behavior_signature(bundle):
    return fingerprint({k: v for k, v in bundle['hashes'].items() if k != 'code.py'})


def editable_files(registry):
    return ['policy.py', 'registry.json'] + [f'{folder}/{t}.{ext}'
        for t in registry['tools'] for folder, ext in [('tools', 'py'), ('contracts', 'json')]]


def stage_bundle(bundle, destination):
    verify_bundle(bundle)
    destination = Path(destination)
    for name in editable_files(bundle['registry']):
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(bundle['files'][name], target)
        target.chmod(0o644)


def verify_single_tool_diff(source, scaffold, tool_id, *, allow_change=True):
    return verify_tool_diff(source, scaffold, [tool_id], allow_change=allow_change)


def verify_tool_diff(source, scaffold, tool_ids, *, allow_change=True):
    """Freeze executable interfaces, without imposing a one-module target."""
    registry = validate_registry(source)
    if registry != scaffold['registry']:
        raise ValueError('tool submission changed frozen registry')
    if not tool_ids or not set(tool_ids) <= set(registry['tools']):
        raise ValueError('candidate scope contains an unregistered tool')
    targets = {f'tools/{tid}.py' for tid in tool_ids}
    for name in editable_files(registry):
        if name not in targets or not allow_change:
            if digest(safe_file(source, name)) != scaffold['hashes'][name]:
                raise ValueError('tool submission changed frozen file: ' + name)


def verify_handoff_source(source, parent, tool_id, repair_draft=None, *, tool_ids=None):
    """A decision may retain the controller-seeded rejected draft, never deploy it."""
    target = f'tools/{tool_id}.py'
    actual = digest(safe_file(source, target))
    expected = parent['hashes'][target]
    comparison = 'original_search_parent'
    if repair_draft:
        if repair_draft['parent_hashes'] != parent['hashes']:
            raise ValueError('rejected draft search parent changed')
        descriptor = repair_draft['files'].get(target)
        if descriptor:
            if digest(Path(descriptor['path'])) != descriptor['sha256']:
                raise ValueError('rejected draft artifact changed')
            if actual == descriptor['sha256']:
                expected = actual
                comparison = 'unchanged_rejected_draft'
    hashes = parent['hashes'] | {target: expected}
    if tool_ids and repair_draft:
        for tid in tool_ids:
            name = f'tools/{tid}.py'
            descriptor = repair_draft['files'].get(name)
            if descriptor:
                if digest(Path(descriptor['path'])) != descriptor['sha256']:
                    raise ValueError('rejected draft artifact changed')
                if digest(safe_file(source, name)) == descriptor['sha256']:
                    hashes[name] = descriptor['sha256']
    frozen = parent | {'hashes': hashes}
    verify_tool_diff(source, frozen, tool_ids or [tool_id], allow_change=False)
    return {'comparison':comparison, 'target_sha256':actual,
            'scope':'Decision only; rejected draft is not sealed, evaluated or promoted.'}


def seal_bundle(source, destination, settings, *, parent=None, target_tool=None, scaffold_id=None, target_tools=None):
    source, destination = Path(source), Path(destination)
    workspace = next((p for p in source.parents if (p / 'inputs').is_dir() and (p / 'outputs').is_dir()), None)
    manifest = destination / 'bundle.json'
    if manifest.exists():
        bundle = verify_bundle(read_json(manifest))
        if workspace:
            register_public_files(workspace, [destination / 'workspace'])
        return bundle
    if not workspace or source.is_symlink() or not source.resolve().is_relative_to((workspace / 'outputs').resolve()):
        raise ValueError('submitted package must stay inside Actor outputs')
    registry = validate_registry(source)
    names = editable_files(registry)
    for name in names:
        safe_file(source, name)
    policy = (source / 'policy.py').read_text()
    code_text = ('import runtime as _ours_runtime\n'
                 f'_ours_runtime.configure(max_bytes={settings["max_trace_bytes"]}, max_calls={settings["max_captured_calls"]}, privileged_boundaries={settings.get("inner_mode") == "privileged"})\n'
                 'try:\n' + f'    exec(compile({policy!r}, "policy.py", "exec"), globals())\n'
                 'finally:\n    _ours_runtime.finish()\n')
    allowed = set(names) | {'proposal.json', 'plan.json', 'decision.json', 'extraction.json', 'integration.json', 'runtime.py', 'pose_api.py', 'code.py'}
    for path in source.rglob('*'):
        if path.is_symlink():
            raise ValueError('package cannot contain symlinks')
        if '__pycache__' in path.relative_to(source).parts and path.suffix == '.pyc':
            continue  # shared freeze excludes bytecode caches; they are not dependencies
        if path.is_file() and path.relative_to(source).as_posix() not in allowed:
            raise ValueError('undeclared package file: ' + str(path.relative_to(source)))
    for name, expected in [('runtime.py', (ROOT / 'runtime.py').read_text()),
                           ('pose_api.py', (ROOT / 'pose_api.py').read_text()), ('code.py', code_text)]:
        if (source / name).exists() and safe_file(source, name).read_text() != expected:
            raise ValueError('controller-owned generated file changed: ' + name)
    if parent:
        verify_lineage(parent['registry'], registry)
    if target_tool:
        verify_tool_diff(source, parent, target_tools or [target_tool])
    shutil.copyfile(ROOT / 'runtime.py', source / 'runtime.py')
    shutil.copyfile(ROOT / 'pose_api.py', source / 'pose_api.py')
    (source / 'code.py').write_text(code_text)
    if settings.get('inner_mode') == 'privileged':
        # The developer's inputs may contain teacher facts. Never freeze that
        # workspace into a deployed candidate, including its old submissions.
        execution = destination / 'execution_source'
        package = execution / 'outputs/package'
        package.mkdir(parents=True, exist_ok=True)
        for folder in ('inputs', 'evidence'):
            (execution / folder).mkdir(exist_ok=True)
        for name in [*names, 'runtime.py', 'pose_api.py', 'code.py']:
            target = package / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, target)
        code = freeze(package / 'code.py', destination / 'code.py')
    else:
        code = freeze(source / 'code.py', destination / 'code.py')
    imports = Path(read_json(code.with_name('code.py.context.json'))['import_directory'])
    files = {name: str(safe_file(imports, name)) for name in [*names, 'runtime.py', 'pose_api.py']}
    files['code.py'] = str(code)
    from .routing import PROTOCOL_VERSION
    bundle = {'protocol_version': PROTOCOL_VERSION, 'version': destination.name, 'code': str(code), 'files': files,
              'hashes': {name: digest(Path(path)) for name, path in files.items()}, 'registry': registry,
              'contracts': {t: read_json(imports / f'contracts/{t}.json') for t in registry['tools']},
              'dependencies': dependencies(), 'parent': scaffold_id if target_tool else (parent['version'] if parent else None),
              'search_parent': parent['version'] if parent else None,
              'scaffold_id': scaffold_id, 'target_tool': target_tool}
    if target_tools:
        bundle['target_tools'] = list(target_tools)
    if parent and parent.get('extraction_references'):
        bundle['extraction_references'] = parent['extraction_references']
    write_json(manifest, bundle)
    register_public_files(workspace, [destination / 'workspace'])
    return bundle


def collect_cases(summary, bundle, workspace, task_id, settings, *, source_kind='real_execution', execution_tmp=None):
    cases, executions = [], []
    for trial in summary['candidates'][0]['trials']:
        group = f'{task_id}/seed_{trial["instance_id"]}'
        execution_id = fingerprint([group, bundle['version'], trial.get('artifact_dir')])
        directory = (task_host_path(workspace, Path(trial['program_workspace'])) / 'outputs/ours_trace'
                     if trial.get('program_workspace') else None)
        if execution_tmp is not None and trial.get('program_workspace'):
            root = Path(execution_tmp).resolve()
            visible = Path(trial['program_workspace'])
            directory = (root / visible.relative_to('/tmp') / 'outputs/ours_trace').resolve()
            if not directory.is_relative_to(root):
                raise ValueError('tool trace escaped private simulator scratch')
        capture = {}
        if directory and (directory / 'summary.json').is_file():
            try:
                capture = read_json(directory / 'summary.json')
            except (ValueError, OSError):
                pass
        calls = []
        if directory:
            for path in sorted(directory.glob('calls/*/*.json')):
                try:
                    if path.is_symlink() or path.stat().st_size > settings['max_trace_bytes']:
                        continue
                    record = read_json(path)
                    tid = record['tool_id']
                    site = record['call_site_id']
                    contexts = context_ids(bundle, task_id, tid)
                    if site not in contexts:
                        continue
                    case_id = fingerprint([execution_id, record['call_id']])
                    case = record | {'id': case_id, 'group': group, 'execution_id': execution_id,
                        'task_id': task_id, 'seed': trial['instance_id'], 'version': bundle['version'],
                        'tool_version': bundle['hashes'][f'tools/{tid}.py'], 'context_id': contexts[site],
                        'spec': bundle['contracts'][tid], 'baseline_success': bool(trial['task_completed']),
                        'source_kind': source_kind}
                    cases.append(case); calls.append(case_id)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        expected = capture.get('total_calls')
        complete = bool(capture.get('complete') and not capture.get('recording_errors') and expected == len(calls))
        executions.append({'id': execution_id, 'group': group, 'task_id': task_id, 'seed': trial['instance_id'],
            'version': bundle['version'], 'success': bool(trial['task_completed']), 'case_ids': calls,
            'source_kind': source_kind, 'status': trial['status'], 'reward': trial.get('reward'),
            'execution_seconds': trial.get('execution_wall_seconds'),
            'execution_success': trial.get('execution_success'), 'capture_complete': complete,
            'capture': capture, 'tool_contexts': {t: context_ids(bundle, task_id, t) for t in bundle['registry']['tools']}})
    return cases, executions


def baseline_cases(cases, version, limit, tool_id=None):
    groups = {}
    for case in cases:
        if case['version'] != version or (tool_id and case['tool_id'] != tool_id):
            continue
        group = groups.get(case['group'])
        if group is None or group[0]['execution_id'] != case['execution_id']:
            groups[case['group']] = [case]
        else:
            group.append(case)
    return [c for row in zip_longest(*(groups[k] for k in sorted(groups))) for c in row if c is not None][:limit]

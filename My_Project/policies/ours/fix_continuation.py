"""Explicit warm-start adapter; normal outer/inner/validation/promotion remain active."""
from pathlib import Path
import ast
import hashlib
import shutil

from .artifacts import read_json, seal_bundle, write_json
from .campaign import OursCampaign
from .registry import fingerprint
from robolab.benchmark.unified import ROOT

MODE = 'fix_continuation24_privileged'
# Finalized ASPIRE Fix programs use the same bounded numerical runtime as
# generated Ours tools.  ``scipy`` is needed by the selected manipulation
# fixes for quaternion/rotation construction (and is available in the
# deployment environment); keeping an explicit allow-list still prevents
# arbitrary simulator/host imports from entering the continuation.
ALLOWED_IMPORTS = {'numpy', 'math', 'time', 'traceback', 'PIL', 'collections', 'heapq', 'scipy', 'json', 're'}


def completed_fix_selection(source, catalog, requested=None):
    """Select the same completed Fix cohort for two independent experiments."""
    source = Path(source).resolve(strict=True)
    source_ids = {t['task_id'] for t in read_json(source/'resolved.json')['selected_tasks']}
    states = read_json(source/'aspire/state.json')['tasks']
    available = {t['task_id']: t for t in catalog}
    requested = (list(requested) if requested is not None else
                 [t['task_id'] for t in catalog if t.get('source_task_id', t['task_id']) in source_ids])
    if not requested or len(set(requested)) != len(requested) or set(requested) - available.keys():
        raise ValueError('unknown, duplicate or empty Fix continuation task selection')
    eligible, skipped = [], []
    for tid in requested:
        source_tid = available[tid].get('source_task_id', tid)
        if source_tid not in source_ids:
            raise ValueError('task is absent from source Fix: ' + tid)
        status = states.get(source_tid, {}).get('fix', 'not_started')
        if status == 'running':
            raise ValueError('source Fix is still running; finish the Fix phase first: ' + tid)
        if status != 'complete':
            skipped.append({'task_id': tid, 'source_task_id': source_tid, 'fix_status': status,
                            'reason': 'No completed frozen Fix; evolution was not executed.'})
            continue
        for name in ('fix_code.py', 'findings.md'):
            path = source/'aspire/tasks'/source_tid/'development'/name
            if not path.is_file() or path.is_symlink():
                raise ValueError('completed Fix is missing a regular frozen artifact: ' + str(path))
        eligible.append(tid)
    if not eligible:
        raise ValueError('No completed Fix tasks are available for evolution')
    return {'source_run': str(source), 'requested_task_ids': requested,
            'eligible_task_ids': eligible, 'skipped_tasks': skipped,
            'scope': 'Independent evolution runs reuse completed frozen Fix artifacts; skipped Fix failures are not evaluated outcomes.'}


def checked_copy(source, destination):
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_file(): raise ValueError('expected regular import file')
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
        raise ValueError('imported Fix snapshot changed: ' + str(destination))
    if not destination.exists(): shutil.copyfile(source, destination)
    destination.chmod(0o444)
    return digest


def _without_docstrings(source):
    """Compare executable task syntax without importing simulator modules."""
    class Strip(ast.NodeTransformer):
        def visit_Module(self, node):
            self.generic_visit(node)
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body.pop(0)
            return node
        visit_ClassDef = visit_Module
        visit_FunctionDef = visit_Module
        visit_AsyncFunctionDef = visit_Module
    return ast.dump(Strip().visit(ast.parse(source)), include_attributes=False)


def _task_source_revisions(source, config, old):
    """Accept explicitly recorded documentation-only revisions; seeds stay exact.

    Historical code and findings remain historical. Shared runtime/predicate
    revisions are recorded by the new run's source manifest and require fresh
    baseline and candidate execution, never reuse of historical scores.
    """
    declared = config.get('backend_trial', {}).get('task_source_revisions', {})
    old_tasks = {t['task_id']: t for t in old['selected_tasks']}
    selected = {t['task_id'] for t in config['selected_tasks']}
    if not isinstance(declared, dict) or declared.keys() - selected:
        raise ValueError('task revisions must name selected tasks only')
    revisions = {}
    for task in config['selected_tasks']:
        tid = task['task_id']
        source_tid = task.get('source_task_id', tid)
        if source_tid not in old_tasks:
            raise ValueError('task is absent from source Fix: ' + tid)
        previous = old_tasks[source_tid]
        if any(task[k] != previous[k] for k in ('task_file', 'seed_file', 'scene_usd')):
            raise ValueError('task/seed/scene identity changed from source Fix: ' + tid)
        expected = old['task_assets'][source_tid]
        if hashlib.sha256((ROOT/task['seed_file']).read_bytes()).hexdigest() != expected['seed_file']:
            raise ValueError('task/seed changed from source Fix: ' + tid)
        current = (ROOT/task['task_file']).read_bytes()
        current_hash = hashlib.sha256(current).hexdigest()
        if current_hash == expected['task_file']:
            if tid in declared:
                raise ValueError('unnecessary task revision declaration: ' + tid)
            continue
        revision = declared.get(tid)
        required = {'source_file', 'source_sha256', 'current_sha256', 'reason'}
        if (not isinstance(revision, dict) or set(revision) != required
                or not all(isinstance(v, str) and v for v in revision.values())
                or revision['source_sha256'] != expected['task_file']
                or revision['current_sha256'] != current_hash):
            raise ValueError('task/seed changed from source Fix: ' + tid)
        original = Path(revision['source_file'])
        if original.is_symlink() or not original.is_file():
            raise ValueError('task revision requires a regular historical source: ' + tid)
        original_bytes = original.read_bytes()
        if hashlib.sha256(original_bytes).hexdigest() != expected['task_file']:
            raise ValueError('historical task source checksum mismatch: ' + tid)
        if _without_docstrings(original_bytes) != _without_docstrings(current):
            raise ValueError('task revision changes executable syntax: ' + tid)
        revisions[tid] = revision | {'source_file': str(original.resolve()),
            'seed_sha256': expected['seed_file'], 'comparison': 'executable AST identical after removing docstrings'}
    return revisions


def prepare_fix(source, output, config):
    """Copy finalized Fix code/findings and the matching final Fix skill snapshot."""
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    path = output/'import_manifest.json'
    selected = [t['task_id'] for t in config['selected_tasks']]
    old = read_json(source/'resolved.json')
    if path.exists():
        value = read_json(path)
        if (value['source_run'] != str(source) or value['task_ids'] != selected
                or value['development_seeds'] != config['seeds']['development']):
            raise ValueError('Fix import identity changed; use another experiment directory')
        revisions = _task_source_revisions(source, config, old)
        if value.get('task_source_revisions', {}) != revisions:
            raise ValueError('Fix task revision identity changed; use another experiment directory')
        for name, expected in value['files'].items():
            if hashlib.sha256((output/name).read_bytes()).hexdigest() != expected:
                raise ValueError('Fix import bytes changed: ' + name)
        return value
    state = read_json(source/'aspire/state.json')['tasks']
    revisions = _task_source_revisions(source, config, old)
    records = [read_json(p) for p in (source/'aspire/promotions').rglob('record.json')]
    last = max((r for r in records if r.get('stage', 'fix') == 'fix'), key=lambda r:r['completed_at'])
    files, entries = {}, {}
    def copy(origin, target):
        files[str(target.relative_to(output))] = checked_copy(origin, target)
    copy(source/'resolved.json', output/'imported/source_resolved.json')
    for tid, revision in revisions.items():
        copy(revision['source_file'], output/'imported/task_source_revisions'/f'{tid}.py')
    for name, expected in last['skill_sha256_after'].items():
        origin = source/'aspire'/name
        if hashlib.sha256(origin.read_bytes()).hexdigest() != expected:
            raise ValueError('source skill library no longer matches final Fix promotion')
        copy(origin, output/'imported/skills'/Path(name).relative_to('skill-library/working'))
    for task in config['selected_tasks']:
        tid = task['task_id']
        source_tid = task.get('source_task_id', tid)
        if state.get(source_tid, {}).get('fix') != 'complete':
            raise ValueError('unfinished source Fix: '+tid)
        origin = source/'aspire/tasks'/source_tid/'development'
        destination = output/'imported/tasks'/tid
        copy(origin/'fix_code.py', destination/'fix_code.py')
        copy(origin/'findings.md', destination/'findings.md')
        tree = ast.parse((destination/'fix_code.py').read_text())
        # Fix files often carry the public evidence and API paths in their
        # module/function docstrings.  Those are documentation, not runtime
        # dependencies; only executable string constants are subject to the
        # external-file dependency guard below.
        docstrings = set()
        for parent in ast.walk(tree):
            if isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                   ast.AsyncFunctionDef)) and parent.body:
                first = parent.body[0]
                if (isinstance(first, ast.Expr)
                        and isinstance(first.value, ast.Constant)
                        and isinstance(first.value.value, str)):
                    docstrings.add(first.value)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = [node.module or ''] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                if any(m.split('.')[0] not in ALLOWED_IMPORTS for m in modules):
                    raise ValueError('undeclared Fix runtime dependency: '+tid)
            if (isinstance(node, ast.Constant) and node not in docstrings
                    and isinstance(node.value, str) and any(
                    p in node.value for p in ('/home/', '/tmp/', 'inputs/', 'outputs/'))):
                raise ValueError('Fix needs an explicit file dependency adapter: '+tid)
        entries[tid] = {'code':str((destination/'fix_code.py').relative_to(output)),
                        'findings':str((destination/'findings.md').relative_to(output))}
    value = {'mode':MODE,'source_run':str(source),'task_ids':selected,'files':files,'tasks':entries,
             'task_source_revisions': revisions,
             'development_seeds':list(config['seeds']['development']),
             'fix_library_promotion':last['promotion_id'],'calibration_independent':False,
             'scope':'Warm start from finalized Fix/development knowledge. No Evo or held-out material imported. Fresh baseline executes on current seeds.'}
    write_json(path, value)
    return value


class FixContinuationCampaign(OursCampaign):
    def __init__(self, config, root, *, imports, experiment_root, **kwargs):
        self.imports, self.experiment_root = imports, Path(experiment_root)
        self.fix_bundles = {}
        super().__init__(config, root, **kwargs)
        with self.guard:
            placeholder = self.skills/'README.md'
            if placeholder.exists() and placeholder.read_text() == 'Validated Ours tool packages, with context and provenance.\n':
                placeholder.unlink()
            for source in (self.experiment_root/'imported/skills').rglob('*'):
                if source.is_file(): checked_copy(source, self.skills/source.relative_to(self.experiment_root/'imported/skills'))

    def protocol(self):
        return super().protocol() | {'experiment_mode':MODE,'fix_import_identity':fingerprint(self.imports),
                                    'calibration_independent':False}

    def workspace(self, task, role):
        workspace = super().workspace(task, role)
        if role == 'actor':
            entry = self.imports['tasks'][task['task_id']]
            self.publish(workspace, 'inherited_fix_findings.md', (self.experiment_root/entry['findings']).read_text(), text=True)
            self.publish(workspace, 'fix_continuation.json', {'mode':MODE,'findings':'inputs/inherited_fix_findings.md',
                'scope':'Existing Fix is the unchanged initial policy; use fresh executions. Choose meaningful public-input computations that determine perception, grasp pose, docking/navigation or manipulation targets/trajectories. No hand-selected extraction target or manual-code reference is supplied.'})
            marker = workspace/'inputs/workspace-manifest.json'
            if marker.exists():
                value = read_json(marker) | {'experiment_mode':MODE,'calibration_independent':False}
                self.publish(workspace, 'workspace-manifest.json', value)
        return workspace

    def _submit(self, ctx, stage, budget, kind, **kwargs):
        if kind != 'initial': return super()._submit(ctx, stage, budget, kind, **kwargs)
        entry = self.imports['tasks'][ctx['task']['task_id']]
        source = ctx['workspace']/'outputs'/stage
        source.mkdir(parents=True, exist_ok=True)
        checked_copy(self.experiment_root/entry['code'], source/'policy.py')
        write_json(source/'registry.json', {'tools':{}})
        for folder in ('tools','contracts'): (source/folder).mkdir(exist_ok=True)
        bundle = seal_bundle(source, ctx['root']/'bundles'/stage, self.settings)
        result = {'stage':stage,'status':'imported_fix','bundle':bundle,'model_calls':0,
                  'source_sha256':self.imports['files'][entry['code']]}
        write_json(ctx['root']/'submissions'/(stage+'.json'), result)
        self.fix_bundles[ctx['task']['task_id']] = bundle
        self.publish(ctx['workspace'], 'inherited_fix_code.py', (source/'policy.py').read_text(), text=True)
        return result

    def _model(self, ctx, stage, template, facts, budget, kind, tool_id=None):
        if template in ('outer.md','policy_prepare.md'):
            facts = facts | {'fix_continuation':'inputs/fix_continuation.json',
                             'inherited_fix_findings':'inputs/inherited_fix_findings.md'}
        return super()._model(ctx, stage, template, facts, budget, kind, tool_id)

    def _evaluate(self, task_root, executor, codes, name, phase, **kwargs):
        # Final evaluation belongs to the shared Benchmark protocol. Do not
        # append a second held-out control after validation selected a winner.
        return super()._evaluate(task_root, executor, codes, name, phase, **kwargs)

    def task(self, task, executor):
        root = self.root/'tasks'/task['task_id']
        try:
            super().task(task, executor)
        except Exception as error:
            if not self.cancelled.is_set() and not isinstance(error, InterruptedError):
                # A terminal failed attempt must also leave a library update.
                # Record protocol status only; no unverified behavior or raw
                # teacher-bearing exception text becomes a reusable skill.
                self._write_learning_record(task, {
                    'task_id':task['task_id'],'task_status':'failed','protocol':'privileged',
                    'training_only':True,'validated_package_promotion_handled':False,
                    'exception_type':type(error).__name__,
                    'failure_kind':'preparation' if str(error).startswith('bounded policy/tool preparation failed')
                                   else 'framework_or_actor_failure',
                    'scope':'Unvalidated failed attempt; protocol metadata only. No behavior promoted or privileged/evaluation facts retained.'})
            raise
        report = read_json(root/'report.json')
        baseline, selected = self.fix_bundles[task['task_id']]['version'], report['selected']['version']
        rows = {r['candidate']:r for r in report['heldout']['candidates']}
        new = {t['instance_id']:t for t in rows[selected]['trials']}
        old = ({t['instance_id']:t for t in rows[baseline]['trials']}
               if baseline in rows else None)
        write_json(root/'fix_comparison.json', {'baseline':baseline,'selected':selected,
            'fix_success_count':rows[baseline]['success_count'] if baseline in rows else None,
            'ours_success_count':rows[selected]['success_count'],
            'complete':rows[selected]['complete'],
            'paired_heldout_available':old is not None and old.keys()==new.keys(),
            'gained_seeds':([s for s in old if not old[s]['task_completed'] and new[s]['task_completed']]
                           if old is not None and old.keys()==new.keys() else None),
            'lost_seeds':([s for s in old if old[s]['task_completed'] and not new[s]['task_completed']]
                         if old is not None and old.keys()==new.keys() else None),
            'evaluation_selection':report.get('evaluation_selection'),
            'scope':'Only the validation winner is measured on held-out seeds. Unmeasured Fix outcomes and paired effects remain unknown; never fed into skill learning.'})
        # _promote in the superclass already updates validated packages. Also
        # record development learning for every completed task, including zero
        # success; failed behavior is explicitly not promoted as a validated skill.
        rounds = report['history']
        notes = {'task_id':task['task_id'],'task_status':'complete','selected':selected,'protocol':'privileged',
            'training_only':True,'validated_package_promotion_handled':True,
            'outer_rounds':len(rounds),'tool_sessions':[
                {'tool_id':tid,
                 'selection_status':s.get('selection_status'), 'closure_status':s.get('closure_status'),
                 'boundary_status':s.get('boundary_status'),
                 'unresolved_issue_count':len(s.get('unresolved_issues',[]))}
                for r in rounds for tid,s in r['sessions'].items()],
            'scope':'Observed development lessons and unresolved boundaries. No privileged arrays/coordinates, validation or held-out labels.'}
        self._write_learning_record(task, notes)

    def _write_learning_record(self, task, notes):
        with self.guard:
            write_json(self.skills/'learning-records'/(task['task_id']+'.json'), notes)
            files = {str(p.relative_to(self.skills)):hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in self.skills.rglob('*') if p.is_file()}
            write_json(self.root/'tasks'/task['task_id']/'skill_library_update.json', {
                'task_id':task['task_id'],'status':'updated','task_status':notes['task_status'],
                'learning_record':str(self.skills/'learning-records'/(task['task_id']+'.json')),
                'library_sha256':fingerprint(files),'file_count':len(files)})

    def run(self):
        state = self.root/'state.json'
        if state.exists():
            for tid, item in read_json(state)['tasks'].items():
                if item.get('status') == 'complete':
                    for artifact in (self.root/'tasks'/tid/'skill_library_update.json',
                                     self.skills/'learning-records'/(tid+'.json'),
                                     self.root/'tasks'/tid/'fix_comparison.json'):
                        if not artifact.is_file():
                            raise ValueError('completed continuation task missing learning/control artifact: '+str(artifact))
        return super().run()

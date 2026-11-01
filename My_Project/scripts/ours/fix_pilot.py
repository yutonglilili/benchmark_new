#!/usr/bin/env python3
"""Isolated six-task Fix-continuation experiment; official entry points are unchanged."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Experimental method snapshots stay outside the official policy package. Shared
# simulation/model services and unchanged offline workers still use the repository.
PILOT_RUNTIME = None
if os.environ.get('OURS_PILOT_RUNTIME_ROOT'):
    PILOT_RUNTIME = Path(os.environ['OURS_PILOT_RUNTIME_ROOT']).resolve(strict=True)
    if not PILOT_RUNTIME.is_relative_to(Path('/data-training/lyt/outputs')) or not (PILOT_RUNTIME / 'policies/ours/campaign.py').is_file():
        raise ValueError('pilot runtime must be an Ours snapshot under outputs')
    import policies
    policies.__path__ = [str(PILOT_RUNTIME / 'policies'), *policies.__path__]

from robolab.benchmark.aspire_execution import digest, write_json, _close_resident_executors
from robolab.benchmark.aspire_workspace import publish_development_evidence
from robolab.benchmark.cuda_mps import MpsPool
from robolab.benchmark.harness_model_pool import ModelPools, make_server
from robolab.benchmark.unified import resolve, environment, physical_gpu_ids
from policies.ours.artifacts import read_json, seal_bundle
from policies.ours.campaign import OursCampaign
from policies.ours.offline import OfflineRunner
from policies.ours.privacy import register_training_files
from policies.ours.registry import fingerprint
from scripts.benchmark import benchmark_lease, check, process_start_ticks

TASKS = ['task_03', 'task_05', 'task_06', 'task_14', 'task_10', 'task_02']
MODE = 'six_task_fix_continuation_v1'


def relocate_public_media(workspace, trusted_roots):
    """Copy already-published exact media files without mounting simulator /tmp."""
    from robolab.benchmark.readonly_evidence import task_host_path
    workspace = Path(workspace)
    manifest = workspace / '.readonly-evidence.json'
    if not manifest.exists():
        return
    refs = read_json(manifest)
    redirects_path = workspace / 'inputs/media_path_redirects.json'
    redirects = read_json(redirects_path) if redirects_path.exists() else {}
    roots = [Path(p).resolve() for p in trusted_roots]
    for alias, source in list(refs.items()):
        visible, host = Path(alias), Path(source)
        if not visible.is_absolute() or visible == host or task_host_path(workspace, visible) == host:
            continue
        if (not visible.is_relative_to('/tmp') or host.is_symlink() or not host.is_file()
                or host.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.npy', '.npz', '.mp4', '.pcd', '.ply'}
                or not any(host.resolve().is_relative_to(root) for root in roots)):
            raise ValueError('untrusted pilot media alias: ' + alias)
        target = workspace / 'evidence/relocated_public_media' / digest(host) / host.name
        checked_copy(host, target)
        relative = str(target.relative_to(workspace))
        del refs[alias]
        refs[relative] = str(target.resolve())
        redirects[alias] = relative
    temporary = manifest.with_suffix('.pilot-tmp')
    write_json(temporary, refs)
    temporary.chmod(0o444)
    temporary.replace(manifest)
    if redirects_path.exists():
        redirects_path.chmod(0o644)
    write_json(redirects_path, redirects)
    redirects_path.chmod(0o444)


def checked_copy(source, destination):
    if source.is_symlink() or not source.is_file():
        raise ValueError(f'import requires a regular file: {source}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if digest(destination) != digest(source):
            raise ValueError(f'imported snapshot changed: {destination}')
    else:
        shutil.copyfile(source, destination)
        destination.chmod(0o444)


def prepare_import(source, output, config):
    """Copy only Fix material, using the existing public-evidence publisher."""
    source, output = source.resolve(strict=True), output.resolve()
    selected_ids = [task['task_id'] for task in config['selected_tasks']]
    manifest_path = output / 'import_manifest.json'
    if manifest_path.exists():
        manifest = read_json(manifest_path)
        if (manifest['source_run'] != str(source) or manifest['task_ids'] != selected_ids
                or manifest.get('development_seeds') != config['seeds']['development']):
            raise ValueError('pilot import source, tasks or development seed scope changed; prepare a new output')
        for relative, expected in manifest['files'].items():
            if digest(output / relative) != expected:
                raise ValueError('import snapshot changed: ' + relative)
        return manifest
    state = read_json(source / 'aspire/state.json')['tasks']
    old_config = read_json(source / 'resolved.json')
    records = [read_json(p) for p in (source / 'aspire/promotions').rglob('record.json')]
    fix_records = [r for r in records if r.get('stage', 'fix') == 'fix']
    last = max(fix_records, key=lambda r: r['completed_at'])
    files, tasks = {}, {}
    for key, expected in last['skill_sha256_after'].items():
        relative = Path(key).relative_to('skill-library/working')
        original = source / 'aspire' / key
        if digest(original) != expected:
            raise ValueError('library differs from final Fix promotion: ' + key)
        target = output / 'imported/skills' / relative
        checked_copy(original, target)
        files[str(target.relative_to(output))] = digest(target)
    checked_copy(source / 'resolved.json', output / 'imported/source_resolved.json')
    for task in config['selected_tasks']:
        tid = task['task_id']
        source_tid = task.get('source_task_id', tid)
        if state.get(source_tid, {}).get('fix') != 'complete':
            raise ValueError('source Fix did not complete: ' + tid)
        for key in ('task_file', 'seed_file'):
            if digest(ROOT / task[key]) != old_config['task_assets'][source_tid][key]:
                raise ValueError('task/seed artifact differs from Fix source: ' + tid)
        origin = source / 'aspire/tasks' / source_tid
        target = output / 'imported/tasks' / tid
        for name in ('fix_code.py', 'findings.md'):
            checked_copy(origin / 'development' / name, target / name)
            files[str((target / name).relative_to(output))] = digest(target / name)
        # These selected policies use only installed numpy/math/time and injected
        # public APIs. Reject undeclared local imports or host-file dependencies.
        import ast
        tree = ast.parse((target / 'fix_code.py').read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = [node.module or ''] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                if any(m.split('.')[0] not in {'numpy', 'math', 'time'} for m in modules):
                    raise ValueError('pilot needs an explicit dependency adapter: ' + tid)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if any(prefix in node.value for prefix in ('/tmp/', '/home/', 'inputs/', 'outputs/')):
                    raise ValueError('pilot Fix contains undeclared file references: ' + tid)
        summaries = [origin / 'development/initial/iter_summary.json',
                     *sorted((origin / 'development').glob('round_*/eval/iter_summary.json'))]
        evidence = []
        for summary in summaries:
            if not summary.exists():
                continue
            relative = summary.parent.relative_to(origin / 'development')
            checked_copy(summary, target / 'development' / relative / 'iter_summary.json')
            for seed in config['seeds']['development']:
                for seed_dir in summary.parent.glob(f'*/seed_{seed:02d}'):
                    destination = target / 'evidence' / relative / seed_dir.parent.name / seed_dir.name
                    publish_development_evidence(seed_dir, destination, include_media=True)
                    evidence.append({'seed': seed, 'path': str(destination.relative_to(output))})
        tasks[tid] = {'code': str((target / 'fix_code.py').relative_to(output)),
                      'findings': str((target / 'findings.md').relative_to(output)),
                      'evidence': evidence, 'original_task_tmp': str(origin / 'tmp')}
    for path in (output / 'imported').rglob('*'):
        if path.is_file():
            files[str(path.relative_to(output))] = digest(path)
    manifest = {'mode': MODE, 'source_run': str(source), 'task_ids': selected_ids,
                'development_seeds': list(config['seeds']['development']),
                'estimate_scope': 'shared_development_not_independent_calibration',
                'fix_library_promotion': last['promotion_id'], 'tasks': tasks, 'files': files,
                'calibration_independent': False,
                'scope': 'Inherited Fix/development knowledge only; no Evo or validation/heldout outputs imported'}
    write_json(manifest_path, manifest)
    return manifest


class FixPilot(OursCampaign):
    def __init__(self, config, root, *, imports, experiment_root, **kwargs):
        self.imports, self.experiment_root = imports, Path(experiment_root)
        self.fix_bundles = {}
        super().__init__(config, root, offline_type=OfflineRunner, **kwargs)
        placeholder = self.skills / 'README.md'
        if placeholder.exists() and placeholder.read_text() == 'Validated Ours tool packages, with context and provenance.\n':
            placeholder.unlink()
        for source in (self.experiment_root / 'imported/skills').rglob('*'):
            if source.is_file():
                checked_copy(source, self.skills / source.relative_to(self.experiment_root / 'imported/skills'))

    def protocol(self):
        return super().protocol() | {'experiment_mode': MODE,
                                    'import_identity': fingerprint(self.imports),
                                    'calibration_independent': False}

    def workspace(self, task, role):
        workspace = super().workspace(task, role)
        if role == 'actor':
            entry = self.imports['tasks'][task['task_id']]
            self.publish(workspace, 'inherited_fix_findings.md',
                         (self.experiment_root / entry['findings']).read_text(), text=True)
            references = []
            for item in entry['evidence']:
                source = self.experiment_root / item['path']
                target = workspace / 'evidence/inherited_fix' / source.relative_to(
                    self.experiment_root / 'imported/tasks' / task['task_id'] / 'evidence')
                if not target.exists():
                    shutil.copytree(source, target)
                    register_training_files(workspace, target, Path(entry['original_task_tmp']))
                references.append({'seed': item['seed'], 'path': str(target.relative_to(workspace))})
            relocate_public_media(workspace, [entry['original_task_tmp'], workspace / 'evidence',
                                             self.root / 'tasks' / task['task_id'] / 'tmp'])
            self.publish(workspace, 'fix_continuation.json', {
                'mode': MODE, 'findings': 'inputs/inherited_fix_findings.md', 'public_training_evidence': references,
                'media_path_redirects': 'inputs/media_path_redirects.json',
                'calibration_independent': False,
                'note': 'Inherited observations, not Ours Replay cases. No candidate task labels. Critic raw inputs remain training-only.'})
            manifest_path = workspace / 'inputs/workspace-manifest.json'
            if manifest_path.exists():
                value = read_json(manifest_path)
                value['experiment_mode'] = MODE
                value['reference_policy'] = 'Explicit Fix continuation with inherited development skills/findings; no Evo or heldout material'
                self.publish(workspace, 'workspace-manifest.json', value)
        return workspace

    def _submit(self, ctx, stage, budget, kind, **kwargs):
        if kind != 'initial':
            return super()._submit(ctx, stage, budget, kind, **kwargs)
        entry = self.imports['tasks'][ctx['task']['task_id']]
        source = ctx['workspace'] / 'outputs' / stage
        source.mkdir(parents=True, exist_ok=True)
        checked_copy(self.experiment_root / entry['code'], source / 'policy.py')
        write_json(source / 'registry.json', {'tools': {}})
        for folder in ('tools', 'contracts'):
            (source / folder).mkdir(exist_ok=True)
        bundle = seal_bundle(source, ctx['root'] / 'bundles' / stage, self.settings)
        result = {'stage': stage, 'status': 'imported_fix', 'bundle': bundle,
                  'source_sha256': self.imports['files'][entry['code']], 'model_calls': 0,
                  'note': 'Complete unchanged Fix policy; tool selection/extraction remains the normal Outer mechanism'}
        write_json(ctx['root'] / 'submissions' / (stage + '.json'), result)
        self.fix_bundles[ctx['task']['task_id']] = bundle
        self.publish(ctx['workspace'], 'inherited_fix_code.py', (source / 'policy.py').read_text(), text=True)
        return result

    def _model(self, ctx, stage, template, facts, budget, kind, tool_id=None):
        if template in {'outer.md', 'policy_prepare.md'}:
            facts = facts | {'fix_continuation': 'inputs/fix_continuation.json',
                             'inherited_fix_findings': 'inputs/inherited_fix_findings.md'}
        return super()._model(ctx, stage, template, facts, budget, kind, tool_id)

    def _plan(self, ctx, number, baseline, budget, pending):
        # Bind the imported runtime evidence to the ordinary task prompt. No
        # task-specific hints and no replacement of normal planning/validation.
        self.publish(ctx['workspace'], 'fix_continuation_note.md',
                     'This is a Fix-continuation pilot. Read inputs/fix_continuation.json and '
                     'inputs/inherited_fix_findings.md for prior development observations. '
                     'Use current execution and exact current evidence IDs for plans. '
                     'Historical traces are not captured tool Replay data.\n', text=True)
        return super()._plan(ctx, number, baseline, budget, pending)

    def _evaluate(self, task_root, executor, codes, name, phase, **kwargs):
        if name == 'heldout':
            baseline = self.fix_bundles[task_root.name]
            codes = dict(codes) | {baseline['version']: Path(baseline['code'])}
        result = super()._evaluate(task_root, executor, codes, name, phase, **kwargs)
        workspace = kwargs.get('workspace')
        if workspace is not None:
            relocate_public_media(workspace, [task_root / 'tmp', Path(workspace) / 'evidence',
                self.imports['tasks'][task_root.name]['original_task_tmp']])
        return result

    def task(self, task, executor):
        super().task(task, executor)
        task_root = self.root / 'tasks' / task['task_id']
        report = read_json(task_root / 'report.json')
        initial_id, selected_id = self.fix_bundles[task['task_id']]['version'], report['selected']['version']
        rows = {r['candidate']: r for r in report['heldout']['candidates']}
        before, after = rows[initial_id], rows[selected_id]
        old = {t['instance_id']: t for t in before['trials']}
        new = {t['instance_id']: t for t in after['trials']}
        write_json(task_root / 'pilot_comparison.json', {
            'mode': MODE, 'baseline': initial_id, 'selected': selected_id,
            'fix_success_count': before['success_count'], 'ours_success_count': after['success_count'],
            'paired_seed_ids': sorted(old), 'complete': before['complete'] and after['complete'] and old.keys() == new.keys(),
            'gained_seeds': [s for s in old if not old[s]['task_completed'] and new[s]['task_completed']],
            'lost_seeds': [s for s in old if old[s]['task_completed'] and not new[s]['task_completed']],
            'mechanism_acceptance': report['mechanism_acceptance'], 'costs': report['costs'],
            'calibration_independent': False})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--tasks', nargs='+', choices=TASKS, default=TASKS,
                        help='Pilot tasks; a failed subset may be retried in a new isolated output')
    args = parser.parse_args(argv)
    cfg = resolve(args.config, 'ours', tasks=args.tasks)
    if (cfg['ours']['outer_rounds'] != 2 or len(cfg['runtime']['gpu_groups']) != len(args.tasks)
            or cfg['runtime']['workers_per_task'] != 4 or len(cfg['model']['endpoints']) != 6):
        parser.error('pilot requires two outer rounds, one GPU group per selected task, four workers/GPU and six model endpoints')
    from robolab.benchmark.storage import output_path, prepare_storage
    root = output_path(args.output); root.mkdir(parents=True, exist_ok=True)
    if PILOT_RUNTIME is not None and PILOT_RUNTIME != root / 'runtime':
        parser.error('pilot runtime must belong to this experiment output')
    imports = prepare_import(args.source, root, cfg)
    if args.prepare_only:
        print(json.dumps({'status': 'prepared', 'tasks': args.tasks, 'output': str(root)}))
        return 0
    if (root / 'run.json').exists() and not args.resume:
        parser.error('run record already exists; explicit --resume is required')
    if Path(sys.executable).resolve() != Path(cfg['deployment']['python']).resolve():
        parser.error('use deployment.python')
    with benchmark_lease(cfg):
        check(cfg)
        write_json(root / 'resolved.json', cfg)
        started = time.time()
        if (root / 'run.json').exists():
            previous_run = read_json(root / 'run.json')
            write_json(root / 'invocations' / (str(previous_run['pid']) + '.json'), previous_run)
        record = {'architecture': 'ours', 'experiment_mode': MODE, 'status': 'running', 'pid': os.getpid(),
                  'task_ids': args.tasks,
                  'process_start_ticks': process_start_ticks(os.getpid()), 'started_at': started,
                  'gpu_groups': cfg['runtime']['gpu_groups'], 'workers_per_task': 4,
                  'source_sha256': cfg['source_sha256'] | {str(Path(__file__).relative_to(ROOT)): digest(Path(__file__))},
                  'calibration_independent': False}
        if PILOT_RUNTIME is not None:
            record['runtime_snapshot'] = str(PILOT_RUNTIME)
            record['runtime_sha256'] = {str(p.relative_to(PILOT_RUNTIME)): digest(p)
                for p in PILOT_RUNTIME.rglob('*') if p.is_file() and p.suffix in {'.py', '.md'}}
        write_json(root / 'run.json', record)
        campaign = None
        try:
            with ExitStack() as cleanup:
                previous = dict(os.environ)
                cleanup.callback(os.environ.update, previous); cleanup.callback(os.environ.clear)
                import tempfile
                cleanup.callback(setattr, tempfile, 'tempdir', tempfile.tempdir)
                os.environ.update(prepare_storage(environment(cfg, root)))
                server = make_server(ModelPools({'benchmark': [{'base_url': u, 'model': cfg['model']['name']}
                    for u in cfg['model']['endpoints']]}, cfg['model']['max_inflight_per_backend']),
                    0, root / 'model-pool-events.jsonl')
                cleanup.callback(server.server_close)
                thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
                cleanup.callback(thread.join, timeout=5); cleanup.callback(server.shutdown)
                os.environ['DSH_MODEL_POOL_URL'] = f'http://127.0.0.1:{server.server_address[1]}'
                write_json(root / 'model-pool-listener.json', {'port': server.server_address[1]})
                mps = MpsPool(physical_gpu_ids(cfg['runtime']), root / 'mps', enabled=cfg['runtime']['cuda_mps'])
                cleanup.callback(mps.close); cleanup.callback(_close_resident_executors)
                os.environ.update(mps.environment(dict(os.environ)))
                campaign = FixPilot(cfg, root / 'ours', imports=imports, experiment_root=root)
                stopping = False
                def stop(signum, frame):
                    nonlocal stopping
                    if stopping:
                        return
                    stopping = True
                    campaign.cancel()
                    raise KeyboardInterrupt(f'signal {signum}')
                for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                    cleanup.callback(signal.signal, sig, signal.signal(sig, stop))
                rc = campaign.run()
            record.update(status='complete' if rc == 0 else 'failed', returncode=rc)
            return rc
        except BaseException as exc:
            record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed', error=str(exc))
            raise
        finally:
            record['finished_at'] = time.time(); record['wall_seconds'] = record['finished_at'] - started
            write_json(root / 'run.json', record)


if __name__ == '__main__':
    raise SystemExit(main())

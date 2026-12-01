#!/usr/bin/env python3
"""Evaluate fixed public-API manual programs through the formal trial engine.

No oracle geometry, evaluator monkeypatches, private task imports or custom
physics runner. A version owns its frozen source and every original seed result.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def selected_single_tasks(config_path, requested=None):
    import yaml
    base = yaml.safe_load(Path(config_path).read_text())
    catalog = yaml.safe_load((ROOT/base['tasks']).read_text())
    singles = {t['task_id'] for t in catalog['tasks'] if t['tier'] == 'single_skill'}
    if requested is not None:
        if not set(requested) <= singles:
            raise ValueError('The formal single-skill manual runner accepts only single_skill tasks')
        return requested
    return [t['task_id'] for t in catalog['tasks'] if t['task_id'] in singles]


def compile_program(task_id, manual_source):
    """Flatten public helper functions; deployed code never imports task files."""
    manifest_path=manual_source/'MANIFEST.json'
    if manifest_path.is_file():
        manifest=json.loads(manifest_path.read_text())
        if manifest.get('format') in {'fixed-public-single-skill-v1','fixed-public-combo-skill-v1'}:
            entry=manifest['tasks'][task_id]
            path=manual_source/entry['file']
            if path.resolve().parent!=manual_source.resolve():
                raise ValueError('Fixed manual file must be inside the collection')
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()!=entry['sha256']:
                raise ValueError('Fixed manual program differs from its verified code hash')
            code=data.decode('utf-8')
            parsed=ast.parse(code)
            for node in ast.walk(parsed):
                modules=([a.name.split('.')[0]for a in node.names]if isinstance(node,ast.Import)
                         else[str(node.module).split('.')[0]]if isinstance(node,ast.ImportFrom)else[])
                if any(name not in{'math','numpy','scipy'}for name in modules):
                    raise ValueError('Fixed manual program imports a non-public dependency')
            return code
    common = (manual_source/'tools_common.py').read_text()
    tree = ast.parse((manual_source/'runner.py').read_text())
    class PublicNames(ast.NodeTransformer):
        def visit_Attribute(self, node):
            self.generic_visit(node)
            if isinstance(node.value, ast.Name) and node.value.id == 'tc':
                return ast.copy_location(ast.Name(node.attr, node.ctx), node)
            return node
    nodes = [n for n in tree.body if
        isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in
            {'TASKS', 'TAKE_OUT_SURFACE', 'TASK_RUNTIME_PROFILES'} for t in n.targets)
        or isinstance(n, ast.FunctionDef) and n.name in {'run', '_distance', '_degrees'}]
    public = ast.unparse(ast.fix_missing_locations(PublicNames().visit(ast.Module(nodes, []))))
    code = common + '\n' + public + '\nRESULT = run(' + repr(task_id) + ', globals())\n'
    parsed = ast.parse(code)
    for node in ast.walk(parsed):
        modules = ([item.name.split('.')[0] for item in node.names] if isinstance(node, ast.Import)
                   else [str(node.module).split('.')[0]] if isinstance(node, ast.ImportFrom) else [])
        if any(name not in {'math', 'numpy', 'scipy'} for name in modules):
            raise ValueError('Manual program imports a non-public dependency: ' + str(modules))
    if 'oracle.install' in code or '_task_module' in code:
        raise ValueError('Formal manual program must not contain oracle/task introspection')
    return code


def freeze_manual_source(manual_source,destination):
    """Snapshot either the final fixed collection or an explicit legacy source."""
    if destination.exists():return
    destination.mkdir(parents=True)
    path=manual_source/'MANIFEST.json'
    manifest=json.loads(path.read_text())if path.is_file()else{}
    names=(['MANIFEST.json']+[entry['file']for entry in manifest['tasks'].values()]
           if manifest.get('format') in {'fixed-public-single-skill-v1','fixed-public-combo-skill-v1'}else['runner.py','tools_common.py'])
    for name in names:
        if Path(name).name!=name:raise ValueError('Manual source file must be a direct child')
        shutil.copy2(manual_source/name,destination/name)
    (destination/'public_source_manifest.json').write_text(json.dumps({
        'files':{name:hashlib.sha256((destination/name).read_bytes()).hexdigest()for name in names},
        'legacy_oracle_and_task_import_wrappers':'excluded from formal source and deployment'},indent=2)+'\n')


def frozen_project(destination):
    """Keep other running campaigns and later source edits out of this version."""
    if destination.exists():
        return
    destination.mkdir(parents=True)
    ignore = shutil.ignore_patterns('__pycache__', '.git', 'node_modules', 'outputs', '*.pyc')
    for name in ('robolab', 'policies/ASPIRE', 'policies/aspire_family',
                 'policies/ours_family', 'policies/ours', 'configs'):
        target = destination/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(ROOT/name, target, ignore=ignore)
    for name in ('policies/__init__.py',):
        if (ROOT/name).is_file():
            shutil.copy2(ROOT/name, destination/name)
    assets = destination/'assets'; assets.mkdir()
    for path in (ROOT/'assets').iterdir():
        target = assets/path.name
        if path.name == 'robots':
            # Formal tool manifests hash resolved robot paths relative to the
            # project root. Freeze their bytes rather than linking outside it.
            shutil.copytree(path, target, ignore=ignore)
        else:
            target.symlink_to(path, target_is_directory=path.is_dir())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--config',type=Path,default=ROOT/'configs/benchmark/default.yaml')
    parser.add_argument('--task-family', choices=('single','combo'), default='single')
    parser.add_argument('--diagnostic-combo-900s',action='store_true',
        help='Explicit combo-only900s time-budget diagnostic; default formal limits remain unchanged')
    parser.add_argument('--kit-cache-dir',type=Path,help='Optional shared compiled Kit cache under the data outputs filesystem')
    parser.add_argument('--gpus', type=int, nargs='+', default=[0, 6, 7])
    parser.add_argument('--workers-per-gpu', type=int, default=4)
    parser.add_argument('--tasks', nargs='+')
    parser.add_argument('--seeds', type=int, nargs='+', default=None)
    parser.add_argument('--manual-source-dir', type=Path)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    if args.diagnostic_combo_900s and args.task_family!='combo':
        parser.error('--diagnostic-combo-900s requires --task-family combo')
    if not 1 <= args.workers_per_gpu <= 4:
        parser.error('User requires at most four workers per GPU')
    if args.seeds is None:
        args.seeds = list(range(1, 49))
    seed_limit = 48
    if len(set(args.gpus)) != len(args.gpus) or len(set(args.seeds)) != len(args.seeds):
        parser.error('GPU and seed lists must be distinct')
    if not set(args.seeds) <= set(range(1, seed_limit + 1)):
        parser.error(f'Use the formal {args.task_family} seeds 1..{seed_limit}')
    output = args.output_dir.resolve()
    if not output.is_relative_to('/data-training/lyt/outputs'):
        parser.error('All outputs must be under /data-training/lyt/outputs')
    output.mkdir(parents=True, exist_ok=args.resume)
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env', override=False)
    from robolab.benchmark.unified import resolve, environment
    from robolab.benchmark.aspire_execution import write_json
    config_path = args.config.resolve()
    tier = 'single_skill' if args.task_family == 'single' else 'composed_skill'
    policy_seconds = 300 if args.task_family == 'single' else 600
    if args.diagnostic_combo_900s:policy_seconds=900
    if args.manual_source_dir is None:
        args.manual_source_dir = ROOT/'manual_codes/single_skill' if args.task_family == 'single' else Path('/data-training/lyt/manual_code_archives/20261025_manual_code_cleanup/project_combo_skill_formal')
    if args.task_family == 'combo':
        import yaml
        isolated = yaml.safe_load(config_path.read_text())
        isolated['tasks'] = 'configs/benchmark/combo_tasks.yaml'
        config_path = output/'formal_config.yaml'
        config_path.write_text(yaml.safe_dump(isolated, sort_keys=False))
        requested = args.tasks
    else:
        requested = selected_single_tasks(config_path, args.tasks)
    config = resolve(config_path, 'aspire',tasks=requested,gpus=[[g] for g in args.gpus])
    if any(task['tier'] != tier for task in config['selected_tasks']):
        raise ValueError('Requested tasks do not match the manual task family')
    if config['runtime']['execution_seconds'][tier] != policy_seconds:
        raise ValueError('Formal policy execution limit must be '+str(policy_seconds)+'s')
    frozen = output/'project'
    frozen_project(frozen)
    # Import the production controller but launch its resident/native modules
    # from this exact frozen project copy. No subclass overrides trial behavior.
    import robolab.benchmark.aspire_execution as execution
    execution.ROOT = frozen
    execution.RUNNER = frozen/'policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py'
    env = environment(config, output)
    env.update(PYTHONPATH=str(frozen/'policies/ASPIRE')+os.pathsep+str(frozen),
        XDG_CACHE_HOME=str(output/'cache'),
        XDG_CONFIG_HOME=str(output/'config'), XDG_STATE_HOME=str(output/'state'),
        LYT_NAVIGATION_MAP_CACHE_DIR=str(output/'navigation-cache'),
        PYTHONDONTWRITEBYTECODE='1')
    for name in ('cache', 'config', 'state', 'navigation-cache'):
        (output/name).mkdir(exist_ok=True)
    if args.kit_cache_dir is not None:
        cache = args.kit_cache_dir.resolve()
        if not cache.is_relative_to('/data-training/lyt/outputs'):
            parser.error('Kit cache must stay under /data-training/lyt/outputs')
        env['ROBOLAB_KIT_PORTABLE_ROOT'] = str(cache)
    from robolab.benchmark.storage import prepare_storage
    prepare_storage(env)
    os.environ.clear(); os.environ.update(env)
    # tempfile may already have resolved /tmp before environment() was applied.
    import tempfile
    # prepare_storage provides a short real scratch directory for MPS.
    tempfile.tempdir = env['TMPDIR']
    from robolab.benchmark.cuda_mps import MpsPool, cleanup_on_exit
    from robolab.benchmark.readonly_evidence import bind_task_tmp
    source = output/'manual_source'
    freeze_manual_source(args.manual_source_dir,source)
    tasks = config['selected_tasks']
    for task in tasks:
        directory = output/'programs'/task['task_id']; directory.mkdir(parents=True, exist_ok=True)
        code = compile_program(task['task_id'], source)
        path = directory/'code.py'
        if path.exists() and path.read_text() != code:
            raise ValueError('Frozen manual code changed on resume')
        path.write_text(code)
    write_json(output/'resolved_config.json', config)
    write_json(output/'alignment.json', {
        'executor': 'robolab.benchmark.aspire_execution.TrialExecutor (unmodified)',
        'policy_boundary': 'formal isolated PolicyProcess and per-trial timeout callback',
        'execution_seconds': policy_seconds, 'task_family': args.task_family, 'evaluation_mode': config['runtime']['evaluation_mode'],
        'diagnostic_time_budget':args.diagnostic_combo_900s,
        'oracle_geometry': False, 'privileged_policy_interfaces': False,
        'grasp': 'unchanged public grasp_object/IK/gripper tools',
        'physics': 'unchanged task configuration and frozen scene manifest',
        'motion_camera_period_s': os.environ['ROBOLAB_MOTION_CAMERA_PERIOD_S'],
        'gpus': args.gpus, 'workers_per_gpu': args.workers_per_gpu,
        'kit_cache_dir': env['ROBOLAB_KIT_PORTABLE_ROOT'],
        'seeds': args.seeds, 'success_requirement_per_task': (
            '900s diagnostic only; excluded from600s qualification' if args.diagnostic_combo_900s
            else 'full 48-seed cohort'),
        'old_oracle_results': 'historical diagnostics only; not comparable formal solvability proof'})
    pending = queue.Queue()
    for task in tasks:
        pending.put(task)
    pool = MpsPool(args.gpus, output/'mps')
    with cleanup_on_exit(pool.close):
        os.environ.update(pool.environment(dict(os.environ)))
        stop = threading.Event()
        def worker(gpu):
            while not stop.is_set():
                if (output/'STOP_DISPATCH').exists():
                    return
                try:
                    task = pending.get_nowait()
                except queue.Empty:
                    return
                tid = task['task_id']; root = output/'tasks'/tid
                workspace = root/'workspace'
                for name in ('inputs', 'outputs', 'evidence'):
                    (workspace/name).mkdir(parents=True, exist_ok=True)
                task_tmp = root/'tmp'; bind_task_tmp(workspace, task_tmp)
                executor = execution.TrialExecutor(config, task, [gpu]*args.workers_per_gpu,
                    task_tmp=task_tmp, workspace=workspace)
                began = time.time()
                write_json(root/'status.json', {'status': 'running', 'gpu': gpu, 'started_at': began})
                print('START', tid, 'gpu', gpu, 'seeds', args.seeds, flush=True)
                with cleanup_on_exit(executor.close):
                    for infrastructure_attempt in range(2):
                        result = executor.evaluate({'manual': output/'programs'/tid/'code.py'},
                            args.seeds, root/'evaluation', 'aspire_heldout', media=True)
                        row = result['candidates'][0]
                        if row['complete']:
                            break
                        interrupted = [trial for trial in row['trials']
                            if trial.get('status') != 'complete']
                        safe_to_resume = bool(interrupted) and all(
                            trial.get('status') == 'infrastructure_error'
                            and 'before trial_started' in trial.get('error', '')
                            for trial in interrupted)
                        if infrastructure_attempt or not safe_to_resume:
                            break
                        # Native replay preserves every attempt and caches all
                        # completed outcomes, including policy failures. Only
                        # seeds that never started a policy may run again here.
                        print('RESUME_UNSTARTED', tid, row['missing_seeds'], flush=True)
                        executor.close()
                        executor = execution.TrialExecutor(config, task, [gpu]*args.workers_per_gpu,
                            task_tmp=task_tmp, workspace=workspace)
                    if not row['complete']:
                        write_json(root/'status.json', {'status': 'infrastructure_error', 'gpu': gpu,
                            'complete': False, 'missing_seeds': row['missing_seeds'],
                            'finished_at': time.time()})
                        stop.set()
                        raise RuntimeError(tid + ': incomplete native cohort; inspect trial-result.json')
                    write_json(root/'status.json', {'status': 'complete', 'gpu': gpu,
                        'successes': row['success_count'], 'trials': len(args.seeds),
                        'complete': row['complete'], 'finished_at': time.time(),
                        'wall_seconds': time.time()-began})
                    print('DONE', tid, row['success_count'], '/', len(args.seeds), flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(args.gpus)) as workers:
            futures = [workers.submit(worker, gpu) for gpu in args.gpus]
            for future in futures:
                future.result()
        paused = not pending.empty()
        write_json(output/'campaign_status.json', {
            'status': 'stopped_at_task_boundary' if paused else 'completed',
            'pending_tasks': pending.qsize(), 'finished_at': time.time(),
            'acceptance': 'see native per-task results; completion does not imply >=90%'})
        return 2 if paused else 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Actual Isaac manual suite: bounded workers/GPU, frozen seeds, real verdicts."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time

import yaml

ROOT = Path(__file__).resolve().parents[2]


def verify_identical_manual_sources(previous,current):
    """Additional modules also change the frozen program's identity."""
    def hashes(directory):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                for p in Path(directory).glob('*.py')}
    before,after=hashes(previous),hashes(current)
    if not before or before!=after:
        changed=sorted(k for k in before.keys()|after.keys() if before.get(k)!=after.get(k))
        raise ValueError('Manual source changed: '+', '.join(changed))


def is_startup_crash(report, returncode):
    """Never replay an interrupted task as though it had not started."""
    return (returncode in (-11,-6,-9,-1) and 'execution_seconds' not in report
            and 'startup_seconds' not in report and not report.get('tool_calls'))


def wait_for_worker(process, timeout, *, preserve_running=False, on_overrun=None):
    """Allow an in-flight simulator and its encoders to finish cooperatively.

    The worker's original manual-code budget remains unchanged. An outer
    watchdog overrun is orchestration evidence, not a native task verdict.
    """
    try:
        return process.wait(timeout=timeout), False
    except subprocess.TimeoutExpired:
        if on_overrun is not None:
            on_overrun()
        if preserve_running:
            return process.wait(), True
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        return -1, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--task-family', choices=('single', 'combo'), default='single')
    parser.add_argument('--manual-source-dir', type=Path,
                        help='Fixed candidate source directory; defaults to current manual code')
    parser.add_argument('--tasks', nargs='*')
    parser.add_argument('--trial-plan', type=Path,
                        help='JSON list of task/seed pairs for a mixed verification stage')
    # Formal suites cover the complete immutable cohort.  A one-seed smoke
    # run must be requested explicitly (for example, ``--seeds 1``).
    parser.add_argument('--seeds', nargs='+', type=int, default=list(range(1, 49)))
    parser.add_argument('--gpus', nargs='+', type=int, default=[0, 1, 2, 3, 4, 5])
    parser.add_argument('--workers-per-gpu', type=int, default=1)
    parser.add_argument('--reserved-worker-slots-json', type=Path,
                        help='Our active comparison processes and reserved slots; admit workers only below the per-GPU cap')
    parser.add_argument('--shared-gpu-admission-dir',type=Path,
                        help='Shared file-locked admission across suites, including already running Isaac children')
    parser.add_argument('--shared-gpu-worker-cap',type=int,default=4)
    parser.add_argument('--shared-admission-poll-seconds',type=float,default=2.)
    parser.add_argument('--video-fps', type=int, choices=(5, 15), default=5)
    parser.add_argument('--startup-allowance', type=float, default=360)
    parser.add_argument('--preserve-running-workers-on-watchdog', action='store_true',
                        help='Record outer watchdog overruns and wait for cooperative worker/video completion; never SIGKILL them')
    parser.add_argument('--startup-retries', type=int, default=2,
                        help='Replay crashes before a task executes; never retry task verdicts')
    parser.add_argument('--mps-services', type=Path, help='Existing MPS services.json to attach workers; never stops external services')
    parser.add_argument('--owned-mps', action='store_true', help='Own private per-GPU MPS services for this suite lifetime')
    parser.add_argument('--reuse-results-from', type=Path,
                        help='Reuse finished, error-free trials from an identical manual snapshot; timeout trials are replayed')
    parser.add_argument('--code-budget', type=float, default=180)
    parser.add_argument('--oracle', action='store_true')
    parser.add_argument('--grasp-mode', choices=('atomic','ik'), default='atomic')
    parser.add_argument('--diagnostic-exact-navigation-mesh', action='store_true')
    parser.add_argument('--diagnostic-accept-transfer-staging', action='store_true')
    args = parser.parse_args()
    manual_dir = (args.manual_source_dir or ROOT/'manual_codes'/('combo_skill' if args.task_family == 'combo' else 'single_skill')).resolve()
    manual_manifest = manual_dir / 'MANIFEST.json'
    fixed_single_collection = False
    if manual_manifest.is_file():
        try:
            fixed_single_collection = (
                json.loads(manual_manifest.read_text()).get('format')
                == 'fixed-public-single-skill-v1'
            )
        except (OSError, ValueError):
            fixed_single_collection = False
    if fixed_single_collection:
        if not (manual_dir / 'runner.py').is_file():
            parser.error('Fixed single-skill manual source must contain runner.py')
    elif not (manual_dir/'oracle.py').is_file():
        parser.error('Manual source directory must contain oracle.py')
    sys.path.insert(0, str(ROOT))
    from robolab.benchmark.cuda_mps import gpu_environment, MAP_KEY, MpsPool, cleanup_on_exit
    worker_env = dict(os.environ)
    if args.mps_services:
        worker_env[MAP_KEY] = args.mps_services.read_text()
    if args.owned_mps and args.mps_services:
        parser.error('Choose owned-mps or existing mps-services')
    # Validate GPU mappings before any simulator or worker is started.
    for gpu in args.gpus:
        gpu_environment(worker_env, gpu)
    if args.workers_per_gpu < 1 or len(set(args.gpus)) != len(args.gpus):
        parser.error('Use positive workers-per-gpu and distinct GPUs')
    if args.shared_gpu_worker_cap<1:
        parser.error('Shared GPU worker cap must be positive')
    if args.shared_admission_poll_seconds<=0:
        parser.error('Shared admission polling interval must be positive')
    if len(set(args.seeds)) != len(args.seeds):
        parser.error('Seeds must be distinct')
    # Resolve task IDs only from the active canonical catalog.  The archived
    # Aspire wave file uses the pre-migration 1-50 numbering and must never
    # select tasks for current formal single-skill runs.
    catalog_path = (
        ROOT / 'configs/benchmark/combo_tasks.yaml'
        if args.task_family == 'combo'
        else ROOT / 'configs/benchmark/single_skill_tasks.yaml'
    )
    catalog = yaml.safe_load(catalog_path.read_text())
    selected = [
        task['task_id'] if args.task_family == 'single' else Path(task['task_file']).stem
        for task in catalog['tasks']
    ]
    if args.trial_plan:
        args.trial_plan = json.loads(args.trial_plan.read_text())
        args.tasks = list(dict.fromkeys(r['task'] for r in args.trial_plan))
        args.seeds = sorted({int(r['seed']) for r in args.trial_plan})
    tasks = args.tasks or selected
    if any(task not in selected for task in tasks):
        parser.error('Tasks must belong to the selected task-family catalog')
    if len(set(tasks)) != len(tasks):
        parser.error('Tasks must be distinct')
    args.tasks = tasks
    seed_limit = 48
    planned = [(r['task'], int(r['seed'])) for r in args.trial_plan] if args.trial_plan else [
        (task, seed) for seed in args.seeds for task in tasks]
    if len(set(planned)) != len(planned) or any(seed not in range(1, seed_limit + 1) for _,seed in planned):
        parser.error(f'Use distinct task/seed pairs with formal {args.task_family} seeds 1..{seed_limit}')
    planned_keys = set(planned)
    from robolab.benchmark.storage import output_path, storage_environment, prepare_storage
    out = output_path(args.output_dir)
    out.mkdir(parents=True, exist_ok=False)
    storage = prepare_storage(storage_environment(out))
    os.environ.update(storage)
    worker_env.update(storage)
    owned_pool = MpsPool(args.gpus, out/'mps') if args.owned_mps else None
    with cleanup_on_exit(owned_pool.close if owned_pool else lambda: None):
        if owned_pool is not None:
            worker_env = owned_pool.environment(worker_env)
        reused = []
        if args.reuse_results_from:
            previous = args.reuse_results_from.resolve()
            prior_args = json.loads((previous/'invocation.json').read_text())
            if any(prior_args.get(k, False) != getattr(args, k) for k in ('oracle', 'grasp_mode',
                   'diagnostic_exact_navigation_mesh', 'diagnostic_accept_transfer_staging')):
                parser.error('Reuse requires identical oracle and grasp mode')
            try:verify_identical_manual_sources(previous/'manual_source',manual_dir)
            except ValueError as error:parser.error(str(error))
            for path in previous.glob('gpu*_worker*_results.json'):
                for record in json.loads(path.read_text()):
                    if (record['task'], record['seed']) not in planned_keys or not record.get('report'):
                        continue
                    old_report = Path(record['report'])
                    data = json.loads(old_report.read_text())
                    if 'execution_seconds' not in data or data.get('failure_phase') == 'startup_or_fixture':
                        continue
                    # A longer diagnostic budget warrants replaying former budget
                    # failures. An unchanged budget preserves completed verdicts.
                    if data.get('error') and prior_args['code_budget'] < args.code_budget:
                        continue
                    target = out/old_report.parent.name
                    shutil.copytree(old_report.parent, target)
                    new_record = dict(record, report=str(target/'report.json'),
                                      log=str(out/Path(record['log']).name), reused_from=str(old_report))
                    shutil.copy2(record['log'], new_record['log'])
                    reused.append(new_record)
            (out/'gpu_reused_worker0_results.json').write_text(json.dumps(reused, indent=2)+'\n')
        reused_keys = {(r['task'], r['seed']) for r in reused}
        pending = queue.Queue()
        # Cover every task early, before advancing to the next seed.
        for task, seed in planned:
            if (task, seed) not in reused_keys:
                pending.put((task, seed))
        started = time.time()
        (out/'invocation.json').write_text(json.dumps(vars(args), indent=2, default=str)+'\n')
        source = out/'manual_source'
        shutil.copytree(manual_dir, source, ignore=shutil.ignore_patterns('__pycache__'))
        from scripts.reporting.summarize_manual_seed_audit import summarize
        report_lock = threading.Lock()
        stop_requested = threading.Event()
        # Finish in-flight trials and release private MPS cleanly when changing
        # candidate versions. Pending seeds remain pending, never task failures.
        signal.signal(signal.SIGTERM, lambda *_: stop_requested.set())
        signal.signal(signal.SIGINT, lambda *_: stop_requested.set())
        summarize(out)
        print(f'REUSED {len(reused)} completed trials; queued {pending.qsize()}', flush=True)
        def worker(slot):
            gpu, worker_id = slot
            results = []
            while not stop_requested.is_set():
                try:
                    task, seed = pending.get_nowait()
                except queue.Empty:
                    return results
                if args.reserved_worker_slots_json:
                    import psutil
                    while not stop_requested.is_set():
                        reservations=json.loads(args.reserved_worker_slots_json.read_text())
                        occupied=0
                        for owner in reservations['reservations']:
                            try:
                                process=psutil.Process(owner['pid'])
                                alive=(process.status()!=psutil.STATUS_ZOMBIE and
                                       abs(process.create_time()-owner['create_time'])<.01)
                            except psutil.NoSuchProcess:
                                alive=False
                            if alive: occupied+=int(owner['slots_by_gpu'].get(str(gpu),0))
                        if worker_id < args.workers_per_gpu-occupied:
                            break
                        stop_requested.wait(2.)
                    if stop_requested.is_set():
                        return results
                target = out/f'{task}_seed{seed:02d}'
                log = out/f'{task}_seed{seed:02d}.log'
                env = dict(gpu_environment(worker_env, gpu), OMNI_KIT_ACCEPT_EULA='YES', ACCEPT_EULA='Y',
                           OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='2')
                cmd = [sys.executable, str(ROOT/'scripts/manual/run_manual_single_skill.py'),
                       '--task', task, '--task-family', args.task_family, '--seed', str(seed), '--output-dir', str(target),
                       '--code-budget', str(args.code_budget), '--headless', '--device', 'cuda:0',
                       '--video-fps', str(args.video_fps), '--manual-source-dir', str(source),
                       '--kit_args', '--/plugins/carb.tasking.plugin/threadCount=4 --/plugins/omni.tbb.globalcontrol/maxThreadCount=4']
                if args.oracle:
                    cmd.append('--oracle')
                if args.diagnostic_exact_navigation_mesh:
                    cmd.append('--diagnostic-exact-navigation-mesh')
                if args.diagnostic_accept_transfer_staging:
                    cmd.append('--diagnostic-accept-transfer-staging')
                cmd.extend(('--grasp-mode', args.grasp_mode))
                record = {'task': task, 'seed': seed, 'gpu': gpu, 'worker':worker_id, 'log': str(log), 'start_time': time.time()}
                for launch_attempt in range(args.startup_retries+1):
                    with log.open('w') as stream:
                        if args.shared_gpu_admission_dir:
                            from scripts.manual.gpu_admission import spawn_when_available
                            process=spawn_when_available(args.shared_gpu_admission_dir,gpu,args.shared_gpu_worker_cap,
                                cmd,cwd=ROOT,env=env,stdout=stream,stop_event=stop_requested,
                                poll_seconds=args.shared_admission_poll_seconds)
                            if process is None:return results
                        else:
                            process = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                                       start_new_session=True)
                        print(f'START gpu={gpu} worker={worker_id} {task} seed={seed}', flush=True)
                        def watchdog_overrun():
                            evidence = dict(epoch=time.time(), worker_pid=process.pid,
                                declared_outer_watchdog_s=args.code_budget+args.startup_allowance,
                                preserve_running=bool(args.preserve_running_workers_on_watchdog),
                                original_manual_code_budget_s=args.code_budget,
                                scope='Outer coordinator timeout; original worker code budget/native episode unchanged. '
                                      'Preserved workers and ffmpeg finish cooperatively, not a native failure verdict.')
                            record['outer_watchdog_overrun'] = evidence
                            try:
                                (out/(target.name+'_outer_watchdog_overrun.json')).write_text(
                                    json.dumps(evidence,indent=2)+'\n')
                            except OSError as error:
                                # A logging/disk error must not turn preservation
                                # into an exception which abandons a live child.
                                record['outer_watchdog_evidence_write_error'] = str(error)
                            print(f'WATCHDOG_OVERRUN gpu={gpu} {task} seed={seed} '
                                  f'preserve_running={args.preserve_running_workers_on_watchdog}',flush=True)
                        record['returncode'], overrun = wait_for_worker(process,
                            args.code_budget+args.startup_allowance,
                            preserve_running=args.preserve_running_workers_on_watchdog,
                            on_overrun=watchdog_overrun)
                        if overrun and not args.preserve_running_workers_on_watchdog:
                            record['error'] = 'Process watchdog exceeded startup + code + video allowance'
                    attempt_report = target/'report.json'
                    data = json.loads(attempt_report.read_text()) if attempt_report.exists() else {}
                    if stop_requested.is_set() or not (is_startup_crash(data,record['returncode']) and launch_attempt<args.startup_retries):
                        break
                    archive = out/'startup_failures'/target.name/f'attempt{launch_attempt+1}'
                    archive.mkdir(parents=True)
                    if target.exists():
                        target.rename(archive/'trial')
                    log.rename(archive/'process.log')
                    record.setdefault('startup_attempts', []).append(dict(
                        returncode=record['returncode'], error=record.pop('error', None),
                        log=str(archive/'process.log'), report=str(archive/'trial/report.json')))
                    print(f'RETRY_STARTUP gpu={gpu} {task} seed={seed} attempt={launch_attempt+2}', flush=True)
                record['wall_seconds'] = time.time()-record['start_time']
                report = target/'report.json'
                if report.exists():
                    data = json.loads(report.read_text())
                    record.update({k:data.get(k) for k in ('manual_completed','task_success','execution_seconds','startup_seconds','videos')})
                    if data.get('error'):
                        record['error']=data['error']
                    if 'execution_seconds' not in data and not record.get('error'):
                        record['error']='Isaac process ended without a completed trial report'
                    record['report'] = str(report)
                elif not record.get('error'):
                    record['error']='Isaac process ended without a trial report'
                results.append(record)
                result_path = out/f'gpu{gpu}_worker{worker_id}_results.json'
                temporary = result_path.with_suffix('.json.tmp')
                temporary.write_text(json.dumps(results, indent=2)+'\n')
                temporary.replace(result_path)
                with report_lock:
                    progress = summarize(out)
                    print(f"PROGRESS {progress['process_finished']}/{progress['planned']} successes={progress['successes']}", flush=True)
                print(f"END gpu={gpu} {task} seed={seed} task_success={record.get('task_success')} rc={record['returncode']}", flush=True)
            return results
        slots = [(gpu, worker_id) for worker_id in range(args.workers_per_gpu) for gpu in args.gpus]
        with ThreadPoolExecutor(max_workers=len(slots)) as executor:
            results = reused + [item for group in executor.map(worker, slots) for item in group]
        summary = {'count':len(results), 'successes':sum(bool(r.get('task_success')) for r in results),
                   'wall_seconds':time.time()-started, 'results':results}
        (out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
        summarize(out)
        print(f"SUITE_RESULT {summary['successes']}/{summary['count']}", flush=True)
        return 0 if summary['successes'] == summary['count'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

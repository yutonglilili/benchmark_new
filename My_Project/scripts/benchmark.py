#!/usr/bin/env python3
"""Unified Lift2 benchmark: one task/model/runtime configuration, two methods."""
import argparse
import concurrent.futures
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from urllib.parse import urlsplit
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from robolab.benchmark.unified import resolve, environment, physical_gpu_ids, worker_gpu_ids, source_manifest_sha256
from robolab.benchmark.aspire_execution import write_json
from robolab.benchmark.cuda_mps import MpsPool,cleanup_on_exit
from robolab.benchmark.harness_model_pool import ModelPools, make_server


def process_start_ticks(pid):
    try:
        return Path(f'/proc/{pid}/stat').read_text().rpartition(') ')[2].split()[19]
    except FileNotFoundError:
        return None


def run_status(root):
    record=json.loads((root/'run.json').read_text())
    if record['status']=='running':
        actual=process_start_ticks(record['pid'])
        if actual is None or actual!=record.get('process_start_ticks'):
            record.update(status='unknown', reason='Recorded owner cannot be verified; terminal outcome was not saved')
    return record


def resource_keys(config):
    # A run may be given a larger placement pool than the number of selected
    # tasks.  Only the leading groups can be claimed by this invocation; using
    # the whole pool here incorrectly prevents independent single-task runs
    # from sharing disjoint groups.
    groups = config['runtime'].get('gpu_groups', [])
    selected = config.get('selected_tasks') or []
    if selected and len(groups) > len(selected):
        runtime = config['runtime'] | {'gpu_groups': groups[:len(selected)]}
    else:
        runtime = config['runtime']
    keys = {f'gpu:{gpu}' for gpu in physical_gpu_ids(runtime)}
    for endpoint in config['model']['endpoints']:
        url = urlsplit(endpoint)
        port = url.port or (443 if url.scheme == 'https' else 80)
        # Paths/model names do not isolate capacity on the same server.
        for address in socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM):
            host = address[4][0]
            keys.add(f'model:{host}:{port}')
    return keys


def selected_runtime_gpu_ids(config):
    """Return GPUs actually claimable by this invocation's selected tasks."""
    groups = config['runtime'].get('gpu_groups', [])
    selected = config.get('selected_tasks') or []
    if selected and len(groups) > len(selected):
        runtime = config['runtime'] | {'gpu_groups': groups[:len(selected)]}
    else:
        runtime = config['runtime']
    return physical_gpu_ids(runtime)


def read_effective_run_config(root, record):
    """Current allocation only; frozen experiment identities keep their old reader."""
    root = Path(root).resolve()
    if 'resolved_config' not in record:
        config = json.loads((root/'resolved.json').read_text())
        config['runtime']['gpu_groups'] = record.get('gpu_groups', config['runtime']['gpu_groups'])
        return config
    reference = record['resolved_config']
    if not isinstance(reference, str) or not reference:
        raise ValueError('invalid current resolved_config reference')
    path = Path(reference)
    path = path if path.is_absolute() else root/path
    resolved = path.resolve()
    relative = resolved.relative_to(root)
    allowed = relative == Path('resolved.json') or (
        len(relative.parts) == 3 and relative.parts[0] == 'invocations' and relative.parts[2] == 'resolved.json')
    if not allowed or path.is_symlink() or not path.is_file():
        raise ValueError('current resolved_config is not an allowed regular configuration')
    config = json.loads(path.read_bytes())
    if (not isinstance(config,dict) or not isinstance(config.get('model'),dict)
            or not isinstance(config['model'].get('endpoints'),list) or not config['model']['endpoints']
            or not all(isinstance(e,str) and urlsplit(e).hostname for e in config['model']['endpoints'])
            or not isinstance(config.get('runtime'),dict)
            or not isinstance(config['runtime'].get('gpu_groups'),list)
            or not isinstance(config.get('selected_tasks'),list) or not config['selected_tasks']):
        raise ValueError('incomplete current resource configuration')
    groups = config['runtime']['gpu_groups']
    if not groups or any(not isinstance(g,list) or not g for g in groups):
        raise ValueError('invalid current GPU groups')
    if 'gpu_groups' in record and record['gpu_groups'] != groups:
        raise ValueError('current configuration contradicts run GPU allocation')
    physical_gpu_ids(config['runtime'])
    return config


@contextmanager
def benchmark_lease(config, concurrent_with=None, *, lock_path=None, resource_dir=None,
                    allow_shared_model_endpoints=False,
                    allow_concurrent_gpu_allocations=False):
    """Keep the legacy default lock; explicitly isolate concurrent diagnostics.

    The referenced live run must own the legacy flock. Per-resource locks also
    protect against other new launchers, including after that legacy run exits.
    SSH aliases/tunnels must represent distinct physical model deployments.
    """
    lock_path = lock_path or f'/tmp/robolab-benchmark-{os.getuid()}.lock'
    resource_dir = Path(resource_dir or f'/tmp/robolab-benchmark-resources-{os.getuid()}')
    with ExitStack() as stack:
        lock = stack.enter_context(open(lock_path, 'a'))
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if concurrent_with is None:
                raise RuntimeError('another unified benchmark is running; shared Qwen pool is reserved') from None
            root = Path(concurrent_with).resolve()
            record = run_status(root)
            if record['status'] != 'running':
                raise RuntimeError('concurrent run owner is not verifiably running')
            stat = os.fstat(lock.fileno())
            expected = (os.major(stat.st_dev), os.minor(stat.st_dev), stat.st_ino)
            owners = set()
            for line in Path('/proc/locks').read_text().splitlines():
                fields = line.split()
                if len(fields) < 8 or fields[1:4] != ['FLOCK', 'ADVISORY', 'WRITE']:
                    continue
                major, minor, inode = fields[5].split(':')
                if (int(major, 16), int(minor, 16), int(inode)) == expected:
                    owners.add(int(fields[4]))
            if owners != {record['pid']}:
                raise RuntimeError('referenced run does not own the active benchmark lock')
            other = read_effective_run_config(root,record)
            overlap = resource_keys(config) & resource_keys(other)
            if allow_shared_model_endpoints:
                overlap = {key for key in overlap if not key.startswith('model:')}
            if overlap:
                raise RuntimeError(f'concurrent benchmark resources overlap: {sorted(overlap)}')
        # A legacy owner can have reserved its entire candidate pool even when
        # this invocation selected only one task.  After the explicit overlap
        # check above proves disjoint effective groups, allow the caller to
        # bypass those stale broad locks.  The default remains conservative.
        bypass_resource_locks = (allow_concurrent_gpu_allocations and
                                 concurrent_with is not None)
        resource_dir.mkdir(mode=0o700, exist_ok=True)
        if resource_dir.is_symlink() or resource_dir.stat().st_uid != os.getuid():
            raise RuntimeError('unsafe benchmark resource lock directory')
        resource_keys_to_lock = resource_keys(config)
        if allow_shared_model_endpoints:
            resource_keys_to_lock = {key for key in resource_keys_to_lock
                                     if not key.startswith('model:')}
        for key in sorted(resource_keys_to_lock):
            if bypass_resource_locks:
                continue
            path = resource_dir/(hashlib.sha256(key.encode()).hexdigest()+'.lock')
            resource = stack.enter_context(path.open('a'))
            try:
                fcntl.flock(resource, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError(f'benchmark resource is already reserved: {key}') from None
        yield


def check(config):
    from robolab.benchmark.model_runtime import check_model_runtime
    from robolab.benchmark.storage import OUTPUT_ROOT
    check_model_runtime(config['model'], environment(config, OUTPUT_ROOT/'.preflight'))
    if not Path(config['deployment']['python']).is_file(): raise FileNotFoundError('Isaac Python')
    services = config['services']
    endpoints = [(services['sam3'] + '/health', True), (services['contact_graspnet'] + '/health', True),
                 (services['molmo'].removesuffix('/v1') + '/health', False)]
    if config['architecture'] == 'capx':
        endpoints.extend((url.rstrip('/') + '/health', True)
                         for url in services.get('contact_graspnet_replicas', []))
    if config['model']['provider'] == 'deepseek_harness':
        endpoints += [(url.rstrip('/') + '/models', 'model') for url in config['model']['endpoints']]
    def probe(endpoint):
        url, json_health = endpoint
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=10) as response:
            # vLLM /health returns an empty HTTP 200; perception services return JSON.
            if json_health == 'model':
                models = json.load(response).get('data', [])
                model = next((m for m in models if m.get('id') == config['model']['name']), None)
                if model is None:
                    raise RuntimeError(f'model endpoint {url} does not serve {config["model"]["name"]}')
                capacity = model.get('max_model_len')
                if capacity is not None and capacity < config['model']['context_window']:
                    raise RuntimeError(f'model endpoint {url} context capacity {capacity} is below configured {config["model"]["context_window"]}')
                return {'url': url, 'status': 'ok', 'model': model['id'], 'context_capacity': capacity}
            if json_health and json.load(response).get('status') not in ('ok', 'healthy'):
                raise RuntimeError(f'unhealthy service {url}')
        return {'url': url, 'status': 'ok'}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(endpoints)) as pool:
        return list(pool.map(probe, endpoints))


def run_capx(config, root, resume):
    from scripts.capx import run_capx_qwen_pilot_parallel as pilot
    pilot._STOP_REQUESTED.clear()
    state_path=root/'capx-state.json'
    state=json.loads(state_path.read_text()) if resume and state_path.exists() else {'tasks':{}}
    if resume:
        from robolab.benchmark.capx_resume import prepare_resume
        def validate_seed(output, log, seed):
            return pilot._validate_finished_job(output, log, seed, config['model']['name'])
        state=prepare_resume(config, root, state, validate_seed)
        temporary=state_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(state,indent=2));temporary.replace(state_path)
    guard=threading.Lock();pending=queue.Queue()
    for task in config['selected_tasks']: pending.put(task)
    def save():
        tmp=state_path.with_suffix('.tmp');tmp.write_text(json.dumps(state,indent=2));tmp.replace(state_path)
    services = config['services']
    grasp_servers = [services['contact_graspnet'], *services.get('contact_graspnet_replicas', [])]

    series=bool(config.get('series'))
    from robolab.benchmark import frozen_trials
    halted=threading.Event()
    def run_seed(task, seed, gpu, grasp_server):
        task_id = task['task_id']
        key=f'{task_id}/seed_{seed}'
        with guard:
            if state['tasks'].get(key,{}).get('status') in (('complete','trial_timeout') if series else ('complete',)):
                # prepare_resume has already validated every completed seed.
                return
            if key in state['tasks']:raise RuntimeError(f'{key} was interrupted/failed; no silent reset/retry; use a new run')
            out=root/'capx'/task_id/f'seed_{seed}'
            state['tasks'][key]={'status':'running','gpu':gpu,'output':str(out),'started_at':time.time()}
            if series:
                receipt=frozen_trials.begin(config,root,task_id,seed,state['tasks'][key])
            save()
        job=(task_id,task['task_file'],task['seed_file'],seed,out)
        seed_env = environment(config, root)
        if series:
            seed_env['ROBOLAB_TRIAL_RECEIPT']=receipt
        seed_env['CONTACT_GRASPNET_BASE_URL'] = grasp_server
        rc=pilot._run_job(config['model']['name'],job,gpu,config['model']['endpoints'][0],config['model']['name'],config['services']['config'],[],False,
            model_provider=config['model']['provider'],
            benchmark_model_config=config['model'],
            base_environment=seed_env)
        with guard:
            outcome = 'complete' if rc == 0 else ('trial_timeout' if rc == 124 else 'infrastructure_failed')
            if series:
                entry=state['tasks'][key]
                entry.update(returncode=rc)
                valid,detail=pilot._validate_finished_job(out,out/'pilot.log',seed,config['model']['name'])
                try:
                    outcome=frozen_trials.reconcile(config,root,entry,task_id,seed,valid,detail) or 'infrastructure_failed'
                    if outcome=='infrastructure_failed':
                        halted.set()
                except Exception:
                    entry.update(status='unresolved')
                    save()
                    halted.set()
                    raise
            evidence = out / 'infrastructure-failure.json'
            if evidence.exists():
                try:
                    failure = json.loads(evidence.read_text())
                    progress = failure.get('trial_progress') or {}
                    if progress:
                        state['tasks'][key]['trial_progress'] = progress
                        state['tasks'][key]['num_regenerations'] = int(
                            progress.get('num_regenerations', 0)
                        )
                except (OSError, ValueError, TypeError):
                    pass
            state['tasks'][key].update(status=outcome,returncode=rc,finished_at=time.time());save()
    def consume(gpu, jobs, grasp_server):
        while not halted.is_set() and not pilot._STOP_REQUESTED.is_set():
            try:
                task, seed = jobs.get_nowait()
            except queue.Empty:
                return
            try:
                run_seed(task, seed, gpu, grasp_server)
            except BaseException:
                if series:
                    halted.set()
                raise

    def dispatch(gpus, jobs):
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(gpus)) as pool:
            futures = [pool.submit(consume, gpu, jobs, grasp_servers[i % len(grasp_servers)])
                       for i, gpu in enumerate(gpus)]
            for future in futures:
                future.result()

    def gpu_worker(group):
        while not halted.is_set() and not pilot._STOP_REQUESTED.is_set():
            try:
                task = pending.get_nowait()
            except queue.Empty:
                return
            jobs = queue.Queue()
            for seed in config['seeds']['evaluation']:
                jobs.put((task, seed))
            dispatch(worker_gpu_ids(config['runtime'], group), jobs)
    stopping = False
    def stop(signum,frame):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        pilot._terminate_active_processes()
        raise KeyboardInterrupt(f'signal {signum}')
    old={s:signal.signal(s,stop) for s in [signal.SIGTERM,signal.SIGINT,signal.SIGHUP]}
    with ExitStack() as owned:
        for sig,handler in old.items():owned.callback(signal.signal,sig,handler)
        pool=MpsPool(physical_gpu_ids(config['runtime']),root/'mps', enabled=config['runtime']['cuda_mps'])
        owned.enter_context(cleanup_on_exit(pool.close))
        owned.enter_context(cleanup_on_exit(pilot._terminate_active_processes))
        os.environ.update(pool.environment(dict(os.environ)))
        groups = config['runtime']['gpu_groups']
        if config['runtime'].get('shared_seed_queue'):
            jobs = queue.Queue()
            for task in config['selected_tasks']:
                for seed in config['seeds']['evaluation']:
                    jobs.put((task, seed))
            dispatch([gpu for group in groups for gpu in worker_gpu_ids(config['runtime'], group)], jobs)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(groups)) as workers:
                list(workers.map(gpu_worker, groups))
    if series:
        return int(len(state['tasks'])!=len(config['selected_tasks'])*len(config['seeds']['evaluation']) or
            any(x['status'] not in ('complete','trial_timeout') for x in state['tasks'].values()))
    return int(any(x['status']!='complete' for x in state['tasks'].values()))


def validate_resume_config(frozen, current, tool_migration=None):
    """Resume the same experiment while recording an intentional source repair."""
    if frozen.get('series') or current.get('series'):
        # A Frozen series keeps its task, seed, asset and bundle identities
        # immutable.  The launcher itself may be repaired between invocations
        # so that an interrupted seed can be resumed on a different placement.
        # Only these orchestration files are eligible for that repair path.
        for field in ('series','task_assets','selected_tasks','frozen_assets'):
            if frozen.get(field)!=current.get(field):
                raise ValueError('Strict series resume mismatch: '+field)
        before = frozen.get('source_sha256', {})
        after = current.get('source_sha256', {})
        changed = {path for path in before.keys() | after.keys()
                   if before.get(path) != after.get(path)}
        allowed = {
            'scripts/benchmark.py',
            'robolab/benchmark/unified.py',
            'robolab/benchmark/skill_series.py',
        }
        if changed - allowed:
            raise ValueError('Strict series resume mismatch: source_sha256')
    excluded = {'source_sha256', 'config_sha256', 'deployment', 'selected_tasks', 'task_assets'}
    before_tools = frozen.get('execution_tools', {'backend': 'shared-workspace-v1'})
    after_tools = current.get('execution_tools', {'backend': 'shared-workspace-v1'})
    if before_tools != after_tools:
        expected = {'from_backend': 'shared-workspace-v1', 'to_backend': 'harness-native-v1',
                    'frozen_config_sha256': frozen['config_sha256'], 'status': 'complete'}
        if (not tool_migration or any(tool_migration.get(k) != v for k,v in expected.items())
                or before_tools != {'backend': expected['from_backend']}
                or after_tools != {'backend': expected['to_backend']}):
            raise RuntimeError('tool backend changed without an explicit completed migration')
    excluded.add('execution_tools')
    def experiment(config):
        values = {k:v for k,v in config.items() if k not in excluded}
        if 'runtime' in values:
            values['runtime'] = {k:v for k,v in values['runtime'].items()
                                 if k not in {'gpu_groups', 'workers_per_task', 'reserved_gpu_ids', 'cuda_mps'}}
        # Service placement and model endpoints are runtime infrastructure. A
        # resume may move Qwen/perception to another node while preserving the
        # ASPIRE method, task set, prompts, budgets and seed protocol.
        if 'model' in values:
            values['model'] = {k:v for k,v in values['model'].items()
                               if k not in {'endpoints'}}
        values.pop('services', None)
        return values
    # Task implementation assets and explicit success predicates are source
    # inputs.  They may be repaired between resume invocations, while the
    # experiment identity remains fixed by the task ids/tiers and seed set.
    frozen_tasks = [(t.get('task_id'), t.get('tier')) for t in frozen.get('selected_tasks', [])]
    current_tasks = [(t.get('task_id'), t.get('tier')) for t in current.get('selected_tasks', [])]
    if frozen_tasks != current_tasks:
        raise RuntimeError('resolved task identities differ; use a new run')
    if experiment(frozen) != experiment(current):
        raise RuntimeError('resolved experiment config differs; use a new run')
    before, after = frozen.get('source_sha256', {}), current.get('source_sha256', {})
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    if frozen.get('deployment') != current.get('deployment'):
        raise RuntimeError('resolved deployment differs; use a new run')
    repairs = {'source_sha256': changed} if changed else {}
    if before_tools != after_tools:
        repairs['execution_tools'] = {'before': before_tools, 'after': after_tools}
    return repairs


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','check','run','status'])
    parser.add_argument('--architecture',choices=['aspire','aspire-transfer','capx','ours'])
    parser.add_argument('--config',type=Path)
    parser.add_argument('--tasks',nargs='+')
    parser.add_argument('--evaluation-seeds', type=int, nargs='+',
                        help='Ordered evaluation seed subset for a frozen CAP-X replay')
    parser.add_argument('--workers-per-task', type=int,
                        help='Deployment worker override for an explicit resume')
    parser.add_argument('--gpus',type=lambda value: [int(gpu) for gpu in value.split(',')],nargs='+',
                        help='One GPU group per task slot, e.g. --gpus 0 1 5 6 7 3,4')
    parser.add_argument('--mode',choices=['fast','diagnostic','full'])
    parser.add_argument('--output',type=Path)
    parser.add_argument('--resume',action='store_true',help='Preserve completed results; CAP-X archives and retries incomplete/infrastructure-failed seeds')
    parser.add_argument('--resume-tasks', nargs='+',
                        help='ASPIRE resume scheduling subset; preserves the frozen experiment task set')
    parser.add_argument('--concurrent-with', type=Path,
                        help='Live run owning the global lock; requires separate GPUs and model servers')
    parser.add_argument('--allow-shared-model-endpoints', action='store_true',
                        help='Allow explicitly isolated concurrent runs to share an API endpoint')
    parser.add_argument('--allow-concurrent-gpu-allocations', action='store_true',
                        help='After disjoint GPU validation, allow concurrent runs despite legacy broad locks')
    parser.add_argument('--series-manifest',type=Path)
    parser.add_argument('--evo-skill-library',type=Path)
    parser.add_argument('--frozen-condition',choices=['none','aspire','ours'])
    parser.add_argument('--frozen-bundle',type=Path)
    parser.add_argument('--skill-library', type=Path, help='Initial frozen skill directory; required for aspire-transfer')
    parser.add_argument('--ours-fix-source', type=Path, help='Completed ASPIRE Fix source run imported by Ours without Agent initialization')
    parser.add_argument('--phases', nargs='+', choices=['fix', 'evo', 'transfer'],
                        help='Run only the selected method phases in order; defaults to the architecture phases')
    parser.add_argument('--ours-pool-source', type=Path, help='Completed Ours run whose last merged pool initializes this campaign')
    args=parser.parse_args(argv)
    if args.ours_pool_source and not args.ours_fix_source:
        parser.error('--ours-pool-source requires --ours-fix-source')
    if args.resume_tasks and (args.action != 'run' or not args.resume
                             or args.architecture not in {'aspire', 'aspire-transfer'}):
        parser.error('--resume-tasks requires ASPIRE run --resume')
    if args.action=='status':
        if not args.output:parser.error('status requires --output')
        print(json.dumps(run_status(args.output),indent=2));return 0
    if not args.architecture:parser.error('--architecture is required')
    if args.architecture == 'ours' and args.phases:
        parser.error('Ours imports a completed Fix and runs its full tool-pool protocol; --phases is not an Ours selector')
    config_path=args.config or ROOT/('configs/benchmark/ours_default.yaml' if args.architecture=='ours' else 'configs/benchmark/default.yaml')
    cfg=resolve(config_path,args.architecture,tasks=args.tasks,gpus=args.gpus,mode=args.mode,
                skill_library=args.skill_library, evaluation_seeds=args.evaluation_seeds,
                workers_per_task=args.workers_per_task)
    if args.series_manifest or args.evo_skill_library or args.frozen_condition or args.frozen_bundle:
        if not args.series_manifest or args.skill_library or args.phases or args.ours_fix_source or 'initial_skills' in cfg:
            parser.error('Series requires explicit manifest and isolated Fix/Evo inputs')
        from robolab.benchmark.skill_series import bind
        from robolab.benchmark.unified import rehash
        # Worker count is deployment placement and may be reduced for a
        # targeted resume. Validate series identity against the registered
        # protocol, then restore the requested runtime allocation.
        requested_workers = args.workers_per_task
        registered_workers = None
        if requested_workers is not None:
            manifest = json.loads(Path(args.series_manifest).read_text())
            suite = 'frozen' if args.frozen_condition else ('combo' if args.evo_skill_library else 'single')
            registered_workers = manifest['protocol']['presets'][suite]['runtime']['workers_per_task']
            cfg['runtime']['workers_per_task'] = registered_workers
        requested_gpus = args.gpus
        if requested_gpus is not None:
            # Protocol validation uses the registered slot count. Restore the
            # canonical placement just for bind, then apply the requested
            # deployment GPU groups below.
            canonical = resolve(config_path, args.architecture)
            cfg['runtime']['gpu_groups'] = canonical['runtime']['gpu_groups']
        bind(cfg,args.series_manifest,args.output,args.frozen_condition,args.frozen_bundle,args.evo_skill_library)
        if requested_workers is not None:
            cfg['runtime']['workers_per_task'] = requested_workers
        if requested_gpus is not None:
            cfg['runtime']['gpu_groups'] = [list(group) for group in requested_gpus]
        rehash(cfg)
    if args.ours_fix_source:
        if args.architecture != 'ours':
            parser.error('--ours-fix-source belongs to Ours')
        cfg['ours_inputs'] = {'fix_source': str(args.ours_fix_source.resolve())}
        if args.ours_pool_source:
            source = args.ours_pool_source.resolve() / 'ours'
            library = source / 'library'
            count = len(json.loads((library/'campaign.json').read_text())['batches'])
            key = json.loads((library/'batches'/f'batch_{count:02d}'/'merge.json').read_text())['after']
            cfg['ours_inputs'].update(pool_source=str(source), pool_snapshot=key)
        cfg['config_sha256'] = hashlib.sha256(json.dumps({k:v for k,v in cfg.items() if k != 'config_sha256'}, sort_keys=True).encode()).hexdigest()
    if args.architecture == 'ours' and args.action == 'run' and not cfg.get('ours_inputs') and not args.resume:
        parser.error('Ours initialization imports a frozen Fix; supply --ours-fix-source')
    if args.architecture == 'ours' and args.resume and not cfg.get('ours_inputs') and args.output:
        from robolab.benchmark.storage import output_path
        previous_path = output_path(args.output)/'resolved.json'
        if previous_path.exists():
            cfg['ours_inputs'] = json.loads(previous_path.read_text()).get('ours_inputs', {})
            cfg['config_sha256'] = hashlib.sha256(json.dumps({k:v for k,v in cfg.items() if k != 'config_sha256'}, sort_keys=True).encode()).hexdigest()
    if args.resume_tasks and not set(args.resume_tasks) <= {t['task_id'] for t in cfg['selected_tasks']}:
        parser.error('--resume-tasks must be within the frozen experiment task set')
    current_config = cfg
    if args.architecture == 'aspire-transfer' and not args.skill_library:
        parser.error('aspire-transfer requires --skill-library')
    if args.action=='plan':
        print(json.dumps(cfg,indent=2));return 0
    health=check(cfg)
    if args.action=='check':print(json.dumps({'status':'passed','services':health},indent=2));return 0
    if sys.executable!=cfg['deployment']['python'] and Path(sys.executable).resolve()!=Path(cfg['deployment']['python']).resolve():
        raise RuntimeError('run requires deployment.python from the canonical config')
    from robolab.benchmark.storage import OUTPUT_ROOT, output_path, prepare_storage
    root=output_path(args.output or OUTPUT_ROOT/('benchmark_'+args.architecture+'_'+time.strftime('%Y%m%d-%H%M%S')))
    with benchmark_lease(cfg, args.concurrent_with,
                         allow_shared_model_endpoints=args.allow_shared_model_endpoints,
                         allow_concurrent_gpu_allocations=args.allow_concurrent_gpu_allocations):
        if root.exists() and any(root.iterdir()) and not args.resume:raise RuntimeError('output exists; use a fresh path or --resume')
        root.mkdir(parents=True,exist_ok=True)
        frozen=root/'resolved.json'
        if args.resume:
            if not frozen.exists():raise RuntimeError('missing frozen config; refusing resume')
            saved_cfg=json.loads(frozen.read_text())
            migration_path=root/'tool-backend-migration.json'
            migration=json.loads(migration_path.read_text()) if migration_path.exists() else None
            repairs=validate_resume_config(saved_cfg,cfg,migration)
            gpu_groups=cfg['runtime']['gpu_groups']
            workers=cfg['runtime']['workers_per_task']
            previous_run=json.loads((root/'run.json').read_text())
            previous_groups=previous_run.get('gpu_groups',saved_cfg['runtime']['gpu_groups'])
            previous_workers=previous_run.get('workers_per_task',saved_cfg['runtime']['workers_per_task'])
            previous_mps=previous_run.get('cuda_mps',saved_cfg['runtime']['cuda_mps'])
            allocation={'before':previous_groups,'after':gpu_groups}
            previous_deployment = previous_run.get('deployment', saved_cfg['deployment'])
            if repairs or previous_groups != gpu_groups or previous_workers != workers or previous_mps != cfg['runtime']['cuda_mps'] or previous_deployment != cfg['deployment']:
                with (root/'source-repair-resumes.jsonl').open('a') as audit:
                    audit.write(json.dumps({'time':time.time(),'changes':repairs,'gpu_groups':allocation,
                        'workers_per_task':{'before':previous_workers,'after':workers},
                        'cuda_mps':{'before':previous_mps,'after':cfg['runtime']['cuda_mps']},
                        'deployment':{'before':previous_deployment,'after':cfg['deployment']},
                        'frozen_config_sha256':saved_cfg['config_sha256'],
                        'current_source_config_sha256':cfg['config_sha256']})+'\n')
            # Hardware placement belongs to this invocation. Preserve the frozen
            # experiment and seed identities while applying the requested allocation.
            # Keep the frozen method/task protocol, while applying the current
            # runtime placement and service endpoints. These are deployment
            # infrastructure and may move between nodes during a resume.
            cfg=saved_cfg | {
                # Preserve the frozen task identities while applying repaired
                # task files, seed manifests and success predicates.
                'selected_tasks': current_config['selected_tasks'],
                'runtime': saved_cfg['runtime'] | {
                    'gpu_groups': gpu_groups,
                    'workers_per_task': workers,
                    'cuda_mps': current_config['runtime']['cuda_mps'],
                    'reserved_gpu_ids': current_config['runtime'].get('reserved_gpu_ids',
                                                                       saved_cfg['runtime'].get('reserved_gpu_ids', [])),
                },
                'model': saved_cfg['model'] | {
                    'endpoints': current_config['model']['endpoints'],
                    'time_budget': saved_cfg['model'].get('time_budget'),
                },
                'services': current_config['services'],
                'deployment': current_config['deployment'],
                'source_sha256': current_config['source_sha256'],
                'execution_tools': current_config['execution_tools'],
            }
        else:write_json(frozen,cfg)
        # Preserve the original experiment config; a resume records its actual
        # repaired sources/placement without rewriting that historical file.
        effective_resolved=root/'invocations'/str(time.time_ns())/'resolved.json' if args.resume else frozen
        if args.resume:write_json(effective_resolved,cfg)
        invocation_started=time.time()
        started_at=json.loads((root/'run.json').read_text())['started_at'] if args.resume else invocation_started
        record={'architecture':args.architecture,'config_sha256':cfg['config_sha256'],'status':'running',
                'current_source_config_sha256':current_config['config_sha256'],
                'source_sha256':current_config['source_sha256'],
                'source_manifest_sha256':source_manifest_sha256(current_config),
                'execution_tools':cfg['execution_tools'],
                'deployment':cfg['deployment'],
                'started_at':started_at,'invocation_started_at':invocation_started,'pid':os.getpid(),
                'gpu_groups':cfg['runtime']['gpu_groups'],'workers_per_task':cfg['runtime']['workers_per_task'],
                'cuda_mps':cfg['runtime']['cuda_mps']}
        from robolab.benchmark.model_runtime import model_route
        record['model_route']=model_route(cfg['model'])
        record['resolved_config']=str(effective_resolved)
        record['process_start_ticks']=process_start_ticks(os.getpid())
        if args.concurrent_with:
            record['concurrent_with'] = str(args.concurrent_with.resolve())
        write_json(root/'run.json',record)
        with (root/'invocations.jsonl').open('a') as history:
            history.write(json.dumps(record, sort_keys=True)+'\n')
        try:
            with ExitStack() as cleanup:
                env=environment(cfg,root)
                import tempfile
                cleanup.callback(setattr, tempfile, 'tempdir', tempfile.tempdir)
                if cfg.get('series'):
                    env['ROBOLAB_SERIES_PRIVATE']=str(root/'private_evidence')
                prepare_storage(env)
                members=[{'base_url':u,'model':cfg['model']['name']} for u in cfg['model']['endpoints']]
                listener_path=root/'model-pool-listener.json'
                listener=json.loads(listener_path.read_text()) if listener_path.exists() else {}
                server=make_server(ModelPools({'benchmark':members},cfg['model'].get('max_inflight_per_backend')),
                                   int(listener.get('port',0)),root/'model-pool-events.jsonl')
                cleanup.enter_context(cleanup_on_exit(server.server_close))
                write_json(listener_path,{'port':server.server_address[1]})
                thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                cleanup.enter_context(cleanup_on_exit(lambda:thread.join(timeout=5)))
                cleanup.enter_context(cleanup_on_exit(server.shutdown))
                env['DSH_MODEL_POOL_URL']=f'http://127.0.0.1:{server.server_address[1]}'
                previous=dict(os.environ)
                cleanup.callback(os.environ.update, previous)
                cleanup.callback(os.environ.clear)
                os.environ.clear();os.environ.update(env)
                campaign=None
                stopping = False
                def terminate(signum,frame):
                    nonlocal stopping
                    if stopping:
                        return  # Repeated stop must not interrupt durable cleanup.
                    stopping = True
                    if campaign is not None: campaign.cancel()
                    raise KeyboardInterrupt(f'signal {signum}')
                for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                    cleanup.callback(signal.signal, sig, signal.signal(sig, terminate))
                if args.architecture=='capx':rc=run_capx(cfg,root,args.resume)
                else:
                    from robolab.benchmark.model_runtime import close_model_runtimes
                    from robolab.benchmark.aspire_execution import _close_resident_executors
                    with ExitStack() as owned:
                        mps=MpsPool(selected_runtime_gpu_ids(cfg),root/'mps',
                                    enabled=cfg['runtime']['cuda_mps'])
                        owned.enter_context(cleanup_on_exit(mps.close))
                        owned.enter_context(cleanup_on_exit(_close_resident_executors))
                        owned.enter_context(cleanup_on_exit(lambda:close_model_runtimes(cfg["model"])))
                        os.environ.update(mps.environment(dict(os.environ)))
                        if args.architecture == 'ours':
                            from policies.ours.campaign import OursCampaign
                            campaign=OursCampaign(cfg,root/'ours',resume=args.resume)
                        else:
                            from robolab.benchmark.aspire import AspireCampaign, AspireTransfer
                            campaign=(AspireTransfer if args.architecture == 'aspire-transfer' else AspireCampaign)(cfg,root/'aspire')
                            if args.phases is not None:
                                allowed = set(campaign.phases)
                                requested = tuple(args.phases)
                                if len(set(requested)) != len(requested) or not set(requested) <= allowed:
                                    raise ValueError(f'phases {requested} are incompatible with {campaign.phases}')
                                campaign.phases = requested
                        rc=campaign.run(task_ids=args.resume_tasks) if args.resume_tasks else campaign.run()
            record.update(status='complete' if rc==0 else 'failed',returncode=rc)
            return rc
        except BaseException as exc:
            record.update(status='interrupted' if isinstance(exc,KeyboardInterrupt) else 'failed',error=str(exc));raise
        finally:
            record['finished_at']=time.time()
            record['invocation_wall_seconds']=record['finished_at']-record['invocation_started_at']
            record['wall_seconds_including_resume_gaps']=record['finished_at']-record['started_at']
            write_json(root/'run.json',record)
            with (root/'invocations.jsonl').open('a') as history:
                history.write(json.dumps(record, sort_keys=True)+'\n')

if __name__=='__main__':raise SystemExit(main())

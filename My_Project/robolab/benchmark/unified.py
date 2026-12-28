"""Canonical configuration resolved for both Lift2 benchmark architectures."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
FROZEN_CAMERAS = ('head_camera', 'left_wrist_camera', 'right_wrist_camera')


def source_manifest_sha256(config):
    return hashlib.sha256(json.dumps(config['source_sha256'], sort_keys=True).encode()).hexdigest()


def physical_gpu_ids(runtime):
    return [gpu for group in runtime['gpu_groups'] for gpu in group]


def worker_gpu_ids(runtime, group):
    """One fixed physical GPU per worker; a group belongs to one task."""
    return [gpu for gpu in group for _ in range(runtime['workers_per_task'] // len(group))]


def verify_current_tasks(tasks):
    """Official task aliases and evaluation subsets must select the active task release."""
    official = []
    for name in ("single_skill_tasks", "combo_tasks", "frozen_tasks"):
        official.extend(yaml.safe_load((ROOT / f"configs/benchmark/{name}.yaml").read_text())["tasks"])
    for task in tasks:
        ids = {task["task_id"], task.get("source_task_id")}
        task_file = (ROOT / task["task_file"]).resolve()
        for entry in official:
            if entry["task_id"] not in ids and (ROOT / entry["task_file"]).resolve() != task_file:
                continue
            stale_paths = any((ROOT / task[key]).resolve() != (ROOT / entry[key]).resolve()
                              for key in ("task_file", "seed_file", "scene_usd"))
            stale_thresholds = any(
                task.get("thresholds", {}).get(key) != value for key, value in entry.get("thresholds", {}).items()
            )
            if stale_paths or stale_thresholds:
                raise ValueError("selected task differs from active benchmark catalog: " + task["task_id"])


def verify_seed_partitions(task, seeds):
    """Allow evaluation subsets, but never use a seed from another split."""
    rows = json.loads((ROOT / task['seed_file']).read_text())['seeds']
    if 'frozen_tasks' in Path(task['task_file']).parts:
        expected = [(seed, 'evaluation') for seed in range(25, 49)]
        if [(row['seed_id'], row.get('partition')) for row in rows] != expected:
            raise ValueError(f"{task['task_id']}: expected exactly evaluation seeds 25 through 48")
    if not any('partition' in row for row in rows):
        return  # Legacy, unpartitioned catalogs.
    actual = {row['seed_id']: row['partition'] for row in rows}
    if len(actual) != len(rows):
        raise ValueError(f"{task['task_id']}: duplicate seed in manifest")
    for split, ids in seeds.items():
        for seed in ids:
            if actual.get(seed) != split:
                raise ValueError(f"{task['task_id']}: seed {seed} does not belong to {split}")


def _capx_defaults():
    return yaml.safe_load((ROOT / 'configs/benchmark/default.yaml').read_text())['capx']


def capx_protocol(task_file=None):
    """Resolve the same per-task protocol for the controller and each worker."""
    protocol = _capx_defaults()
    frozen = protocol.pop('frozen')
    parts = Path(task_file).parts if task_file else ()
    if 'frozen_tasks' in parts:
        protocol.update(frozen)
        samples, synthesis, cameras = 1, False, list(FROZEN_CAMERAS)
    else:
        samples, synthesis, cameras = 9, True, []
    if 'combo_skill_tasks' in parts or 'frozen_tasks' in parts:
        protocol['trial_timeout_seconds'] = protocol['composed_skill_trial_timeout_seconds']
    if (protocol['parallel_samples'] != samples or protocol['synthesis'] is not synthesis
            or protocol['visual_feedback'] is not bool(cameras)
            or protocol['feedback_cameras'] != cameras
            or protocol['image_differencing'] is not (not cameras)):
        raise ValueError('Invalid CaP-X sampling or image feedback settings for this task')
    return protocol


def capx_request_seconds():
    """Maximum silence between model events in CAP-X, including synthesis."""
    if os.environ.get('CAPX_BOUNDED_ROUNDS') != '1':
        return 200
    return int(os.environ['CAPX_MODEL_REQUEST_TIMEOUT_SECONDS'])


def capx_trial_environment(protocol):
    return dict(
        ENSEMBLE_MODE='single' if protocol['synthesis'] else 'off',
        CAPX_IMAGE_MODE='direct' if protocol['visual_feedback'] else 'difference',
        CAPX_FEEDBACK_CAMERAS=','.join(protocol['feedback_cameras']),
        CAPX_TRIAL_TIMEOUT_SECONDS=str(protocol['trial_timeout_seconds']),
        CAPX_MODEL_REQUEST_TIMEOUT_SECONDS=str(protocol['model_request_seconds']),
        CAPX_SYNTHESIS_TIMEOUT_SECONDS=str(protocol['model_request_seconds']),
        CAPX_MAX_TRIAL_ATTEMPTS=str(protocol['trial_attempts']),
        CAPX_BOUNDED_ROUNDS='1',
        CAPX_MAX_CODE_ROUNDS=str(protocol['max_rounds']),
    )


def resolve(config_path, architecture, *, tasks=None, gpus=None, mode=None, skill_library=None,
            evaluation_seeds=None, workers_per_task=None):
    from dotenv import load_dotenv
    from robolab.benchmark.model_runtime import resolve_model
    load_dotenv(ROOT / ".env", override=False)
    config = yaml.safe_load(Path(config_path).read_text())
    if architecture == 'capx':
        # Deployment presets choose workers, model and tasks, never the trial protocol.
        protocol = _capx_defaults()
        if 'capx' in config and config['capx'] != protocol:
            raise ValueError('CAP-X trial settings must match configs/benchmark/default.yaml')
        config['capx'] = protocol
    config["model"] = resolve_model(config["model"])
    required = {'schema_version','tasks','runtime','model','services','deployment'}
    required |= {'aspire'} if architecture in ('aspire', 'aspire-transfer') else {'capx'} if architecture == 'capx' else set()
    if not required <= set(config) or set(config) - required - {'ours', 'aspire', 'capx', 'initial_skills'} or config['schema_version'] != 1:
        raise ValueError('unsupported benchmark configuration schema')
    catalog = yaml.safe_load((ROOT/config['tasks']).read_text())
    evaluation_only = catalog.get('evaluation_only', False)
    if evaluation_only and architecture not in ('capx', 'aspire-transfer'):
        raise ValueError('Evaluation-only tasks require capx or aspire-transfer, without development or selection')
    config = copy.deepcopy(config)
    if config['model']['provider'] == 'deepseek_harness':
        config['deployment']['dsh'] = str(ROOT / config['deployment']['dsh'])
    runtime, model = config['runtime'], config['model']
    runtime.setdefault('navigation_cache_seed_dir', '/data-training/lyt/outputs/navigation_cache_v5_combo_20261221')
    if not isinstance(runtime['navigation_cache_seed_dir'], str) or not runtime['navigation_cache_seed_dir'].strip():
        raise ValueError('A published navigation_cache_seed_dir is required')
    if architecture not in ('aspire','aspire-transfer','capx','ours'): raise ValueError('unknown architecture')
    if architecture != 'ours':
        config.pop('ours', None)
    else:
        config.pop('aspire', None)
        config.pop('capx', None)
    available = {t['task_id']:t for t in catalog['tasks']}
    ids = list(available) if tasks is None else tasks
    if not ids or len(ids)!=len(set(ids)) or set(ids)-available.keys(): raise ValueError('unknown/duplicate/empty task selection')
    selected = [copy.deepcopy(available[t]) for t in ids]
    verify_current_tasks(selected)
    if architecture == 'capx':
        config['capx'] = capx_protocol(selected[0]['task_file'])
    if mode is not None: runtime['evaluation_mode'] = mode
    if gpus is not None:
        runtime['gpu_groups'] = [list(group) for group in gpus]
    if workers_per_task is not None:
        runtime['workers_per_task'] = workers_per_task
    groups = runtime['gpu_groups']
    if not groups or any(not isinstance(group, list) or not group for group in groups):
        raise ValueError('gpu_groups must contain nonempty GPU lists')
    devices = physical_gpu_ids(runtime)
    if not devices or len(set(devices))!=len(devices) or any(type(g)!=int or g<0 for g in devices): raise ValueError('invalid GPU selection')
    if gpus is not None:
        runtime['reserved_gpu_ids'] = [g for g in runtime['reserved_gpu_ids'] if g not in set(devices)]
    if set(devices)&set(runtime['reserved_gpu_ids']): raise ValueError('selected GPU is reserved')
    if runtime['evaluation_mode'] not in ('fast','diagnostic','full') or not all(type(runtime[k]) is bool for k in ['record_video','record_agent_evidence']):
        raise ValueError('benchmark requires a supported mode and boolean recording flags')
    if architecture != 'capx' and not runtime['record_agent_evidence']:
        raise ValueError('ASPIRE and Ours consume agent evidence during development')
    if type(runtime.get('cuda_mps')) is not bool:
        raise ValueError('cuda_mps must be a boolean')
    workers = runtime['workers_per_task']
    if type(workers) is not int or not 1 <= workers <= 8 or any(workers % len(group) for group in groups):
        raise ValueError('workers_per_task must be 1..8 and divide evenly across each GPU group')
    if model['provider'] not in ('deepseek_harness', 'codex_cli'):
        raise ValueError('unsupported configured model provider')
    if not model['name'] or not model['endpoints'] or len(set(model['endpoints'])) != len(model['endpoints']):
        raise ValueError('model and distinct endpoints are required')
    if not 0 < model['max_tokens'] < model['context_window']:
        raise ValueError('model token capacities are inconsistent')
    if model['provider'] == 'deepseek_harness':
        if type(model['thinking_budget']) is not int or not 0 <= model['thinking_budget'] < model['max_tokens']:
            raise ValueError('invalid Qwen thinking budget')
    elif model.get('delivery_mode') != 'progressive' or model['name'] != 'deepseek-flash':
        raise ValueError('Codex DeepSeek Benchmark requires progressive delivery and the image-capable deepseek-flash model')
    if model['provider'] == 'codex_cli':
        if (type(model.get('use_environment_proxy')) is not bool
                or not isinstance(model.get('api_key_env'), str) or not model['api_key_env'].isidentifier()
                or not isinstance(model.get('executable'), str) or not model['executable']):
            raise ValueError('Codex profile requires an executable, API key variable name and boolean proxy selection')
    if type(model['session_affinity']) is not bool:
        raise ValueError('session_affinity must be a boolean')
    temperature = model.get('temperature', 1.0)
    if type(temperature) not in (int, float) or not math.isfinite(temperature) or not 0 <= temperature <= 2:
        raise ValueError('model.temperature must be finite and within [0, 2]')
    if (model.get('max_inflight_per_backend') is not None
            and (type(model['max_inflight_per_backend']) is not int
                 or model['max_inflight_per_backend'] < 1)):
        raise ValueError('model concurrency must be a positive integer or null (unlimited)')
    from robolab.benchmark.model_policy import model_request_policy
    model_request_policy(model)
    if architecture in ('aspire', 'aspire-transfer'):
        method = config['aspire']
        if architecture == 'aspire' and method.setdefault('independent_fix', True) is not True:
            raise ValueError('ASPIRE requires independent_fix: true')
        if workers < 4:
            raise ValueError('ASPIRE requires at least four seed workers per task')
        if (method['fix_rounds'], method['candidates'], method['generations']) != (2, 8, 5):
            raise ValueError('confirmed ASPIRE protocol is two shared Fix rounds, eight candidates, five generations')
        if method['agent_timeout_seconds'] is not None or method['request_timeout_seconds'] is not None:
            raise ValueError('ASPIRE must use the shared model time policy, not method-specific timeouts')
    elif architecture == 'ours':
        from policies.ours.tool_pool.config import resolve_config
        if any(workers // len(group) > 6 for group in groups):
            raise ValueError('Ours supports at most six native workers per GPU')
        config['ours'] = resolve_config(config.get('ours', {}), catalog['seeds']['development'])
        width = min(len(selected), config['ours']['task_batch_size'])
        if len(groups) < width:
            raise ValueError(f'Ours batch requires {width} distinct GPU groups, got {len(groups)}')
        order = config['ours']['development_task_order']
        if order and set(order) != set(ids):
            raise ValueError('Ours development order must identify every selected task exactly once')
    else:
        replicas = config['services'].get('contact_graspnet_replicas', [])
        if (not isinstance(replicas, list) or any(not isinstance(url, str)
                or not url.startswith(('http://', 'https://')) for url in replicas)
                or len(set([config['services']['contact_graspnet'], *replicas])) != 1 + len(replicas)):
            raise ValueError('Expected distinct Contact-GraspNet replica URLs')
        capx = config['capx']
        if capx['trial_attempts'] != 1 or not 1 <= capx['max_rounds'] <= 10:
            raise ValueError('invalid CAP-X round configuration')
        trial_timeout = capx.get('trial_timeout_seconds')
        if type(trial_timeout) is not int or trial_timeout < 1:
            raise ValueError('capx.trial_timeout_seconds must be a positive integer')
        if capx.get('model_request_seconds') != 200:
            raise ValueError('CAP-X model_request_seconds must be 200 seconds')
    # Frozen seed manifests publish all 24 held-out scenes. A formal replay
    # may select an ordered subset without changing the trial protocol.
    seeds = copy.deepcopy(catalog['seeds'])
    if evaluation_seeds is not None:
        if architecture != 'capx' or not evaluation_only:
            raise ValueError('evaluation_seeds is only supported for frozen CAP-X catalogs')
        selected_seeds = list(evaluation_seeds)
        if (not selected_seeds or selected_seeds != sorted(set(selected_seeds))
                or any(type(seed) is not int for seed in selected_seeds)
                or not set(selected_seeds) <= set(seeds['evaluation'])):
            raise ValueError('evaluation_seeds must be an ordered subset of the frozen evaluation seeds')
        seeds['evaluation'] = selected_seeds
    flat=[s for v in seeds.values() for s in v]
    if len(flat)!=len(set(flat)) or set(seeds)!={'development','validation','evaluation'}: raise ValueError('seed partitions must be disjoint')
    if evaluation_only:
        if seeds['development'] or seeds['validation'] or not seeds['evaluation']:
            raise ValueError('Evaluation-only catalogs require an exclusive evaluation partition')
        if any(t['tier'] != 'final_task' for t in selected):
            raise ValueError('Evaluation-only catalogs require final tasks')
    elif any(not v for v in seeds.values()):
        raise ValueError('invalid seeds')
    if any(type(s)!=int or s<1 for s in flat):
        raise ValueError('invalid seeds')
    if any('frozen_tasks' in Path(t['task_file']).parts for t in selected):
        if (not evaluation_only or not seeds['evaluation']
                or not set(seeds['evaluation']) <= set(range(25, 49))):
            raise ValueError('Frozen requires held-out evaluation seeds from 25 through 48')
    for task in selected:
        for key in ['task_file','scene_usd','seed_file']:
            if not (ROOT/task[key]).is_file(): raise FileNotFoundError(task[key])
        verify_seed_partitions(task, seeds)
        if task['tier'] not in runtime['execution_seconds']: raise ValueError('unknown task tier')
    if 'capx_frozen_half' in runtime:
        raise ValueError('Remove capx_frozen_half: Frozen requires all 24 evaluation seeds (25–48)')
    config.update(architecture=architecture, selected_tasks=selected, seeds=seeds)
    config['task_assets']={t['task_id']:{k:hashlib.sha256((ROOT/t[k]).read_bytes()).hexdigest() for k in ['task_file','seed_file']} for t in selected}
    sources = ['robolab/benchmark/model_runtime.py', 'robolab/benchmark/model_policy.py',
               'robolab/tasks/benchmark_geometry.py',
               'robolab/benchmark/model_completion.py', 'scripts/benchmark.py', 'robolab/benchmark/unified.py',
               *(['configs/models/' + model['profile'] + '.yaml'] if model.get('profile') else [])]
    # Shared runtime provenance has the same coverage in every architecture.
    # In particular Cap-X must fingerprint the code it actually calls, too.
    for directory in ('robolab/benchmark', 'robolab/agent_tools', 'robolab/core',
                      'robolab/services', 'robolab/robots', 'robolab/eval',
                      'robolab/registrations', 'robolab/tasks/single_skill_tasks',
                      'robolab/tasks/combo_skill_tasks'):
        sources.extend(str(path.relative_to(ROOT)) for path in sorted((ROOT / directory).rglob('*.py')))
    if evaluation_only:
        sources.extend(str(p.relative_to(ROOT)) for p in (ROOT/'robolab/tasks/frozen_tasks').glob('*.py'))
        sources.extend([config['tasks'], 'configs/frozen_scene_assets.json', 'configs/benchmark/frozen_seed_pipeline.json'])
    sources += ['configs/agent_tools/contracts/lift2_tool_contract.json',
                'configs/agent_tools/lift2_curobo.yaml',
                config['services']['config'],
                'policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml',
                'assets/extwin/dining table001/model_board.usd',
                'assets/robots/ARX-lift2/curobo/robot.yaml',
                'assets/robots/ARX-lift2/urdf/lift2.urdf']
    if architecture == 'capx':
        sources.extend(('policies/capx_family/lift2_capx.yaml', 'scripts/run_evaluation.sh',
                        'scripts/evaluate.py', 'scripts/capx/run_capx_qwen_pilot_parallel.py'))
        for directory in ('policies/capx_family', 'policies/cap-x/capx'):
            sources.extend(str(path.relative_to(ROOT)) for path in sorted((ROOT / directory).rglob('*'))
                           if path.is_file() and path.suffix in {'.py', '.yaml', '.md'})
    if architecture in ('aspire', 'aspire-transfer'):
        sources += ['robolab/benchmark/aspire.py', 'robolab/benchmark/aspire_execution.py',
                    'robolab/benchmark/aspire_workspace.py', 'robolab/benchmark/agent_session.py',
                    'robolab/benchmark/aspire_reports.py',
                    'policies/ASPIRE/aspire/sim/scripts/libero/analyze_evosearch_traces.py',
                    'policies/ASPIRE/aspire/sim/scripts/lift2/run_frozen_program.py',
                    'policies/aspire_family/persistent_evaluate.py',
                    'policies/aspire_family/evaluate.py']
        sources += [str(path.relative_to(ROOT)) for path in sorted(
            (ROOT / 'policies/ASPIRE/aspire/sim/.claude/lift2').rglob('*.md'))]
    if architecture in ('aspire', 'aspire-transfer'):
        for directory in ('robolab/benchmark', 'robolab/agent_tools', 'robolab/core', 'robolab/services', 'robolab/robots',
                          'robolab/eval', 'robolab/registrations', 'policies/aspire_family',
                          'policies/ASPIRE/aspire/sim/cap', 'policies/ASPIRE/aspire/sim/scripts/lift2'):
            sources.extend(str(path.relative_to(ROOT)) for path in sorted((ROOT / directory).rglob('*.py')))
        sources.append('configs/agent_tools/contracts/lift2_tool_contract.json')
    sources = sorted(set(sources))
    if architecture == 'ours':
        sources.extend('robolab/benchmark/' + name + '.py' for name in (
            'model_job', 'process_job', 'budget_handle', 'stage_clock',
            'fix_import', 'evaluation_selection'))
        for directory in ('policies/ours', 'policies/ours_family'):
            sources.extend(str(p.relative_to(ROOT)) for p in sorted((ROOT / directory).rglob('*'))
                           if p.is_file() and p.suffix in {'.py', '.md', '.yaml', '.json'})
        sources += ['robolab/benchmark/aspire_execution.py', 'robolab/benchmark/aspire_workspace.py',
                    'robolab/benchmark/readonly_evidence.py', 'robolab/benchmark/landlock_exec.py',
                    'robolab/benchmark/policy_execution.py', 'policies/aspire_family/evaluate.py',
                    'policies/aspire_family/persistent_evaluate.py',
                    'robolab/benchmark/aspire_reports.py', 'robolab/eval/benchmark_results.py',
                    'configs/agent_tools/contracts/lift2_tool_contract.json']
        for directory in ('robolab/agent_tools', 'robolab/core', 'robolab/services', 'robolab/robots', 'robolab/tasks','robolab/eval','robolab/registrations',
                          'policies/ASPIRE/aspire/sim/cap'):
            sources.extend(str(p.relative_to(ROOT)) for p in sorted((ROOT / directory).rglob('*.py')))
    config['execution_tools'] = {'backend': 'harness-native-v1' if model['provider'] == 'deepseek_harness'
                                 else 'shared-workspace-v1'}
    # Recursive shared directories must not re-introduce another method's
    # coordinator or an unselected backend's installation files.
    sources = [name for name in sources if not (
        (name.startswith('robolab/benchmark/capx') and architecture != 'capx') or
        (name == 'robolab/benchmark/aspire.py' and architecture not in ('aspire','aspire-transfer')))]
    from .model_runtime import backend_sources
    sources = backend_sources(model, config['deployment'], sources)
    sources += ['robolab/benchmark/storage.py', 'robolab/constants.py']
    config['source_sha256'] = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sorted(set(sources))}
    if skill_library is None and architecture in ('aspire', 'aspire-transfer'):
        skill_library = config.get('initial_skills')
    if skill_library is not None:
        source = Path(skill_library).resolve(strict=True)
        if not source.is_dir(): raise ValueError('skill_library must be a directory')
        config['initial_skills'] = str(source)
        config['initial_skill_hashes'] = {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(source.rglob('*')) if p.is_file()}
        if not config['initial_skill_hashes']:
            raise ValueError('Initial skill library is empty')
    rehash(config)
    return config


def rehash(config):
    config.pop('config_sha256',None)
    config['config_sha256']=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()


def environment(config, output):
    """Resolve launch parameters once; method parameters never travel via hidden modes."""
    env = dict(os.environ)
    for private_key in ('ROBOLAB_TRIAL_RECEIPT','ROBOLAB_SERIES_PRIVATE'):
        env.pop(private_key,None)
    if config.get('series'):
        env['ROBOLAB_SERIES_PRIVATE']=str(Path(output)/'private_evidence')
    from robolab.eval.runtime_setup import NUMERIC_ENVIRONMENT
    env.update(NUMERIC_ENVIRONMENT)
    # Canonical campaigns use the versioned robot configuration. A previous
    # manual/debug shell must not silently alter actuator gains, velocity
    # limits or the robot URDF for only one architecture.
    for key in tuple(env):
        if key.startswith('ROBOLAB_LIFT2_'):
            env.pop(key)
    # The controller, model pool and forwarded perception services communicate
    # on loopback. A shell's HTTP proxy must not intercept those connections.
    bypass = ','.join(dict.fromkeys(filter(None, [
        *env.get('NO_PROXY', '').split(','), *env.get('no_proxy', '').split(','),
        'localhost', '127.0.0.1', '::1'])))
    env.update(NO_PROXY=bypass, no_proxy=bypass)
    m, s, d = config['model'], config['services'], config['deployment']
    env.update(BENCHMARK_MODEL_CONFIG=json.dumps(m), ROBOLAB_BENCHMARK_ENTRY='1',
        ROBOLAB_BENCHMARK_EVALUATION_MODE=config['runtime']['evaluation_mode'],
        PYTHONPATH=f'{ROOT}/policies/ASPIRE:{ROOT}', PYTHONUNBUFFERED='1', ROBOLAB_ENV_LOADED='1',
        PATH=(d['node_bin']+os.pathsep if d.get('node_bin') else '')+env.get('PATH',''),
        ASPIRE_AGENT_PROVIDER=m['provider'], ASPIRE_OPENAI_BASE_URL=m['endpoints'][0],
        GPT_MODEL=m['name'], GPT_SERVER_URL=m['endpoints'][0],
        HARNESS_MODEL_POLICY=json.dumps({k: m[k] for k in ('time_budget', 'closeout_thinking_token_budget', 'delivery_mode') if k in m}),
        ASPIRE_OPENAI_API_KEY=env.get('ASPIRE_OPENAI_API_KEY','local'),
        DSH_MODEL_POOL_NAME='benchmark',
        DSH_POOL_AFFINITY='1' if m.get('session_affinity', False) else '0',
        DSH_QUEUE_TIMEOUT_SECONDS=str(m['queue_wait_seconds']),
        SAM3_BASE_URL=s['sam3'], CONTACT_GRASPNET_BASE_URL=s['contact_graspnet'], MOLMO_BASE_URL=s['molmo'],
        ROBOLAB_MOTION_CAMERA_PERIOD_S='0.4',
        OMNI_KIT_ACCEPT_EULA='YES', ACCEPT_EULA='Y', PRIVACY_CONSENT='Y')
    from .model_runtime import backend_environment
    env.update(backend_environment(m,d))
    if (m['provider'] == 'deepseek_harness' and config['architecture'] in ('aspire', 'aspire-transfer', 'ours')
            and m.get('delivery_mode', 'legacy') == 'progressive'):
        # One source of truth for both methods; old diagnostic shell variables
        # must not silently alter memory, persona placement or sampling.
        env.update(DSH_BUDGET_GUIDANCE_MODE='stage_events',
            DSH_WORKSPACE_INSTRUCTION_CHANNEL='system',
            DSH_NORMALIZE_TOKENIZER_REASONING='1', DSH_QWEN_PRESERVE_THINKING='1',
            DSH_RESEARCH_TEMPERATURE=str(m.get('temperature', 1.0)))
    if config['architecture'] == 'capx':
        # A formal experiment must not inherit replay, per-round deadlines,
        # output paths or instance selection from an earlier diagnostic run.
        for key in ('CAPX_REPLAY_SOURCE', 'CAPX_ROUND_DEADLINE_EPOCH', 'CAPX_ACTIVE_BUDGET_FILE',
                    'CAPX_MODEL_ROOT', 'CAPX_STAGE_STATUS', 'CAPX_HARNESS_TEMPERATURE', 'INSTANCE_IDS'):
            env.pop(key, None)
        env.update(capx_trial_environment(config['capx']))
        env.update(ROBOLAB_EVAL_PYTHON=d['python'], QWEN_MAX_TOKENS=str(m['max_tokens']))
        env.update(RECORD_VIDEO=str(config['runtime']['record_video']).lower(),
                   RECORD_AGENT_EVIDENCE=str(config['runtime']['record_agent_evidence']).lower())
        env.update(CAPX_AGENT_PROVIDER=m['provider'], CAPX_QWEN_REASONING_EFFORT=m['reasoning_effort'],
            CAPX_QWEN_ENABLE_THINKING='true', CAPX_QWEN_THINKING_BUDGET=str(m.get('thinking_budget', 0)),
            CAPX_EXCLUDE_ADMISSION_WAIT='1')
    from robolab.benchmark.storage import storage_environment
    env.update(storage_environment(output))
    seed_path = Path(config['runtime']['navigation_cache_seed_dir']).expanduser()
    env['LYT_NAVIGATION_MAP_CACHE_SEED_DIR'] = str(
        (seed_path if seed_path.is_absolute() else ROOT / seed_path).resolve())
    return env

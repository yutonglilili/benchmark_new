"""Canonical configuration resolved for both Lift2 benchmark architectures."""
import copy
import hashlib
import json
import os
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]


def resolve(config_path, architecture, *, tasks=None, gpus=None, mode=None):
    config = yaml.safe_load(Path(config_path).read_text())
    if set(config) != {'schema_version','tasks','runtime','model','services','deployment','aspire','capx'} or config['schema_version'] != 1:
        raise ValueError('unsupported benchmark configuration schema')
    catalog = yaml.safe_load((ROOT/config['tasks']).read_text())
    config = copy.deepcopy(config)
    runtime, model = config['runtime'], config['model']
    if architecture not in ('aspire','capx'): raise ValueError('unknown architecture')
    available = {t['task_id']:t for t in catalog['tasks']}
    ids = list(available) if tasks is None else tasks
    if not ids or len(ids)!=len(set(ids)) or set(ids)-available.keys(): raise ValueError('unknown/duplicate/empty task selection')
    selected = [copy.deepcopy(available[t]) for t in ids]
    if mode is not None: runtime['evaluation_mode'] = mode
    runtime['gpu_ids'] = list(gpus if gpus is not None else runtime['gpu_ids'])
    devices = runtime['gpu_ids']
    if not devices or len(set(devices))!=len(devices) or any(type(g)!=int or g<0 for g in devices): raise ValueError('invalid GPU selection')
    if set(devices)&set(runtime['reserved_gpu_ids']): raise ValueError('selected GPU is reserved for perception services')
    if runtime['evaluation_mode'] not in ('fast','diagnostic','full') or not all(runtime[k] is True for k in ['record_video','record_agent_evidence','cuda_mps']):
        raise ValueError('benchmark requires a supported mode, key videos, evidence and MPS')
    if not 1<=runtime['workers_per_gpu']<=8: raise ValueError('workers_per_gpu must be 1..8')
    tasks_per_gpu = config['aspire'].get('tasks_per_gpu', 1)
    if type(tasks_per_gpu) is not int or not 1 <= tasks_per_gpu <= runtime['workers_per_gpu'] or runtime['workers_per_gpu'] % tasks_per_gpu:
        raise ValueError('aspire.tasks_per_gpu must divide workers_per_gpu')
    if model['provider']!='deepseek_harness' or not 1<=len(model['endpoints'])<=8 or len(set(model['endpoints']))!=len(model['endpoints']):
        raise ValueError('benchmark requires 1..8 distinct Qwen Harness endpoints')
    if model['name']!='Qwen3.8-27B-FP8' or model['reasoning_effort'] not in ['medium','low']: raise ValueError('invalid Qwen model/effort')
    if not 1<=model['thinking_budget']<model['max_tokens']<=20480: raise ValueError('invalid model token budget')
    if not 0<model['request_seconds']<=600 or not 1<=model['max_inflight_per_backend']<=32: raise ValueError('invalid model request limits')
    if model['finalize_fraction'] != 0.1: raise ValueError('formal finalization reserve must be 10%')
    if not 1 <= model['queue_wait_seconds'] <= 900: raise ValueError('invalid admission watchdog')
    if not 1 <= config['capx']['initial_generation_seconds'] <= config['capx']['generation_seconds']: raise ValueError('invalid CAP-X generation budgets')
    if not 1 <= config['aspire']['candidate_batch_watchdog_factor'] <= 4: raise ValueError('invalid candidate watchdog factor')
    if not 1 <= config['aspire']['exploration_execution_seconds'] <= 300: raise ValueError('invalid exploration execution limit')
    if config['capx']['trial_attempts']!=1 or not 1<=config['capx']['max_rounds']<=10: raise ValueError('CAP-X must use one continuous trial, at most ten rounds')
    if config['capx']['parallel_samples']!=9 or config['capx']['synthesis'] is not True or config['capx']['image_differencing'] is not True: raise ValueError('unsupported CAP-X method profile')
    seeds=catalog['seeds']; flat=[s for v in seeds.values() for s in v]
    if len(flat)!=len(set(flat)) or set(seeds)!={'development','validation','evaluation'}: raise ValueError('seed partitions must be disjoint')
    if any(not v or any(type(s)!=int or s<1 for s in v) for v in seeds.values()): raise ValueError('invalid seeds')
    for task in selected:
        for key in ['task_file','scene_usd','seed_file']:
            if not (ROOT/task[key]).is_file(): raise FileNotFoundError(task[key])
        if task['tier'] not in runtime['execution_seconds']: raise ValueError('unknown task tier')
    # An ASPIRE wave shares a replay execution limit. Mixed tiers must be
    # scheduled as separate runs so the selected task's limit never changes.
    if len({t['tier'] for t in selected})!=1: raise ValueError('select one task tier per run')
    config.update(architecture=architecture, selected_tasks=selected, seeds=seeds)
    config['task_assets']={t['task_id']:{k:hashlib.sha256((ROOT/t[k]).read_bytes()).hexdigest() for k in ['task_file','seed_file']} for t in selected}
    sources = [
        'scripts/benchmark.py','robolab/benchmark/unified.py','robolab/benchmark/cuda_mps.py',
        'robolab/benchmark/active_budget.py','robolab/benchmark/capx_round_budget.py','policies/cap-x/capx/envs/bounded_trial.py',
        'policies/cap-x/capx/llm/client.py',
        'robolab/core/runtime/isaac_lift2.py','robolab/core/capabilities/lift2.py',
        'robolab/core/sensors/contact_sensor_utils.py','robolab/eval/tool_session.py',
        'robolab/benchmark/harness_completion.py','robolab/benchmark/deepseek_harness_agent.py',
        'robolab/benchmark/harness_runtime.mjs','robolab/benchmark/harness_transport.mjs',
        'robolab/benchmark/harness_model_pool.py',
        'scripts/run_aspire_campaign.py','scripts/run_aspire_wave_campaign.py',
        'scripts/run_aspire_parallel_campaign.py','scripts/run_aspire_rolling_campaign.py',
        'robolab/benchmark/aspire_wave_manifest.py',
        'robolab/benchmark/campaign_manifest.py',
    ]
    config['source_sha256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in sources}
    config['config_sha256']=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    return config


def environment(config, output):
    # Legacy run overrides must not silently change a resolved experiment.
    env={k:v for k,v in os.environ.items() if not k.startswith(('ASPIRE_','CAPX_','DSH_','QWEN_','HARNESS_'))}
    m=config['model'];s=config['services'];d=config['deployment']
    env.update(ROBOLAB_BENCHMARK_ENTRY='1',ROBOLAB_BENCHMARK_EVALUATION_MODE=config['runtime']['evaluation_mode'],PYTHONPATH=f'{ROOT}/policies/ASPIRE:{ROOT}',PYTHONUNBUFFERED='1',ROBOLAB_ENV_LOADED='1',
        PATH=d['node_bin']+os.pathsep+env.get('PATH',''),ASPIRE_DSH_BIN=d['dsh'],
        ASPIRE_AGENT_PROVIDER='deepseek_harness',CAPX_AGENT_PROVIDER='deepseek_harness',
        ASPIRE_OPENAI_BASE_URL=m['endpoints'][0],ASPIRE_OPENAI_API_KEY='local',
        DSH_MODEL_POOL_NAME='benchmark',DSH_QWEN_THINKING_BUDGET=str(m['thinking_budget']),
        DSH_FINALIZE_FRACTION=str(m['finalize_fraction']),DSH_QUEUE_TIMEOUT_SECONDS=str(m['queue_wait_seconds']),DSH_REQUEST_TIMEOUT_SECONDS=str(m['request_seconds']),QWEN_MAX_TOKENS=str(m['max_tokens']),
        CAPX_QWEN_REASONING_EFFORT=m['reasoning_effort'],CAPX_QWEN_ENABLE_THINKING='true',
        CAPX_QWEN_THINKING_BUDGET=str(m['thinking_budget']),CAPX_QWEN_REQUEST_TIMEOUT_SECONDS=str(m['request_seconds']),
        CAPX_HARNESS_SYNTHESIS_TIMEOUT_SECONDS=str(m['request_seconds']),
        CAPX_MAX_TRIAL_ATTEMPTS='1',CAPX_BOUNDED_ROUNDS='1',CAPX_MAX_CODE_ROUNDS=str(config['capx']['max_rounds']),
        CAPX_GENERATION_SECONDS=str(config['capx']['generation_seconds']),
        CAPX_INITIAL_GENERATION_SECONDS=str(config['capx']['initial_generation_seconds']),
        CAPX_EXCLUDE_ADMISSION_WAIT='1',
        ASPIRE_EXPLORATION_EXECUTION_SECONDS=str(config['aspire']['exploration_execution_seconds']),
        ASPIRE_CANDIDATE_BATCH_WATCHDOG_FACTOR=str(config['aspire']['candidate_batch_watchdog_factor']),
        CAPX_EXECUTION_SECONDS=str(config['runtime']['execution_seconds'][config['selected_tasks'][0]['tier']]),
        SAM3_BASE_URL=s['sam3'],CONTACT_GRASPNET_BASE_URL=s['contact_graspnet'],MOLMO_BASE_URL=s['molmo'],
        ROBOLAB_TRACE_MOTION_CONTACT='0',ROBOLAB_MOTION_CAMERA_PERIOD_S='0.4',
        OMNI_KIT_ACCEPT_EULA='YES',ACCEPT_EULA='Y',PRIVACY_CONSENT='Y')
    return env


def aspire_manifest(config):
    r=config['runtime'];m=config['model'];method=config['aspire'];tasks=config['selected_tasks']
    tasks_per_gpu=method.get('tasks_per_gpu',1)
    size=min(len(r['gpu_ids'])*tasks_per_gpu,len(tasks));seeds=config['seeds']
    waves=[];previous='repository_seed'
    for offset in range(0,len(tasks),size):
        name=f'wave_{len(waves)+1:02d}'
        waves.append({'wave_id':name,'skill_family':'mixed_foundation','input_skill_snapshot':previous,
            'output_skill_snapshot':name+'_final','tasks':[{k:t[k] for k in ['task_id','task_file','scene_usd','seed_file']}|{'instances':seeds} for t in tasks[offset:offset+size]]})
        previous=name+'_final'
    return {'schema_version':1,'suite':'lift2','experiment_type':'aspire_single_skill_wave_evolution','stage':'unified_benchmark',
        'task_count':len(tasks),'wave_size':size,'seed_protocol':{'selected_instances':seeds},
        'execution':{'gpu_ids':r['gpu_ids'],'tasks_per_wave':size,'tasks_parallel':size,'isaac_processes_per_task':r['workers_per_gpu']//tasks_per_gpu,
            'tasks_per_gpu':tasks_per_gpu,
            'cuda_mps':True,'envs_per_process':1,'seed_timeout_seconds':r['execution_seconds'][tasks[0]['tier']],
            'task_timeout_seconds':14400,'retries':0,'evaluation_mode':r['evaluation_mode'],'final_evaluation_video':r['record_video']},
        'agent':{'provider':m['provider'],'model':m['name'],'reasoning_effort':m['reasoning_effort'],'max_tokens':m['max_tokens'],
                 'agent_budgets':method['agent_budgets'],'agent_timeouts':method['agent_timeouts']},
        'evolution':method['evolution'],'skill_library':method['skill_library'],
        'scheduler':{'agent_workers_per_wave':size,'poll_interval_seconds':0.25,'lease_seconds':300},
        'outputs':{'root_template':'outputs/benchmark_aspire_{timestamp}'},'waves':waves}

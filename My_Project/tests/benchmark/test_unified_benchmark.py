from pathlib import Path

import json

import yaml

import pytest

from robolab.benchmark.unified import resolve, environment, ROOT, physical_gpu_ids, worker_gpu_ids

CONFIG=ROOT/'configs/benchmark/default.yaml'


@pytest.mark.parametrize('architecture', ['aspire', 'aspire-transfer', 'ours'])
def test_shared_delivery_profile_overrides_stale_diagnostic_environment(monkeypatch, tmp_path, architecture):
    for key, value in {'DSH_QWEN_PRESERVE_THINKING': '0',
                       'DSH_WORKSPACE_INSTRUCTION_CHANNEL': 'user',
                       'DSH_BUDGET_GUIDANCE_MODE': 'per_request',
                       'DSH_RESEARCH_TEMPERATURE': '0.2'}.items():
        monkeypatch.setenv(key, value)
    cfg = resolve(CONFIG, architecture)
    env = environment(cfg, tmp_path/architecture)
    assert cfg['model']['delivery_mode'] == 'progressive'
    assert cfg['model']['thinking_budget'] == 8192
    assert json.loads(env['HARNESS_MODEL_POLICY'])['delivery_mode'] == 'progressive'
    assert env['DSH_QWEN_PRESERVE_THINKING'] == '1'
    assert env['DSH_WORKSPACE_INSTRUCTION_CHANNEL'] == 'system'
    assert env['DSH_BUDGET_GUIDANCE_MODE'] == 'stage_events'
    assert float(env['DSH_RESEARCH_TEMPERATURE']) == cfg['model']['temperature'] == 1.0


@pytest.mark.parametrize('temperature', [True, float('inf'), float('nan'), -0.1, 2.1])
def test_invalid_shared_sampling_rejected(tmp_path, temperature):
    raw = yaml.safe_load(CONFIG.read_text())
    raw['model']['temperature'] = temperature
    path = tmp_path/'bad-temperature.yaml'; path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match='temperature'):
        resolve(path, 'aspire')


@pytest.mark.parametrize('advertised,capacity,valid', [
    ('Qwen3.8-27B-FP8', 131072, True),
    ('Qwen3.8-27B-FP8', 262144, True),
    ('other-model', 131072, False),
    ('Qwen3.8-27B-FP8', 32768, False),
])
def test_preflight_checks_model_identity_and_capacity(monkeypatch, tmp_path, advertised, capacity, valid):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from scripts import benchmark
    from robolab.benchmark import deepseek_harness_agent
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            body = ({'data': [{'id': advertised, 'max_model_len': capacity}]}
                    if self.path == '/v1/models' else {'status': 'ok'})
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps(body).encode())
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever); thread.start()
    url = f'http://127.0.0.1:{server.server_port}'
    cfg = resolve(CONFIG, 'aspire')
    cfg['model']['endpoints'] = [url+'/v1']
    cfg['services'].update(sam3=url+'/sam', contact_graspnet=url+'/grasp', molmo=url+'/molmo/v1')
    monkeypatch.setattr(deepseek_harness_agent, 'runtime_paths', lambda _: None)
    monkeypatch.setattr(benchmark, 'environment', lambda *_: {})
    try:
        if valid:
            checks = benchmark.check(cfg)
            assert len(checks) == 4
            assert any(c.get('model') == advertised and c['context_capacity'] == capacity for c in checks)
        else:
            with pytest.raises(RuntimeError, match='model endpoint'):
                benchmark.check(cfg)
    finally:
        server.shutdown(); thread.join(timeout=3); server.server_close()


@pytest.fixture(autouse=True)
def isolate_mock_campaign_resource_locks(monkeypatch,tmp_path):
    """Entry-point unit tests must not contend with real running campaigns."""
    from scripts import benchmark
    real_lease=benchmark.benchmark_lease
    def isolated(config,concurrent_with=None,**kwargs):
        return real_lease(config,concurrent_with,lock_path=tmp_path/'benchmark.lock',
                          resource_dir=tmp_path/'resource-locks')
    monkeypatch.setattr(benchmark,'benchmark_lease',isolated)


@pytest.mark.parametrize('architecture',['aspire','ours','capx'])
def test_navigation_static_seed_is_common_frozen_config_with_run_owned_writes(monkeypatch,tmp_path,architecture):
    monkeypatch.setenv('LYT_NAVIGATION_MAP_CACHE_SEED_DIR','/tmp/inherited-other-run')
    config=resolve(CONFIG,architecture)
    env=environment(config,tmp_path/architecture)
    assert env['LYT_NAVIGATION_MAP_CACHE_SEED_DIR']==config['runtime']['navigation_cache_seed_dir']
    assert Path(env['LYT_NAVIGATION_MAP_CACHE_DIR'])==tmp_path/architecture/'navigation-cache'
    assert env['LYT_NAVIGATION_MAP_CACHE_DIR']!=env['LYT_NAVIGATION_MAP_CACHE_SEED_DIR']
    config['runtime']['navigation_cache_seed_dir']=None
    assert 'LYT_NAVIGATION_MAP_CACHE_SEED_DIR' not in environment(config,tmp_path/architecture)


@pytest.mark.parametrize('invalid',[False,True,{},[]])
def test_navigation_seed_rejects_ambiguous_nonpath_config(tmp_path,invalid):
    raw=yaml.safe_load(CONFIG.read_text());raw['runtime']['navigation_cache_seed_dir']=invalid
    path=tmp_path/'bad-seed.yaml';path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError,match='navigation_cache_seed_dir'):resolve(path,'aspire')

def test_listener_startup_failure_records_terminal_status_and_releases_lock(monkeypatch, tmp_path):
    import builtins
    import fcntl
    import os
    import socket
    import sys
    from scripts import benchmark

    cfg = resolve(CONFIG, 'aspire')
    cfg['deployment']['python'] = sys.executable
    monkeypatch.setattr(benchmark, 'resolve', lambda *a, **kw: cfg)
    monkeypatch.setattr(benchmark, 'check', lambda cfg: [])
    lock_path = tmp_path/'benchmark.lock'
    monkeypatch.setattr(benchmark, 'open',
                        lambda path, *a, **kw: builtins.open(lock_path, *a, **kw), raising=False)
    root = tmp_path/'run'; root.mkdir()
    (root/'resolved.json').write_text(json.dumps(cfg))
    (root/'run.json').write_text(json.dumps({'started_at': 1}))
    before = dict(os.environ)
    with socket.socket() as occupied:
        occupied.bind(('127.0.0.1', 0)); occupied.listen()
        (root/'model-pool-listener.json').write_text(json.dumps({'port': occupied.getsockname()[1]}))
        with pytest.raises(OSError):
            benchmark.main(['run', '--architecture', 'aspire', '--resume', '--output', str(root)])
    record = json.loads((root/'run.json').read_text())
    assert record['status'] == 'failed', record
    assert record['finished_at'] >= record['invocation_started_at']
    assert record['source_sha256'] == cfg['source_sha256']
    history = [json.loads(line) for line in (root/'invocations.jsonl').read_text().splitlines()]
    assert history[0]['status'] == 'running'
    assert history[-1] == record
    assert history[0]['invocation_started_at'] == record['invocation_started_at']
    assert dict(os.environ) == before
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


@pytest.mark.parametrize('outcome', ['complete', 'failed', 'interrupted'])
def test_entrypoint_closes_real_listener_and_restores_process_state(monkeypatch, tmp_path, outcome):
    import builtins
    import fcntl
    import os
    import signal
    import socket
    import sys
    import urllib.request
    from scripts import benchmark
    from robolab.benchmark import aspire

    cfg = resolve(CONFIG, 'aspire')
    cfg['deployment']['python'] = sys.executable
    monkeypatch.setattr(benchmark, 'resolve', lambda *a, **kw: cfg)
    monkeypatch.setattr(benchmark, 'check', lambda cfg: [])
    lock_path = tmp_path/'benchmark.lock'
    monkeypatch.setattr(benchmark, 'open',
                        lambda path, *a, **kw: builtins.open(lock_path, *a, **kw), raising=False)
    lifecycle = []
    class Mps:
        def __init__(self, *args): lifecycle.append('mps-open')
        def environment(self, env): return env
        def close(self): lifecycle.append('mps-close')
    class Campaign:
        def __init__(self, *args): pass
        def cancel(self): lifecycle.append('cancel')
        def run(self):
            start = json.loads((root/'invocations.jsonl').read_text())
            assert start['status'] == 'running' and 'source_sha256' in start
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(os.environ['DSH_MODEL_POOL_URL']+'/health', timeout=3) as response:
                assert response.status == 200
            if outcome == 'failed': raise RuntimeError('execution failed')
            if outcome == 'interrupted': os.kill(os.getpid(), signal.SIGTERM)
            return 0
    monkeypatch.setattr(benchmark, 'MpsPool', Mps)
    monkeypatch.setattr(aspire, 'AspireCampaign', Campaign)
    before = dict(os.environ)
    handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    root = tmp_path/'run'
    argv = ['run', '--architecture', 'aspire', '--output', str(root)]
    if outcome == 'complete':
        assert benchmark.main(argv) == 0
    else:
        with pytest.raises(RuntimeError if outcome == 'failed' else KeyboardInterrupt):
            benchmark.main(argv)
    assert json.loads((root/'run.json').read_text())['status'] == outcome
    assert lifecycle == (['mps-open', 'cancel', 'mps-close'] if outcome == 'interrupted' else ['mps-open', 'mps-close'])
    assert dict(os.environ) == before
    assert {sig: signal.getsignal(sig) for sig in handlers} == handlers
    port = json.loads((root/'model-pool-listener.json').read_text())['port']
    with socket.socket() as client:
        assert client.connect_ex(('127.0.0.1', port)) != 0
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_task_gpu_groups_and_explicit_cli_selection():
    cfg=resolve(CONFIG,'aspire')
    runtime=cfg['runtime']
    assert runtime['gpu_groups']==[[0],[1],[3],[4],[5],[7]]
    assert physical_gpu_ids(runtime)==[0,1,3,4,5,7]
    assert [worker_gpu_ids(runtime,g) for g in runtime['gpu_groups']]==[
        [0]*4,[1]*4,[3]*4,[4]*4,[5]*4,[7]*4]
    selected=resolve(CONFIG,'aspire',gpus=[[3,4]])
    assert selected['runtime']['gpu_groups']==[[3,4]]
    assert 'policies/aspire_family/evaluate.py' in selected['source_sha256']
    assert 'robolab/robots/lift2.py' in selected['source_sha256']
    assert any(name.endswith('dsh-compaction-basic/lib/index.js') for name in selected['source_sha256'])


@pytest.mark.parametrize('groups', [[[3],[3,4]], [[0,1,3]], [[]]])
def test_task_gpu_groups_reject_overlapping_or_uneven_allocations(groups):
    with pytest.raises(ValueError): resolve(CONFIG,'aspire',gpus=groups)


def test_capx_gpu_group_runs_eight_seed_jobs_concurrently(monkeypatch, tmp_path):
    import threading
    from collections import Counter
    from scripts import benchmark
    from scripts.capx import run_capx_qwen_pilot_parallel as pilot
    config=resolve(CONFIG,'capx',gpus=[[3,4]])
    config['runtime']['workers_per_task']=8
    config['selected_tasks']=config['selected_tasks'][:1]
    barrier=threading.Barrier(8)
    calls=[]
    class Mps:
        def __init__(self,gpus,root): assert gpus==[3,4]
        def environment(self,env): return env
        def close(self): pass
    def run(model,job,gpu,*args,**kwargs):
        calls.append((job[3],gpu))
        barrier.wait(timeout=10)
        return 0
    monkeypatch.setattr(benchmark,'MpsPool',Mps)
    monkeypatch.setattr(pilot,'_run_job',run)
    monkeypatch.setattr(pilot,'_terminate_active_processes',lambda: None)
    assert benchmark.run_capx(config,tmp_path,False)==0
    assert sorted(seed for seed,_ in calls)==list(range(9,17))
    assert Counter(gpu for _,gpu in calls)=={3:4,4:4}

def test_session_affinity_is_frozen_config_not_an_inherited_override(monkeypatch, tmp_path):
    monkeypatch.setenv('DSH_POOL_AFFINITY', '1')
    baseline = resolve(CONFIG, 'aspire')
    assert environment(baseline, tmp_path)['DSH_POOL_AFFINITY'] == '1'
    raw = yaml.safe_load(CONFIG.read_text())
    raw['model']['session_affinity'] = False
    path = tmp_path / 'affinity.yaml'; path.write_text(yaml.safe_dump(raw))
    configured = resolve(path, 'aspire')
    assert environment(configured, tmp_path)['DSH_POOL_AFFINITY'] == '0'
    assert configured['config_sha256'] != baseline['config_sha256']

def test_session_affinity_rejects_ambiguous_string_boolean(tmp_path):
    raw = yaml.safe_load(CONFIG.read_text())
    raw['model']['session_affinity'] = 'false'
    path = tmp_path / 'invalid.yaml'; path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match='session_affinity'):
        resolve(path, 'aspire')

def test_both_architectures_resolve_identical_shared_settings(monkeypatch,tmp_path):
    a=resolve(CONFIG,'aspire');c=resolve(CONFIG,'capx')
    for key in ['runtime','model','services','selected_tasks','seeds','task_assets']:assert a[key]==c[key]
    assert a['model']['request_seconds']==300 and len(a['model']['endpoints'])==6
    monkeypatch.setenv('CAPX_QWEN_THINKING_BUDGET','1024')
    monkeypatch.setenv('DSH_REQUEST_TIMEOUT_SECONDS','9999')
    e=environment(c,tmp_path)
    assert e['CAPX_QWEN_THINKING_BUDGET']=='8192' and e['CAPX_QWEN_REQUEST_TIMEOUT_SECONDS']=='300'
    assert e['CAPX_BOUNDED_ROUNDS']=='1' and e['CAPX_MAX_TRIAL_ATTEMPTS']=='1'

def test_unknown_task_or_reserved_gpu_rejected():
    with pytest.raises(ValueError):resolve(CONFIG,'capx',tasks=['missing'])
    with pytest.raises(ValueError):resolve(CONFIG,'aspire',gpus=[[2]])

def test_four_backend_composed_execution_budget(tmp_path):
    config = yaml.safe_load(CONFIG.read_text())
    config['model']['endpoints'] = [f'http://172.31.0.120:{p}/v1' for p in range(8000,8004)]
    catalog = yaml.safe_load((ROOT/config['tasks']).read_text())
    catalog['tasks'] = catalog['tasks'][:1]
    catalog['tasks'][0]['tier'] = 'composed_skill'
    catalog_path = tmp_path/'tasks.yaml'
    catalog_path.write_text(yaml.safe_dump(catalog))
    config['tasks'] = str(catalog_path)
    config['runtime']['gpu_groups'] = [[5],[6]]
    path = tmp_path/'config.yaml'
    path.write_text(yaml.safe_dump(config))
    cfg = resolve(path, 'capx')
    assert len(cfg['model']['endpoints']) == 4
    assert cfg['runtime']['execution_seconds'][cfg['selected_tasks'][0]['tier']] == 600
    config['model']['endpoints'][1] = config['model']['endpoints'][0]
    path.write_text(yaml.safe_dump(config))
    with pytest.raises(ValueError):
        resolve(path, 'capx')

def test_mode_is_shared_and_fast_is_default(tmp_path):
    for architecture in ['aspire','capx']:
        default=resolve(CONFIG,architecture)
        assert default['runtime']['evaluation_mode']=='fast'
        full=resolve(CONFIG,architecture,mode='full')
        assert environment(full,tmp_path)['ROBOLAB_BENCHMARK_EVALUATION_MODE']=='full'
        assert full['runtime']['evaluation_mode']=='full'


def test_resume_rejects_source_changes_and_preserves_experiment():
    from scripts.benchmark import validate_resume_config
    frozen = {'budget':300, 'source_sha256':{'old.py':'a'}, 'config_sha256':'a'}
    current = frozen | {'source_sha256':{'new.py':'b'}, 'config_sha256':'b'}
    assert validate_resume_config(frozen, frozen) == {}
    with pytest.raises(RuntimeError, match='source/deployment'):
        validate_resume_config(frozen, current)
    with pytest.raises(RuntimeError,match='experiment'):
        validate_resume_config(frozen,current | {'budget':600})


def test_resume_applies_gpu_groups_and_worker_count_without_rewriting_results(monkeypatch, tmp_path):
    import builtins
    import copy
    import sys
    from scripts import benchmark
    from robolab.benchmark import aspire

    frozen = resolve(CONFIG, 'aspire')
    frozen['deployment']['python'] = sys.executable
    frozen['runtime']['workers_per_task'] = 8
    groups = [[0], [1], [3], [4], [5], [7]]
    root = tmp_path/'run'; root.mkdir()
    (root/'resolved.json').write_text(json.dumps(frozen))
    (root/'run.json').write_text(json.dumps({'started_at': 1}))
    completed = root/'completed-native-result.json'
    completed.write_text('{"task_completed": false, "execution_success": true}\n')
    preserved = {f: (f.read_bytes(), f.stat().st_mtime_ns)
                 for f in (root/'resolved.json', completed)}
    def resolve_requested(*args, **kwargs):
        config = copy.deepcopy(frozen)
        config['runtime']['gpu_groups'] = kwargs['gpus']
        config['runtime']['workers_per_task'] = 4
        return config
    monkeypatch.setattr(benchmark, 'resolve', resolve_requested)
    monkeypatch.setattr(benchmark, 'check', lambda config: [])
    monkeypatch.setattr(benchmark, 'open',
                        lambda path, *a, **kw: builtins.open(tmp_path/'benchmark.lock', *a, **kw), raising=False)
    seen = {}
    class Mps:
        def __init__(self, devices, root): seen['devices'] = devices
        def environment(self, env): return env
        def close(self): seen['closed'] = True
    class Campaign:
        def __init__(self, config, root):
            seen['runtime'] = config['runtime']
            seen['deployment'] = config['deployment']
        def run(self): return 0
    monkeypatch.setattr(benchmark, 'MpsPool', Mps)
    monkeypatch.setattr(aspire, 'AspireCampaign', Campaign)
    assert benchmark.main(['run', '--architecture', 'aspire', '--resume', '--output', str(root),
                           '--gpus', '0', '1', '3', '4', '5', '7']) == 0
    assert seen['runtime'] == frozen['runtime'] | {'gpu_groups': groups, 'workers_per_task': 4}
    assert seen['devices'] == [0, 1, 3, 4, 5, 7]
    assert seen['closed']
    assert seen['deployment']['dsh'] == frozen['deployment']['dsh']
    for path, original in preserved.items():
        assert (path.read_bytes(), path.stat().st_mtime_ns) == original
    record = json.loads((root/'run.json').read_text())
    assert record['gpu_groups'] == groups and record['workers_per_task'] == 4
    assert record['config_sha256'] == frozen['config_sha256']
    audit = json.loads((root/'source-repair-resumes.jsonl').read_text())
    assert audit['gpu_groups'] == {'before': frozen['runtime']['gpu_groups'], 'after': groups}
    assert audit['workers_per_task'] == {'before': 8, 'after': 4}
    assert audit['deployment'] == {'before':frozen['deployment'], 'after':seen['deployment']}


@pytest.mark.parametrize('field,value', [('evaluation_mode', 'full'),
                                        ('execution_seconds', {'single_skill': 900})])
def test_gpu_reassignment_does_not_allow_experiment_changes(field, value):
    from scripts.benchmark import validate_resume_config
    frozen = resolve(CONFIG, 'aspire')
    current = frozen | {'runtime': frozen['runtime'] | {'gpu_groups': [[0]], field: value}}
    with pytest.raises(RuntimeError, match='experiment'):
        validate_resume_config(frozen, current)


def test_service_client_changes_are_fingerprinted_and_reject_resume(monkeypatch):
    from scripts.benchmark import validate_resume_config
    name = 'robolab/services/clients/sam3.py'
    frozen = resolve(CONFIG, 'aspire')
    read = Path.read_bytes
    def changed_bytes(path):
        content = read(path)
        return content + b'\n' if path == ROOT/name else content
    monkeypatch.setattr(Path, 'read_bytes', changed_bytes)
    current = resolve(CONFIG, 'aspire')
    assert current['source_sha256'][name] != frozen['source_sha256'][name]
    assert current['config_sha256'] != frozen['config_sha256']
    with pytest.raises(RuntimeError, match='source/deployment'):
        validate_resume_config(frozen, current)


def test_aspire_has_no_time_mode_or_wave_manifest(tmp_path):
    config=resolve(CONFIG,'aspire')
    assert config['aspire']=={'fix_rounds':3,'candidates':8,'generations':5,
        'agent_timeout_seconds':None,'request_timeout_seconds':None}
    assert len(config['selected_tasks'])==24
    assert 'ASPIRE_UNBOUNDED_AGENT' not in environment(config,tmp_path)


def test_status_does_not_report_a_dead_owner_as_running(tmp_path):
    import json, subprocess
    from scripts.benchmark import process_start_ticks, run_status
    child=subprocess.Popen(['sleep','60'])
    try:
        record={'status':'running','pid':child.pid,'process_start_ticks':process_start_ticks(child.pid)}
        (tmp_path/'run.json').write_text(json.dumps(record))
        assert run_status(tmp_path)['status']=='running'
    finally:
        child.terminate();child.wait()
    assert run_status(tmp_path)['status']=='unknown'
    assert json.loads((tmp_path/'run.json').read_text())==record


def test_launch_environment_keeps_loopback_services_off_the_shell_proxy(monkeypatch, tmp_path):
    import http.server
    import subprocess
    import sys
    import threading
    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b'actual-local-service')
        def log_message(self, *args): pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Health)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'http_proxy', 'https_proxy', 'all_proxy'):
        monkeypatch.setenv(name, 'http://127.0.0.1:1')
    monkeypatch.setenv('NO_PROXY', 'already.internal')
    monkeypatch.delenv('no_proxy', raising=False)
    config = resolve(CONFIG, 'aspire')
    try:
        result = subprocess.run([sys.executable, '-c',
            'import requests,sys; print(requests.get(sys.argv[1],timeout=2).text)',
            f'http://127.0.0.1:{server.server_port}/health'], env=environment(config, tmp_path),
            capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == 'actual-local-service'
        assert 'already.internal' in environment(config, tmp_path)['NO_PROXY'].split(',')
    finally:
        server.shutdown(); server.server_close(); thread.join()


def test_fix_and_evo_promote_distinct_development_inputs(tmp_path):
    from robolab.benchmark.aspire import AspireCampaign
    from policies.ASPIRE.aspire.sim.scripts.lift2 import record_skill_promotion as promotion
    initial = tmp_path/'initial'; initial.mkdir(); (initial/'skill.md').write_text('initial')
    calls = []
    class Coordinator:
        def __init__(self, config, root, workspace, role): self.workspace = workspace
        def run(self, stage, templates, facts):
            text = (self.workspace/facts['findings']).read_text()
            assert 'HELD_OUT_SECRET' not in text
            assert not (self.workspace/(facts['final_code'] + '.context.json')).exists()
            from robolab.benchmark.readonly_evidence import reference_bindings
            assert reference_bindings(self.workspace) == {}
            calls.append((stage, text, facts['final_code']))
            (self.workspace/'working/skill.md').write_text(text)
            return {'result': text}
    config = {'model': {}, 'seeds': {}, 'initial_skills': str(initial)}
    campaign = AspireCampaign(config, tmp_path/'campaign', actor_type=Coordinator)
    task = {'task_id': 'task_one'}
    root = campaign.root/'tasks/task_one'
    (root/'development').mkdir(parents=True); (root/'evo').mkdir()
    (root/'development/findings.md').write_text('FIX DEVELOPMENT')
    (root/'evo/development-findings.md').write_text('EVO DEVELOPMENT')
    (root/'evo/findings.md').write_text('HELD_OUT_SECRET')
    code = root/'development/fix_code.py'; code.write_text('RESULT=False')
    code.with_name(code.name + '.context.json').write_text(json.dumps({'workspace': str(root)}))
    campaign.promote(task, '', code)
    first = (campaign.root/'skill-library/published').resolve()
    campaign.promote(task, '', code, stage='evo')
    campaign.promote(task, '', code, stage='evo')
    assert len(calls) == 2
    assert calls[0][1] == 'FIX DEVELOPMENT' and calls[1][1] == 'EVO DEVELOPMENT'
    assert calls[1][2].endswith('/evo/evosearch_best_code.py')
    records = promotion.read_ledger(campaign.root, 'lift2')
    assert [r['stage'] for r in records] == ['fix', 'evo']
    assert (first/'skill.md').read_text() == 'FIX DEVELOPMENT'
    assert (campaign.root/'skill-library/published/skill.md').read_text() == 'EVO DEVELOPMENT'


def test_committed_skill_binding_survives_in_progress_and_new_publications(tmp_path):
    from policies.ASPIRE.aspire.sim.scripts.lift2 import record_skill_promotion as promotion
    from robolab.benchmark.aspire_workspace import bind_skill_version
    from robolab.benchmark.readonly_evidence import reference_bindings
    library = tmp_path/'skill-library/working'; library.mkdir(parents=True)
    for name in ['a.md', 'b.md']: (library/name).write_text('old')
    old = promotion.publish_library(tmp_path)
    workspace = tmp_path/'actor'; (workspace/'inputs').mkdir(parents=True); (workspace/'outputs').mkdir()
    (workspace/'inputs/workspace-manifest.json').write_text('{}')
    recorded = bind_skill_version(workspace, old)
    (library/'a.md').write_text('new')
    assert [(workspace/'inputs/skills'/n).read_text() for n in ['a.md','b.md']] == ['old','old']
    (library/'b.md').write_text('new'); new = promotion.publish_library(tmp_path)
    assert [(workspace/'inputs/skills'/n).read_text() for n in ['a.md','b.md']] == ['old','old']
    assert reference_bindings(workspace)[old.resolve()] == old.resolve()
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    result = json.loads(execute_workspace_tool(workspace, 'read_file', json.dumps({'path': 'inputs/skills/a.md'})))
    assert result['ok'] and 'old' in str(result)
    later = bind_skill_version(workspace, new)
    assert later['skill_version'] != recorded['skill_version']
    assert [(workspace/'inputs/skills'/n).read_text() for n in ['a.md','b.md']] == ['new','new']


def test_source_manifest_covers_native_result_and_tool_lifecycle():
    config = resolve(CONFIG, 'aspire')
    for name in ['robolab/eval/tool_session.py', 'robolab/eval/benchmark_results.py',
                 'robolab/eval/runtime_contract.py', 'robolab/registrations/full_scene.py']:
        assert name in config['source_sha256']


def test_usage_includes_transport_usage_even_without_completed_api_call(tmp_path):
    from robolab.benchmark.aspire_reports import _usage_totals
    p = tmp_path/'response.json'
    p.write_text(json.dumps({'api_calls': [], 'admitted_requests': 2, 'model_requests': [
        {'request_id': 'a', 'model_admitted_at': 1, 'wire_usage': {'prompt_tokens': 123, 'completion_tokens': 17}},
        {'request_id': 'b', 'model_admitted_at': 2, 'usage_status': 'unknown'},
        {'request_id': 'waiting', 'usage_status': 'unknown'}]}))
    result = _usage_totals({'responses': {p}, 'prompts': set(), 'executions': set()})
    assert result['input_tokens'] == {'known_sum': 123, 'missing_measurements': 1}
    assert result['output_tokens_including_thinking'] == {'known_sum': 17, 'missing_measurements': 1}


def test_workspace_refresh_replaces_stale_references_preserves_task_outputs(tmp_path):
    from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace
    config = resolve(CONFIG, 'aspire')
    task = config['selected_tasks'][0]
    skills = tmp_path/'skills'; skills.mkdir()
    workspace = tmp_path/'actor'
    task_file = Path(task['task_file'])
    first = prepare_task_agent_workspace(task_file=task_file, skill_library=skills,
        workspace=workspace, reference_revision='before')
    (workspace/'outputs/code.py').write_text('RESULT=True')
    (workspace/'inputs/custom-development.json').write_text('existing evidence')
    script = workspace/'inputs/analyze_evosearch_traces.py'
    script.write_text('obsolete'); script.chmod(0o444)
    obsolete = workspace/'inputs/public-source/removed.py'; obsolete.write_text('old')
    for path in (workspace/'inputs').rglob('*'):
        if path.is_file(): path.chmod(0o444)
        elif path.is_dir() and not path.is_symlink(): path.chmod(0o555)
    updated = prepare_task_agent_workspace(task_file=task_file, skill_library=skills,
        workspace=workspace, reference_revision='after')
    assert updated['reference_revision'] == 'after'
    assert updated['static_files_sha256'] == first['static_files_sha256']
    assert not obsolete.exists()
    assert (workspace/'outputs/code.py').read_text() == 'RESULT=True'
    assert (workspace/'inputs/custom-development.json').read_text() == 'existing evidence'


def test_workspace_source_refresh_preserves_bound_skill_until_next_turn(tmp_path):
    from robolab.benchmark.aspire_workspace import prepare_task_agent_workspace, bind_skill_version
    from robolab.benchmark.readonly_evidence import reference_bindings
    config = resolve(CONFIG, 'aspire')
    task_file = Path(config['selected_tasks'][0]['task_file'])
    old = tmp_path/'skills-old'; old.mkdir(); (old/'skill.md').write_text('old')
    new = tmp_path/'skills-new'; new.mkdir(); (new/'skill.md').write_text('new')
    workspace = tmp_path/'actor'
    prepare_task_agent_workspace(task_file=task_file, skill_library=old,
        workspace=workspace, reference_revision='before')

    prepare_task_agent_workspace(task_file=task_file, skill_library=new,
        workspace=workspace, reference_revision='after')
    assert (workspace/'inputs/skills').resolve() == old.resolve()
    assert reference_bindings(workspace)[old.resolve()] == old.resolve()

    bind_skill_version(workspace, new)
    assert (workspace/'inputs/skills').resolve() == new.resolve()
    assert reference_bindings(workspace)[new.resolve()] == new.resolve()


def test_aspire_does_not_start_evo_until_every_fix_completes(tmp_path):
    from robolab.benchmark.aspire import AspireCampaign

    initial = tmp_path/'initial-skills'; initial.mkdir(); (initial/'skill.md').write_text('initial')
    tasks = [{'task_id': 'good'}, {'task_id': 'bad'}]
    config = {
        'model': {}, 'initial_skills': str(initial), 'selected_tasks': tasks,
        'runtime': {'gpu_groups': [[0], [1]], 'workers_per_task': 1}, 'seeds': {},
        'source_sha256': {},
    }

    class Executor:
        def __init__(self, *args, **kwargs): pass
        def close(self): pass

    campaign = AspireCampaign(config, tmp_path/'campaign', executor_type=Executor)
    evo_calls = []

    def fix(task, executor):
        if task['task_id'] == 'bad':
            raise RuntimeError('infrastructure failure')
        summary = campaign.root/'tasks'/task['task_id']/'fix-stage2/iter_summary.json'
        summary.parent.mkdir(parents=True)
        summary.write_text(json.dumps({'candidates': [{'complete': True}]}))

    campaign.fix = fix
    campaign.evo = lambda task, executor: evo_calls.append(task['task_id'])
    assert campaign.run() == 1
    state = json.loads((campaign.root/'state.json').read_text())['tasks']
    assert state['good']['fix'] == 'complete'
    assert state['bad']['fix'] == 'failed'
    assert all('evo' not in row for row in state.values())
    assert evo_calls == []


def test_delivery_checks_files_syntax_and_context_without_execution(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import delivery_baselines, delivery_status
    ws = tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True); (ws/'outputs').mkdir()
    path = ws/'outputs/code.py'
    assert not delivery_status(ws, ['outputs/code.py'])['complete']
    path.write_text('if invalid')
    assert not delivery_status(ws, ['outputs/code.py'])['complete']
    path.write_text('raise RuntimeError("must not execute during file checks")')
    assert delivery_status(ws, ['outputs/code.py'])['complete']
    context = path.with_name(path.name + '.context.json')
    context.write_text(json.dumps({'working_directory': '/root/unpublished', 'import_directory': str(ws)}))
    result = delivery_status(ws, ['outputs/code.py'])
    assert not result['complete'] and 'outside' in result['problems'][0]['error']
    context.write_text(json.dumps({'working_directory': str(ws), 'import_directory': str(ws/'outputs')}))
    assert delivery_status(ws, ['outputs/code.py'])['complete']
    baseline = delivery_baselines(ws, ['outputs/code.py', 'outputs/new.py'])
    unchanged = delivery_status(ws, ['outputs/code.py'], baseline)
    assert not unchanged['complete'] and 'unchanged since this stage began' in unchanged['problems'][0]['error']
    path.write_text(path.read_text() + '\n# current-stage update\n')
    assert delivery_status(ws, ['outputs/code.py'], baseline)['complete']
    (ws/'outputs/new.py').write_text('RESULT = False\n')
    assert delivery_status(ws, ['outputs/new.py'], baseline)['complete']


def test_evo_delivery_requires_distinct_candidate_code(tmp_path):
    from robolab.benchmark.deepseek_harness_agent import delivery_status
    ws = tmp_path/'workspace'
    a = ws/'outputs/iter_00/candidate_A/code.py'
    b = ws/'outputs/iter_00/candidate_B/code.py'
    a.parent.mkdir(parents=True); b.parent.mkdir(parents=True)
    a.write_text('RESULT = 1\n')
    b.write_text('RESULT=1  # another name is not another strategy\n')
    names = [str(path.relative_to(ws)) for path in (a,b)]
    result = delivery_status(ws, names, distinct_files=names)
    assert not result['complete']
    assert result['problems'] == [{'path': names[1],
        'error': f'ValueError: candidate code duplicates {names[0]}; implement a distinct strategy'}]
    b.write_text('RESULT = 2\n')
    assert delivery_status(ws, names, distinct_files=names)['complete']


def test_copy_file_preserves_source_and_closeout_boundaries(tmp_path):
    from robolab.benchmark.workspace_tools import execute_workspace_tool, CloseoutAccess
    ws = tmp_path/'workspace'
    for name in ['inputs','outputs','evidence']: (ws/name).mkdir(parents=True)
    (ws/'inputs/parent.py').write_text('RESULT = False\n')
    (ws/'evidence/raw.txt').write_text('not closeout guidance')
    guard = CloseoutAccess(ws, {'read_paths':['inputs/parent.py'],'read_trees':[],
        'write_paths':[], 'write_trees':['outputs']})
    guard.active = True
    args = {'source':'inputs/parent.py','destination':'outputs/candidate/code.py'}
    guard.check('copy_file',args)
    result = json.loads(execute_workspace_tool(ws,'copy_file',json.dumps(args)))
    assert result['ok'], result
    assert (ws/'outputs/candidate/code.py').read_bytes() == (ws/'inputs/parent.py').read_bytes()
    (ws/'outputs/candidate/code.py').write_text('RESULT = True\n')
    assert (ws/'inputs/parent.py').read_text() == 'RESULT = False\n'
    result = json.loads(execute_workspace_tool(ws,'copy_file',json.dumps(args)))
    assert not result['ok']  # existing deliverables are not overwritten by copy
    for args in [{'source':'evidence/raw.txt','destination':'outputs/forbidden.txt'},
                 {'source':'inputs/parent.py','destination':'inputs/overwrite.py'}]:
        with pytest.raises(PermissionError): guard.check('copy_file',args)


@pytest.mark.parametrize('bad_edit', [False, True])
def test_copy_explicit_overwrite_preserves_atomic_edits_and_permissions(tmp_path, bad_edit):
    from robolab.benchmark.workspace_tools import execute_workspace_tool, CloseoutAccess
    ws = tmp_path / 'workspace'
    (ws / 'inputs').mkdir(parents=True)
    (ws / 'outputs').mkdir()
    source, destination = ws / 'inputs/tool.py', ws / 'outputs/tool.py'
    source.write_text('RESULT = False\n')
    destination.write_text('previous draft\n')
    args = {'source': 'inputs/tool.py', 'destination': 'outputs/tool.py', 'overwrite': True,
            'edits': [{'old_text': 'MISSING' if bad_edit else 'False', 'new_text': 'True'}]}
    guard = CloseoutAccess(ws, {'read_paths': ['inputs/tool.py'], 'read_trees': [],
                              'write_paths': [], 'write_trees': ['outputs']})
    guard.active = True
    guard.check('copy_file', args)
    result = json.loads(execute_workspace_tool(ws, 'copy_file', json.dumps(args)))
    assert result['ok'] is not bad_edit, result
    assert source.read_text() == 'RESULT = False\n'
    assert destination.read_text() == ('previous draft\n' if bad_edit else 'RESULT = True\n')
    if not bad_edit:
        assert result['destination_overwritten'] and not result['destination_created']
    with pytest.raises(PermissionError):
        guard.check('copy_file', args | {'destination': 'inputs/tool.py'})


@pytest.mark.parametrize('failure', ['missing', 'ambiguous', 'invalid_type', 'success'])
def test_copy_edits_publish_all_or_nothing_in_real_sandbox(tmp_path, failure):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    ws = tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True); (ws/'outputs').mkdir()
    original = 'STEP = 1\nLABEL = "杯子"\nREPEAT = "aa"\n'
    source = ws/'inputs/parent.py'; source.write_text(original)
    destination = ws/'outputs/candidate/code.py'
    edits = [{'old_text':'STEP = 1', 'new_text':'STEP = 2'},
             {'old_text':'STEP = 2', 'new_text':'STEP = 3'}]
    if failure == 'missing': edits.append({'old_text':'absent', 'new_text':'x'})
    if failure == 'ambiguous': edits.append({'old_text':'a', 'new_text':'b'})
    if failure == 'invalid_type': edits.append({'old_text':'a', 'new_text':'b', 'replace_all':'yes'})
    if failure == 'success': edits.append({'old_text':'a', 'new_text':'b', 'replace_all':True})
    args = {'source':'inputs/parent.py', 'destination':'outputs/candidate/code.py', 'edits':edits}
    result = json.loads(execute_workspace_tool(ws, 'copy_file', json.dumps(args)))
    assert source.read_text() == original
    assert result['ok'] == (failure == 'success'), result
    if failure == 'success':
        assert destination.read_text() == original.replace('STEP = 1','STEP = 3').replace('aa','bb')
        assert result['applied_edits'] == 3 and result['replacements'] == [1,1,2]
        assert result['content_changed'] and result['destination_created']
        second = json.loads(execute_workspace_tool(ws,'copy_file',json.dumps(args)))
        assert not second['ok']
        assert destination.read_text() == original.replace('STEP = 1','STEP = 3').replace('aa','bb')
    else:
        assert not destination.exists()
        if failure != 'invalid_type':
            assert result['failed_edit_index'] == 2 and result['applied_edits'] == 0
            assert result['source_file']['content'] == original
    assert not list((ws/'outputs').rglob('.copy-*'))


def test_copy_without_edits_keeps_binary_bytes(tmp_path):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    ws=tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True); (ws/'outputs').mkdir()
    content=b'\x00\xff\xfe\r\n'; (ws/'inputs/data.bin').write_bytes(content)
    result=json.loads(execute_workspace_tool(ws,'copy_file',json.dumps({
        'source':'inputs/data.bin','destination':'outputs/data.bin','edits':[]})))
    assert result['ok'] and result['applied_edits']==0 and not result['content_changed']
    assert (ws/'outputs/data.bin').read_bytes()==content


def test_copy_edits_match_text_returned_by_read_file(tmp_path):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    ws=tmp_path/'workspace'; (ws/'inputs').mkdir(parents=True); (ws/'outputs').mkdir()
    source=ws/'inputs/settings.py'; original=b'A=1\r\nB=2\r\n'; source.write_bytes(original)
    read=json.loads(execute_workspace_tool(ws,'read_file',json.dumps({'path':'inputs/settings.py'})))
    result=json.loads(execute_workspace_tool(ws,'copy_file',json.dumps({
        'source':'inputs/settings.py','destination':'outputs/settings.py',
        'edits':[{'old_text':read['content'],'new_text':'A=3\nB=2\n'}]})))
    assert result['ok'],result
    assert (ws/'outputs/settings.py').read_text()=='A=3\nB=2\n'
    assert source.read_bytes()==original


@pytest.mark.parametrize('value',[0,-1,True,2048.5,'2048'])
def test_shared_closeout_thinking_rejects_invalid_configuration(tmp_path,value):
    from robolab.benchmark.agent_session import AgentSession
    session=AgentSession({'closeout_thinking_token_budget':value},tmp_path/'session',tmp_path/'workspace')
    with pytest.raises(ValueError,match='positive integer'):
        session.request_policy({'read_paths':[],'read_trees':[],'write_paths':[],'write_trees':[]})


def test_shared_time_policy_applies_to_all_aspire_stages(tmp_path):
    from robolab.benchmark.aspire import TaskActor
    ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'outputs').mkdir()
    config=yaml.safe_load((Path(__file__).resolve().parents[2]/'configs/benchmark/default.yaml').read_text())
    actor=TaskActor(config,tmp_path/'actor',ws,'evo')
    for stage in ['shared_repair_1','findings','final_diagnosis','promotion_1']:
        policy=actor.request_policy(stage,{'output':'outputs/code.py'})
        assert 'limit' not in policy and 'reserve' not in policy
        assert policy['time_budget']=={'analysis_seconds':1800,'closeout_seconds':1200}
        assert policy['closeout_thinking_token_budget']==4096
    policy=actor.request_policy('iter_02',{'directory':'outputs/iter_02'})
    assert 'limit' not in policy and 'reserve' not in policy
    assert policy['time_budget']=={'analysis_seconds':1800,'closeout_seconds':1200}
    assert policy['closeout_thinking_token_budget']==4096
    assert policy['distinct_files']==[f'outputs/iter_02/candidate_{letter}/code.py' for letter in 'ABCDEFGH']
    assert 'delivery_extension_seconds' not in policy
    assert 'max_delivery_extensions' not in policy


def test_aspire_stage_policy_declares_the_actual_required_deliverables(tmp_path):
    from robolab.benchmark.aspire import TaskActor
    ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'outputs').mkdir()
    config=yaml.safe_load((Path(__file__).resolve().parents[2]/'configs/benchmark/default.yaml').read_text())
    actor=TaskActor(config,tmp_path/'actor',ws,'fix')
    initial = actor.request_policy('initial',{'output':'outputs/initial_code.py'})
    assert initial['required_files']==[
        'outputs/task_analysis.md','outputs/initial_code.py']
    assert initial['required_updates'] == ['outputs/task_analysis.md']
    repair = actor.request_policy('shared_repair_2',{'output':'outputs/fix_round_02.py'})
    assert repair['required_files']==[
        'outputs/task_analysis.md','outputs/fix_round_02.py']
    assert repair['required_updates'] == ['outputs/task_analysis.md']
    assert actor.request_policy('findings',{})['required_files']==['outputs/findings.md']
    final = actor.request_policy('final_diagnosis',{})
    assert final['required_files']==[
        'outputs/task_analysis.md','outputs/development-findings.md']
    assert final['required_updates'] == ['outputs/task_analysis.md']
    transfer=TaskActor(config,tmp_path/'transfer',ws,'transfer')
    assert transfer.request_policy('generate',{'output':'outputs/zero_shot_code.py'})['required_files']==[
        'outputs/zero_shot_code.py']


@pytest.mark.parametrize('operation',['write_file','copy_file','edit_file'])
def test_python_file_tools_report_saved_syntax_error_without_executing(tmp_path,operation):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'outputs').mkdir()
    original='raise RuntimeError("must not execute")\n'
    (ws/'inputs/code.py').write_text(original)
    invalid='return 1\n'  # ast.parse alone accepts this; Python compilation rejects it.
    if operation=='write_file':args={'path':'outputs/code.py','content':invalid}
    elif operation=='copy_file':args={'source':'inputs/code.py','destination':'outputs/code.py',
        'edits':[{'old_text':original,'new_text':invalid}]}
    else:
        (ws/'outputs/code.py').write_text(original)
        args={'path':'outputs/code.py','old_text':original,'new_text':invalid}
    result=json.loads(execute_workspace_tool(ws,operation,json.dumps(args)))
    assert result['ok'] and not result['python_syntax']['valid'],result
    assert result['python_syntax']['line']==1
    assert (ws/'outputs/code.py').read_text()==invalid
    fixed=json.loads(execute_workspace_tool(ws,'edit_file',json.dumps({
        'path':'outputs/code.py','old_text':invalid,'new_text':original})))
    assert fixed['ok'] and fixed['python_syntax']['valid'],fixed
    assert (ws/'inputs/code.py').read_text()==original


@pytest.mark.parametrize('edit,missing,unexpected',[
    ({'old_text':'B=2','new_text':'B=3','unexpected-runtime-marker':{}},[],['unexpected-runtime-marker']),
    ({'old_text':'B=2'},['new_text'],[])])
def test_atomic_copy_reports_exact_invalid_edit_fields(tmp_path,edit,missing,unexpected):
    from robolab.benchmark.workspace_tools import execute_workspace_tool
    ws=tmp_path/'workspace';(ws/'inputs').mkdir(parents=True);(ws/'outputs').mkdir()
    original='A=1\nB=2\n';(ws/'inputs/code.py').write_text(original)
    result=json.loads(execute_workspace_tool(ws,'copy_file',json.dumps({'source':'inputs/code.py',
        'destination':'outputs/code.py','edits':[{'old_text':'A=1','new_text':'A=3'},edit]})))
    assert result['ok'] is False and result['failed_edit_index']==1
    assert result['missing_fields']==missing and result['unexpected_fields']==unexpected
    assert result['destination_created'] is False and result['applied_edits']==0
    assert not (ws/'outputs/code.py').exists() and (ws/'inputs/code.py').read_text()==original


@pytest.mark.parametrize('model,scope', [({'request_budget': {'limit': 40}}, {}), ({}, {'limit': 40}), ({}, {'reserve': 8})])
def test_removed_count_policy_cannot_reactivate(model, scope):
    from robolab.benchmark.deepseek_harness_agent import model_request_policy
    with pytest.raises(ValueError, match='Request-count budgets are removed'):
        model_request_policy(model, scope)

from pathlib import Path
import json
import yaml
import pytest
from robolab.benchmark.unified import resolve, environment, aspire_manifest, ROOT
from robolab.benchmark.aspire_wave_manifest import load_wave_manifest
from scripts.run_aspire_wave_campaign import materialize_wave_manifest

CONFIG=ROOT/'configs/benchmark/default.yaml'


def test_both_architectures_resolve_identical_shared_settings(monkeypatch,tmp_path):
    a=resolve(CONFIG,'aspire');c=resolve(CONFIG,'capx')
    for key in ['runtime','model','services','selected_tasks','seeds','task_assets']:assert a[key]==c[key]
    assert a['model']['request_seconds']==300 and len(a['model']['endpoints'])==8
    monkeypatch.setenv('CAPX_QWEN_THINKING_BUDGET','1024')
    monkeypatch.setenv('DSH_REQUEST_TIMEOUT_SECONDS','9999')
    e=environment(c,tmp_path)
    assert e['CAPX_QWEN_THINKING_BUDGET']=='8192' and e['DSH_REQUEST_TIMEOUT_SECONDS']=='300'
    assert e['CAPX_BOUNDED_ROUNDS']=='1' and e['CAPX_MAX_TRIAL_ATTEMPTS']=='1'


def test_small_and_partial_aspire_waves_materialize(tmp_path):
    for count in [1,7,24]:
        default=resolve(CONFIG,'aspire')
        cfg=resolve(CONFIG,'aspire',tasks=[t['task_id'] for t in default['selected_tasks'][:count]])
        path=tmp_path/f'{count}.yaml';path.write_text(yaml.safe_dump(aspire_manifest(cfg)))
        m=load_wave_manifest(path)
        assert len(m.tasks)==count
        for w in m.waves:
            p=materialize_wave_manifest(m,w,root=tmp_path,output=tmp_path/f'{count}-{w.wave_id}.yaml',input_snapshot=None)
            child=yaml.safe_load(p.read_text())
            assert child['scheduler']['agent_workers']==len(w.tasks)
            assert child['execution']['isaac_processes']==8 and child['execution']['cuda_mps']


def test_unknown_task_or_reserved_gpu_rejected():
    with pytest.raises(ValueError):resolve(CONFIG,'capx',tasks=['missing'])
    with pytest.raises(ValueError):resolve(CONFIG,'aspire',gpus=[3])


def test_four_backend_composed_execution_budget(tmp_path):
    config = yaml.safe_load(CONFIG.read_text())
    config['model']['endpoints'] = [f'http://172.31.0.120:{p}/v1' for p in range(8000,8004)]
    catalog = yaml.safe_load((ROOT/config['tasks']).read_text())
    catalog['tasks'] = catalog['tasks'][:1]
    catalog['tasks'][0]['tier'] = 'composed_skill'
    catalog_path = tmp_path/'tasks.yaml'
    catalog_path.write_text(yaml.safe_dump(catalog))
    config['tasks'] = str(catalog_path)
    config['runtime']['gpu_ids'] = [5,6]
    path = tmp_path/'config.yaml'
    path.write_text(yaml.safe_dump(config))
    cfg = resolve(path, 'capx')
    assert len(cfg['model']['endpoints']) == 4
    assert environment(cfg, tmp_path)['CAPX_EXECUTION_SECONDS'] == '600'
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
        assert aspire_manifest(full)['execution']['evaluation_mode']=='full'


def test_twelve_task_waves_share_six_gpus_without_doubling_workers(tmp_path):
    config=yaml.safe_load(CONFIG.read_text())
    config['runtime'].update(gpu_ids=[0,1,2,3,4,7],reserved_gpu_ids=[5,6],workers_per_gpu=8)
    config['aspire']['tasks_per_gpu']=2
    config['aspire']['evolution']['max_iterations']=5
    path=tmp_path/'config.yaml';path.write_text(yaml.safe_dump(config))
    cfg=resolve(path,'aspire')
    wavefile=tmp_path/'waves.yaml';wavefile.write_text(yaml.safe_dump(aspire_manifest(cfg)))
    manifest=load_wave_manifest(wavefile)
    assert len(manifest.waves)==2
    assert all(len(w.tasks)==12 for w in manifest.waves)
    assert manifest.payload['execution']['isaac_processes_per_task']==4
    for wave in manifest.waves:
        flat=materialize_wave_manifest(manifest,wave,root=tmp_path,output=tmp_path/(wave.wave_id+'.yaml'),input_snapshot=None)
        from robolab.benchmark.campaign_manifest import load_campaign_manifest
        child=load_campaign_manifest(flat)
        assert child.execution['gpu_ids']==[0,1,2,3,4,7]
        assert child.execution['tasks_per_gpu']==2
        assert child.scheduler['agent_workers']==12
        assert child.experiment['max_iterations']==5
        assert child.execution['isaac_processes']*2==8
    config['aspire']['tasks_per_gpu']=3
    path.write_text(yaml.safe_dump(config))
    with pytest.raises(ValueError,match='divide'):resolve(path,'aspire')


def test_rolling_four_generation_config_keeps_twelve_task_capacity(tmp_path):
    config=yaml.safe_load(CONFIG.read_text())
    config['runtime'].update(gpu_ids=[0,1,2,3,4,7],reserved_gpu_ids=[5,6])
    config['aspire'].update(tasks_per_gpu=2)
    config['aspire']['evolution']['max_iterations']=4
    config['aspire']['skill_library']={
        'mode':'cumulative_on_task_completion','initial_snapshot':'repository_seed',
        'update_trigger':'task_complete','running_task_visibility':'frozen_at_start',
        'merge':'campaign_long_skill_curator','conflict_policy':'promotion_review_required',
        'snapshot_after_each_task':True,'final_snapshot_frozen':True}
    path=tmp_path/'config.yaml';path.write_text(yaml.safe_dump(config))
    resolved=resolve(path,'aspire');flat=tmp_path/'manifest.yaml'
    flat.write_text(yaml.safe_dump(aspire_manifest(resolved)))
    manifest=load_wave_manifest(flat)
    assert len(manifest.tasks)==24 and manifest.payload['wave_size']==12
    assert manifest.payload['evolution']['max_iterations']==4
    assert manifest.payload['skill_library']['mode']=='cumulative_on_task_completion'


def test_resume_source_repair_never_changes_experiment():
    import copy
    from scripts.benchmark import validate_resume_config
    frozen = {'budget': 300, 'source_sha256': {'controller.py': 'old'}, 'config_sha256': 'a'}
    current = copy.deepcopy(frozen)
    current.update(source_sha256={'controller.py': 'new'}, config_sha256='b')
    with pytest.raises(RuntimeError, match='unapproved'):
        validate_resume_config(frozen, current)
    assert validate_resume_config(frozen, current, ['controller.py']) == {
        'controller.py': {'before': 'old', 'after': 'new'}}
    current['budget'] = 600
    with pytest.raises(RuntimeError, match='experiment'):
        validate_resume_config(frozen, current, ['controller.py'])
    assert validate_resume_config(frozen, frozen) == {}

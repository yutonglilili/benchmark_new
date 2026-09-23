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


def test_mode_is_shared_and_fast_is_default(tmp_path):
    for architecture in ['aspire','capx']:
        default=resolve(CONFIG,architecture)
        assert default['runtime']['evaluation_mode']=='fast'
        full=resolve(CONFIG,architecture,mode='full')
        assert environment(full,tmp_path)['ROBOLAB_BENCHMARK_EVALUATION_MODE']=='full'
        assert aspire_manifest(full)['execution']['evaluation_mode']=='full'

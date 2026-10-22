import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from robolab.benchmark import cuda_mps as mps


@pytest.fixture
def controls(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(mps, 'MPS_OWNER_ROOT', tmp_path/'shared-owners')
    monkeypatch.setattr(mps, '_legacy_mps_owner', lambda gpu, uuid: None)
    monkeypatch.setattr(mps.tempfile, 'gettempdir', lambda: str(tmp_path))
    monkeypatch.setattr(mps.subprocess, 'check_output',
                        lambda args, **kw: 'GPU-test-' + args[2] + '\n')
    def run(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(returncode=0, stderr='', stdout='')
    monkeypatch.setattr(mps.subprocess, 'run', run)
    return calls


def test_per_gpu_private_services_and_uuid_selection(controls, tmp_path):
    pool = mps.MpsPool([0, 7, 7], tmp_path / 'logs')
    try:
        env = pool.environment({'UNRELATED': 'preserved'})
        a, b = (mps.gpu_environment(env, gpu) for gpu in [0, 7])
        assert a['CUDA_VISIBLE_DEVICES'] == 'GPU-test-0'
        assert b['CUDA_VISIBLE_DEVICES'] == 'GPU-test-7'
        assert a['CUDA_MPS_PIPE_DIRECTORY'] != b['CUDA_MPS_PIPE_DIRECTORY']
        assert a['UNRELATED'] == 'preserved'
        assert mps.gpu_environment(env, 'GPU-test-7') == b
        with pytest.raises(ValueError, match='no owned MPS'):
            mps.gpu_environment(env, 3)
        starts = [kw for args, kw in controls if '-d' in args]
        assert len(starts) == 2
        assert starts[1]['env']['CUDA_VISIBLE_DEVICES'] == 'GPU-test-7'
        assert starts[1]['env']['CUDA_MPS_PIPE_DIRECTORY'] == b['CUDA_MPS_PIPE_DIRECTORY']
    finally:
        pool.close()
    quits = [kw for _, kw in controls if kw.get('input') == 'quit\n']
    assert len(quits) == 2
    pool.close()
    assert len([kw for _, kw in controls if kw.get('input') == 'quit\n']) == 2
    assert all(json.loads(p.read_text())['stopped'] for p in (tmp_path/'logs').rglob('cleanup.json'))


def test_exclusive_gpu_ownership(controls, tmp_path):
    first = mps.MpsPool([7], tmp_path / 'first')
    try:
        with pytest.raises(RuntimeError, match='already has'):
            mps.MpsPool([7], tmp_path / 'second')
        assert not any(kw.get('input') == 'quit\n' for _, kw in controls)
    finally:
        first.close()
    second = mps.MpsPool([7], tmp_path / 'second')
    second.close()


def test_partial_start_failure_closes_owned_services(controls, monkeypatch, tmp_path):
    def lookup(args, **kw):
        if args[2] == '7':
            raise RuntimeError('lookup failed')
        return 'GPU-test-0\n'
    monkeypatch.setattr(mps.subprocess, 'check_output', lookup)
    with pytest.raises(RuntimeError, match='lookup failed'):
        mps.MpsPool([0, 7], tmp_path / 'logs')
    quits = [kw for _, kw in controls if kw.get('input') == 'quit\n']
    assert len(quits) == 1
    assert quits[0]['env']['CUDA_VISIBLE_DEVICES'] == 'GPU-test-0'


def test_candidate_resident_does_not_restore_numeric_mask(controls, monkeypatch, tmp_path):
    from robolab.benchmark import aspire_execution as module
    root = Path(__file__).resolve().parents[2]
    pool = mps.MpsPool([7], tmp_path/'mps')
    env = pool.environment({})
    captured = []
    class Process:
        stdin = stdout = stderr = None
        def poll(self): return 0
    def spawn(*args, **kwargs):
        captured.append(kwargs['env'])
        return Process()
    monkeypatch.setattr(module.subprocess, 'Popen', spawn)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    resident = module.ResidentReplayExecutor(cwd=root, task_tmp=tmp_path/'task/tmp', gpu_id='7')
    try:
        resident._start()
        assert captured[0]['CUDA_VISIBLE_DEVICES'] == 'GPU-test-7'
        assert captured[0]['CUDA_MPS_PIPE_DIRECTORY'] == env['CUDA_MPS_PIPE_DIRECTORY']
    finally:
        resident.close()
        pool.close()


@pytest.mark.parametrize('setting,dry_run,expected', [(None, False, True), ('0', False, False), (None, True, False)])
def test_capx_qwen_mps_default_and_dry_run(monkeypatch, tmp_path, setting, dry_run, expected):
    from scripts.capx import run_capx_qwen_pilot_parallel as pilot
    calls = []
    class Pool:
        def __init__(self, gpus, root):
            calls.append((gpus, root))
        def environment(self, env):
            return dict(env)
    monkeypatch.setattr(pilot, 'MpsPool', Pool)
    monkeypatch.setattr(pilot.signal, 'signal', lambda *args: None)
    monkeypatch.setattr(pilot.atexit, 'register', lambda *args: None)
    monkeypatch.setattr(pilot, 'GPUS', (2, 5))
    monkeypatch.setattr(pilot, 'QWEN_ENDPOINTS', ())
    monkeypatch.setattr(pilot, 'QWEN_SERVED_MODELS', ())
    monkeypatch.setattr(pilot, '_parse_args', lambda: SimpleNamespace(
        output_root=tmp_path, tasks=None, models=[], dry_run=dry_run))
    if setting is None:
        monkeypatch.delenv('CAPX_CUDA_MPS', raising=False)
    else:
        monkeypatch.setenv('CAPX_CUDA_MPS', setting)
    assert pilot.main() == 0
    assert calls == ([( (2, 5), tmp_path/'mps')] if expected else [])


def test_capx_qwen_child_uses_shared_harness_serving_defaults(monkeypatch, tmp_path):
    from scripts.capx import run_capx_qwen_pilot_parallel as pilot
    for key in ['CAPX_AGENT_PROVIDER', 'CAPX_QWEN_ENABLE_THINKING', 'CAPX_QWEN_REASONING_EFFORT',
                'CAPX_QWEN_THINKING_BUDGET', 'DSH_QWEN_THINKING_BUDGET',
                'CAPX_QWEN_REQUEST_TIMEOUT_SECONDS', 'DSH_REQUEST_TIMEOUT_SECONDS', mps.MAP_KEY]:
        monkeypatch.delenv(key, raising=False)
    captured = []
    class Process:
        returncode = 0
        def __init__(self, *args, **kwargs): captured.append(kwargs['env'])
        def wait(self, timeout=None): return 0
        def poll(self): return self.returncode
    monkeypatch.setattr(pilot.subprocess, 'Popen', Process)
    monkeypatch.setattr(pilot, '_validate_finished_job', lambda *args: (True, 'ok'))
    monkeypatch.setattr(pilot, '_STOP_REQUESTED', __import__('threading').Event())
    job = ('banana', 'task.py', 'seeds.json', 9, tmp_path/'run')
    monkeypatch.setenv('CAPX_EXECUTION_SECONDS', '300')
    assert pilot._run_job('Qwen3.8-27B-FP8', job, 7, 'http://localhost/v1',
                          'Qwen3.8-27B-FP8', 'services.yaml', [], False, execution_seconds=900) == 0
    env = captured[0]
    assert env['CAPX_AGENT_PROVIDER'] == 'deepseek_harness'
    assert env['CAPX_QWEN_ENABLE_THINKING'] == 'true'
    assert env['CAPX_QWEN_REASONING_EFFORT'] == 'medium'
    assert env['CAPX_QWEN_THINKING_BUDGET'] == '8192'
    assert env['CAPX_QWEN_REQUEST_TIMEOUT_SECONDS'] == '400'
    assert env['CAPX_EXECUTION_SECONDS'] == '900'


def test_gpu_ownership_is_shared_across_distinct_experiment_temp_directories(controls,monkeypatch,tmp_path):
    first=mps.MpsPool([7],tmp_path/'one/logs')
    try:
        other=tmp_path/'other-temp';other.mkdir()
        monkeypatch.setattr(mps.tempfile,'gettempdir',lambda:str(other))
        with pytest.raises(RuntimeError,match='already has'):
            mps.MpsPool([7],tmp_path/'two/logs')
    finally:
        first.close()


def test_existing_legacy_mps_controller_is_not_overlapped(controls,monkeypatch,tmp_path):
    monkeypatch.setattr(mps,'_legacy_mps_owner',lambda gpu,uuid:{'pid':123,'pipe':'/owned/by/another/run'})
    with pytest.raises(RuntimeError,match='already has an MPS controller'):
        mps.MpsPool([7],tmp_path/'logs')
    assert not any('-d'in args for args,kw in controls)
